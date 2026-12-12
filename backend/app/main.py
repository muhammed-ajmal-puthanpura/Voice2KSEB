"""Application entrypoint: FastAPI app factory, middleware, routers, lifespan."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.database.session import init_db

APP_VERSION = "8.0.0"
logger = get_logger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("Starting %s v%s (%s)", settings.app_name, APP_VERSION, settings.app_env)
    if settings.app_env in {"development", "test"}:
        # Zero-config local bootstrap. Production uses `alembic upgrade head`.
        init_db()
    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Voice2KSEB — KSEB Bilingual Voice Agent",
        description=(
            "AI-powered Malayalam/English KSEB customer-service voice agent. "
            "Demo project — not affiliated with KSEB."
        ),
        version=APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def timing_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time-Ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never leak internal exception details to clients.
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Reference the server logs."},
        )

    from app.api.routes import (
        auth,
        calls,
        complaints,
        consumers,
        conversation,
        dashboard,
        health,
        speech,
    )

    prefix = settings.api_v1_prefix
    app.include_router(health.router)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(consumers.router, prefix=prefix)
    app.include_router(complaints.router, prefix=prefix)
    app.include_router(calls.router, prefix=prefix)
    app.include_router(dashboard.router, prefix=prefix)
    app.include_router(conversation.router, prefix=prefix)
    app.include_router(speech.router, prefix=prefix)

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "app": settings.app_name,
            "version": APP_VERSION,
            "docs": "/docs",
            "disclaimer": "Demo project. Not affiliated with or endorsed by KSEB.",
            "integrations": {
                "sarvam": "live" if settings.sarvam_configured else "mock",
                "twilio": "live" if settings.twilio_configured else "mock",
            },
        }

    return app


app = create_app()
