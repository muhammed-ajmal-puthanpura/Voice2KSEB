"""Application configuration.

All settings are read from environment variables (or a local ``.env`` file).
Nothing here may contain real credentials: only defaults safe for local
development. Production values must be injected by the deployment platform.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed, validated application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ app
    app_name: str = "Voice2KSEB"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # ------------------------------------------------------------- database
    # SQLite is used for zero-config local development; PostgreSQL is the
    # production target (see infrastructure/docker-compose.yml).
    database_url: str = "sqlite:///./voice2kseb.db"
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # ------------------------------------------------------------- security
    secret_key: str = "dev-only-insecure-secret-change-me-min-32-bytes"
    access_token_expire_minutes: int = 60 * 8
    jwt_algorithm: str = "HS256"

    # Comma-separated list of allowed browser origins for the admin dashboard.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # API key required on internal tool endpoints (never exposed to browsers).
    internal_api_key: str = "dev-internal-key"

    # Rate limiting (simple in-process token bucket; swap for Redis in prod).
    rate_limit_per_minute: int = 60

    # ----------------------------------------------------------------- AI
    # Empty key => the corresponding provider runs in *mock* mode. Mock mode
    # is explicitly labeled in logs, API responses and docs; it never claims
    # to be a real Sarvam/Twilio integration.
    sarvam_api_key: str = ""
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker_ml: str = "neha"
    sarvam_tts_speaker_en: str = "neha"
    sarvam_llm_model: str = "sarvam-105b-conversations"

    llm_provider: Literal["sarvam", "openai", "groq", "gemini", "mock"] = "sarvam"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"

    # Groq Cloud (OpenAI-compatible). Free tier currently serves the
    # gpt-oss family; llama-3.3-70b-versatile is Enterprise-only, so it is a
    # poor default. Both default models below support tool calling.
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # gpt-oss models reason before answering. "low" keeps voice latency sane;
    # use "medium"/"high" only if you value quality over speed.
    groq_reasoning_effort: str = "low"

    # Optional OpenAI-compatible gateway (Groq, Together, vLLM, Ollama, LM Studio,
    # OpenRouter...). When set, LLM_PROVIDER="openai" talks to this base URL
    # instead of api.openai.com, which is how you run a local model.
    openai_base_url: str = ""

    # Style knobs for the live model.
    llm_temperature: float = 0.4
    llm_max_tokens: int = 300

    # Let the model choose the *words* for backend-decided facts (readback,
    # OTP prompts, registration confirmation). Facts always come from tools;
    # see app/conversation/phrasing.py. Safe to disable.
    llm_phrasing_enabled: bool = True
    llm_phrasing_temperature: float = 0.45

    # ------------------------------------------------------------ telephony
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    # Public hostname Twilio will use for webhooks/websockets (e.g. abc.ngrok.io)
    public_base_url: str = ""

    twilio_validate_signature: bool = True
    otp_required: bool = True
    # How the OTP reaches the customer.
    #   sms         → production: requires a configured SMS gateway (none in this repo)
    #   dev_console → development only: OTP is logged and spoken back to the caller,
    #                 clearly labelled "DEMO". Never allowed in production.
    #   disabled    → skips OTP entirely (tests / local demos)
    otp_delivery: Literal["sms", "dev_console", "disabled"] = "dev_console"
    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 3
    # When true, generated OTPs are logged (never in production).
    otp_debug_log: bool = True

    # ------------------------------------------------------------ behaviour
    call_max_duration_seconds: int = 600
    conversation_event_retention_days: int = 90
    complaint_retention_days: int = 1095  # ~3 years

    # ------------------------------------------------------------ dashboard
    admin_seed_email: str = "admin@kseb.local"
    admin_seed_password: str = "admin123"

    @field_validator("database_url")
    @classmethod
    def _normalise_db_url(cls, v: str) -> str:
        # Allow the shorter ``postgres://`` form used by some hosts.
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+psycopg://", 1)
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+psycopg://", 1)
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def sarvam_configured(self) -> bool:
        return bool(self.sarvam_api_key.strip())

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key.strip())

    @property
    def otp_verification_active(self) -> bool:
        """OTP is only enforced when required AND a delivery path exists."""
        return self.otp_required and self.otp_delivery != "disabled"

    @property
    def twilio_configured(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
