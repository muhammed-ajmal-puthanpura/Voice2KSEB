"""Scheduled Maintenance table & Section Officer maintenance management.

New table ``scheduled_maintenance`` (created IF NOT EXISTS on every startup, so existing
SQLite/MySQL databases gain it automatically on restart without losing any rows):

- ``id``               TEXT/CHAR(36) PRIMARY KEY (UUID)
- ``section_id``       FK -> ``section_offices(id)`` (the existing section table)
- ``maintenance_title`` / ``description`` / ``affected_area``
- ``start_time`` / ``end_time`` (DATETIME on MySQL, ISO text on SQLite)
- ``status``           scheduled | ongoing | completed | cancelled
- ``created_by``       FK -> ``officer_users(id)`` (the officer who created the record)
- ``created_at`` / ``updated_at``

Access rules (enforced in SQL here, never by trusting the client):
- ``super_admin`` (admin) can manage maintenance of every section.
- ``section_officer`` (sec1..sec6) can only create/view/edit/cancel records whose
  ``section_id`` is their own assigned section office; any payload or query trying to
  point at another section is rejected (403) or silently re-scoped to their own section.

Also provides the public read-only lookup used by the Voice Agent backend
(``GET|POST /maintenance`` and ``/maintenance/lookup``, Auth None) so an agent can tell a
caller about upcoming/planned shutdowns for an area or a date.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .db_backend import DB_LOCK, clean_str, open_db_conn
from .fuzzy_match import area_matches

MAINTENANCE_STATUSES: dict[str, str] = {
    "scheduled": "Scheduled",
    "ongoing": "Ongoing",
    "completed": "Completed",
    "cancelled": "Cancelled",
}

# SQLite: real FOREIGN KEY clauses (PRAGMA foreign_keys=ON is set by our connection wrapper).
MAINTENANCE_DDL_SQLITE = """
CREATE TABLE IF NOT EXISTS scheduled_maintenance (
    id TEXT PRIMARY KEY,
    section_id INTEGER NOT NULL,
    maintenance_title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    affected_area TEXT NOT NULL DEFAULT '',
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','ongoing','completed','cancelled')),
    created_by INTEGER NOT NULL REFERENCES officer_users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (section_id) REFERENCES section_offices(id),
    FOREIGN KEY (created_by) REFERENCES officer_users(id)
);
CREATE INDEX IF NOT EXISTS idx_sm_section_start ON scheduled_maintenance(section_id, start_time);
CREATE INDEX IF NOT EXISTS idx_sm_status_start ON scheduled_maintenance(status, start_time);
CREATE INDEX IF NOT EXISTS idx_sm_area ON scheduled_maintenance(affected_area);
CREATE INDEX IF NOT EXISTS idx_sm_created_by ON scheduled_maintenance(created_by);
CREATE INDEX IF NOT EXISTS idx_sm_end ON scheduled_maintenance(end_time);
"""

# MySQL: same columns/keys. Inline REFERENCES documents the FK targets (existing tables in this
# codebase use plain INT columns + app-level checks, so we validate section/user existence in SQL
# code below before INSERT/UPDATE — the FK intent is identical on both backends).
MAINTENANCE_DDL_MYSQL = """
CREATE TABLE IF NOT EXISTS scheduled_maintenance (
    id CHAR(36) PRIMARY KEY,
    section_id INT NOT NULL REFERENCES section_offices(id),
    maintenance_title VARCHAR(255) NOT NULL,
    description TEXT,
    affected_area VARCHAR(500) NOT NULL DEFAULT '',
    start_time DATETIME NOT NULL,
    end_time DATETIME NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'scheduled',
    created_by INT NOT NULL REFERENCES officer_users(id),
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    KEY idx_sm_section_start (section_id, start_time),
    KEY idx_sm_status_start (status, start_time),
    KEY idx_sm_area (affected_area(191)),
    KEY idx_sm_created_by (created_by),
    KEY idx_sm_end (end_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""


def ensure_maintenance_schema(conn: Any) -> None:
    """Create `scheduled_maintenance` + its indexes if missing (safe on existing DBs)."""
    if getattr(conn, "is_mysql", False):
        conn.execute(MAINTENANCE_DDL_MYSQL)
    else:
        conn.executescript(MAINTENANCE_DDL_SQLITE)


def init_maintenance(target: Any) -> None:
    with open_db_conn(target) as conn:
        ensure_maintenance_schema(conn)


def _now_storage() -> str:
    """Current UTC time in storage format 'YYYY-MM-DD HH:MM:SS' (sorts/compares correctly
    as text on SQLite and parses as DATETIME on MySQL)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _to_storage_str(value: Any) -> str:
    """Stored value (str on SQLite, datetime on real MySQL) -> 'YYYY-MM-DD HH:MM:SS' string."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day).strftime("%Y-%m-%d %H:%M:%S")
    s = str(value).strip()
    # Normalise any ISO-ish value we may read back.
    try:
        return _parse_dt(s)
    except ValueError:
        return s.replace("T", " ").rstrip("Z").strip()


def _out_dt(value: Any) -> str:
    """Storage value -> 'YYYY-MM-DDTHH:MM:SS' (what <input type=datetime-local> and JS Date eat)."""
    s = _to_storage_str(value)
    return s.replace(" ", "T") if s else ""


def _out_ts(value: Any) -> str:
    """Storage value -> 'YYYY-MM-DDTHH:MM:SSZ' (same style as created_at elsewhere in this app)."""
    s = _out_dt(value)
    return (s + "Z") if s and not s.endswith("Z") else s


def _parse_dt(value: Any) -> str:
    """Parse user/agent-supplied date-time into storage format. Accepts ISO strings with
    'T' or space, optional seconds/Z/offset, or a bare date (midnight). Naive values are
    kept as entered (local wall-clock time from the dashboard); aware values go to UTC."""
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day).strftime("%Y-%m-%d %H:%M:%S")
    s = str(value or "").strip()
    if not s:
        raise ValueError("A date and time is required.")
    iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    dt = None
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        raise ValueError(f"Could not understand date/time '{s}'. Use e.g. 2026-12-22T10:00.")
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _gt(a: str, b: str) -> bool:
    return a > b


def _office_maps(conn: Any) -> dict[int, dict[str, Any]]:
    rows = conn.execute("SELECT id, code, name FROM section_offices ORDER BY id").fetchall()
    return {int(r["id"]): {"id": int(r["id"]), "code": r["code"], "name": r["name"]} for r in rows}


def _resolve_office_value(raw: Any, by_id: dict[int, dict[str, Any]]) -> int | None:
    """Accept 2, 'SEC-02', 'sec2', or a section name like 'Thalassery South'."""
    s = clean_str(raw)
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}", s):
        iv = int(s)
        if iv in by_id:
            return iv
        return None
    m = re.search(r"(\d{1,2})", s.upper()) if s.upper().startswith("SEC") else None
    if m:
        iv = int(m.group(1))
        if iv in by_id:
            return iv
    sl = s.lower()
    for oid, off in by_id.items():
        full = str(off["name"]).lower()
        short = full.replace(" demo section", "").replace(" section", "").strip()
        if sl in (str(off["code"]).lower(), full, short):
            return oid
    for oid, off in by_id.items():
        short = str(off["name"]).lower().replace(" demo section", "").replace(" section", "").strip()
        if short and (short in sl or sl in short):
            return oid
    return None


def _pick(body: dict[str, Any], keys: tuple[str, ...], default: Any = "") -> Any:
    for k in keys:
        if k in body and body[k] is not None:
            return body[k]
    return default


def _has_any(body: dict[str, Any], keys: tuple[str, ...]) -> bool:
    return any(k in body and body[k] is not None for k in keys)


_TITLE_KEYS = ("maintenance_title", "title", "name")
_DESC_KEYS = ("description", "details", "notes", "note")
_AREA_KEYS = ("affected_area", "area", "location", "locality", "place")
_START_KEYS = ("start_time", "start_datetime", "starts_at", "start", "from_time")
_END_KEYS = ("end_time", "end_datetime", "ends_at", "end", "to_time")
_STATUS_KEYS = ("status",)
_SECTION_KEYS = ("section_id", "section_office_id", "office_id", "section", "office")


def _maint_public(r: Any, by_id: dict[int, dict[str, Any]], users: dict[int, dict[str, Any]]) -> dict[str, Any]:
    sid = int(r["section_id"])
    off = by_id.get(sid, {"code": f"SEC-{sid:02d}", "name": f"Office {sid}"})
    short_name = str(off["name"] or "").replace(" Demo Section", "").replace(" Section", "").strip()
    status = str(r["status"] or "scheduled")
    created_by = int(r["created_by"]) if r["created_by"] is not None else 0
    creator = users.get(created_by, {})
    area = r["affected_area"] or ""
    return {
        "id": r["id"],
        "maintenance_title": r["maintenance_title"] or "",
        "title": r["maintenance_title"] or "",
        "description": r["description"] or "",
        "affected_area": area,
        "area": area,
        "section_id": sid,
        "section_office_id": sid,
        "section_office_code": off["code"],
        "section_office_name": off["name"],
        "section_office_short_name": short_name,
        "start_time": _out_dt(r["start_time"]),
        "end_time": _out_dt(r["end_time"]),
        "status": status,
        "status_label": MAINTENANCE_STATUSES.get(status, status),
        "created_by": created_by,
        "created_by_username": creator.get("username", ""),
        "created_by_name": creator.get("full_name", ""),
        "created_at": _out_ts(r["created_at"]),
        "updated_at": _out_ts(r["updated_at"]),
    }


def _load_maps(conn: Any) -> tuple[dict[int, dict[str, Any]], dict[int, dict[str, Any]]]:
    by_id = _office_maps(conn)
    users: dict[int, dict[str, Any]] = {}
    try:
        for r in conn.execute("SELECT id, username, full_name FROM officer_users").fetchall():
            users[int(r["id"])] = {"username": r["username"], "full_name": r["full_name"]}
    except Exception:
        users = {}
    return by_id, users


def _can_access(user: dict[str, Any], section_id: Any) -> bool:
    if user.get("role") == "super_admin":
        return True
    mine = user.get("section_office_id")
    if mine is None or section_id is None:
        return False
    try:
        return int(section_id) == int(mine)
    except (TypeError, ValueError):
        return False


def _forbidden_scope_error() -> tuple[int, dict[str, Any]]:
    return 403, {
        "ok": False,
        "error": "This scheduled maintenance belongs to another section office. "
        "Section Officers can only manage records of their own section office.",
    }


def _resolve_section_for_create(
    user: dict[str, Any], body: dict[str, Any], by_id: dict[int, dict[str, Any]]
) -> tuple[int | None, tuple[int, dict[str, Any]] | None]:
    """Officer -> forced to own section (403 if they aim at another section).
    Admin -> section_id required and must exist."""
    raw = _pick(body, _SECTION_KEYS, "")
    is_super = user.get("role") == "super_admin"
    if not is_super:
        mine = user.get("section_office_id")
        if mine is None:
            return None, (403, {"ok": False, "error": "Your officer account is not mapped to any section office, so you cannot create maintenance records."})
        mine = int(mine)
        if clean_str(raw) != "":
            wanted = _resolve_office_value(raw, by_id)
            if wanted is None:
                return None, (400, {"ok": False, "error": "section_id must be a valid section office (e.g. 2 or SEC-02)."})
            if wanted != mine:
                return None, _forbidden_scope_error()
        return mine, None
    # super_admin
    if clean_str(raw) == "":
        return None, (400, {"ok": False, "error": "section_id is required (section office number, e.g. 2 or SEC-02)."})
    sid = _resolve_office_value(raw, by_id)
    if sid is None:
        return None, (400, {"ok": False, "error": "Unknown section_id. Send a valid section office number (1 to 6) or code like SEC-02."})
    return sid, None


def _clean_fields(
    body: dict[str, Any], base: dict[str, Any] | None = None
) -> tuple[dict[str, str] | None, tuple[int, dict[str, Any]] | None]:
    """Validate + normalise title/description/area/start/end/status.

    With `base` (existing row) only submitted keys change (partial update); without it
    title/area/start/end are required. Returns (cleaned, None) or (None, (code, payload))."""
    creating = base is None
    cur = dict(base or {})

    def val(keys: tuple[str, ...]) -> Any:
        if _has_any(body, keys):
            return _pick(body, keys)
        return cur.get(keys[0], "")

    title = clean_str(val(_TITLE_KEYS))[:255]
    if creating or _has_any(body, _TITLE_KEYS):
        if not title:
            return None, (400, {"ok": False, "error": "maintenance_title is required."})
    description = clean_str(val(_DESC_KEYS))
    area = clean_str(val(_AREA_KEYS))[:500]
    if creating or _has_any(body, _AREA_KEYS):
        if not area:
            return None, (400, {"ok": False, "error": "affected_area is required (the area/locality affected by the maintenance)."})

    start_raw = val(_START_KEYS)
    end_raw = val(_END_KEYS)
    if creating and (clean_str(start_raw) == "" or clean_str(end_raw) == ""):
        return None, (400, {"ok": False, "error": "start_time and end_time are both required."})
    try:
        start_s = _parse_dt(start_raw) if clean_str(start_raw) != "" else str(cur.get("start_time") or "")
        end_s = _parse_dt(end_raw) if clean_str(end_raw) != "" else str(cur.get("end_time") or "")
    except ValueError as exc:
        return None, (400, {"ok": False, "error": str(exc)})
    # Existing stored values already come back as 'YYYY-MM-DD HH:MM:SS'; re-parse to be safe:
    if not creating:
        try:
            start_s = _parse_dt(start_s)
            end_s = _parse_dt(end_s)
        except ValueError:
            pass
    if not start_s or not end_s:
        return None, (400, {"ok": False, "error": "start_time and end_time are both required."})
    if not _gt(end_s, start_s):
        return None, (400, {"ok": False, "error": "end_time must be later than start_time.", "start_time": _out_dt(start_s), "end_time": _out_dt(end_s)})

    status_raw = clean_str(val(_STATUS_KEYS)).lower() if (creating or _has_any(body, _STATUS_KEYS)) else clean_str(cur.get("status") or "scheduled").lower()
    if status_raw == "":
        status_raw = "scheduled"
    if status_raw not in MAINTENANCE_STATUSES:
        return None, (400, {"ok": False, "error": f"Invalid status '{status_raw}'.", "allowed_statuses": list(MAINTENANCE_STATUSES.keys())})

    return {
        "maintenance_title": title,
        "description": description,
        "affected_area": area,
        "start_time": start_s,
        "end_time": end_s,
        "status": status_raw,
    }, None


def _fetch_row(conn: Any, maint_id: str) -> Any:
    mid = clean_str(maint_id)
    if not mid:
        return None
    return conn.execute("SELECT * FROM scheduled_maintenance WHERE id=? LIMIT 1", (mid,)).fetchone()


def create_maintenance(target: Any, user: dict[str, Any], body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if not isinstance(body, dict):
        return 400, {"ok": False, "error": "Request body must be a JSON object."}
    with DB_LOCK:
        with open_db_conn(target) as conn:
            ensure_maintenance_schema(conn)
            by_id, users = _load_maps(conn)
            sid, err = _resolve_section_for_create(user, body, by_id)
            if err is not None:
                return err
            cleaned, verr = _clean_fields(body)
            if verr is not None:
                return verr
            assert sid is not None and cleaned is not None
            creator_id = user.get("id")
            if creator_id is None or int(creator_id) not in users:
                return 403, {"ok": False, "error": "Signed-in user is not valid. Please sign in again."}
            now = _now_storage()
            mid = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO scheduled_maintenance "
                "(id, section_id, maintenance_title, description, affected_area, start_time, end_time, status, created_by, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    mid,
                    sid,
                    cleaned["maintenance_title"],
                    cleaned["description"],
                    cleaned["affected_area"],
                    cleaned["start_time"],
                    cleaned["end_time"],
                    cleaned["status"],
                    int(creator_id),
                    now,
                    now,
                ),
            )
            row = _fetch_row(conn, mid)
            item = _maint_public(row, by_id, users)
            return 200, {"ok": True, "action": "created", "maintenance": item}


def get_maintenance(target: Any, user: dict[str, Any], maint_id: str) -> tuple[int, dict[str, Any]]:
    with open_db_conn(target) as conn:
        ensure_maintenance_schema(conn)
        row = _fetch_row(conn, maint_id)
        if row is None:
            return 404, {"ok": False, "error": "Scheduled maintenance record not found."}
        if not _can_access(user, row["section_id"]):
            return _forbidden_scope_error()
        by_id, users = _load_maps(conn)
        return 200, {"ok": True, "maintenance": _maint_public(row, by_id, users)}


def update_maintenance(
    target: Any, user: dict[str, Any], maint_id: str, body: dict[str, Any], *, force_status: str | None = None
) -> tuple[int, dict[str, Any]]:
    if not isinstance(body, dict):
        body = {}
    with DB_LOCK:
        with open_db_conn(target) as conn:
            ensure_maintenance_schema(conn)
            row = _fetch_row(conn, maint_id)
            if row is None:
                return 404, {"ok": False, "error": "Scheduled maintenance record not found."}
            if not _can_access(user, row["section_id"]):
                return _forbidden_scope_error()

            by_id, users = _load_maps(conn)
            base = {
                "maintenance_title": row["maintenance_title"] or "",
                "description": row["description"] or "",
                "affected_area": row["affected_area"] or "",
                "start_time": _to_storage_str(row["start_time"]),
                "end_time": _to_storage_str(row["end_time"]),
                "status": row["status"] or "scheduled",
            }
            merged_body = dict(body)
            if force_status:
                merged_body["status"] = force_status
            cleaned, verr = _clean_fields(merged_body, base)
            if verr is not None:
                return verr
            assert cleaned is not None

            # Section move: only super_admin may re-point a record to another section.
            new_sid = int(row["section_id"])
            if _has_any(body, _SECTION_KEYS) and clean_str(_pick(body, _SECTION_KEYS, "")) != "":
                wanted = _resolve_office_value(_pick(body, _SECTION_KEYS), by_id)
                if wanted is None:
                    return 400, {"ok": False, "error": "Unknown section_id. Send a valid section office number (1 to 6) or code like SEC-02."}
                if wanted != new_sid:
                    if user.get("role") != "super_admin":
                        return _forbidden_scope_error()
                    new_sid = wanted

            now = _now_storage()
            conn.execute(
                "UPDATE scheduled_maintenance SET section_id=?, maintenance_title=?, description=?, affected_area=?, "
                "start_time=?, end_time=?, status=?, updated_at=? WHERE id=?",
                (
                    new_sid,
                    cleaned["maintenance_title"],
                    cleaned["description"],
                    cleaned["affected_area"],
                    cleaned["start_time"],
                    cleaned["end_time"],
                    cleaned["status"],
                    now,
                    row["id"],
                ),
            )
            fresh = _fetch_row(conn, str(row["id"]))
            action = "cancelled" if force_status == "cancelled" else "updated"
            return 200, {"ok": True, "action": action, "maintenance": _maint_public(fresh, by_id, users)}


def cancel_maintenance(target: Any, user: dict[str, Any], maint_id: str) -> tuple[int, dict[str, Any]]:
    return update_maintenance(target, user, maint_id, {}, force_status="cancelled")


def _scope_where(user: dict[str, Any], section_raw: Any, by_id: dict[int, dict[str, Any]]) -> tuple[list[str], list[Any], tuple[int, dict[str, Any]] | None]:
    """WHERE fragment for the caller's visible sections. Officer scope can never be widened
    by a query param; asking for another section yields a 403 error tuple."""
    where: list[str] = []
    params: list[Any] = []
    if user.get("role") != "super_admin":
        mine = user.get("section_office_id")
        mine_i = int(mine) if mine is not None else -1
        if clean_str(section_raw) != "":
            wanted = _resolve_office_value(section_raw, by_id)
            if wanted is not None and wanted != mine_i:
                return where, params, _forbidden_scope_error()
            if wanted is None:
                return where, params, (400, {"ok": False, "error": "Unknown section_id/office_id filter."})
        where.append("section_id=?")
        params.append(mine_i)
        return where, params, None
    if clean_str(section_raw) != "":
        wanted = _resolve_office_value(section_raw, by_id)
        if wanted is None:
            return where, params, (400, {"ok": False, "error": "Unknown section_id/office_id filter."})
        where.append("section_id=?")
        params.append(wanted)
    return where, params, None


def _filter_where(where: list[str], params: list[Any], *, status: str = "", q: str = "", area: str = "",
                  date_day: str = "", start_from: str = "", start_to: str = "") -> tuple[int, dict[str, Any]] | None:
    st = clean_str(status).lower()
    if st and st != "all":
        if st not in MAINTENANCE_STATUSES:
            return 400, {"ok": False, "error": f"Invalid status filter '{st}'.", "allowed_statuses": list(MAINTENANCE_STATUSES.keys())}
        where.append("status=?")
        params.append(st)
    # NOTE: `area` is intentionally NOT a SQL LIKE here — callers apply fuzzy
    # area matching (normalize + phonetic fold + >=80 similarity) in Python,
    # so misheard locality names still match. See fuzzy_match.area_matches.
    q_clean = clean_str(q)
    if q_clean:
        like = f"%{q_clean}%"
        where.append("(maintenance_title LIKE ? OR description LIKE ? OR affected_area LIKE ?)")
        params.extend([like, like, like])
    day = clean_str(date_day)[:10]
    if day:
        try:
            day_start = _parse_dt(day)
            day_next = (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return 400, {"ok": False, "error": "date filter must look like YYYY-MM-DD."}
        # Maintenance overlaps that day:
        where.append("start_time < ?")
        params.append(day_next)
        where.append("end_time >= ?")
        params.append(day_start)
    if clean_str(start_from):
        try:
            where.append("start_time >= ?")
            params.append(_parse_dt(start_from))
        except ValueError as exc:
            return 400, {"ok": False, "error": str(exc)}
    if clean_str(start_to):
        try:
            where.append("start_time <= ?")
            params.append(_parse_dt(start_to))
        except ValueError as exc:
            return 400, {"ok": False, "error": str(exc)}
    return None


def list_for_officer(
    target: Any,
    user: dict[str, Any],
    *,
    section_raw: Any = "",
    status: str = "",
    q: str = "",
    area: str = "",
    date_day: str = "",
    start_from: str = "",
    start_to: str = "",
    limit: int = 200,
) -> tuple[int, dict[str, Any]]:
    limit = max(1, min(int(limit or 200), 1000))
    with open_db_conn(target) as conn:
        ensure_maintenance_schema(conn)
        by_id, users = _load_maps(conn)
        where, params, err = _scope_where(user, section_raw, by_id)
        if err is not None:
            return err
        # Status counts for the scoped pool (before text/status filters, like complaint stats):
        stats_sql = "SELECT status, COUNT(*) AS n FROM scheduled_maintenance"
        if where:
            stats_sql += " WHERE " + " AND ".join(where)
        stats_sql += " GROUP BY status"
        stats = {"total": 0, "scheduled": 0, "ongoing": 0, "completed": 0, "cancelled": 0}
        for r in conn.execute(stats_sql, params).fetchall():
            s = str(r["status"] or "")
            n = int(r["n"] or 0)
            stats["total"] += n
            if s in stats:
                stats[s] += n

        ferr = _filter_where(where, params, status=status, q=q, area=area, date_day=date_day, start_from=start_from, start_to=start_to)
        if ferr is not None:
            return ferr
        sql = "SELECT * FROM scheduled_maintenance"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY start_time ASC, created_at DESC LIMIT ?"
        params.append(10000 if clean_str(area) else limit)
        rows = conn.execute(sql, params).fetchall()
        if clean_str(area):
            rows = [r for r in rows if area_matches(area, r["affected_area"])]
        items = [_maint_public(r, by_id, users) for r in rows[:limit]]
        return 200, {
            "ok": True,
            "count": len(items),
            "stats": stats,
            "maintenances": items,
            "items": items,
        }


def _read_field(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        v = data.get(k)
        if v is not None and clean_str(v) != "":
            return clean_str(v)
    return ""


def _public_where(data: dict[str, Any]) -> tuple[list[str], list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    # Public callers never see cancelled records unless they explicitly ask for that status:
    status = _read_field(data, ("status",)).lower()
    if status in MAINTENANCE_STATUSES:
        where.append("status=?")
        params.append(status)
    else:
        where.append("status IN ('scheduled','ongoing')")
    return where, params


def _public_query(target: Any, data: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    limit_raw = _read_field(data, ("limit",))
    try:
        limit = max(1, min(int(limit_raw or 50), 500))
    except ValueError:
        limit = 50
    area = _read_field(data, ("affected_area", "area", "location", "locality", "place"))
    q = _read_field(data, ("q", "search"))
    day = _read_field(data, ("date", "day"))[:10]
    start_from = _read_field(data, ("from", "start_from", "from_time"))
    start_to = _read_field(data, ("to", "start_to", "to_time"))
    section_raw = _read_field(data, _SECTION_KEYS)

    with open_db_conn(target) as conn:
        ensure_maintenance_schema(conn)
        by_id, users = _load_maps(conn)
        where, params = _public_where(data)
        if section_raw:
            sid = _resolve_office_value(section_raw, by_id)
            if sid is not None:
                where.append("section_id=?")
                params.append(sid)
            else:
                # Unknown section label -> no matches (same friendly 200 style as other lookups).
                return [], by_id
        # Area matching is fuzzy (normalize + phonetic fold + >=80 similarity),
        # applied in Python below — caller-spoken variants like "Lokeshwaram"
        # match stored "Logeshwaram" without matching other localities.
        if q:
            like = f"%{q}%"
            where.append("(maintenance_title LIKE ? OR description LIKE ? OR affected_area LIKE ?)")
            params.extend([like, like, like])
        ferr = _filter_where(where, params, date_day=day, start_from=start_from, start_to=start_to)
        if ferr is not None:
            return [], by_id
        if not day and not start_from and not start_to:
            # Default public view: maintenance that has not ended yet (ongoing or upcoming).
            where.append("end_time >= ?")
            params.append(_now_storage())
        sql = "SELECT * FROM scheduled_maintenance"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY start_time ASC LIMIT ?"
        params.append(10000 if area else limit)
        rows = conn.execute(sql, params).fetchall()
        if area:
            rows = [r for r in rows if area_matches(area, r["affected_area"])]
        return [_maint_public(r, by_id, users) for r in rows[:limit]], by_id


def _speakable_time(iso_like: str) -> str:
    s = _to_storage_str(iso_like)
    try:
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso_like
    return dt.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")


def _caller_message(items: list[dict[str, Any]], data: dict[str, Any]) -> str:
    area = _read_field(data, ("affected_area", "area", "location", "locality", "place"))
    day = _read_field(data, ("date", "day"))[:10]
    if not items:
        where_txt = f" in {area}" if area else ""
        when_txt = ""
        if day:
            try:
                when_txt = " on " + datetime.strptime(day, "%Y-%m-%d").strftime("%d %b %Y").replace(" 0", " ")
            except ValueError:
                when_txt = f" on {day}"
        return f"No scheduled maintenance{where_txt}{when_txt} was found. Power supply is expected to be normal."
    first = items[0]
    msg = (
        f"Scheduled maintenance: {first['maintenance_title']} in {first['affected_area']} "
        f"({first['section_office_short_name']}), from {_speakable_time(first['start_time'])} "
        f"to {_speakable_time(first['end_time'])}. Status: {first['status_label']}."
    )
    if len(items) > 1:
        msg += f" There are {len(items)} upcoming maintenance schedules in total."
    return msg


def public_list_maintenance(target: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Public read-only list for the Voice Agent (Auth None): upcoming scheduled/ongoing
    maintenance, optionally filtered by area, section, status or date."""
    data = data if isinstance(data, dict) else {}
    items, _by_id = _public_query(target, data)
    return {
        "ok": True,
        "found": len(items) > 0,
        "count": len(items),
        "maintenances": items,
        "items": items,
        "message_for_caller": _caller_message(items, data),
    }


def public_lookup_maintenance(target: Any, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Public single-answer lookup for the Voice Agent: next/current maintenance for an
    area/section/date plus a speakable `message_for_caller`. Always returns HTTP-200 style
    dicts (found=false when nothing matches), like /consumers/lookup and /complaints/status."""
    data = data if isinstance(data, dict) else {}
    # Direct lookup by UUID also supported:
    mid = _read_field(data, ("id", "maintenance_id"))
    if mid:
        with open_db_conn(target) as conn:
            ensure_maintenance_schema(conn)
            by_id, users = _load_maps(conn)
            row = _fetch_row(conn, mid)
            if row is not None and str(row["status"]) != "cancelled":
                item = _maint_public(row, by_id, users)
                return {
                    "ok": True,
                    "found": True,
                    "maintenance": item,
                    "maintenances": [item],
                    "message_for_caller": _caller_message([item], data),
                }
            return {
                "ok": True,
                "found": False,
                "maintenance": None,
                "maintenances": [],
                "message_for_caller": "No scheduled maintenance was found for that reference. Power supply is expected to be normal.",
            }
    items, _by_id = _public_query(target, data)
    return {
        "ok": True,
        "found": len(items) > 0,
        "maintenance": items[0] if items else None,
        "maintenances": items,
        "message_for_caller": _caller_message(items, data),
    }
