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


@router.get("/api/v1/llm-status", tags=["health"])
async def llm_status() -> dict:
    """Report exactly which LLM is answering, and whether it is real.

    Use this to confirm an API key actually took effect before blaming the
    conversation logic for odd replies.
    """
    from app.services.llm.provider import build_llm_provider

    provider = build_llm_provider()
    live = not provider.is_mock
    if live and settings.llm_provider == "openai":
        model = settings.openai_model
        endpoint = settings.openai_base_url or "https://api.openai.com/v1"
    elif live and settings.llm_provider == "groq":
        model = settings.groq_model
        endpoint = settings.groq_base_url
    elif live and settings.llm_provider == "sarvam":
        model = settings.sarvam_llm_model
        endpoint = "https://api.sarvam.ai/v1"
    elif live:
        model = settings.gemini_model
        endpoint = "https://generativelanguage.googleapis.com/v1beta"
    else:
        model = "keyword-router (mock)"
        endpoint = ""
    return {
        "llm_mode": "live" if live else "mock",
        "provider": provider.name,
        "model": model,
        "endpoint": endpoint,
        "phrasing_enabled": settings.llm_phrasing_enabled,
        "temperature": settings.llm_temperature,
        "reasoning_effort": (
            settings.groq_reasoning_effort
            if settings.llm_provider == "groq" and live
            else None
        ),
        "note": (
            "Facts always come from backend tools; the model only chooses wording."
            if live
            else "No API key configured. Replies come from the deterministic "
            "keyword router, not a language model."
        ),
    }


@router.get("/api/v1/integration-status", response_model=IntegrationStatus, tags=["health"])
async def integration_status() -> IntegrationStatus:
    return IntegrationStatus(
        sarvam="live" if settings.sarvam_configured else "mock",
        twilio="live" if settings.twilio_configured else "mock",
        llm=describe_llm_mode(),  # type: ignore[arg-type]
        database="postgresql" if not settings.is_sqlite else "sqlite",
    )
