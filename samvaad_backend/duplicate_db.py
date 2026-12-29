"""Smart time-based + status-based duplicate complaint detection.

Used by the Voice Agent workflow for reports WITHOUT a consumer number (area power
outages, street-light failures and other public electricity issues), and enforced inside
`POST /complaints` registration for the same kind of reports:

1. Collect exact location/locality/landmarks + complaint category.
2. Search recent complaints for location + category matches.
3. Compare registration time against a configurable window (default 6 hours,
   `SAMVAAD_DUPLICATE_WINDOW_HOURS`, env-configurable 6-7h as deployed) and the LATEST
   status read fresh from the database on every check.

Decision matrix (strong location+category match):
- A: within window + ACTIVE (registered/assigned/in_progress)
     -> duplicate: do NOT register, tell caller it is already reported, give the ref.
- B: within window + RESOLVED/CLOSED
     -> NOT a duplicate: ask the caller to confirm power went off again; a confirmed
        report registers a NEW complaint and the resolved one stays untouched.
- C: older than window + ACTIVE
     -> do NOT create another complaint; tell caller it is still being attended to,
        give the ref, and flag the existing complaint for follow-up/escalation.
- D: older than window + RESOLVED/CLOSED
     -> new issue: proceed with normal registration.
- Uncertain (weak/generic location overlap only)
     -> ask for exact location + nearby landmark and re-check; never suppress on this.

Category matching (location is fuzzy: normalize -> phonetic fold -> token-level
similarity >=80, backstopped by whole-string/area similarity — a caller saying
"Pinnarayi" matches a stored "Pinarayi temple road", while a different nearby
locality stays below threshold and vague generic overlaps stay "uncertain"):
- Area outage group (no power/outage/supply interruption/...): locality-level match —
  one shared distinctive locality token with decent overlap is enough.
- Street-light group: exact-location match required (containment or high overlap) so
  two different street lights in the same locality are NOT merged.
- Any other category: exact normalized category + strong location match.

Only genuinely ACTIVE complaints suppress registration. Resolved/Closed/Cancelled
complaints never block a new complaint on their own.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from .category_map import map_complaint_category
from .db_backend import DB_LOCK, clean_str, open_db_conn
from .fuzzy_match import area_fuzzy_ratio, fold_name, fuzzy_ratio, fuzzy_threshold

DEFAULT_WINDOW_HOURS = 6.0

# DB status -> (bucket, human label). "Pending" in agent parlance == our "registered".
STATUS_META: dict[str, tuple[str, str]] = {
    "registered": ("active", "Pending"),
    "pending": ("active", "Pending"),
    "assigned": ("active", "Assigned"),
    "in_progress": ("active", "In Progress"),
    "resolved": ("resolved", "Resolved"),
    "closed": ("resolved", "Closed"),
    "cancelled": ("inactive", "Cancelled"),
    "canceled": ("inactive", "Cancelled"),
}

ACTIVE_STATUSES = {"registered", "pending", "assigned", "in_progress"}
RESOLVED_STATUSES = {"resolved", "closed"}

_OUTAGE_PHRASES = (
    "no power", "power outage", "outage", "no electricity", "power failure",
    "electricity failure", "power cut", "supply interruption", "supply off",
    "power off", "no current", "supply failure", "frequent supply",
    "കറന്റ് ഇല്ല", "കറന്റില്ല", "വൈദ്യുതി ഇല്ല", "വൈദ്യുതി തടസ്സം", "പവർ കട്ട്",
)
_STREETLIGHT_PHRASES = (
    "street light", "streetlight", "street lamp", "streetlight not working",
    "തെരുവ് വിളക്ക്", "തെരുവുവിളക്ക്", "തെരുവ് ലൈറ്റ്",
)

_STOPWORDS = {
    "the", "a", "an", "at", "in", "on", "of", "near", "area", "locality", "place",
    "village", "ward", "panchayat", "taluk", "district", "kannur", "side", "opp",
}
# Tokens that alone don't identify a specific locality (shared by many places):
_GENERIC_TOKENS = _STOPWORDS | {
    "thalassery", "tellicherry", "town", "city", "north", "south", "east", "west",
    "road", "junction", "street", "opposite",
    "വടക്ക്", "തെക്ക്", "കിഴക്ക്", "പടിഞ്ഞാറ്", "തലശ്ശേരി", "തലശേരി", "തെലിച്ചേരി",
    "നഗരം", "റോഡ്", "റോഡിലേക്ക്", "ജംഗ്ഷൻ", "അടുത്ത്", "സമീപം", "ഭാഗം", "പ്രദേശം",
}

# Tokenizer keeps Malayalam words whole: Python's \w splits at the virama/combining
# marks, which would shatter words into misleading fragments. Indic letters+marks
# (Devanagari..Malayalam block) stay inside tokens; everything else is a separator.
_TOKEN_RE = re.compile(r"[0-9a-z\u0900-\u0d7f]+", flags=re.UNICODE)
# Chillu letters -> consonant + virama, so the two spellings of a word compare equal:
_CHILLU_MAP = {
    "\u0d7a": "\u0d23\u0d4d", "\u0d7b": "\u0d28\u0d4d", "\u0d7c": "\u0d30\u0d4d",
    "\u0d7e": "\u0d32\u0d4d", "\u0d7f": "\u0d15\u0d4d",
}


def _normalize_token(token: str) -> str:
    t = unicodedata.normalize("NFC", token).replace("\u200d", "").replace("\u200c", "")
    return t.translate(_CHILLU_MAP)


# Normalize the generic/stopword sets the same way tokens are normalized:
_STOPWORDS = {_normalize_token(t) for t in _STOPWORDS}
_GENERIC_TOKENS = {_normalize_token(t) for t in _GENERIC_TOKENS}
# Phonetic-folded forms (k/g, t/d, ...) so folded tokens compare against generics correctly:
_GENERIC_FOLDED = {fold_name(t) for t in _GENERIC_TOKENS}


def duplicate_window_hours() -> float:
    """Configurable duplicate window (hours). Default 6h; set
    SAMVAAD_DUPLICATE_WINDOW_HOURS=7 (or 6.5) on the server to widen it."""
    raw = os.environ.get("SAMVAAD_DUPLICATE_WINDOW_HOURS") or os.environ.get("SAMVAAD_DUP_WINDOW_HOURS") or ""
    try:
        val = float(str(raw).strip()) if str(raw).strip() else DEFAULT_WINDOW_HOURS
    except ValueError:
        val = DEFAULT_WINDOW_HOURS
    return max(0.25, min(val, 72.0))


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return clean_str(value).lower() in ("1", "true", "yes", "y", "confirmed", "confirm")


def status_bucket(status: Any) -> tuple[str, str]:
    """(bucket, label) for a DB status. Unknown statuses are 'inactive'
    (only genuinely active complaints may suppress a new registration)."""
    s = clean_str(status).lower()
    return STATUS_META.get(s, ("inactive", clean_str(status) or "Unknown"))


def normalize_category(category: Any) -> str:
    s = clean_str(category).lower()
    s = re.sub(r"[^\w\s]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def category_group(category: Any, description: Any = "") -> str:
    """Coarse matching group for a complaint category, based on the ONE
    canonical category (see category_map): canonical and legacy free-form
    values map to the same group, so duplicate checks match across both eras.
    Description is only consulted when no category was supplied."""
    canonical = map_complaint_category(
        category or "", "", "" if clean_str(category) else (description or "")
    )
    if canonical == "STREETLIGHT RELATED":
        return "streetlight"
    if canonical in ("NO POWER RELATED", "FREQUENT INTERRUPTION"):
        return "outage"
    if canonical:
        return "cat:" + re.sub(r"[^0-9a-z]+", "_", canonical.lower()).strip("_")
    return "general"

def _tokens(text: Any) -> list[str]:
    return [_normalize_token(t) for t in _TOKEN_RE.findall(clean_str(text).lower())]


def _norm_text(text: Any) -> str:
    return " ".join(_tokens(text))


def _is_distinctive(token: str) -> bool:
    if token in _GENERIC_TOKENS or token in _GENERIC_FOLDED:
        return False
    if token.isdigit():
        return True
    return len(token) >= 3


def _fuzzy_token_pairs(
    new_tokens: list[str], old_tokens: list[str],
    new_set: set[str], old_set: set[str], threshold: float,
) -> list[tuple[float, str, str]]:
    """Greedy 1-to-1 fuzzy token matches between two locations.

    Tokens are the raw `_tokens()` output (unfolded); similarity is
    `fuzzy_match.fuzzy_ratio` (normalize + phonetic fold on BOTH sides, 0-100).
    Only tokens with no exact folded match participate, folded length must be
    >= 4 (short fragments match too easily by accident), and tokens containing
    digits never fuzzy-match (house/consumer-number-like fragments must be exact).
    Returns [(ratio, new_folded, old_folded), ...] best-first, each token used once.
    """
    candidates: list[tuple[float, str, str]] = []
    for nt in dict.fromkeys(new_tokens):
        nf = fold_name(nt)
        if nf in old_set or len(nf) < 4 or any(ch.isdigit() for ch in nf):
            continue
        for ot in dict.fromkeys(old_tokens):
            of = fold_name(ot)
            if of in new_set or len(of) < 4 or any(ch.isdigit() for ch in of):
                continue
            r = fuzzy_ratio(nt, ot)
            if r >= threshold:
                candidates.append((r, nf, of))
    candidates.sort(key=lambda x: -x[0])
    used_new: set[str] = set()
    used_old: set[str] = set()
    pairs: list[tuple[float, str, str]] = []
    for r, nf, of in candidates:
        if nf in used_new or of in used_old:
            continue
        used_new.add(nf)
        used_old.add(of)
        pairs.append((r, nf, of))
    return pairs


def location_match(new_location: Any, existing_location: Any, group: str) -> tuple[str, float, list[str]]:
    """Compare two location strings. Returns (level, score, shared_distinctive_tokens)
    where level is 'strong' | 'possible' | 'none'.

    Fuzzy matching (same helper as the maintenance / consumer-lookup area filters):
    both sides are normalized and phonetically folded (k/g, t/d, p/b, ch/j, s/sh,
    zh/l), so "Lokeshwaram" matches "Logeshwaram". Tokens that still differ are
    paired greedily at >=80% folded similarity (`SAMVAAD_FUZZY_AREA_THRESHOLD`,
    clamped 75-95) — so "Pinnarayi" matches stored "Pinarayi temple road" even
    though the whole strings are dissimilar. Backstops: whole-string similarity
    >=85 (>=90 for street lights), and area similarity >=80 when a distinctive
    token is shared. Generic-only overlaps (e.g. just "Thalassery") never upgrade
    to 'strong' — they stay 'possible' so the agent asks for an exact landmark.
    """
    new_whole = fold_name(new_location)
    old_whole = fold_name(existing_location)
    if not new_whole or not old_whole:
        return "none", 0.0, []
    new_tokens = _tokens(new_location)
    old_tokens = _tokens(existing_location)
    new_set = {fold_name(tok) for tok in new_tokens}
    old_set = {fold_name(tok) for tok in old_tokens}
    if not new_set or not old_set:
        return "none", 0.0, []

    if new_whole == old_whole:
        shared = sorted(tok for tok in (new_set & old_set) if _is_distinctive(tok))
        return "strong", 1.0, shared

    # Exact folded-token overlap + fuzzy token pairs for the leftovers:
    inter = new_set & old_set
    pairs = _fuzzy_token_pairs(new_tokens, old_tokens, new_set, old_set, fuzzy_threshold())
    matched_new = inter | {nf for _, nf, _of in pairs}
    matched_old = inter | {of for _, _nf, of in pairs}
    matched_count = len(matched_new)  # 1-to-1 pairs, so == len(matched_old)

    whole_thr = 90.0 if group == "streetlight" else 85.0
    wr = fuzzy_ratio(new_location, existing_location)
    if matched_count == 0:
        # No exact or fuzzy token overlap at all — whole-string fuzzy is the only backstop:
        if wr >= whole_thr:
            return "strong", wr / 100.0, []
        return "none", 0.0, []

    overlap = matched_count / float(min(len(new_set), len(old_set)))
    union_size = len(new_set) + len(old_set) - matched_count
    jaccard = matched_count / float(union_size) if union_size else 0.0
    shared_distinctive = sorted(
        {tok for tok in inter if _is_distinctive(tok)}
        | {of for _r, nf, of in pairs if _is_distinctive(nf) and _is_distinctive(of)}
    )
    # Containment now counts fuzzy matches too: every token on one side matched.
    containment = matched_new == new_set or matched_old == old_set

    if group == "streetlight":
        # Exact street-light location required — different lights in the same
        # locality must not merge (share only the locality token -> possible only).
        # The Jaccard guard stops a short new location ("Dharmadam school") from
        # looking like a near-full match of a longer different location.
        if containment:
            return "strong", max(overlap, 0.8), shared_distinctive
        if overlap >= 0.6 and jaccard >= 0.5 and shared_distinctive:
            return "strong", overlap, shared_distinctive
        level, score = ("possible", overlap) if (overlap >= 0.34 or shared_distinctive) else ("none", overlap)
    elif group == "outage":
        # Area-level: a shared distinctive locality token with decent overlap.
        if shared_distinctive and (overlap >= 0.34 or containment):
            return "strong", overlap, shared_distinctive
        level, score = "possible", overlap
    else:
        # Other categories: exact-category complaints need a strong place match too.
        if containment:
            return "strong", max(overlap, 0.8), shared_distinctive
        if overlap >= 0.6 and jaccard >= 0.4 and shared_distinctive:
            return "strong", overlap, shared_distinctive
        level, score = ("possible", overlap) if (overlap >= 0.34 or shared_distinctive) else ("none", overlap)

    # Fuzzy backstops (same thresholds as the maintenance area filter):
    if wr >= whole_thr:
        return "strong", wr / 100.0, shared_distinctive
    if group != "streetlight":
        # Area similarity compares whole/comma-part/token forms, so a misheard
        # locality inside a longer stored address still matches. The distinctive
        # guard keeps generic-only places (Thalassery etc.) at 'possible'.
        ar = area_fuzzy_ratio(new_location, existing_location)
        if ar >= fuzzy_threshold() and shared_distinctive:
            return "strong", max(score, ar / 100.0), shared_distinctive
    return level, score, shared_distinctive

def collect_location_text(data: dict[str, Any]) -> str:
    """Location + landmark fields from an agent/tool payload, joined for matching."""
    parts: list[str] = []
    for key in (
        "location", "area", "affected_area", "place", "locality", "address",
        "landmark", "nearby_landmark", "landmark_extra_hint", "nearby", "ward",
    ):
        v = data.get(key)
        if v is not None and clean_str(v):
            parts.append(clean_str(v))
    return ", ".join(parts)


def _parse_created(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif value is None:
        return None
    else:
        s = clean_str(value)
        if not s:
            return None
        iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            try:
                dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _office_name_map(conn: Any) -> dict[int, str]:
    try:
        return {
            int(r["id"]): clean_str(r["name"]).replace(" Demo Section", "").replace(" Section", "").strip()
            for r in conn.execute("SELECT id, name FROM section_offices").fetchall()
        }
    except Exception:
        return {}


def _candidate_public(
    row: Any, *, level: str, score: float, shared: list[str], age_hours: float | None,
    group: str, office_names: dict[int, str], match_type: str,
) -> dict[str, Any]:
    status = clean_str(row["status"] or "registered")
    bucket, label = status_bucket(status)
    soid = row["section_office_id"] if "section_office_id" in row.keys() else None
    return {
        "complaint_id": row["complaint_id"],
        "status": status,
        "status_label": label,
        "status_bucket": bucket,
        "complaint_category": row["complaint_category"] or "",
        "category_group": group,
        "location": row["location"] or "",
        "description": (row["description"] or "")[:200],
        "consumer_number": row["consumer_number"] or "",
        "section_office_id": int(soid) if soid is not None else None,
        "section_office_name": office_names.get(int(soid), "Unassigned") if soid is not None else "Unassigned",
        "created_at": row["created_at"] or "",
        "age_hours": round(age_hours, 2) if age_hours is not None else None,
        "match_level": level,
        "match_score": round(float(score), 3),
        "shared_locality_tokens": shared,
        "match_type": match_type,
    }


def evaluate_on_conn(
    conn: Any,
    *,
    location_text: str,
    category: Any = "",
    description: Any = "",
    consumer_number: Any = "",
    confirm_new_issue: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Core decision logic on an open DB connection (fresh status read from DB).
    Caller owns transactions/locking; this only reads."""
    window = duplicate_window_hours()
    now_dt = now or datetime.now(timezone.utc).replace(tzinfo=None)
    loc = clean_str(location_text)
    cn = clean_str(consumer_number)
    group = category_group(category, description)

    result: dict[str, Any] = {
        "ok": True,
        "window_hours": window,
        "checked_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "category_group": group,
        "location": loc,
        "consumer_number": cn,
        "found": False,
        "is_duplicate": False,
        "duplicate_found": False,
        "register_new_complaint": True,
        "confirm_with_caller": False,
        "scenario": None,
        "decision": "no_duplicate_new_issue_ok",
        "action_for_agent": "proceed_to_register",
        "complaint_id": None,
        "existing_complaint_id": None,
        "existing_status": None,
        "existing_status_label": None,
        "existing_created_at": None,
        "age_hours": None,
        "primary_match": None,
        "match_count": 0,
        "matches": [],
        "message_for_caller": "",
        "message_for_caller_ml": "",
    }
    if not loc and not cn:
        result["message_for_caller"] = (
            "Please tell me the exact place and a nearby landmark so I can check whether "
            "this issue has already been reported."
        )
        result["message_for_caller_ml"] = "കൃത്യമായ സ്ഥലവും അടുത്തുള്ള ലാൻഡ്മാർക്കും പറയാമോ? അപ്പോൾ പരാതി ഇതിനകം രജിസ്റ്റർ ചെയ്തിട്ടുണ്ടോ എന്ന് പരിശോധിക്കാം."
        result["decision"] = "possible_duplicate_uncertain_location"
        result["action_for_agent"] = "collect_exact_location_then_recheck"
        result["register_new_complaint"] = False
        return result

    try:
        from .consumers_db import normalize_consumer_number
    except Exception:  # pragma: no cover - consumers_db always present in this package
        def normalize_consumer_number(v: Any) -> str:  # type: ignore
            return clean_str(v)

    office_names = _office_name_map(conn)
    try:
        rows = conn.execute(
            "SELECT * FROM complaints ORDER BY id DESC LIMIT 2000"
        ).fetchall()
    except Exception:
        rows = []

    strong: list[dict[str, Any]] = []
    possible: list[dict[str, Any]] = []
    for row in rows:
        created_dt = _parse_created(row["created_at"]) if "created_at" in row.keys() else None
        if created_dt is None:
            continue
        age_h = (now_dt - created_dt).total_seconds() / 3600.0
        if age_h < -0.05:
            # Future-dated row (clock skew / test fixtures): treat as just-reported.
            age_h = 0.0
        cand_group = category_group(row["complaint_category"], row["description"])
        if cand_group != group:
            continue

        level, score, shared = location_match(loc, row["location"] or "", group)
        match_type = "location"
        if cn and row["consumer_number"] and normalize_consumer_number(row["consumer_number"]) == normalize_consumer_number(cn):
            # Same consumer + same category group is a strong identity match
            # even if the location wording differs.
            level, match_type = "strong", "consumer+category"
            score = max(score, 0.9)
        if level == "none":
            continue
        cand = _candidate_public(
            row, level=level, score=score, shared=shared, age_hours=age_h,
            group=cand_group, office_names=office_names, match_type=match_type,
        )
        (strong if level == "strong" else possible).append(cand)

    # Best strong candidate: active first, then resolved, then inactive; newest first.
    bucket_rank = {"active": 0, "resolved": 1, "inactive": 2}
    strong.sort(key=lambda c: (bucket_rank.get(c["status_bucket"], 3), -(c["age_hours"] or 0)))
    possible.sort(key=lambda c: -(c["match_score"] or 0))

    def _set_primary(cand: dict[str, Any]) -> None:
        result["primary_match"] = cand
        result["complaint_id"] = cand["complaint_id"]
        result["existing_complaint_id"] = cand["complaint_id"]
        result["existing_status"] = cand["status"]
        result["existing_status_label"] = cand["status_label"]
        result["existing_created_at"] = cand["created_at"]
        result["age_hours"] = cand["age_hours"]

    if strong:
        primary = strong[0]
        _set_primary(primary)
        result["found"] = True
        result["matches"] = (strong + possible)[:5]
        result["match_count"] = len(strong)
        ref = primary["complaint_id"]
        label = primary["status_label"]
        age = primary["age_hours"] or 0.0
        within = age < window
        loc_disp = primary["location"] or loc
        if primary["status_bucket"] == "active":
            result["is_duplicate"] = True
            result["duplicate_found"] = True
            result["register_new_complaint"] = False
            if within:
                result["scenario"] = "A"
                result["decision"] = "duplicate_active_within_window"
                result["action_for_agent"] = "inform_existing_and_do_not_register"
                result["message_for_caller"] = (
                    f"We have already received a complaint regarding the power issue in {loc_disp}. "
                    f"The complaint is currently being attended to by the concerned team "
                    f"(status: {label}). You don't need to register another complaint. "
                    f"Your reference number is {ref}."
                )
                result["message_for_caller_ml"] = (
                    f"നിങ്ങളുടെ പ്രദേശത്തെ ({loc_disp}) പ്രശ്നത്തെക്കുറിച്ച് പരാതി ഇതിനകം രജിസ്റ്റർ ചെയ്തിട്ടുണ്ട്. "
                    f"അത് പരിശോധനയിലാണ് (നിലവിലെ സ്ഥിതി: {label}), വീണ്ടും പരാതി രജിസ്റ്റർ ചെയ്യേണ്ടതില്ല. "
                    f"റഫറൻസ് നമ്പർ: {ref}."
                )
            else:
                result["scenario"] = "C"
                result["decision"] = "duplicate_active_older_flagged"
                result["action_for_agent"] = "inform_still_attended_and_flag_followup_do_not_register"
                result["message_for_caller"] = (
                    f"A complaint regarding this issue in {loc_disp} was registered earlier "
                    f"(reference {ref}) and is still active — status: {label}. It is still being "
                    f"attended to by the concerned team, so please do not register another complaint. "
                    f"We have flagged the existing complaint for follow-up."
                )
                result["message_for_caller_ml"] = (
                    f"ഈ പ്രശ്നത്തെക്കുറിച്ച് ({loc_disp}) നേരത്തെ രജിസ്റ്റർ ചെയ്ത പരാതി (റഫറൻസ് നമ്പർ {ref}) "
                    f"ഇപ്പോഴും പരിശോധനയിലാണ് (നിലവിലെ സ്ഥിതി: {label}). വീണ്ടും പരാതി രജിസ്റ്റർ ചെയ്യേണ്ടതില്ല; "
                    f"നിലവിലെ പരാതി ഫോളോ-അപ്പിനായി അടയാളപ്പെടുത്തിയിട്ടുണ്ട്."
                )
        elif primary["status_bucket"] == "resolved":
            result["is_duplicate"] = False
            result["duplicate_found"] = True
            if confirm_new_issue:
                # Caller already confirmed (Scenario B dialogue done by the agent),
                # or an older resolved complaint (Scenario D): proceed as new.
                result["scenario"] = "B" if within else "D"
                result["decision"] = "new_issue_confirmed_register"
                result["action_for_agent"] = "proceed_to_register_new_complaint"
                result["register_new_complaint"] = True
                result["message_for_caller"] = (
                    f"The previous complaint (reference {ref}) was resolved, so this will be "
                    f"registered as a new complaint."
                )
                result["message_for_caller_ml"] = (
                    f"മുൻ പരാതി (റഫറൻസ് നമ്പർ {ref}) പരിഹരിച്ചിട്ടുണ്ട്. ഇത് പുതിയ പരാതിയായി രജിസ്റ്റർ ചെയ്യാം."
                )
            elif within:
                result["scenario"] = "B"
                result["decision"] = "previous_resolved_recent_confirm_new"
                result["action_for_agent"] = "ask_caller_to_confirm_new_outage_then_register"
                result["register_new_complaint"] = False
                result["confirm_with_caller"] = True
                result["message_for_caller"] = (
                    f"We can see that a previous complaint regarding your area ({loc_disp}, reference {ref}) "
                    f"was marked as resolved. Are you reporting that the electricity supply has been "
                    f"interrupted again? Please confirm, and I will register it as a new complaint."
                )
                result["message_for_caller_ml"] = (
                    f"ഈ പ്രദേശത്തെ ({loc_disp}, റഫറൻസ് നമ്പർ {ref}) മുൻ പരാതി പരിഹരിച്ചതായി കാണുന്നു. "
                    f"വൈദ്യുതി വീണ്ടും മുടങ്ങിയതാണോ നിങ്ങൾ അറിയിക്കുന്നത്? സ്ഥിരീകരിച്ചാൽ പുതിയ പരാതിയായി രജിസ്റ്റർ ചെയ്യാം."
                )
            else:
                result["scenario"] = "D"
                result["decision"] = "previous_resolved_older_new_issue_ok"
                result["action_for_agent"] = "proceed_to_register_new_complaint"
                result["register_new_complaint"] = True
                result["message_for_caller"] = (
                    f"The previous complaint in this area (reference {ref}) was resolved earlier, "
                    f"so this will be registered as a new complaint."
                )
                result["message_for_caller_ml"] = (
                    f"ഈ പ്രദേശത്തെ മുൻ പരാതി (റഫറൻസ് നമ്പർ {ref}) നേരത്തെ പരിഹരിച്ചിട്ടുണ്ട്. "
                    f"ഇത് പുതിയ പരാതിയായി രജിസ്റ്റർ ചെയ്യാം."
                )
        else:
            # Inactive/cancelled existing complaint: never blocks a new one.
            result["decision"] = "no_duplicate_new_issue_ok"
            result["action_for_agent"] = "proceed_to_register_new_complaint"
            result["message_for_caller"] = (
                "No active complaint was found for this issue. Please continue registering this complaint."
            )
            result["message_for_caller_ml"] = "ഈ പ്രശ്നത്തിന് സജീവമായ പരാതി ഒന്നും കണ്ടെത്തിയില്ല. പരാതി രജിസ്റ്റർ ചെയ്യാം."
        return result

    if possible:
        cand = possible[0]
        _set_primary(cand)
        result["found"] = True
        result["matches"] = possible[:5]
        result["match_count"] = 0
        result["decision"] = "possible_duplicate_uncertain_location"
        result["action_for_agent"] = "collect_exact_location_then_recheck"
        result["register_new_complaint"] = False
        result["message_for_caller"] = (
            "A similar complaint may already exist for that area, but the place details are not "
            "clear enough to be sure. Please tell me the exact location and a nearby landmark, "
            "so I can check properly before registering."
        )
        result["message_for_caller_ml"] = (
            "ആ പ്രദേശത്ത് സമാനമായ പരാതി ഉണ്ടാകാം, പക്ഷേ സ്ഥല വിവരങ്ങൾ മതിയായില്ല. "
            "കൃത്യമായ സ്ഥലവും അടുത്തുള്ള ലാൻഡ്മാർക്കും പറയാമോ?"
        )
        return result

    result["message_for_caller"] = (
        "No matching existing complaint was found for this issue. Please continue registering this complaint."
    )
    result["message_for_caller_ml"] = "ഈ പ്രശ്നത്തിന് സമാനമായ പരാതി ഒന്നും കണ്ടെത്തിയില്ല. പരാതി രജിസ്റ്റർ ചെയ്യാം."
    return result


def flag_followup_on_conn(conn: Any, complaint_id: str, decision: dict[str, Any] | None = None, *, actor: str = "Voice Agent (duplicate check)") -> dict[str, Any]:
    """Flag an existing ACTIVE complaint for follow-up/escalation (Scenario C).
    Bumps a counter in complaints.extra_json and appends a status-history remark;
    the complaint's status itself is never changed."""
    cid = clean_str(complaint_id)
    row = conn.execute("SELECT * FROM complaints WHERE complaint_id=? LIMIT 1", (cid,)).fetchone()
    if row is None:
        return {"ok": False, "error": "Complaint not found.", "complaint_id": cid}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    extra: Any = {}
    try:
        extra = json.loads(row["extra_json"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    count = int(extra.get("duplicate_followup_count") or 0) + 1
    extra["duplicate_followup_count"] = count
    extra["last_duplicate_followup_at"] = now
    age = (decision or {}).get("age_hours")
    age_txt = f"{age} hours old" if age is not None else "older complaint"
    remark = (
        f"Flagged for follow-up: another caller reported the same issue via Voice Agent; "
        f"existing complaint still {row['status']} ({age_txt}). No duplicate complaint created."
    )
    extra["last_duplicate_followup_remark"] = remark
    cols = set()
    try:
        cols = set(conn.table_columns("complaints"))
    except Exception:
        cols = set()
    if "updated_at" in cols:
        conn.execute(
            "UPDATE complaints SET extra_json=?, updated_at=? WHERE complaint_id=?",
            (json.dumps(extra, ensure_ascii=False), now, cid),
        )
    else:
        conn.execute("UPDATE complaints SET extra_json=? WHERE complaint_id=?", (json.dumps(extra, ensure_ascii=False), cid))
    try:
        conn.execute(
            "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, old_office_id, new_office_id, remark, changed_by, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (cid, row["status"], row["status"], row["section_office_id"] if "section_office_id" in row.keys() else None,
             row["section_office_id"] if "section_office_id" in row.keys() else None, remark, actor, now),
        )
    except Exception:
        pass
    return {"ok": True, "complaint_id": cid, "duplicate_followup_count": count, "status": row["status"]}


def check_duplicate(target: Any, data: dict[str, Any] | None = None, *, allow_flag: bool = False) -> dict[str, Any]:
    """Public duplicate-check entry point (latest DB status read fresh on every call).
    `allow_flag=True` (POST tool calls) lets Scenario C flag the existing complaint
    for follow-up; GET checks never mutate anything."""
    data = data if isinstance(data, dict) else {}
    location_text = collect_location_text(data)
    category = data.get("complaint_category") or data.get("category") or data.get("complaintCategory") or ""
    description = data.get("description") or data.get("complaint_description") or data.get("complaint_details") or data.get("complaintDetails") or ""
    consumer_number = data.get("consumer_number") or data.get("consumerNumber") or data.get("consumer_no") or ""
    confirm_new = any(
        truthy(data.get(k))
        for k in ("confirm_new_issue", "caller_confirmed_new_issue", "confirmed_new_issue", "force_register", "force_new_complaint")
        if k in data
    )
    with DB_LOCK:
        with open_db_conn(target) as conn:
            result = evaluate_on_conn(
                conn,
                location_text=location_text,
                category=category,
                description=description,
                consumer_number=consumer_number,
                confirm_new_issue=confirm_new,
            )
            result["followup_flagged"] = False
            if allow_flag and result.get("decision") == "duplicate_active_older_flagged" and result.get("existing_complaint_id"):
                flagged = flag_followup_on_conn(conn, str(result["existing_complaint_id"]), result)
                if flagged.get("ok"):
                    result["followup_flagged"] = True
                    result["duplicate_followup_count"] = flagged.get("duplicate_followup_count")
            return result
