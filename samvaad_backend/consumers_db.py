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
from .fuzzy_match import area_matches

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

# Per-office seeded consumer names — realistic Kerala names for the 60 seeded
# consumers (10 per section office, seq 1..10). Numbers, areas and phones are
# unchanged; only the display names are real names instead of "Demo Consumer X-YY".
SEEDED_CONSUMER_NAMES: dict[int, list[str]] = {
    1: ["Sajeev Kumar K.", "Fathima Suhara P.", "Rajesh Kumar V.", "Sunitha Devi M.", "Abdul Rasheed T.",
        "Manoj Kumar N.", "Priya Lakshmi S.", "Muhammed Shafi K.", "Anitha Kumari R.", "Vinod Kumar P."],
    2: ["Suresh Babu K.", "Naseema Beevi A.", "Deepak Raj M.", "Rema Devi P.", "Ibrahim Kutty H.",
        "Santosh Kumar V.", "Jayasree N.", "Riyaz Ahmed S.", "Mini Thomas G.", "Anil Kumar C."],
    3: ["Prakashan P.", "Safiya Beegum K.", "Haridasan T.", "Latha Kumari V.", "Muhammed Ashraf M.",
        "Geetha Devi R.", "Ajith Kumar N.", "Khadija Beevi S.", "Raveendran K.", "Sruthi Mohan P."],
    4: ["Baburaj K.V.", "Amina P.", "Vijayan P.", "Sindhu R.", "Salim T.",
        "Prasanna Kumari N.", "Joseph Mathew", "Sharmila Beevi A.", "Saji Kumar M.", "Divya Suresh"],
    5: ["Vijesh Kumar K.", "Ranjini P.", "Suresh Kumar A.", "Biju Thomas", "Shamna P.",
        "Ramesh Babu N.", "Kavitha Ravi", "Faizal Rahman K.", "Anupama S.", "Praveesh Kumar M."],
    6: ["Thomas George", "Jessy Mathew", "Shaji Joseph", "Mercy Thomas", "Binu Kurian",
        "Ani Joseph", "Reji Thomas", "Saly George", "Jomon K. Mathew", "Anju Thomas"],
}


def seeded_consumer_name(office_id: int, seq: int) -> str:
    """Real seeded consumer name for (office, seq), e.g. (5, 3) -> 'Suresh Kumar A.'."""
    names = SEEDED_CONSUMER_NAMES.get(int(office_id), [])
    if 1 <= int(seq) <= len(names):
        return names[int(seq) - 1]
    return f"Consumer {int(office_id)}-{int(seq):02d}"


# Per-office seeded consumer areas (aligned with DEMO_SECTION_OFFICES in officer_db.py).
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
    # Safety net for an existing `consumers` table created earlier without name/area/phone columns:
    try:
        cols = set(conn.table_columns("consumers"))
    except Exception:
        cols = set()
    is_my = getattr(conn, "is_mysql", False)
    defaults = {
        "consumer_name": "VARCHAR(255) NOT NULL DEFAULT ''" if is_my else "TEXT NOT NULL DEFAULT ''",
        "area": "VARCHAR(255) NOT NULL DEFAULT ''" if is_my else "TEXT NOT NULL DEFAULT ''",
        "phone": "VARCHAR(32) NOT NULL DEFAULT ''" if is_my else "TEXT NOT NULL DEFAULT ''",
    }
    for col, decl in defaults.items():
        if cols and col not in cols:
            try:
                conn.execute(f"ALTER TABLE consumers ADD COLUMN {col} {decl}")
            except Exception:
                pass


def seed_demo_consumers(conn: Any) -> int:
    """Insert the 60 seeded consumers (10 per section office) with real names,
    without overwriting existing ones. Also migrates existing databases: seeded
    rows still named "Demo Consumer ..." are renamed to their real seeded name
    (names edited manually are preserved)."""
    now = _utc_now()
    inserted = 0
    for oid in range(1, 7):
        areas = DEMO_OFFICE_AREAS.get(oid, [f"Area {oid}"])
        for seq in range(1, 11):
            cn = demo_consumer_number(oid, seq)
            area = areas[(seq - 1) % len(areas)]
            phone = f"94400{oid}{seq:04d}"
            cur = conn.execute(
                "INSERT OR IGNORE INTO consumers (consumer_number, consumer_name, section_office_id, area, phone, is_demo, created_at) VALUES (?,?,?,?,?,1,?)",
                (cn, seeded_consumer_name(oid, seq), oid, area, phone, now),
            )
            inserted += max(0, int(cur.rowcount or 0))
    # Real-name migration for existing databases (see docstring):
    for oid in range(1, 7):
        for seq in range(1, 11):
            cn = demo_consumer_number(oid, seq)
            row = conn.execute("SELECT consumer_name FROM consumers WHERE consumer_number=?", (cn,)).fetchone()
            if row is not None and clean_str(row["consumer_name"]).lower().startswith("demo consumer"):
                conn.execute("UPDATE consumers SET consumer_name=? WHERE consumer_number=?", (seeded_consumer_name(oid, seq), cn))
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
    section_office: Any = "",
    consumer_number: Any = "",
    location: Any = "",
    description: Any = "",
    contact_number: Any = "",
) -> tuple[int | None, str]:
    """Single shared resolver so new complaints and 'Auto-route Unassigned' behave identically.

    Priority order:
      1. `section_office` sent by the agent (the short name verified via
         POST /sections/verify, a code like "SEC-03", or a spoken section
         name) -> that office; unresolved text falls through, never rejects.
      2. consumer_number in `consumers` master table -> its section_office_id
      3. contact_number (caller phone) registered in `consumers.phone` -> that office
      4. location keywords (English + Malayalam) -> matching office
      5. description keywords (if area mentioned inside complaint text) -> matching office
      6. Unassigned Pool (section_office_id = NULL) — complaint is still saved (never rejected).
    """
    so = clean_str(section_office)
    if so:
        try:
            from .officer_db import resolve_office_id_for_section_text
            oid = resolve_office_id_for_section_text(conn, so)
            if oid is not None:
                return oid, "agent_section_office"
        except Exception:
            pass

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
        _cols = set()
        try:
            _cols = conn.table_columns("complaints")
        except Exception:
            _cols = set()
        _so_sel = "section_office" if "section_office" in _cols else "'' AS section_office"
        rows = conn.execute(
            f"SELECT id, complaint_id, status, consumer_number, contact_number, location, description, {_so_sel} FROM complaints WHERE section_office_id IS NULL ORDER BY id ASC"
        ).fetchall()
        for r in rows:
            oid, source = resolve_section_office_for_fields(
                conn,
                section_office=(r["section_office"] if "section_office" in r.keys() else ""),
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


def _public_consumer_entry(r: Any, by_id: dict[int, dict[str, Any]]) -> dict[str, Any]:
    cn = str(r["consumer_number"] or "")
    digits_cn = re.sub(r"\D", "", cn)
    ph = clean_str(r["phone"] or "")
    info = _consumer_public(r, by_id)
    code = info["section_office_code"]
    short_name = str(info["section_office_name"] or "").replace(" Demo Section", "").replace(" Section", "").strip()
    return {
        "consumer_number": cn,
        "last5": digits_cn[-5:] if len(digits_cn) >= 4 else "",
        "consumer_name": info["consumer_name"],
        "phone": ph,
        "phone_number": ph,
        "area": info["area"],
        "section_office_id": int(info["section_office_id"]),
        "section_office_code": code,
        "section_office_name": info["section_office_name"],
        "section_office_short_name": short_name,
        "created_at": info["created_at"],
    }


def _pick_first_nonempty(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        if k in data and data[k] is not None and clean_str(data[k]) != "":
            return clean_str(data[k])
    return ""


def public_lookup_consumer(target: Any, data: Any) -> dict[str, Any]:
    """Public validation lookup by FULL consumer number, LAST 5 digits (last5), or PHONE number.

    Accepts either a plain string (treated as consumer_number — short 4-6 digit values are matched by suffix)
    or a dict with any of: consumer_number, last5, phone (plus optional area/location to narrow matches).
    Always returns dict for HTTP 200 (never raises on missing fields).
    """
    if isinstance(data, dict):
        cn_raw = _pick_first_nonempty(data, ("consumer_number", "consumerNumber", "consumer_no"))
        last5_raw = _pick_first_nonempty(data, ("last5", "last_five", "last_5", "consumer_last5", "last5digits"))
        phone_raw = _pick_first_nonempty(data, ("phone", "phone_number", "contact_number", "contact_no", "mobile_number", "mobile"))
        area_raw = _pick_first_nonempty(data, ("area", "location", "place", "locality"))
    else:
        cn_raw, last5_raw, phone_raw, area_raw = clean_str(data), "", "", ""

    cn_digits = re.sub(r"\D", "", to_ascii_digits(cn_raw))
    l5_digits = re.sub(r"\D", "", to_ascii_digits(last5_raw))
    ph_key = normalize_phone_key(phone_raw)

    # Determine lookup mode(s):
    suffix = ""
    matched_by = ""
    if l5_digits:
        suffix = l5_digits[-5:]
        matched_by = "last5"
    elif cn_digits and 4 <= len(cn_digits) <= 6:
        # Someone passed just the last 4-6 digits inside consumer_number (e.g. "00003"):
        suffix = cn_digits[-5:]
        matched_by = "last5"

    exact_cn_pair: tuple[str, str] | None = None
    if cn_raw and not suffix:
        p1, p2 = office_candidates_for_number(cn_raw)
        exact_cn_pair = (p1 or p2, p2 or p1)
        matched_by = "consumer_number" if not matched_by else f"{matched_by}+consumer_number"
    elif suffix and cn_digits and len(cn_digits) > 6:
        # Full consumer_number was ALSO given along with last5 -> exact match wins on consumer_number:
        p1, p2 = office_candidates_for_number(cn_raw)
        exact_cn_pair = (p1 or p2, p2 or p1)
        suffix = ""
        matched_by = "consumer_number"

    use_phone = bool(ph_key and len(ph_key) >= 8)
    if use_phone and not matched_by:
        matched_by = "phone"
    elif use_phone and "phone" not in matched_by:
        matched_by = f"{matched_by}+phone"

    has_identity_filter = bool(exact_cn_pair is not None or suffix or use_phone)
    with open_db_conn(target) as conn:
        by_id, _ = _office_maps(conn)

        if not has_identity_filter:
            msg = (
                "Please give me your full consumer number, or the last 5 digits of your consumer number, or your registered phone number."
                if not area_raw
                else "Please give me your full consumer number, its last 5 digits, or your phone number along with the area so I can find you."
            )
            return {
                "ok": True, "found": False, "verified": False, "multiple_matches": False,
                "match_count": 0, "matched_by": "", "consumer_number": "",
                "message_for_caller": msg,
            }

        rows = conn.execute("SELECT * FROM consumers ORDER BY id ASC LIMIT 10000" if "id" in conn.table_columns("consumers") else "SELECT * FROM consumers ORDER BY consumer_number ASC LIMIT 10000").fetchall()
        candidates = []
        for r in rows:
            rcn = re.sub(r"\s|-", "", clean_str(r["consumer_number"]))
            if exact_cn_pair is not None:
                p1, p2 = exact_cn_pair
                raw_stored = clean_str(r["consumer_number"])
                if raw_stored not in (p1, p2) and normalize_consumer_number(rcn) != normalize_consumer_number(p1):
                    continue
            if suffix and not rcn.endswith(suffix):
                continue
            if use_phone:
                rphone_key = normalize_phone_key(r["phone"])
                if not rphone_key or rphone_key != ph_key:
                    continue
            candidates.append(r)

        # Optional area filter to help narrow down last-5-digit collisions (e.g. multiple areas share 00003):
        area_trim = clean_str(area_raw).strip()
        if area_trim and len(candidates) > 1:
            area_office_id = None
            try:
                from .officer_db import suggest_office_for_location
                area_office_id = suggest_office_for_location(conn, area_trim)
            except Exception:
                area_office_id = None
            a_low = area_trim.lower()
            narrowed = []
            for r in candidates:
                r_area = str(r["area"] or "").lower()
                # Exact substring OR fuzzy area match (caller may mispronounce the
                # locality, e.g. "Lokeshwaram" for stored "Logeshwaram") OR office match:
                if (a_low and a_low in r_area) or area_matches(area_trim, r["area"]) or (area_office_id is not None and int(r["section_office_id"]) == int(area_office_id)):
                    narrowed.append(r)
            if narrowed:
                candidates = narrowed

        count = len(candidates)
        entries = [_public_consumer_entry(r, by_id) for r in candidates[:20]]

        if count == 1:
            one = entries[0]
            out = {
                "ok": True,
                "found": True,
                "verified": True,
                "multiple_matches": False,
                "match_count": 1,
                "matched_by": matched_by,
            }
            out.update(one)
            nm = one["consumer_name"] or "registered consumer"
            ar = one["area"] or one["section_office_short_name"]
            out["message_for_caller"] = (
                f"Consumer confirmed: consumer name is {nm}, area {ar}, under {one['section_office_short_name']} section office "
                f"(consumer number {one['consumer_number']})."
            )
            return out

        if count > 1:
            shown_names = ", ".join(sorted({e["consumer_name"] or e["consumer_number"] for e in entries[:5]}))
            return {
                "ok": True,
                "found": True,
                "verified": False,
                "multiple_matches": True,
                "match_count": count,
                "matched_by": matched_by,
                "matches": entries,
                "message_for_caller": (
                    f"I found {count} consumer connections matching that detail ({shown_names} and others). "
                    "Please tell me your full consumer number, your area or locality name, or your registered phone number so I can pick the exact consumer."
                ),
            }

        # Zero matches:
        if suffix:
            msg = f"I could not find any consumer number ending in {suffix} in the consumer list. Please tell me your full consumer number or your registered phone number."
        elif use_phone:
            msg = "I could not find this phone number in our consumer records. Please tell me your consumer number or the last 5 digits of your consumer number."
        else:
            msg = "I could not find this consumer number in the registered consumer list. Please check the consumer number and tell me again, or give me your phone number."
        return {
            "ok": True,
            "found": False,
            "verified": False,
            "multiple_matches": False,
            "match_count": 0,
            "matched_by": matched_by,
            "consumer_number": clean_str(cn_raw),
            "message_for_caller": msg,
        }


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
    # Match by office name or code fragment ("Thalassery South", "Thalassery South Section", "SEC-02")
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
    off_short = off_name.replace(" Demo Section", "").replace(" Section", "").strip() if off_name else "the relevant"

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
