"""Backend conversation state machine — strict, backend-validated transitions.

States (Master Development Prompt section 14):
GREETING, ISSUE_IDENTIFICATION, CLASSIFICATION, FOLLOW_UP, CONSUMER_ID_COLLECTION,
CONSUMER_VERIFICATION, INFORMATION_COLLECTION, DOCUMENT_GUIDANCE, FINAL_CONFIRMATION,
COMPLAINT_REGISTRATION, REGISTRATION_SUCCESS, HUMAN_ESCALATION, CONVERSATION_COMPLETED.

Hard invariants enforced HERE (cannot be bypassed by LLM or client payload):
1. Only allowed state transitions in ALLOWED_TRANSITIONS are accepted.
2. Entering FINAL_CONFIRMATION or COMPLAINT_REGISTRATION requires:
   - registration eligibility (direct registration or public/hazard report enabled in rules — never billing/Group E/F/excluded subtypes)
   - consumer verification (`is_verified` + consumer row + `caller_confirmed_connection`) when rule says consumer_number_required
   - all `required_slots` from workflow rule present & non-empty in `slots`
   - routing office determined for consumer or public report
3. Entering COMPLAINT_REGISTRATION requires `confirmed_final` already True (explicit user confirmation at FINAL_CONFIRMATION).
4. Entering REGISTRATION_SUCCESS requires `result_ref` pointing to an ACTUAL row committed in `complaints` or `guidance_records`.
5. LLM never invokes state transitions directly.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any


class InvalidTransition(Exception):
    pass


STATES = (
    "GREETING", "ISSUE_IDENTIFICATION", "CLASSIFICATION", "FOLLOW_UP",
    "CONSUMER_ID_COLLECTION", "CONSUMER_VERIFICATION", "INFORMATION_COLLECTION",
    "DOCUMENT_GUIDANCE", "FINAL_CONFIRMATION", "COMPLAINT_REGISTRATION",
    "REGISTRATION_SUCCESS", "HUMAN_ESCALATION", "CONVERSATION_COMPLETED",
)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "GREETING": {"ISSUE_IDENTIFICATION", "HUMAN_ESCALATION"},
    "ISSUE_IDENTIFICATION": {"CLASSIFICATION", "FOLLOW_UP", "CONSUMER_ID_COLLECTION", "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION"},
    "CLASSIFICATION": {
        "FOLLOW_UP", "CONSUMER_ID_COLLECTION", "INFORMATION_COLLECTION", "DOCUMENT_GUIDANCE",
        "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION", "CLASSIFICATION",
    },
    "FOLLOW_UP": {
        "CLASSIFICATION", "FOLLOW_UP", "CONSUMER_ID_COLLECTION", "INFORMATION_COLLECTION",
        "DOCUMENT_GUIDANCE", "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION", "FINAL_CONFIRMATION",
    },
    "CONSUMER_ID_COLLECTION": {
        "CONSUMER_VERIFICATION", "CONSUMER_ID_COLLECTION", "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION",
    },
    "CONSUMER_VERIFICATION": {
        "CONSUMER_ID_COLLECTION", "INFORMATION_COLLECTION", "FOLLOW_UP", "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION",
    },
    "INFORMATION_COLLECTION": {
        "INFORMATION_COLLECTION", "FOLLOW_UP", "DOCUMENT_GUIDANCE", "FINAL_CONFIRMATION",
        "CONSUMER_ID_COLLECTION", "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION",
    },
    "DOCUMENT_GUIDANCE": {
        "DOCUMENT_GUIDANCE", "FINAL_CONFIRMATION", "INFORMATION_COLLECTION", "CONVERSATION_COMPLETED",
        "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION",
    },
    "FINAL_CONFIRMATION": {
        "COMPLAINT_REGISTRATION", "INFORMATION_COLLECTION", "FOLLOW_UP", "CONSUMER_ID_COLLECTION",
        "HUMAN_ESCALATION", "ISSUE_IDENTIFICATION", "DOCUMENT_GUIDANCE", "FINAL_CONFIRMATION",
    },
    "COMPLAINT_REGISTRATION": {"REGISTRATION_SUCCESS", "FINAL_CONFIRMATION", "CONVERSATION_COMPLETED", "HUMAN_ESCALATION"},
    "REGISTRATION_SUCCESS": {"CONVERSATION_COMPLETED", "ISSUE_IDENTIFICATION", "REGISTRATION_SUCCESS", "HUMAN_ESCALATION"},
    "HUMAN_ESCALATION": {"CONVERSATION_COMPLETED", "ISSUE_IDENTIFICATION", "HUMAN_ESCALATION"},
    "CONVERSATION_COMPLETED": {"ISSUE_IDENTIFICATION", "CONVERSATION_COMPLETED", "HUMAN_ESCALATION"},
}


def get_rule_for_subcategory(conn: sqlite3.Connection, subcategory_id: int) -> dict | None:
    r = conn.execute(
        "SELECT * FROM complaint_workflow_rules WHERE subcategory_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
        (subcategory_id,),
    ).fetchone()
    if not r:
        return None
    d = dict(r)
    d["required_slots"] = json.loads(d["required_slots_json"] or "[]")
    d["optional_slots"] = json.loads(d["optional_slots_json"] or "[]")
    d["doc_guidance"] = json.loads(d["doc_guidance_json"] or "[]")
    return d


def session_cat_ordinal(conn: sqlite3.Connection, session: dict) -> int | None:
    sub_id = session.get("subcategory_id")
    if sub_id:
        r = conn.execute(
            "SELECT c.ordinal FROM complaint_subcategories s JOIN complaint_categories c ON c.id=s.category_id WHERE s.id=?",
            (sub_id,),
        ).fetchone()
        if r:
            return int(r[0])
    if session.get("category_id"):
        r = conn.execute("SELECT ordinal FROM complaint_categories WHERE id=?", (session["category_id"],)).fetchone()
        if r:
            return int(r[0])
    return None


def rule_allows_registration(conn: sqlite3.Connection, session: dict, rule: dict | None) -> bool:
    if rule is None:
        return False
    # #10 ACCIDENT/EMERGENCY can NEVER create a `complaints` ticket — always emergency escalation.
    if session_cat_ordinal(conn, session) == 10:
        return False
    handler = rule["handler_type"]
    if handler in ("direct", "public_report") and (rule["direct_registration_allowed"] or rule["allow_public_report"]):
        return True
    # Category #11 HAZARD/ACCIDENT RELATED (placeholder sub): when caller explicitly confirms nobody injured / at risk -> hazard_report
    if session_cat_ordinal(conn, session) == 11 and (session.get("slots") or {}).get("hazard_non_immediate"):
        return True
    return False


def validate_transition(
    conn: sqlite3.Connection,
    session: dict,
    target_state: str,
    *,
    result_ref: str | None = None,
    kind: str | None = None,
) -> None:
    cur = session["state"]
    if cur not in ALLOWED_TRANSITIONS:
        raise InvalidTransition(f"Unknown current state: {cur}")
    if target_state not in STATES:
        raise InvalidTransition(f"Unknown target state: {target_state}")
    if target_state not in ALLOWED_TRANSITIONS[cur]:
        raise InvalidTransition(f"Disallowed transition: {cur} -> {target_state}")

    slots = session.get("slots") or {}

    # Mandatory slot / verification invariants for FINAL_CONFIRMATION and COMPLAINT_REGISTRATION
    if target_state in ("FINAL_CONFIRMATION", "COMPLAINT_REGISTRATION"):
        rule = get_rule_for_subcategory(conn, session["subcategory_id"]) if session.get("subcategory_id") else None
        if not rule_allows_registration(conn, session, rule):
            raise InvalidTransition("This workflow rule does NOT permit complaint registration (guidance/human hand-off only).")
        if rule["consumer_number_required"]:
            if not session.get("is_verified") or not session.get("consumer_id") or not session.get("caller_confirmed_connection"):
                raise InvalidTransition("Consumer number verification and connection confirmation are required before confirmation/registration.")
        missing = [s for s in (rule["required_slots"] or []) if not str(slots.get(s) or "").strip()]
        if not rule["direct_registration_allowed"] and not rule["allow_public_report"] and session_cat_ordinal(conn, session) == 11 and not str(slots.get("location") or "").strip():
            missing.append("location")
        if missing:
            raise InvalidTransition(f"Required slots missing before confirmation/registration: {missing}")
        # Routing office must be known (consumer's office OR explicit/matched public report office)
        if not session.get("assigned_office_id"):
            raise InvalidTransition("Destination section_office_id is not yet determined — cannot confirm registration with random routing.")

    if target_state == "COMPLAINT_REGISTRATION":
        if not session.get("confirmed_final"):
            raise InvalidTransition("Final consumer confirmation is mandatory before COMPLAINT_REGISTRATION.")

    if target_state == "REGISTRATION_SUCCESS":
        ref = result_ref or session.get("result_ref") or ""
        if not ref:
            raise InvalidTransition("REGISTRATION_SUCCESS is forbidden without a committed DB reference number.")
        exists = conn.execute("SELECT 1 FROM complaints WHERE reference_number=?", (ref,)).fetchone()
        if not exists:
            exists = conn.execute("SELECT 1 FROM guidance_records WHERE reference_number=?", (ref,)).fetchone()
        if not exists:
            raise InvalidTransition(f"REGISTRATION_SUCCESS forbidden — reference {ref} is not committed in database.")


def persist_state(conn: sqlite3.Connection, session_id: int, fields: dict[str, Any]) -> None:
    if not fields:
        return
    cols, vals = [], []
    for k, v in fields.items():
        if k in ("slots", "doc_guidance"):
            continue
        cols.append(f"{k}=?")
        vals.append(v)
    if "slots" in fields and fields["slots"] is not None:
        cols.append("slots_json=?")
        vals.append(json.dumps(fields["slots"], ensure_ascii=False))
    cols.append("updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')")
    vals.append(session_id)
    conn.execute(f"UPDATE conversation_sessions SET {', '.join(cols)} WHERE id=?", vals)


def set_state(
    conn: sqlite3.Connection,
    session: dict,
    target_state: str,
    *,
    extra_fields: dict[str, Any] | None = None,
    result_ref: str | None = None,
) -> str:
    """Validate transition & invariants and persist session row atomically, returning new state."""
    merged = dict(session)
    merged["slots"] = dict(session.get("slots") or {})
    if extra_fields:
        for k, v in extra_fields.items():
            if k == "slots":
                merged["slots"].update(v or {})
            else:
                merged[k] = v
    if result_ref:
        merged["result_ref"] = result_ref

    # Allow COMPLAINT_REGISTRATION transient state during engine's registration execution:
    # To make validation strict, set confirmed_final BEFORE entering COMPLAINT_REGISTRATION and
    # transition FINAL_CONFIRMATION -> COMPLAINT_REGISTRATION explicitly via set_state.
    validate_transition(conn, merged, target_state, result_ref=result_ref)
    fields = dict(extra_fields or {})
    fields["state"] = target_state
    if result_ref is not None:
        fields["result_ref"] = result_ref
    persist_state(conn, session["id"], fields)
    # Keep in-memory dict synced so subsequent hops in same turn validate against current state
    session.update({k: v for k, v in fields.items() if k != "slots"})
    if "slots" in fields:
        session["slots"] = merged["slots"]
    return target_state
