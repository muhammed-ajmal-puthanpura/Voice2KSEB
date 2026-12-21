"""Consumer number extraction (speech & text), validation, and simulated DB verification.

Strict rules:
- A KSEB consumer number in this platform is exactly 13 digits.
- Verification is SIMULATED against OUR local demo SQLite DB only (never KSEB's servers).
- Never display registered name/address merely because a 13-digit number was typed:
  caller must also provide a matching name/locality detail (or explicitly identify themselves
  as a specific demo consumer via name).
- Labels everywhere state that verification is simulated, not official identity authentication.
"""

from __future__ import annotations

import sqlite3
from typing import Any

ML_NUMERALS = {
    "൦": "0", "൧": "1", "൨": "2", "൩": "3", "൪": "4",
    "൫": "5", "൬": "6", "൭": "7", "൮": "8", "൯": "9",
}

# Spoken Malayalam digit words (one digit each). Multi-digit numbers like 'ഇരുപത്' are not single digits.
ML_DIGIT_WORDS = {
    "പൂജ്യം": "0", "സീറോ": "0", "സീരോ": "0", "സുന്യം": "0", "സുന്ന്യം": "0",
    "ഒന്ന്": "1", "ഒന്നു": "1",
    "രണ്ട്": "2", "രണ്ടു": "2",
    "മൂന്ന്": "3", "മൂന്നു": "3",
    "നാല്": "4", "നാലു": "4", "നാൽക്കും": "",  # avoid plural leakage
    "അഞ്ച്": "5", "അഞ്ചു": "5", "അഞ്ചും": "5",
    "ആറ്": "6", "ആറു": "6", "ആറും": "6",
    "ഏഴ്": "7", "ഏഴു": "7",
    "എട്ട്": "8", "എട്ടു": "8",
    "ഒൻപത്": "9", "ഒൻപത്ത്": "9", "ഒമ്പത്": "9", "ഒമ്പത്ത്": "9", "തൊമ്പത്": "9",
}
ML_DIGIT_WORDS.pop("നാൽക്കും", None)

EN_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0",
    "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}

SIMULATED_LABEL_ML = (
    "ഇത് നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ മാത്രം നടത്തുന്ന സിമുലേറ്റഡ് പരിശോധനയാണ് — "
    "യഥാർത്ഥ ഐഡന്റിറ്റി ഓഥന്റിക്കേഷനോ KSEB-ന്റെ ഔദ്യോഗിക റെക്കോർഡ് പരിശോധനയോ അല്ല."
)


def extract_digit_sequence(text: str) -> list[str]:
    """Extract runs of digits (ASCII, Malayalam numerals, Malayalam/English spoken digit words)."""
    if not text:
        return []
    s = text
    for ml_num, digit in ML_NUMERALS.items():
        s = s.replace(ml_num, digit)

    # Tokenize into words or contiguous digit groups
    raw_tokens = []
    cur = ""
    for ch in s.lower():
        if ch.isdigit():
            if cur and not cur[-1].isdigit():
                raw_tokens.append(cur)
                cur = ""
            cur += ch
        elif ch.isalpha() or "\u0d00" <= ch <= "\u0d7f":
            if cur and cur[-1].isdigit():
                raw_tokens.append(cur)
                cur = ""
            cur += ch
        else:
            if cur:
                raw_tokens.append(cur)
                cur = ""
    if cur:
        raw_tokens.append(cur)

    digits: list[str] = []
    for tok in raw_tokens:
        if tok.isdigit():
            digits.extend(list(tok))
        else:
            # strip common Malayalam question/vocative endings or punctuation handled by tokenizer
            t = tok.rstrip("? .")
            if t in ML_DIGIT_WORDS:
                digits.append(ML_DIGIT_WORDS[t])
            elif t in EN_DIGIT_WORDS:
                # Avoid mapping English 'a' etc. 'o'/'oh' only count when surrounded by digits or explicit
                if t in ("o", "oh"):
                    digits.append("0")
                else:
                    digits.append(EN_DIGIT_WORDS[t])
    return digits


def extract_13_digit_or_partial(text: str, *, strict_id_state: bool = False) -> dict[str, Any]:
    """Return best 13-digit candidate or diagnostic info about a wrong-length number."""
    digits = extract_digit_sequence(text)
    if len(digits) == 13:
        return {"digits": "".join(digits), "length": 13, "valid_format": True}
    if len(digits) > 13:
        # Look for a 13-digit window inside a longer spoken sequence (often phone number prefix or repeat)
        seq = "".join(digits)
        for start in range(len(digits) - 12):
            cand = seq[start:start + 13]
            if cand.startswith("66") or cand.startswith("67") or strict_id_state:
                return {"digits": cand, "length": 13, "valid_format": True}
        if strict_id_state:
            return {"digits": seq[:13], "length": 13, "valid_format": True}
    return {"digits": "".join(digits), "length": len(digits), "valid_format": False}


def looks_like_consumer_id_input(text: str, *, in_id_state: bool) -> bool:
    digits = extract_digit_sequence(text)
    if len(digits) >= 10:
        return True
    if in_id_state and len(digits) >= 3:
        return True
    # If user pasted a 13 digit number with spaces/dashes
    compact = "".join(ch for ch in text if ch.isdigit())
    return len(compact) >= 11


def find_consumer(conn: sqlite3.Connection, consumer_number: str) -> dict | None:
    row = conn.execute(
        """
        SELECT c.*, s.name AS office_name, s.official_display_name AS office_display_name,
               s.code AS office_code, s.is_fictional AS office_is_fictional
        FROM consumers c
        JOIN section_offices s ON s.id = c.section_office_id
        WHERE c.consumer_number = ? AND c.is_active = 1
        """,
        (consumer_number,),
    ).fetchone()
    return dict(row) if row else None


def name_or_address_matches(consumer: dict, answer: str) -> bool:
    """Check whether the caller's answer matches registered name OR registered locality words.

    Uses Malayalam substrings (>=3 chars) or Latin words (>=3 chars) from name/name_ml and
    registered_address (locality words like area names, not generic words like 'demo' or 'house').
    """
    text = (answer or "").strip().lower()
    if len(text) < 2:
        return False

    # Malayalam: check substrings of tokens from consumer's name_ml (each word or meaningful part)
    import re
    ml_words = re.findall(r"[\u0d00-\u0d7f]{3,}", consumer.get("name_ml") or "")
    # Strip common honorific prefixes like ശ്രീ/ശ്രീമതി if present
    clean_ml_words = [w for w in ml_words if w not in ("ശ്രീ", "ശ്രീമതി")]
    for w in clean_ml_words:
        if w in text or (len(w) >= 5 and w[:4] in text):
            return True
    # Full Malayalam name token match without spaces
    ml_compact = re.sub(r"\s+", "", consumer.get("name_ml") or "")
    if ml_compact and ml_compact in re.sub(r"\s+", "", text):
        return True

    # Latin words in name
    lat_words = re.findall(r"[A-Za-z]{4,}", consumer.get("name") or "")
    stop_lat = {"demo", "synthetic", "kumar", "kumari"}
    for w in lat_words:
        lw = w.lower()
        if lw in stop_lat:
            continue
        if lw in text:
            return True

    # Address locality: check address tokens excluding generic labels
    generic_ml = {"വീട്", "നം", "സിന്തറ്റിക്", "ഡെമോ", "വിലാസം", "കണ്ണൂർ", "സിമുലേറ്റഡ്", "പ്രദേശം", "പരീക്ഷണത്തിനുള്ളത്", "മാത്രം"}
    generic_en = {"demo", "simulated", "synthetic", "area", "north", "south", "section", "kannur"}
    addr = consumer.get("registered_address") or ""
    for w in re.findall(r"[\u0d00-\u0d7f]{4,}", addr):
        if w not in generic_ml and w in text:
            return True
    for w in re.findall(r"[A-Za-z]{5,}", addr):
        if w.lower() not in generic_en and w.lower() in text:
            return True
    return False


def mask_consumer_for_prompt(consumer: dict) -> dict:
    """Safe partial preview BEFORE identity match: does NOT reveal full name or phone."""
    return {
        "consumer_number": consumer["consumer_number"],
        "connection_type": consumer["connection_type"],
        "district": consumer["district"],
        "is_synthetic": bool(consumer["is_synthetic"]),
    }


def public_consumer_details(consumer: dict) -> dict:
    """Full details returned ONLY after identity match or for authorised office dashboard users."""
    return {
        "id": consumer["id"],
        "consumer_number": consumer["consumer_number"],
        "name": consumer["name"],
        "name_ml": consumer["name_ml"],
        "registered_address": consumer["registered_address"],
        "district": consumer["district"],
        "connection_type": consumer["connection_type"],
        "section_office_id": consumer["section_office_id"],
        "office_name": consumer.get("office_name") or consumer.get("office_display_name") or "",
        "is_synthetic": bool(consumer.get("is_synthetic", True)),
        "synthetic_label": "SYNTHETIC DEMO CONSUMER — fictional record, not a real KSEB account",
    }


def step_verify_consumer(conn: sqlite3.Connection, session: dict, message: str) -> dict:
    """Handle messages while session is in CONSUMER_ID_COLLECTION or CONSUMER_VERIFICATION.

    session keys expected: state, consumer_id, is_verified, slots (dict), idempotency_key etc.
    Returns dict with:
      action: 'got_id' | 'invalid_id' | 'consumer_not_found' | 'need_name_or_place' |
              'matched_show_confirm' | 'verified' | 'rejected_id'
      reply_ml: str (spoken-friendly, polite Malayalam, respectful താങ്കൾ register)
      consumer_id: optional new consumer id
      is_verified: updated bool
      caller_confirmed_connection: updated bool
      slots_updates: dict
      ui_card: dict|None (extra structured info for screen display)
    """
    state = session.get("state", "CONSUMER_ID_COLLECTION")
    slots = dict(session.get("slots") or {})

    if state == "CONSUMER_ID_COLLECTION":
        # Allow user to explicitly give consumer number with surrounding words like "number is ..."
        info = extract_13_digit_or_partial(message, strict_id_state=True)
        digits = info["digits"]
        if info["valid_format"]:
            consumer = find_consumer(conn, digits)
            if consumer is None:
                return {
                    "action": "consumer_not_found",
                    "reply_ml": (
                        f"താങ്കൾ പറഞ്ഞ നമ്പർ ({len(digits)} അക്കം) നമ്മുടെ ഡെമോ ഡാറ്റാബേസില് ലഭ്യമല്ല. "
                        "സ്ക്രീനിൽ നൽകിയിട്ടുള്ള ഡെമോ കൺസ്യൂമർ നമ്പറുകളിലൊന്ന് ഉപയോഗിച്ചു നോക്കുമോ? "
                        "ഓർമ്മയ്ക്ക്, നമുക്ക് KSEB-ന്റെ യഥാർത്ഥ സെർവറുകളിലേക്ക് പ്രവേശനം ഇല്ല."
                    ),
                    "slots_updates": {"consumer_number": digits},
                    "is_verified": False,
                    "caller_confirmed_connection": False,
                    "ui_card": {"error_type": "consumer_not_found", "consumer_number": digits},
                }
            return {
                "action": "got_id",
                "consumer_id": consumer["id"],
                "reply_ml": (
                    f"13 അക്ക കൺസ്യൂമർ നമ്പർ ({digits}) നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ കണ്ടെത്തി. "
                    "സുരക്ഷയ്ക്കായി, ഈ കണക്ഷന്റെ രജിസ്റ്റർ ചെയ്ത ഉപഭോക്താവിന്റെ പേര് അല്ലെങ്കിൽ "
                    "ആ വിലാസത്തിലെ പ്രദേശത്തിന്റെ പേര് ദയവായി പറയാമോ?"
                ),
                "slots_updates": {"consumer_number": digits},
                "is_verified": False,
                "caller_confirmed_connection": False,
                "ui_card": {
                    "mode": "simulated_verification",
                    "masked_info": mask_consumer_for_prompt(consumer),
                    "simulated_notice": SIMULATED_LABEL_ML,
                },
            }
        else:
            extra = f" ഇത് കിട്ടിയത് {len(digits)} അക്കം ആണ്." if digits else ""
            return {
                "action": "invalid_id",
                "reply_ml": (
                    f"കൺസ്യൂമർ നമ്പർ കൃത്യം 13 അക്കമാണ്.{extra} "
                    "ദയവായി ഡെമോ കൺസ്യൂമർ നമ്പർ വീണ്ടും പറയുക അല്ലെങ്കിൽ ടൈപ്പ് ചെയ്യുക."
                ),
                "slots_updates": {"consumer_number": digits} if digits else {},
                "is_verified": False,
                "caller_confirmed_connection": False,
                "ui_card": {"error_type": "invalid_consumer_number", "received_digits": digits, "expected_length": 13},
            }

    # state == CONSUMER_VERIFICATION
    cid = session.get("consumer_id")
    consumer = None
    if cid:
        row = conn.execute(
            """
            SELECT c.*, s.name AS office_name FROM consumers c
            JOIN section_offices s ON s.id = c.section_office_id
            WHERE c.id = ?
            """,
            (cid,),
        ).fetchone()
        consumer = dict(row) if row else None
    if consumer is None:
        return {
            "action": "need_reenter_id",
            "reply_ml": "വീണ്ടും കൺസ്യൂമർ നമ്പർ പരിശോധിക്കാം. ദയവായി 13 അക്ക കൺസ്യൂമർ നമ്പർ പറയുക.",
            "slots_updates": {},
            "is_verified": False,
            "caller_confirmed_connection": False,
        }

    # Did user change consumer number mid-verification? Support re-entering valid 13-digit number:
    info = extract_13_digit_or_partial(message, strict_id_state=False)
    if looks_like_consumer_id_input(message, in_id_state=False) and info["valid_format"] and info["digits"] != consumer["consumer_number"]:
        return {
            "action": "switch_consumer_id",
            "consumer_id": None,
            "next_state": "CONSUMER_ID_COLLECTION",
            "reply_ml": "ശരി, പുതിയ 13 അക്ക കൺസ്യൂമർ നമ്പർ പറയുക.",
            "slots_updates": {"consumer_number": info["digits"]},
            "is_verified": False,
            "caller_confirmed_connection": False,
        }

    from .workflow_slots import is_yes, is_no

    if not slots.get("identity_matched"):
        if name_or_address_matches(consumer, message):
            slots["identity_matched"] = True
            return {
                "action": "matched_show_confirm",
                "reply_ml": (
                    f"നമ്മുടെ സിമുലേറ്റഡ് ഡെമോ റെക്കോർഡിൽ ഈ കണക്ഷന്റെ പേര് {consumer['name_ml']} ആണ്, "
                    f"രജിസ്റ്റർ ചെയ്ത വിലാസം: {consumer['registered_address']}. "
                    "ഈ കണക്ഷന്റെ കാര്യമാണ് നമ്മൾ ഇപ്പോൾ റിപ്പോർട്ട് ചെയ്യുന്നത് എന്ന് ഉറപ്പാണോ? "
                    "ശരിയെങ്കിൽ 'അതെ ശരിയാണ്' എന്ന് പറയുക."
                ),
                "slots_updates": {"identity_matched": True},
                "is_verified": False,
                "caller_confirmed_connection": False,
                "ui_card": {
                    "consumer": public_consumer_details(consumer),
                    "verification_label": "SIMULATED VERIFICATION — identity details matched in local demo database only",
                    "awaiting_connection_confirm": True,
                },
            }
        return {
            "action": "need_name_or_place",
            "reply_ml": (
                "സുരക്ഷയ്ക്കായി, കൺസ്യൂമർ നമ്പർ മാത്രം മതിയാകില്ല. ഈ കണക്ഷൻ രജിസ്റ്റർ ചെയ്ത ഉപഭോക്താവിന്റെ "
                "പേര് അല്ലെങ്കിൽ വിലാസത്തിലെ പ്രദേശത്തിന്റെ പേര് ഒന്ന് പറയാമോ? "
                "(ഡെമോ ടെസ്റ്റ് ആയി ആണെങ്കിൽ സ്ക്രീനിലെ ഡെമോ പേര് ബട്ടൺ അമർത്താമോ?)"
            ),
            "slots_updates": {},
            "is_verified": False,
            "caller_confirmed_connection": False,
            "ui_card": {"need_identity_detail": True},
        }

    # Already identity_matched: waiting for explicit connection confirmation
    if is_yes(message):
        return {
            "action": "verified",
            "reply_ml": (
                f"ശരി. ഈ കണക്ഷനുമായി ബന്ധപ്പെട്ടതാണെന്ന് സ്ഥിരീകരിച്ചു. "
                f"{SIMULATED_LABEL_ML} "
                "അടുത്ത ചോദ്യത്തിലേക്ക് പോകാം."
            ),
            "slots_updates": {},
            "is_verified": True,
            "caller_confirmed_connection": True,
            "ui_card": {
                "consumer": public_consumer_details(consumer),
                "verified_simulated": True,
            },
        }
    if is_no(message):
        return {
            "action": "rejected_connection",
            "next_state": "CONSUMER_ID_COLLECTION",
            "consumer_id": None,
            "reply_ml": "ഠിക്ക്. മറ്റൊരു കണക്ഷന്റെ പ്രശ്നം ആണെങ്കിൽ അതിന്റെ 13 അക്ക കൺസ്യൂമർ നമ്പർ പറയുക.",
            "slots_updates": {"identity_matched": False},
            "is_verified": False,
            "caller_confirmed_connection": False,
        }
    return {
        "action": "repeat_confirm_connection",
        "reply_ml": "ഈ കണക്ഷനുമായാണ് പ്രശ്നമെന്ന് ഉറപ്പാണോ? അതെങ്കിൽ 'അതെ' അല്ലെങ്കിൽ 'മറ്റൊരു കണക്ഷനാണ്' എന്ന് പറയുക.",
        "slots_updates": {},
        "is_verified": False,
        "caller_confirmed_connection": False,
    }
