"""SQLite storage layer for the standalone Samvaad backend."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .category_map import map_complaint_category
from .db_backend import DB_LOCK, is_mysql, open_db_conn, temp_unique_placeholder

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
    "description": ("description", "complaint_description", "complaintDescription", "complaint_details", "complaintDetails", "complaint_detail", "details", "issue_details", "issue_description", "issue", "summary", "message"),
    "contact_number": ("contact_number", "contactNumber", "phone_number", "phoneNumber", "mobile_number", "mobileNumber", "mobile", "phone", "caller_phone", "callerPhone", "caller_number", "callback_number"),
    "caller_name": ("caller_name", "callerName", "name", "consumer_name", "consumerName", "customer_name", "customerName"),
    "location": ("location", "address", "area", "place", "locality", "landmark", "location_text", "ward", "panchayat", "village", "town"),
    "call_id": ("call_id", "callId", "sarvam_call_id", "sarvamCallId", "interaction_id", "interactionId"),
    # Optional verified section office sent by the agent (short name from
    # POST /sections/verify, a code like "SEC-03", or a spoken section name):
    "section_office": ("section_office", "sectionOffice", "section_office_short_name", "section_office_name", "section_name", "sectionName", "section", "office"),
}

_ALL_KNOWN_ALIASES: set[str] = {k for keys in FIELD_ALIASES.values() for k in keys}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def open_db(db_path: Any) -> Iterator[Any]:
    with open_db_conn(db_path) as conn:
        yield conn


def init_db(db_path: Any) -> None:
    if is_mysql(db_path):
        from .db_backend import init_mysql_schema_for_config
        from .officer_db import init_officer_db
        init_mysql_schema_for_config(db_path)
        init_officer_db(db_path)
        canonicalize_existing_complaint_categories(db_path)
        enrich_existing_complaint_descriptions(db_path)
        return
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with DB_LOCK:
        with open_db(p) as conn:
            conn.executescript(DDL)
        # Officer dashboard tables, users, and additive column migrations on existing DBs:
        from .officer_db import init_officer_db
        init_officer_db(p)
        canonicalize_existing_complaint_categories(p)
        enrich_existing_complaint_descriptions(p)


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


# Marker appended to stored descriptions carrying the structured received details.
DESCRIPTION_DETAIL_MARKER = "Received details:"

_LANDMARK_KEYS = ("landmark", "nearby_landmark", "landmark_extra_hint", "nearby")
# Payload keys that are instructions/flags, never complaint details for the officer:
_TECHNICAL_DETAIL_KEYS = {
    "confirm_new_issue", "caller_confirmed_new_issue", "confirmed_new_issue",
    "force_register", "force_new_complaint", "flag_followup",
    "office_routing_source", "is_official_kseb_ticket",
}


def _detail_value_text(value: Any) -> str:
    """Readable short text for one received detail value ('' when not usable)."""
    if isinstance(value, list):
        parts = [_clean_str(v) for v in value]
        text = ", ".join(x for x in parts if x)
    elif isinstance(value, dict):
        return ""  # nested objects stay in extra_json/raw_json, not the description
    else:
        text = _clean_str(value)
    text = " ".join(text.split())
    return text[:200]


def build_stored_description(
    fields: dict[str, Any],
    payload: dict[str, Any] | None = None,
    *,
    extra_items: list[tuple[str, Any]] | None = None,
) -> str:
    """Stored complaint description = caller's own words, followed by the other
    details received with the complaint, so an officer reading only the
    description sees the full picture (category, place, landmark, caller,
    phone, consumer number, plus any extra fields the agent sent).

    Details whose value already appears in the caller's text are not repeated.
    Idempotent: text already carrying DESCRIPTION_DETAIL_MARKER is returned as-is.
    """
    original = _clean_str(fields.get("description") or "")
    if DESCRIPTION_DETAIL_MARKER in original:
        return original
    original_low = original.lower()

    pairs: list[tuple[str, str]] = []

    def add(label: str, value: Any) -> None:
        text = _detail_value_text(value)
        if not text:
            return
        if len(text) >= 3 and text.lower() in original_low:
            return  # already explained in the caller's own words
        if any(lbl.lower() == label.lower() and val.lower() == text.lower() for lbl, val in pairs):
            return
        pairs.append((label, text))

    category = _clean_str(fields.get("complaint_category") or "")
    add("Category", category)
    subcategory = _clean_str(fields.get("subcategory") or "")
    if subcategory and subcategory.lower() != category.lower():
        add("Subcategory", subcategory)
    add("Location", fields.get("location") or "")

    # Landmarks are often sent as their own field; keep them visible in the description:
    landmark_values: list[str] = []
    sources: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        sources.append(payload)
    if extra_items:
        sources.append(dict(extra_items))
    for src in sources:
        for key in _LANDMARK_KEYS:
            if key in src:
                v = _detail_value_text(src.get(key))
                if v and v not in landmark_values:
                    landmark_values.append(v)
    for v in landmark_values:
        add("Landmark", v)

    add("Caller", fields.get("caller_name") or "")
    add("Phone", fields.get("contact_number") or "")
    add("Consumer No.", fields.get("consumer_number") or "")
    add("Section Office", fields.get("section_office") or "")

    # Any other meaningful fields received (urgency, affected area, ...):
    seen_extra: set[str] = set()
    extra_pairs: list[tuple[str, Any]] = []
    if isinstance(payload, dict):
        extra_pairs.extend(payload.items())
    if extra_items:
        extra_pairs.extend(extra_items)
    for key, value in extra_pairs:
        if not isinstance(key, str) or key in _ALL_KNOWN_ALIASES or key in _TECHNICAL_DETAIL_KEYS or key in _LANDMARK_KEYS:
            continue
        if key.startswith("_") or key in seen_extra:
            continue
        seen_extra.add(key)
        label = key.replace("_", " ").strip()
        label = label[:1].upper() + label[1:] if label else label
        add(label, value)

    if not pairs:
        return original
    details_line = "; ".join(f"{label}: {value}" for label, value in pairs)
    if original:
        return f"{original}\n\n{DESCRIPTION_DETAIL_MARKER} {details_line}"
    return f"{DESCRIPTION_DETAIL_MARKER} {details_line}"


def canonicalize_existing_complaint_categories(db_path: Any) -> int:
    """One-time-per-row migration for complaints stored under free-form agent
    category names: map each to the ONE standard category (see category_map),
    preserving the original wording as the subcategory when none is set.
    Idempotent (standard categories map to themselves). Returns rows updated."""
    updated = 0
    with DB_LOCK:
        with open_db(db_path) as conn:
            try:
                rows = conn.execute(
                    "SELECT id, complaint_category, subcategory, description FROM complaints"
                ).fetchall()
            except Exception:
                return 0
            for row in rows:
                cur_cat = _clean_str(row["complaint_category"] or "")
                cur_sub = _clean_str(row["subcategory"] or "")
                canonical = map_complaint_category(cur_cat, cur_sub, row["description"] or "")
                if canonical and canonical != cur_cat:
                    new_sub = cur_sub or cur_cat
                    conn.execute(
                        "UPDATE complaints SET complaint_category=?, subcategory=? WHERE id=?",
                        (canonical, new_sub or None, row["id"]),
                    )
                    updated += 1
    return updated


def enrich_existing_complaint_descriptions(db_path: Any) -> int:
    """One-time-per-row backfill for complaints registered before stored
    descriptions carried the received details. Idempotent (marker-based):
    rows already enriched — or with nothing extra to add — are left untouched.
    Returns the number of rows updated."""
    updated = 0
    with DB_LOCK:
        with open_db(db_path) as conn:
            try:
                rows = conn.execute(
                    "SELECT id, complaint_category, subcategory, description, contact_number, "
                    "caller_name, location, consumer_number, raw_json, extra_json FROM complaints"
                ).fetchall()
            except Exception:
                return 0
            for row in rows:
                desc = _clean_str(row["description"] or "")
                if DESCRIPTION_DETAIL_MARKER in desc:
                    continue
                payload: dict[str, Any] = {}
                try:
                    raw = json.loads(row["raw_json"] or "{}")
                    if isinstance(raw, dict):
                        payload = raw
                except Exception:
                    payload = {}
                extra_items: list[tuple[str, Any]] = []
                try:
                    extra = json.loads(row["extra_json"] or "{}")
                    if isinstance(extra, dict):
                        extra_items = [(k, v) for k, v in extra.items() if k not in payload]
                except Exception:
                    extra_items = []
                if not desc and payload:
                    desc = _pick_first(payload, FIELD_ALIASES["description"])
                fields = {
                    "section_office": _pick_first(payload, FIELD_ALIASES["section_office"]) if payload else "",
                    "complaint_category": row["complaint_category"] or "",
                    "subcategory": row["subcategory"] or "",
                    "description": desc,
                    "contact_number": row["contact_number"] or "",
                    "caller_name": row["caller_name"] or "",
                    "location": row["location"] or "",
                    "consumer_number": row["consumer_number"] or "",
                }
                enriched = build_stored_description(fields, payload, extra_items=extra_items)
                if enriched and enriched != desc:
                    conn.execute("UPDATE complaints SET description=? WHERE id=?", (enriched, row["id"]))
                    updated += 1
    return updated


def insert_complaint(db_path: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Log a new complaint. Office routing priority:
      1. Agent-sent `section_office` (verified short name/code) -> that section office.
      2. consumer_number found in `consumers` table -> that consumer's `section_office_id`.
      3. Otherwise location/description keyword match -> suggested section office.
      4. Otherwise -> Unassigned Pool (section_office_id = NULL) — NEVER rejects the complaint.

    Keeps the exact 2-field response Samvaad's agent expects: {"complaint_id": ..., "status": "registered"}.
    """
    fields = extract_complaint_fields(payload)
    # Map the agent's free-form category to the ONE standard category; the
    # agent's original wording is preserved as the subcategory (when empty):
    _canonical_cat = map_complaint_category(
        fields.get("complaint_category") or "",
        fields.get("subcategory") or "",
        fields.get("description") or "",
    )
    if _canonical_cat:
        _orig_cat = _clean_str(fields.get("complaint_category") or "")
        if _orig_cat and _orig_cat.lower() != _canonical_cat.lower() and not _clean_str(fields.get("subcategory") or ""):
            fields["subcategory"] = _orig_cat
        fields["complaint_category"] = _canonical_cat
    if fields.get("complaint_category") == "THEFT RELATED" and not _clean_str(fields.get("consumer_number") or ""):
        # Connection theft should carry the verified consumer number; line/post
        # theft legitimately has none. Warn only — never reject the report.
        print("[complaint-tool] WARNING: THEFT RELATED report registered without consumer_number (line/post theft reports have location only).", flush=True)
    now = utc_now_iso()
    with DB_LOCK:
        with open_db(db_path) as conn:
            s_office: int | None = None
            route_source = "unassigned"
            _complaint_cols = conn.table_columns("complaints")
            if "section_office" not in _complaint_cols:
                try:
                    _so_type = "VARCHAR(255)" if getattr(conn, "is_mysql", False) else "TEXT"
                    conn.execute(f"ALTER TABLE complaints ADD COLUMN section_office {_so_type}")
                except Exception:
                    pass
            if "section_office_id" in _complaint_cols:
                try:
                    from .consumers_db import resolve_section_office_for_fields
                    s_office, route_source = resolve_section_office_for_fields(
                        conn,
                        section_office=fields.get("section_office") or "",
                        consumer_number=fields.get("consumer_number") or "",
                        location=fields.get("location") or "",
                        description=fields.get("description") or "",
                        contact_number=fields.get("contact_number") or "",
                    )
                except Exception:
                    s_office, route_source = None, "unassigned"

            if not getattr(conn, "is_mysql", False):
                # Serialize the ID assignment on SQLite so simultaneous callers never collide.
                conn.execute("BEGIN IMMEDIATE")

            # Smart duplicate guard for reports WITHOUT a consumer number (area outages /
            # street-light failures): inside this same DB_LOCK + transaction, if a strong
            # location+category match is still ACTIVE (Scenarios A/C), don't create a second
            # row — return the existing reference instead (Scenario C also flags it for
            # follow-up). Resolved/Closed matches never suppress. Agents that already ran
            # /complaints/duplicate-check and confirmed a NEW issue can pass
            # confirm_new_issue=true to bypass. Any error here falls through to normal
            # registration (never rejects a genuine complaint).
            try:
                from .duplicate_db import evaluate_on_conn, flag_followup_on_conn, truthy as _dup_truthy

                _confirm_new = any(
                    _dup_truthy(payload.get(k))
                    for k in ("confirm_new_issue", "caller_confirmed_new_issue", "confirmed_new_issue", "force_register", "force_new_complaint")
                    if isinstance(payload, dict) and k in payload
                )
                _loc_parts = [fields.get("location") or ""]
                if isinstance(payload, dict):
                    for _lk in ("landmark", "nearby_landmark", "landmark_extra_hint", "nearby"):
                        if payload.get(_lk):
                            _loc_parts.append(str(payload[_lk]))
                _loc_text = ", ".join(p for p in _loc_parts if p).strip()
                if not fields.get("consumer_number") and _loc_text and not _confirm_new:
                    _dup = evaluate_on_conn(
                        conn,
                        location_text=_loc_text,
                        category=fields.get("complaint_category") or fields.get("subcategory") or "",
                        description=fields.get("description") or "",
                        consumer_number="",
                    )
                    if (
                        _dup.get("category_group") in ("outage", "streetlight")
                        and _dup.get("decision") in ("duplicate_active_within_window", "duplicate_active_older_flagged")
                        and _dup.get("existing_complaint_id")
                    ):
                        if _dup["decision"] == "duplicate_active_older_flagged":
                            flag_followup_on_conn(conn, str(_dup["existing_complaint_id"]), _dup)
                        conn.commit()
                        return {
                            "complaint_id": str(_dup["existing_complaint_id"]),
                            "status": str(_dup.get("existing_status") or "registered"),
                        }
            except Exception:
                pass

            extra_payload = dict(payload) if isinstance(payload, dict) else {"payload": payload}
            # Store routing audit info in `extra` (never changes the POST /complaints HTTP response):
            try:
                extra_info = json.loads(fields["extra_json"] or "{}")
                if isinstance(extra_info, dict):
                    extra_info["office_routing_source"] = route_source
                    if _clean_str(fields.get("section_office") or ""):
                        extra_info["section_office_requested"] = _clean_str(fields.get("section_office"))
                        extra_info["section_office_requested_id"] = s_office if route_source == "agent_section_office" else None
                    if fields.get("complaint_category") == "THEFT RELATED" and not _clean_str(fields.get("consumer_number") or ""):
                        extra_info["theft_without_consumer_number"] = True
                    extra_json_to_save = json.dumps(extra_info, ensure_ascii=False)
                else:
                    extra_json_to_save = fields["extra_json"]
            except Exception:
                extra_json_to_save = fields["extra_json"]

            tmp_cid = temp_unique_placeholder()
            cur = conn.execute(
                """
                INSERT INTO complaints (
                    complaint_id, status, consumer_number, complaint_category, subcategory,
                    description, contact_number, caller_name, location, call_id,
                    is_official_kseb_ticket, extra_json, raw_json, created_at, section_office_id, section_office
                ) VALUES (?, 'registered', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                """,
                (
                    tmp_cid,
                    fields["consumer_number"] or None,
                    fields["complaint_category"] or None,
                    fields["subcategory"] or None,
                    build_stored_description(fields, payload if isinstance(payload, dict) else {}) or None,
                    fields["contact_number"] or None,
                    fields["caller_name"] or None,
                    fields["location"] or None,
                    fields["call_id"] or None,
                    extra_json_to_save,
                    json.dumps(extra_payload, ensure_ascii=False),
                    now,
                    s_office,
                    fields.get("section_office") or None,
                ),
            )
            row_id = int(cur.lastrowid or 0)
            base_num = 10000 + row_id if row_id else 10001
            ref = f"KSEB-{base_num}"
            bump = 0
            while conn.execute("SELECT id FROM complaints WHERE complaint_id=? AND id<>?", (ref, row_id)).fetchone() is not None:
                bump += 1
                ref = f"KSEB-{base_num + bump}"
            conn.execute("UPDATE complaints SET complaint_id=? WHERE id=?", (ref, row_id))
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
                if row is not None:
                    return int(row["id"]), True
            return int(cur.lastrowid or 0), False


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
        "section_office": (r["section_office"] or "") if "section_office" in r.keys() else "",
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
