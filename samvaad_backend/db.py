"""SQLite storage layer for the standalone Samvaad backend."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DB_LOCK = threading.RLock()

DDL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'registered',
    consumer_number TEXT,
    complaint_category TEXT,
    subcategory TEXT,
    description TEXT,
    contact_number TEXT,
    caller_name TEXT,
    location TEXT,
    call_id TEXT,
    is_official_kseb_ticket INTEGER NOT NULL DEFAULT 0 CHECK (is_official_kseb_ticket = 0),
    extra_json TEXT NOT NULL DEFAULT '{}',
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_complaints_created ON complaints(id DESC);
CREATE INDEX IF NOT EXISTS idx_complaints_phone ON complaints(contact_number);
CREATE INDEX IF NOT EXISTS idx_complaints_consumer ON complaints(consumer_number);
CREATE INDEX IF NOT EXISTS idx_complaints_call_id ON complaints(call_id);

CREATE TABLE IF NOT EXISTS call_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_call_id TEXT,
    call_id TEXT,
    interaction_id TEXT,
    phone_number TEXT,
    duration_seconds REAL,
    call_status TEXT,
    summary TEXT,
    transcript_text TEXT,
    recording_url TEXT,
    raw_json TEXT NOT NULL,
    received_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_call_logs_unique_ext_id
    ON call_logs(external_call_id)
    WHERE external_call_id IS NOT NULL AND external_call_id != '';

CREATE INDEX IF NOT EXISTS idx_call_logs_created ON call_logs(id DESC);
"""

# Accepted parameter names on POST /complaints (Samvaad tool configs vary in naming style).
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "consumer_number": ("consumer_number", "consumerNumber", "consumer_no", "consumerNo", "consumer_id", "consumerId", "k_number", "service_number"),
    "complaint_category": ("complaint_category", "complaintCategory", "category", "category_name", "categoryName", "complaint_type", "complaintType", "issue_category", "issueCategory"),
    "subcategory": ("subcategory", "sub_category", "subCategory"),
    "description": ("description", "complaint_description", "complaintDescription", "details", "issue_description", "issue", "summary", "message"),
    "contact_number": ("contact_number", "contactNumber", "phone_number", "phoneNumber", "mobile_number", "mobileNumber", "mobile", "phone", "caller_phone", "callerPhone", "caller_number", "callback_number"),
    "caller_name": ("caller_name", "callerName", "name", "consumer_name", "consumerName", "customer_name", "customerName"),
    "location": ("location", "address", "area", "place", "locality", "landmark", "location_text"),
    "call_id": ("call_id", "callId", "sarvam_call_id", "sarvamCallId", "interaction_id", "interactionId"),
}

_ALL_KNOWN_ALIASES: set[str] = {k for keys in FIELD_ALIASES.values() for k in keys}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def open_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with DB_LOCK:
        with open_db(db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(DDL)
        # Officer dashboard tables, users, and additive column migrations on existing DBs:
        from .officer_db import init_officer_db
        init_officer_db(db_path)


def _clean_str(value: Any) -> str:
    """Convert str/int/float IDs or phone numbers to clean strings (never '6699...137.0')."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value).strip()
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _pick_first(payload: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        if k in payload and payload[k] is not None:
            s = _clean_str(payload[k])
            if s:
                return s
    return ""


def extract_complaint_fields(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {name: _pick_first(payload, keys) for name, keys in FIELD_ALIASES.items()}
    extra = {
        k: v
        for k, v in payload.items()
        if k not in _ALL_KNOWN_ALIASES and v is not None and _clean_str(v) != ""
    }
    out["extra_json"] = json.dumps(extra, ensure_ascii=False)
    return out


def validate_complaint_payload(payload: dict[str, Any]) -> list[str]:
    """Friendly in-call validation: need at least a category OR a short description.

    Consumer number is NEVER hard-required because public faults (street lights, poles,
    public lines) and callers without their bill on hand must still be recorded!
    """
    fields = extract_complaint_fields(payload)
    missing: list[str] = []
    if not fields["complaint_category"] and not fields["description"]:
        missing.extend(["complaint_category", "description"])
    return missing


def insert_complaint(db_path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    fields = extract_complaint_fields(payload)
    now = utc_now_iso()
    with DB_LOCK:
        with open_db(db_path) as conn:
            # Auto-suggest section office by location text (officers can reassign later); never required!
            s_office: int | None = None
            try:
                cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(complaints)").fetchall()}
                if "section_office_id" in cols:
                    from .officer_db import suggest_office_for_location
                    s_office = (
                        suggest_office_for_location(conn, fields["location"])
                        or suggest_office_for_location(conn, fields["description"])
                    )
            except Exception:
                s_office = None

            # BEGIN IMMEDIATE guarantees two simultaneous calls never get the same KSEB number.
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                INSERT INTO complaints (
                    complaint_id, status, consumer_number, complaint_category, subcategory,
                    description, contact_number, caller_name, location, call_id,
                    is_official_kseb_ticket, extra_json, raw_json, created_at
                ) VALUES ('__pending__', 'registered', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    fields["consumer_number"],
                    fields["complaint_category"],
                    fields["subcategory"],
                    fields["description"],
                    fields["contact_number"],
                    fields["caller_name"],
                    fields["location"],
                    fields["call_id"],
                    fields["extra_json"],
                    json.dumps(payload, ensure_ascii=False),
                    now,
                ),
            )
            row_id = int(cur.lastrowid)
            ref = f"KSEB-{10000 + row_id}"
            conn.execute("UPDATE complaints SET complaint_id=? WHERE id=?", (ref, row_id))
            if s_office is not None:
                conn.execute("UPDATE complaints SET section_office_id=? WHERE complaint_id=?", (s_office, ref))
            conn.commit()
    # Keep exact 2-field response contract Samvaad's agent expects:
    return {"complaint_id": ref, "status": "registered"}


def _extract_transcript_text(payload: dict[str, Any]) -> str:
    raw = payload.get("interaction_transcript") if payload.get("interaction_transcript") is not None else payload.get("transcript")
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        lines: list[str] = []
        for turn in raw:
            if isinstance(turn, dict):
                who = _pick_first(turn, ("speaker", "role", "agent_or_user", "channel"))
                what = _pick_first(turn, ("text", "message", "content", "utterance", "value"))
                if what:
                    label = f"{who}: " if who else ""
                    lines.append(label + what)
            else:
                s = _clean_str(turn)
                if s:
                    lines.append(s)
        return "\n".join(lines).strip()
    return _clean_str(raw)


def insert_call_log(db_path: Path, payload: Any) -> tuple[int, bool]:
    """Save a Samvaad call-log webhook body.

    Returns (log_id, duplicate_bool). Deduplicates retried deliveries that share the same
    `interaction_id` or `call_id` (Samvaad retries failed webhooks up to many times), so DB
    never fills with duplicates while Samvaad still gets HTTP 200 OK.
    """
    raw_str = json.dumps(payload, ensure_ascii=False)
    now = utc_now_iso()
    is_dict = isinstance(payload, dict)
    data: dict[str, Any] = payload if is_dict else {}

    interaction_id = _pick_first(data, ("interaction_id", "interactionId"))
    call_id = _pick_first(data, ("call_id", "callId", "sarvam_call_id"))
    attempt_id = _pick_first(data, ("attempt_id", "attemptId"))
    external_id = interaction_id or call_id or attempt_id

    phone = _pick_first(data, ("caller_phone", "phone_number", "phoneNumber", "caller_number", "from_number", "from", "phone", "mobile", "customer_phone", "contact_number"))
    duration_raw = _pick_first(data, ("duration_seconds", "duration", "duration_sec", "call_duration"))
    duration_val: float | None = None
    if duration_raw:
        try:
            duration_val = float(duration_raw)
        except ValueError:
            duration_val = None

    call_status = _pick_first(data, ("status", "call_status", "callStatus", "end_reason", "endReason"))
    summary = _pick_first(data, ("ai_summary", "summary", "call_summary", "summary_text"))
    transcript_text = _extract_transcript_text(data)
    recording_url = _pick_first(data, ("recording_url", "recordingUrl", "recording", "audio_url"))

    with DB_LOCK:
        with open_db(db_path) as conn:
            if external_id:
                cur = conn.execute(
                    "SELECT id FROM call_logs WHERE external_call_id=? LIMIT 1",
                    (external_id,),
                )
                existing = cur.fetchone()
                if existing is not None:
                    return int(existing["id"]), True

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO call_logs (
                    external_call_id, call_id, interaction_id, phone_number, duration_seconds,
                    call_status, summary, transcript_text, recording_url, raw_json, received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    external_id or None,
                    call_id or None,
                    interaction_id or None,
                    phone or None,
                    duration_val,
                    call_status or None,
                    summary or None,
                    transcript_text or None,
                    recording_url or None,
                    raw_str,
                    now,
                ),
            )
            if cur.rowcount == 0 and external_id:
                row = conn.execute("SELECT id FROM call_logs WHERE external_call_id=?", (external_id,)).fetchone()
                return int(row["id"]), True
            return int(cur.lastrowid), False


def _row_to_complaint(r: sqlite3.Row) -> dict[str, Any]:
    extra: Any = {}
    try:
        extra = json.loads(r["extra_json"] or "{}")
    except Exception:
        extra = {}
    raw: Any = {}
    try:
        raw = json.loads(r["raw_json"] or "{}")
    except Exception:
        pass
    return {
        "complaint_id": r["complaint_id"],
        "status": r["status"],
        "consumer_number": r["consumer_number"] or "",
        "complaint_category": r["complaint_category"] or "",
        "subcategory": r["subcategory"] or "",
        "description": r["description"] or "",
        "contact_number": r["contact_number"] or "",
        "caller_name": r["caller_name"] or "",
        "location": r["location"] or "",
        "call_id": r["call_id"] or "",
        "is_official_kseb_ticket": int(r["is_official_kseb_ticket"]),
        "extra": extra if isinstance(extra, dict) else {},
        "raw": raw,
        "created_at": r["created_at"],
    }


def _row_to_call_log(r: sqlite3.Row) -> dict[str, Any]:
    raw: Any = {}
    try:
        raw = json.loads(r["raw_json"])
    except Exception:
        raw = r["raw_json"]
    return {
        "log_id": r["id"],
        "external_call_id": r["external_call_id"] or "",
        "call_id": r["call_id"] or "",
        "interaction_id": r["interaction_id"] or "",
        "phone_number": r["phone_number"] or "",
        "duration_seconds": r["duration_seconds"],
        "call_status": r["call_status"] or "",
        "summary": r["summary"] or "",
        "transcript_text": r["transcript_text"] or "",
        "recording_url": r["recording_url"] or "",
        "received_at": r["received_at"],
        "raw": raw,
    }


def get_complaint(db_path: Path, complaint_id: str) -> dict[str, Any] | None:
    with open_db(db_path) as conn:
        r = conn.execute("SELECT * FROM complaints WHERE complaint_id=?", (complaint_id.strip(),)).fetchone()
        return _row_to_complaint(r) if r is not None else None


def list_complaints(db_path: Path, *, limit: int = 50, phone: str = "", consumer_number: str = "") -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 500))
    sql = "SELECT * FROM complaints"
    params: list[Any] = []
    conds: list[str] = []
    if phone:
        conds.append("contact_number=?")
        params.append(phone.strip())
    if consumer_number:
        conds.append("consumer_number=?")
        params.append(consumer_number.strip())
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with open_db(db_path) as conn:
        return [_row_to_complaint(r) for r in conn.execute(sql, params).fetchall()]


def list_call_logs(db_path: Path, *, limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 500))
    with open_db(db_path) as conn:
        rows = conn.execute("SELECT * FROM call_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [_row_to_call_log(r) for r in rows]


def summary_snapshot(db_path: Path, *, limit: int = 50) -> dict[str, Any]:
    with open_db(db_path) as conn:
        c_count = int(conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0])
        l_count = int(conn.execute("SELECT COUNT(*) FROM call_logs").fetchone()[0])
    return {
        "ok": True,
        "complaints_count": c_count,
        "call_logs_count": l_count,
        "complaints": list_complaints(db_path, limit=limit),
        "call_logs": list_call_logs(db_path, limit=limit),
        "generated_at": utc_now_iso(),
    }
