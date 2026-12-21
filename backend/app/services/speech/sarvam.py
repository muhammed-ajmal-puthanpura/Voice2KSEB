"""Real Sarvam AI integrations.

STT — Saaras v4 (``saaras:v4``) via the official ``sarvamai`` SDK
      (``AsyncSarvamAI.speech_to_text.transcribe``).
TTS — Bulbul v3 (``bulbul:v3``) by default, with Bulbul v4 Flash selectable via
      ``SARVAM_TTS_MODEL`` (``AsyncSarvamAI.text_to_speech.convert``).

Requires ``SARVAM_API_KEY``. When the key is missing, :func:`build_stt_provider`
and :func:`build_tts_provider` return the clearly-labelled mock providers
instead — they never silently pretend to be Sarvam.
"""

from __future__ import annotations

import time
from io import BytesIO

from app.core.config import settings
from app.core.logging import get_logger
from app.services.language import detect_language
from app.services.speech.base import (
    SpeechToTextProvider,
    SynthesisResult,
    TextToSpeechProvider,
    TranscriptionResult,
)

logger = get_logger(__name__)

_LANG_TO_SARVAM = {
    "ml": "ml-IN",
    "en": "en-IN",
    "mixed": "ml-IN",  # Saaras auto-detects inside a code-mixed utterance
    "unknown": "unknown",
}

#: Speakers accepted by Bulbul **v3** (the SDK rejects anything else).
#: Source: ``sarvamai.types.configure_connection_data_speaker``.
#: Bulbul **v4-flash** instead expects persona ids such as
#: ``ishita_ml_customer`` and rejects these bare v3 names, so v4-flash
#: speakers are *not* validated against this list.
BULBUL_V3_SPEAKERS: frozenset[str] = frozenset(
    {
        "shubh", "aditya", "ritu", "priya", "neha", "rahul", "pooja", "rohan",
        "simran", "kavya", "amit", "dev", "ishita", "shreya", "ratan", "varun",
        "manan", "sumit", "roopa", "kabir", "aayan", "ashutosh", "advait",
        "anand", "tanya", "tarun", "sunny", "mani", "gokul", "vijay", "shruti",
        "suhani", "mohit", "kavitha", "rehan", "soham", "rupali",
    }
)


def validate_speaker(speaker: str, model: str | None = None) -> str:
    """Fail fast with an actionable message when a Bulbul v3 speaker is wrong.

    A mistyped speaker otherwise surfaces as an opaque provider error midway
    through a live call, so we check it when the provider is constructed.
    v4-flash persona ids are passed through untouched.
    """
    model = model or settings.sarvam_tts_model
    if model.startswith("bulbul:v3") and speaker not in BULBUL_V3_SPEAKERS:
        raise ValueError(
            f"SARVAM_TTS_SPEAKER '{speaker}' is not a valid {model} voice. "
            f"Use one of: {', '.join(sorted(BULBUL_V3_SPEAKERS))}."
        )
    return speaker


class SarvamSpeechToText(SpeechToTextProvider):
    """Saaras v4 speech recognition with automatic language detection."""

    name = "sarvam-saaras-v4"

    def __init__(self, api_key: str, model: str | None = None) -> None:
        self.api_key = api_key
        self.model = model or settings.sarvam_stt_model

    async def transcribe(
        self, audio: bytes, *, content_type: str = "audio/wav", language_hint: str | None = None
    ) -> TranscriptionResult:
        from sarvamai import AsyncSarvamAI

        started = time.perf_counter()
        async with AsyncSarvamAI(api_subscription_key=self.api_key) as client:
            response = await client.speech_to_text.transcribe(
                file=("audio.wav", BytesIO(audio), content_type),
                model=self.model,  # type: ignore[arg-type]
                mode="transcribe",
                language_code="unknown",  # let Saaras detect; supports code-mixing
            )
        latency = (time.perf_counter() - started) * 1000
        transcript = (getattr(response, "transcript", "") or "").strip()
        detected = getattr(response, "language_code", None)
        language = detect_language(transcript, detected)
        logger.info(
            "Sarvam STT model=%s chars=%d lang=%s latency=%.0fms",
            self.model, len(transcript), language, latency,
        )
        return TranscriptionResult(
            transcript=transcript,
            language=language,
            provider=self.name,
            latency_ms=latency,
            confidence=getattr(response, "language_probability", None),
        )


class SarvamTextToSpeech(TextToSpeechProvider):
    """Bulbul v3 (default) / v4 Flash text-to-speech.

    Voice selection is language-aware: a Malayalam speaker is used for ``ml``
    content and an English-capable speaker for ``en``. Bulbul v3 speakers are
    multilingual, so the same speaker can handle code-mixed text.
    """

    name = "sarvam-bulbul"

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        speaker_ml: str | None = None,
        speaker_en: str | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model or settings.sarvam_tts_model
        self.speaker_ml = validate_speaker(
            speaker_ml or settings.sarvam_tts_speaker_ml, self.model
        )
        self.speaker_en = validate_speaker(
            speaker_en or settings.sarvam_tts_speaker_en, self.model
        )

    def _speaker_for(self, language: str) -> str:
        return self.speaker_ml if language in {"ml", "mixed"} else self.speaker_en

    async def synthesize(
        self, text: str, *, language: str = "ml", output_format: str = "wav"
    ) -> SynthesisResult:
        import base64

        from sarvamai import AsyncSarvamAI

        started = time.perf_counter()
        speaker = self._speaker_for(language)
        lang_code = _LANG_TO_SARVAM.get(language, "ml-IN")
        async with AsyncSarvamAI(api_subscription_key=self.api_key) as client:
            response = await client.text_to_speech.convert(
                text=text,
                target_language_code=lang_code,
                speaker=speaker,  # type: ignore[arg-type]
                model=self.model,  # type: ignore[arg-type]
                output_audio_codec=output_format,  # type: ignore[arg-type]
                speech_sample_rate=22050,
                enable_preprocessing=True,
            )
        latency = (time.perf_counter() - started) * 1000
        audios = getattr(response, "audios", None) or []
        audio = base64.b64decode(audios[0]) if audios else b""
        logger.info(
            "Sarvam TTS model=%s speaker=%s lang=%s chars=%d latency=%.0fms",
            self.model, speaker, lang_code, len(text), latency,
        )
        return SynthesisResult(
            audio=audio,
            mime_type=f"audio/{output_format}",
            provider=self.name,
            language=language,
            latency_ms=latency,
            sample_rate=22050,
        )


# ---------------------------------------------------------------- factories
def build_stt_provider() -> SpeechToTextProvider:
    if settings.sarvam_configured:
        return SarvamSpeechToText(settings.sarvam_api_key, settings.sarvam_stt_model)
    from app.services.speech.mock import MockSpeechToText

    logger.warning(
        "SARVAM_API_KEY not configured — speech-to-text running in MOCK mode. "
        "Set SARVAM_API_KEY in .env for live Saaras v4 recognition."
    )
    return MockSpeechToText()


def build_tts_provider() -> TextToSpeechProvider:
    if settings.sarvam_configured:
        return SarvamTextToSpeech(
            settings.sarvam_api_key,
            settings.sarvam_tts_model,
            settings.sarvam_tts_speaker_ml,
            settings.sarvam_tts_speaker_en,
        )
    from app.services.speech.mock import MockTextToSpeech

    logger.warning(
        "SARVAM_API_KEY not configured — text-to-speech running in MOCK mode "
        "(a labelled placeholder tone is returned, not speech)."
    )
    return MockTextToSpeech()
