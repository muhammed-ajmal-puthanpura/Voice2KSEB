"""Consumer verification API (used by the dashboard + integration tests)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import DbSession, require_internal_key
from app.schemas import ConsumerPublic, ToolResult
from app.tools import service as tools
from sqlalchemy import select
from app.models import Consumer

router = APIRouter(prefix="/consumers", tags=["consumers"], dependencies=[Depends(require_internal_key)])


@router.get("/{consumer_number}/verify", response_model=ToolResult)
async def verify(consumer_number: str) -> ToolResult:
    return await tools.verify_consumer(consumer_number)


@router.get("/public/{consumer_number}", response_model=ConsumerPublic)
async def public_details(consumer_number: str, db: DbSession) -> ConsumerPublic:
    """Masked consumer view — safe before OTP verification."""
    consumer = db.scalar(select(Consumer).where(Consumer.consumer_number == consumer_number))
    if consumer is None:
        raise HTTPException(404, "Consumer not found")
    return ConsumerPublic(
        consumer_number_masked="*" * (len(consumer.consumer_number) - 4) + consumer.consumer_number[-4:],
        name_masked=consumer.name.split()[0] + " " + "*" * 4,
        section_office=consumer.section_office,
        subdivision=consumer.subdivision,
        connection_type=consumer.connection_type,
        account_status=consumer.account_status,
    )
