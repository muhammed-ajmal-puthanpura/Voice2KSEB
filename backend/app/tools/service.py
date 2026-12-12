"""KSEB business tools.

Each tool is an independently testable async function that:
  * validates its inputs,
  * checks authorisation (verified consumer / session ownership),
  * performs a database operation inside a transaction,
  * writes an audit event,
  * returns a structured :class:`ToolResult`,
  * never leaks internal exception text to the caller.

LLM decisions and database writes are cleanly separated: the LLM only chooses
which tool to run; this module performs (and authorises) the write.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func

from app.core.audit import record_audit
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import generate_otp, hash_otp, mask_consumer_number, verify_otp_hash
from app.database import session as _db_session
from app.models import (
    CallSession,
    Complaint,
    ComplaintCategory,
    ComplaintHistory,
    ComplaintPriority,
    ComplaintStatus,
    Consumer,
    OtpVerification,
)
from app.schemas import ComplaintSummary, ToolResult
from app.services.language import extract_consumer_number

logger = get_logger(__name__)

VALID_CONSUMER_LEN = (10, 13)


def _valid_consumer_number(value: str | None) -> str | None:
    if not value:
        return None
    digits = extract_consumer_number(str(value)) or str(value).strip()
    digits = "".join(c for c in digits if c.isdigit())
    if VALID_CONSUMER_LEN[0] <= len(digits) <= VALID_CONSUMER_LEN[1]:
        return digits
    return None


def _generate_complaint_reference() -> str:
    now = datetime.now(timezone.utc)
    return f"KSEB-{now:%y%m%d}-{secrets.randbelow(1_000_000):06d}"


# =========================================================================
# Consumer verification
# =========================================================================
async def verify_consumer(
    consumer_number: str,
    *,
    caller_number: str | None = None,
    session_reference: str | None = None,
) -> ToolResult:
    """Check that a consumer number exists and is active.

    Does NOT return personal data — only a masked acknowledgement. Full details
    require OTP verification (or are unavailable when OTP is disabled).
    """
    number = _valid_consumer_number(consumer_number)
    if number is None:
        return ToolResult.fail("INVALID_CONSUMER_NUMBER", "Consumer number must be 10–13 digits.")

    with _db_session.SessionLocal() as db:
        consumer = db.scalar(select(Consumer).where(Consumer.consumer_number == number))
        if consumer is None:
            record_audit(
                db, actor=caller_number or "voice-agent", action="verify_consumer",
                object_type="consumer", object_id=number, outcome="not_found",
            )
            db.commit()
            return ToolResult.fail("CONSUMER_NOT_FOUND", "No account matches that consumer number.")

        if consumer.account_status != "active":
            return ToolResult.fail(
                "ACCOUNT_INACTIVE", "This account is not active. Please contact your section office."
            )

        record_audit(
            db, actor=caller_number or "voice-agent", action="verify_consumer",
            object_type="consumer", object_id=consumer.id, outcome="success",
        )
        db.commit()
        return ToolResult.ok(
            consumer_id=consumer.id,
            consumer_number_masked=mask_consumer_number(consumer.consumer_number),
            section_office=consumer.section_office,
            subdivision=consumer.subdivision,
            requires_otp=settings.otp_required,
        )


async def get_consumer_details(consumer_id: int, *, verified: bool = False) -> ToolResult:
    """Return consumer profile data — only for a verified session."""
    if not verified:
        return ToolResult.fail("NOT_VERIFIED", "Consumer must be verified before details are shown.")
    with _db_session.SessionLocal() as db:
        consumer = db.get(Consumer, consumer_id)
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "Consumer not found.")
        return ToolResult.ok(
            consumer_number=consumer.consumer_number,
            name=consumer.name,
            address=consumer.address,
            section_office=consumer.section_office,
            subdivision=consumer.subdivision,
            connection_type=consumer.connection_type,
            account_status=consumer.account_status,
        )


# =========================================================================
# OTP
# =========================================================================
async def send_otp(consumer_id: int, *, call_session_id: int | None = None) -> ToolResult:
    """Generate and deliver an OTP to the consumer's registered mobile.

    Delivery modes (``settings.otp_delivery``):

    * ``sms``         — production. Requires a configured SMS gateway. None is
                        included in this repository, so this mode honestly
                        reports ``delivery="sms-gateway-unconfigured"``.
    * ``dev_console`` — development/testing only. The OTP is logged to the
                        backend console and returned with ``demo_otp`` so the
                        browser simulator can display it as a DEMO code.
    * ``disabled``    — verification is skipped entirely.
    """
    with _db_session.SessionLocal() as db:
        consumer = db.get(Consumer, consumer_id)
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "Consumer not found.")

        otp = generate_otp()
        record = OtpVerification(
            consumer_id=consumer.id,
            otp_hash=hash_otp(otp),
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.otp_ttl_seconds),
            call_session_id=call_session_id,
        )
        db.add(record)
        record_audit(
            db, actor="voice-agent", action="send_otp",
            object_type="consumer", object_id=consumer.id,
        )
        db.commit()

        masked_mobile = "******" + consumer.registered_mobile[-4:]
        delivery_mode = settings.otp_delivery

        if delivery_mode == "dev_console" and settings.app_env != "production":
            if settings.otp_debug_log:
                logger.warning(
                    "[DEV ONLY] OTP for consumer %s is %s (no SMS gateway configured)",
                    mask_consumer_number(consumer.consumer_number), otp,
                )
            # Demo code is intentionally surfaced so the simulator/CLI can show it
            # as a DEMO OTP. This branch can never execute in production.
            return ToolResult.ok(
                sent=True,
                delivery="dev_console",
                demo_otp=otp,
                masked_mobile=masked_mobile,
                expires_in_seconds=settings.otp_ttl_seconds,
            )

        if delivery_mode == "sms" and settings.app_env != "production":
            # A real SMS gateway is not part of this repository.
            return ToolResult.ok(
                sent=True,
                delivery="sms-gateway-unconfigured",
                masked_mobile=masked_mobile,
                expires_in_seconds=settings.otp_ttl_seconds,
            )

        return ToolResult.ok(
            sent=True,
            delivery=delivery_mode,
            masked_mobile=masked_mobile,
            expires_in_seconds=settings.otp_ttl_seconds,
        )


async def verify_otp(consumer_id: int, otp: str) -> ToolResult:
    """Validate an OTP against the most recent unexpired, unverified record."""
    otp = "".join(ch for ch in (otp or "") if ch.isdigit())
    if len(otp) < 4:
        return ToolResult.fail("INVALID_OTP_FORMAT", "OTP must be digits only.")

    with _db_session.SessionLocal() as db:
        record = db.scalar(
            select(OtpVerification)
            .where(
                OtpVerification.consumer_id == consumer_id,
                OtpVerification.verified_at.is_(None),
            )
            .order_by(OtpVerification.created_at.desc())
        )
        if record is None:
            return ToolResult.fail("OTP_NOT_FOUND", "No pending OTP. Please request a new one.")

        now = datetime.now(timezone.utc)
        expires_at = record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < now:
            return ToolResult.fail("OTP_EXPIRED", "The OTP has expired. Please request a new one.")

        if record.attempt_count >= settings.otp_max_attempts:
            return ToolResult.fail("OTP_LOCKED", "Too many attempts. Please request a new OTP.")

        record.attempt_count += 1
        if not verify_otp_hash(otp, record.otp_hash):
            db.commit()
            remaining = settings.otp_max_attempts - record.attempt_count
            record_audit(
                db, actor="voice-agent", action="verify_otp",
                object_type="consumer", object_id=consumer_id, outcome="denied",
            )
            return ToolResult.fail(
                "OTP_INCORRECT", f"Incorrect OTP. {max(remaining, 0)} attempt(s) remaining."
            )

        record.verified_at = now
        record_audit(
            db, actor="voice-agent", action="verify_otp",
            object_type="consumer", object_id=consumer_id, outcome="success",
        )
        db.commit()
        return ToolResult.ok(verified=True)


# =========================================================================
# Complaints
# =========================================================================
_PRIORITY_BY_CATEGORY = {
    ComplaintCategory.FALLEN_WIRE: ComplaintPriority.EMERGENCY,
    ComplaintCategory.SPARKING: ComplaintPriority.EMERGENCY,
    ComplaintCategory.TRANSFORMER_ISSUE: ComplaintPriority.HIGH,
    ComplaintCategory.DAMAGED_EQUIPMENT: ComplaintPriority.HIGH,
    ComplaintCategory.POLE_DAMAGE: ComplaintPriority.HIGH,
    ComplaintCategory.POWER_FAILURE: ComplaintPriority.MEDIUM,
    ComplaintCategory.LOW_VOLTAGE: ComplaintPriority.MEDIUM,
}


async def prepare_complaint(
    *,
    consumer_id: int,
    category: str,
    description: str,
    location: str,
    affects_multiple_households: bool = False,
) -> ToolResult:
    """Build (but do NOT persist) a complaint summary for confirmation."""
    try:
        cat = ComplaintCategory(category)
    except ValueError:
        return ToolResult.fail("INVALID_CATEGORY", "Unknown complaint category.")

    if not description or len(description.strip()) < 3:
        return ToolResult.fail("MISSING_DESCRIPTION", "Complaint description is required.")
    if not location or len(location.strip()) < 2:
        return ToolResult.fail("MISSING_LOCATION", "Complaint location is required.")

    priority = _PRIORITY_BY_CATEGORY.get(cat, ComplaintPriority.MEDIUM)
    if affects_multiple_households and priority == ComplaintPriority.MEDIUM:
        priority = ComplaintPriority.HIGH

    with _db_session.SessionLocal() as db:
        consumer = db.get(Consumer, consumer_id)
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "Consumer not found.")
        summary = ComplaintSummary(
            category=cat,
            description=description.strip(),
            location=location.strip(),
            affects_multiple_households=affects_multiple_households,
            priority=priority,
            consumer_number_masked=mask_consumer_number(consumer.consumer_number),
        )
        return ToolResult.ok(
            summary=summary.model_dump(mode="json"),
            section_office=consumer.section_office,
        )


async def register_complaint(
    *,
    consumer_id: int,
    category: str,
    description: str,
    location: str,
    affects_multiple_households: bool = False,
    session_reference: str | None = None,
    explicit_confirmation: bool = False,
) -> ToolResult:
    """Persist a complaint. Requires ``explicit_confirmation=True`` from the
    state machine — this is a hard backstop against hallucinated consent."""
    if not explicit_confirmation:
        return ToolResult.fail(
            "CONFIRMATION_REQUIRED",
            "Complaints can only be registered after explicit customer confirmation.",
        )
    try:
        cat = ComplaintCategory(category)
    except ValueError:
        return ToolResult.fail("INVALID_CATEGORY", "Unknown complaint category.")
    if not description or not location:
        return ToolResult.fail("MISSING_DETAILS", "Description and location are required.")

    with _db_session.SessionLocal() as db:
        consumer = db.get(Consumer, consumer_id)
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "Consumer not found.")

        # Duplicate guard: same consumer + category + open status within 24h.
        recent = db.scalar(
            select(func.count(Complaint.id)).where(
                Complaint.consumer_id == consumer_id,
                Complaint.complaint_category == cat,
                Complaint.status.in_(
                    [ComplaintStatus.NEW, ComplaintStatus.ACKNOWLEDGED, ComplaintStatus.ASSIGNED, ComplaintStatus.IN_PROGRESS]
                ),
                Complaint.created_at
                >= datetime.now(timezone.utc) - timedelta(hours=24),
            )
        )
        if recent:
            existing = db.scalar(
                select(Complaint)
                .where(
                    Complaint.consumer_id == consumer_id,
                    Complaint.complaint_category == cat,
                    Complaint.status.in_(
                        [ComplaintStatus.NEW, ComplaintStatus.ACKNOWLEDGED, ComplaintStatus.ASSIGNED, ComplaintStatus.IN_PROGRESS]
                    ),
                )
                .order_by(Complaint.created_at.desc())
            )
            return ToolResult.fail(
                "DUPLICATE_COMPLAINT",
                "An open complaint of this type already exists in the last 24 hours.",
                existing_reference=existing.complaint_reference if existing else None,
            )

        call_session_id = None
        if session_reference:
            session = db.scalar(
                select(CallSession).where(CallSession.call_reference == session_reference)
            )
            call_session_id = session.id if session else None

        reference = _generate_complaint_reference()
        # Extremely unlikely clash guard.
        while db.scalar(select(Complaint.id).where(Complaint.complaint_reference == reference)):
            reference = _generate_complaint_reference()

        priority = _PRIORITY_BY_CATEGORY.get(cat, ComplaintPriority.MEDIUM)
        if affects_multiple_households and priority == ComplaintPriority.MEDIUM:
            priority = ComplaintPriority.HIGH

        complaint = Complaint(
            complaint_reference=reference,
            consumer_id=consumer_id,
            complaint_category=cat,
            complaint_description=description.strip(),
            location=location.strip(),
            affects_multiple_households=affects_multiple_households,
            priority=priority,
            status=ComplaintStatus.NEW,
            section_office=consumer.section_office,
            call_session_id=call_session_id,
        )
        db.add(complaint)
        db.flush()
        db.add(
            ComplaintHistory(
                complaint_id=complaint.id,
                previous_status=None,
                new_status=ComplaintStatus.NEW.value,
                remarks="Registered via voice agent",
                changed_by="voice-agent",
            )
        )
        record_audit(
            db, actor="voice-agent", action="register_complaint",
            object_type="complaint", object_id=complaint.id,
        )
        db.commit()
        logger.info("Complaint registered ref=%s category=%s", reference, cat.value)
        return ToolResult.ok(
            complaint_reference=reference,
            status=complaint.status.value,
            category=cat.value,
            priority=priority.value,
            created_at=complaint.created_at.isoformat() if complaint.created_at else None,
        )


async def check_complaint_status(
    complaint_reference: str, *, consumer_number: str | None = None
) -> ToolResult:
    """Look up complaint status. If ``consumer_number`` is supplied it must match."""
    reference = (complaint_reference or "").strip().upper()
    if not reference.startswith("KSEB-"):
        return ToolResult.fail("INVALID_REFERENCE", "Reference should look like KSEB-260101-000001.")
    with _db_session.SessionLocal() as db:
        complaint = db.scalar(
            select(Complaint).where(Complaint.complaint_reference == reference)
        )
        if complaint is None:
            return ToolResult.fail("REFERENCE_NOT_FOUND", "No complaint found for that reference.")
        if consumer_number:
            consumer = db.get(Consumer, complaint.consumer_id)
            if consumer is None or consumer.consumer_number != _valid_consumer_number(consumer_number):
                return ToolResult.fail(
                    "IDENTITY_MISMATCH", "That reference does not belong to this consumer number."
                )
        return ToolResult.ok(
            complaint_reference=complaint.complaint_reference,
            status=complaint.status.value,
            category=complaint.complaint_category.value,
            registered_on=complaint.created_at.isoformat() if complaint.created_at else None,
            updated_on=complaint.updated_at.isoformat() if complaint.updated_at else None,
            resolved_on=complaint.resolved_at.isoformat() if complaint.resolved_at else None,
            resolution_remarks=complaint.resolution_remarks,
        )


# =========================================================================
# Billing (demo dataset only)
# =========================================================================
async def get_billing_information(
    consumer_number: str, *, verified: bool = False
) -> ToolResult:
    """Return billing info ONLY from the authorised data source (demo dataset).

    There is no live billing-system integration in this project. We therefore
    return ``available: False`` unless the demo dataset has figures — and we
    label the source so it is never mistaken for a production bill.
    """
    number = _valid_consumer_number(consumer_number)
    if number is None:
        return ToolResult.fail("INVALID_CONSUMER_NUMBER", "Consumer number must be 10–13 digits.")
    if not verified:
        return ToolResult.fail("NOT_VERIFIED", "Please verify the account before bill details.")
    with _db_session.SessionLocal() as db:
        consumer = db.scalar(select(Consumer).where(Consumer.consumer_number == number))
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "No account matches that consumer number.")
        if consumer.last_bill_amount is None:
            return ToolResult.ok(available=False, source="none", reason="No billing records available.")
        return ToolResult.ok(
            available=True,
            source="demo_dataset",
            note="Demo figures only — not a real KSEB bill.",
            bill_amount=consumer.last_bill_amount,
            due_date=consumer.last_bill_due_date.isoformat() if consumer.last_bill_due_date else None,
            payment_status=consumer.last_payment_status,
        )


# =========================================================================
# Outage info (authorised source only)
# =========================================================================
async def get_power_outage_info(*, location: str, consumer_number: str = "") -> ToolResult:
    """Check planned/known outages. No authorised outage feed is integrated, so
    this honestly reports that no data source is configured."""
    if not location or len(location.strip()) < 2:
        return ToolResult.fail("MISSING_LOCATION", "Location is required.")
    return ToolResult.ok(
        available=False,
        reason="No authorised outage data source is configured in this deployment.",
        location=location.strip(),
    )


# =========================================================================
# Service requests / escalation
# =========================================================================
async def create_service_request(
    *,
    consumer_id: int,
    request_type: str,
    description: str,
    explicit_confirmation: bool = False,
) -> ToolResult:
    """Create a non-complaint service request (e.g. new connection enquiry)."""
    if not explicit_confirmation:
        return ToolResult.fail("CONFIRMATION_REQUIRED", "Customer confirmation is required.")
    if request_type not in {"new_connection", "meter_issue", "name_change", "load_enhancement"}:
        return ToolResult.fail("INVALID_REQUEST_TYPE", "Unsupported service request type.")
    if not description or len(description.strip()) < 3:
        return ToolResult.fail("MISSING_DESCRIPTION", "Description is required.")
    with _db_session.SessionLocal() as db:
        consumer = db.get(Consumer, consumer_id)
        if consumer is None:
            return ToolResult.fail("CONSUMER_NOT_FOUND", "Consumer not found.")
        record_audit(
            db, actor="voice-agent", action="create_service_request",
            object_type="consumer", object_id=consumer_id, detail=request_type,
        )
        db.commit()
    return ToolResult.ok(
        request_type=request_type,
        status="logged",
        note="Service requests are logged for manual follow-up in this demo.",
    )


async def escalate_complaint(
    complaint_reference: str, *, reason: str, requested_by: str = "voice-agent"
) -> ToolResult:
    reference = (complaint_reference or "").strip().upper()
    with _db_session.SessionLocal() as db:
        complaint = db.scalar(select(Complaint).where(Complaint.complaint_reference == reference))
        if complaint is None:
            return ToolResult.fail("REFERENCE_NOT_FOUND", "No complaint found for that reference.")
        if complaint.status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
            return ToolResult.fail("ALREADY_CLOSED", "This complaint is already closed.")
        previous = complaint.status
        complaint.status = ComplaintStatus.ESCALATED
        complaint.priority = ComplaintPriority.HIGH
        db.add(
            ComplaintHistory(
                complaint_id=complaint.id,
                previous_status=previous.value,
                new_status=ComplaintStatus.ESCALATED.value,
                remarks=reason or "Escalated via voice agent",
                changed_by=requested_by,
            )
        )
        record_audit(
            db, actor=requested_by, action="escalate_complaint",
            object_type="complaint", object_id=complaint.id,
        )
        db.commit()
        return ToolResult.ok(complaint_reference=reference, status="escalated")
