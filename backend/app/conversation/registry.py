"""Per-call engine registry.

Guarantees each telephone call gets its own :class:`ConversationEngine`
instance. Sessions are keyed by an unguessable call reference and expire after
the configured maximum call duration plus a grace period, so consumer state is
never shared between callers.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from app.conversation.engine import ConversationEngine
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_GRACE_SECONDS = 300


def new_call_reference(channel: str = "browser") -> str:
    """Generate a unique, unguessable call reference."""
    prefix = "CALL-BR" if channel == "browser" else "CALL-TW"
    return f"{prefix}-{secrets.token_hex(6).upper()}"


@dataclass
class _Entry:
    engine: ConversationEngine
    created_at: float = field(default_factory=time.monotonic)


class SessionRegistry:
    def __init__(self) -> None:
        self._sessions: dict[str, _Entry] = {}

    def create(self, *, caller_number: str, channel: str = "browser") -> ConversationEngine:
        reference = new_call_reference(channel)
        engine = ConversationEngine(
            session_reference=reference, caller_number=caller_number, channel=channel
        )
        self._sessions[reference] = _Entry(engine=engine)
        self._evict()
        logger.info("Registered call session %s channel=%s", reference, channel)
        return engine

    def register(self, engine: ConversationEngine) -> None:
        self._sessions[engine.context.session_reference] = _Entry(engine=engine)
        self._evict()

    def get(self, reference: str) -> ConversationEngine | None:
        entry = self._sessions.get(reference)
        return entry.engine if entry else None

    def remove(self, reference: str) -> None:
        self._sessions.pop(reference, None)

    def _evict(self) -> None:
        cutoff = settings.call_max_duration_seconds + _GRACE_SECONDS
        now = time.monotonic()
        for reference in [r for r, e in self._sessions.items() if now - e.created_at > cutoff]:
            self._sessions.pop(reference, None)

    def active_count(self) -> int:
        self._evict()
        return len(self._sessions)


registry = SessionRegistry()
