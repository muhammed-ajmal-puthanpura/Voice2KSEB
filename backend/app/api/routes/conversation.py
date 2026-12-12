"""Conversation endpoints: text chat, call start/end, WebSocket audio simulator.

The WebSocket endpoint is what the dashboard's "Live Call" page and the CLI
call simulator use. It streams real STT → engine → TTS audio in both
directions, and labels mock providers explicitly.
"""

from __future__ import annotations

import base64
import json
import time

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from app.conversation.registry import registry
from app.core.logging import get_logger
from app.schemas import (
    CallStartRequest,
    CallStartResponse,
    ChatRequest,
    ChatResponse,
    TranscriptTurn,
)
from app.services.speech import build_stt_provider, build_tts_provider

router = APIRouter(prefix="/conversation", tags=["conversation"])
logger = get_logger(__name__)


def _engine_for(reference: str | None, caller_number: str):
    if reference:
        engine = registry.get(reference)
        if engine is None:
            raise HTTPException(404, "Call session not found or expired. Start a new call.")
        return engine
    return registry.create(caller_number=caller_number)


@router.post("/calls", response_model=CallStartResponse)
async def start_call(request: CallStartRequest) -> CallStartResponse:
    """Create a new isolated call session and return the greeting to speak."""
    engine = registry.create(caller_number=request.caller_number, channel=request.channel)
    greeting = engine.start(language="ml")
    return CallStartResponse(
        call_reference=engine.context.session_reference,
        greeting=greeting,
        language=engine.context.language,
        websocket_url=f"/api/v1/conversation/ws/{engine.context.session_reference}",
    )


@router.post("/calls/{reference}/end")
async def end_call(reference: str) -> dict:
    engine = registry.get(reference)
    if engine is None:
        raise HTTPException(404, "Call session not found.")
    engine.end_call(outcome="ended_by_client")
    registry.remove(reference)
    return {"ended": True, "reference": reference}


@router.get("/calls/{reference}")
async def call_snapshot(reference: str) -> dict:
    engine = registry.get(reference)
    if engine is None:
        raise HTTPException(404, "Call session not found.")
    return engine.snapshot()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """Text-only conversation turn (used by automated tests and the API docs)."""
    engine = _engine_for(request.session_reference, request.caller_number)
    if engine.context.state.value == "initial":
        engine.start()
    started = time.perf_counter()
    result = await engine.handle_turn(request.message)
    result["latency_ms"]["round_trip"] = round((time.perf_counter() - started) * 1000, 1)
    return ChatResponse(
        reply=result["reply"],
        state=result["state"],
        language=result["language"],
        session_reference=engine.context.session_reference,
        tool_calls=result["tool_calls"],
        latency_ms=result["latency_ms"],
    )


@router.get("/calls/{reference}/transcript", response_model=list[TranscriptTurn])
async def transcript(reference: str, include_text: bool = Query(False)) -> list[TranscriptTurn]:
    """Return the in-memory transcript for the current call.

    By default text is redacted (privacy-first); set include_text=true only for
    local debugging.
    """
    engine = registry.get(reference)
    if engine is None:
        raise HTTPException(404, "Call session not found.")
    if not include_text:
        return [TranscriptTurn(role=t["role"], text="[redacted]") for t in engine.context.history]
    return [TranscriptTurn(role=t["role"], text=t["content"]) for t in engine.context.history]


@router.websocket("/ws/{reference}")
async def conversation_ws(websocket: WebSocket, reference: str) -> None:
    """Bidirectional voice loop for the dashboard simulator / CLI client.

    Protocol (JSON text frames):

    client → server
      {"type": "audio", "audio_base64": "...", "mime": "audio/wav"}
        → STT → engine → TTS
      {"type": "text", "text": "..."}   → engine (skip STT)
      {"type": "end"}                   → close call

    server → client
      {"type": "ready", "call_reference": ..., "state": ..., "providers": {...}}
      {"type": "transcript", "text": ..., "language": ..., "provider": ...}
      {"type": "reply", "text": ..., "state": ..., "audio_base64": ..., "mime": ...,
       "provider": ..., "latency_ms": {...}}
      {"type": "error", "detail": ...}
    """
    engine = registry.get(reference)
    if engine is None:
        await websocket.close(code=4004, reason="Unknown or expired call session")
        return

    await websocket.accept()
    stt = build_stt_provider()
    tts = build_tts_provider()
    await websocket.send_json(
        {
            "type": "ready",
            "call_reference": reference,
            "state": engine.context.state.value,
            "providers": {
                "stt": stt.name + (" (MOCK)" if stt.is_mock else ""),
                "tts": tts.name + (" (MOCK)" if tts.is_mock else ""),
                "llm": engine.snapshot()["llm_mode"],
            },
        }
    )

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                continue

            msg_type = message.get("type")
            if msg_type == "end":
                engine.end_call(outcome="ended_by_customer")
                registry.remove(reference)
                await websocket.send_json({"type": "ended", "state": engine.context.state.value})
                break

            stt_ms = 0.0
            if msg_type == "audio":
                try:
                    audio = base64.b64decode(message.get("audio_base64", ""))
                except Exception:
                    await websocket.send_json({"type": "error", "detail": "audio_base64 invalid"})
                    continue
                if not audio:
                    await websocket.send_json({"type": "error", "detail": "empty audio"})
                    continue
                started = time.perf_counter()
                stt_result = await stt.transcribe(
                    audio, content_type=message.get("mime", "audio/wav"), language_hint=message.get("language")
                )
                stt_ms = (time.perf_counter() - started) * 1000
                user_text = stt_result.transcript
                await websocket.send_json(
                    {
                        "type": "transcript",
                        "text": user_text,
                        "language": stt_result.language,
                        "provider": stt_result.provider + (" (MOCK)" if stt_result.is_mock else ""),
                        "latency_ms": round(stt_ms, 1),
                    }
                )
            elif msg_type == "text":
                user_text = (message.get("text") or "").strip()
            else:
                await websocket.send_json({"type": "error", "detail": f"Unknown type {msg_type}"})
                continue

            if not user_text:
                await websocket.send_json({"type": "error", "detail": "No speech recognised"})
                continue

            result = await engine.handle_turn(user_text)

            tts_started = time.perf_counter()
            spoken = await tts.synthesize(result["reply"], language=result["language"])
            tts_ms = (time.perf_counter() - tts_started) * 1000

            await websocket.send_json(
                {
                    "type": "reply",
                    "text": result["reply"],
                    "state": result["state"],
                    "audio_base64": base64.b64encode(spoken.audio).decode(),
                    "mime": spoken.mime_type,
                    "provider": spoken.provider + (" (MOCK)" if spoken.is_mock else ""),
                    "latency_ms": {
                        "stt": round(stt_ms, 1),
                        "engine": result["latency_ms"].get("total", 0),
                        "tts": round(tts_ms, 1),
                    },
                }
            )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket conversation failed for %s", reference)
        try:
            await websocket.send_json({"type": "error", "detail": "Internal error"})
        except Exception:
            pass
    finally:
        try:
            engine.end_call(outcome="websocket_closed")
        except Exception:
            logger.exception("Failed to finalise call %s", reference)
        registry.remove(reference)
