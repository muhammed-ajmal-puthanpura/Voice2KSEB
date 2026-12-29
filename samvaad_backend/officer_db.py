"""Section Officer dashboard DB: section offices, users, login sessions, scoped search & updates.

Standalone inside `samvaad_backend/` — stdlib only, safe to run on an existing SQLite file from
earlier runs (adds new columns with ALTER TABLE only when missing; never drops old rows).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .category_map import CATEGORY_GROUPS, STANDARD_CATEGORIES, category_like_patterns as _category_like_patterns
from .db_backend import DB_LOCK, clean_str, is_mysql, open_db_conn
from .fuzzy_match import fuzzy_ratio, fuzzy_threshold, normalize_name

ALLOWED_STATUSES: dict[str, str] = {
    "registered": "Registered (New)",
    "assigned": "Assigned to Staff",
    "in_progress": "In Progress",
    "resolved": "Resolved",
    "closed": "Closed",
    "cancelled": "Cancelled",
}

# Specific area/locality names -> section office (English + Malayalam + common spelling variants).
# Checked FIRST so locality names like Dharmadam, Logeshwaram, Pinarayi win over generic "Thalassery".
SPECIFIC_AREA_KEYWORDS: dict[int, list[str]] = {
    1: [  # SEC-01 Thalassery North
        "thalassery north", "tellicherry north", "north thalassery", "logeshwaram", "logeswaram",
        "neerkunnam", "palayam",
        "തലശ്ശേരി വടക്ക്", "വടക്ക് തലശ്ശേരി", "തലശ്ശേരി നോർത്ത്", "തലശ്ശേരി നോര്ത്ത്",
        "ലോഗേശ്വരം", "നീർക്കുന്നം", "പാളയം", "പാലയം",
    ],
    2: [  # SEC-02 Thalassery South
        "thalassery south", "tellicherry south", "south thalassery", "dharmadam", "chokli", "pokkunnu", "pokunnu",
        "തലശ്ശേരി തെക്ക്", "തെക്ക് തലശ്ശേരി", "തലശ്ശേരി സൗത്ത്", "തലശ്ശേരി സൌത്ത്",
        "ധർമ്മാടം", "ധർമദം", "ധർമ്മടം", "ചോക്ലി", "പൊക്കുന്ന്", "പൊക്കുന്",
    ],
    3: [  # SEC-03 Tellicherry Seaport (specific roads/landmarks & town label)
        "tellicherry seaport", "thalassery seaport", "seaport", "port road", "beach road", "fort road",
        "tellicherry town", "thalassery town",
        "തലശ്ശേരി നഗരം", "തലശ്ശേരി ടൗൺ", "തലശ്ശേരി ടവ്വ്ൻ", "തലശ്ശേരി കോട്ട", "കോട്ട റോഡ്", "ബീച്ച് റോഡ്", "ഫോർട്ട് റോഡ്", "സീപോർട്ട്",
    ],
    4: [  # SEC-04 Anjarakandy
        "anjarakandy", "anjara kandy", "kannavam", "mambalam", "anjara",
        "അഞ്ചരക്കണ്ടി", "ആഞ്ചരക്കണ്ടി", "കണ്ണവം", "മാമ്പലം", "മമ്പലം",
    ],
    5: [  # SEC-05 Pinarayi
        "pinarayi", "pinnarayi", "keezhallur", "kizhallur", "kadirur",
        "പിന്നറായി", "കീഴല്ലൂർ", "കീഴല്ലുര്", "കാദിരൂർ", "കാദിരൂര്",
    ],
    6: [  # SEC-06 Peravoor
        "peravoor", "peravor", "kanichar", "koottupuzha",
        "പേരാവൂർ", "പേരാവൂര്", "കാനിച്ചാർ", "കൂട്ടുപുഴ",
    ],
}

# General town/city names checked ONLY after no specific locality matched:
# Plain "Thalassery" / "Tellicherry" / "തലശ്ശേരി" -> SEC-03 (Thalassery/Tellicherry Town, per its area_text).
GENERIC_AREA_KEYWORDS: dict[int, list[str]] = {
    3: ["thalassery", "tellicherry", "തലശ്ശേരി", "തലശേരി", "തലശെരി", "തെലിച്ചേരി"],
}

DEMO_SECTION_OFFICES: list[dict[str, Any]] = [
    {
        "id": 1, "code": "SEC-01", "name": "Thalassery North Section", "username": "sec1",
        "area_text": "Thalassery North, Logeshwaram, Neerkunnam, Palayam",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[1]),
    },
    {
        "id": 2, "code": "SEC-02", "name": "Thalassery South Section", "username": "sec2",
        "area_text": "Thalassery South, Dharmadam, Chokli Road, Pokkunnu",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[2]),
    },
    {
        "id": 3, "code": "SEC-03", "name": "Tellicherry Seaport Section", "username": "sec3",
        "area_text": "Tellicherry / Thalassery Town, Beach Road, Fort Road, Seaport",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[3]) + list(GENERIC_AREA_KEYWORDS[3]),
    },
    {
        "id": 4, "code": "SEC-04", "name": "Anjarakandy Section", "username": "sec4",
        "area_text": "Anjarakandy, Kannavam, Mambalam",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[4]),
    },
    {
        "id": 5, "code": "SEC-05", "name": "Pinarayi Section", "username": "sec5",
        "area_text": "Pinarayi, Keezhallur, Kadirur",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[5]),
    },
    {
        "id": 6, "code": "SEC-06", "name": "Peravoor Section", "username": "sec6",
        "area_text": "Peravoor, Kanichar Road, Koottupuzha Road",
        "keywords": list(SPECIFIC_AREA_KEYWORDS[6]),
    },
]

OFFICER_DDL = """
CREATE TABLE IF NOT EXISTS section_offices (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    area_text TEXT NOT NULL DEFAULT '',
    keywords_json TEXT NOT NULL DEFAULT '[]',
    is_demo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS officer_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('super_admin', 'section_officer')),
    section_office_id INTEGER,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS officer_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS complaint_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT,
    old_office_id INTEGER,
    new_office_id INTEGER,
    remark TEXT NOT NULL DEFAULT '',
    changed_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_csh_complaint ON complaint_status_history(complaint_id, id);
"""

EXTRA_COMPLAINT_COLUMNS = {
    "section_office_id": "INTEGER",
    "section_office": "TEXT",
    "assigned_to_name": "TEXT NOT NULL DEFAULT ''",
    "remarks": "TEXT NOT NULL DEFAULT ''",
    "updated_at": "TEXT",
}

EXTRA_COMPLAINT_COLUMNS_MYSQL = {
    "section_office_id": "INT",
    "section_office": "VARCHAR(255)",
    "assigned_to_name": "VARCHAR(120) NOT NULL DEFAULT ''",
    "remarks": "VARCHAR(1000) NOT NULL DEFAULT ''",
    "updated_at": "VARCHAR(40) NULL",
}


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _open(db_path: Any) -> Iterator[Any]:
    with open_db_conn(db_path) as conn:
        yield conn


def _hash_password(password: str, salt_hex: str | None = None) -> str:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 80_000)
    return f"{salt.hex()}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, _ = stored.split("$", 1)
    except ValueError:
        return False
    cand = _hash_password(password, salt_hex)
    return hmac.compare_digest(cand, stored)


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def init_officer_db(db_path: Any) -> None:
    from .consumers_db import ensure_consumers_schema, seed_demo_consumers
    from .db_backend import ensure_mysql_core_tables
    from .maintenance_db import ensure_maintenance_schema

    with DB_LOCK:
        with _open(db_path) as conn:
            if is_mysql(db_path):
                ensure_mysql_core_tables(conn)
                ensure_consumers_schema(conn)
                # scheduled_maintenance references section_offices + officer_users (created above):
                ensure_maintenance_schema(conn)
            else:
                conn.executescript(OFFICER_DDL)
                ensure_consumers_schema(conn)
                ensure_maintenance_schema(conn)
            # Safe migration for existing `complaints` tables created before the officer dashboard:
            cols = conn.table_columns("complaints")
            col_map = EXTRA_COMPLAINT_COLUMNS_MYSQL if is_mysql(db_path) else EXTRA_COMPLAINT_COLUMNS
            for col_name, col_def in col_map.items():
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_def}")

            for o in DEMO_SECTION_OFFICES:
                conn.execute(
                    "INSERT OR IGNORE INTO section_offices (id, code, name, area_text, keywords_json, is_demo) VALUES (?,?,?,?,?,1)",
                    (o["id"], o["code"], o["name"], o["area_text"], json.dumps(o["keywords"], ensure_ascii=False)),
                )

            conn.execute(
                "INSERT OR IGNORE INTO officer_users (username, password_hash, full_name, role, section_office_id, active) VALUES (?,?,?,?,NULL,1)",
                ("admin", _hash_password("admin123"), "Supervising Officer (All Sections)", "super_admin"),
            )
            for o in DEMO_SECTION_OFFICES:
                full_name = f"Section Officer — {o['name'].replace(' Section', '')}"
                conn.execute(
                    "INSERT OR IGNORE INTO officer_users (username, password_hash, full_name, role, section_office_id, active) VALUES (?,?,?,?,?,1)",
                    (o["username"], _hash_password("kseb123"), full_name, "section_officer", o["id"]),
                )
            # Real-name migration for existing databases: seeded section offices /
            # officer logins still labelled "Demo" (seeded before the rename) get
            # their real names. Only touches rows still containing "demo", so any
            # name edited manually in the DB is preserved:
            _office_names = {o["id"]: o["name"] for o in DEMO_SECTION_OFFICES}
            for _r in conn.execute("SELECT id, name FROM section_offices").fetchall():
                _oid = int(_r["id"])
                if _oid in _office_names and "demo" in str(_r["name"] or "").lower():
                    conn.execute("UPDATE section_offices SET name=? WHERE id=?", (_office_names[_oid], _oid))
            _expected_users = {"admin": "Supervising Officer (All Sections)"}
            for _o in DEMO_SECTION_OFFICES:
                _expected_users[_o["username"]] = f"Section Officer \u2014 {_office_names[_o['id']].replace(' Section', '')}"
            for _r in conn.execute("SELECT username, full_name FROM officer_users").fetchall():
                _uname = str(_r["username"] or "")
                if _uname in _expected_users and "demo" in str(_r["full_name"] or "").lower():
                    conn.execute("UPDATE officer_users SET full_name=? WHERE username=?", (_expected_users[_uname], _uname))

            # Clean expired sessions opportunistically:
            conn.execute("DELETE FROM officer_sessions WHERE expires_at < ?", (int(time.time()),))
            seed_demo_consumers(conn)


def list_offices(db_path: Path) -> list[dict[str, Any]]:
    with _open(db_path) as conn:
        rows = conn.execute("SELECT id, code, name, area_text, is_demo FROM section_offices ORDER BY id").fetchall()
        return [{"id": r["id"], "code": r["code"], "name": r["name"], "area_text": r["area_text"], "is_demo": bool(r["is_demo"])} for r in rows]


def office_short_name(name: Any) -> str:
    """Clean office display name without the trailing "Section" (e.g. "Pinarayi")."""
    return str(name or "").replace(" Demo Section", "").replace(" Section", "").strip()


def _row_value(row: Any, key: str, idx: int) -> Any:
    try:
        return row[key]
    except Exception:
        try:
            return row[idx]
        except Exception:
            return ""


def _load_section_offices(conn: Any) -> list[dict[str, Any]]:
    """All rows of the `section_offices` table (id/code/name/area_text/keywords)."""
    try:
        rows = conn.execute("SELECT id, code, name, area_text, keywords_json FROM section_offices ORDER BY id").fetchall()
    except Exception:
        try:
            rows = conn.execute("SELECT id, code, name FROM section_offices ORDER BY id").fetchall()
        except Exception:
            return []
    offices: list[dict[str, Any]] = []
    for r in rows:
        keywords: list[str] = []
        raw_kw = _row_value(r, "keywords_json", 4)
        if raw_kw:
            try:
                parsed = json.loads(str(raw_kw))
                if isinstance(parsed, list):
                    keywords = [str(k) for k in parsed if str(k).strip()]
            except Exception:
                keywords = []
        oid = _row_value(r, "id", 0)
        # Seeded offices also match on their built-in area keywords even if a
        # hand-edited row lost its keywords_json:
        try:
            oid_int = int(oid)
        except Exception:
            oid_int = -1
        for kw in list(SPECIFIC_AREA_KEYWORDS.get(oid_int, [])) + list(GENERIC_AREA_KEYWORDS.get(oid_int, [])):
            if kw not in keywords:
                keywords.append(kw)
        name = str(_row_value(r, "name", 2) or "")
        offices.append({
            "id": oid_int,
            "code": str(_row_value(r, "code", 1) or ""),
            "name": name,
            "short_name": office_short_name(name),
            "area_text": str(_row_value(r, "area_text", 3) or ""),
            "keywords": keywords,
        })
    return offices


def _section_aliases(office: dict[str, Any]) -> list[tuple[str, int]]:
    """(alias, rank) pairs a spoken section name may cleanly match.
    Rank 0 = identity (code/full name/short name), 1 = its areas/keywords."""
    out: list[tuple[str, int]] = []
    def add(value: Any, rank: int) -> None:
        s = clean_str(value)
        if s and all(s.lower() != a.lower() or rank != rk for a, rk in out):
            out.append((s, rank))
    add(office.get("code"), 0)
    add(office.get("name"), 0)
    add(office.get("short_name"), 0)
    for part in str(office.get("area_text") or "").split(","):
        add(part, 1)
        for sub in part.split("/"):
            add(sub, 1)
    for kw in office.get("keywords") or []:
        add(kw, 1)
    return out


def _section_key(text: Any) -> str:
    """Comparison key: normalized name without trailing section/office words,
    so "Pinarayi Section", "Pinarayi section office" and "pinarayi" coincide."""
    words = normalize_name(text).split()
    while words and words[-1] in ("section", "office", "offices"):
        words.pop()
    return " ".join(words)


def _office_for_section_number(offices: list[dict[str, Any]], num: int) -> dict[str, Any] | None:
    for off in offices:
        if int(off.get("id") or -1) == num:
            return off
    for off in offices:
        m = re.search(r"(\d+)\s*$", str(off.get("code") or ""))
        if m and int(m.group(1)) == num:
            return off
    return None


def _area_exact_office_id(offices: list[dict[str, Any]], area: Any) -> int | None:
    """Office whose area/keyword alias exactly equals the given locality."""
    akey = _section_key(area)
    if not akey or len(akey) < 3:
        return None
    for off in offices:
        for alias, _rank in _section_aliases(off):
            if _section_key(alias) == akey:
                return int(off["id"])
    return None


def _resolve_area_office_id(conn: Any, offices: list[dict[str, Any]], area: Any) -> int | None:
    """Which section a reported locality area falls under (None when the area
    is not recognisable under any section). Resolution, strongest first:
    exact alias (area_text part / keyword) -> longest alias phrase contained
    in the area text ("Dharmadam near Govt School") -> the shared location
    routing suggester -> fuzzy whole-area match ("Lokeshwaram")."""
    akey = _section_key(area)
    if not akey or len(akey) < 3:
        return None
    exact = _area_exact_office_id(offices, area)
    if exact is not None:
        return exact
    contained: list[tuple[int, int, int]] = []
    for off in offices:
        oid = int(off["id"])
        for alias, _rank in _section_aliases(off):
            alias_key = _section_key(alias)
            if len(alias_key) >= 4 and alias_key in akey:
                contained.append((-len(alias_key), akey.index(alias_key), oid))
    if contained:
        contained.sort()
        return contained[0][2]
    try:
        suggested = suggest_office_for_location(conn, clean_str(area))
        if suggested is not None:
            return int(suggested)
    except Exception:
        pass
    scored: list[tuple[float, int]] = []
    for off in offices:
        best = 0.0
        for alias, _rank in _section_aliases(off):
            score = fuzzy_ratio(akey, _section_key(alias))
            if score > best:
                best = score
        scored.append((best, int(off["id"])))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], x[1]))
    thr = fuzzy_threshold()
    if scored[0][0] < thr:
        return None
    if len(scored) > 1 and scored[1][0] >= thr and (scored[0][0] - scored[1][0]) < 5.0:
        return None  # area too ambiguous to place under one section
    return scored[0][1]


def _match_section_office(conn: Any, section_name: Any, area: Any = "") -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
    """Match a caller-spoken section name against `section_offices`.
    Returns (office, "exact"|"fuzzy", None) on a verified match,
    (None, "none", matched_office) when the section name matched but the
    reported area does not fall under that section, or (None, "none", None)
    when nothing matched.
    Exact: normalized (case/spaces/punctuation, trailing "section office"
    dropped) equality with code, full/short name, an area_text part or a
    keyword. Fuzzy: whole-name phonetic-fold similarity >= threshold against
    the best alias (token-only matches never count, so "…Norht" cannot tie
    North/South). Ambiguous top scores fall back to the optional area.
    Area cross-check: when an area is reported, it must resolve under the
    matched section (see _resolve_area_office_id) — e.g. Thalassery North
    does not verify for area Dharmadam (Thalassery South). No area reported
    means the section name alone decides, exactly as before."""
    offices = _load_section_offices(conn)
    if not offices:
        return None, "none", None
    incoming = clean_str(section_name)
    ikey = _section_key(incoming)
    has_area = bool(_section_key(area))
    area_id = _resolve_area_office_id(conn, offices, area) if has_area else None

    def finish(off: dict[str, Any], match_type: str) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if has_area and area_id != int(off["id"]):
            return None, "none", off
        return off, match_type, None

    if not ikey:
        # No section name spoken: a recognisable locality alone still verifies.
        if area_id is not None:
            for off in offices:
                if int(off["id"]) == area_id:
                    return off, "fuzzy", None
        return None, "none", None

    # Bare office number spoken/sent as digits ("3") counts as the code form:
    if ikey.isdigit():
        off = _office_for_section_number(offices, int(ikey))
        if off is not None:
            return finish(off, "exact")

    # Direct code form: "SEC-03", "sec 3", "section 3":
    m = re.fullmatch(r"sec(?:tion)?\s*0*(\d{1,3})", ikey)
    if m:
        off = _office_for_section_number(offices, int(m.group(1)))
        if off is not None:
            return finish(off, "exact")

    # Exact pass (identity aliases beat area/keyword aliases):
    exact_hits: list[tuple[int, int, dict[str, Any]]] = []
    for off in offices:
        for alias, rank in _section_aliases(off):
            if _section_key(alias) == ikey:
                exact_hits.append((rank, int(off["id"]), off))
                break
    if exact_hits:
        exact_hits.sort(key=lambda x: (x[0], x[1]))
        best_rank = exact_hits[0][0]
        top = [h for h in exact_hits if h[0] == best_rank]
        if area_id is not None:
            for _rank, oid, off in top:
                if oid == area_id:
                    return finish(off, "exact")
        return finish(top[0][2], "exact")

    # Fuzzy pass: best whole-alias similarity per office.
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for off in offices:
        best = 0.0
        for alias, _rank in _section_aliases(off):
            score = fuzzy_ratio(ikey, _section_key(alias))
            if score > best:
                best = score
        scored.append((best, int(off["id"]), off))
    scored.sort(key=lambda x: (-x[0], x[1]))
    thr = fuzzy_threshold()
    if not scored or scored[0][0] < thr:
        return None, "none", None
    best_score, _bid, best_off = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    if second_score >= thr and (best_score - second_score) < 5.0:
        # Too close to call from the name alone: the locality may decide.
        if area_id is not None:
            for score, oid, off in scored:
                if oid == area_id and score >= thr and (best_score - score) < 5.0:
                    return finish(off, "fuzzy")
        return None, "none", None
    return finish(best_off, "fuzzy")


def verify_section_office_on_conn(conn: Any, section_name: Any = "", area: Any = "") -> dict[str, Any]:
    """Voice-agent section verification payload (exact keys the agent reads)."""
    off, match_type, area_mismatch = _match_section_office(conn, section_name, area)
    if off is None:
        if area_mismatch is not None:
            ms = str(area_mismatch.get("short_name") or "")
            area_txt = clean_str(area) or "that area"
            message = f"Section office not confirmed: {ms} does not cover {area_txt}."
        else:
            message = "Section office not confirmed. Please tell me your section office name once more."
        return {
            "found": False,
            "section_office_short_name": "",
            "match_type": "none",
            "message_for_caller": message,
        }
    short_name = str(off.get("short_name") or "")
    return {
        "found": True,
        "section_office_short_name": short_name,
        "match_type": match_type,
        "message_for_caller": f"Section office confirmed: {short_name} section.",
    }


def verify_section_office(db_path: Any, section_name: Any = "", area: Any = "") -> dict[str, Any]:
    """Public verify used by POST /sections/verify (see verify_section_office_on_conn)."""
    with _open(db_path) as conn:
        return verify_section_office_on_conn(conn, section_name, area)


def resolve_office_id_for_section_text(conn: Any, section_text: Any) -> int | None:
    """Office id for a section name/code sent by the agent on registration
    (exact or fuzzy, same matching as /sections/verify); None when unknown."""
    if not clean_str(section_text):
        return None
    off, _match_type, _area_mismatch = _match_section_office(conn, section_text, "")
    return int(off["id"]) if off is not None else None


def suggest_office_for_location(conn: sqlite3.Connection, location_text: str) -> int | None:
    loc = (location_text or "").strip().lower()
    if not loc:
        return None

    # Direct section label like "SEC-04" or "section 4":
    m = re.search(r"\bsec(?:tion)?[\s\-]*0?([1-6])\b", loc)
    if m:
        return int(m.group(1))

    extra_specific: dict[int, list[str]] = {}
    # Also pick up area_text phrases stored in section_offices table (excluding generic town words):
    try:
        generic_words = {g.lower() for kws in GENERIC_AREA_KEYWORDS.values() for g in kws}
        for r in conn.execute("SELECT id, area_text FROM section_offices").fetchall():
            oid = int(r["id"] if hasattr(r, "keys") else r[0])
            a_txt = r["area_text"] if hasattr(r, "keys") else r[1]
            if not a_txt:
                continue
            for part in str(a_txt).split(","):
                p = part.strip().lower()
                if len(p) >= 4 and p not in generic_words and "/" not in p and oid in (1, 2, 3, 4, 5, 6):
                    extra_specific.setdefault(oid, []).append(p)
    except Exception:
        extra_specific = {}

    # Pass 1: specific localities / landmarks in office order (1..6)
    for oid in (1, 2, 3, 4, 5, 6):
        for kw in list(SPECIFIC_AREA_KEYWORDS.get(oid, [])) + extra_specific.get(oid, []):
            if kw and kw.lower() in loc:
                return oid

    # Pass 2: general town names (e.g. plain "Thalassery" or "Tellicherry" -> SEC-03 Thalassery Town)
    for oid, kws in GENERIC_AREA_KEYWORDS.items():
        for kw in kws:
            if kw and kw.lower() in loc:
                return oid

    return None


def _user_public(row: sqlite3.Row | dict[str, Any], office_name: str = "") -> dict[str, Any]:
    r = dict(row)
    return {
        "id": r["id"],
        "username": r["username"],
        "full_name": r["full_name"],
        "role": r["role"],
        "section_office_id": r["section_office_id"],
        "section_office_name": office_name or "",
    }


def login(db_path: Path, username: str, password: str) -> dict[str, Any] | None:
    with DB_LOCK:
        with _open(db_path) as conn:
            u = conn.execute("SELECT * FROM officer_users WHERE username=? AND active=1", ((username or "").strip(),)).fetchone()
            if u is None or not _verify_password(password or "", u["password_hash"]):
                return None
            token = secrets.token_urlsafe(32)
            now = int(time.time())
            conn.execute(
                "INSERT INTO officer_sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (_token_digest(token), int(u["id"]), now, now + 12 * 3600),
            )
            office_name = ""
            if u["section_office_id"] is not None:
                orow = conn.execute("SELECT name FROM section_offices WHERE id=?", (u["section_office_id"],)).fetchone()
                office_name = str(orow["name"]) if orow else ""
            return {"token": token, "user": _user_public(u, office_name)}


def logout(db_path: Path, token: str) -> None:
    if not token:
        return
    with _open(db_path) as conn:
        conn.execute("DELETE FROM officer_sessions WHERE token_hash=?", (_token_digest(token),))


def user_for_token(db_path: Path, token: str) -> dict[str, Any] | None:
    if not token:
        return None
    with _open(db_path) as conn:
        s = conn.execute("SELECT * FROM officer_sessions WHERE token_hash=?", (_token_digest(token),)).fetchone()
        if s is None:
            return None
        if int(s["expires_at"]) < int(time.time()):
            conn.execute("DELETE FROM officer_sessions WHERE token_hash=?", (_token_digest(token),))
            return None
        u = conn.execute("SELECT * FROM officer_users WHERE id=? AND active=1", (s["user_id"],)).fetchone()
        if u is None:
            return None
        office_name = ""
        if u["section_office_id"] is not None:
            orow = conn.execute("SELECT name FROM section_offices WHERE id=?", (u["section_office_id"],)).fetchone()
            office_name = str(orow["name"]) if orow else ""
        out = _user_public(u, office_name)
        out["session_expires_at"] = int(s["expires_at"])
        return out


def _status_label(s: str) -> str:
    return ALLOWED_STATUSES.get(s, s)


def _officer_can_see_row(user: dict[str, Any], row: dict[str, Any]) -> bool:
    if user["role"] == "super_admin":
        return True
    uid = user["section_office_id"]
    soid = row.get("section_office_id")
    # Section officer sees own office's complaints and unassigned ones (to review & claim to their office):
    if uid is None:
        return False
    return soid is None or int(soid) == int(uid)


def _enrich_rows(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    office_map = {int(r["id"]): r["name"] for r in conn.execute("SELECT id, name FROM section_offices").fetchall()}
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        soid = d.get("section_office_id")
        out.append({
            "complaint_id": d["complaint_id"],
            "status": d["status"],
            "status_label": _status_label(d["status"]),
            "consumer_number": d.get("consumer_number") or "",
            "complaint_category": d.get("complaint_category") or "",
            "subcategory": d.get("subcategory") or "",
            "description": d.get("description") or "",
            "contact_number": d.get("contact_number") or "",
            "caller_name": d.get("caller_name") or "",
            "location": d.get("location") or "",
            "call_id": d.get("call_id") or "",
            "section_office_id": soid,
            "section_office_name": office_map.get(int(soid), "Unassigned") if soid is not None else "Unassigned",
            "section_office": d.get("section_office") or "",
            "assigned_to_name": d.get("assigned_to_name") or "",
            "remarks": d.get("remarks") or "",
            "is_official_kseb_ticket": int(d.get("is_official_kseb_ticket") or 0),
            "created_at": d.get("created_at") or "",
            "updated_at": d.get("updated_at") or "",
        })
    return out


def list_for_officer(
    db_path: Path,
    user: dict[str, Any],
    *,
    scope: str = "office",
    status: str = "",
    q: str = "",
    category: str = "",
    office_id: Any = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Return scoped list + summary cards. Office isolation is enforced here in SQL."""
    limit = max(1, min(int(limit or 200), 1000))
    is_super = user["role"] == "super_admin"
    my_office = user["section_office_id"]

    where: list[str] = []
    params: list[Any] = []

    # Determine base visible pool (never leaks other offices' rows to section officers):
    if is_super:
        if scope == "unassigned":
            where.append("c.section_office_id IS NULL")
            effective_scope = "unassigned"
        elif office_id is not None and str(office_id).strip() != "":
            where.append("c.section_office_id=?")
            params.append(int(office_id))
            effective_scope = "office"
        else:
            where.append("1=1")
            effective_scope = "all"
    else:
        if scope == "unassigned":
            where.append("c.section_office_id IS NULL")
            effective_scope = "unassigned"
        else:
            # Default & any other scope -> strictly their own section office!
            where.append("c.section_office_id=?")
            params.append(int(my_office) if my_office is not None else -1)
            effective_scope = "office"

    # Stats for the base pool BEFORE text/status filters (so summary cards stay stable while officer searches):
    base_sql = "SELECT c.status FROM complaints c"
    where_base = list(where)
    params_base = list(params)

    # Category & status & free-text search filters:
    if status and status != "all":
        where.append("c.status=?")
        params.append(status)
    if category and category != "all":
        _cat_ors: list[str] = []
        for _pat in _category_like_patterns(str(category)):
            _cat_ors.append("(c.complaint_category LIKE ? OR c.subcategory LIKE ?)")
            params.extend([_pat, _pat])
        where.append("(" + " OR ".join(_cat_ors) + ")")
    q_clean = (q or "").strip()
    if q_clean:
        like_q = f"%{q_clean}%"
        where.append(
            "(" + " OR ".join([
                "c.complaint_id LIKE ?",
                "c.consumer_number LIKE ?",
                "c.contact_number LIKE ?",
                "c.caller_name LIKE ?",
                "c.location LIKE ?",
                "c.description LIKE ?",
                "c.complaint_category LIKE ?",
            ]) + ")"
        )
        params.extend([like_q] * 7)

    with _open(db_path) as conn:
        base_rows = conn.execute(
            base_sql + (" WHERE " + " AND ".join(where_base) if where_base else "") + " LIMIT 10000",
            params_base,
        ).fetchall()
        stats = {"total": len(base_rows), "registered": 0, "assigned": 0, "in_progress": 0, "resolved": 0, "closed": 0, "cancelled": 0}
        for br in base_rows:
            s = br["status"]
            if s in stats:
                stats[s] += 1
            elif s:
                # Legacy/other statuses count under registered/open bucket visually via total:
                pass

        sql = "SELECT c.* FROM complaints c"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY (c.status IN ('registered','assigned','in_progress')) DESC, c.id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        items = _enrich_rows(conn, rows)

        # Distinct categories available within this officer's visibility for filter dropdown:
        cat_where = []
        cat_params: list[Any] = []
        if not is_super:
            cat_where.append("(c.section_office_id=? OR c.section_office_id IS NULL)")
            cat_params.append(int(my_office) if my_office is not None else -1)
        cat_sql = "SELECT DISTINCT c.complaint_category FROM complaints c"
        if cat_where:
            cat_sql += " WHERE " + " AND ".join(cat_where)
        cat_sql += " ORDER BY c.complaint_category"
        db_categories = [r[0] for r in conn.execute(cat_sql, cat_params).fetchall() if r[0]]
        # Always offer the full standard list; append any DB-only categories
        # (free-form agent names) so every stored category remains filterable:
        categories = list(STANDARD_CATEGORIES)
        _seen_cats = {c.strip().lower() for c in categories}
        for _c in db_categories:
            _cs = str(_c).strip()
            if _cs and _cs.lower() not in _seen_cats:
                categories.append(_cs)
                _seen_cats.add(_cs.lower())
        # Same categories grouped by disposition (tickets / report / emergency /
        # guidance / inform-&-redirect) for the dashboard filter dropdown:
        category_groups: dict[str, list[str]] = {label: list(cats) for label, cats in CATEGORY_GROUPS}
        _extra_cats = [c for c in categories if c not in STANDARD_CATEGORIES]
        if _extra_cats:
            category_groups["Other categories in complaints"] = _extra_cats

        # Lightweight sidebar badge counters (always scoped to what this officer is allowed to see):
        my_param = int(my_office) if my_office is not None else -1
        my_count = int(conn.execute("SELECT COUNT(*) FROM complaints WHERE section_office_id=?", (my_param,)).fetchone()[0])
        unassigned_count = int(conn.execute("SELECT COUNT(*) FROM complaints WHERE section_office_id IS NULL").fetchone()[0])
        all_count = int(conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]) if is_super else my_count

    return {
        "ok": True,
        "scope": effective_scope,
        "stats": stats,
        "categories": categories,
        "category_groups": category_groups,
        "count": len(items),
        "badges": {
            "my_office": my_count,
            "unassigned": unassigned_count,
            "all": all_count,
        },
        "complaints": items,
    }


def get_for_officer(db_path: Path, user: dict[str, Any], complaint_id: str) -> tuple[int, dict[str, Any]]:
    with _open(db_path) as conn:
        row = conn.execute("SELECT * FROM complaints WHERE complaint_id=?", ((complaint_id or "").strip(),)).fetchone()
        if row is None:
            return 404, {"ok": False, "error": "Complaint not found."}
        base = _enrich_rows(conn, [row])[0]
        if not _officer_can_see_row(user, base):
            # Don't reveal other office's complaint details to this section officer:
            return 403, {"ok": False, "error": "This complaint belongs to another section office. Please ask Supervising Officer (admin) to reassign."}

        raw_payload: Any = {}
        try:
            raw_payload = json.loads(row["raw_json"] or "{}")
        except Exception:
            pass

        history_rows = conn.execute(
            "SELECT * FROM complaint_status_history WHERE complaint_id=? ORDER BY id DESC LIMIT 100",
            (base["complaint_id"],),
        ).fetchall()
        office_map = {int(r["id"]): r["name"] for r in conn.execute("SELECT id, name FROM section_offices").fetchall()}
        history = [
            {
                "old_status": h["old_status"] or "",
                "new_status": h["new_status"] or "",
                "old_office_name": office_map.get(h["old_office_id"], "Unassigned") if h["old_office_id"] is not None else "Unassigned",
                "new_office_name": office_map.get(h["new_office_id"], "Unassigned") if h["new_office_id"] is not None else "Unassigned",
                "remark": h["remark"] or "",
                "changed_by": h["changed_by"] or "",
                "created_at": h["created_at"] or "",
            }
            for h in history_rows
        ]

        # Linked Samvaad post-call log (match via call_id / interaction_id) — gives officer the caller's transcript!
        call_log_info = None
        call_ref = (base.get("call_id") or "").strip()
        if call_ref:
            lr = conn.execute(
                "SELECT * FROM call_logs WHERE call_id=? OR interaction_id=? OR external_call_id=? ORDER BY id DESC LIMIT 1",
                (call_ref, call_ref, call_ref),
            ).fetchone()
            if lr is not None:
                call_log_info = {
                    "call_id": lr["call_id"] or "",
                    "phone_number": lr["phone_number"] or "",
                    "duration_seconds": lr["duration_seconds"],
                    "call_status": lr["call_status"] or "",
                    "summary": lr["summary"] or "",
                    "transcript_text": lr["transcript_text"] or "",
                    "recording_url": lr["recording_url"] or "",
                    "received_at": lr["received_at"] or "",
                }

        # Other complaints from same consumer number / contact phone (visible ones):
        related: list[dict[str, Any]] = []
        cn = (base.get("consumer_number") or "").strip()
        ph = (base.get("contact_number") or "").strip()
        if cn or ph:
            conds: list[str] = []
            rparams: list[Any] = []
            if cn:
                conds.append("consumer_number=?")
                rparams.append(cn)
            if ph:
                conds.append("contact_number=?")
                rparams.append(ph)
            rsql = "SELECT * FROM complaints WHERE (" + " OR ".join(conds) + ") AND complaint_id != ?"
            rparams.append(base["complaint_id"])
            if user["role"] != "super_admin":
                rsql += " AND section_office_id=?"
                rparams.append(int(user["section_office_id"] or -1))
            rsql += " ORDER BY id DESC LIMIT 5"
            rel_rows = conn.execute(rsql, rparams).fetchall()
            related = [
                {"complaint_id": x["complaint_id"], "status": x["status"], "complaint_category": x["complaint_category"] or "", "created_at": x["created_at"] or ""}
                for x in rel_rows
            ]

        detail = dict(base)
        detail["raw"] = raw_payload
        detail["history"] = history
        detail["call_log"] = call_log_info
        detail["related"] = related
        detail["can_update_status"] = (
            user["role"] == "super_admin"
            or base["section_office_id"] is None
            or (user["section_office_id"] is not None and int(base["section_office_id"]) == int(user["section_office_id"]))
        )
        detail["can_assign_any_office"] = user["role"] == "super_admin"
        return 200, {"ok": True, "complaint": detail}


def update_for_officer(
    db_path: Path,
    user: dict[str, Any],
    complaint_id: str,
    body: dict[str, Any],
) -> tuple[int, dict[str, Any]]:
    """Update status / assignment with strict role & office rules."""
    st_code, cur_resp = get_for_officer(db_path, user, complaint_id)
    if st_code != 200:
        return st_code, cur_resp
    cur = cur_resp["complaint"]
    if not cur.get("can_update_status"):
        return 403, {"ok": False, "error": "You can only update complaints assigned to your own section office (or unassigned ones)."}

    is_super = user["role"] == "super_admin"
    my_office = int(user["section_office_id"]) if user["section_office_id"] is not None else None

    # New status (optional in body — only sent keys are changed):
    new_status = str(cur["status"])
    if "status" in body and body["status"] is not None and str(body["status"]).strip() != "":
        s_req = str(body["status"]).strip().lower()
        if s_req not in ALLOWED_STATUSES:
            return 400, {"ok": False, "error": f"Invalid status '{s_req}'.", "allowed_statuses": list(ALLOWED_STATUSES.keys())}
        new_status = s_req

    # Target section office:
    target_office = cur["section_office_id"]
    if "section_office_id" in body and body["section_office_id"] is not None and str(body["section_office_id"]).strip() != "":
        try:
            req_off = int(body["section_office_id"])
        except (TypeError, ValueError):
            return 400, {"ok": False, "error": "section_office_id must be an office number."}
        if req_off == 0:
            # Unassign (super admin only):
            if not is_super:
                return 403, {"ok": False, "error": "Only the Supervising Officer (admin) can unassign complaints."}
            target_office = None
        else:
            valid_ids = {o["id"] for o in DEMO_SECTION_OFFICES}
            if req_off not in valid_ids:
                return 400, {"ok": False, "error": f"Unknown section_office_id {req_off}."}
            if not is_super and req_off != my_office:
                return 403, {"ok": False, "error": "Section officers can only assign complaints to their OWN section office."}
            target_office = req_off
    elif target_office is None and my_office is not None:
        # Section officer working on an unassigned complaint -> auto-claim it into their own office!
        target_office = my_office

    new_assigned_to = cur.get("assigned_to_name") or ""
    if "assigned_to_name" in body and body["assigned_to_name"] is not None:
        new_assigned_to = str(body["assigned_to_name"]).strip()[:120]

    new_remark = cur.get("remarks") or ""
    remark_changed = False
    if "remark" in body and body["remark"] is not None and str(body["remark"]).strip():
        new_remark = str(body["remark"]).strip()[:1000]
        remark_changed = True

    changed_any = (
        new_status != cur["status"]
        or target_office != cur["section_office_id"]
        or new_assigned_to != (cur.get("assigned_to_name") or "")
        or remark_changed
    )

    now = _now_iso()
    with _open(db_path) as conn:
        if changed_any:
            conn.execute(
                "UPDATE complaints SET status=?, section_office_id=?, assigned_to_name=?, remarks=?, updated_at=? WHERE complaint_id=?",
                (new_status, target_office, new_assigned_to, new_remark, now, cur["complaint_id"]),
            )
            hist_remark = new_remark if remark_changed else ""
            conn.execute(
                "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, old_office_id, new_office_id, remark, changed_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    cur["complaint_id"],
                    cur["status"],
                    new_status,
                    cur["section_office_id"],
                    target_office,
                    hist_remark,
                    f"{user['full_name']} ({user['username']})",
                    now,
                ),
            )
        row = conn.execute("SELECT * FROM complaints WHERE complaint_id=?", (cur["complaint_id"],)).fetchone()
        updated = _enrich_rows(conn, [row])[0]

    return 200, {"ok": True, "changed": changed_any, "complaint": updated}


SAMPLE_COMPLAINT_PROFILES: dict[int, list[dict[str, Any]]] = {
    1: [
        {"location": "Logeshwaram junction, Thalassery North", "category": "NO POWER RELATED", "desc": "രാവിലെ മുതൽ ഞങ്ങളുടെ ഏരിയയിൽ കറന്റ് വന്നിട്ടില്ല", "has_cn": True, "caller": "Ravi Kumar"},
        {"location": "Neerkunnam temple road", "category": "VOLTAGE RELATED", "desc": "വോൾട്ടേജ് വളരെ കുറവാണ്, ഫാൻ മുന്നോട്ട് പോകുന്നില്ല", "has_cn": True, "caller": "Shahnaz B"},
    ],
    2: [
        {"location": "Dharmadam beach road, Thalassery South", "category": "STREETLIGHT RELATED", "desc": "ധർമ്മാടം ബീച്ച് റോഡിലെ തെരുവ് വിളക്ക് രണ്ട് ദിവസമായി കത്തുന്നില്ല", "has_cn": False, "caller": "Salim P"},
        {"location": "Chokli Road near Pokkunnu", "category": "NO POWER RELATED", "desc": "വീട്ടിൽ പൂർണ്ണമായും കറന്റില്ല, അയൽക്കാരിൽ വയ്യാതെ", "has_cn": True, "caller": "Remya Nair"},
    ],
    3: [
        {"location": "Fort Road, Tellicherry town", "category": "BILLING RELATED", "desc": "ഈ മാസത്തെ ബിൽ നിലവിലെ ഉപഭോഗത്തേക്കാൾ ഏറെയാണ്", "has_cn": True, "caller": "Anoop K"},
        {"location": "Beach Road near Tellicherry Seaport", "category": "STREETLIGHT RELATED", "desc": "ബീച്ച് റോഡിലെ രണ്ട് വിളക്കുകൾ മുറിച്ചാണ്", "has_cn": False, "caller": "Vasudevan"},
    ],
    4: [
        {"location": "Anjarakandy market road", "category": "NO POWER RELATED", "desc": "ഒരു ഫേസ് മാത്രം ഇല്ലാതാക്കി, മറ്റൊരു ഫേസിൽ പ്രശ്നമില്ല", "has_cn": True, "caller": "Fathima T"},
        {"location": "Kannavam school junction, Anjarakandy", "category": "METER RELATED", "desc": "മീറ്റർ കത്തി കരിയുട്ടതായി മുതിർന്നവർ പറയുന്നു", "has_cn": True, "caller": "Haridas M"},
    ],
    5: [
        {"location": "Pinarayi panchayat road", "category": "POLE RELATED", "desc": "സ്കൂളിന്റെ മുന്നിലെ പോൾ മരത്തിന്റെ ഓട്ടത്തിൽ ചായ്ന്നിരിക്കുന്നു", "has_cn": False, "caller": "Suhara K"},
        {"location": "Keezhallur Kadirur boundary", "category": "VOLTAGE RELATED", "desc": "ലൈറ്റ് പലപ്പോഴായി മങ്ങി തെളിയുന്നു", "has_cn": True, "caller": "Pradeep V"},
    ],
    6: [
        {"location": "Peravoor town Kanichar Road", "category": "LINE RELATED", "desc": "വഴിയിൽ വയർ താഴേക്ക് തൂങ്ങിക്കിടക്കുന്നു, വളരെ അപകടകരം", "has_cn": False, "caller": "Noufal A"},
        {"location": "Koottupuzha Road near Peravoor", "category": "FREQUENT INTERRUPTION", "desc": "ദിവസേന പത്തോളം തവണ കറന്റ് പോകുന്നു", "has_cn": True, "caller": "Mercy J"},
    ],
}
