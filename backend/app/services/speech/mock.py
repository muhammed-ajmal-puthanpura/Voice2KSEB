"""Clearly-labelled MOCK speech providers.

Used only when no Sarvam API key is configured. These providers:

* never fabricate a real transcription from real audio (the mock STT returns a
  scripted canned transcript that is explicitly flagged ``is_mock=True``);
* never pretend to synthesise Sarvam speech (the mock TTS returns a short,
  audibly distinctive test tone, not speech);
* are surfaced as ``mock`` in API responses and the admin dashboard.

To use real speech, set ``SARVAM_API_KEY``; the factories in
``app.services.speech.sarvam`` automatically switch to the live providers.
"""

from __future__ import annotations

import math
import struct
import time
import wave
from io import BytesIO

from app.services.language import detect_language
from app.services.speech.base import (
    SpeechToTextProvider,
    SynthesisResult,
    TextToSpeechProvider,
    TranscriptionResult,
)


def _tone_wav(seconds: float = 0.6, freq: float = 660.0, rate: int = 22050) -> bytes:
    """Generate a short sine tone as a WAV so the browser/phone plays *something*."""
    frames = int(seconds * rate)
    buf = BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        data = b"".join(
            struct.pack("<h", int(0.18 * 32767 * math.sin(2 * math.pi * freq * i / rate)))
            for i in range(frames)
        )
        wav.writeframes(data)
    return buf.getvalue()


class MockSpeechToText(SpeechToTextProvider):
    name = "mock-saaras"

    # Scripted utterances let the demo/test suite drive the agent without a key.
    _SCRIPT = "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല."

    def __init__(self, script: str | None = None) -> None:
        self.script = script or self._SCRIPT

    @property
    def is_mock(self) -> bool:
        return True

    async def transcribe(
        self, audio: bytes, *, content_type: str = "audio/wav", language_hint: str | None = None
    ) -> TranscriptionResult:
        started = time.perf_counter()
        transcript = self.script
        return TranscriptionResult(
            transcript=transcript,
            language=detect_language(transcript, language_hint),
            provider=self.name,
            latency_ms=(time.perf_counter() - started) * 1000,
            is_mock=True,
            confidence=1.0,
        )


class MockTextToSpeech(TextToSpeechProvider):
    name = "mock-bulbul"

    @property
    def is_mock(self) -> bool:
        return True

    async def synthesize(
        self, text: str, *, language: str = "ml", output_format: str = "wav"
    ) -> SynthesisResult:
        started = time.perf_counter()
        audio = _tone_wav()
        return SynthesisResult(
            audio=audio,
            mime_type="audio/wav",
            provider=self.name,
            language=language,
            latency_ms=(time.perf_counter() - started) * 1000,
            is_mock=True,
        )
