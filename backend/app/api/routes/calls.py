"""Telephony routes: Twilio voice webhook + Media Streams WebSocket.

Endpoints
---------
GET/POST /api/v1/telephony/incoming   Twilio Programmable Voice webhook
WS       /api/v1/telephony/stream     Twilio Media Streams audio socket
POST     /api/v1/telephony/status     Twilio call status callback

When Twilio credentials are absent these endpoints still exist (so the routes
are testable) but the webhook returns a clearly-labelled demo message instead of
connecting a stream.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response

from app.conversation.registry import new_call_reference
from app.core.config import settings
from app.core.logging import get_logger
from app.services.telephony import get_telephony_provider

router = APIRouter(prefix="/telephony", tags=["telephony"])
logger = get_logger("telephony")

_TWIML_HEADERS = {"Content-Type": "application/xml"}


def _public_base(request: Request) -> str:
    """Public base URL Twilio should use for the stream socket."""
    if settings.public_base_url:
        return settings.public_base_url.rstrip("/")
    return str(request.base_url).rstrip("/")


@router.api_route("/incoming", methods=["GET", "POST"], include_in_schema=True)
async def incoming_call(request: Request) -> Response:
    """Twilio Programmable Voice webhook.

    Validates the X-Twilio-Signature header, then answers with TwiML that opens
    a bidirectional Media Stream to /api/v1/telephony/stream.
    """
    provider = get_telephony_provider()
    form: dict[str, str] = {}
    if request.method == "POST":
        form = {k: v for k, v in (await request.form()).items()}

    if provider.is_configured():
        signature = request.headers.get("X-Twilio-Signature")
        url = _public_base(request) + request.url.path
        if not provider.validate_webhook(url, form, signature):
            logger.warning("Rejected Twilio webhook with invalid signature")
            return Response(
                "<?xml version='1.0'?><Response><Reject/></Response>",
                media_type="application/xml",
                status_code=403,
            )

    caller = form.get("From", "unknown")
    call_reference = new_call_reference("twilio")
    logger.info("Incoming call from %s ref=%s", caller, call_reference)

    if not settings.sarvam_configured:
        return Response(
            "<?xml version='1.0' encoding='UTF-8'?><Response><Say voice='Polly.Aditi' language='en-IN'>"
            "This is the Voice2KSEB demo line. The Sarvam speech integration is not configured, "
            "so the voice agent is unavailable. Please configure the Sarvam API key. Goodbye."
            "</Say></Response>",
            media_type="application/xml",
        )

    base = _public_base(request).replace("https://", "wss://").replace("http://", "ws://")
    stream_url = f"{base}/api/v1/telephony/stream"
    twiml = provider.twiml_connect_stream(stream_url, call_reference=call_reference)
    return Response(twiml, media_type="application/xml")


@router.post("/status")
async def call_status(request: Request) -> JSONResponse:
    """Twilio status callback (ringing / completed / failed)."""
    form = {k: v for k, v in (await request.form()).items()}
    logger.info(
        "Call status sid=%s status=%s duration=%s",
        form.get("CallSid"), form.get("CallStatus"), form.get("CallDuration"),
    )
    return JSONResponse({"received": True})


@router.websocket("/stream")
async def media_stream(websocket: WebSocket) -> None:
    """Twilio Media Streams socket.

    Twilio opens the socket then sends a ``connected`` event, a ``start`` event
    (carrying call/stream SIDs) and then framed audio. We hand the socket to
    Pipecat once the ``start`` event identifies the stream.
    """
    await websocket.accept()

    stream_sid: str | None = None
    call_sid: str | None = None
    caller: str = "unknown"
    call_reference: str | None = None

    try:
        # Read the handshake events until "start" arrives.
        while stream_sid is None:
            raw = await websocket.receive_text()
            event = json.loads(raw)
            if event.get("event") == "start":
                start = event.get("start", {})
                stream_sid = start.get("streamSid")
                call_sid = start.get("callSid")
                custom = start.get("customParameters") or {}
                call_reference = custom.get("call_reference")
                caller = custom.get("from") or "unknown"
                break
            if event.get("event") == "connected":
                continue

        if not settings.sarvam_configured:
            await websocket.close(code=1011, reason="Sarvam not configured")
            return

        if not call_reference:
            call_reference = new_call_reference("twilio")

        # Imported lazily so Pipecat/Silero load only when a real call arrives.
        from app.agents.pipeline import run_twilio_call

        await run_twilio_call(
            websocket=websocket,
            stream_sid=stream_sid or "",
            call_sid=call_sid or "",
            caller_number=caller,
            call_reference=call_reference,
        )
    except WebSocketDisconnect:
        logger.info("Twilio stream disconnected ref=%s", call_reference)
    except Exception:
        logger.exception("Media stream failed ref=%s", call_reference)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
