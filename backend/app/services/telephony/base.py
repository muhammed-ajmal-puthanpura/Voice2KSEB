"""Telephony provider interface.

The Twilio implementation is a thin adapter around Twilio Programmable Voice +
Media Streams. A different Indian telephony provider can be added by
implementing :class:`TelephonyProvider` and registering it in
:func:`get_telephony_provider`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class IncomingCall:
    provider_call_sid: str
    from_number: str
    to_number: str
    direction: str = "inbound"


class TelephonyProvider(ABC):
    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        ...

    @abstractmethod
    def validate_webhook(self, url: str, form: dict[str, str], signature: str | None) -> bool:
        """Verify that a webhook really came from the telephony provider."""

    @abstractmethod
    def twiml_connect_stream(self, stream_url: str, *, call_reference: str) -> str:
        """Return the TwiML that bridges the call audio to our WebSocket."""
