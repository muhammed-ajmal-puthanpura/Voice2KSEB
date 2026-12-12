"""ORM models for Voice2KSEB.

Tables follow the agreed schema: consumers, complaints, complaint history,
call sessions, conversation events, OTP verifications and admin users.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, utcnow


class ComplaintCategory(str, enum.Enum):
    POWER_FAILURE = "power_failure"
    LOW_VOLTAGE = "low_voltage"
    TRANSFORMER_ISSUE = "transformer_issue"
    DAMAGED_EQUIPMENT = "damaged_equipment"
    FALLEN_WIRE = "fallen_wire"
    POLE_DAMAGE = "pole_damage"
    SPARKING = "sparking"
    BILLING = "billing"
    METER = "meter"
    NEW_CONNECTION = "new_connection"
    OTHER = "other"


class ComplaintStatus(str, enum.Enum):
    NEW = "new"
    ACKNOWLEDGED = "acknowledged"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"
    ESCALATED = "escalated"
    CANCELLED = "cancelled"


class ComplaintPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EMERGENCY = "emergency"


class CallStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    ABANDONED = "abandoned"


class Consumer(Base, TimestampMixin):
    """A KSEB electricity consumer.

    All records in the development dataset are fictional.
    """

    __tablename__ = "consumers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    consumer_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    registered_mobile: Mapped[str] = mapped_column(String(15), nullable=False)
    email: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(Text, nullable=False)
    section_office: Mapped[str] = mapped_column(String(80), nullable=False)
    subdivision: Mapped[str] = mapped_column(String(80), nullable=False)
    connection_type: Mapped[str] = mapped_column(String(40), default="domestic", nullable=False)
    account_status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    # Demo-only billing figures; a production deployment replaces these with an
    # authorized billing-system integration (see docs/known-limitations.md).
    last_bill_amount: Mapped[int | None] = mapped_column(Integer)
    last_bill_due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_payment_status: Mapped[str | None] = mapped_column(String(20))  # paid / pending

    complaints: Mapped[list[Complaint]] = relationship(back_populates="consumer")
    call_sessions: Mapped[list[CallSession]] = relationship(back_populates="consumer")


class Complaint(Base, TimestampMixin):
    __tablename__ = "complaints"
    __table_args__ = (
        UniqueConstraint("complaint_reference", name="uq_complaints_reference"),
        Index("ix_complaints_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_reference: Mapped[str] = mapped_column(String(32), nullable=False)
    consumer_id: Mapped[int] = mapped_column(ForeignKey("consumers.id"), nullable=False)
    complaint_category: Mapped[ComplaintCategory] = mapped_column(
        SAEnum(ComplaintCategory, native_enum=False, length=32), nullable=False
    )
    complaint_description: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    affects_multiple_households: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[ComplaintPriority] = mapped_column(
        SAEnum(ComplaintPriority, native_enum=False, length=16),
        default=ComplaintPriority.MEDIUM,
        nullable=False,
    )
    status: Mapped[ComplaintStatus] = mapped_column(
        SAEnum(ComplaintStatus, native_enum=False, length=16),
        default=ComplaintStatus.NEW,
        nullable=False,
    )
    resolution_remarks: Mapped[str | None] = mapped_column(Text)
    section_office: Mapped[str] = mapped_column(String(80), nullable=False)
    call_session_id: Mapped[int | None] = mapped_column(ForeignKey("call_sessions.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    consumer: Mapped[Consumer] = relationship(back_populates="complaints")
    history: Mapped[list[ComplaintHistory]] = relationship(
        back_populates="complaint", order_by="ComplaintHistory.changed_at"
    )


class ComplaintHistory(Base):
    __tablename__ = "complaint_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    remarks: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str | None] = mapped_column(String(80))

    complaint: Mapped[Complaint] = relationship(back_populates="history")


class CallSession(Base):
    __tablename__ = "call_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    call_reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    caller_number: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    consumer_id: Mapped[int | None] = mapped_column(ForeignKey("consumers.id"))
    detected_language: Mapped[str | None] = mapped_column(String(8))
    call_start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    call_end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    call_status: Mapped[CallStatus] = mapped_column(
        SAEnum(CallStatus, native_enum=False, length=16),
        default=CallStatus.IN_PROGRESS,
        nullable=False,
    )
    outcome: Mapped[str | None] = mapped_column(String(60))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(20), default="twilio", nullable=False)
    # Aggregated pipeline latency metrics (milliseconds), measured not assumed.
    latency_metrics: Mapped[str | None] = mapped_column(Text)

    consumer: Mapped[Consumer | None] = relationship(back_populates="call_sessions")


class ConversationEvent(Base):
    """Sanitised conversation telemetry.

    Full transcripts are intentionally *not* stored. Only redacted event
    summaries are kept, per the privacy requirements in the brief.
    """

    __tablename__ = "conversation_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("call_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    sanitized_event_data: Mapped[str | None] = mapped_column(Text)


class OtpVerification(Base):
    __tablename__ = "otp_verifications"
    __table_args__ = (Index("ix_otp_consumer_active", "consumer_id", "verified_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    consumer_id: Mapped[int] = mapped_column(ForeignKey("consumers.id"), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    call_session_id: Mapped[int | None] = mapped_column(ForeignKey("call_sessions.id"))


class AdminUser(Base, TimestampMixin):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Security / operational audit trail (append-only)."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    object_type: Mapped[str | None] = mapped_column(String(60))
    object_id: Mapped[str | None] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(20), default="success", nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
