"""Backend-enforced conversation engine for Voice-to-KSEB standalone platform.

Coordinates the 13 workflow states. All state transitions go through `workflow._go` /
`set_state` which validate `ALLOWED_TRANSITIONS` AND registration invariants (verification,
caller connection confirmation, required slots, final confirmation, committed DB ref).

Privacy / safety / honesty invariants enforced here:
- Verification is SIMULATED against local demo SQLite DB only; registered name/address are
  NEVER shown merely because a 13-digit number was typed (handled in `verification.py`).
- Emergency override works at ANY state: Malayalam safety speech + 9496010101 / 112 / 1912 FIRST,
  `HUMAN_ESCALATION`, `escalation_records` row — NEVER delayed for consumer number.
- #11 hazard report created in `complaints` ONLY after explicit caller confirmation that nobody
  is injured/at risk (and after `location` + non-random office assignment). Otherwise escalate.
- Group A (17 subcats) -> `consumer_complaint` after simulated verification + required slots.
- Group B (20 subcats) -> `public_infrastructure_report` WITHOUT consumer number/verification;
  office chosen from explicit area keyword match or explicit user office selection (never random).
- 51 guidance-only subcats (4 consent/position + Billing 8 + SADS 14 + New Connection 1 +
  Data Correction 1 + Solar 4 + Grievance 13 + Theft 4 + Misconduct 2) NEVER create rows in
  `complaints` and NEVER imply an official application was submitted. They produce
  `DOCUMENT_GUIDANCE` from `official_procedure_references` and can optionally save a
  `guidance_records` row (with `official_application_submitted=0`).
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import uuid
from typing import Any

from .classifier import (
    classify,
    detect_emergency,
    extract_landmark,
    load_taxonomy,
    match_office,
    mentions_injury_or_active_risk,
    mentions_no_one_at_risk,
    score_categories,
)
from .complaints import (
    STANDALONE_REG_NOTE,
    ServiceError,
    log_escalation,
    register_from_session,
    safety_message_ml,
    save_guidance_record,
)
from .procedures import HONESTY_FOOTER_ML, build_guidance_bundle
from .schema import transaction
from .verification import SIMULATED_LABEL_ML, step_verify_consumer
from .workflow import (
    ALLOWED_TRANSITIONS,
    InvalidTransition,
    get_rule_for_subcategory,
    persist_state,
    rule_allows_registration,
    set_state,
    validate_transition,
)
from .workflow_slots import (
    SLOT_LABELS_ML,
    SLOT_QUESTIONS_ML,
    extract_slot_answer,
    is_no,
    is_yes,
)

from .voice_persona import (
    CALL_WELCOME_ML,
    build_spoken_reply_ml as _vp_spoken_reply,
    clean_for_spoken_line as _vp_clean_line,
    is_confused_request as _vp_is_confused,
    is_no_consumer_number_available as _vp_no_cn,
    is_pure_greeting as _vp_is_greeting,
    is_repeat_request as _vp_is_repeat,
    no_cn_available_reply as _vp_no_cn_reply,
    short_explanation_for_pending as _vp_explain_pending,
    short_prompt_for_pending as _vp_prompt_pending,
    general_loop_breaker as _vp_loop_breaker,
)

WELCOME_ML = CALL_WELCOME_ML

STATE_LABELS_ML = {
    "GREETING": "സ്വാഗതം",
    "ISSUE_IDENTIFICATION": "പ്രശ്നം തിരിച്ചറിയുന്നു",
    "CLASSIFICATION": "വിഭാഗം വ്യക്തമാക്കുന്നു",
    "FOLLOW_UP": "വ്യക്തീകരണ ചോദ്യങ്ങൾ / ഹസാർഡ് പരിശോധന",
    "CONSUMER_ID_COLLECTION": "13 അക്ക കൺസ്യൂമർ നമ്പർ ഘട്ടം",
    "CONSUMER_VERIFICATION": "പരിശോധന (സിമുലേറ്റഡ്)",
    "INFORMATION_COLLECTION": "പരാതി വിവരങ്ങൾ ശേഖരിക്കുന്നു",
    "DOCUMENT_GUIDANCE": "ഔദ്യോഗിക രേഖ / നടപടിക്രമ മാർഗനിർദ്ദേശം",
    "FINAL_CONFIRMATION": "സ്ഥിരീകരണ ഘട്ടം",
    "COMPLAINT_REGISTRATION": "ഡാറ്റാബേസിൽ രജിസ്റ്റർ ചെയ്യുന്നു",
    "REGISTRATION_SUCCESS": "രജിസ്ട്രേഷൻ പൂർത്തിയായി",
    "HUMAN_ESCALATION": "ഹ്യൂമൻ സഹായം / ഔദ്യോഗിക അടിയന്തര നമ്പറുകൾ",
    "CONVERSATION_COMPLETED": "സംഭാഷണം പൂർത്തിയായി",
}

HUMAN_SUPPORT_PHRASES = (
    "human support", "human help", "talk to human", "speak to human", "speak to an agent", "human agent",
    "customer care representative", "speak to officer", "speak to staff", "speak to someone",
    "ഹ്യൂമൻ സഹായം", "ഹ്യൂമൻ ഹെൽപ്പ്", "മനുഷ്യനുമായി സംസാരിക്കണം", "ജീവനക്കാരനുമായി സംസാരിക്കണം",
    "സംസാരിക്കാൻ ആള് വേണം", "സംസാരിക്കാന് ആള് വേണം", "സംസാരിക്കാൻ ആള്", "ജീവനക്കാരനെ വിളിക്കൂ",
    "ജീവനക്കാരനെ കൂടിക്കാനം", "കസ്റ്റമർ കെയർ ജീവനക്കാരനെ", "കെ എസ് ഇ ബി ഹെൽപ്പ് ലൈൻ ക്ലറ്ക്ക്",
)

NEW_TOPIC_PHRASES = (
    "പുതിയ വിഷയം", "പുതിയ പരാതി", "മറ്റൊരു വിഷയം", "മറ്റൊരു പ്രശ്നം", "പുതിയ പ്രശ്നം പറയാം",
    "start over", "new topic", "new complaint", "restart topic", "തുടങ്ങാവുന്നതേയുള്ളൂ",
)


def _is_human_support_request(text: str) -> bool:
    t = (text or "").lower().strip()
    if not t:
        return False
    return any(p in t for p in HUMAN_SUPPORT_PHRASES)


def _is_new_topic_request(text: str) -> bool:
    t = (text or "").lower().strip()
    return any(p in t for p in NEW_TOPIC_PHRASES)


# ---------------------------------------------------------------------------
# Session persistence & safe state helpers
# ---------------------------------------------------------------------------

def _row_to_session(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    try:
        d["slots"] = json.loads(d.get("slots_json") or "{}")
    except Exception:
        d["slots"] = {}
    if not isinstance(d["slots"], dict):
        d["slots"] = {}
    d["state_label_ml"] = STATE_LABELS_ML.get(d["state"], d["state"])
    return d


def get_session(conn: sqlite3.Connection, session_ref: int | str) -> dict | None:
    if isinstance(session_ref, int) or str(session_ref).isdigit() and isinstance(session_ref, int):
        row = conn.execute("SELECT * FROM conversation_sessions WHERE id=?", (int(session_ref),)).fetchone()
    else:
        row = conn.execute("SELECT * FROM conversation_sessions WHERE session_key=?", (str(session_ref),)).fetchone()
    return _row_to_session(row)


def load_session_any(conn: sqlite3.Connection, session_ref: int | str) -> dict | None:
    if isinstance(session_ref, int):
        row = conn.execute("SELECT * FROM conversation_sessions WHERE id=?", (int(session_ref),)).fetchone()
        return _row_to_session(row)
    s = str(session_ref)
    if s.isdigit():
        row = conn.execute("SELECT * FROM conversation_sessions WHERE id=?", (int(s),)).fetchone()
    else:
        row = conn.execute("SELECT * FROM conversation_sessions WHERE session_key=?", (s,)).fetchone()
    return _row_to_session(row)


def create_session(conn: sqlite3.Connection, *, initial_message: str | None = None, language: str = "ml") -> dict:
    skey = f"vk-{secrets.token_hex(10)}"
    with transaction(conn) as c:
        c.execute(
            "INSERT INTO conversation_sessions (session_key, state, language, idempotency_key) VALUES (?, 'GREETING', ?, ?)",
            (skey, language or "ml", f"intent-{uuid.uuid4().hex[:16]}"),
        )
    session = get_session(conn, skey)
    assert session is not None
    if initial_message:
        out = process_user_turn(conn, skey, initial_message, input_mode="text")
        session = get_session(conn, skey)
        session["first_reply"] = out
    return session


def _apply_fields(conn: sqlite3.Connection, session: dict, fields: dict[str, Any]) -> None:
    """Persist non-state fields (incl. slots) and keep in-memory dict synced."""
    clean = {k: v for k, v in fields.items() if k in (
        "language", "category_id", "subcategory_id", "rule_id", "consumer_id", "is_verified",
        "caller_confirmed_connection", "confirmed_final", "pending_question", "emergency_flag",
        "result_ref", "result_kind", "assigned_office_id", "idempotency_key", "slots",
    )}
    if not clean:
        return
    persist_state(conn, session["id"], clean)
    for k, v in clean.items():
        if k == "slots":
            session["slots"] = dict(v or {})
        else:
            session[k] = v


def _go(conn: sqlite3.Connection, session: dict, target: str, *, extra_fields: dict[str, Any] | None = None, result_ref: str | None = None) -> None:
    """Move session to target state via shortest allowed transition path.

    Intermediate hops never include confirmation/registration-success gates (so invariants
    only run when actually entering those gated states with their real final data).
    """
    cur = session["state"]
    if extra_fields:
        _apply_fields(conn, session, extra_fields)

    if cur == target:
        if target in ("FINAL_CONFIRMATION", "COMPLAINT_REGISTRATION", "REGISTRATION_SUCCESS"):
            validate_transition(conn, session, target, result_ref=result_ref)
        return

    # BFS over ALLOWED_TRANSITIONS
    forbidden_inter = {"FINAL_CONFIRMATION", "COMPLAINT_REGISTRATION", "REGISTRATION_SUCCESS"}
    queue: list[list[str]] = [[cur]]
    visited = {cur}
    path: list[str] | None = None
    while queue:
        p = queue.pop(0)
        last = p[-1]
        for nxt in sorted(ALLOWED_TRANSITIONS.get(last, ())):
            if nxt in visited:
                continue
            new_p = p + [nxt]
            if nxt == target:
                path = new_p[1:]
                break
            if nxt in forbidden_inter:
                continue
            visited.add(nxt)
            queue.append(new_p)
        if path is not None:
            break
    if path is None:
        raise InvalidTransition(f"No valid state-machine path from {cur} to {target}")

    for hop in path:
        if hop == target:
            if result_ref is not None:
                session["result_ref"] = result_ref
            set_state(conn, session, hop, result_ref=result_ref)
        else:
            set_state(conn, session, hop)
    session["state"] = target
    session["state_label_ml"] = STATE_LABELS_ML.get(target, target)


def _reset_topic(conn: sqlite3.Connection, session: dict) -> None:
    """Reset classification / complaint context for a brand-new topic in the same session."""
    _apply_fields(
        conn,
        session,
        {
            "category_id": None,
            "subcategory_id": None,
            "rule_id": None,
            "consumer_id": None,
            "is_verified": 0,
            "caller_confirmed_connection": 0,
            "confirmed_final": 0,
            "slots": {"_intent_seed": uuid.uuid4().hex[:10]},
            "pending_question": "",
            "emergency_flag": 0,
            "result_ref": "",
            "result_kind": "",
            "assigned_office_id": None,
            "idempotency_key": f"intent-{uuid.uuid4().hex}",
        },
    )
    # Ensure we can transition to ISSUE_IDENTIFICATION from wherever we are
    target = "ISSUE_IDENTIFICATION"
    try:
        _go(conn, session, target)
    except InvalidTransition:
        # Pass through GREETING-adjacent allowed hops via CONVERSATION_COMPLETED/HUMAN_ESCALATION
        set_state(conn, session, "CONVERSATION_COMPLETED")
        set_state(conn, session, "ISSUE_IDENTIFICATION")


def _log_message(conn: sqlite3.Connection, session_id: int, role: str, content: str, *, input_mode: str = "text", intent_summary: str = "", state_at_time: str = "") -> None:
    mode = input_mode if input_mode in ("text", "voice", "quick_reply", "system") else "text"
    conn.execute(
        "INSERT INTO conversation_messages (session_id, role, content, input_mode, intent_summary, state_at_time) VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, role, content or "", mode, (intent_summary or "")[:200], state_at_time or ""),
    )


# ---------------------------------------------------------------------------
# Result / UI card assembly
# ---------------------------------------------------------------------------

def _get_offices(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM section_offices WHERE is_active=1 ORDER BY id").fetchall()]


def get_demo_fixtures(conn: sqlite3.Connection) -> dict:
    """Public SYNTHETIC demo fixtures (all offices labelled FICTIONAL, consumers SYNTHETIC)."""
    offices = [
        {
            "id": o["id"], "code": o["code"], "name": o["name"],
            "official_display_name": o["official_display_name"],
            "district": o["district"], "address_ml": o["address_ml"],
            "is_fictional": 1, "label": "FICTIONAL DEMO OFFICE",
        }
        for o in conn.execute("SELECT * FROM section_offices ORDER BY id").fetchall()
    ]
    consumers = [
        dict(r)
        for r in conn.execute(
            """
            SELECT c.id, c.consumer_number, c.name, c.name_ml, c.registered_address, c.district,
                   c.connection_type, c.section_office_id, c.is_synthetic, s.code AS office_code
            FROM consumers c JOIN section_offices s ON s.id=c.section_office_id
            WHERE c.is_synthetic=1 ORDER BY c.consumer_number
            """
        ).fetchall()
    ]
    for c in consumers:
        c["label"] = "SYNTHETIC DEMO CONSUMER (simulated verification)"
    return {"offices": offices, "consumers": consumers}


def _sub_badge(conn: sqlite3.Connection, sub: dict) -> str:
    rule = get_rule_for_subcategory(conn, int(sub["id"]))
    if rule is None:
        return "Guidance"
    if rule["direct_registration_allowed"]:
        return "Direct registration (Group A)"
    if rule["allow_public_report"]:
        return "Public report (Group B)"
    return "Guidance only"


def _compact_cat(cat: dict | None) -> dict | None:
    if not cat:
        return None
    return {
        "id": cat["id"], "ordinal": cat["ordinal"], "name": cat["name"],
        "display_name": cat.get("display_name", cat["name"]), "display_name_ml": cat.get("display_name_ml", ""),
        "group_code": cat.get("group_code", ""), "handler_type": cat.get("handler_type", ""),
    }


def _compact_sub(sub: dict | None, conn: sqlite3.Connection | None = None) -> dict | None:
    if not sub:
        return None
    d = {
        "id": sub["id"], "ordinal": sub["ordinal"], "display_name_en": sub["display_name_en"],
        "name_en": sub.get("name_en", sub["display_name_en"]), "name_ml": sub.get("name_ml", ""),
        "is_placeholder": sub["is_placeholder"], "consumer_number_required": sub["consumer_number_required"],
        "tier": sub.get("tier", ""),
    }
    if conn is not None and not sub["is_placeholder"]:
        rule = get_rule_for_subcategory(conn, int(sub["id"]))
        if rule:
            d["handler_type"] = rule["handler_type"]
            d["guidance_only"] = bool(rule["guidance_only"]) and not (rule["direct_registration_allowed"] or rule["allow_public_report"])
            d["badge_ml"] = (
                "Group A പരാതി" if rule["direct_registration_allowed"] else
                "Group B സ്ഥലം റിപ്പോർട്ട്" if rule["allow_public_report"] else
                "ഗൈഡൻസ് മാത്രം (Out of scope)"
            )
    return d


def build_result(
    conn: sqlite3.Connection,
    session: dict,
    reply_ml: str,
    *,
    prev_state: str | None = None,
    guidance: dict | None = None,
    ui_card: dict | None = None,
    cat_candidates: list[dict] | None = None,
    sub_candidates: list[dict] | None = None,
    quick_replies: list[str] | None = None,
    complaint: dict | None = None,
    guidance_record: dict | None = None,
    escalation: dict | None = None,
    duplicate_info: dict | None = None,
    spoken_override_ml: str | None = None,
) -> dict[str, Any]:
    # Re-read session so `state`, flags etc. are ground truth from DB
    fresh = get_session(conn, session["id"])
    if fresh is not None:
        session.update(fresh)

    cat_row = conn.execute("SELECT * FROM complaint_categories WHERE id=?", (session["category_id"],)).fetchone() if session.get("category_id") else None
    sub_row = conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (session["subcategory_id"],)).fetchone() if session.get("subcategory_id") else None
    off_row = conn.execute("SELECT id, code, name, official_display_name, is_fictional, district FROM section_offices WHERE id=?", (session["assigned_office_id"],)).fetchone() if session.get("assigned_office_id") else None

    consumer_info = None
    slots = session.get("slots") or {}
    # Reveal full consumer details ONLY if identity matched & confirmed (simulated) and on session consumer
    if session.get("consumer_id") and (slots.get("identity_matched") or session.get("is_verified")):
        cr = conn.execute(
            "SELECT c.*, s.name AS office_name FROM consumers c JOIN section_offices s ON s.id=c.section_office_id WHERE c.id=?",
            (session["consumer_id"],),
        ).fetchone()
        if cr:
            consumer_info = {
                "id": cr["id"], "consumer_number": cr["consumer_number"], "name": cr["name"], "name_ml": cr["name_ml"],
                "registered_address": cr["registered_address"], "connection_type": cr["connection_type"],
                "section_office_id": cr["section_office_id"], "office_name": cr["office_name"],
                "is_synthetic": bool(cr["is_synthetic"]), "synthetic_label": "SYNTHETIC DEMO CONSUMER",
            }

    rule_summary = None
    if session.get("subcategory_id"):
        rule = get_rule_for_subcategory(conn, int(session["subcategory_id"]))
        if rule:
            rule_summary = {
                "handler_type": rule["handler_type"],
                "consumer_number_required": bool(rule["consumer_number_required"]),
                "direct_registration_allowed": bool(rule["direct_registration_allowed"]),
                "allow_public_report": bool(rule["allow_public_report"]),
                "guidance_only": bool(rule["guidance_only"]) and not (rule["direct_registration_allowed"] or rule["allow_public_report"] or ((cat_row and int(cat_row["ordinal"]) == 11) and (session.get("slots") or {}).get("hazard_non_immediate"))),
                "required_slots": rule["required_slots"],
                "priority_label": rule["priority_label"],
                "priority_is_proposed": True,
            }

    spoken_ml = (
        _vp_spoken_reply(
            conn, session, reply_ml,
            guidance=guidance, consumer_info=consumer_info, complaint=complaint,
            guidance_record=guidance_record, escalation=escalation, ui_card=ui_card,
            cat=dict(cat_row) if cat_row else None, sub=dict(sub_row) if sub_row else None,
        )
        if spoken_override_ml is None else _vp_clean_line(spoken_override_ml, 520)
    )
    spoken_ml = spoken_ml.replace("KSEB", "കെ എസ് ഇ ബി")
    return {
        "session_id": session["id"],
        "session_key": session["session_key"],
        "state": session["state"],
        "previous_state": prev_state or session["state"],
        "state_label_ml": STATE_LABELS_ML.get(session["state"], session["state"]),
        "reply_ml": spoken_ml,
        "spoken_reply_ml": spoken_ml,
        "reply_text": spoken_ml,
        "category": _compact_cat(dict(cat_row)) if cat_row else None,
        "subcategory": _compact_sub(dict(sub_row), conn) if sub_row else None,
        "rule": rule_summary,
        "assigned_office": dict(off_row) if off_row else None,
        "assigned_office_id": session.get("assigned_office_id"),
        "consumer": consumer_info,
        "slots": dict(session.get("slots") or {}),
        "is_verified": bool(session.get("is_verified")),
        "caller_confirmed_connection": bool(session.get("caller_confirmed_connection")),
        "confirmed_final": bool(session.get("confirmed_final")),
        "emergency": bool(session.get("emergency_flag")),
        "result_ref": session.get("result_ref") or "",
        "result_kind": session.get("result_kind") or "",
        "pending_question": session.get("pending_question") or "",
        "guidance": guidance,
        "cat_candidates": cat_candidates or [],
        "sub_candidates": sub_candidates or [],
        "quick_replies": quick_replies or [],
        "ui_card": ui_card,
        "complaint": complaint,
        "guidance_record": guidance_record,
        "escalation": escalation,
        "duplicate_info": duplicate_info,
        "simulated_verification": True,
        "standalone_platform": True,
        "is_official_kseb_ticket": False,
        "workflow_states": list(ALLOWED_TRANSITIONS.keys()),
    }


# ---------------------------------------------------------------------------
# Emergency & Human Support escalations (always instant, never consumer-gated)
# ---------------------------------------------------------------------------

def _do_emergency(conn: sqlite3.Connection, session: dict, trigger_text: str) -> dict:
    tax = load_taxonomy(conn)
    cat10 = tax["cats_by_ordinal"][10]
    sub10 = next(s for s in tax["subs_by_cat"][cat10["id"]] if s["is_placeholder"])
    slots = dict(session.get("slots") or {})
    # Save location/landmark if caller mentioned one — but NEVER block escalation for missing location
    loc = extract_slot_answer("location", trigger_text) or str(slots.get("location") or "")
    lm = extract_landmark(trigger_text) or str(slots.get("landmark") or "")
    if loc:
        slots["location"] = loc[:180]
    if lm:
        slots["landmark"] = lm[:120]

    reason = f"Emergency reported (cat 10 ACCIDENT/EMERGENCY RELATED). Caller words: {trigger_text[:180]}"
    esc = log_escalation(
        conn,
        {**session, "category_id": cat10["id"], "slots": slots},
        reason=reason,
        location_text=str(slots.get("location") or ""),
        callback_number=str(slots.get("callback_number") or ""),
        notes=f"Previous state: {session['state']}. Consumer verification skipped intentionally for safety.",
        severity="Emergency",
    )
    _apply_fields(
        conn,
        session,
        {
            "category_id": cat10["id"],
            "subcategory_id": sub10["id"],
            "rule_id": (get_rule_for_subcategory(conn, int(sub10["id"])) or {}).get("id"),
            "is_verified": session.get("is_verified") or 0,
            "confirmed_final": 0,
            "slots": slots,
            "pending_question": "",
            "emergency_flag": 1,
            "result_ref": esc["reference_number"],
            "result_kind": "escalation",
        },
    )
    _go(conn, session, "HUMAN_ESCALATION")

    reply = (
        safety_message_ml()
        + " ഇവിടെ അധികം കാത്തിരിക്കേണ്ടതില്ല — കൺസ്യൂമർ നമ്പർ പറയാൻ ആവശ്യമില്ലാത്തതാണ്, നേരിട്ട് കെ എസ് ഇ ബി അപകട സഹായ നമ്പറിലേക്ക് വിളിക്കുക. "
        + f"നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ അടിയന്തര റിക്കോർഡ് സേവ് ചെയ്തിട്ടുണ്ട് (റഫറൻസ് {esc['reference_number']}). "
        + "ഈ പ്ലാറ്റ്ഫോം നിങ്ങൾക്കു വേണ്ടി ഫോൺ കോൾ ചെയ്തോ ട്രാൻസ്ഫർ ചെയ്തോ കൊടുക്കുന്നില്ല — നിങ്ങൾ തന്നെ 9496010101 അല്ലെങ്കിൽ 112 എന്ന നമ്പറിൽ ഉടൻ വിളിക്കണം."
    )
    # Use digits clearly so TTS reads clean emergency numbers, then summary card
    out_em = build_result(
        conn, session, reply,
        escalation=esc,
        ui_card={
            "type": "emergency",
            "title_ml": "അടിയന്തര അപകടം — ഉടൻ സഹായം വിളിക്കുക!",
            "safety_ml": safety_message_ml(),
            "numbers": [
                {"label_ml": "KSEB വൈദ്യുതി അപകട സഹായം", "number": "9496010101", "primary": True},
                {"label_ml": "Fire / Rescue / General Emergency", "number": "112", "primary": True},
                {"label_ml": "KSEB 24x7 Customer Care", "number": "1912"},
            ],
            "safety_bullets_ml": [
                "വയർ, പോൾ, മരം, ലോഹവസ്തുക്കൾ അല്ലെങ്കിൽ വെള്ളം ഒന്നും സ്പർശിക്കരുത്.",
                "സ്ഥലത്തിൽ നിന്ന് കുറഞ്ഞത് 8 മീറ്റർ അകലെ നിൽക്കുക, മറ്റുള്ളവരേയും അകറ്റുക.",
                "സ്വന്തം മെയിൻ സ്വിച്ച് ഓഫാക്കുന്നത് സുരക്ഷിതമാണെങ്കിൽ മാത്രം ചെയ്യുക.",
                "9496010101 (KSEB അപകടം) അല്ലെങ്കിൽ 112 (അഗ്നിശമനം/അടിയന്തരം) വിളിക്കുക.",
            ],
            "escalation_record": esc,
            "honest_note_ml": "ഇത് ഔദ്യോഗിക ടിക്കറ്റ് അല്ല; ഈ ഡെമോ പ്ലാറ്റ്ഫോം സ്വയം ഫോൺ കോൾ ട്രാൻസ്ഫർ ചെയ്യുന്നില്ല. മുകളിലെ ഔദ്യോഗിക നമ്പറുകളിൽ നിങ്ങൾ നേരിട്ട് വിളിക്കുക.",
        },
        quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
    )
    out_em["classifier_provider"] = "deterministic_emergency_guard"
    return out_em


def _do_human_support(conn: sqlite3.Connection, session: dict, reason_extra: str = "") -> dict:
    slots = session.get("slots") or {}
    esc = log_escalation(
        conn,
        session,
        reason=f"Caller requested human support. {reason_extra[:180]}",
        callback_number=str(slots.get("callback_number") or ""),
        notes="Non-emergency human support request from conversation session.",
        severity="Human Support",
    )
    _apply_fields(
        conn,
        session,
        {
            "emergency_flag": 0,
            "pending_question": "",
            "result_ref": esc["reference_number"],
            "result_kind": "escalation",
            "confirmed_final": 0,
        },
    )
    _go(conn, session, "HUMAN_ESCALATION")
    reply = (
        "താങ്കൾക്ക് ജീവനക്കാരുമായി നേരിട്ട് സംസാരിക്കണമെന്ന് ഞാൻ മനസ്സിലാക്കി. "
        "കേരളത്തിനുള്ളിൽ KSEB ന്റെ 24x7 ടോൾ ഫ്രീ നമ്പറായ 1912 വിളിക്കുക — റെക്കോർഡ് ചെയ്ത സന്ദേശത്തിന് ശേഷം 19 ഡയൽ ചെയ്താൽ മലയാളത്തിൽ സംസാരിക്കുന്ന ജീവനക്കാരനെ കിട്ടാം. "
        "കേരളത്തിന് പുറത്ത് നിന്ന് വിളിക്കുകയാണെങ്കിൽ 0471 2555544 ഉം IVR അല്ലെങ്കിൽ വാട്ട്‌സാപ്പ് ആയി 9496001912 ഉം ഉപയോഗിക്കാം. "
        f"നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ ഹ്യൂമൻ സഹായ ആവശ്യകത രേഖപ്പെടുത്തി (റഫറൻസ് {esc['reference_number']}). "
        "പക്ഷേ, ഈ ഡെമോ സംവിധാനത്തിന് താങ്കളുടെ ഫോൺ കോൾ യാന്ത്രികമായി മറ്റൊരിടത്തേക്ക് ട്രാൻസ്ഫർ ചെയ്യാൻ കഴിയില്ല — അതിനാൽ ഔദ്യോഗിക സഹായത്തിനായി മുകളിലെ നമ്പറുകളിൽ ഫോൺ ചെയ്യുക."
    )
    return build_result(
        conn, session, reply,
        escalation=esc,
        ui_card={
            "type": "human_support",
            "title_ml": "ജീവനക്കാരുമായുള്ള സഹായം (Human Support)",
            "reference": esc["reference_number"],
            "numbers": [
                {"label_ml": "1912 (കേരളത്തിനുള്ളിൽ ടോൾ ഫ്രീ — Malayalam CRA-യ്ക്ക് 19 ഡയൽ ചെയ്യുക)", "number": "1912"},
                {"label_ml": "കേരളത്തിന് പുറത്ത് നിന്ന്", "number": "0471-2555544"},
                {"label_ml": "IVR & WhatsApp (എല്ലാ സംസ്ഥാനങ്ങളിലും)", "number": "9496001912"},
            ],
            "honest_note_ml": "ഈ പ്രോട്ടോടൈപ്പ് താങ്കളുടെ കോൾ സ്വയം ട്രാൻസ്ഫർ ചെയ്യുന്നില്ല; ഔദ്യോഗിക KSEB ചാനലിലേക്ക് താങ്കൾ നേരിട്ട് കോൾ ചെയ്യുക.",
        },
        quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
    )


# ---------------------------------------------------------------------------
# Choice resolution (category & subcategory)
# ---------------------------------------------------------------------------

def _resolve_category_from_text(text: str, tax: dict, candidates: list[dict] | None = None) -> dict | None:
    t = (text or "").strip().lower()
    if not t:
        return None
    cands = candidates or list(tax["categories"])
    # 1) Explicit ordinal like "category 13", "cat 5", "#5", pure number "5" when cands has 5
    m = re.search(r"(?:category|cat|വിഭാഗം|നമ്പർ|category number)\s*(?:#|നമ്പർ)?\s*(\d{1,2})\b", t)
    if not m and re.fullmatch(r"\s*(\d{1,2})\s*", t):
        m = re.fullmatch(r"\s*(\d{1,2})\s*", t)
    if m:
        ordn = int(m.group(1))
        # Prefer candidates match first when pending candidates exist and ordn is 1..len(cands) position
        if candidates and 1 <= ordn <= len(candidates):
            # Only interpret as position if it's NOT explicitly 'category N'
            raw_explicit = re.search(r"(?:category|cat|വിഭാഗം)\s*(?:#)?\s*\d{1,2}", t)
            if not raw_explicit and not any(c["ordinal"] == ordn for c in candidates):
                return candidates[ordn - 1]
        for c in tax["categories"]:
            if c["ordinal"] == ordn and (not candidates or c in candidates or ordn in [x["ordinal"] for x in candidates]):
                # If candidates restricted, prefer matching candidate
                if candidates:
                    for cc in candidates:
                        if cc["ordinal"] == ordn:
                            return cc
                return c
    # 2) Match exact English name or Malayalam display name or distinct Malayalam words
    best = None
    best_score = 0
    for c in cands:
        sc = 0
        nm = c["name"].lower()
        if nm in t:
            sc += 40
        dm = (c.get("display_name_ml") or "").lower()
        # Malayalam parenthetical keywords like (പവർ ഇല്ലാത്തത്)
        import re as _re
        for mlw in _re.findall(r"[\u0d00-\u0d7f]{4,}", dm):
            if mlw in t:
                sc += max(sc, min(35, len(mlw) * 4))
        if sc > best_score:
            best_score = sc
            best = c
    if best_score >= 15:
        return best
    # 3) score_categories top match among candidates
    ranked = score_categories(t)
    cand_ords = {c["ordinal"] for c in cands}
    for ordn, sc, _ in ranked:
        if ordn in cand_ords and sc >= 20:
            for c in cands:
                if c["ordinal"] == ordn:
                    return c
    return None


def _resolve_sub_from_text(text: str, subs: list[dict]) -> dict | None:
    t = (text or "").strip()
    tl = t.lower()
    if not t or not subs:
        return None

    # Direct numeric position in displayed candidate chips (1..len)
    s_plain = tl.strip()
    if re.fullmatch(r"\d{1,2}", s_plain):
        n = int(s_plain)
        if 1 <= n <= len(subs):
            return subs[n - 1]

    # Exact official English sub name (substring or near-exact) -> longest wins
    best_len = 0
    best_sub = None
    for s in subs:
        for cand_s in (s.get("display_name_en") or "", s.get("name_en") or ""):
            c_low = cand_s.lower().strip()
            c_sp = " ".join(c_low.split())
            if len(c_sp) >= 5 and (c_low in tl or c_sp in " ".join(tl.split())):
                if len(c_sp) > best_len:
                    best_len = len(c_sp)
                    best_sub = s
    if best_sub is not None:
        return best_sub

    # Malayalam `name_ml` match (exact or most distinctive Malayalam words)
    best_ml_score = 0
    best_ml_sub = None
    ml_text = t
    for s in subs:
        nm = (s.get("name_ml") or "").strip()
        if not nm:
            continue
        score = 0
        if nm in ml_text:
            score = len(nm) + 30
        else:
            for w in re.findall(r"[\u0d00-\u0d7f]{4,}", nm):
                if w in ml_text:
                    score += len(w) * 3
        if score > best_ml_score:
            best_ml_score = score
            best_ml_sub = s
    if best_ml_score >= 18:
        return best_ml_sub

    # Keyword scoring restricted to `subs`
    from .classifier import match_subcategory_from_candidates
    sub, conf, _ = match_subcategory_from_candidates(t, subs)
    if sub is not None and conf >= 0.55:
        return sub
    return None


# ---------------------------------------------------------------------------
# Slots, office assignment & confirmation builders
# ---------------------------------------------------------------------------

def _credible_location(text: str, offices: list[dict]) -> str:
    """Return a clean location string ONLY when text contains a real locality/landmark signal.

    Never mistakes generic phrases like 'തെരുവ് വിളക്ക് കത്തുന്നില്ല' (street light not working)
    for a location name.
    """
    from .seed import FICTIONAL_OFFICES
    t = (text or "").strip()
    if len(t) < 3:
        return ""
    tl = t.lower()
    if _vp_is_confused(t) or _vp_is_repeat(t) or any(bw in tl for bw in ("ജ്ഞാപക", "മനസ്സില", "മനസില", "കേട്ടില്ല", "പറയുന്ന", "പറ്റിയ", "പറ്റില്ല", "ബുദ്ധിമുട്ട്", "ബുദ്ധിമുട്ടില്ല", "അറിയില്ല", "ഞാനറിയില്ല", "അറിയുന്നില്ല")):
        return ""
    # Longest area keyword from our FICTIONAL office keyword table (specific beats generic 'തലശ്ശേരി')
    matched_kw = ""
    for off in FICTIONAL_OFFICES:
        for kw in off["area_keywords"]:
            if kw.lower() in tl and len(kw) > len(matched_kw):
                matched_kw = kw
    if matched_kw:
        # Keep caller's phrase concise if short, else use matched area keyword cleanly
        words = t.split()
        if 1 <= len(words) <= 6 and not any(pw in tl for pw in ("വിളക്ക്", "കത്തുന്നില്ല", "പോയി", "മീറ്റർ")):
            return t[:120]
        return matched_kw
    # Explicit street / junction / school / place markers (excluding bare 'തെരുവ്' which matches 'തെരുവ് വിളക്ക്')
    strong_place_markers = (
        "റോഡ്", "റോഡിൽ", "റോഡിൽ", "ജംക്ഷൻ", "ചന്ത", "പാലം", "സ്കൂൾ", "മോസ്ക്ക്", "പള്ളി",
        "പഞ്ചായത്ത്", "മുനിസിപ്പാലിറ്റി", "വാർഡ്", "റെയിൽവേ", "ഫോർട്ട്", "ബീച്ച് റോഡ്",
        "road", "junction", "junction", "beach", "fort", "market", "bus stand", "school",
    )
    if any(w in tl for w in strong_place_markers):
        return t[:160]
    # Short pure place-name answers (1–4 words) without electricity-problem nouns
    prob_kw = (
        "വിളക്ക്", "വിളക്കു", "മീറ്റർ", "മീറ്റർ", "പവർ", "കറന്റ്", "കറണ്ട്", "വോൾട്ടേജ്", "പോൾ",
        "വയർ", "വയറ്", "കമ്പി", "പ്രശ്നം", "അപേക്ഷ", "ബിൽ", "ഷോക്ക്", "അല്ല", "ഇല്ല", "ഹസാർഡ്",
        "transformer", "line", "pole", "wire", "meter", "bill", "street",
        "പരിക്ക", "അപകട", "ഹസാർഡ്", "nobody", "no injury", "ഇല്ല", "അല്ല", "ശരി", "ശരിയാണ്",
        "ശേഷം", "പിന്നീട്", "പിന്നെ", "ഇന്ന്", "ഇന്നലെ", "നാളെ", "മുതൽ", "എപ്പോൾ", "മനസ്സില", "എന്തായാലും", "എന്താ പറയ",
    )
    has_ml_script = any("\u0d00" <= ch <= "\u0d7f" for ch in t)
    if has_ml_script and not any(w in tl for w in prob_kw) and 1 <= len(t.split()) <= 4 and "?" not in t and len(t) <= 45:
        if not is_yes(t) and not is_no(t):
            return t
    return ""


SLOT_QUICK_REPLIES: dict[str, list[str]] = {
    "outage_scope": ["ഇത് വീട്ടിൽ മാത്രമാണ്", "അയൽവാസികൾക്കും കറന്റില്ല", "ഒരു ഫേസ് മാത്രം പോയി", "രണ്ട് ഫേസ് പോയി"],
    "wire_condition": ["സർവീസ് വയർ ഒടിഞ്ഞു", "വയർ താഴെ തൂങ്ങി നിൽക്കുന്നു", "സർവീസ് വയർ ഇളിഞ്ഞു"],
    "since_when": ["ഇന്ന് തൊട്ടാണ്", "ഇന്നലെ മുതൽ", "മൂന്ന് ദിവസമായി", "ഒരു ആഴ്ചയായി"],
    "neighbours_affected": ["അയൽവാസികൾക്കും ഉണ്ട്", "വീട്ടിൽ മാത്രം, അയൽവാസികൾക്ക് പ്രശ്നമില്ല"],
    "frequency_pattern": ["ദിവസവും പല തവണ", "ഒരാഴ്ചയിൽ നാല് അഞ്ച് തവണ", "രാത്രിയിൽ മാത്രം വീണ്ടും വീണ്ടും"],
    "symptom_details": ["മീറ്റർ കത്തിപ്പോയി, പുക വന്നു", "മീറ്റർ ഡിസ്പ്ലേ വരുന്നില്ല", "മീറ്റർ റീഡിങ്ങ് അധികം കാണിക്കുന്നു"],
    "location": [
        "തലശ്ശേരി വടക്ക് ലോഗേശ്വരം റോഡിൽ",
        "ധർമ്മാടം റോഡിൽ",
        "തെരുവ് ഫോർട്ട് റോഡിൽ",
        "അഞ്ചരക്കണ്ടി ചന്തയ്ക്ക് അടുത്ത്",
        "പിന്നറായി പഞ്ചായത്ത് റോഡിൽ",
        "പേരാവൂർ ജംക്ഷൻ അടുത്ത്",
    ],
}

DEMO_LOCATION_OFFICE_HINTS_ML = (
    "ഏത് പ്രദേശം എന്നത് ഡെമോ ഓഫീസുമായി കൃത്യമായി പൊരുത്തപ്പെട്ടില്ലെങ്കിൽ, "
    "താഴെ സ്ക്രീനിൽ കൊടുത്തിട്ടുള്ള ആറ് FICTIONAL ഡെമോ സെക്ഷൻ ഓഫീസുകളിൽ ഏതിലാണ് ഈ റിപ്പോർട്ട് ചേർക്കേണ്ടത് എന്ന് തിരഞ്ഞെടുക്കുക. "
    "ഔദ്യോഗിക ഓഫീസ് ആയി ഈ ഡെമോ ഓഫീസുകൾ ഉണ്ട് എന്ന് അർത്ഥമില്ല."
)


def _extract_pending_slot(slot_key: str, text: str) -> str:
    if _vp_is_confused(text) or _vp_is_repeat(text):
        return ""
    val = extract_slot_answer(slot_key, text)
    if val:
        return val
    clean = (text or "").strip()
    if not clean or is_yes(clean) and slot_key not in ("neighbours_affected",) or is_no(clean):
        # Allow explicit yes/no mappings for neighbours_affected below
        pass
    if slot_key == "neighbours_affected":
        if is_no(clean) or any(w in clean for w in ("ഇല്ല", "മാത്രം")):
            return "വീട്ടിൽ മാത്രം / അയൽവാസികൾക്ക് പ്രശ്നമില്ല"
        if is_yes(clean):
            return "അയൽവാസികൾക്കും പരിസരത്തും പ്രശ്നമുണ്ട് (Yes)"
        return ""
    if not clean or is_yes(clean) or is_no(clean):
        return ""
    # For direct slot follow-up answers, accept natural short phrases as long as not a new problem/clear question
    if len(clean) <= 160 and slot_key in ("since_when", "frequency_pattern", "symptom_details", "wire_condition", "location"):
        # Avoid accepting generic greetings as values
        if clean.lower() not in ("hello", "hi", "ഹലോ", "നമസ്കാരം"):
            return clean[:160]
    return ""


def _extract_application_reference(text: str) -> str:
    t = text or ""
    m = re.search(
        r"(?:application\s*(?:no|number)?|ref(?:erence)?\s*(?:no|number)?|അപേക്ഷ(?:\s*നമ്പർ)?)\s*[:#\-]?\s*([A-Za-z0-9/\-]{5,30})",
        t, flags=re.IGNORECASE,
    )
    if m:
        return m.group(1)
    return ""


def _next_missing_slot(rule: dict | None, slots: dict) -> str | None:
    for s in (rule.get("required_slots") or []) if rule else []:
        if not str(slots.get(s) or "").strip():
            return s
    return None


def _slot_human_value(slots: dict, key: str) -> str:
    v = slots.get(key)
    return str(v) if v is not None and str(v).strip() else "—"


def _build_confirmation_reply_and_card(
    conn: sqlite3.Connection,
    session: dict,
    cat: dict,
    sub: dict,
    rule: dict,
    kind: str,
) -> tuple[str, dict, list[str]]:
    slots = session.get("slots") or {}
    off_row = conn.execute("SELECT * FROM section_offices WHERE id=?", (session.get("assigned_office_id"),)).fetchone()
    off_name = off_row["official_display_name"] if off_row else "—"

    sub_ml = sub.get("name_ml") or sub["display_name_en"]
    lines_ml: list[str] = []
    lines_ml.append(f"വിഭാഗം: {cat['display_name_ml']} ({cat['name']}).")
    if not sub.get("is_placeholder"):
        lines_ml.append(f"ഉപവിഭാഗം: {sub_ml} ({sub['display_name_en']}).")
    for s in (rule.get("required_slots") or []):
        label = SLOT_LABELS_ML.get(s, s)
        lines_ml.append(f"{label}: {slots.get(s, '')}.")

    if kind == "consumer_complaint":
        cr = conn.execute("SELECT * FROM consumers WHERE id=?", (session.get("consumer_id"),)).fetchone()
        if cr:
            lines_ml.append(f"കൺസ്യൂമർ നമ്പർ: {cr['consumer_number']}. ഉപഭോക്താവ് (സിമുലേറ്റഡ് പരിശോധന): {cr['name_ml']}.")
            slot_loc = slots.get("location") or cr["registered_address"]
            lines_ml.append(f"സ്ഥലം: {slot_loc}.")
        lines_ml.append("കൺസ്യൂമർ പരിശോധനയും ഈ കണക്ഷന്റെ കാര്യമാണെന്നുള്ള താങ്കളുടെ സ്ഥിരീകരണവും പൂർത്തിയായി — എന്നാൽ ഇത് നമ്മുടെ ഡെമോ ഡാറ്റാബേസിലുള്ള സിമുലേറ്റഡ് പരിശോധന മാത്രമാണ്.")
        lines_ml.append(f"പരാതി റൗട്ട് ചെയ്യപ്പെടുന്ന ഓഫീസ്: താങ്കളുടെ കണക്ഷന്റെ സെക്ഷൻ ഓഫീസ് — {off_name} (FICTIONAL ഡെമോ ഓഫീസ്).")
    else:
        if "location" not in (rule.get("required_slots") or []):
            lines_ml.append(f"സ്ഥലം / വിലാസം: {slots.get('location', '')}.")
        if slots.get("landmark"):
            lines_ml.append(f"അടുത്തുള്ള സൂചകം (landmark): {slots['landmark']}.")
        lines_ml.append("ഔദ്യോഗിക പട്ടിക അനുസരിച്ച് ഈ വിഭാഗത്തിന് കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല.")
        if kind == "public_infrastructure_report":
            lines_ml.append(f"ഈ റിപ്പോർട്ട് ഔദ്യോഗികമാക്കാൻ ഉദ്ദേശിക്കുന്ന ഡെമോ സെക്ഷൻ ഓഫീസ്: {off_name} (FICTIONAL ഡെമോ ഓഫീസ്).")
            lines_ml.append("തെരുവ് വിളക്കുകളുടെ കാര്യത്തിൽ പ്രാദേശിക സ്വയംഭരണ സ്ഥാപനങ്ങളുടെ (പഞ്ചായത്ത്/മുനിസിപ്പാലിറ്റി) ഉത്തരവാദിത്തവും ഉണ്ടാകാം എന്ന് ഓർക്കുക." if cat["ordinal"] == 9 else "")
        else:
            lines_ml.append(f"ഹസാർഡ് റിപ്പോർട്ട് ആയി താങ്കൾ പരിക്കോ ആപത്തോ ഇല്ല എന്ന് ഉറപ്പിക്കുകയും സ്ഥലം വ്യക്തമാക്കുകയും ചെയ്തതിനാൽ P1 ഹസാർഡ് റിപ്പോർട്ട് ആയി ഡെമോ ഡാറ്റാബേസിൽ സേവ് ചെയ്യും — ഓഫീസ്: {off_name}.")

    lines_ml.append(f"പ്രിയോറിറ്റി ലേബൽ: {rule['priority_label']} — ഇത് ഞങ്ങളുടെ പ്രോട്ടോടൈപ്പിന്റെ ആന്തരിക ലേബൽ മാത്രമാണ് (priority_is_proposed=1), ഔദ്യോഗിക KSEB SLA അല്ല.")
    doc_note = sub.get("documents_note") or ""
    if doc_note.startswith("No"):
        lines_ml.append("Master Mapping പ്രകാരം രജിസ്ട്രേഷൻ സമയത്ത് രേഖകൾ ആവശ്യമില്ല." + (" മീറ്റർ മാറ്റിസ്ഥാപിക്കുമ്പോൾ ഓഫീസ് ചാർജ് വിവരം അറിയിക്കും — ഫീസ് വിവരം ഓഫീസിൽ ഉറപ്പാക്കുക." if "charges" in doc_note else ""))
    else:
        lines_ml.append(f"രേഖകളെക്കുറിച്ച്: {doc_note}" if doc_note else "രേഖകൾ രജിസ്ട്രേഷൻ സമയത്ത് നിർബന്ധമല്ല.")

    lines_ml.append(
        "മഹത്തരം — ഈ വിവരങ്ങൾ ഞങ്ങളുടെ സ്വതന്ത്ര Voice-to-KSEB ഡെമോ ഡാറ്റാബേസിൽ രജിസ്റ്റർ ചെയ്യണോ? "
        "ശരിയെങ്കിൽ 'ശരി, രജിസ്റ്റർ ചെയ്യൂ' അല്ലെങ്കിൽ സ്ക്രീനിലെ 'Confirm & Register' ബട്ടൺ അമർത്തുക. "
        "മാറ്റം വേണമെങ്കിൽ എല്ലാ ചൊല്ലലും പറയുക അല്ലെങ്കിൽ സ്ക്രീനിലെ Edit ബട്ടൺ ഉപയോഗിക്കുക."
    )
    summary_clean = " ".join(x for x in lines_ml if x).strip()

    card = {
        "type": "final_confirmation",
        "kind": kind,
        "category_name_official": cat["name"],
        "category_ml": cat["display_name_ml"],
        "subcategory_en": "" if sub.get("is_placeholder") else sub["display_name_en"],
        "subcategory_ml": "" if sub.get("is_placeholder") else sub_ml,
        "summary_items": [
            {
                "label_ml": SLOT_LABELS_ML.get(k, k),
                "value": str(v),
                "slot_key": k,
            }
            for k, v in (
                [(k, slots.get(k)) for k in (rule.get("required_slots") or []) if slots.get(k)]
            )
        ] + ([{"label_ml": "സ്ഥലം", "value": slots["location"], "slot_key": "location"}] if slots.get("location") and "location" not in (rule.get("required_slots") or []) else []),
        "consumer_number": (slots.get("consumer_number") if kind == "consumer_complaint" else ""),
        "destination_office": {
            "id": off_row["id"] if off_row else None,
            "name": off_name,
            "is_fictional": True,
        },
        "priority_label": rule["priority_label"],
        "priority_is_proposed": True,
        "documents_note": doc_note or "No at registration",
        "verification_simulated": kind == "consumer_complaint",
        "honest_note_ml": STANDALONE_REG_NOTE + " ഔദ്യോഗിക KSEB ടിക്കറ്റ് ലോഡ് ചെയ്തതായി ഈ സംവിധാനം പ്രസ്താവിക്കുകയില്ല.",
    }

    qr = ["ശരി, രജിസ്റ്റർ ചെയ്യൂ", "വേണ്ട, വിവരം മാറ്റണം"]
    return summary_clean, card, qr


def _advance_from_category_sub(conn: sqlite3.Connection, session: dict, text_for_context: str = "") -> dict:
    """After session.category_id & subcategory_id (+ rule_id) are set, drive next step."""
    cat_row = conn.execute("SELECT * FROM complaint_categories WHERE id=?", (session["category_id"],)).fetchone()
    sub_row = conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (session["subcategory_id"],)).fetchone()
    cat = dict(cat_row)
    sub = dict(sub_row)
    rule = get_rule_for_subcategory(conn, int(sub["id"]))
    rule_id = rule["id"] if rule else None

    slots = dict(session.get("slots") or {})
    _apply_fields(conn, session, {"rule_id": rule_id})

    # 1) Category 10 -> immediate emergency ALWAYS (never delayed by consumer no / slots)
    if cat["ordinal"] == 10:
        return _do_emergency(conn, session, text_for_context or session.get("pending_question") or "Emergency issue reported")

    # 2) Category 11 HAZARD -> only non-immediate after explicit nobody-injured / nobody-at-risk confirmation
    if cat["ordinal"] == 11 and not slots.get("hazard_non_immediate"):
        if mentions_no_one_at_risk(text_for_context) and not detect_emergency(text_for_context):
            slots["hazard_non_immediate"] = True
            _apply_fields(conn, session, {"slots": slots})
        else:
            _apply_fields(conn, session, {"pending_question": "hazard_risk_check", "emergency_flag": 0})
            _go(conn, session, "FOLLOW_UP")
            reply = (
                "ഇത് ഹസാർഡ് / സുരക്ഷാ അപകട സാധ്യത റിപ്പോർട്ടിന്റെ വിഭാഗത്തിൽ വരുന്നതാണെങ്കിലും, "
                "ഒരു വിവരം കൃത്യമായി ഉറപ്പാക്കണം. ഇപ്പോൾ ഈ സ്ഥലത്ത് ആരെങ്കിലും ഷോക്ക് അടിച്ചിട്ടുണ്ടോ അല്ലെങ്കിൽ പരിക്കേറ്റിട്ടുണ്ടോ, "
                "അല്ലെങ്കിൽ താങ്കൾ പറയുന്ന പ്രശ്നം കാരണം ആരുടെയും ജീവനുഭയം ഉണ്ടോ? "
                "ആരെയും പരിക്കേറ്റിട്ടില്ല, ജീവനുഭയം ഇല്ല എന്ന് താങ്കൾ ഉറപ്പിക്കുന്നുവെങ്കിൽ 'ആരും പരിക്കില്ല' എന്ന് പറയൂ — "
                "അപ്പോഴാണ് ഞങ്ങൾ അത് non-immediate hazard report ആയി ഡെമോ ഡാറ്റാബേസിൽ രേഖപ്പെടുത്തുന്നത്. "
                "ഒരു പരിക്കോ അതിവേഗം തടയേണ്ട അപകടമോ ഉണ്ടെങ്കിൽ ഞങ്ങൾ ആദ്യം അപകട സഹായം കൊടുക്കും. "
                "സുരക്ഷയ്ക്കായി: വയറിൽ അല്ലെങ്കിൽ ചരിഞ്ഞ ഘടനയിൽ സ്പർശിക്കരുത്, കുറഞ്ഞത് 8 മീറ്റർ അകലെ നിൽക്കുക. അപകടം നേരിട്ടുണ്ടെങ്കിൽ 9496010101 അല്ലെങ്കിൽ 112, കെ എസ് ഇ ബി ഹെൽപ്പ് ലൈൻ 1912 വിളിക്കുക."
            )
            return build_result(
                conn, session, reply,
                quick_replies=["ആരും പരിക്കില്ല, ഹസാർഡ് മാത്രം", "പരിക്കുണ്ട് / അടിയന്തിരം"],
                ui_card={"type": "hazard_safety_check", "safety_ml": safety_message_ml(), "phone_numbers": ["9496010101", "112", "1912"]},
            )

    # 3) Guidance-only branches (51 subcategories): never consumer verification required, never complaints
    if not rule_allows_registration(conn, session, rule):
        return _enter_guidance(conn, session, cat, sub, rule, guidance_text_extra=text_for_context)

    # 4) Registration-eligible branches:
    #    kind is consumer_complaint (Group A direct) or public_infrastructure_report (Group B) or hazard_report (#11 non-immediate)
    is_direct = bool(rule["direct_registration_allowed"]) and rule["handler_type"] == "direct"

    # Merge auto prefills from current context text into missing slots so we never re-ask
    if text_for_context:
        pref = classify(text_for_context, load_taxonomy(conn)).get("prefilled_slots") or {}
        merged_slots = dict(slots)
        for k, v in pref.items():
            if v and not merged_slots.get(k):
                merged_slots[k] = v
        if is_direct:
            # If specific single/two phase subcategory explicitly chosen and outage_scope absent, prefill phase scope
            if "SINGLE PHASE" in sub["display_name_en"] and not merged_slots.get("outage_scope"):
                merged_slots["outage_scope"] = "ഒരു ഫേസ് മാത്രം (Single Phase)"
            elif "TWO PHASE" in sub["display_name_en"] and not merged_slots.get("outage_scope"):
                merged_slots["outage_scope"] = "രണ്ട് ഫേസ് (Two Phase)"
        else:
            # Public infrastructure report / hazard report -> fill location & landmark ONLY if credible location words exist
            offices = _get_offices(conn)
            existing_loc_ok = _credible_location(str(merged_slots.get("location") or ""), offices)
            if not existing_loc_ok:
                merged_slots.pop("location", None)
                loc = _credible_location(text_for_context, offices)
                if loc:
                    merged_slots["location"] = loc
            if not merged_slots.get("landmark"):
                lm = extract_landmark(text_for_context)
                if lm and lm not in (merged_slots.get("location") or ""):
                    merged_slots["landmark"] = lm
        _apply_fields(conn, session, {"slots": merged_slots})

    # Step A for Group A: simulated consumer verification first (unless already verified for this session)
    if is_direct and rule["consumer_number_required"]:
        if not (session.get("is_verified") and session.get("caller_confirmed_connection") and session.get("consumer_id")):
            _apply_fields(conn, session, {"pending_question": "consumer_number", "confirmed_final": 0})
            _go(conn, session, "CONSUMER_ID_COLLECTION")
            reply = (
                f"താങ്കൾ പറഞ്ഞ പ്രശ്നം {sub.get('name_ml') or sub['display_name_en']} ഉൾപ്പെടുന്ന Group A ഉപഭോക്തൃ പരാതി വിഭാഗത്തിലാണ്. "
                "ഔദ്യോഗിക പട്ടിക അനുസരിച്ച് ഈ പരാതിക്ക് 13 അക്ക കൺസ്യൂമർ നമ്പർ നിർബന്ധമാണ്. "
                "ദയവായി ബില്ലിൽ കാണുന്ന 13 അക്ക കൺസ്യൂമർ നമ്പർ പറയുക അല്ലെങ്കിൽ ടൈപ്പ് ചെയ്യുക. "
                "സ്ക്രീനിൽ ഉള്ളത് ഡെമോ ടെസ്റ്റിങ്ങിനുള്ള നമ്പറുകൾ മാത്രം ആണ്."
            )
            demo_sample = [
                dict(r)
                for r in conn.execute(
                    "SELECT consumer_number, name_ml FROM consumers WHERE is_synthetic=1 ORDER BY id LIMIT 4"
                ).fetchall()
            ]
            return build_result(
                conn, session, reply,
                quick_replies=[c["consumer_number"] for c in demo_sample[:3]],
                ui_card={
                    "type": "consumer_number_prompt",
                    "demo_consumer_numbers": [c["consumer_number"] for c in demo_sample],
                    "simulated_label_ml": SIMULATED_LABEL_ML,
                    "synthetic_note_ml": "Consumers are SYNTHETIC DEMO CONSUMER records in our local demo DB — never real KSEB customer records.",
                },
            )
        # Already verified -> ensure session.assigned_office_id = consumer's section_office_id
        cr = conn.execute("SELECT section_office_id FROM consumers WHERE id=?", (session["consumer_id"],)).fetchone()
        if cr:
            _apply_fields(conn, session, {"assigned_office_id": cr["section_office_id"]})

    # Step B for Group B & #11 non-immediate hazard: location (non-random office routing)
    if not is_direct:
        loc = str((session.get("slots") or {}).get("location") or "").strip()
        if not loc:
            _apply_fields(conn, session, {"pending_question": "slot:location"})
            _go(conn, session, "INFORMATION_COLLECTION")
            reply = (
                SLOT_QUESTIONS_ML["location"]
                + " ഈ പ്രശ്നം ഒരു പൊതു അടിസ്ഥാന സൗകര്യത്തെ (പോൾ/ലൈൻ/ട്രാൻസ്ഫോർമർ/തെരുവ് വിളക്ക്) "
                "സംബന്ധിച്ച റിപ്പോർട്ട് ആയതിനാൽ അതിന്റെ 13 അക്ക കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല. ഏത് സ്ഥലത്താണ് ഇത് എന്ന് മാത്രം പറയൂ."
            )
            return build_result(
                conn, session, reply,
                quick_replies=SLOT_QUICK_REPLIES["location"],
                ui_card={"type": "location_prompt"},
            )

    # Now run shared readiness check (missing required slots -> office assignment -> FINAL_CONFIRMATION)
    return _check_registration_readiness(conn, session)


def _check_registration_readiness(conn: sqlite3.Connection, session: dict) -> dict:
    cat_row = conn.execute("SELECT * FROM complaint_categories WHERE id=?", (session["category_id"],)).fetchone()
    sub_row = conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (session["subcategory_id"],)).fetchone()
    cat, sub = dict(cat_row), dict(sub_row)
    rule = get_rule_for_subcategory(conn, int(sub["id"]))
    slots = dict(session.get("slots") or {})

    # Double-gate: if not allowed registration anymore (e.g. hazard flag lost) -> guidance/escalation guard
    if not rule_allows_registration(conn, session, rule):
        raise InvalidTransition("Registration not permitted for current rule.")

    # Ensure Group A destination office is strictly consumer's section_office_id
    if rule["handler_type"] == "direct":
        cr = conn.execute("SELECT section_office_id FROM consumers WHERE id=?", (session.get("consumer_id"),)).fetchone()
        if cr and slots:
            _apply_fields(conn, session, {"assigned_office_id": cr["section_office_id"]})

    missing = _next_missing_slot(rule, session.get("slots") or {})
    if missing:
        _apply_fields(conn, session, {"pending_question": f"slot:{missing}", "confirmed_final": 0})
        _go(conn, session, "INFORMATION_COLLECTION")
        q_ml = SLOT_QUESTIONS_ML.get(missing, f"{SLOT_LABELS_ML.get(missing, missing)} പറയൂ?")
        bridge = "സ്ഥലം/തെളിവിന്റെ കാര്യത്തിൽ ഒരു ചെറിയ ചോദ്യം മാത്രം കൂടി. "
        return build_result(
            conn, session, bridge + q_ml,
            quick_replies=SLOT_QUICK_REPLIES.get(missing, []),
            ui_card={"type": "slot_question", "slot": missing, "label_ml": SLOT_LABELS_ML.get(missing, missing)},
        )

    # Location-based routing for Group B and #11 hazard report (never random!)
    if rule["handler_type"] != "direct" and not session.get("assigned_office_id"):
        sl = session.get("slots") or {}
        loc = str(sl.get("location") or "") + " " + str(sl.get("landmark") or "")
        offices = _get_offices(conn)
        matched_office = match_office(loc, offices)
        if matched_office is not None:
            _apply_fields(conn, session, {"assigned_office_id": int(matched_office)})
        else:
            _apply_fields(conn, session, {"pending_question": "confirm_public_office", "confirmed_final": 0})
            _go(conn, session, "INFORMATION_COLLECTION")
            offices = _get_offices(conn)
            names_short = " ".join(
                f"{o['code']}: {o['official_display_name'].replace('Fictional ', '').replace(' (Simulated Demo Office)', '')}."
                for o in offices
            )
            reply = (
                f"സ്ഥലം കിട്ടി ({sl.get('location', '')}). " + DEMO_LOCATION_OFFICE_HINTS_ML + " "
                + names_short
            )
            return build_result(
                conn, session, reply,
                quick_replies=[f"{o['code']} ({o['official_display_name'].split()[1]} {o['official_display_name'].split()[2]})" for o in offices],
                ui_card={
                    "type": "office_choice",
                    "offices": [
                        {"id": o["id"], "code": o["code"], "official_display_name": o["official_display_name"], "is_fictional": True}
                        for o in offices
                    ],
                    "honest_note_ml": "എല്ലാ ഓഫീസുകളും FICTIONAL (ക്രത്രിമം — ഡെമോ മാത്രം) ഓഫീസുകളാണ്. യാദൃശ്ചികമായി റൗട്ട് ചെയ്യില്ല.",
                },
            )

    # For Group A set assigned_office_id from verified consumer DB row (always)
    if rule["direct_registration_allowed"]:
        kind = "consumer_complaint"
    elif rule["allow_public_report"]:
        kind = "public_infrastructure_report"
    else:
        kind = "hazard_report"

    _apply_fields(conn, session, {"confirmed_final": 0, "pending_question": "confirm_final"})
    # Invariant check BEFORE announcing confirmation screen
    try:
        _go(conn, session, "FINAL_CONFIRMATION")
    except InvalidTransition as exc:
        # Recover to INforMATION_COLLECTION and explain missing piece
        _go(conn, session, "INFORMATION_COLLECTION")
        return build_result(conn, session, f"പരാതി സ്ഥിരീകരിക്കാൻ ഇനിയും ചില വിവരങ്ങൾ അന്യപേക്ഷിച്ചു ({exc}). ദയവായി പൂർത്തിയാക്കൂ.")

    reply_ml, card, qr = _build_confirmation_reply_and_card(conn, session, cat, sub, rule, kind)
    return build_result(conn, session, reply_ml, ui_card=card, quick_replies=qr)


# ---------------------------------------------------------------------------
# Guidance-only flow (51 subcategories) -> DOCUMENT_GUIDANCE, never `complaints`
# ---------------------------------------------------------------------------

def _resolve_sub_cat_objs(conn: sqlite3.Connection, session: dict) -> tuple[dict | None, dict | None]:
    cat = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (session["category_id"],)).fetchone()) if session.get("category_id") else None
    sub = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (session["subcategory_id"],)).fetchone()) if session.get("subcategory_id") else None
    return cat, sub


def _enter_guidance(conn: sqlite3.Connection, session: dict, cat: dict, sub: dict, rule: dict, *, guidance_text_extra: str = "") -> dict:
    bundle = build_guidance_bundle(conn, cat, sub if not sub.get("is_placeholder") else None)
    slots = dict(session.get("slots") or {})
    slots["guidance_shown"] = True
    slots["guidance_ready_to_save"] = True
    if guidance_text_extra:
        aref = _extract_application_reference(guidance_text_extra)
        if aref:
            slots["application_reference"] = aref
    # Reset verified flags to 0 on guidance flow so nobody confuses them with verified complaint tickets
    _apply_fields(
        conn,
        session,
        {
            "slots": slots,
            "pending_question": "guidance_after",
            "consumer_id": None,
            "is_verified": 0,
            "caller_confirmed_connection": 0,
            "confirmed_final": 0,
            "emergency_flag": 0,
        },
    )
    _go(conn, session, "DOCUMENT_GUIDANCE")

    reply = bundle["spoken_reply_ml"]
    # Trim spoken length to keep TTS crisp (keep procedure card full on screen)
    if len(reply) > 1950:
        # Keep the opening, fee note, and official channel note, dropping long middle redundant segments
        reply = reply[:1850].rsplit(".", 1)[0] + ". വിശദമായ എല്ലാ ഘട്ടങ്ങളും രേഖകളും ഔദ്യോഗിക ലിങ്കും സ്ക്രീനിൽ കാണാം."

    if cat["ordinal"] == 18:
        reply = "കുറ്റം ഉണ്ടാക്കിയിട്ടില്ലെങ്കിൽ പോലും സംശയം ഔദ്യോഗിക ഓഫീസിനെ അറിയിക്കാൻ ഈ വിഭാഗം സഹായിക്കും — യാതൊരു വ്യക്തിയെയും ഞങ്ങൾക്ക് കുറ്റക്കാരനാക്കാനാവില്ല. " + reply
    if cat["ordinal"] == 17 and not rule["consumer_number_required"]:
        reply += " ഈ DELAY വിഭാഗത്തിന് ഔദ്യോഗിക പട്ടിക അനുസരിച്ച് കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല — എന്നാൽ മുൻപ് സമർപ്പിച്ച അപേക്ഷയുടെ അപേക്ഷ നമ്പർ (Application Reference Number) സൂക്ഷിച്ചു കൊണ്ടു പോകുക, ഔദ്യോഗിക പരാതി നൽകുമ്പോൾ അത് നൽകാൻ സഹായിക്കും."

    show_dl = bundle.get("documents") or []
    follow_q = (
        "ഈ മാർഗനിർദ്ദേശം നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ ഒരു ഗൈഡൻസ് കുറിപ്പായി (GD നമ്പർ) സേവ് ചെയ്യണോ? "
        "സേവ് ചെയ്യണമെങ്കിൽ 'ശരി' എന്ന് പറയൂ. കൺസ്യൂമർ നമ്പർ ഈ ഉപവിഭാഗത്തിന് ഔദ്യോഗികമായി ആവശ്യമുള്ളതായിരുന്നു "
        "(ഔദ്യോഗിക ഫോം-ന് ആവശ്യമാണ് എന്നാണ് അർത്ഥം, ഇവിടെ നിർബന്ധമില്ല). "
        "വേണ്ടെങ്കിൽ 'വേണ്ട' എന്ന് പറയൂ — അപ്പോഴും മുകളിലെ ഔദ്യോഗിക ലിങ്കും നമ്പറുകളും താങ്കളുടെ പക്കൽ തന്നെ ഉണ്ടാകും."
    )
    full_reply = reply + " " + follow_q

    card = {
        "type": "guidance",
        "kind": "guidance_only",
        "category_ordinal": cat["ordinal"],
        "category_name_official": cat["name"],
        "category_ml": cat["display_name_ml"],
        "subcategory_en": sub["display_name_en"] if not sub.get("is_placeholder") else "WSS: no sub-category on WSS (ഒരു പ്രത്യേക ഉപവിഭാഗം പട്ടികയിൽ ഇല്ല)",
        "subcategory_ml": sub.get("name_ml") or sub["display_name_en"],
        "sub_tier": sub.get("tier", ""),
        "consumer_number_required_on_official_form": bool(rule["consumer_number_required"]),
        "never_creates_complaint": True,
        "bundle": bundle,
        "documents": bundle.get("documents") or [],
        "fee_text": bundle["fee_text"],
        "fee_is_verified": bundle["fee_is_verified"],
        "processing_time_text": bundle["processing_time_text"],
        "processing_time_verified": bundle["processing_time_verified"],
        "source_url": bundle["source_url"],
        "portal_url": bundle["portal_url"],
        "last_verified_date": bundle["last_verified_date"],
        "honesty_footer_ml": HONESTY_FOOTER_ML,
    }
    return build_result(
        conn, session, full_reply,
        guidance=bundle,
        ui_card=card,
        quick_replies=["രേഖകൾ ഏതൊക്കെയാണ്?", "ഫീസ് എത്രയാണ്?", "ഓൺലൈനായി അപേക്ഷിക്കാമോ?", "ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ"],
    )


def _do_save_guidance(conn: sqlite3.Connection, session: dict) -> dict:
    cat, sub = _resolve_sub_cat_objs(conn, session)
    rule = get_rule_for_subcategory(conn, int(sub["id"])) if sub else None
    if cat is None:
        raise InvalidTransition("Guidance save requested without a category.")
    # Hard backend invariant: never create guidance flow complaint & never claim official submission
    bundle = build_guidance_bundle(conn, cat, sub if not sub.get("is_placeholder") else None)
    gr = save_guidance_record(conn, session, bundle, notes="Guidance summary saved by caller in standalone Voice-to-KSEB DB. official_application_submitted=0 always.")
    _apply_fields(
        conn,
        session,
        {
            "result_ref": gr["reference_number"],
            "result_kind": "guidance_record",
            "pending_question": "",
        },
    )
    _go(conn, session, "CONVERSATION_COMPLETED")
    reply = (
        f"ഞങ്ങളുടെ ഡെമോ ഡാറ്റാബേസിൽ ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്തു — റഫറൻസ് നമ്പർ {gr['reference_number']}. "
        "ഇത് ഒരു ഗൈഡൻസ് കുറിപ്പ് മാത്രമാണ്. KSEB-ന്റെ ഔദ്യോഗിക ഫോമിലോ ഔദ്യോഗിക സിസ്റ്റത്തിലോ കൃത്യ അപേക്ഷ അല്ലെങ്കിൽ പരാതി സമർപ്പിച്ചിട്ടില്ല "
        "(official_application_submitted = 0). ഔദ്യോഗിക ഫോം പൂരിപ്പിക്കാനോ പരാതി നൽകാനോ ഔദ്യോഗിക വെബ്സൈറ്റ് ലിങ്കും "
        "കസ്റ്റമർ കെയർ 1912 / 9496001912 അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ് ഉപയോഗിക്കുക. "
        "മറ്റൊരു വിഷയത്തിനായി മുകളിലെ സ്ക്രീനിലേക്ക് തിരികെ ചെല്ലുക അല്ലെങ്കിൽ പുതിയ വിഷയം പറയൂ."
    )
    return build_result(
        conn, session, reply,
        guidance=bundle,
        guidance_record=gr,
        ui_card={
            "type": "guidance_saved",
            "reference_number": gr["reference_number"],
            "official_application_submitted": False,
            "is_official_application_or_ticket": False,
            "honest_message_ml": gr["notes"],
            "bundle": bundle,
            "fee_is_verified": gr["fee_is_verified"],
            "fee_text": gr["fee_text"],
            "source_url": gr["source_url"],
            "last_verified_date": gr["last_verified_date"],
        },
        quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
    )


def _finish_guidance_without_saving(conn: sqlite3.Connection, session: dict) -> dict:
    _apply_fields(conn, session, {"pending_question": "", "result_kind": "", "result_ref": ""})
    _go(conn, session, "CONVERSATION_COMPLETED")
    reply = (
        "ശരി, ഇവിടെ ഒരു ഗൈഡൻസ് റെക്കോർഡ് പോലും സേവ് ചെയ്തിട്ടില്ല. "
        "താഴെയുള്ള ഔദ്യോഗിക വെബ്സൈറ്റ് ലിങ്കും 1912 / 9496001912 എന്നീ ഫോൺ നമ്പറുകളും ഉപയോഗിച്ച് താങ്കൾക്ക് ഔദ്യോഗികമായി ഫോം പൂരിപ്പിക്കാം അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസിൽ പോകാം. "
        "ഒന്നും അഭ്യർത്ഥിക്കപ്പെട്ടിട്ടില്ല എന്ന് ഇത് വ്യക്തമായി ഓർക്കുക. മറ്റൊരു വിഷയം ഏതെങ്കിലും ഉണ്ടെങ്കിൽ പറയൂ."
    )
    return build_result(
        conn, session, reply,
        ui_card={"type": "conversation_completed_guidance"},
        quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
    )


# ---------------------------------------------------------------------------
# Classification turn (from ISSUE_IDENTIFICATION / CLASSIFICATION / FOLLOW_UP)
# ---------------------------------------------------------------------------

def _with_cls_provider(out: dict[str, Any], label: str, extra: dict | None = None) -> dict[str, Any]:
    out["classifier_provider"] = label
    if extra:
        for k, v in extra.items():
            out[k] = v
    return out


def _start_classification_turn(conn: sqlite3.Connection, session: dict, text: str, ai: Any = None) -> dict:
    """Classify a caller's problem — LLM-first (`sarvam-105b-conversations`) in Live Sarvam mode,
    deterministic Malayalam/Manglish keyword rules in Mock mode or when LLM is unreachable."""
    from .llm_classifier import LLM_MODEL, classify_by_llm, llm_classification_enabled

    kw_res = classify(text, tax := load_taxonomy(conn))

    # Hard deterministic emergency safety NEVER delegated to LLM (instant escalation, zero latency):
    if kw_res.get("emergency"):
        out = _do_emergency(conn, session, text)
        return _with_cls_provider(out, "deterministic_emergency_guard")

    is_pure_num = text.strip().isdigit() and len(text.strip()) >= 6
    if llm_classification_enabled(ai) and not is_pure_num:
        llm_out = classify_by_llm(conn, tax, ai, text)
        if llm_out is not None:
            prov = str(llm_out.get("provider") or f"Sarvam {LLM_MODEL}")
            if llm_out.get("outcome") == "matched":
                cat_db = dict(llm_out["category"])
                sub_db = llm_out.get("subcategory")
                if sub_db is not None:
                    out = _bind_category_and_sub(conn, session, cat_db, dict(sub_db), text, ai=ai)
                    return _with_cls_provider(out, prov)

                # LLM found the category meaning but caller didn't give enough detail for exact subtype:
                # enter choose_subcategory with clean Malayalam phone prompt (never guess wrong subtype!).
                non_ph = [dict(s) for s in tax["subs_by_cat"].get(int(cat_db["id"]), []) if not s.get("is_placeholder")]
                subs_for_ui = [_compact_sub(s, conn) for s in non_ph]
                slots_now = dict(session.get("slots") or {})
                if len(text.strip()) >= 3:
                    slots_now["user_description"] = text.strip()[:500]
                slots_now["_candidate_sub_ids"] = [int(s["id"]) for s in non_ph]
                slots_now["_candidate_cat_id"] = int(cat_db["id"])
                _apply_fields(
                    conn, session,
                    {"category_id": int(cat_db["id"]), "subcategory_id": None, "slots": slots_now, "pending_question": "choose_subcategory"},
                )
                _go(conn, session, "CLASSIFICATION")
                cat_hint_en = cat_db["name"]
                reply = f"ഞാൻ പ്രശ്നത്തിന്റെ തരം മനസ്സിലാക്കി — ഇത് {cat_db['display_name_ml']} വരുന്നതാണ്. ഇതിൽ കൃത്യമായി ഏത് കാര്യമാണ് നിങ്ങൾക്ക് പ്രശ്നമെന്ന് പറയൂ?"
                out = build_result(
                    conn, session, reply,
                    sub_candidates=subs_for_ui,
                    quick_replies=[
                        s["name_ml"] if any("\u0d00" <= ch <= "\u0d7f" for ch in str(s.get("name_ml") or "")) else s["display_name_en"]
                        for s in non_ph[:5]
                    ],
                    ui_card={
                        "type": "choose_subcategory",
                        "category_ordinal": cat_db["ordinal"],
                        "category_name_official": cat_hint_en,
                        "category_ml": cat_db["display_name_ml"],
                        "subcategories": subs_for_ui,
                    },
                    spoken_override_ml=f"ഇത് {cat_db['display_name_ml'].split('(')[0].strip()} കാര്യത്തിലാണല്ലോ. ഇതിൽ കൃത്യമായി ഏത് കാര്യമാണ് പ്രശ്നമെന്ന് ഒന്ന് പറയൂ.",
                )
                return _with_cls_provider(out, prov)

            # outcome == "unclear": LLM understood it is chit-chat / non-electricity / too vague right now.
            # Never let keyword rules hallucinate a random category from stray syllables!
            slots_now = dict(session.get("slots") or {})
            for k in ("_candidate_sub_ids", "_candidate_cat_id"):
                slots_now.pop(k, None)
            _apply_fields(conn, session, {"category_id": None, "subcategory_id": None, "slots": slots_now, "pending_question": ""})
            _go(conn, session, "ISSUE_IDENTIFICATION")
            out = build_result(
                conn, session,
                "നിങ്ങൾ വൈദ്യുതി സംബന്ധിച്ച് ഏത് പ്രശ്നത്തിനാണ് വിളിച്ചതെന്ന് ഒന്ന് പറയൂ — ഉദാഹരണത്തിന് വീട്ടിൽ കറന്റില്ല, തെരുവ് വിളക്ക് കത്തുന്നില്ല, അല്ലെങ്കിൽ ബിൽ പ്രശ്നം എന്ന് പറഞ്ഞാൽ ഞാൻ ഉടൻ സഹായിക്കാം.",
                ui_card={"type": "phone_conversation"},
                quick_replies=["വീട്ടിൽ കറന്റില്ല", "തെരുവ് വിളക്ക് കത്തുന്നില്ല", "ബിൽ പ്രശ്നം ഉണ്ട്"],
                spoken_override_ml="നിങ്ങളുടെ വൈദ്യുതി പ്രശ്നം എന്താണെന്ന് ഒന്ന് പറയൂ — കറന്റില്ലാത്ത പ്രശ്നമോ, ബിൽ പ്രശ്നമോ, പുതിയ കണക്ഷനോ വേണ്ടതോ?",
            )
            return _with_cls_provider(out, prov)

        # LLM call failed/timed out/hallucinated category ID -> honest fallback to deterministic rules:
        err = getattr(ai, "last_llm_error", None)
        out_kw = _start_classification_turn_keyword(conn, session, text, ai=ai)
        return _with_cls_provider(out_kw, "keyword_fallback_after_llm_error", ({"llm_error_note": str(err)[:180]} if err else None))

    out_kw = _start_classification_turn_keyword(conn, session, text, ai=ai)
    return _with_cls_provider(out_kw, "keyword_rules" if (ai is None or getattr(ai, "mode", "mock") != "sarvam") else "keyword_rules")


def _start_classification_turn_keyword(conn: sqlite3.Connection, session: dict, text: str, ai: Any = None) -> dict:
    tax = load_taxonomy(conn)
    # Keep description context on slots (clean, user text)
    slots = dict(session.get("slots") or {})
    if len(text.strip()) >= 3:
        slots["user_description"] = text.strip()[:500]
        if extract_landmark(text) and not slots.get("landmark"):
            slots["landmark"] = extract_landmark(text)
    _apply_fields(conn, session, {"slots": slots})

    res = classify(text, tax)
    cat = res.get("category")
    sub = res.get("subcategory")

    # Explicit emergency on turn
    if res.get("emergency") or cat and cat["ordinal"] == 10:
        return _do_emergency(conn, session, text)

    # Guidance subcategory special: BILLING (cat 12) & SADS (cat 13) & SOLAR (cat 16) & GRIEVANCE (cat 17) & THEFT (cat 18) & MISCONDUCT (cat 19)
    # `classify` itself enforces sub match or need_subcategory_choice — but Billing requires exact subtype first.
    need_cat_choice = bool(res.get("ambiguous")) and not cat
    need_sub_choice = (sub is None and cat is not None) or bool(res.get("need_subcategory_choice"))

    # Category 14 NEW CONNECTION has exactly 1 non-placeholder sub (NEW CONNECTION) — `classify` may return need_subcategory_choice if confidence low;
    # never guess for Billing/SADS/Grievance/Theft/Misconduct when sub is None — ask subtype!
    if need_cat_choice:
        cands = res.get("candidates") or []
        ord_cands = [c for c in (dict(c) for c in cands) if c]
        # Keep candidate list meaningful & diverse (up to 5)
        cand_dicts = [
            {"id": c["id"], "ordinal": c["ordinal"], "name": c["name"], "display_name_ml": c["display_name_ml"], "handler_type": c["handler_type"]}
            for c in ord_cands[:5]
        ]
        slots = dict(session.get("slots") or {})
        slots["_candidate_cat_ordinals"] = [c["ordinal"] for c in ord_cands[:5]]
        _apply_fields(conn, session, {"category_id": None, "subcategory_id": None, "slots": slots, "pending_question": "choose_category"})
        _go(conn, session, "CLASSIFICATION")
        if not cand_dicts:
            qr = ["NO POWER (പവർ ഇല്ല)", "LINE RELATED (വയർ)", "METER RELATED (മീറ്റർ)", "BILLING RELATED (ബിൽ)"]
        else:
            qr = [f"{c['ordinal']}. {c['name']}" for c in cand_dicts]
        lines = [f"{i+1}) {c['display_name_ml']} — {c['name']}" for i, c in enumerate(cand_dicts)]
        names_part = "\n".join(lines) if lines else "1) വിദ്യുത് ഇല്ല (NO POWER)\n2) മീറ്റർ (METER)\n3) ബിൽ (BILLING)"
        reply = (
            "താങ്കൾ പറഞ്ഞ പ്രശ്നം കൃത്യമായി ഏത് വിഭാഗത്തിലാണ് എന്ന് ഒന്നുകൂടി അറിയാമോ? "
            "താഴെ കൊടുത്തിരിക്കുന്ന വിഭാഗങ്ങളിൽ ഏതാണ് താങ്കളുടെ പ്രശ്നം എന്ന് പറയൂ അല്ലെങ്കിൽ സ്ക്രീനിൽ അമർത്തുക:\n"
            + names_part
        )
        return build_result(
            conn, session, reply,
            cat_candidates=cand_dicts,
            quick_replies=qr,
            ui_card={"type": "choose_category", "categories": cand_dicts},
        )

    assert cat is not None
    cat_db = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (cat["id"],)).fetchone())

    # If category is chosen by classifier but sub is None / need_subcategory_choice:
    # For cat 1, classifier always returns a sub. For category 14 (1 sub NEW CONNECTION) use that single sub!
    subs_in_cat = tax["subs_by_cat"][cat_db["id"]]
    non_placeholder_subs = [s for s in subs_in_cat if not s["is_placeholder"]]

    if sub is not None and (not need_sub_choice or sub["is_placeholder"]):
        sub_db = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (sub["id"],)).fetchone())
        return _bind_category_and_sub(conn, session, cat_db, sub_db, text, ai=ai)

    # Cat 14 has 1 sub (`NEW CONNECTION`) -> directly resolve unless it was `need_subcategory_choice`? For cat 14 there is only ONE sub so safe to choose it directly.
    if len(non_placeholder_subs) == 1:
        sub_db = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (non_placeholder_subs[0]["id"],)).fetchone())
        return _bind_category_and_sub(conn, session, cat_db, sub_db, text, ai=ai)

    # Also try resolving sub via Malayalam name_ml or clean English phrase before asking
    matched_sub = _resolve_sub_from_text(text, non_placeholder_subs)
    if matched_sub is not None:
        sub_db = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (matched_sub["id"],)).fetchone())
        # Confidence check: classifier already narrowed category to cat_db. Resolve sub to that sub.
        return _bind_category_and_sub(conn, session, cat_db, sub_db, text, ai=ai)

    # Optional LLM helper in live Sarvam mode — STRICTLY picks from subcategory IDs of this category
    if ai is not None and getattr(ai, "mode", "mock") == "sarvam":
        ctx_lines = "\n".join(f"sub_id={s['id']}: {s['display_name_en']} ({s.get('name_ml', '')})" for s in non_placeholder_subs)
        pick = ai.llm_disambiguate_choice(
            text,
            allowed_category_ids=[cat_db["id"]],
            allowed_subcategory_ids=[int(s["id"]) for s in non_placeholder_subs],
            candidates_context=f"Category {cat_db['ordinal']} {cat_db['name']}. Subcategories:\n{ctx_lines}",
        )
        if pick and pick.get("subcategory_id") in [int(s["id"]) for s in non_placeholder_subs]:
            sub_db = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (int(pick["subcategory_id"]),)).fetchone())
            return _bind_category_and_sub(conn, session, cat_db, sub_db, text, ai=ai)

    # Ask exact subcategory choice — NEVER guess for Billing / SADS / Grievance / Theft / Misconduct
    subs_for_ui = []
    for s in non_placeholder_subs:
        cs = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (s["id"],)).fetchone())
        subs_for_ui.append(_compact_sub(cs, conn))
    slots = dict(session.get("slots") or {})
    slots["_candidate_sub_ids"] = [int(s["id"]) for s in subs_for_ui]
    slots["_candidate_cat_id"] = int(cat_db["id"])
    _apply_fields(
        conn, session,
        {"category_id": cat_db["id"], "subcategory_id": None, "slots": slots, "pending_question": "choose_subcategory"},
    )
    _go(conn, session, "CLASSIFICATION")

    # Category-specific polite framing for Billing & SADS & Misconduct & Theft
    if cat_db["ordinal"] == 12:
        intro = "ഇത് ബില്ലിങ്ങ് സംബന്ധിച്ച വിഭാഗമാണ് (BILLING RELATED). ബില്ലിന്റെ ഏത് പ്രശ്നം നേരിട്ടാണെന്ന് കൃത്യമായി അറിയാൻ ഈ ഉപവിഭാഗം തിരഞ്ഞെടുക്കുക — അതിനുശേഷം അതിനുചേരുന്ന ഔദ്യോഗിക നടപടിക്രമവും ഫീസ് വിവരവും നൽകാം."
    elif cat_db["ordinal"] == 13:
        intro = "സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ് (SERVICE AT DOORSTEPS) ഫോം അപേക്ഷകളുമായി ബന്ധപ്പെട്ട ഉപവിഭാഗങ്ങൾ താഴെയുണ്ട്. താങ്കൾക്ക് ഏത് അപേക്ഷയാണ് വേണ്ടത് എന്ന് കൃത്യമായി പറയൂ — ശരിയായ ഉപവിഭാഗം തിരഞ്ഞെടുത്തശേഷം ഔദ്യോഗിക രേഖകൾ, ഫീസ്, ഘട്ടങ്ങൾ എന്നിവ കാണിക്കാം."
    elif cat_db["ordinal"] == 19:
        intro = "KSEB ജീവനക്കാരുടെ പെരുമാറ്റവുമായി ബന്ധപ്പെട്ട പരാതി ആയതിനാൽ ഔദ്യോഗിക ഫോമിൽ ഉണ്ടെന്ന് പോലെ തന്നെ അധികാര തലം (Rank) അനുസരിച്ച് രണ്ട് ഉപവിഭാഗങ്ങൾ ഉണ്ട്. താഴെയുള്ളവയിൽ ഏതാണ് ബാധകം എന്ന് പറയൂ."
    elif cat_db["ordinal"] == 18:
        intro = "ഈ പരാതിക്ക് ഔദ്യോഗിക ഫോമിൽ കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല — ഏത് ഉപവിഭാഗത്തിൽ ആണ് കാര്യം വരുന്നത്? (കുറ്റം തെളിയിക്കപ്പെടുന്നത് ഔദ്യോഗിക അന്വേഷണത്തിലൂടെ മാത്രമാണ്.)"
    elif cat_db["ordinal"] == 5:
        intro = "വീട്ടിലേക്കുള്ള സർവീസ് വയറുമായി ബന്ധപ്പെട്ട മുകളിലെ പ്രശ്നത്തിൽ ഏത് ഉപവിഭാഗമാണ് ചേരുന്നത്? ദയവായി ഏതെങ്കിലും ഒന്ന് തിരഞ്ഞെടുക്കുക."
    else:
        intro = f"{cat_db['display_name_ml']} ({cat_db['name']}) എന്ന വിഭാഗത്തിന്റെ ഉൾക്കിളി കണ്ടെത്തി. ഏത് ഉപവിഭാഗമാണ് താങ്കളുടെ കാര്യത്തോട് കൂടുതൽ ചേരുന്നത്?"

    # Show first up to 5 in voice prompt so TTS stays short; UI lists ALL clickable chips
    shown5 = subs_for_ui[:5]
    numbered_ml = " ".join(f"{i+1}) {s['name_ml'] or s['display_name_en']}." for i, s in enumerate(shown5))
    extra_note_ml = "" if len(subs_for_ui) <= 5 else f" ഈ വിഭാഗത്തിൽ മൊത്തം {len(subs_for_ui)} ഉപവിഭാഗങ്ങൾ ഉണ്ട് — മറുനമ്പറുകൾ സ്ക്രീനിൽ കാണാം. ഏതെങ്കിലും ഓപ്ഷന്റെ പേര് പറയൂ അല്ലെങ്കിൽ ടാപ്പ് ചെയ്യൂ."
    reply = f"{intro} {numbered_ml}{extra_note_ml}"

    qr = [s["name_ml"] or s["display_name_en"] for s in shown5]
    return build_result(
        conn, session, reply,
        sub_candidates=subs_for_ui,
        quick_replies=qr,
        ui_card={
            "type": "choose_subcategory",
            "category_ordinal": cat_db["ordinal"],
            "category_name_official": cat_db["name"],
            "category_ml": cat_db["display_name_ml"],
            "subcategories": subs_for_ui,
        },
    )


def _bind_category_and_sub(conn: sqlite3.Connection, session: dict, cat_db: dict, sub_db: dict, context_text: str, ai: Any = None) -> dict:
    slots = dict(session.get("slots") or {})
    # Drop internal candidate scratch keys once choice is bound
    for k in ("_candidate_sub_ids", "_candidate_cat_ordinals", "_candidate_cat_id"):
        slots.pop(k, None)
    rule = get_rule_for_subcategory(conn, int(sub_db["id"]))
    _apply_fields(
        conn,
        session,
        {
            "category_id": int(cat_db["id"]),
            "subcategory_id": int(sub_db["id"]),
            "rule_id": rule["id"] if rule else None,
            "slots": slots,
            "pending_question": "",
            "confirmed_final": 0,
            "emergency_flag": 0,
        },
    )
    # Move cleanly to CLASSIFICATION state if not already there or above it so subsequent moves are legal
    # `CLASSIFICATION` is self-allowed; `_go` finds allowed path from current state
    _go(conn, session, "CLASSIFICATION")
    return _advance_from_category_sub(conn, session, text_for_context=context_text)


# ---------------------------------------------------------------------------
# Turn handler by pending_question (highest priority for context continuity)
# ---------------------------------------------------------------------------

def _handle_pending(conn: sqlite3.Connection, session: dict, text: str, ai: Any) -> dict | None:
    pq = session.get("pending_question") or ""

    if pq == "choose_category":
        tax = load_taxonomy(conn)
        cand_ordinals = (session.get("slots") or {}).get("_candidate_cat_ordinals") or []
        cand_cats = [tax["cats_by_ordinal"][o] for o in cand_ordinals if o in tax["cats_by_ordinal"]]
        # Allow user choosing a number 1..N referring to position of shown list too
        chosen = None
        s_t = text.strip()
        if s_t.isdigit() and cand_cats and 1 <= int(s_t) <= len(cand_cats):
            # Ambiguous between global ordinal (e.g. 3=POLE) and list index — prefer direct official ordinal if in cand list
            ordn = int(s_t)
            in_ord = [c for c in cand_cats if c["ordinal"] == ordn]
            chosen = in_ord[0] if in_ord else cand_cats[ordn - 1]
        else:
            chosen = _resolve_category_from_text(text, tax, cand_cats if cand_cats else None)
        if chosen is not None:
            # Check if that category needs sub choice -> _start_category_direct handles cleanly
            return _choose_category_by_id(conn, session, int(chosen["id"]), context_text=text, ai=ai)
        from .llm_classifier import llm_classification_enabled as _llm_on
        if _llm_on(ai):
            # LLM classifies natural Malayalam reply to our question (or switches topic cleanly):
            return _fresh_issue_from_clean_state(conn, session, text, ai)
        # Did user type a fresh full problem instead of picking candidate? Try fresh classification if clear score
        ranked = score_categories(text)
        if ranked and ranked[0][1] >= 25:
            return _fresh_issue_from_clean_state(conn, session, text, ai)
        # Repeat question politely
        return _start_classification_turn(conn, session, text, ai)

    if pq == "choose_subcategory":
        sids = [int(x) for x in ((session.get("slots") or {}).get("_candidate_sub_ids") or [])]
        if sids:
            subs = [dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (sid,)).fetchone()) for sid in sids]
            subs = [s for s in subs if s]
            chosen_sub = _resolve_sub_from_text(text, subs)
            if chosen_sub is not None:
                cat_db = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (chosen_sub["category_id"],)).fetchone())
                return _with_cls_provider(_bind_category_and_sub(conn, session, cat_db, chosen_sub, text, ai=ai), "exact_name_match")

            from .llm_classifier import LLM_MODEL, classify_by_llm, llm_classification_enabled as _llm_on_sub
            if _llm_on_sub(ai):
                from .voice_persona import guidance_topic_ml as _gt_ml
                prov_label = LLM_MODEL
                # 1) First let LLM pick strictly among the candidate subtype IDs we just presented (understands spoken paraphrases):
                cand_lines = "\n".join(
                    f"sub_id={s['id']}: {_gt_ml(s.get('display_name_en') or s.get('name_en'), s.get('category_name') or '', 0)} ({s['display_name_en']})"
                    for s in subs
                )
                pick_sub = ai.llm_disambiguate_choice(
                    text,
                    allowed_category_ids=[int(session.get("category_id") or 0)],
                    allowed_subcategory_ids=[int(s["id"]) for s in subs],
                    candidates_context=(
                        f"Caller is answering our spoken question asking which subtype of '{subs[0].get('category_name') or ''}' their issue is.\n"
                        f"Subcategories (Malayalam meaning + official name):\n{cand_lines}"
                    ),
                )
                if pick_sub and pick_sub.get("subcategory_id") in [int(s["id"]) for s in subs]:
                    sid_ch = int(pick_sub["subcategory_id"])
                    srow = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (sid_ch,)).fetchone())
                    c_row = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (int(srow["category_id"]),)).fetchone())
                    return _with_cls_provider(_bind_category_and_sub(conn, session, c_row, srow, text, ai=ai), prov_label)

                # 2) Otherwise see if caller described a completely new problem in another category/subcategory:
                llm_new = classify_by_llm(conn, load_taxonomy(conn), ai, text, context_hint="Caller was previously being asked about one subtype, but may be describing a different electricity issue now.")
                if llm_new and llm_new.get("outcome") == "matched" and llm_new.get("subcategory") is not None:
                    ns = dict(llm_new["subcategory"])
                    nc = dict(llm_new["category"])
                    cur_cat_id = int(session.get("category_id") or 0)
                    if int(nc["id"]) != cur_cat_id or int(ns["id"]) not in [int(x) for x in sids]:
                        return _with_cls_provider(_bind_category_and_sub(conn, session, nc, ns, text, ai=ai), prov_label)
            # If user typed a brand-new unrelated fault that clearly classifies to a strong OTHER category, switch topic cleanly
            tax = load_taxonomy(conn)
            res_new = classify(text, tax)
            nc = res_new.get("category")
            if nc and res_new.get("subcategory") and not res_new.get("ambiguous") and nc["id"] != int(session.get("category_id") or 0):
                return _bind_category_and_sub(conn, session, dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (nc["id"],)).fetchone()), dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (res_new["subcategory"]["id"],)).fetchone()), text, ai=ai)
            # Still couldn't match -> show the category's subtype choices again cleanly
            cid = int(session["category_id"])
            cat_db = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (cid,)).fetchone())
            subs_all = [dict(r) for r in conn.execute("SELECT * FROM complaint_subcategories WHERE category_id=? AND is_placeholder=0 ORDER BY ordinal", (cid,)).fetchall()]
            subs_for_ui = [_compact_sub(s, conn) for s in subs_all]
            reply = (
                f"ക്ഷമിക്കണം, ഏത് ഉപവിഭാഗം എന്നത് കൃത്യമായി മനസ്സിലായില്ല. {cat_db['display_name_ml']} വിഭാഗത്തിൽ പറയേണ്ട പ്രധാന ഉപവിഭാഗങ്ങൾ ഇതാണ്: "
                + " ".join(f"{i+1}) {s['name_ml'] or s['display_name_en']}." for i, s in enumerate(subs_for_ui[:6]))
                + " ഈയിൽ ഒന്നിന്റെ പേര് അല്ലെങ്കിൽ നമ്പർ പറയൂ, അല്ലെങ്കിൽ സ്ക്രീനിലെ ബട്ടൺ അമർത്തൂ."
            )
            return build_result(
                conn, session, reply,
                sub_candidates=subs_for_ui,
                quick_replies=[s["name_ml"] or s["display_name_en"] for s in subs_for_ui[:5]],
                ui_card={"type": "choose_subcategory", "category_ml": cat_db["display_name_ml"], "category_name_official": cat_db["name"], "subcategories": subs_for_ui},
            )

    if pq == "hazard_risk_check":
        # Caller explicitly confirming nobody injured / at risk -> #11 non-immediate hazard report (NOT emergency)
        if mentions_no_one_at_risk(text) and not detect_emergency(text):
            # Bind cat 11 placeholder + hazard_non_immediate
            tax = load_taxonomy(conn)
            cat11 = tax["cats_by_ordinal"][11]
            sub11 = next(s for s in tax["subs_by_cat"][cat11["id"]] if s["is_placeholder"])
            slots = dict(session.get("slots") or {})
            slots["hazard_non_immediate"] = True
            loc = extract_slot_answer("location", text)
            if loc and len(loc.strip()) < len(text.strip()):
                slots["location"] = loc
            _apply_fields(
                conn, session,
                {
                    "category_id": cat11["id"], "subcategory_id": sub11["id"],
                    "rule_id": (get_rule_for_subcategory(conn, int(sub11["id"])) or {}).get("id"),
                    "slots": slots, "pending_question": "", "emergency_flag": 0, "confirmed_final": 0,
                },
            )
            return _advance_from_category_sub(conn, session, text_for_context=text)
        # They did NOT explicitly confirm nobody at risk -> treat as potential immediate emergency escalation (fail safe)
        return _do_emergency(conn, session, text)

    if pq == "confirm_public_office":
        offices = _get_offices(conn)
        chosen_id = _resolve_office_choice(text, offices)
        if chosen_id is not None:
            slots = dict(session.get("slots") or {})
            _apply_fields(conn, session, {"assigned_office_id": int(chosen_id), "pending_question": ""})
            return _check_registration_readiness(conn, session)
        # Perhaps user gave location text instead
        loc_new = extract_slot_answer("location", text)
        chosen2 = match_office(text, offices) if loc_new else None
        if chosen2 is not None:
            slots = dict(session.get("slots") or {})
            if loc_new:
                slots["location"] = loc_new
            _apply_fields(conn, session, {"assigned_office_id": int(chosen2), "slots": slots, "pending_question": ""})
            return _check_registration_readiness(conn, session)
        # Repeat office choice cleanly via readiness (reset assigned_office_id to None so it prompts choice)
        return _check_registration_readiness(conn, session)

    if pq.startswith("slot:"):
        slot_key = pq[5:]
        if slot_key == "location":
            val = _credible_location(text, _get_offices(conn))
        else:
            val = _extract_pending_slot(slot_key, text)
        slots = dict(session.get("slots") or {})
        if val:
            slots[slot_key] = val
            # If user typed location in public flow, refresh office match only if not yet explicitly assigned
            _apply_fields(conn, session, {"slots": slots, "pending_question": ""})
            return _check_registration_readiness(conn, session)
        # Maybe user describes their issue afresh or changes subtopic
        if _looks_like_new_issue(text):
            return _fresh_issue_from_clean_state(conn, session, text, ai)
        q_ml = SLOT_QUESTIONS_ML.get(slot_key, f"{SLOT_LABELS_ML.get(slot_key, slot_key)} പറയുമോ?")
        return build_result(
            conn, session, "ക്ഷമിക്കണം, ആ ഉത്തരം കൃത്യമായി കിട്ടിയില്ല. " + q_ml,
            quick_replies=SLOT_QUICK_REPLIES.get(slot_key, []),
            ui_card={"type": "slot_question", "slot": slot_key, "label_ml": SLOT_LABELS_ML.get(slot_key, slot_key)},
        )

    if pq == "edit_info":
        return _handle_edit_info(conn, session, text, ai)

    return None


def _resolve_office_choice(text: str, offices: list[dict]) -> int | None:
    t = (text or "").lower().strip()
    # Match code FIC-0X or explicit office number
    m = re.search(r"fic[-\s]?0*(\d+)", t)
    if m:
        code = f"FIC-{int(m.group(1)):02d}"
        for o in offices:
            if o["code"] == code:
                return int(o["id"])
    m = re.search(r"(?:office|ഓഫീസ്|സെക്ഷൻ)\s*0*(\d+)", t)
    if m:
        code = f"FIC-{int(m.group(1)):02d}"
        for o in offices:
            if o["code"] == code:
                return int(o["id"])
    # Keyword match via classifier's deterministic matcher (handles logeshwaram, dharmadam, pinarayi etc.)
    m_off = match_office(t, offices)
    if m_off is not None:
        return int(m_off)
    # Pure number 1..6 -> office at index
    s = t.strip().rstrip(".")
    if s.isdigit() and 1 <= int(s) <= len(offices):
        return int(offices[int(s) - 1]["id"])
    # First word/phrase of button text (e.g. 'FIC-01 ...' handled above) or exact name part
    for o in offices:
        nm = o["official_display_name"].replace("Fictional ", "").replace(" (Simulated Demo Office)", "").lower()
        if nm and nm in t:
            return int(o["id"])
    return None


def _looks_like_new_issue(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 12:
        return False
    ranked = score_categories(t)
    return bool(ranked and ranked[0][1] >= 28)


def _fresh_issue_from_clean_state(conn: sqlite3.Connection, session: dict, text: str, ai: Any) -> dict:
    _reset_topic(conn, session)
    _go(conn, session, "ISSUE_IDENTIFICATION")
    return _start_classification_turn(conn, session, text, ai)


def _choose_category_by_id(conn: sqlite3.Connection, session: dict, cat_id: int, *, context_text: str = "", ai: Any = None) -> dict:
    """User explicitly picked a category (button or choice). For Billing/SADS etc. ask exact subtype first."""
    cat_row = conn.execute("SELECT * FROM complaint_categories WHERE id=?", (cat_id,)).fetchone()
    if not cat_row:
        raise InvalidTransition("Selected category does not exist.")
    cat_db = dict(cat_row)
    tax = load_taxonomy(conn)
    subs = [dict(s) for s in tax["subs_by_cat"][cat_db["id"]] if not s["is_placeholder"]]
    placeholders = [s for s in tax["subs_by_cat"][cat_db["id"]] if s["is_placeholder"]]

    if placeholders:
        _reset_topic(conn, session)
        return _bind_category_and_sub(conn, session, cat_db, placeholders[0], context_text or cat_db["name"])

    # Category 1 NO POWER: clicking 'NO POWER RELATED' chooses NO POWER unless user context specifies single/two phase
    if cat_db["ordinal"] == 1 and context_text:
        phase_sub = next((s for s in subs if s["display_name_en"] == "NO POWER"), subs[0])
        if "രണ്ട് ഫേസ്" in context_text or "two phase" in context_text.lower():
            phase_sub = next((s for s in subs if s["display_name_en"] == "NO POWER TWO PHASE"), phase_sub)
        elif "ഒരു ഫേസ്" in context_text or "single phase" in context_text.lower():
            phase_sub = next((s for s in subs if s["display_name_en"] == "NO POWER SINGLE PHASE"), phase_sub)
        _reset_topic(conn, session)
        return _bind_category_and_sub(conn, session, cat_db, phase_sub, context_text)

    # For general category click, try resolving specific sub from context_text first; else ask sub choice
    # Preserve user's problem description slot text across topic reset if context_text meaningful
    context_desc = context_text if context_text else ""
    _reset_topic(conn, session)
    if context_desc:
        slots = dict(session.get("slots") or {})
        slots["user_description"] = context_desc[:500]
        _apply_fields(conn, session, {"slots": slots})
    # Use text context only when it mentions more than category name (e.g. user typed sub choice)
    matched = _resolve_sub_from_text(context_desc, subs) if context_desc and context_desc.lower() != cat_db["name"].lower() else None
    if matched is None and context_desc:
        # Try `classify` full text to see if same category & exact sub
        res = classify(context_desc, tax)
        if res.get("category") and res["category"]["id"] == cat_db["id"] and res.get("subcategory"):
            matched = next((s for s in subs if s["id"] == res["subcategory"]["id"]), None)
    if matched is not None:
        sub_db = dict(conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (matched["id"],)).fetchone())
        return _bind_category_and_sub(conn, session, cat_db, sub_db, context_desc, ai=ai)

    # Ask subtype choice cleanly
    _go(conn, session, "ISSUE_IDENTIFICATION")
    subs_for_ui = [_compact_sub(s, conn) for s in subs]
    slots = dict(session.get("slots") or {})
    slots["_candidate_sub_ids"] = [int(s["id"]) for s in subs_for_ui]
    slots["_candidate_cat_id"] = cat_db["id"]
    _apply_fields(conn, session, {"category_id": cat_db["id"], "subcategory_id": None, "slots": slots, "pending_question": "choose_subcategory"})
    _go(conn, session, "CLASSIFICATION")

    intro = f"{cat_db['display_name_ml']} ({cat_db['name']}) തിരഞ്ഞെടുത്തു."
    if cat_db["ordinal"] == 12:
        intro += " ബില്ലിന്റെ ഏത് ഉപവിഭാഗത്തിലാണ് പ്രശ്നം? കൃത്യമായി ഏതെന്ന് പറയൂ അല്ലെങ്കിൽ സ്ക്രീനിൽ ടാപ്പ് ചെയ്യൂ."
    elif cat_db["ordinal"] == 13:
        intro += " ഏത് സർവീസ് അറ്റ് ഡോർസ്റ്റെപ്സ് അപേക്ഷയെക്കുറിച്ചാണ് താങ്കൾക്ക് അറിയാൻ ആഗ്രഹം?"
    elif cat_db["ordinal"] == 19:
        intro += " ജീവനക്കാരന്റെ റാങ്ക് അനുസരിച്ച് താഴെയുള്ള രണ്ട് ഉപവിഭാഗങ്ങളിൽ ഏതാണ് വേണ്ടത്?"
    elif cat_db["ordinal"] == 18:
        intro += " ഏത് തരത്തിലുള്ള THEFT RELATED കാര്യത്തെക്കുറിച്ചാണ്? (താങ്കളുടെ കൺസ്യൂമർ നമ്പർ നിർബന്ധമില്ല.)"
    else:
        intro += " താഴെയുള്ള ഔദ്യോഗിക ഉപവിഭാഗങ്ങളിൽ ഏതാണ് താങ്കളുടെ പ്രശ്നം?"
    shown5 = subs_for_ui[:5]
    reply = intro + " " + " ".join(f"{i+1}) {s['name_ml'] or s['display_name_en']}." for i, s in enumerate(shown5))
    return build_result(
        conn, session, reply,
        sub_candidates=subs_for_ui,
        quick_replies=[s["name_ml"] or s["display_name_en"] for s in shown5],
        ui_card={"type": "choose_subcategory", "category_ml": cat_db["display_name_ml"], "category_name_official": cat_db["name"], "subcategories": subs_for_ui},
    )


def _handle_edit_info(conn: sqlite3.Connection, session: dict, text: str, ai: Any) -> dict:
    # Allow editing by explicit keywords in Malayalam/English:
    tl = (text or "").lower()
    slots = dict(session.get("slots") or {})
    # Change consumer number -> go back to CONSUMER_ID_COLLECTION
    if any(w in tl for w in ("കൺസ്യൂമർ നമ്പർ", "consumer number", "മറ്റൊരു നമ്പർ")):
        _apply_fields(conn, session, {"consumer_id": None, "is_verified": 0, "caller_confirmed_connection": 0, "slots": {**slots, "identity_matched": False}, "confirmed_final": 0, "pending_question": "consumer_number"})
        _go(conn, session, "CONSUMER_ID_COLLECTION")
        return build_result(conn, session, "ശരി, പുതിയ 13 അക്ക കൺസ്യൂമർ നമ്പർ പറയൂ.")

    # Location change
    if "സ്ഥല" in tl or "location" in tl or "പ്രദേശം" in tl or extract_landmark(text) or any(w in tl for w in ("റോഡ്", "ചന്ത", "പാലം", "തെരുവ്")):
        new_loc = text
        _apply_fields(conn, session, {"slots": {**slots, "location": new_loc[:180]}, "assigned_office_id": None if rule_is_non_direct(conn, session) else session.get("assigned_office_id"), "confirmed_final": 0})
        if rule_is_non_direct(conn, session):
            _apply_fields(conn, session, {"pending_question": "confirm_public_office"})
        return _check_registration_readiness(conn, session)

    # Update any specific slot values present in message
    updated_any = False
    rule = get_rule_for_subcategory(conn, int(session["subcategory_id"])) if session.get("subcategory_id") else None
    cand_slots = list(dict.fromkeys((rule.get("required_slots") or []) + ["landmark", "callback_number"] if rule else ["location", "landmark"]))
    for s in cand_slots:
        v = extract_slot_answer(s, text)
        if v:
            slots[s] = v
            updated_any = True
    if updated_any:
        _apply_fields(conn, session, {"slots": slots, "pending_question": ""})
        return _check_registration_readiness(conn, session)

    # Show final confirmation card again with edit options
    return _check_registration_readiness(conn, session)


def rule_is_non_direct(conn: sqlite3.Connection, session: dict) -> bool:
    if not session.get("subcategory_id"):
        return False
    r = get_rule_for_subcategory(conn, int(session["subcategory_id"]))
    return bool(r and r["handler_type"] != "direct")


# ---------------------------------------------------------------------------
# Consumer verification handler wrapper
# ---------------------------------------------------------------------------

def _handle_verification_turn(conn: sqlite3.Connection, session: dict, text: str) -> dict:
    res = step_verify_consumer(conn, session, text)
    slots = dict(session.get("slots") or {})
    for k, v in (res.get("slots_updates") or {}).items():
        if v is None or v is False and k == "identity_matched" and res["action"] != "need_name_or_place":
            slots[k] = v
        else:
            slots[k] = v

    action = res["action"]
    base_fields: dict[str, Any] = {"slots": slots}

    if action == "got_id":
        base_fields.update({"consumer_id": int(res["consumer_id"]), "is_verified": 0, "caller_confirmed_connection": 0, "pending_question": "consumer_identity_detail"})
        _apply_fields(conn, session, base_fields)
        _go(conn, session, "CONSUMER_VERIFICATION")
        demo_names_hint = [dict(r) for r in conn.execute("SELECT name_ml FROM consumers WHERE id=?", (int(res["consumer_id"]),)).fetchall()]
        # `verification.py` deliberately does NOT reveal the name before identity match.
        # Add a demo hint button ONLY for masked name? Avoid exposing registered name before match — keep safety strict!
        # Demo fixtures panel on page lets evaluator see synthetic names; conversation itself requires user to state them.
        return build_result(
            conn, session, res["reply_ml"], ui_card=res.get("ui_card"), quick_replies=[],
        )

    if action in ("invalid_id", "consumer_not_found"):
        base_fields.update({"is_verified": 0, "caller_confirmed_connection": 0, "pending_question": "consumer_number"})
        _apply_fields(conn, session, base_fields)
        _go(conn, session, "CONSUMER_ID_COLLECTION")
        demo_sample = [dict(r) for r in conn.execute("SELECT consumer_number, name_ml FROM consumers WHERE is_synthetic=1 ORDER BY id LIMIT 4").fetchall()]
        card = dict(res.get("ui_card") or {})
        card["demo_consumer_numbers"] = [c["consumer_number"] for c in demo_sample]
        return build_result(
            conn, session, res["reply_ml"],
            quick_replies=[c["consumer_number"] for c in demo_sample[:3]],
            ui_card=card,
        )

    if action in ("need_reenter_id", "switch_consumer_id", "rejected_connection"):
        slots["identity_matched"] = False
        base_fields.update({"slots": slots, "consumer_id": None, "is_verified": 0, "caller_confirmed_connection": 0, "pending_question": "consumer_number"})
        _apply_fields(conn, session, base_fields)
        _go(conn, session, "CONSUMER_ID_COLLECTION")
        return build_result(conn, session, res["reply_ml"], ui_card=res.get("ui_card"))

    if action in ("need_name_or_place", "repeat_confirm_connection", "matched_show_confirm"):
        base_fields.update({"is_verified": 0, "caller_confirmed_connection": 0, "pending_question": "identity_match" if action != "matched_show_confirm" else "confirm_connection"})
        _apply_fields(conn, session, base_fields)
        _go(conn, session, "CONSUMER_VERIFICATION")
        qr = []
        if action == "matched_show_confirm":
            qr = ["അതെ ശരിയാണ്", "മറ്റൊരു നമ്പറാണ്"]
        return build_result(conn, session, res["reply_ml"], ui_card=res.get("ui_card"), quick_replies=qr)

    if action == "verified":
        # Consumer verified (simulated) & confirmed their connection -> mark and move to office + remaining required slots
        cr = conn.execute("SELECT section_office_id FROM consumers WHERE id=?", (session.get("consumer_id"),)).fetchone()
        base_fields.update({
            "is_verified": 1, "caller_confirmed_connection": 1,
            "assigned_office_id": cr["section_office_id"] if cr else session.get("assigned_office_id"),
            "pending_question": "",
        })
        _apply_fields(conn, session, base_fields)
        info_res = _check_registration_readiness(conn, session)
        # Prepend warm confirmation sentence while preserving new state's structured fields/reply
        merged_ack = "ശരി, കണക്ഷൻ പരിശോധന തീരെന്തി! " + info_res["reply_ml"]
        info_res["reply_ml"] = merged_ack
        info_res["reply_text"] = merged_ack
        info_res["spoken_reply_ml"] = merged_ack
        return info_res

    # Fallback
    return build_result(conn, session, res.get("reply_ml") or "ദയവായി ക്രമീകരിച്ച വിവരം വീണ്ടും പറയൂ.", ui_card=res.get("ui_card"))


# ---------------------------------------------------------------------------
# Final confirmation handler
# ---------------------------------------------------------------------------

def _handle_final_confirmation(conn: sqlite3.Connection, session: dict, text: str) -> dict:
    if is_no(text) and not is_yes(text):
        _apply_fields(conn, session, {"confirmed_final": 0, "pending_question": "edit_info"})
        _go(conn, session, "INFORMATION_COLLECTION")
        reply = (
            "ശരി, ഞാൻ ഇതുവരെ രജിസ്റ്റർ ചെയ്തിട്ടില്ല. ഏത് വിവരമാണ് മാറ്റേണ്ടത് എന്ന് പറയൂ "
            "(ഉദാഹരണത്തിന്: സ്ഥലം മാറി, ലക്ഷണം മാറ്റണം, അല്ലെങ്കിൽ പുതിയ കൺസ്യൂമർ നമ്പർ). "
            "മാറ്റത്തിന് വിവരം ടൈപ്പ് ചെയ്യൂ അല്ലെങ്കിൽ പുതിയ വിഷയം ആയി തുടങ്ങാം എന്ന് പറയൂ."
        )
        return build_result(
            conn, session, reply,
            quick_replies=["പുതിയ കൺസ്യൂമർ നമ്പർ വേണം", "സ്ഥലം മാറണം", "പുതിയ വിഷയം ചോദിക്കണം"],
            ui_card={"type": "edit_info_prompt", "editable_slots": SLOT_LABELS_ML},
        )

    if is_yes(text) or "രജിസ്റ്റർ ചെയ്യൂ" in text.lower() or "register" in text.lower():
        _apply_fields(conn, session, {"confirmed_final": 1, "pending_question": ""})
        _go(conn, session, "COMPLAINT_REGISTRATION")
        try:
            reg = register_from_session(conn, session)
        except ServiceError as exc:
            # Move back cleanly to FINAL_CONFIRMATION (nothing persisted in complaints on failure!)
            _apply_fields(conn, session, {"confirmed_final": 0, "pending_question": "confirm_final"})
            try:
                _go(conn, session, "FINAL_CONFIRMATION")
            except Exception:
                pass
            if exc.extra.get("duplicate_found"):
                ref_old = exc.extra.get("existing_reference_number", "")
                reply = (
                    f"തിരികെ വരുന്ന അറിയിപ്പ്: ഈ അതേ ഉപഭോക്താവിന്റെ അല്ലെങ്കിൽ സ്ഥലത്തിന്റെ അതേ വിഭാഗത്തിലെ ഒരു പരാതി ഇതിനകം നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ ഓപ്പൺ ആയി ഉണ്ട് — "
                    f"നിലവിലുള്ള റഫറൻസ് {ref_old} (സ്ഥിതി: {exc.extra.get('existing_status', 'Registered')}, ഓഫീസ്: {exc.extra.get('existing_office_name', '')}). "
                    "ഒരേ വിഷയത്തിന് ആവർത്തിച്ച് പുതിയ പരാതി ഉണ്ടാക്കില്ല — ഡ്യൂപ്ലിക്കറ്റ് ടിക്കറ്റ് ഞാൻ ഉണ്ടാക്കിയില്ല."
                )
                return build_result(
                    conn, session, reply, duplicate_info=exc.extra,
                    ui_card={"type": "duplicate_prevented", **exc.extra},
                    quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
                )
            missing_ml = " ".join(f"{k}: കിട്ടിയില്ല." for k in exc.missing_fields)
            reply = (
                "സുരക്ഷാ വ്യവസ്ഥ പ്രകാരം രജിസ്ട്രേഷൻ നടത്തിയില്ല. എന്തുകൊണ്ടെന്നാൽ നിർബന്ധമായ വിവരങ്ങൾ/സ്ഥിരീകരണം ഇനിയും പൂർത്തിയാക്കിയിട്ടില്ല. "
                + missing_ml + " ദയവായി ആ വിവരങ്ങൾ പൂർത്തിയാക്കൂ."
            )
            return build_result(conn, session, reply, ui_card={"type": "registration_blocked", "missing_fields": exc.missing_fields})

        c_full = reg["complaint"]
        ref = c_full["reference_number"]
        _apply_fields(conn, session, {"result_ref": ref, "result_kind": "complaint", "pending_question": ""})
        _go(conn, session, "REGISTRATION_SUCCESS", result_ref=ref)

        kind_text = (
            "ഉപഭോക്തൃ പരാതി (Group A)" if c_full["kind"] == "consumer_complaint" else
            "പൊതു അടിസ്ഥാന സൗകര്യ റിപ്പോർട്ട് (Group B)" if c_full["kind"] == "public_infrastructure_report" else
            "ഹസാർഡ് റിപ്പോർട്ട് (P1 ഹസാർഡ് ഫ്ലാഗ്)"
        )
        ver_line = " പരിശോധന സിമുലേറ്റഡ് ആയിരുന്നു (SIMULATED) — ഔദ്യോഗിക KSEB പരിശോധന അല്ല." if c_full["kind"] == "consumer_complaint" else ""
        reply = (
            f"രജിസ്ട്രേഷൻ പൂർത്തിയായി! നമ്മുടെ സ്വതന്ത്ര Voice-to-KSEB ഡെമോ ഡാറ്റാബേസിൽ റഫറൻസ് നമ്പർ {ref} എന്ന നമ്പറിൽ "
            f"{kind_text} രേഖപ്പെടുത്തി. താങ്കളുടെ പരാതി റൗട്ട് ചെയ്ത ഡെമോ സെക്ഷൻ ഓഫീസ്: {c_full['office_name']} (FICTIONAL ഡെമോ ഓഫീസ്). "
            f"നിലവിലെ സ്ഥിതി: Registered.{ver_line} "
            + STANDALONE_REG_NOTE + " "
            "ഔദ്യോഗിക KSEB സിസ്റ്റത്തിൽ പരാതി ചേർക്കണമെങ്കിൽ 1912 അല്ലെങ്കിൽ ഔദ്യോഗിക വെബ്സൈറ്റ് ഉപയോഗിക്കുക."
        )
        return build_result(
            conn, session, reply,
            complaint=c_full,
            ui_card={
                "type": "complaint_success",
                "reference_number": ref,
                "kind": c_full["kind"],
                "kind_label_ml": kind_text,
                "status": c_full["status"],
                "office_name": c_full["office_name"],
                "category_official": c_full["category_name"],
                "subcategory": c_full["subcategory_display_en"] or c_full["subcategory_text"],
                "consumer_number": c_full["consumer_number"],
                "verification_simulated": c_full["kind"] == "consumer_complaint",
                "priority_label": c_full["priority_label"],
                "priority_is_proposed": True,
                "history": c_full["history"],
                "standalone_notice_ml": STANDALONE_REG_NOTE,
                "is_official_kseb_ticket": False,
            },
            quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
        )

    # Unclear response at FINAL_CONFIRMATION — repeat summary briefly and keep invariants
    cat, sub = _resolve_sub_cat_objs(conn, session)
    rule = get_rule_for_subcategory(conn, int(sub["id"]))
    kind = "consumer_complaint" if rule["direct_registration_allowed"] else ("public_infrastructure_report" if rule["allow_public_report"] else "hazard_report")
    summary, card, qr = _build_confirmation_reply_and_card(conn, session, cat, sub, rule, kind)
    reply = "കുറഞ്ഞത് ഈ കാര്യങ്ങൾ ശരിയാണോ എന്ന് മാത്രം ഉത്തരം തരൂ: " + summary
    return build_result(conn, session, reply, ui_card=card, quick_replies=qr)


# ---------------------------------------------------------------------------
# Guidance follow-up handler while in DOCUMENT_GUIDANCE
# ---------------------------------------------------------------------------

def _handle_guidance_turn(conn: sqlite3.Connection, session: dict, text: str, ai: Any) -> dict:
    tl = text.lower().strip()
    # Specific questions asked on a phone call must be ANSWERED first — never treated as consent to save:
    ask_kind = ""
    if any(k in tl for k in ("രേഖ", "സർട്ടിഫിക്കട", "സർട്ടിഫിക്കറ്റ", "ഐഡി", "ആധാർ", "പേപ്പർ")):
        ask_kind = "documents"
    elif any(k in tl for k in ("ഫീസ", "ചെലവ", "നിരക്ക", "രൂപ", "പണം എത്ര")) and not any(k in tl for k in ("സോളാർ ഫീസ് തിരികെ", "റീഫണ്ട്", "തിരികെ ലഭിക്ക")):
        ask_kind = "fee"
    elif any(k in tl for k in ("ദിവസ", "സമയ", "വൈകു", "തീരാൻ", "കിട്ടാൻ എത്ര", "കാലാവധി")):
        ask_kind = "time"
    elif any(k in tl for k in ("ഓൺലൈ", "പോർട്ടല", "പോർട്ടൽ", "വെബ്സൈ", "ലിങ്ക", "ഓഫീസില", "എവിടെ", "എങ്ങനെ")) and not any(k in tl for k in ("സ്ഥലം മാറ്റ", "മീറ്റർ സ്ഥലം", "പോൾ സ്ഥലം")):
        ask_kind = "channel"

    # Explicit save intent only (short pure yes, or clear save request):
    pure_yes_save = text.strip().rstrip(".!?") in {
        "അതെ", "ശരി", "ശരി അതെ", "അതെ ശരി", "സേവ് ചെയ്യൂ", "ശരി, സേവ് ചെയ്യൂ",
        "ശരി സേവ് ചെയ്യൂ", "ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ", "ശരി ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ", "yes", "ok",
    }
    save_word = "സേവ്" in tl and not any(w in tl for w in ("വേണ്ട", "അല്ല", "ചെയ്യേണ്ട"))
    if (save_word or pure_yes_save) and not detect_emergency(text) and "ഷോക്ക്" not in tl and not ask_kind:
        return _do_save_guidance(conn, session)

    if is_no(text) and len(text) < 40:
        return _finish_guidance_without_saving(conn, session)

    # User provided 13-digit consumer number to attach to guidance note (informational ONLY)
    from .verification import extract_13_digit_or_partial, find_consumer
    info = extract_13_digit_or_partial(text, strict_id_state=False)
    if info["valid_format"]:
        cnum = info["digits"]
        found = find_consumer(conn, cnum)
        slots = dict(session.get("slots") or {})
        slots["consumer_number"] = cnum
        _apply_fields(conn, session, {"slots": slots, "consumer_id": None})
        note = "ശരി, ആ കൺസ്യൂമർ നമ്പർ ഈ ഗൈഡൻസ് കുറിപ്പുമായി ചേർക്കാൻ എഴുതിയിട്ടുണ്ട് — പക്ഷേ അത് ഇവിടെ ഔദ്യോഗികമായി പരിശോധിച്ചതല്ല"
        # Actually save_guidance_record only stores consumer_id when passed on session; for matched demo consumer attach consumer_id via session ONLY for guidance_records insert
        if found:
            slots["_guidance_demo_consumer_id"] = found["id"]
        _apply_fields(conn, session, {"slots": slots})
        reply = note + ". പരാതി ടിക്കറ്റും ഉണ്ടാക്കുന്നില്ല — ഇത് ഗൈഡൻസ് കുറിപ്പ് മാത്രമാണ്. ഈ കുറിപ്പ് സേവ് ചെയ്യണോ?"
        return build_result(conn, session, reply, quick_replies=["ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ", "വേണ്ട"])

    # Did user ask a clear new electricity problem/question of a different category? Let fresh classification handle
    if _looks_like_new_issue(text):
        return _fresh_issue_from_clean_state(conn, session, text, ai)

    # Otherwise answer the specific phone question (or brief overview if still confused) + stay in DOCUMENT_GUIDANCE
    cat, sub = _resolve_sub_cat_objs(conn, session)
    rule = get_rule_for_subcategory(conn, int(sub["id"]))
    bundle = build_guidance_bundle(conn, cat, sub if not sub.get("is_placeholder") else None)
    _apply_fields(conn, session, {"pending_question": "guidance_after"})
    bundle_card = {
        "type": "guidance",
        "kind": "guidance_only",
        "category_ordinal": cat["ordinal"],
        "category_name_official": cat["name"],
        "category_ml": cat["display_name_ml"],
        "subcategory_en": sub["display_name_en"],
        "subcategory_ml": sub.get("name_ml") or sub["display_name_en"],
        "bundle": bundle,
        "documents": bundle.get("documents") or [],
        "fee_text": bundle["fee_text"],
        "fee_is_verified": bundle["fee_is_verified"],
        "processing_time_text": bundle["processing_time_text"],
        "processing_time_verified": bundle["processing_time_verified"],
        "source_url": bundle["source_url"],
        "portal_url": bundle["portal_url"],
        "last_verified_date": bundle["last_verified_date"],
        "honesty_footer_ml": HONESTY_FOOTER_ML,
        "never_creates_complaint": True,
        "guidance_answer_kind": ask_kind or "overview",
        "consumer_number_required_on_official_form": bool(rule["consumer_number_required"]),
    }
    return build_result(
        conn, session, "ഗൈഡൻസ് മറുപടി.", guidance=bundle, ui_card=bundle_card,
        quick_replies=["രേഖകൾ ഏതൊക്കെയാണ്?", "ഫീസ് എത്രയാണ്?", "ഓൺലൈനായി അപേക്ഷിക്കാമോ?", "ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ", "വേണ്ട"],
    )


# Patch save_guidance_record call inside _do_save_guidance to forward consumer_id if guidance consumer id stored
def _do_save_guidance_wrapper(conn: sqlite3.Connection, session: dict) -> dict:
    tmp_s = dict(session)
    gcid = (session.get("slots") or {}).get("_guidance_demo_consumer_id")
    if gcid:
        tmp_s["consumer_id"] = int(gcid)
    # Call direct function via temporarily wrapping session values in engine _do_save_guidance body equivalent
    cat, sub = _resolve_sub_cat_objs(conn, tmp_s)
    rule = get_rule_for_subcategory(conn, int(sub["id"])) if sub else None
    bundle = build_guidance_bundle(conn, cat, sub if not sub.get("is_placeholder") else None)
    gr = save_guidance_record(conn, tmp_s, bundle, notes="Guidance summary saved by caller in standalone Voice-to-KSEB DB. official_application_submitted=0 always.")
    _apply_fields(conn, session, {"result_ref": gr["reference_number"], "result_kind": "guidance_record", "pending_question": ""})
    _go(conn, session, "CONVERSATION_COMPLETED")
    reply = (
        f"ഞങ്ങളുടെ ഡെമോ ഡാറ്റാബേസിൽ ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്തു — റഫറൻസ് നമ്പർ {gr['reference_number']}. "
        "ഇത് ഒരു ഗൈഡൻസ് കുറിപ്പ് മാത്രമാണ്. KSEB-ന്റെ ഔദ്യോഗിക ഫോമിലോ ഔദ്യോഗിക സിസ്റ്റത്തിലോ കൃത്യ അപേക്ഷ അല്ലെങ്കിൽ പരാതി സമർപ്പിച്ചിട്ടില്ല "
        "(official_application_submitted = 0). ഔദ്യോഗിക ഫോം പൂരിപ്പിക്കാനോ പരാതി നൽകാനോ ഔദ്യോഗിക വെബ്സൈറ്റ് ലിങ്കും "
        "കസ്റ്റമർ കെയർ 1912 / 9496001912 അല്ലെങ്കിൽ അന്ധസ്ഥ സെക്ഷൻ ഓഫീസ് ഉപയോഗിക്കുക. മറ്റൊരു വിഷയം ഉണ്ടെങ്കിൽ പറയൂ."
    )
    return build_result(
        conn, session, reply, guidance=bundle, guidance_record=gr,
        ui_card={
            "type": "guidance_saved",
            "reference_number": gr["reference_number"],
            "official_application_submitted": False,
            "is_official_application_or_ticket": False,
            "honest_message_ml": gr["notes"],
            "bundle": bundle,
            "fee_is_verified": gr["fee_is_verified"],
            "fee_text": gr["fee_text"],
            "source_url": gr["source_url"],
            "last_verified_date": gr["last_verified_date"],
        },
        quick_replies=["പുതിയ വിഷയം ചോദിക്കണം"],
    )


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def _process_user_turn_core(
    conn: sqlite3.Connection,
    session_ref: int | str,
    text: str,
    *,
    input_mode: str = "text",
    ai: Any = None,
) -> dict[str, Any]:
    """Main conversation entry point — backend state machine decides every action."""
    text = (text or "").strip()
    session = load_session_any(conn, session_ref)
    if session is None:
        raise ValueError(f"Conversation session '{session_ref}' not found.")
    prev_state = session["state"]
    _log_message(conn, session["id"], "user", text, input_mode=input_mode, state_at_time=session["state"])

    if not text:
        reply = "ക്ഷമിക്കണം, താങ്കൾ പറഞ്ഞത് കൃത്യമായി കേട്ടില്ല — ഒന്ന് വീണ്ടും പറയാമോ?"
        out = build_result(conn, session, reply, prev_state=prev_state)
        _log_message(conn, session["id"], "assistant", reply, input_mode="system", state_at_time=out["state"])
        return out

    out: dict[str, Any]

    # 1. EMERGENCY OVERRIDE AT ANY TURN — highest priority in the entire engine.
    # Exception: when explicitly answering our #11 safety question with explicit "nobody injured" negation -> #11 non-immediate.
    explicit_no_risk_here = (session.get("pending_question") == "hazard_risk_check") and mentions_no_one_at_risk(text) and not detect_emergency(text)
    # Also #11 fresh message explicitly saying nobody injured + hazard words should reach #11 branch instead of hard emergency (only non-acute)
    is_acute_emergency = (detect_emergency(text) or mentions_injury_or_active_risk(text)) and not explicit_no_risk_here
    if is_acute_emergency:
        out = _do_emergency(conn, session, text)
        _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", intent_summary="emergency_override", state_at_time=out["state"])
        return out

    # 2. Human support request at any turn (unless it's just filing misconduct — those phrases are specific)
    if _is_human_support_request(text) or text.strip() == "പുതിയ വിഷയം ചോദിക്കണം":
        if text.strip() == "പുതിയ വിഷയം ചോദിക്കണം":
            _reset_topic(conn, session)
            out = build_result(
                conn, session, "നമസ്കാരം, പുതിയ വിഷയം ആയി തുടങ്ങാം. താങ്കളുടെ പ്രശ്നം മലയാളത്തിലോ ഇംഗ്ലീഷിലോ പറയൂ.",
                prev_state=prev_state, ui_card={"type": "new_topic_ready"},
                quick_replies=["വീട്ടിൽ കറന്റില്ല", "തെരുവ് വിളക്ക് കത്തുന്നില്ല", "ബിൽ കൂടി വന്നു", "ട്രാൻസ്ഫോർമറിൽ ഓയിൽ ചോരുന്നു"],
            )
        else:
            out = _do_human_support(conn, session, text)
        _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", intent_summary="new_topic_or_human", state_at_time=out["state"])
        return out

    # 3. Explicit new-topic keywords reset current flow cleanly (except inside text descriptions containing 'പുതിയ പരാതി' while registering?) Keep keyword match exact short/medium phrases
    if _is_new_topic_request(text) and len(text.strip()) < 45:
        out = _fresh_issue_from_clean_state(conn, session, "", ai)
        out["reply_ml"] = "പുതിയ വിഷയത്തിലേക്ക് തിരിയാം. താങ്കളുടെ പ്രശ്നം എന്താണ് എന്ന് മലയാളത്തിൽ പറയൂ."
        out["reply_text"] = out["reply_ml"]
        _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", state_at_time=out["state"])
        return out

    state = session["state"]
    pq = session.get("pending_question") or ""

    # 4. Completed / greeting / fresh issue states
    if state == "GREETING":
        _go(conn, session, "ISSUE_IDENTIFICATION")
        out = _start_classification_turn(conn, session, text, ai)

    elif state == "ISSUE_IDENTIFICATION" and not pq.startswith(("choose_", "hazard", "slot:", "confirm_public_office")):
        out = _start_classification_turn(conn, session, text, ai)

    elif state == "CLASSIFICATION" or (state == "FOLLOW_UP" and pq != "hazard_risk_check"):
        handled = _handle_pending(conn, session, text, ai)
        if handled is not None:
            out = handled
        else:
            out = _start_classification_turn(conn, session, text, ai)

    elif state == "CONSUMER_ID_COLLECTION" or state == "CONSUMER_VERIFICATION":
        out = _handle_verification_turn(conn, session, text)

    elif state == "INFORMATION_COLLECTION":
        handled = _handle_pending(conn, session, text, ai)
        if handled is not None:
            out = handled
        elif pq == "edit_info":
            out = _handle_edit_info(conn, session, text, ai)
        else:
            # Maybe caller typed an updated slot description -> check if new issue
            if _looks_like_new_issue(text):
                out = _fresh_issue_from_clean_state(conn, session, text, ai)
            else:
                out = _check_registration_readiness(conn, session)

    elif state == "FOLLOW_UP" and pq == "hazard_risk_check":
        out = _handle_pending(conn, session, text, ai) or _do_emergency(conn, session, text)

    elif state == "FINAL_CONFIRMATION":
        # Allow editing via explicit keyword before checking yes
        if not is_yes(text) and not is_no(text) and len(text) > 12 and any(k in text.lower() for k in ("സ്ഥലം", "പ്രദേശം", "റോഡ്", "ലക്ഷണം", "നമ്പർ")):
            out = _handle_edit_info(conn, session, text, ai)
        else:
            out = _handle_final_confirmation(conn, session, text)

    elif state == "COMPLAINT_REGISTRATION":
        # Should be transient within one turn; guard so client cannot fake confirmed registration
        _apply_fields(conn, session, {"confirmed_final": 0})
        _go(conn, session, "FINAL_CONFIRMATION")
        out = build_result(conn, session, "രജിസ്ട്രേഷൻ പൂർത്തിയാകാത്ത നിലയിൽ ആണ്. ദയവായി പുതിയായി സ്ഥിരീകരിക്കുക.")

    elif state == "DOCUMENT_GUIDANCE":
        out = _handle_guidance_turn(conn, session, text, ai)

    elif state in ("CONVERSATION_COMPLETED", "REGISTRATION_SUCCESS"):
        # Fresh user message after completion = treat as brand-new issue in this session (unless asking about status of just created ref)
        if session.get("result_ref") and session["result_ref"] in text.replace(" ", ""):
            out = build_result(
                conn, session,
                f"നിങ്ങളുടെ റഫറൻസ് {session['result_ref']} നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ ഉണ്ട്. ഇത് ഔദ്യോഗിക KSEB പരാതി നമ്പറല്ല.",
                prev_state=prev_state, ui_card={"type": "reference_reminder", "reference_number": session["result_ref"], "result_kind": session.get("result_kind")},
            )
        else:
            _reset_topic(conn, session)
            out = _start_classification_turn(conn, session, text, ai)

    elif state == "HUMAN_ESCALATION":
        # Emergency state: if another acute issue arrives it's already handled above; allow explicit fresh non-emergency start
        if session.get("emergency_flag") and not _is_new_topic_request(text) and not _looks_like_new_issue(text):
            out = _do_emergency(conn, session, text)
        else:
            _reset_topic(conn, session)
            out = _start_classification_turn(conn, session, text, ai)
    else:
        _reset_topic(conn, session)
        out = _start_classification_turn(conn, session, text, ai)

    _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", state_at_time=out["state"])
    out["previous_state"] = prev_state
    return out


def _recent_bot_lines(conn: sqlite3.Connection, session_id: int, limit: int = 4) -> list[str]:
    rows = conn.execute(
        "SELECT content FROM conversation_messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    return [(r[0] or "").strip() for r in rows]


def _last_two_same(lst: list[str]) -> bool:
    return len(lst) >= 2 and lst[0].strip() == lst[1].strip()


def _caller_view_consumer_info(conn: sqlite3.Connection, session: dict) -> dict | None:
    slots = session.get("slots") or {}
    if session.get("consumer_id") and (slots.get("identity_matched") or session.get("is_verified")):
        row = conn.execute("SELECT name_ml, name FROM consumers WHERE id=?", (int(session["consumer_id"]),)).fetchone()
        if row:
            return dict(row)
    return None


def process_user_turn(
    conn: sqlite3.Connection,
    session_ref: int | str,
    text: str,
    *,
    input_mode: str = "text",
    ai: Any = None,
) -> dict[str, Any]:
    """Phone-call style public wrapper around the deterministic state machine.

    Intercepts pure phone-conversation intents (silence/inaudible, 'ഹലോ', 'കേട്ടില്ല',
    'മനസ്സിലായില്ല', 'കൺസ്യൂമർ നമ്പർ കൈയ്യിലില്ല') so a caller on a phone never gets
    web-form instructions, never gets the exact same speech twice in a row, and never
    skips Master Mapping locks.
    """
    raw_text = (text or "").strip()
    session = load_session_any(conn, session_ref)
    if session is None:
        raise ValueError(f"Conversation session '{session_ref}' not found.")
    prev_state = session["state"]
    prev_bot = _recent_bot_lines(conn, session["id"], 6)
    st = session["state"]
    pq = session.get("pending_question") or ""

    def _emit_conversational(reply_text: str, *, ui_card: dict | None = None, quick_replies: list[str] | None = None, intent: str = "phone_chat") -> dict:
        _log_message(conn, session["id"], "user", raw_text, input_mode=input_mode, state_at_time=st)
        out = build_result(
            conn, session, reply_text, prev_state=prev_state,
            ui_card=ui_card or {"type": "phone_conversation"},
            quick_replies=quick_replies, spoken_override_ml=reply_text,
        )
        _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", intent_summary=intent, state_at_time=out["state"])
        out["previous_state"] = prev_state
        out["is_official_kseb_ticket"] = False
        out["is_official_kseb_application"] = False
        return out

    # 1. Acute emergency ALWAYS goes straight to core emergency override — never caught by small-talk:
    explicit_no_risk = (pq == "hazard_risk_check") and mentions_no_one_at_risk(raw_text) and not detect_emergency(raw_text)
    acute = bool(raw_text) and (detect_emergency(raw_text) or mentions_injury_or_active_risk(raw_text)) and not explicit_no_risk

    if not raw_text:
        opts = [
            "ക്ഷമിക്കണം, ശബ്ദം കൃത്യമായി കേട്ടില്ല — ഇടവേളയ്ക്ക് ഒന്ന് പറയൂ?",
            "ഒന്നുകൂടി സംസാരിക്കൂ, ഞാൻ കേൾക്കാൻ റെഡിയാണ്.",
            "ശബ്ദം കുറച്ച് മങ്ങി, നിങ്ങൾ പറഞ്ഞത് വീണ്ടും കേൾക്കണം.",
        ]
        from .voice_persona import pick_fresh
        return _emit_conversational(pick_fresh(opts, prev_bot), intent="call_empty_or_inaudible")

    if not acute:
        # Human support & new topic remain handled by core exactly as designed.
        if is_pure_greeting_here(raw_text):
            from .voice_persona import pick_fresh
            if st == "HUMAN_ESCALATION" and session.get("emergency_flag"):
                em_opts = [
                    "ഹലോ, കേൾക്കുന്നുണ്ട്! ഓർമ്മയിൽ വെക്കൂ — വയറിൽ കൈ വെക്കരുത്, കുറഞ്ഞത് 8 മീറ്റർ അകലെ നിൽക്കൂ. ഉടൻ 9496010101 അല്ലെങ്കിൽ 112 വിളിക്കൂ.",
                    "ഞാൻ ഇവിടെയുണ്ട്! സ്വന്തം സുരക്ഷയ്ക്ക് 8 മീറ്റർ അകലെ നിൽക്കൂ, വയറിന് സമീപം പോകരുത് — 1912 അല്ലെങ്കിൽ 112 വിളിക്കൂ.",
                ]
                return _emit_conversational(pick_fresh(em_opts, prev_bot), intent="call_greeting_during_emergency")
            if st in ("REGISTRATION_SUCCESS", "CONVERSATION_COMPLETED"):
                g_opts = [
                    "നമസ്കാരം! മറ്റെന്തെങ്കിലും പ്രശ്നത്തിനോ വിവരത്തിനോ വിളിച്ചതാണോ? പറയൂ.",
                    "നമസ്കാരം, കേൾക്കുന്നുണ്ട്! പുതിയതായി എന്തെങ്കിലും അറിയണമെങ്കിൽ പറയൂ.",
                ]
                return _emit_conversational(pick_fresh(g_opts, prev_bot), intent="call_greeting_after_done")
            opts = [
                "നമസ്കാരം! കേൾക്കുന്നുണ്ട്, സംസാരിക്കൂ — നിങ്ങളുടെ പ്രശ്നം എന്താണ്?",
                "ഹലോ, കേൾക്കുന്നു! ഫോണിൽ ഏത് പ്രശ്നത്തിനാണ് വിളിച്ചത്?",
            ]
            return _emit_conversational(pick_fresh(opts, prev_bot), intent="call_greeting")

        if _vp_is_repeat(raw_text):
            if st == "REGISTRATION_SUCCESS" and session.get("result_ref"):
                from .voice_persona import speak_ref_ml, pick_fresh
                ref_sp = speak_ref_ml(session["result_ref"])
                ropts = [
                    f"വീണ്ടും പറയാം — നമ്മുടെ ടെസ്റ്റ് രേഖയിലെ പരാതിയുടെ റഫറൻസ് നമ്പർ {ref_sp}. ഇത് ഔദ്യോഗിക കെ എസ് ഇ ബി ടിക്കറ്റല്ല.",
                    f"പരാതി നമ്മുടെ ടെസ്റ്റ് ഡെമോയിലാണ് ഉള്ളത്, ഔദ്യോഗിക ടിക്കറ്റല്ല — അതിന്റെ റഫറൻസ് നമ്പർ {ref_sp}.",
                ]
                return _emit_conversational(pick_fresh(ropts, prev_bot), intent="call_repeat_result_ref")
            if st == "CONVERSATION_COMPLETED" and session.get("result_ref"):
                from .voice_persona import speak_ref_ml, pick_fresh
                ref_sp = speak_ref_ml(session["result_ref"])
                ropts = [
                    f"വീണ്ടും പറയാം — ഗൈഡൻസ് കുറിപ്പിന്റെ റഫറൻസ് {ref_sp}, ഔദ്യോഗിക അപേക്ഷ അല്ല ഇത്.",
                    f"സേവ് ചെയ്തത് ടെസ്റ്റിലെ ഗൈഡൻസ് കുറിപ്പാണ്, അപേക്ഷ അല്ല — നമ്പർ {ref_sp}.",
                ]
                return _emit_conversational(pick_fresh(ropts, prev_bot), intent="call_repeat_guidance_ref")
            if st == "HUMAN_ESCALATION" and session.get("emergency_flag"):
                emr_opts = [
                    "മീണ്ടും പറയാം — സ്വന്തം സുരക്ഷയ്ക്കായി കുറഞ്ഞത് 8 മീറ്റർ അകലെ നിൽക്കൂ, വയറിൽ കൈ വെക്കരുത്. ഉടൻ 9496010101 അല്ലെങ്കിൽ 112 വിളിക്കൂ, ഹെൽപ്പ്‌ലൈൻ 1912-ഉം ഉണ്ട്.",
                    "സുരക്ഷാ വിവരം വീണ്ടും: അകലെ നിൽക്കൂ, 8 മീറ്റർ ദൂരം കാത്തിരിക്കൂ! ഫോണിൽ വിളിക്കേണ്ടത് 9496010101 അല്ലെങ്കിൽ 112 — വൈദ്യുതി ഹെൽപ്പ്‌ലൈൻ 1912.",
                ]
                from .voice_persona import pick_fresh
                return _emit_conversational(pick_fresh(emr_opts, prev_bot), intent="call_repeat_emergency_safety")
            prompt_ml = _vp_prompt_pending(session, _caller_view_consumer_info(conn, session), prev_bot)
            return _emit_conversational(prompt_ml, intent="call_repeat_request")

        if _vp_is_confused(raw_text):
            expl = _vp_explain_pending(session, prev_bot)
            return _emit_conversational(expl, intent="call_confused_explain")

        if _vp_no_cn(raw_text):
            tl_now = raw_text.lower()
            in_cn_flow = st == "CONSUMER_ID_COLLECTION"
            no_bill_while_starting = (
                st in ("GREETING", "ISSUE_IDENTIFICATION", "CLASSIFICATION")
                and session.get("category_id") != 12
                and ("ബിൽ കൈ" in tl_now or "ബിൽ കയ്യിൽ" in tl_now or "നമ്പർ അറിയില്ല" in tl_now or "നമ്പർ ഇല്ല" in tl_now)
            )
            if in_cn_flow or no_bill_while_starting:
                msg = _vp_no_cn_reply(prev_bot)
                return _emit_conversational(msg, intent="call_no_consumer_number_available")

        # On a phone call callers can change topic mid-call ("അല്ല, വാസ്തവം തെരുവ് വിളക്ക് കത്തുന്നില്ല").
        # Before any consumer number has been entered, switch cleanly to the new topic's own mapping-locked flow
        # (Group B still asks location without CN; guidance still never makes tickets; Group A still asks CN).
        if st == "CONSUMER_ID_COLLECTION" and not session.get("consumer_id") and _looks_like_new_issue(raw_text):
            ranked_now = score_categories(raw_text)
            top_cat_id = None
            if ranked_now:
                cur_c = session.get("category_id")
                for ord_val, sc_val, _ in ranked_now:
                    rcat = conn.execute("SELECT id FROM complaint_categories WHERE ordinal=?", (int(ord_val),)).fetchone()
                    if rcat and (cur_c is None or int(rcat["id"]) != int(cur_c)):
                        top_cat_id = int(rcat["id"])
                        break
            if top_cat_id is not None:
                out_sw = _fresh_issue_from_clean_state(conn, session, raw_text, ai)
                _log_message(conn, session["id"], "assistant", out_sw["reply_ml"], input_mode="system", intent_summary="phone_topic_switch", state_at_time=out_sw["state"])
                out_sw["spoken_reply_ml"] = out_sw["reply_ml"]
                out_sw["reply_text"] = out_sw["reply_ml"]
                return out_sw

    out = _process_user_turn_core(conn, session_ref, raw_text, input_mode=input_mode, ai=ai)
    # Core already logged out["reply_ml"]; if it emitted an exact verbatim repeat of the last 1-2 bot turns,
    # replace both the returned reply AND the last logged assistant row so transcript and audio always match and never loop.
    cur_reply = (out.get("reply_ml") or "").strip()
    bot_only = [x for x in prev_bot if x]
    is_emg_out = bool(out.get("emergency")) or (out.get("ui_card") or {}).get("type") == "emergency"
    if (not is_emg_out) and cur_reply and bot_only and (cur_reply == bot_only[0] or (len(bot_only) > 1 and cur_reply == bot_only[1] and _vp_is_repeat(raw_text))):
        fresh = _vp_loop_breaker(session, [cur_reply] + bot_only)
        out["reply_ml"] = fresh
        out["spoken_reply_ml"] = fresh
        out["reply_text"] = fresh
        conn.execute(
            """UPDATE conversation_messages SET content=? WHERE id=(
                SELECT id FROM conversation_messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1
            )""",
            (fresh, session["id"]),
        )
        conn.commit()
    out["spoken_reply_ml"] = out["reply_ml"]
    out["reply_text"] = out["reply_ml"]
    return out


def is_pure_greeting_here(text: str) -> bool:
    return _vp_is_greeting(text)


def process_action(
    conn: sqlite3.Connection,
    session_ref: int | str,
    action: str,
    value: Any = None,
    extra: dict | None = None,
) -> dict[str, Any]:
    """Explicit backend actions from UI buttons/chips — goes through the SAME validation & state machine.

    Supported actions:
      - choose_category (value = category_id or ordinal via extra.official_ordinal=True)
      - choose_subcategory (value = subcategory_id — must belong to session's category or candidate list)
      - confirm_final (value=True registers via invariants; value=False edits)
      - save_guidance / skip_guidance
      - select_office (value = section_office_id — must be in demo offices & matched when prompt active)
      - human_support / emergency
      - new_topic / start_complaint
      - select_category_official (value = official ordinal 1..19 from canonical 19 categories list)
      - edit_slot (extra={"slot": "<slot_key>"})
      - classify_category_by_ordinal (value = 1..19 official category ordinal)
    """
    extra = extra or {}
    session = load_session_any(conn, session_ref)
    if session is None:
        raise ValueError(f"Conversation session '{session_ref}' not found.")
    prev_state = session["state"]

    # Emergency / human support can be triggered by UI action at ANY time
    if action == "emergency":
        return _log_pair_and_return(conn, session, prev_state, _do_emergency(conn, session, str(extra.get("text") or "UI emergency trigger")))

    if action == "human_support":
        return _log_pair_and_return(conn, session, prev_state, _do_human_support(conn, session, str(extra.get("text") or "User clicked Human Support button")))

    if action in ("new_topic", "start_complaint"):
        _reset_topic(conn, session)
        _log_message(conn, session["id"], "user", "New topic started", input_mode="quick_reply", state_at_time=prev_state)
        out = build_result(
            conn, session,
            "പുതിയ വിഷയത്തിനായി തയ്യാർ. താങ്കളുടെ പ്രശ്നം പറയൂ അല്ലെങ്കിൽ വിഭാഗം തിരഞ്ഞെടുക്കൂ.",
            prev_state=prev_state,
            ui_card={"type": "category_browser", "message_ml": "19 ഔദ്യോഗിക WSS വിഭാഗങ്ങൾ (Official category names kept verbatim)."},
            quick_replies=["വീട്ടിൽ കറന്റില്ല", "തെരുവ് വിളക്ക് കത്തുന്നില്ല", "വോൾട്ടേജ് കുറവ്", "ബിൽ എക്സസ്സ് ആയി വന്നു"],
        )
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action in ("classify_category_by_ordinal", "choose_category"):
        # value may be official ordinal (classify_category_by_ordinal) or category id (choose_category with extra.id_kind='id')
        if action == "classify_category_by_ordinal" or extra.get("id_kind") == "ordinal":
            ordn = int(value)
            row = conn.execute("SELECT id FROM complaint_categories WHERE ordinal=?", (ordn,)).fetchone()
        else:
            row = conn.execute("SELECT id FROM complaint_categories WHERE id=?", (int(value),)).fetchone()
            if row is None and 1 <= int(value) <= 19:
                # If value in 1..19 and session currently has no category and looks like ordinal from quick button
                if extra.get("prefer_ordinal"):
                    row = conn.execute("SELECT id FROM complaint_categories WHERE ordinal=?", (int(value),)).fetchone()
        if row is None:
            raise ValueError("Invalid category selection.")
        _log_message(conn, session["id"], "user", f"[Category selected: {value}]", input_mode="quick_reply", state_at_time=prev_state)
        out = _choose_category_by_id(conn, session, int(row["id"]), context_text="", ai=None)
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action == "choose_subcategory":
        sid = int(value)
        s_row = conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (sid,)).fetchone()
        if not s_row:
            raise ValueError("Invalid subcategory id.")
        s_dict = dict(s_row)
        # Security/flow validation: sub must belong to current category if one is set & user is choosing from its subcategories,
        # unless user explicitly selected a chip belonging to category on session. Category must match session.category_id if session.category_id set & pending choose_subcategory.
        if session.get("category_id") and int(s_dict["category_id"]) != int(session["category_id"]):
            raise ValueError("Selected subcategory does not belong to the active category.")
        cat_db = dict(conn.execute("SELECT * FROM complaint_categories WHERE id=?", (s_dict["category_id"],)).fetchone())
        _log_message(conn, session["id"], "user", s_dict["display_name_en"], input_mode="quick_reply", state_at_time=prev_state)
        out = _bind_category_and_sub(conn, session, cat_db, s_dict, context_text=session.get("slots", {}).get("user_description", ""))
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action == "confirm_final":
        text_msg = "ശരി, രജിസ്റ്റർ ചെയ്യൂ" if value else "വേണ്ട, മാറ്റണം"
        out = process_user_turn(conn, session["id"], text_msg, input_mode="quick_reply", ai=None)
        return out

    if action == "save_guidance":
        _log_message(conn, session["id"], "user", "Guidance കുറിപ്പ് സേവ് ചെയ്യൂ", input_mode="quick_reply", state_at_time=prev_state)
        if session["state"] != "DOCUMENT_GUIDANCE":
            raise InvalidTransition("Can only save guidance record from DOCUMENT_GUIDANCE.")
        out = _do_save_guidance_wrapper(conn, session)
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action == "skip_guidance":
        _log_message(conn, session["id"], "user", "Guidance റെക്കോർഡ് സേവ് വേണ്ട", input_mode="quick_reply", state_at_time=prev_state)
        if session["state"] == "DOCUMENT_GUIDANCE":
            out = _finish_guidance_without_saving(conn, session)
        else:
            _go(conn, session, "CONVERSATION_COMPLETED")
            out = build_result(conn, session, "സംഭാഷണം അവസാനിപ്പിച്ചു.", prev_state=prev_state)
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action == "select_office":
        oid = int(value)
        orow = conn.execute("SELECT id FROM section_offices WHERE id=? AND is_active=1", (oid,)).fetchone()
        if not orow:
            raise ValueError("Invalid section office.")
        _apply_fields(conn, session, {"assigned_office_id": oid, "pending_question": ""})
        _log_message(conn, session["id"], "user", f"[Section office selected: {oid}]", input_mode="quick_reply", state_at_time=prev_state)
        if session["state"] == "INFORMATION_COLLECTION":
            out = _check_registration_readiness(conn, session)
        else:
            out = build_result(conn, session, f"സെക്ഷൻ ഓഫീസ് തിരഞ്ഞെടുത്തു.", prev_state=prev_state)
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    if action == "edit_slot":
        slot_key = str(extra.get("slot") or value or "").strip()
        if slot_key not in SLOT_QUESTIONS_ML and slot_key not in ("location",):
            raise ValueError("Unknown editable slot.")
        _apply_fields(conn, session, {"pending_question": f"slot:{slot_key}", "confirmed_final": 0})
        if session["state"] != "INFORMATION_COLLECTION":
            _go(conn, session, "INFORMATION_COLLECTION")
        _log_message(conn, session["id"], "user", f"Edit {slot_key}", input_mode="quick_reply", state_at_time=prev_state)
        out = build_result(
            conn, session, SLOT_QUESTIONS_ML.get(slot_key, "പുതിയ വിവരം പറയൂ?"),
            prev_state=prev_state,
            quick_replies=SLOT_QUICK_REPLIES.get(slot_key, []),
            ui_card={"type": "slot_question", "slot": slot_key, "label_ml": SLOT_LABELS_ML.get(slot_key, slot_key)},
        )
        return _log_pair_and_return(conn, session, prev_state, out, already_logged_user=True)

    # Default fallback: treat action/value as a quick reply text message
    text_msg = str(extra.get("text") or value or action)
    return process_user_turn(conn, session["id"], text_msg, input_mode="quick_reply", ai=None)


def _log_pair_and_return(conn: sqlite3.Connection, session: dict, prev_state: str, out: dict, *, already_logged_user: bool = False) -> dict:
    if not already_logged_user:
        _log_message(conn, session["id"], "user", "UI action", input_mode="quick_reply", state_at_time=prev_state)
    _log_message(conn, session["id"], "assistant", out["reply_ml"], input_mode="system", state_at_time=out["state"])
    out["previous_state"] = prev_state
    return out
