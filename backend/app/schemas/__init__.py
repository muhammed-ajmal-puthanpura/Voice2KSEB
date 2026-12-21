"""Pydantic schemas shared across API, tools and dashboard."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    CallStatus,
    ComplaintCategory,
    ComplaintPriority,
    ComplaintStatus,
)


# ------------------------------------------------------------------ common
class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ToolResult(BaseModel):
    """Uniform envelope returned by every backend tool."""

    success: bool
    code: str = "OK"
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def ok(cls, **data: Any) -> ToolResult:
        return cls(success=True, data=data)

    @classmethod
    def fail(cls, code: str, message: str, **data: Any) -> ToolResult:
        return cls(success=False, code=code, message=message, data=data)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app: str
    version: str
    environment: str
    database: Literal["ok", "error"]
    integrations: dict[str, str]


# ------------------------------------------------------------------ auth
class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    admin: "AdminOut"


class AdminOut(ORMBase):
    id: int
    email: str
    full_name: str
    role: str


# ------------------------------------------------------------- consumers
class ConsumerOut(ORMBase):
    consumer_number: str
    name: str
    registered_mobile: str
    address: str
    section_office: str
    subdivision: str
    connection_type: str
    account_status: str


class ConsumerPublic(BaseModel):
    """Masked view — safe to speak aloud before full verification."""

    consumer_number_masked: str
    name_masked: str
    section_office: str
    subdivision: str
    connection_type: str
    account_status: str


# -------------------------------------------------------------- billing
class BillingInfo(BaseModel):
    bill_amount: int | None = None
    due_date: datetime | None = None
    payment_status: str | None = None
    source: str = "demo_dataset"


# ------------------------------------------------------------ complaints
class ComplaintCreateInternal(BaseModel):
    """Payload accepted by the internal registration tool."""

    consumer_number: str
    category: ComplaintCategory
    description: str = Field(min_length=3, max_length=2000)
    location: str = Field(min_length=2, max_length=200)
    affects_multiple_households: bool = False
    priority: ComplaintPriority | None = None
    call_session_reference: str | None = None


class ComplaintSummary(BaseModel):
    category: ComplaintCategory
    description: str
    location: str
    affects_multiple_households: bool
    priority: ComplaintPriority
    consumer_number_masked: str


class ComplaintOut(ORMBase):
    id: int
    complaint_reference: str
    complaint_category: ComplaintCategory
    complaint_description: str
    location: str
    affects_multiple_households: bool
    priority: ComplaintPriority
    status: ComplaintStatus
    section_office: str
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    resolution_remarks: str | None
    consumer_number: str | None = None
    consumer_name: str | None = None


class ComplaintStatusOut(BaseModel):
    complaint_reference: str
    status: ComplaintStatus
    category: ComplaintCategory
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    resolution_remarks: str | None = None


class ComplaintStatusUpdate(BaseModel):
    status: ComplaintStatus
    remarks: str | None = None


class ComplaintHistoryOut(ORMBase):
    previous_status: str | None
    new_status: str
    changed_at: datetime
    remarks: str | None


class PaginatedComplaints(BaseModel):
    items: list[ComplaintOut]
    total: int
    page: int
    page_size: int


# ----------------------------------------------------------------- calls
class CallSessionOut(ORMBase):
    id: int
    call_reference: str
    caller_number: str
    detected_language: str | None
    call_start_time: datetime
    call_end_time: datetime | None
    call_status: CallStatus
    outcome: str | None
    duration_seconds: int | None
    channel: str


# ------------------------------------------------------------ dashboard
class DashboardStats(BaseModel):
    total_complaints: int
    pending_complaints: int
    resolved_complaints: int
    active_calls: int
    avg_call_duration_seconds: float
    complaints_by_category: dict[str, int]
    daily_trend: list[dict[str, Any]]
    resolution_trend: list[dict[str, Any]]
    calls_last_7_days: int
    complaint_success_rate: float


# ---------------------------------------------------------- conversation
class TranscriptTurn(BaseModel):
    role: Literal["user", "assistant", "system"]
    text: str


class SpeakRequest(BaseModel):
    text: str
    language: Literal["ml", "en"] = "ml"


class SpeakResponse(BaseModel):
    audio_base64: str
    mime_type: str
    provider: str
    language: str


class SttRequest(BaseModel):
    audio_base64: str
    language_hint: str | None = None


class SttResponse(BaseModel):
    transcript: str
    language: str
    provider: str


class ChatRequest(BaseModel):
    message: str
    session_reference: str | None = None
    caller_number: str = "+919000000000"


class ChatResponse(BaseModel):
    reply: str
    state: str
    language: str
    session_reference: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms: dict[str, float] = Field(default_factory=dict)


class CallStartRequest(BaseModel):
    caller_number: str = "+919000000000"
    channel: Literal["browser", "twilio"] = "browser"


class CallStartResponse(BaseModel):
    call_reference: str
    greeting: str
    language: str
    websocket_url: str


class IntegrationStatus(BaseModel):
    sarvam: Literal["live", "mock"]
    twilio: Literal["live", "mock"]
    llm: Literal["live", "mock"]
    database: str


# resolve forward references
TokenResponse.model_rebuild()
