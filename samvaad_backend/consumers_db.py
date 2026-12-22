"""Consumers master table & Section Office mapping (consumer_number -> section office).

Also provides:
- Consumer list/save/delete/CSV-import functions (only Supervising Officer `admin` mutates).
- Public read-only consumer lookup by consumer_number.
- Public read-only complaint status lookup for follow-up calls (`/complaints/status`).

No linemen, WhatsApp or rewards logic here (intentionally excluded for this version).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .db_backend import MySQLConfig, clean_str, open_db_conn

CONSUMERS_DDL_SQLITE = """
CREATE TABLE IF NOT EXISTS consumers (
    consumer_number TEXT PRIMARY KEY,
    consumer_name TEXT NOT NULL DEFAULT '',
    section_office_id INTEGER NOT NULL,
    area TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consumers_office ON consumers(section_office_id);
"""

CONSUMERS_DDL_MYSQL = """
CREATE TABLE IF NOT EXISTS consumers (
    consumer_number VARCHAR(32) PRIMARY KEY,
    consumer_name VARCHAR(255) NOT NULL DEFAULT '',
    section_office_id INT NOT NULL,
    area VARCHAR(255) NOT NULL DEFAULT '',
    phone VARCHAR(32) NOT NULL DEFAULT '',
    is_demo TINYINT(1) NOT NULL DEFAULT 0,
    created_at VARCHAR(40) NOT NULL,
    KEY idx_consumers_office (section_office_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

# Per-office demo consumer areas (aligned with DEMO_SECTION_OFFICES in officer_db.py).
DEMO_OFFICE_AREAS: dict[int, list[str]] = {
    1: ["Thalassery North", "Logeshwaram", "Neerkunnam", "Palayam"],
    2: ["Thalassery South", "Dharmadam", "Chokli Road", "Pokkunnu"],
    3: ["Tellicherry Town", "Beach Road", "Fort Road", "Seaport"],
    4: ["Anjarakandy", "Kannavam", "Mambalam"],
    5: ["Pinarayi", "Keezhallur", "Kadirur"],
    6: ["Peravoor", "Kanichar Road", "Koottupuzha Road"],
}


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def demo_consumer_number(office_id: int, seq: int) -> str:
    """Clean 10-digit demo consumer numbers, e.g. 6000100001..6000100010 for SEC-01."""
    cn = f"600{int(office_id):02d}{int(seq):05d}"
    assert len(cn) == 10, cn
    return cn


def to_ascii_digits(text: Any) -> str:
    """Convert Malayalam/Arabic-Indic/Devanagari numerals (e.g. '൬൦൦') to ASCII '0'-'9'."""
    out = []
    for ch in str(text or ""):
        if "0" <= ch <= "9":
            out.append(ch)
        else:
            try:
                d = unicodedata.digit(ch)
                if 0 <= d <= 9:
                    out.append(str(d))
                    continue
            except (TypeError, ValueError):
                pass
            out.append(ch)
    return "".join(out)


def normalize_consumer_number(cn: Any) -> str:
    s = to_ascii_digits(clean_str(cn))
    # Remove spaces and hyphens that voice users sometimes put between groups of digits.
    return re.sub(r"[\s\-]", "", s).strip()


def normalize_phone_key(phone: Any) -> str:
    digits = re.sub(r"\D", "", to_ascii_digits(phone))
    if len(digits) >= 10:
        return digits[-10:]
    return digits


def office_candidates_for_number(cn: Any) -> tuple[str, str]:
    raw = clean_str(cn)
    compact = normalize_consumer_number(cn)
    return (compact or raw, raw or compact)


def ensure_consumers_schema(conn: Any) -> None:
    if getattr(conn, "is_mysql", False):
        conn.execute(CONSUMERS_DDL_MYSQL)
    else:
        conn.executescript(CONSUMERS_DDL_SQLITE)


def seed_demo_consumers(conn: Any) -> int:
    """Insert 60 demo consumers (10 per demo section office) without overwriting existing ones."""
    now = _utc_now()
    inserted = 0
    for oid in range(1, 7):
        areas = DEMO_OFFICE_AREAS.get(oid, [f"Demo Area {oid}"])
        for seq in range(1, 11):
            cn = demo_consumer_number(oid, seq)
            area = areas[(seq - 1) % len(areas)]
            phone = f"94400{oid}{seq:04d}"
            cur = conn.execute(
                "INSERT OR IGNORE INTO consumers (consumer_number, consumer_name, section_office_id, area, phone, is_demo, created_at) VALUES (?,?,?,?,?,1,?)",
                (cn, f"Demo Consumer {oid}-{seq:02d}", oid, area, phone, now),
            )
            inserted += max(0, int(cur.rowcount or 0))
    return inserted


def init_consumers(target: Any) -> None:
    with open_db_conn(target) as conn:
        ensure_consumers_schema(conn)
        seed_demo_consumers(conn)


def lookup_office_id_for_consumer_conn(conn: Any, consumer_number: Any) -> int | None:
    """Resolve which section office a consumer number belongs to (from `consumers` master table)."""
    p1, p2 = office_candidates_for_number(consumer_number)
    if not p1 and not p2:
        return None
    r = conn.execute(
        "SELECT section_office_id FROM consumers WHERE consumer_number=? OR consumer_number=? LIMIT 1",
        (p1, p2),
    ).fetchone()
    if r is None or r["section_office_id"] is None:
        return None
    return int(r["section_office_id"])


def lookup_office_id_for_phone_conn(conn: Any, phone: Any) -> int | None:
    """Resolve section office from `consumers` table by registered callback phone number."""
    key = normalize_phone_key(phone)
    if len(key) < 8:
        return None
    rows = conn.execute("SELECT phone, section_office_id FROM consumers WHERE phone IS NOT NULL").fetchall()
    for r in rows:
        ph = r["phone"]
        soid = r["section_office_id"]
        if ph and soid is not None and normalize_phone_key(ph) == key:
            return int(soid)
    return None


def resolve_section_office_for_fields(
    conn: Any,
    *,
    consumer_number: Any = "",
    location: Any = "",
    description: Any = "",
    contact_number: Any = "",
) -> tuple[int | None, str]:
    """Single shared resolver so new complaints and 'Auto-route Unassigned' behave identically.

    Priority order:
      1. consumer_number in `consumers` master table -> its section_office_id
      2. contact_number (caller phone) registered in `consumers.phone` -> that office
      3. location keywords (English + Malayalam) -> matching office
      4. description keywords (if area mentioned inside complaint text) -> matching office
      5. Unassigned Pool (section_office_id = NULL) — complaint is still saved (never rejected).
    """
    cn = clean_str(consumer_number)
    if cn:
        try:
            oid = lookup_office_id_for_consumer_conn(conn, cn)
            if oid is not None:
                return oid, "consumer_number"
        except Exception:
            pass

    ph = clean_str(contact_number)
    if ph:
        try:
            oid = lookup_office_id_for_phone_conn(conn, ph)
            if oid is not None:
                return oid, "consumer_phone"
        except Exception:
            pass

    try:
        from .officer_db import suggest_office_for_location
        loc_txt = clean_str(location)
        if loc_txt:
            oid = suggest_office_for_location(conn, loc_txt)
            if oid is not None:
                return oid, "location"
        desc_txt = clean_str(description)
        if desc_txt:
            oid = suggest_office_for_location(conn, desc_txt)
            if oid is not None:
                return oid, "description_area"
    except Exception:
        pass

    return None, "unassigned"


def route_unassigned_complaints(target: Any, actor_name: str = "admin") -> dict[str, Any]:
    """Move existing Unassigned Pool complaints (section_office_id IS NULL) into their matching section office."""
    now = _utc_now()
    routed = 0
    details: list[dict[str, Any]] = []
    with open_db_conn(target) as conn:
        rows = conn.execute(
            "SELECT id, complaint_id, status, consumer_number, contact_number, location, description FROM complaints WHERE section_office_id IS NULL ORDER BY id ASC"
        ).fetchall()
        for r in rows:
            oid, source = resolve_section_office_for_fields(
                conn,
                consumer_number=r["consumer_number"],
                location=r["location"],
                description=r["description"],
                contact_number=r["contact_number"],
            )
            if oid is None:
                continue
            conn.execute("UPDATE complaints SET section_office_id=?, updated_at=? WHERE id=?", (oid, now, int(r["id"])))
            try:
                conn.execute(
                    "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, old_office_id, new_office_id, remark, changed_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (r["complaint_id"], r["status"], r["status"], None, oid, f"Auto-routed to section office ({source})", actor_name, now),
                )
            except Exception:
                pass
            routed += 1
            if len(details) < 50:
                details.append({"complaint_id": r["complaint_id"], "section_office_id": oid, "matched_by": source})
    return {
        "ok": True,
        "checked": len(rows),
        "routed": routed,
        "still_unassigned": len(rows) - routed,
        "details": details,
    }


def _office_maps(conn: Any) -> tuple[dict[int, dict[str, Any]], dict[int, str]]:
    rows = conn.execute("SELECT id, code, name FROM section_offices ORDER BY id").fetchall()
    by_id: dict[int, dict[str, Any]] = {}
    code_to_id: dict[int, str] = {}
    for r in rows:
        by_id[int(r["id"])] = {"id": int(r["id"]), "code": r["code"], "name": r["name"]}
        code_to_id[int(r["id"])] = str(r["code"])
    return by_id, code_to_id


def _consumer_public(r: Any, by_id: dict[int, dict[str, Any]]) -> dict[str, Any]:
    oid = int(r["section_office_id"])
    off = by_id.get(oid, {"code": f"SEC-0{oid}", "name": f"Office {oid}"})
    return {
        "consumer_number": r["consumer_number"],
        "consumer_name": r["consumer_name"] or "",
        "section_office_id": oid,
        "section_office_code": off["code"],
        "section_office_name": off["name"],
        "area": r["area"] or "",
        "phone": r["phone"] or "",
        "is_demo": int(r["is_demo"] or 0),
        "created_at": r["created_at"] or "",
    }


def public_lookup_consumer(target: Any, consumer_number: Any) -> dict[str, Any]:
    p1, p2 = office_candidates_for_number(consumer_number)
    with open_db_conn(target) as conn:
        by_id, code_to_id = _office_maps(conn)
        row = None
        if p1 or p2:
            row = conn.execute(
                "SELECT * FROM consumers WHERE consumer_number=? OR consumer_number=? LIMIT 1",
                (p1 or p2, p2 or p1),
            ).fetchone()
        if row is None:
            return {
                "ok": True,
                "found": False,
                "consumer_number": clean_str(consumer_number),
                "message_for_caller": "I could not find this consumer number in the registered consumer list. Please check the consumer number and tell me again.",
            }
        info = _consumer_public(row, by_id)
        info.pop("phone", None)
        info.pop("is_demo", None)
        code = info["section_office_code"]
        short_name = str(info["section_office_name"]).replace(" Demo Section", "").strip()
        info["ok"] = True
        info["found"] = True
        info["section_office_short_name"] = short_name
        info["message_for_caller"] = (
            f"Consumer number {info['consumer_number']} belongs to {short_name} section office ({code})."
        )
        return info


def list_for_officer(
    target: Any,
    user: dict[str, Any],
    *,
    office_id: Any = None,
    q: str = "",
    limit: int = 1000,
) -> dict[str, Any]:
    limit = max(1, min(int(limit or 1000), 5000))
    is_super = user.get("role") == "super_admin"
    my_office = int(user["section_office_id"]) if user.get("section_office_id") is not None else -1

    where: list[str] = []
    params: list[Any] = []
    if not is_super:
        # Section officers always see ONLY their own office's consumers (enforced here in SQL).
        where.append("c.section_office_id=?")
        params.append(my_office)
    elif office_id is not None and str(office_id).strip() != "":
        try:
            oid = int(office_id)
            where.append("c.section_office_id=?")
            params.append(oid)
        except (TypeError, ValueError):
            pass

    q_clean = (q or "").strip()
    if q_clean:
        like = f"%{q_clean}%"
        where.append("(c.consumer_number LIKE ? OR c.consumer_name LIKE ? OR c.area LIKE ? OR c.phone LIKE ?)")
        params.extend([like, like, like, like])

    sql = "SELECT c.* FROM consumers c"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY c.section_office_id ASC, c.consumer_number ASC LIMIT ?"
    params.append(limit)

    with open_db_conn(target) as conn:
        by_id, code_to_id = _office_maps(conn)
        rows = conn.execute(sql, params).fetchall()
        items = [_consumer_public(r, by_id) for r in rows]
        counts_rows = conn.execute("SELECT section_office_id, COUNT(*) AS n FROM consumers GROUP BY section_office_id").fetchall()
        counts = {int(r["section_office_id"]): int(r["n"]) for r in counts_rows}

    # Demo cheat-sheet numbers per visible office:
    visible_offices = sorted(by_id.keys()) if is_super else [my_office]
    demo_sheet = []
    for oid in visible_offices:
        off = by_id.get(oid)
        if not off:
            continue
        demo_sheet.append({
            "office_id": oid,
            "code": off["code"],
            "name": off["name"],
            "numbers": [demo_consumer_number(oid, seq) for seq in range(1, 11)],
        })

    return {
        "ok": True,
        "count": len(items),
        "counts_by_office": {str(k): v for k, v in counts.items()},
        "consumers": items,
        "demo_consumer_sheet": demo_sheet,
    }


def _clean_consumer_row_fields(body: dict[str, Any]) -> tuple[str, str, Any, str, str]:
    cn = normalize_consumer_number(body.get("consumer_number") or body.get("consumerNumber") or body.get("consumer_no"))
    name = clean_str(body.get("consumer_name") or body.get("consumerName") or body.get("name"))[:200]
    off_val = body.get("section_office_id", body.get("section_office", body.get("office_id", body.get("office"))))
    area = clean_str(body.get("area") or body.get("location") or body.get("address"))[:200]
    raw_ph = clean_str(body.get("phone") or body.get("contact_number"))
    pkey = normalize_phone_key(raw_ph)
    phone = (pkey if len(pkey) >= 8 else to_ascii_digits(raw_ph))[:32]
    return cn, name, off_val, area, phone


def _resolve_office_id_value(off_val: Any, by_id: dict[int, dict[str, Any]]) -> int | None:
    s = clean_str(off_val)
    if not s:
        return None
    # Direct integer 1..6
    if re.fullmatch(r"\d{1,2}", s):
        iv = int(s)
        if iv in by_id:
            return iv
    # Codes like SEC-01 / sec2
    m = re.search(r"(\d{1,2})", s.upper()) if s.upper().startswith("SEC") else None
    if m:
        iv = int(m.group(1))
        if iv in by_id:
            return iv
    # Match by office name or code fragment ("Thalassery South", "Thalassery South Demo Section", "SEC-02")
    sl = s.lower()
    for oid, off in by_id.items():
        full = str(off["name"]).lower()
        short = full.replace(" demo section", "").strip()
        if sl in (str(off["code"]).lower(), full, short):
            return oid
    for oid, off in by_id.items():
        short = str(off["name"]).lower().replace(" demo section", "").strip()
        if short and (short in sl or sl in short):
            return oid
    return None


def save_consumer_conn(conn: Any, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    by_id, _ = _office_maps(conn)
    cn, name, off_val, area, phone = _clean_consumer_row_fields(body)
    if not cn or len(cn) > 32 or not re.fullmatch(r"[A-Za-z0-9]+", cn):
        return 400, {"ok": False, "error": "consumer_number must be 1-32 letters/digits (spaces/hyphens allowed)."}
    oid = _resolve_office_id_value(off_val, by_id)
    if oid is None:
        return 400, {"ok": False, "error": "Provide a valid section_office_id (1 to 6) or section office code like SEC-02."}

    now = _utc_now()
    existing = conn.execute("SELECT consumer_number, is_demo FROM consumers WHERE consumer_number=?", (cn,)).fetchone()
    if existing is not None:
        is_demo = int(existing["is_demo"] or 0)
        # If admin explicitly changes name/office/area, it's still fine to keep original demo flag as stored:
        conn.execute(
            "UPDATE consumers SET consumer_name=?, section_office_id=?, area=?, phone=? WHERE consumer_number=?",
            (name, oid, area, phone, cn),
        )
        action = "updated"
    else:
        is_demo = 1 if body.get("is_demo") else 0
        conn.execute(
            "INSERT INTO consumers (consumer_number, consumer_name, section_office_id, area, phone, is_demo, created_at) VALUES (?,?,?,?,?,?,?)",
            (cn, name, oid, area, phone, is_demo, now),
        )
        action = "created"
    by_id2, _ = _office_maps(conn)
    row = conn.execute("SELECT * FROM consumers WHERE consumer_number=?", (cn,)).fetchone()
    return 200, {"ok": True, "action": action, "consumer": _consumer_public(row, by_id2)}


def save_consumer(target: Any, user: dict[str, Any], body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if user.get("role") != "super_admin":
        return 403, {"ok": False, "error": "Only the Supervising Officer (admin) can add or edit consumers."}
    with open_db_conn(target) as conn:
        ensure_consumers_schema(conn)
        return save_consumer_conn(conn, body)


def import_consumers(target: Any, user: dict[str, Any], rows: Any) -> tuple[int, dict[str, Any]]:
    if user.get("role") != "super_admin":
        return 403, {"ok": False, "error": "Only the Supervising Officer (admin) can import consumers."}
    if not isinstance(rows, list) or not rows:
        return 400, {"ok": False, "error": "Send a non-empty list of consumer rows to import."}
    if len(rows) > 10000:
        return 400, {"ok": False, "error": "Import up to 10,000 consumers at one time."}

    created = updated = skipped = 0
    errors: list[str] = []
    with open_db_conn(target) as conn:
        ensure_consumers_schema(conn)
        for idx, item in enumerate(rows, 1):
            if not isinstance(item, dict):
                skipped += 1
                if len(errors) < 10:
                    errors.append(f"Row {idx}: not an object.")
                continue
            code, res = save_consumer_conn(conn, item)
            if code == 200:
                if res.get("action") == "created":
                    created += 1
                else:
                    updated += 1
            else:
                skipped += 1
                if len(errors) < 10:
                    errors.append(f"Row {idx}: {res.get('error')}")
    return 200, {"ok": True, "created": created, "updated": updated, "skipped": skipped, "errors": errors}


def delete_consumer(target: Any, user: dict[str, Any], consumer_number: Any) -> tuple[int, dict[str, Any]]:
    if user.get("role") != "super_admin":
        return 403, {"ok": False, "error": "Only the Supervising Officer (admin) can delete consumers."}
    cn = normalize_consumer_number(consumer_number)
    with open_db_conn(target) as conn:
        cur = conn.execute("DELETE FROM consumers WHERE consumer_number=?", (cn,))
        return 200, {"ok": True, "deleted": int(cur.rowcount or 0) > 0, "note": "Deleting a consumer master record never deletes already logged complaints."}


def sample_consumer_for_office(target: Any, office_id: int) -> str:
    with open_db_conn(target) as conn:
        r = conn.execute("SELECT consumer_number FROM consumers WHERE section_office_id=? ORDER BY consumer_number LIMIT 1", (int(office_id),)).fetchone()
        if r is not None:
            return str(r["consumer_number"])
    return demo_consumer_number(int(office_id), 1)


# ---------------- Follow-up status lookup (Samvaad in-call read-only tool) ----------------

STATUS_SPEAK_INFO: dict[str, tuple[str, str]] = {
    "registered": ("Registered", "It is registered and is with the Section Office queue."),
    "assigned": ("Assigned", "It has been assigned by the Section Office."),
    "in_progress": ("In Progress", "Work on it is currently in progress."),
    "resolved": ("Resolved", "It has been marked as resolved by the Section Officer."),
    "closed": ("Closed", "It has been closed after resolution."),
}


def _clean_ref(value: Any) -> str:
    s = clean_str(value).upper().strip()
    # Normalise voice extraction variants like "KSEB 10015" or "kseb10015" -> "KSEB-10015":
    m = re.match(r"^KSEB[\s\-]*(\d+)$", s)
    if m:
        return f"KSEB-{m.group(1)}"
    return s


def _build_found_status(row: Any, by_id: dict[int, dict[str, Any]], consumer_lookup_used: bool) -> dict[str, Any]:
    status = str(row["status"] or "registered")
    label, spoken_line = STATUS_SPEAK_INFO.get(status, (status.replace("_", " ").title(), f"The current status is {status}."))
    ref = str(row["complaint_id"])
    cat = str(row["complaint_category"] or "electricity complaint")
    soid = row["section_office_id"]
    off_name = ""
    off_code = ""
    if soid is not None and int(soid) in by_id:
        off_name = str(by_id[int(soid)]["name"])
        off_code = str(by_id[int(soid)]["code"])
    off_short = off_name.replace(" Demo Section", "").strip() if off_name else "the relevant"

    msg = f"Your complaint {ref} for {cat} — {spoken_line} " + (
        f"It is handled by {off_short} section office." if off_name else "It is currently in the unassigned section office pool."
    )
    out = {
        "ok": True,
        "found": True,
        "complaint_id": ref,
        "ref_number": ref,
        "status": status,
        "status_label": label,
        "message_for_caller": msg,
        "consumer_number": row["consumer_number"] or "",
        "complaint_category": row["complaint_category"] or "",
        "description": row["description"] or "",
        "location": row["location"] or "",
        "section_office_id": int(soid) if soid is not None else None,
        "section_office_code": off_code,
        "section_office_name": off_name,
        "created_at": row["created_at"] or "",
        "updated_at": row["updated_at"] or "",
        "matched_by": "consumer_number" if consumer_lookup_used else "ref_number",
    }
    return out


def lookup_status_for_caller(target: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Find a complaint for a follow-up call by ref number OR by consumer number.

    Always returns dict for HTTP 200 (found=False when nothing matched) so Samvaad's LLM
    speaks a polite message instead of treating non-200 tool errors as failures.
    """
    ref_raw = (
        data.get("ref_number")
        or data.get("complaint_id")
        or data.get("ref")
        or data.get("reference_number")
        or data.get("ticket_id")
        or ""
    )
    cn_raw = data.get("consumer_number") or data.get("consumer_no") or data.get("consumerNo") or ""

    ref = _clean_ref(ref_raw)
    digits_only = ""
    if ref and ref.replace("KSEB", "").strip("-").isdigit():
        digits_only = ref.replace("KSEB", "").strip("-")

    with open_db_conn(target) as conn:
        by_id, _ = _office_maps(conn)
        if ref:
            # Match exact normalized ref, raw uppercase, or digits-only (supports "10015" -> KSEB-10015):
            r1 = ref
            r2 = f"KSEB-{digits_only}" if digits_only else ref
            row = conn.execute(
                "SELECT * FROM complaints WHERE UPPER(complaint_id)=? OR complaint_id=? LIMIT 1",
                (r1, r2),
            ).fetchone()
            if row is None and digits_only:
                row = conn.execute(
                    "SELECT * FROM complaints WHERE UPPER(complaint_id)=? LIMIT 1",
                    (f"KSEB-{digits_only}",),
                ).fetchone()
            if row is not None:
                return _build_found_status(row, by_id, consumer_lookup_used=False)

        if cn_raw:
            p1, p2 = office_candidates_for_number(cn_raw)
            rows = conn.execute(
                "SELECT * FROM complaints WHERE consumer_number=? OR consumer_number=? ORDER BY id DESC LIMIT 5",
                (p1, p2),
            ).fetchall()
            if rows:
                main = _build_found_status(rows[0], by_id, consumer_lookup_used=True)
                main["recent_count_returned"] = len(rows)
                if len(rows) > 1:
                    main["message_for_caller"] += f" (Showing your most recent of {len(rows)} complaints found for this consumer number.)"
                main["recent_complaints"] = [
                    {
                        "complaint_id": r["complaint_id"],
                        "status": r["status"],
                        "status_label": STATUS_SPEAK_INFO.get(str(r["status"]), (str(r["status"]), ""))[0],
                        "complaint_category": r["complaint_category"] or "",
                        "created_at": r["created_at"] or "",
                    }
                    for r in rows
                ]
                return main

    label_what = f"{ref}" if ref else (f"consumer number {clean_str(cn_raw)}" if cn_raw else "")
    msg = (
        f"I could not find a complaint with reference number {ref}. Please tell me the reference number or consumer number again."
        if ref
        else (
            f"I could not find any complaint for consumer number {clean_str(cn_raw)}. Please check and tell me again."
            if cn_raw
            else "Please give me your complaint reference number, like KSEB followed by its digits."
        )
    )
    return {
        "ok": True,
        "found": False,
        "complaint_id": ref or "",
        "ref_number": ref or "",
        "status": None,
        "status_label": "Not found",
        "message_for_caller": msg,
    }
