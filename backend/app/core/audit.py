"""Audit trail helpers.

Audit events are append-only records of security-relevant actions:
OTP sends/verifications, complaint creation, admin changes, auth failures.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import AuditEvent

logger = get_logger(__name__)

# Field names whose *values* must never be written to the audit detail.
_SENSITIVE_KEYS = {"otp", "password", "token", "api_key", "authorization"}


def record_audit(
    db: Session,
    *,
    actor: str,
    action: str,
    object_type: str | None = None,
    object_id: str | int | None = None,
    outcome: str = "success",
    detail: str | None = None,
) -> None:
    """Persist an audit event. Never raises: auditing must not break flows."""
    try:
        db.add(
            AuditEvent(
                actor=actor,
                action=action,
                object_type=object_type,
                object_id=str(object_id) if object_id is not None else None,
                outcome=outcome,
                detail=detail,
            )
        )
        db.flush()
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to record audit event action=%s", action)
