"""Speech service package: provider factories and shared interfaces."""

from app.services.speech.base import (
    SpeechToTextProvider,
    SynthesisResult,
    TextToSpeechProvider,
    TranscriptionResult,
)
from app.services.speech.sarvam import build_stt_provider, build_tts_provider

__all__ = [
    "SpeechToTextProvider",
    "TextToSpeechProvider",
    "TranscriptionResult",
    "SynthesisResult",
    "build_stt_provider",
    "build_tts_provider",
]
