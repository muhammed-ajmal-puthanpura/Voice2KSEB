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
