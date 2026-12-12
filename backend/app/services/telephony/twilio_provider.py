"""Twilio Programmable Voice + Media Streams adapter.

Documented endpoints used (all real Twilio public APIs):
  * Incoming call webhook      → returns TwiML ``<Connect><Stream>``
  * Media Streams WebSocket    → bidirectional 8 kHz μ-law audio
  * RequestValidator           → X-Twilio-Signature verification

Signature validation follows Twilio's documented algorithm
(https://www.twilio.com/docs/usage/security#validating-requests) via the
official ``twilio`` package's ``RequestValidator``.
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from app.core.config import settings
from app.core.logging import get_logger
from app.services.telephony.base import TelephonyProvider

logger = get_logger(__name__)


class TwilioProvider(TelephonyProvider):
    name = "twilio"

    def __init__(
        self,
        account_sid: str | None = None,
        auth_token: str | None = None,
        *,
        validate: bool | None = None,
    ) -> None:
        self.account_sid = account_sid if account_sid is not None else settings.twilio_account_sid
        self.auth_token = auth_token if auth_token is not None else settings.twilio_auth_token
        self.validate = settings.twilio_validate_signature if validate is None else validate

    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token)

    # ------------------------------------------------------------------
    def validate_webhook(self, url: str, form: dict[str, str], signature: str | None) -> bool:
        if not self.validate:
            logger.warning("Twilio signature validation disabled (development only)")
            return True
        if not self.auth_token:
            # Cannot validate without a token: reject rather than trust blindly.
            logger.error("Twilio auth token missing — rejecting webhook")
            return False
        if not signature:
            return False
        from twilio.request_validator import RequestValidator

        validator = RequestValidator(self.auth_token)
        # Twilio signs the full URL plus the POST parameters.
        return validator.validate(url, form, signature)

    # ------------------------------------------------------------------
    def twiml_connect_stream(self, stream_url: str, *, call_reference: str) -> str:
        """TwiML bridging the call to our Media Streams WebSocket.

        Orientation note: with ``<Connect><Stream>`` Twilio sends the caller's
        audio to us and plays back what we send — a single bidirectional
        stream. The Pipecat ``TwilioFrameSerializer`` handles μ-law ↔ PCM and
        the 8 kHz ↔ 8 kHz sample rate.
        """
        # quoteattr() escapes " and & so values are safe inside attributes.
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Connect>"
            f"<Stream url={quoteattr(stream_url)}>"
            f"<Parameter name={quoteattr('call_reference')} value={quoteattr(call_reference)}/>"
            "</Stream></Connect></Response>"
        )


def get_telephony_provider() -> TelephonyProvider:
    """Return the configured telephony provider (Twilio by default)."""
    return TwilioProvider()
