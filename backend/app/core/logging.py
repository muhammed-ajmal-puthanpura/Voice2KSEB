"""Structured JSON logging with sensitive-data redaction.

Every log record is emitted as a single JSON object so that production log
pipelines can index it. A redaction filter masks phone numbers and consumer
numbers found in free-text log messages.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings

_PHONE_RE = re.compile(r"(?<!\d)(\+91[\s-]?)?[6-9]\d{9}(?!\d)")
_CONSUMER_RE = re.compile(r"(?<!\d)\d{10,13}(?!\d)")


def _redact(text: str) -> str:
    text = _PHONE_RE.sub(lambda m: "******" + m.group(0)[-4:], text)
    text = _CONSUMER_RE.sub(lambda m: "**********" + m.group(0)[-3:], text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact(record.getMessage()),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            payload["exception"] = _redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class ReadableFormatter(logging.Formatter):
    """Human-friendly formatter for local development (still redacted)."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        ts = datetime.now().strftime("%H:%M:%S")
        msg = _redact(record.getMessage())
        base = f"{ts} {record.levelname:<7} {record.name:<28} {msg}"
        if record.exc_info:
            base += "\n" + _redact(self.formatException(record.exc_info))
        return base


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        ReadableFormatter() if settings.app_env == "development" else JsonFormatter()
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    # Quiet noisy third-party loggers.
    for name in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    """Log with structured, redacted extra fields."""
    safe = {k: (_redact(v) if isinstance(v, str) else v) for k, v in fields.items()}
    logger.log(level, message, extra={"extra_fields": safe})
