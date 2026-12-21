"""Complaint management API for the admin dashboard."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession
from app.core.audit import record_audit
from app.database.base import utcnow
from app.models import Complaint, ComplaintHistory, ComplaintStatus, Consumer
from app.schemas import (
    ComplaintHistoryOut,
    ComplaintOut,
    ComplaintStatusOut,
    ComplaintStatusUpdate,
    PaginatedComplaints,
)

router = APIRouter(prefix="/complaints", tags=["complaints"])


def _to_out(complaint: Complaint) -> ComplaintOut:
    data = ComplaintOut.model_validate(complaint)
    if complaint.consumer is not None:
        data.consumer_number = complaint.consumer.consumer_number
        data.consumer_name = complaint.consumer.name
    return data


@router.get("", response_model=PaginatedComplaints)
async def list_complaints(
    db: DbSession,
    admin: CurrentAdmin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: ComplaintStatus | None = None,
    category: str | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    priority: str | None = None,
    my_section: bool = Query(False, description="Filter to the admin's section office"),
) -> PaginatedComplaints:
    stmt = select(Complaint).options(selectinload(Complaint.consumer))
    count_stmt = select(func.count(Complaint.id))

    filters = []
    if status:
        filters.append(Complaint.status == status)
    if category:
        filters.append(Complaint.complaint_category == category)
    if priority:
        filters.append(Complaint.priority == priority)
    if date_from:
        filters.append(Complaint.created_at >= date_from)
    if date_to:
        filters.append(Complaint.created_at <= date_to)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Complaint.complaint_reference.ilike(term),
                Complaint.location.ilike(term),
                Complaint.complaint_description.ilike(term),
            )
        )
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(Complaint.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedComplaints(
        items=[_to_out(c) for c in rows], total=total, page=page, page_size=page_size
    )


@router.get("/{reference}", response_model=ComplaintOut)
async def get_complaint(reference: str, db: DbSession, admin: CurrentAdmin) -> ComplaintOut:
    complaint = db.scalar(
        select(Complaint)
        .options(selectinload(Complaint.consumer))
        .where(Complaint.complaint_reference == reference)
    )
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    return _to_out(complaint)


@router.get("/{reference}/history", response_model=list[ComplaintHistoryOut])
async def get_history(reference: str, db: DbSession, admin: CurrentAdmin):
    complaint = db.scalar(select(Complaint).where(Complaint.complaint_reference == reference))
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    rows = db.scalars(
        select(ComplaintHistory)
        .where(ComplaintHistory.complaint_id == complaint.id)
        .order_by(ComplaintHistory.changed_at)
    ).all()
    return [ComplaintHistoryOut.model_validate(r) for r in rows]


@router.patch("/{reference}/status", response_model=ComplaintOut)
async def update_status(
    reference: str, payload: ComplaintStatusUpdate, db: DbSession, admin: CurrentAdmin
) -> ComplaintOut:
    complaint = db.scalar(
        select(Complaint)
        .options(selectinload(Complaint.consumer))
        .where(Complaint.complaint_reference == reference)
    )
    if complaint is None:
        raise HTTPException(404, "Complaint not found")

    previous = complaint.status
    if previous == payload.status and not payload.remarks:
        return _to_out(complaint)

    complaint.status = payload.status
    if payload.remarks:
        complaint.resolution_remarks = payload.remarks
    if payload.status == ComplaintStatus.RESOLVED and complaint.resolved_at is None:
        complaint.resolved_at = utcnow()
    elif payload.status in {ComplaintStatus.NEW, ComplaintStatus.IN_PROGRESS, ComplaintStatus.ASSIGNED}:
        complaint.resolved_at = None

    db.add(
        ComplaintHistory(
            complaint_id=complaint.id,
            previous_status=previous.value,
            new_status=payload.status.value,
            remarks=payload.remarks,
            changed_by=admin.email,
        )
    )
    record_audit(
        db,
        actor=admin.email,
        action="complaint.status_update",
        object_type="complaint",
        object_id=complaint.id,
        detail=f"{previous.value} → {payload.status.value}",
    )
    db.commit()
    db.refresh(complaint)
    return _to_out(complaint)


@router.get("/status/public/{reference}", response_model=ComplaintStatusOut, include_in_schema=False)
async def public_status(reference: str, db: DbSession) -> ComplaintStatusOut:
    """Unauthenticated status lookup used only by the demo IVR; reference is the secret."""
    complaint = db.scalar(select(Complaint).where(Complaint.complaint_reference == reference))
    if complaint is None:
        raise HTTPException(404, "Complaint not found")
    return ComplaintStatusOut(
        complaint_reference=complaint.complaint_reference,
        status=complaint.status,
        category=complaint.complaint_category,
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
        resolved_at=complaint.resolved_at,
        resolution_remarks=complaint.resolution_remarks,
    )
