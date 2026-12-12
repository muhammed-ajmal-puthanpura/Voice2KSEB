"""Phase 2 tests: language detection, number parsing, speech providers."""

from __future__ import annotations

import base64

import pytest

from app.services.language import (
    detect_language,
    detect_otp_digits,
    extract_complaint_reference,
    extract_consumer_number,
    primary_language,
)
from app.services.speech import build_stt_provider, build_tts_provider
from app.services.speech.mock import MockSpeechToText, MockTextToSpeech


class TestLanguageDetection:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.", "ml"),
            ("My power is out since last night", "en"),
            ("എന്റെ വീട്ടിൽ no power since yesterday", "mixed"),
            ("current illa karanju", "mixed"),
            ("", "ml"),
        ],
    )
    def test_detect(self, text, expected):
        assert detect_language(text) == expected

    def test_hint_tiebreak(self):
        assert detect_language("", "en-IN") == "en"
        assert detect_language("", "ml-IN") == "ml"

    def test_primary_language(self):
        assert primary_language("mixed") == "ml"
        assert primary_language("en") == "en"


class TestNumberParsing:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("My consumer number is 1150012345678", "1150012345678"),
            ("1150 0123 4567 8", "1150012345678"),
            ("consumer number one one five zero zero one two three four five six seven eight", None),  # mixed sentence: not guessed
            ("one one five zero zero one two three four five six seven eight", "1150012345678"),
            ("8907654321", "8907654321"),
            ("എന്റെ നമ്പർ 1150098765432 ആണ്", "1150098765432"),
        ],
    )
    def test_extract_consumer_number(self, text, expected):
        assert extract_consumer_number(text) == expected

    def test_extract_complaint_reference(self):
        assert (
            extract_complaint_reference("my ref is KSEB-260101-000001")
            == "KSEB-260101-000001"
        )
        assert extract_complaint_reference("KSEB 260101 12") == "KSEB-260101-000012"
        assert extract_complaint_reference("no ref here") is None

    def test_detect_otp(self):
        assert detect_otp_digits("the code is 482913") == "482913"
        assert detect_otp_digits("no digits") is None


class TestMockProviders:
    async def test_mock_stt_is_flagged(self):
        stt = MockSpeechToText()
        result = await stt.transcribe(b"fake-audio")
        assert result.is_mock is True
        assert result.transcript
        assert result.language == "ml"

    async def test_mock_tts_returns_wav(self):
        tts = MockTextToSpeech()
        result = await tts.synthesize("ഹലോ", language="ml")
        assert result.is_mock is True
        assert result.audio.startswith(b"RIFF")  # valid WAV container

    def test_factories_return_mock_without_key(self, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sarvam_api_key", "")
        assert build_stt_provider().is_mock is True
        assert build_tts_provider().is_mock is True

    def test_factories_return_live_with_key(self, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
        stt = build_stt_provider()
        tts = build_tts_provider()
        assert stt.is_mock is False
        assert tts.is_mock is False
        assert stt.name == "sarvam-saaras-v4"
        assert "bulbul" in tts.name


# --- Bulbul speaker validation (regression: "manisha" was an invalid voice) ---

import pytest as _pytest

from app.services.speech.sarvam import BULBUL_V3_SPEAKERS, validate_speaker


def test_default_speakers_are_valid_bulbul_v3_voices():
    """The configured defaults must be real v3 voices, not typos."""
    from app.core.config import settings

    assert settings.sarvam_tts_speaker_ml in BULBUL_V3_SPEAKERS
    assert settings.sarvam_tts_speaker_en in BULBUL_V3_SPEAKERS


def test_known_good_malayalam_voices_accepted():
    for voice in ("neha", "ishita", "priya", "kavya"):
        assert validate_speaker(voice, "bulbul:v3") == voice


def test_invalid_v3_speaker_raises_with_actionable_message():
    """'manisha' is not in the Bulbul v3 catalogue - it must fail loudly."""
    with _pytest.raises(ValueError) as exc:
        validate_speaker("manisha", "bulbul:v3")
    assert "manisha" in str(exc.value)
    assert "neha" in str(exc.value)


def test_v4_flash_persona_ids_are_not_validated_as_v3_names():
    """v4-flash uses persona ids, so bare v3 names must not be rejected."""
    assert validate_speaker("ishita_ml_customer", "bulbul:v4-flash") == (
        "ishita_ml_customer"
    )


def test_tts_provider_construction_rejects_bad_speaker():
    from app.services.speech.sarvam import SarvamTextToSpeech

    with _pytest.raises(ValueError):
        SarvamTextToSpeech(api_key="test", model="bulbul:v3", speaker_ml="manisha")
