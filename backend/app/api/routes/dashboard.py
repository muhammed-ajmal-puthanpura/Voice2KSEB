"""Dashboard analytics API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query
from sqlalchemy import case, func, select

from app.api.deps import CurrentAdmin, DbSession
from app.models import CallSession, CallStatus, Complaint, ComplaintStatus
from app.schemas import CallSessionOut, DashboardStats
from app.services.latency import latency_summary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_MAX_LIVE_CALL_SECONDS = 900  # 15 min: longer than any allowed call


def _sweep_stale_calls(db) -> None:
    """Mark abandoned sessions (no end event) as ABANDONED.

    Without this a dropped socket would look like a permanently active call and
    corrupt the live "Active calls" metric.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_MAX_LIVE_CALL_SECONDS)
    stale = db.scalars(
        select(CallSession).where(
            CallSession.call_status == CallStatus.IN_PROGRESS,
            CallSession.call_start_time < cutoff,
        )
    ).all()
    if not stale:
        return
    for session in stale:
        session.call_status = CallStatus.ABANDONED
        session.outcome = session.outcome or "timeout_no_end_event"
    db.commit()

_PENDING = [
    ComplaintStatus.NEW,
    ComplaintStatus.ACKNOWLEDGED,
    ComplaintStatus.ASSIGNED,
    ComplaintStatus.IN_PROGRESS,
    ComplaintStatus.ESCALATED,
]


@router.get("/stats", response_model=DashboardStats)
async def stats(db: DbSession, admin: CurrentAdmin, days: int = Query(14, ge=7, le=90)) -> DashboardStats:
    _sweep_stale_calls(db)
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    total = db.scalar(select(func.count(Complaint.id))) or 0
    pending = (
        db.scalar(select(func.count(Complaint.id)).where(Complaint.status.in_(_PENDING))) or 0
    )
    resolved = (
        db.scalar(
            select(func.count(Complaint.id)).where(
                Complaint.status.in_([ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED])
            )
        )
        or 0
    )
    active_calls = (
        db.scalar(
            select(func.count(CallSession.id)).where(CallSession.call_status == CallStatus.IN_PROGRESS)
        )
        or 0
    )
    avg_duration = (
        db.scalar(
            select(func.avg(CallSession.duration_seconds)).where(
                CallSession.duration_seconds.is_not(None)
            )
        )
        or 0.0
    )

    by_category_rows = db.execute(
        select(Complaint.complaint_category, func.count(Complaint.id)).group_by(
            Complaint.complaint_category
        )
    ).all()
    by_category = {
        (row[0].value if hasattr(row[0], "value") else str(row[0])): row[1]
        for row in by_category_rows
    }

    # Daily trend (complaints created per day).
    day_col = func.date(Complaint.created_at)
    daily_rows = db.execute(
        select(day_col, func.count(Complaint.id))
        .where(Complaint.created_at >= since)
        .group_by(day_col)
        .order_by(day_col)
    ).all()
    daily = [{"date": str(r[0]), "count": r[1]} for r in daily_rows]

    # Resolution trend (complaints resolved per day).
    resolved_day = func.date(Complaint.resolved_at)
    resolution_rows = db.execute(
        select(resolved_day, func.count(Complaint.id))
        .where(Complaint.resolved_at.is_not(None), Complaint.resolved_at >= since)
        .group_by(resolved_day)
        .order_by(resolved_day)
    ).all()
    resolution = [{"date": str(r[0]), "count": r[1]} for r in resolution_rows]

    calls_7d = (
        db.scalar(
            select(func.count(CallSession.id)).where(
                CallSession.call_start_time >= now - timedelta(days=7)
            )
        )
        or 0
    )

    closed = db.scalar(
        select(
            func.sum(
                case(
                    (
                        CallSession.call_status == CallStatus.COMPLETED,
                        1,
                    ),
                    else_=0,
                )
            )
        )
    ) or 0
    aggregate_calls = db.scalar(select(func.count(CallSession.id))) or 0
    success_rate = round((closed / aggregate_calls) * 100, 1) if aggregate_calls else 0.0

    return DashboardStats(
        total_complaints=total,
        pending_complaints=pending,
        resolved_complaints=resolved,
        active_calls=active_calls,
        avg_call_duration_seconds=round(float(avg_duration), 1),
        complaints_by_category=by_category,
        daily_trend=daily,
        resolution_trend=resolution,
        calls_last_7_days=calls_7d,
        complaint_success_rate=success_rate,
    )


@router.get("/calls", response_model=list[CallSessionOut])
async def recent_calls(db: DbSession, admin: CurrentAdmin, limit: int = Query(50, ge=1, le=200)):
    _sweep_stale_calls(db)
    rows = db.scalars(
        select(CallSession).order_by(CallSession.call_start_time.desc()).limit(limit)
    ).all()
    return [CallSessionOut.model_validate(r) for r in rows]


@router.get("/latency")
async def latency(db: DbSession, admin: CurrentAdmin) -> dict:
    """Measured pipeline latency — never assumed. Returns n and p50/p95 per stage."""
    rows = db.scalars(
        select(CallSession.latency_metrics).where(CallSession.latency_metrics.is_not(None)).limit(500)
    ).all()
    return latency_summary(rows)
