"""Speech provider interfaces.

Every provider returns a structured result object that records whether the
integration was real or mock. Downstream code (and the dashboard) surfaces
this flag so a mock is never mistaken for a live Sarvam call.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TranscriptionResult:
    transcript: str
    language: str            # 'ml' | 'en' | 'mixed'
    provider: str
    latency_ms: float
    is_mock: bool = False
    confidence: float | None = None


@dataclass
class SynthesisResult:
    audio: bytes
    mime_type: str
    provider: str
    language: str
    latency_ms: float
    is_mock: bool = False
    sample_rate: int = 22050


class SpeechToTextProvider(ABC):
    name: str = "base"

    @property
    def is_mock(self) -> bool:
        return False

    @abstractmethod
    async def transcribe(
        self, audio: bytes, *, content_type: str = "audio/wav", language_hint: str | None = None
    ) -> TranscriptionResult:
        ...


class TextToSpeechProvider(ABC):
    name: str = "base"

    @property
    def is_mock(self) -> bool:
        return False

    @abstractmethod
    async def synthesize(
        self, text: str, *, language: str = "ml", output_format: str = "wav"
    ) -> SynthesisResult:
        ...
