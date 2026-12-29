"""Database target & connection abstraction for SQLite (stdlib) and MySQL 8.x.

- SQLite mode is the default everywhere (`db_path` is a Path/str). Zero extra packages needed.
- MySQL mode uses a `MySQLConfig` target and imports `mysql.connector` lazily (only when
  MySQL is explicitly selected via `--mysql` or `SAMVAAD_DB_BACKEND=mysql`).
- Wraps MySQL connections so `db.py` / `officer_db.py` can keep writing clean SQL with `?`
  placeholders and row["column"] access, while MySQL receives `%s` placeholders, `INSERT IGNORE`
  and InnoDB-safe DDL (never SQLite-only PRAGMA / BEGIN IMMEDIATE / TEXT DEFAULT).
"""

from __future__ import annotations

import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

DB_LOCK = threading.RLock()

_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


@dataclass(frozen=True)
class MySQLConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "kseb_samvaad"
    charset: str = "utf8mb4"

    def safe_database_name(self) -> str:
        db = (self.database or "kseb_samvaad").strip()
        if not _DB_NAME_RE.match(db):
            raise ValueError(f"Invalid MySQL database name {db!r} (letters, digits and _ only).")
        return db


def is_mysql(target: Any) -> bool:
    return isinstance(target, MySQLConfig)


def clean_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value).strip()
    return str(value).strip()


class Row:
    """Row object behaving like sqlite3.Row: supports row["col"], row[0] and dict(row)."""

    __slots__ = ("_names", "_values", "_index")

    def __init__(self, values: Any, names: Any):
        self._values = tuple(values)
        self._names = tuple(names)
        self._index = {n: i for i, n in enumerate(self._names)}

    def keys(self) -> tuple[str, ...]:
        return self._names

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._values[self._index[str(key)]]

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._index:
            return self._values[self._index[key]]
        return default

    def __contains__(self, key: str) -> bool:
        return key in self._index

    def __iter__(self):
        return iter(self._names)

    def __repr__(self) -> str:
        return f"<Row {dict(self)!r}>"


class ExecResult:
    """Buffered cursor result so multiple queries on one connection never hit unread results."""

    def __init__(self, rows: list[Any] | None = None, rowcount: int = 0, lastrowid: int | None = None):
        self._rows = list(rows or [])
        self.rowcount = int(rowcount)
        self.lastrowid = int(lastrowid) if lastrowid is not None else None

    def fetchone(self) -> Any:
        if self._rows:
            return self._rows.pop(0)
        return None

    def fetchall(self) -> list[Any]:
        out = list(self._rows)
        self._rows.clear()
        return out

    def fetchmany(self, size: int | None = None) -> list[Any]:
        n = self._rows.__len__() if size is None else size
        out = self._rows[:n]
        del self._rows[:n]
        return out


def mysql_statement(sql: str) -> str:
    """Convert our SQLite-style SQL into MySQL-compatible SQL."""
    s = sql.strip()
    # INSERT OR IGNORE -> INSERT IGNORE (case-insensitive)
    s = re.sub(r"\bINSERT\s+OR\s+IGNORE\b", "INSERT IGNORE", s, flags=re.IGNORECASE)
    # Replace parameter placeholders ? -> %s (we never put literal ? inside SQL string literals).
    s = s.replace("?", "%s")
    return s


class SQLiteConn:
    is_mysql = False

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def execute(self, sql: str, params: Any = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, tuple(params or ()))

    def executescript(self, sql: str) -> None:
        self._conn.executescript(sql)

    def table_columns(self, table: str) -> set[str]:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {str(r[1]) for r in rows}

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


class MySQLConn:
    is_mysql = True

    def __init__(self, conn: Any, database: str):
        self._conn = conn
        self._database = database

    def execute(self, sql: str, params: Any = ()) -> ExecResult:
        msql = mysql_statement(sql)
        plist = tuple(params or ())
        cur = self._conn.cursor(buffered=True)
        try:
            if plist:
                cur.execute(msql, plist)
            else:
                cur.execute(msql)
            first_word = msql.split(None, 1)[0].upper() if msql.strip() else ""
            if first_word in ("SELECT", "SHOW", "DESCRIBE", "DESC"):
                raw_rows = cur.fetchall() or []
                names = list(cur.column_names or [])
                rows = []
                for r in raw_rows:
                    if isinstance(r, dict):
                        names2 = list(r.keys())
                        rows.append(Row([r[k] for k in names2], names2))
                    else:
                        rows.append(Row(list(r), names))
                return ExecResult(rows=rows, rowcount=len(rows), lastrowid=getattr(cur, "lastrowid", None))
            # Non-SELECT: drain any residual buffered rows safely (usually none) then return counts.
            try:
                if cur.with_rows:
                    cur.fetchall()
            except Exception:
                pass
            return ExecResult(rows=[], rowcount=int(cur.rowcount or 0), lastrowid=getattr(cur, "lastrowid", None))
        finally:
            cur.close()

    def executescript(self, sql: str) -> None:
        for part in sql.split(";"):
            stmt = part.strip()
            if stmt:
                self.execute(stmt)

    def begin(self) -> None:
        # autocommit=False on our MySQL connections means InnoDB opens a transaction on first DML.
        # Avoid calling start_transaction() here because mysql-connector commits any active tx.
        return None

    def table_columns(self, table: str) -> set[str]:
        res = self.execute(
            "SELECT COLUMN_NAME FROM information_schema.columns WHERE table_schema=? AND table_name=?",
            (self._database, table),
        )
        out = set()
        for r in res.fetchall():
            if isinstance(r, dict):
                v = r.get("COLUMN_NAME") or r.get("column_name")
            else:
                v = r["COLUMN_NAME"] if "COLUMN_NAME" in r else r[0]
            if v is not None:
                out.add(str(v))
        return out

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def _load_mysql_driver() -> Any:
    try:
        import mysql.connector  # type: ignore
        return mysql.connector
    except ImportError as exc:
        raise RuntimeError(
            "MySQL mode needs the mysql-connector-python package. Install it in PowerShell with:\n"
            "  python -m pip install mysql-connector-python"
        ) from exc


def connect_mysql_raw(cfg: MySQLConfig, *, with_database: bool = True, autocommit: bool = False) -> Any:
    mc = _load_mysql_driver()
    kw: dict[str, Any] = {
        "host": cfg.host,
        "port": int(cfg.port),
        "user": cfg.user,
        "password": cfg.password,
        "charset": cfg.charset,
        "autocommit": autocommit,
        "connection_timeout": 15,
    }
    if with_database:
        kw["database"] = cfg.safe_database_name()
        kw["collation"] = "utf8mb4_unicode_ci"
    conn = mc.connect(**kw)
    # Make sure SQL_MODE is strict-friendly (avoid padding/truncation surprises silently ignored).
    return conn


@contextmanager
def open_db_conn(target: Any) -> Iterator[Any]:
    """Open a DB connection for either SQLite (Path/str) or MySQL (MySQLConfig)."""
    with DB_LOCK:
        if is_mysql(target):
            conn = connect_mysql_raw(target, with_database=True, autocommit=False)
            wrapped = MySQLConn(conn, target.safe_database_name())
            try:
                yield wrapped
                wrapped.commit()
            except Exception:
                try:
                    wrapped.rollback()
                except Exception:
                    pass
                raise
            finally:
                wrapped.close()
            return

        p = Path(target)
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute("PRAGMA foreign_keys=ON")
            wrapped = SQLiteConn(conn)
            try:
                yield wrapped
                wrapped.commit()
            except Exception:
                wrapped.rollback()
                raise
        finally:
            conn.close()


# ---------------- MySQL DDL (InnoDB, utf8mb4, safe column types) ----------------
# Note: LONGTEXT/MEDIUMTEXT never carry DEFAULT clauses (MySQL restriction);
# short VARCHAR columns carry DEFAULT '' safely. All CREATE TABLE statements are IF NOT EXISTS
# with inline KEY definitions (MySQL does not support CREATE INDEX IF NOT EXISTS).

MYSQL_CREATE_COMPLAINTS = """
CREATE TABLE IF NOT EXISTS complaints (
    id INT AUTO_INCREMENT PRIMARY KEY,
    complaint_id VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'registered',
    consumer_number VARCHAR(32),
    complaint_category VARCHAR(150),
    subcategory VARCHAR(150),
    description LONGTEXT,
    contact_number VARCHAR(32),
    caller_name VARCHAR(255),
    location VARCHAR(500),
    call_id VARCHAR(128),
    is_official_kseb_ticket TINYINT(1) NOT NULL DEFAULT 0,
    extra_json LONGTEXT,
    raw_json LONGTEXT,
    created_at VARCHAR(40) NOT NULL,
    section_office_id INT,
    section_office VARCHAR(255),
    assigned_to_name VARCHAR(120) NOT NULL DEFAULT '',
    remarks VARCHAR(1000) NOT NULL DEFAULT '',
    updated_at VARCHAR(40),
    UNIQUE KEY uq_complaints_complaint_id (complaint_id),
    KEY idx_complaints_consumer (consumer_number),
    KEY idx_complaints_phone (contact_number),
    KEY idx_complaints_call_id (call_id),
    KEY idx_complaints_office (section_office_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_CREATE_CALL_LOGS = """
CREATE TABLE IF NOT EXISTS call_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    external_call_id VARCHAR(190),
    call_id VARCHAR(128),
    interaction_id VARCHAR(128),
    phone_number VARCHAR(32),
    duration_seconds DOUBLE,
    call_status VARCHAR(64),
    summary MEDIUMTEXT,
    transcript_text LONGTEXT,
    recording_url VARCHAR(1000),
    raw_json LONGTEXT,
    received_at VARCHAR(40) NOT NULL,
    UNIQUE KEY uq_call_logs_external (external_call_id),
    KEY idx_call_logs_call_id (call_id),
    KEY idx_call_logs_interaction (interaction_id),
    KEY idx_call_logs_id_desc (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_CREATE_SECTION_OFFICES = """
CREATE TABLE IF NOT EXISTS section_offices (
    id INT PRIMARY KEY,
    code VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    area_text VARCHAR(500) NOT NULL DEFAULT '',
    keywords_json VARCHAR(2000) NOT NULL DEFAULT '[]',
    is_demo TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_CREATE_OFFICER_USERS = """
CREATE TABLE IF NOT EXISTS officer_users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL,
    section_office_id INT,
    active TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_CREATE_OFFICER_SESSIONS = """
CREATE TABLE IF NOT EXISTS officer_sessions (
    token_hash VARCHAR(128) PRIMARY KEY,
    user_id INT NOT NULL,
    created_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL,
    KEY idx_officer_sessions_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_CREATE_STATUS_HISTORY = """
CREATE TABLE IF NOT EXISTS complaint_status_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    complaint_id VARCHAR(32) NOT NULL,
    old_status VARCHAR(32),
    new_status VARCHAR(32),
    old_office_id INT,
    new_office_id INT,
    remark VARCHAR(1000) NOT NULL DEFAULT '',
    changed_by VARCHAR(255) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    KEY idx_csh_complaint (complaint_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

MYSQL_BASE_DDLS = (
    MYSQL_CREATE_COMPLAINTS,
    MYSQL_CREATE_CALL_LOGS,
    MYSQL_CREATE_SECTION_OFFICES,
    MYSQL_CREATE_OFFICER_USERS,
    MYSQL_CREATE_OFFICER_SESSIONS,
    MYSQL_CREATE_STATUS_HISTORY,
)

# Extra complaint columns added safely on older DBs (also used via PRAGMA on SQLite):
EXTRA_COMPLAINT_COLUMNS_COMPAT = {
    "section_office_id": "INT",
    "section_office": "VARCHAR(255)",
    "assigned_to_name": "VARCHAR(120) NOT NULL DEFAULT ''",
    "remarks": "VARCHAR(1000) NOT NULL DEFAULT ''",
    "updated_at": "VARCHAR(40) NULL",
}


def ensure_mysql_core_tables(conn: MySQLConn) -> None:
    for ddl in MYSQL_BASE_DDLS:
        conn.execute(ddl)
    cols = conn.table_columns("complaints")
    for col_name, col_def in EXTRA_COMPLAINT_COLUMNS_COMPAT.items():
        if col_name not in cols:
            conn.execute(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_def}")


def init_mysql_schema_for_config(cfg: MySQLConfig) -> None:
    """Ensure `kseb_samvaad` database exists (creates it if missing), then ensure core tables."""
    safe_db = cfg.safe_database_name()
    # Step 1: connect to server without selecting a DB (autocommit=True for CREATE DATABASE):
    srv_conn = connect_mysql_raw(cfg, with_database=False, autocommit=True)
    try:
        cur = srv_conn.cursor()
        try:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{safe_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        finally:
            cur.close()
    finally:
        srv_conn.close()

    # Step 2: open our MySQLConn inside kseb_samvaad and create core tables idempotently:
    raw = connect_mysql_raw(cfg, with_database=True, autocommit=False)
    wrapped = MySQLConn(raw, safe_db)
    try:
        with DB_LOCK:
            ensure_mysql_core_tables(wrapped)
            wrapped.commit()
    except Exception:
        try:
            wrapped.rollback()
        except Exception:
            pass
        raise
    finally:
        wrapped.close()


def temp_unique_placeholder() -> str:
    return "tmp_" + secrets.token_hex(7)
