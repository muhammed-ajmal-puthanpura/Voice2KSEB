"""Speech diagnostics endpoints (STT/TTS smoke tests from the dashboard).

These are internal-only and require the internal API key. They let an
administrator verify that Sarvam credentials work without placing a call.
"""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_internal_key
from app.schemas import SpeakRequest, SpeakResponse, SttRequest, SttResponse
from app.services.speech import build_stt_provider, build_tts_provider

router = APIRouter(prefix="/speech", tags=["speech"], dependencies=[Depends(require_internal_key)])


@router.post("/tts", response_model=SpeakResponse)
async def synthesize(request: SpeakRequest) -> SpeakResponse:
    provider = build_tts_provider()
    result = await provider.synthesize(request.text, language=request.language)
    if not result.audio:
        raise HTTPException(502, "Speech provider returned no audio")
    return SpeakResponse(
        audio_base64=base64.b64encode(result.audio).decode(),
        mime_type=result.mime_type,
        provider=result.provider + (" (MOCK)" if result.is_mock else ""),
        language=result.language,
    )


@router.post("/stt", response_model=SttResponse)
async def transcribe(request: SttRequest) -> SttResponse:
    try:
        audio = base64.b64decode(request.audio_base64)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "audio_base64 is not valid base64") from exc
    provider = build_stt_provider()
    result = await provider.transcribe(audio, language_hint=request.language_hint)
    return SttResponse(
        transcript=result.transcript,
        language=result.language,
        provider=result.provider + (" (MOCK)" if result.is_mock else ""),
    )
