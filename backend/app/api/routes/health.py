"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.database.session import engine
from app.schemas import HealthResponse, IntegrationStatus
from app.services.llm.provider import describe_llm_mode

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    database = "ok"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        database = "error"

    integrations = {
        "sarvam_stt": "live" if settings.sarvam_configured else "mock",
        "sarvam_tts": "live" if settings.sarvam_configured else "mock",
        "llm": describe_llm_mode(),
        "telephony": "live" if settings.twilio_configured else "mock",
    }
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        app=settings.app_name,
        version="8.0.0",
        environment=settings.app_env,
        database=database,
        integrations=integrations,
    )


@router.get("/api/v1/integration-status", response_model=IntegrationStatus, tags=["health"])
async def integration_status() -> IntegrationStatus:
    return IntegrationStatus(
        sarvam="live" if settings.sarvam_configured else "mock",
        twilio="live" if settings.twilio_configured else "mock",
        llm=describe_llm_mode(),  # type: ignore[arg-type]
        database="postgresql" if not settings.is_sqlite else "sqlite",
    )
