"""Transactional complaint registration, guidance records, escalations & status history.

Strict guarantees:
- Complaints (Group A) & Public Infrastructure Reports (Group B) and non-immediate
  P1 Hazard Reports (Hazard #11 Excel rule, nobody injured) are stored in `complaints`.
- Emergencies (#10, and #11 when anyone is injured/at risk) go to `escalation_records`
  with immediate safety + human support — never delayed for consumer verification.
- Billing, Group E services/applications, Group F vigilance/misconduct and excluded
  consent/position subtypes NEVER create `complaints` rows. They can create `guidance_records`
  (with official_application_submitted = 0 enforced by DB CHECK constraint).
- Routing is NEVER random: Group A goes to consumer's own section_office_id from DB;
  Group B / hazard reports go to explicitly confirmed matched `assigned_office_id`.
- Status changes are ONLY manual (via authenticated staff/admin users of that office)
  and always recorded in `complaint_status_history`. Never auto-marked Resolved.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any

from .auth import log_audit, require_auth, require_office_access
from .config import STATUSES
from .schema import transaction
from .verification import SIMULATED_LABEL_ML
from .workflow import get_rule_for_subcategory, rule_allows_registration


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400, missing_fields: list[str] | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.missing_fields = missing_fields or []
        self.extra = extra or {}


STANDALONE_REG_NOTE = (
    "ഞങ്ങളുടെ Voice-to-KSEB സ്വതന്ത്ര പ്ലാറ്റ്ഫോമിന്റെ ഡാറ്റാബേസിലാണ് ഈ പരാതി രജിസ്റ്റർ ചെയ്തത് — "
    "KSEB-ന്റെ ഔദ്യോഗിക വെബ്സൈറ്റിലോ ഔദ്യോഗിക റെക്കോർഡിലോ നേരിട്ട് അല്ല. ഔദ്യോഗിക KSEB പരാതി നമ്പരോ പ്രസ്താവനയോ അല്ല."
)


def safety_message_ml() -> str:
    return (
        "ആദ്യം സുരക്ഷ പ്രധാനം. ഒരിക്കലും തൊട്ടുമാറ്റരുതോ മരം, വടി, ലോഹപ്പലാനോ കൊണ്ട് തൊടരുതോ! "
        "വയറിൽ പുകയുടെ അല്ലെങ്കിൽ ഘട്ടത്തിന്റെ അപകടം ഉണ്ടെങ്കിൽ ഓടിവീണ് പോകരുത് — സ്ഥലത്ത് നിന്ന് കുറഞ്ഞത് എട്ട് മീറ്റർ (8 മീറ്റർ) അല്ലെങ്കിൽ അതിൽ കൂടുതൽ അകലെ നിൽക്കുക, മറ്റുള്ളവരേയും അകറ്റുക. "
        "സ്വന്തം മെയിൻ സ്വിച്ച് ഓഫാക്കുന്നത് പരിക്കേൽക്കാത്ത സുരക്ഷിതമായ അകലിൽ നിന്നാണെങ്കിൽ മാത്രം ചെയ്യുക. "
        "ഉടൻ കെ എസ് ഇ ബി ന്റെ വൈദ്യുതി അപകട സഹായ നമ്പറായ 9496010101 വിളിക്കുക. വലിയ അപകടമോ അഗ്നിശമന സഹായമോ വേണമെങ്കിൽ 112 വിളിക്കുക. "
        "കെ എസ് ഇ ബി യിലെ ഔദ്യോഗിക ഹെൽപ്പ് ലൈൻ 1912 ഉം ഉണ്ട്."
    )


def _doc_items_from_list(raw_items: list[Any]) -> list[dict]:
    out = []
    for it in raw_items or []:
        if isinstance(it, str):
            out.append({"name": it, "name_ml": it, "why_ml": "ഔദ്യോഗിക ഫോമിൽ ആവശ്യപ്പെട്ടതിനാൽ.", "how_ml": "ബന്ധപ്പെട്ട ഓഫീസിൽ ചോദിക്കുക.", "where_ml": "സെക്ഷൻ ഓഫീസ് / WSS"})
        else:
            out.append({
                "name": it.get("name") or it.get("name_ml") or "Document",
                "name_ml": it.get("name_ml") or it.get("name") or "",
                "purpose_ml": it.get("purpose_ml") or "",
                "why_ml": it.get("why_ml") or it.get("purpose_ml") or "",
                "how_ml": it.get("how_ml") or "",
                "where_ml": it.get("where_ml") or "സെക്ഷൻ ഓഫീസ് / WSS",
            })
    return out


def _active_duplicate_query(
    conn: sqlite3.Connection,
    *,
    kind: str,
    category_id: int,
    subcategory_id: int | None,
    consumer_id: int | None,
    location_text: str,
) -> sqlite3.Row | None:
    base = """
        SELECT c.*, s.name AS office_name, cat.display_name_ml AS category_ml, cat.name AS category_name
        FROM complaints c
        JOIN section_offices s ON s.id = c.section_office_id
        JOIN complaint_categories cat ON cat.id = c.category_id
        WHERE c.category_id = ?
          AND c.status IN ('Registered', 'Under Review', 'In Progress')
          AND c.created_at >= strftime('%Y-%m-%dT%H:%M:%fZ', 'now', '-1 day')
    """
    if kind == "consumer_complaint" and consumer_id is not None:
        row = conn.execute(
            base + " AND c.consumer_id = ? ORDER BY c.id DESC LIMIT 1",
            (category_id, consumer_id),
        ).fetchone()
        return row
    # Public reports / hazard reports: match same normalized location + subcategory
    loc_clean = re.sub(r"\s+", " ", (location_text or "").strip().lower())
    if not loc_clean:
        return None
    rows = conn.execute(base + " ORDER BY c.id DESC LIMIT 50", (category_id,)).fetchall()
    for r in rows:
        r_loc = re.sub(r"\s+", " ", (r["location_text"] or "").strip().lower())
        same_sub = (subcategory_id is None and r["subcategory_id"] is None) or (subcategory_id is not None and r["subcategory_id"] == subcategory_id)
        if r_loc and (r_loc == loc_clean or (len(loc_clean) >= 10 and (loc_clean in r_loc or r_loc in loc_clean))) and same_sub:
            return r
    return None


def register_from_session(conn: sqlite3.Connection, session: dict, *, actor_label: str = "voice_assistant") -> dict:
    """Validate & insert complaint into `complaints` inside ONE transaction with history & audit.

    Returns dict with complaint row + flags. Raises ServiceError on validation/duplicate failure
    (transaction rolls back so nothing is ever partially persisted).
    """
    if not session.get("category_id") or not session.get("subcategory_id"):
        raise ServiceError("Category and subcategory must be classified before registration.", 400, missing_fields=["category_id", "subcategory_id"])

    # Confirm category & subcategory match in DB (prevent cross-category FK mismatch)
    sub = conn.execute(
        "SELECT s.*, c.name AS cat_name, c.ordinal AS cat_ordinal, c.handler_type AS cat_handler, c.display_name_ml AS cat_name_ml "
        "FROM complaint_subcategories s JOIN complaint_categories c ON c.id = s.category_id WHERE s.id = ?",
        (session["subcategory_id"],),
    ).fetchone()
    if not sub or sub["category_id"] != session["category_id"]:
        raise ServiceError("Subcategory does not belong to the selected category.", 400)

    rule = get_rule_for_subcategory(conn, int(session["subcategory_id"]))
    if not rule_allows_registration(conn, session, rule):
        raise ServiceError(
            "This workflow type is not eligible for complaint registration here. Only Group A consumer faults, Group B public infrastructure reports and non-immediate hazard reports are registered.",
            422,
            extra={"guidance_only": True, "handler_type": rule["handler_type"] if rule else None},
        )

    # Determine kind & routing from rule flags (never trust arbitrary handler labels)
    slots = dict(session.get("slots") or {})
    missing: list[str] = []

    if rule["direct_registration_allowed"] and rule["handler_type"] == "direct":
        handler = "direct"
        kind = "consumer_complaint"
        if rule["consumer_number_required"]:
            if not session.get("is_verified") or not session.get("caller_confirmed_connection"):
                missing.append("consumer_verification")
            if not session.get("consumer_id"):
                missing.append("consumer_number")
        cid = session.get("consumer_id")
        consumer_row = conn.execute("SELECT * FROM consumers WHERE id=?", (cid,)).fetchone() if cid else None
        if not consumer_row:
            missing.append("consumer_number")
        else:
            # Verify stored consumer number format 13 digits
            if not re.fullmatch(r"\d{13}", consumer_row["consumer_number"]):
                missing.append("consumer_number")
        office_id = int(consumer_row["section_office_id"]) if consumer_row else None
        consumer_number = consumer_row["consumer_number"] if consumer_row else ""
        location_text = str(slots.get("location") or (consumer_row["registered_address"] if consumer_row else "")).strip()
    elif rule["allow_public_report"] and rule["handler_type"] == "public_report":
        handler = "public_report"
        kind = "public_infrastructure_report"
        consumer_row = None
        consumer_number = ""
        office_id = session.get("assigned_office_id")
        location_text = str(slots.get("location") or "").strip()
        if not location_text:
            missing.append("location")
    else:
        # #11 non-immediate hazard report (nobody injured per Excel)
        handler = "hazard_report"
        kind = "hazard_report"
        consumer_row = None
        consumer_number = str(slots.get("consumer_number") or "")
        office_id = session.get("assigned_office_id")
        location_text = str(slots.get("location") or "").strip()
        if not location_text:
            missing.append("location")

    # Required slots from configurable rule
    for s in rule.get("required_slots") or []:
        if not str(slots.get(s) or "").strip():
            missing.append(s)

    # Contact number optional — do NOT force unless provided? Prompt: required fields per rules; required slots are in rule.
    if missing:
        raise ServiceError("Mandatory information is missing before registration.", 400, missing_fields=sorted(set(missing)))

    # Assigned office must exist & be active
    off_row = conn.execute("SELECT * FROM section_offices WHERE id=? AND is_active=1", (office_id,)).fetchone()
    if not off_row:
        raise ServiceError("Destination section office is invalid.", 400, missing_fields=["section_office_id"])

    # Final confirmation check for COMPLAINT_REGISTRATION (payload or session)
    if not session.get("confirmed_final"):
        raise ServiceError("Consumer final confirmation has not been recorded yet.", 400, missing_fields=["final_confirmation"])

    documents = _doc_items_from_list(rule.get("doc_guidance") or [])
    # Only store required=false for meter later-docs note (Excel Group A docs required = No at registration)
    for d in documents:
        d["is_required"] = 0 if handler == "direct" else 1
    # Include doc items text for compact listing
    doc_summary_text = " | ".join(d["name"] for d in documents) if documents else "Documents not required at registration (per Master Mapping)"

    callback = str(slots.get("callback_number") or "").strip()
    landmark = str(slots.get("landmark") or "").strip()
    description = str(slots.get("user_description") or session.get("description") or slots.get("symptom_details") or sub["rule_note"] or "").strip()
    if not description:
        description = sub["display_name_en"]

    idempotency_key = str(session.get("idempotency_key") or "").strip() or None
    if not idempotency_key and session.get("session_key"):
        # Bind one registration per session naturally to avoid repeated submissions from the same session
        idempotency_key = f"session-{session['id']}"

    # Pre-check idempotency BEFORE duplicate-window check
    if idempotency_key:
        already = conn.execute("SELECT id FROM complaints WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        if already:
            return {"complaint": get_complaint_full(conn, already["id"]), "created": False, "idempotent_replay": True}

    priority_rank = int(rule["priority_rank"] or 3)
    priority_label = rule["priority_label"] or "P3 - Standard priority (prototype label)"
    if kind == "hazard_report":
        priority_rank, priority_label = 1, "P1 - Priority hazard flag (prototype label — priority basis in Master Mapping PROPOSED)"

    verification_mode = "simulated_db_verification" if (handler == "direct" and session.get("is_verified")) else "not_required_public_report"
    simulated_flag = 1

    # Execute inside single atomic transaction
    committed_id = None
    inserted_new = False
    with transaction(conn) as c:
        if idempotency_key:
            ex = c.execute("SELECT id FROM complaints WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if ex:
                committed_id = int(ex["id"])
        if committed_id is None:
            dup = _active_duplicate_query(
                c, kind=kind, category_id=int(session["category_id"]), subcategory_id=int(session["subcategory_id"]),
                consumer_id=(consumer_row["id"] if consumer_row else None), location_text=location_text,
            )
            if dup:
                raise ServiceError(
                    "A similar open complaint for this consumer/location already exists in our standalone database.",
                    409,
                    extra={
                        "duplicate_found": True,
                        "existing_reference_number": dup["reference_number"],
                        "existing_status": dup["status"],
                        "existing_office_name": dup["office_name"],
                    },
                )
            tmp_ref = f"TMP-{int(time.time() * 1000000)}"
            ins_cols = [
                "reference_number", "kind", "category_id", "subcategory_id", "subcategory_text",
                "consumer_id", "consumer_number", "reporter_name", "contact_number", "location_text", "landmark",
                "description", "slots_json", "documents_note", "priority_rank", "priority_label", "priority_is_proposed",
                "status", "section_office_id", "session_id", "verification_mode", "simulated_verification",
                "is_official_kseb_ticket", "idempotency_key",
            ]
            ins_vals = [
                tmp_ref, kind, int(session["category_id"]), int(session["subcategory_id"]),
                sub["display_name_en"], consumer_row["id"] if consumer_row else None,
                consumer_number, (consumer_row["name_ml"] or consumer_row["name"]) if consumer_row else "",
                callback, location_text, landmark, description,
                json.dumps(slots, ensure_ascii=False), doc_summary_text,
                priority_rank, priority_label, 1,
                "Registered", int(office_id), session.get("id"), verification_mode, simulated_flag,
                0, idempotency_key,
            ]
            assert len(ins_cols) == len(ins_vals), f"Column/value count mismatch {len(ins_cols)} vs {len(ins_vals)}"
            ph = ", ".join("?" for _ in ins_cols)
            cur = c.execute(
                f"INSERT INTO complaints ({', '.join(ins_cols)}) VALUES ({ph})",
                tuple(ins_vals),
            )
            cid_new = int(cur.lastrowid)
            ref = f"VK-{int(sub['cat_ordinal']):02d}-{cid_new:05d}"
            c.execute("UPDATE complaints SET reference_number=? WHERE id=?", (ref, cid_new))
            c.execute(
                "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, changed_by, remarks) VALUES (?, NULL, 'Registered', ?, ?)",
                (cid_new, actor_label, f"Initial registration in standalone Voice-to-KSEB DB ({kind}). {STANDALONE_REG_NOTE}"),
            )
            for d in documents:
                c.execute(
                    """
                    INSERT OR IGNORE INTO complaint_documents
                    (complaint_id, document_name, purpose, why_needed, how_to_obtain, where_to_submit, status, is_required, source_url, notes)
                    VALUES (?, ?, ?, ?, ?, ?, 'Guidance listed', ?, ?, ?)
                    """,
                    (
                        cid_new, d["name"], d.get("purpose_ml", ""), d.get("why_ml", ""),
                        d.get("how_ml", ""), d.get("where_ml", ""), int(d.get("is_required", 0)),
                        rule["source_reference"], d.get("name_ml", ""),
                    ),
                )
            log_audit(
                c, "complaint_registered_standalone",
                actor={"username": actor_label, "role": "system", "section_office_id": None},
                entity_type="complaint", entity_id=cid_new,
                details={"reference_number": ref, "office_id": int(office_id), "kind": kind},
            )
            committed_id = cid_new
            inserted_new = True

    return {"complaint": get_complaint_full(conn, committed_id), "created": inserted_new, "idempotent_replay": not inserted_new}


def get_complaint_full(conn: sqlite3.Connection, complaint_id: int) -> dict:
    r = conn.execute(
        """
        SELECT c.*, s.name AS office_name, s.code AS office_code, s.is_fictional AS office_is_fictional,
               cat.name AS category_name, cat.ordinal AS category_ordinal, cat.display_name_ml AS category_name_ml,
               cat.handler_type AS category_handler_type,
               sub.name_en AS subcategory_name_en, sub.display_name_en AS subcategory_display_en, sub.name_ml AS subcategory_name_ml
        FROM complaints c
        JOIN section_offices s ON s.id = c.section_office_id
        JOIN complaint_categories cat ON cat.id = c.category_id
        LEFT JOIN complaint_subcategories sub ON sub.id = c.subcategory_id
        WHERE c.id = ?
        """,
        (complaint_id,),
    ).fetchone()
    if not r:
        raise ServiceError("Complaint not found.", 404)
    d = dict(r)
    d["slots"] = json.loads(d.pop("slots_json") or "{}")
    d["is_official_kseb_ticket"] = False
    d["standalone_notice_ml"] = STANDALONE_REG_NOTE
    hist = [dict(h) for h in conn.execute("SELECT * FROM complaint_status_history WHERE complaint_id=? ORDER BY id", (complaint_id,)).fetchall()]
    docs = [dict(x) for x in conn.execute("SELECT * FROM complaint_documents WHERE complaint_id=? ORDER BY id", (complaint_id,)).fetchall()]
    d["history"] = hist
    d["documents"] = docs
    if d["consumer_id"]:
        c = conn.execute("SELECT id, consumer_number, name, name_ml, registered_address, district, connection_type, section_office_id, is_synthetic FROM consumers WHERE id=?", (d["consumer_id"],)).fetchone()
        d["consumer"] = dict(c) if c else None
    else:
        d["consumer"] = None
    return d


def save_guidance_record(conn: sqlite3.Connection, session: dict, bundle: dict, *, subcategory_text: str = "", notes: str = "") -> dict:
    """Persist an informational guidance record — NEVER an official KSEB application or complaint."""
    with transaction(conn) as c:
        sub_cat_id = session.get("subcategory_id")
        sub_clean_text = subcategory_text
        if not sub_clean_text and sub_cat_id:
            r_sub = c.execute("SELECT display_name_en, is_placeholder FROM complaint_subcategories WHERE id=?", (sub_cat_id,)).fetchone()
            if r_sub:
                sub_clean_text = "Caller topic (no separate WSS subcategory)" if r_sub["is_placeholder"] else r_sub["display_name_en"]
        # Never overwrite verified flags with unverified fee text
        fee_ver = 1 if bundle.get("fee_is_verified") else 0
        fee_txt = bundle.get("fee_text") or "ബന്ധപ്പെട്ട KSEB സെക്ഷൻ ഓഫീസിൽ ഉറപ്പാക്കുക"
        cur = c.execute(
            """
            INSERT INTO guidance_records
            (reference_number, category_id, subcategory_id, subcategory_text, consumer_id, consumer_number,
             requested_topic, slots_json, documents_explained_json, official_channel_summary,
             procedure_summary_ml, fee_text, fee_is_verified, source_url, last_verified_date,
             official_application_submitted, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                f"TMP-GD-{int(time.time()*1000000)}", int(session["category_id"]), sub_cat_id, sub_clean_text,
                session.get("consumer_id"), str(session.get("slots", {}).get("consumer_number") or ""),
                bundle.get("service_name_ml") or bundle.get("service_name") or "",
                json.dumps(session.get("slots") or {}, ensure_ascii=False),
                json.dumps(bundle.get("documents") or [], ensure_ascii=False),
                bundle.get("official_channel_summary", ""),
                bundle.get("procedure_summary_ml", ""),
                fee_txt, fee_ver, bundle.get("source_url", ""), bundle.get("last_verified_date", ""),
                notes or "Informational guidance record only. No official application or complaint was submitted to KSEB.",
            ),
        )
        gid = int(cur.lastrowid)
        cat_ord_row = c.execute("SELECT ordinal FROM complaint_categories WHERE id=?", (int(session["category_id"]),)).fetchone()
        gref = f"GD-{int(cat_ord_row['ordinal']):02d}-{gid:05d}"
        c.execute("UPDATE guidance_records SET reference_number=? WHERE id=?", (gref, gid))
        log_audit(
            c, "guidance_record_saved", actor={"username": "voice_assistant", "role": "system"},
            entity_type="guidance_record", entity_id=gid,
            details={"reference_number": gref, "official_application_submitted": False},
        )
    row = c.execute("SELECT * FROM guidance_records WHERE reference_number=?", (gref,)).fetchone()
    out = dict(row)
    out["documents_explained"] = json.loads(out.pop("documents_explained_json") or "[]")
    out["slots"] = json.loads(out.pop("slots_json") or "{}")
    out["kind"] = "guidance_record"
    return out


def log_escalation(conn: sqlite3.Connection, session: dict | None, *, reason: str, location_text: str = "", callback_number: str = "", notes: str = "", severity: str = "Emergency") -> dict:
    """Log emergency / human support escalation WITHOUT consumer verification delay."""
    slots = (session or {}).get("slots") or {}
    loc = (location_text or str(slots.get("location") or "")).strip()
    cb = (callback_number or str(slots.get("callback_number") or "")).strip()
    cnum = str(slots.get("consumer_number") or "").strip()
    if severity not in ("Emergency", "Human Support"):
        severity = "Human Support"
    safety_txt = safety_message_ml() if severity == "Emergency" else "Human support request (non-emergency). Official KSEB Customer Care 1912 (Kerala toll-free), outside Kerala 0471-2555544, IVR/WhatsApp 9496001912."
    nums_txt = "9496010101, 112" if severity == "Emergency" else "1912, 0471-2555544, 9496001912"
    route_txt = ("Emergency hand-off — caller must immediately dial KSEB electrical emergency 9496010101 / 112 and human support 1912. Prototype cannot place or warm-transfer phone calls."
                 if severity == "Emergency" else "Human support hand-off — direct caller to official KSEB 1912 / 9496001912 / section office. Prototype does not auto-dial phone numbers.")
    with transaction(conn) as c:
        cur = c.execute(
            """
            INSERT INTO escalation_records
            (reference_number, reason, category_id, complaint_id, session_id, consumer_number,
             location_text, callback_number, severity, safety_instructions_given, official_emergency_numbers,
             routing_note, notes)
            VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"TMP-ESC-{int(time.time()*1000000)}", reason[:300],
                (session or {}).get("category_id"), (session or {}).get("id"),
                cnum, loc, cb, severity, safety_txt, nums_txt, route_txt, notes[:600],
            ),
        )
        eid = int(cur.lastrowid)
        eref = f"ESC-{eid:05d}"
        c.execute("UPDATE escalation_records SET reference_number=? WHERE id=?", (eref, eid))
        log_audit(c, "emergency_escalation_logged", entity_type="escalation_record", entity_id=eid, details={"reference_number": eref})
    row = c.execute("SELECT * FROM escalation_records WHERE reference_number=?", (eref,)).fetchone()
    return dict(row)


def update_complaint_status(conn: sqlite3.Connection, complaint_id: int, new_status: str, remarks: str, user: dict) -> dict:
    require_auth(user)
    if new_status not in STATUSES:
        raise ServiceError(f"Invalid status. Allowed statuses: {', '.join(STATUSES)}", 400)
    with transaction(conn) as c:
        row = c.execute("SELECT id, status, section_office_id FROM complaints WHERE id=?", (int(complaint_id),)).fetchone()
        if not row:
            raise ServiceError("Complaint not found.", 404)
        require_office_access(c, user, row["section_office_id"], "update complaint status")
        old_status = row["status"]
        if STATUSES.index(new_status) < STATUSES.index(old_status):
            raise ServiceError(f"Status cannot move backwards from '{old_status}' to '{new_status}'. Forward transitions only.", 409)
        if old_status == new_status:
            # Still allow recording remarks only if non-empty; avoid noisy duplicate history on no-op without remarks
            if not (remarks or "").strip():
                return get_complaint_full(conn, int(complaint_id))
        c.execute("UPDATE complaints SET status=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id=?", (new_status, int(complaint_id)))
        c.execute(
            "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, changed_by, remarks) VALUES (?, ?, ?, ?, ?)",
            (int(complaint_id), old_status, new_status, user["username"], str(remarks or "").strip()[:1000]),
        )
        log_audit(
            c, "complaint_status_updated", actor=user, entity_type="complaint", entity_id=int(complaint_id),
            details={"old_status": old_status, "new_status": new_status, "remarks": str(remarks or "").strip()[:300]},
        )
    return get_complaint_full(conn, int(complaint_id))
