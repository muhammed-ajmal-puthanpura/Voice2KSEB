"""One-time SQLite -> MySQL copy and MySQL connection self-test for Voice2KSEB.

Usage from PowerShell (inside the Voice2KSEB repo folder):
  # 1) Test MySQL connection + create kseb_samvaad database & tables:
  python run_samvaad_backend.py --check-mysql --mysql-host 127.0.0.1 --mysql-port 3306 --mysql-user root --mysql-db kseb_samvaad
  (or set $env:SAMVAAD_MYSQL_PASSWORD = "..." first so you don't type the password on the command line)

  # 2) Copy existing SQLite complaints/call logs/consumers/history into MySQL:
  python run_samvaad_backend.py --migrate-from-sqlite samvaad_backend\\data\\samvaad_backend.sqlite3

Never prints or hardcodes the MySQL password.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Callable

from .db_backend import MySQLConfig, connect_mysql_raw, init_mysql_schema_for_config, is_mysql
from .db import init_db


def build_mysql_config_from_args(args: Any, password_override: str | None = None) -> MySQLConfig:
    import os
    password = password_override if password_override is not None else (
        getattr(args, "mysql_password", None)
        or os.environ.get("SAMVAAD_MYSQL_PASSWORD")
        or os.environ.get("MYSQL_PASSWORD")
        or os.environ.get("MYSQL_PWD")
        or ""
    )
    return MySQLConfig(
        host=(getattr(args, "mysql_host", None) or os.environ.get("SAMVAAD_MYSQL_HOST") or os.environ.get("MYSQL_HOST") or "127.0.0.1"),
        port=int(getattr(args, "mysql_port", None) or os.environ.get("SAMVAAD_MYSQL_PORT") or os.environ.get("MYSQL_PORT") or 3306),
        user=(getattr(args, "mysql_user", None) or os.environ.get("SAMVAAD_MYSQL_USER") or os.environ.get("MYSQL_USER") or "root"),
        password=password,
        database=(getattr(args, "mysql_database", None) or os.environ.get("SAMVAAD_MYSQL_DATABASE") or os.environ.get("MYSQL_DATABASE") or "kseb_samvaad"),
    )


def _sqlite_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    r = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return r is not None


def migrate_sqlite_to_mysql(
    sqlite_file: str | Path,
    mysql_cfg: MySQLConfig,
    log: Callable[[str], None] = print,
) -> dict[str, int]:
    """Copy complaints, call_logs, consumers and complaint_status_history from a SQLite file into MySQL.

    - Preserves complaint_id (e.g. KSEB-10023), original numeric id, status, section_office_id, etc.
    - Safe to re-run (uses INSERT IGNORE so already-present IDs / consumer_numbers are skipped).
    - Never touches or deletes the source SQLite file.
    """
    sp = Path(sqlite_file)
    if not sp.exists():
        raise FileNotFoundError(f"SQLite database file not found: {sp}")
    if not is_mysql(mysql_cfg):
        raise ValueError("mysql_cfg must be a MySQLConfig instance.")

    log(f"[1/4] Preparing MySQL database `{mysql_cfg.safe_database_name()}` on {mysql_cfg.host}:{mysql_cfg.port} (user {mysql_cfg.user})...")
    init_mysql_schema_for_config(mysql_cfg)
    # Ensure officer users & 6 demo section offices exist in MySQL first:
    init_db(mysql_cfg)

    sc = sqlite3.connect(str(sp))
    sc.row_factory = sqlite3.Row
    summary = {"complaints": 0, "call_logs": 0, "consumers": 0, "history": 0, "scheduled_maintenance": 0, "skipped_users": 0}
    try:
        # Ensure all non-demo consumers referenced by copied complaints or stored in SQLite consumers exist in MySQL too:
        # Seed default demo consumers + any rows from SQLite consumers table:
        from .consumers_db import ensure_consumers_schema, seed_demo_consumers
        from .db_backend import open_db_conn

        with open_db_conn(mysql_cfg) as mc:
            ensure_consumers_schema(mc)
            seed_demo_consumers(mc)

            # 1) Copy consumers from SQLite if table exists:
            if _table_exists(sc, "consumers"):
                ccols = _sqlite_columns(sc, "consumers")
                want = [c for c in ("consumer_number", "consumer_name", "section_office_id", "area", "phone", "is_demo", "created_at") if c in ccols]
                q = f"SELECT {', '.join(want)} FROM consumers"
                for r in sc.execute(q).fetchall():
                    vals = [r[k] for k in want]
                    cur = mc.execute(
                        f"INSERT OR IGNORE INTO consumers ({', '.join(want)}) VALUES ({', '.join('?' for _ in want)})",
                        vals,
                    )
                    summary["consumers"] += max(0, int(cur.rowcount or 0))

            # 2) Copy complaints (preserving id so AUTO_INCREMENT continues cleanly):
            want_c_order = [
                "id", "complaint_id", "status", "consumer_number", "complaint_category", "subcategory",
                "description", "contact_number", "caller_name", "location", "call_id",
                "is_official_kseb_ticket", "extra_json", "raw_json", "created_at",
                "section_office_id", "assigned_to_name", "remarks", "updated_at",
            ]
            ccols_all = _sqlite_columns(sc, "complaints")
            want_c = [c for c in want_c_order if c in ccols_all]
            extra_want = [c for c in ccols_all if c not in want_c]
            want_c.extend(extra_want)
            max_id = 0
            # If MySQL complaints table lacks an extra column that only exists in SQLite, skip extra columns
            # so we only insert columns present on both sides.
            target_c_cols = mc.table_columns("complaints")
            want_c = [c for c in want_c if c in target_c_cols]
            for r in sc.execute(f"SELECT {', '.join(want_c)} FROM complaints ORDER BY id"):
                vals = []
                for k in want_c:
                    v = r[k]
                    if k == "extra_json" and v is None:
                        v = "{}"
                    if k == "raw_json" and v is None:
                        v = "{}"
                    vals.append(v)
                cur = mc.execute(
                    f"INSERT OR IGNORE INTO complaints ({', '.join(want_c)}) VALUES ({', '.join('?' for _ in want_c)})",
                    vals,
                )
                summary["complaints"] += max(0, int(cur.rowcount or 0))
                if "id" in want_c and r["id"] is not None:
                    max_id = max(max_id, int(r["id"]))

            # Make sure MySQL AUTO_INCREMENT counter is above all imported IDs:
            mr = mc.execute("SELECT MAX(id) FROM complaints").fetchone()
            next_after = max(max_id, int(mr[0] or 0)) + 1
            mc.execute(f"ALTER TABLE complaints AUTO_INCREMENT = {int(next_after)}")

            # 3) Copy call_logs (preserving id & external_call_id dedup):
            if _table_exists(sc, "call_logs"):
                lcols = _sqlite_columns(sc, "call_logs")
                want_l = [c for c in ("id", "external_call_id", "call_id", "interaction_id", "phone_number", "duration_seconds", "call_status", "summary", "transcript_text", "recording_url", "raw_json", "received_at") if c in lcols and c in mc.table_columns("call_logs")]
                for r in sc.execute(f"SELECT {', '.join(want_l)} FROM call_logs ORDER BY id"):
                    vals = []
                    for k in want_l:
                        v = r[k]
                        if k == "raw_json" and v is None:
                            v = "{}"
                        vals.append(v)
                    cur = mc.execute(
                        f"INSERT OR IGNORE INTO call_logs ({', '.join(want_l)}) VALUES ({', '.join('?' for _ in want_l)})",
                        vals,
                    )
                    summary["call_logs"] += max(0, int(cur.rowcount or 0))

            # 4) Copy complaint_status_history if present:
            if _table_exists(sc, "complaint_status_history"):
                hcols = _sqlite_columns(sc, "complaint_status_history")
                want_h = [c for c in ("complaint_id", "old_status", "new_status", "old_office_id", "new_office_id", "remark", "changed_by", "created_at") if c in hcols]
                for r in sc.execute(f"SELECT {', '.join(want_h)} FROM complaint_status_history ORDER BY id"):
                    vals = [r[k] for k in want_h]
                    dup = mc.execute(
                        "SELECT id FROM complaint_status_history WHERE complaint_id=? AND created_at=? AND changed_by=? AND new_status=? LIMIT 1",
                        (r["complaint_id"], r["created_at"], r["changed_by"], r["new_status"]),
                    ).fetchone()
                    if dup is not None:
                        continue
                    mc.execute(
                        f"INSERT INTO complaint_status_history ({', '.join(want_h)}) VALUES ({', '.join('?' for _ in want_h)})",
                        vals,
                    )
                    summary["history"] += 1

            # 5) Copy officer_users (INSERT OR IGNORE keeps existing MySQL usernames untouched):
            if _table_exists(sc, "officer_users"):
                for r in sc.execute("SELECT username, password_hash, full_name, role, section_office_id, active FROM officer_users"):
                    cur = mc.execute(
                        "INSERT OR IGNORE INTO officer_users (username, password_hash, full_name, role, section_office_id, active) VALUES (?,?,?,?,?,?)",
                        (r["username"], r["password_hash"], r["full_name"], r["role"], r["section_office_id"], r["active"]),
                    )

            # 6) Copy scheduled_maintenance (section officers/users already exist in MySQL from init_db):
            if _table_exists(sc, "scheduled_maintenance"):
                from .maintenance_db import ensure_maintenance_schema
                ensure_maintenance_schema(mc)
                hcols_m = _sqlite_columns(sc, "scheduled_maintenance")
                want_m = [c for c in ("id", "section_id", "maintenance_title", "description", "affected_area", "start_time", "end_time", "status", "created_by", "created_at", "updated_at") if c in hcols_m and c in mc.table_columns("scheduled_maintenance")]
                if want_m:
                    q_m = f"SELECT {', '.join(want_m)} FROM scheduled_maintenance"
                    for r in sc.execute(q_m):
                        vals_m = [r[k] for k in want_m]
                        cur = mc.execute(
                            f"INSERT OR IGNORE INTO scheduled_maintenance ({', '.join(want_m)}) VALUES ({', '.join('?' for _ in want_m)})",
                            vals_m,
                        )
                        summary["scheduled_maintenance"] += max(0, int(cur.rowcount or 0))
    finally:
        sc.close()

    # Also make sure MySQL's officer_users / offices are fully initialized (already done by init_db above):
    log("[2/4] Verified core tables (complaints, call_logs, consumers, section_offices, officer_users, history) exist in MySQL.")
    log(f"[3/4] Copied new records -> complaints: {summary['complaints']}, call logs: {summary['call_logs']}, consumers: {summary['consumers']}, status history rows: {summary['history']}.")
    log("[4/4] Migration finished! Start Samvaad backend with --mysql (or SAMVAAD_DB_BACKEND=mysql) to use MySQL.")
    return summary


def check_mysql_connection(mysql_cfg: MySQLConfig, log: Callable[[str], None] = print) -> bool:
    """Test connection to MySQL, ensure kseb_samvaad + tables exist, and report status."""
    try:
        log(f"Testing MySQL connection to {mysql_cfg.host}:{mysql_cfg.port} as '{mysql_cfg.user}' (password {'set (hidden)' if mysql_cfg.password else 'NOT SET (empty)'})...")
        # First test bare TCP/auth (will raise mysql.connector errors with clear messages):
        raw = connect_mysql_raw(mysql_cfg, with_database=False, autocommit=True)
        cur = raw.cursor()
        cur.execute("SELECT VERSION()")
        ver = cur.fetchone()[0]
        cur.close()
        raw.close()
        log(f"OK! Connected to MySQL server version {ver}.")

        log(f"Checking/creating database `{mysql_cfg.safe_database_name()}` (utf8mb4, utf8mb4_unicode_ci) and tables...")
        init_mysql_schema_for_config(mysql_cfg)
        init_db(mysql_cfg)

        from .db_backend import open_db_conn
        with open_db_conn(mysql_cfg) as mc:
            rows_c = mc.execute("SELECT COUNT(*) FROM consumers").fetchone()[0]
            rows_off = mc.execute("SELECT COUNT(*) FROM section_offices").fetchone()[0]
            rows_u = mc.execute("SELECT COUNT(*) FROM officer_users").fetchone()[0]
            # Verify utf8mb4 storage with Malayalam round-trip inside a transaction that we rollback!
        # Malayalam round-trip check without leaving test rows behind:
        from .db_backend import MySQLConn
        raw2 = connect_mysql_raw(mysql_cfg, with_database=True, autocommit=False)
        try:
            w = MySQLConn(raw2, mysql_cfg.safe_database_name())
            w.execute("INSERT INTO complaints (complaint_id, status, description, extra_json, raw_json, created_at) VALUES (?,?,?,?,?,?)",
                      ("__utf8_check__", "registered", "മലയാളം പരിശോധന", "{}", "{}", "2026-01-01T00:00:00Z"))
            got = w.execute("SELECT description FROM complaints WHERE complaint_id=?", ("__utf8_check__",)).fetchone()[0]
            w.rollback()
            assert got == "മലയാളം പരിശോധന", f"Malayalam text mismatch: {got!r}"
        finally:
            raw2.close()
        log(f"OK! Malayalam (utf8mb4) storage verified. Ready -> consumers: {rows_c}, section offices: {rows_off}, officer users: {rows_u}.")
        log(f"Start backend with MySQL: python run_samvaad_backend.py --mysql")
        return True
    except Exception as exc:
        msg = str(exc)
        log("=" * 66)
        log("MYSQL CONNECTION FAILED. Error details (password not shown):")
        log("  " + msg.replace(mysql_cfg.password, "****") if mysql_cfg.password else "  " + msg)
        if "Access denied" in msg:
            log("-> 'Access denied' means either the MySQL password is wrong or root@localhost needs it.")
            log("   Re-set the password environment variable in PowerShell, e.g.:")
            log('   $env:SAMVAAD_MYSQL_PASSWORD = "YourActualRootPassword"')
        elif "2003" in msg or "Can't connect" in msg or "connect to MySQL server" in msg:
            log("-> Could not reach MySQL Server on 127.0.0.1:3306.")
            log("   Open Windows Services (services.msc) and start service 'MySQL80' (or 'MySQL84').")
        elif "mysql-connector-python" in msg or "mysql.connector" in msg:
            log("-> Install driver: python -m pip install mysql-connector-python")
        log("=" * 66)
        return False
