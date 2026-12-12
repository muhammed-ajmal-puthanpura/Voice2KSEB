"""Phase 4 tests: Twilio webhook, signature validation, TwiML."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.services.telephony.twilio_provider import TwilioProvider


class TestTwiML:
    def test_twiml_connect_stream_shape(self):
        provider = TwilioProvider(account_sid="ACxxx", auth_token="token", validate=False)
        twiml = provider.twiml_connect_stream(
            "wss://example.com/api/v1/telephony/stream", call_reference="CALL-TW-ABC"
        )
        assert "<Connect>" in twiml
        assert "<Stream url=" in twiml
        assert 'value="CALL-TW-ABC"' in twiml
        assert 'name="call_reference"' in twiml

    def test_twiml_escapes_values(self):
        provider = TwilioProvider(validate=False)
        twiml = provider.twiml_connect_stream(
            "wss://example.com/s?a=1&b=2", call_reference='x"><script>'
        )
        assert "&amp;" in twiml          # & escaped
        assert "&gt;&lt;" in twiml       # angle brackets escaped
        assert "<script>" not in twiml   # no raw injection
        # quoteattr() switches to single-quote delimiters when the value
        # contains a double quote — valid XML either way.
        assert "value='" in twiml


class TestSignatureValidation:
    def _form(self) -> dict[str, str]:
        return {"CallSid": "CA123", "From": "+919876543210", "To": "+911234", "CallStatus": "ringing"}

    def test_valid_signature_accepted(self):
        from twilio.request_validator import RequestValidator

        token = "test-auth-token"
        provider = TwilioProvider(account_sid="ACx", auth_token=token, validate=True)
        url = "https://example.com/api/v1/telephony/incoming"
        form = self._form()
        signature = RequestValidator(token).compute_signature(url, form)
        assert provider.validate_webhook(url, form, signature) is True

    def test_invalid_signature_rejected(self):
        provider = TwilioProvider(account_sid="ACx", auth_token="test-auth-token", validate=True)
        assert provider.validate_webhook("https://x/y", self._form(), "bogus") is False

    def test_missing_signature_rejected(self):
        provider = TwilioProvider(account_sid="ACx", auth_token="tok", validate=True)
        assert provider.validate_webhook("https://x/y", self._form(), None) is False

    def test_disabled_validation_allows(self):
        provider = TwilioProvider(account_sid="ACx", auth_token="tok", validate=False)
        assert provider.validate_webhook("https://x/y", self._form(), None) is True


class TestIncomingWebhook:
    def test_webhook_without_sarvam_says_unavailable(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sarvam_api_key", "")
        monkeypatch.setattr(settings, "twilio_account_sid", "")
        resp = client.post("/api/v1/telephony/incoming", data={"From": "+919876543210"})
        assert resp.status_code == 200
        assert "xml" in resp.headers["content-type"]
        assert "demo line" in resp.text.lower() or "voice2kseb demo" in resp.text.lower()

    def test_webhook_with_sarvam_returns_stream_twiml(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
        monkeypatch.setattr(settings, "twilio_account_sid", "")
        monkeypatch.setattr(settings, "twilio_validate_signature", False)
        monkeypatch.setattr(settings, "public_base_url", "https://demo.example.com")
        resp = client.post("/api/v1/telephony/incoming", data={"From": "+919876543210"})
        assert resp.status_code == 200
        assert "wss://demo.example.com/api/v1/telephony/stream" in resp.text
        assert "<Connect>" in resp.text

    def test_invalid_signature_rejected_with_configured_twilio(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
        monkeypatch.setattr(settings, "twilio_account_sid", "AC_FAKE")
        monkeypatch.setattr(settings, "twilio_auth_token", "fake-token")
        monkeypatch.setattr(settings, "twilio_validate_signature", True)
        resp = client.post(
            "/api/v1/telephony/incoming",
            data={"From": "+919876543210"},
            headers={"X-Twilio-Signature": "definitely-wrong"},
        )
        assert resp.status_code == 403

    def test_status_callback_accepted(self, client):
        resp = client.post(
            "/api/v1/telephony/status", data={"CallSid": "CA1", "CallStatus": "completed"}
        )
        assert resp.status_code == 200
        assert resp.json()["received"] is True


class TestCallReference:
    def test_references_are_unique_and_prefixed(self):
        from app.conversation.registry import new_call_reference

        refs = {new_call_reference("twilio") for _ in range(50)}
        assert len(refs) == 50
        assert all(r.startswith("CALL-TW-") for r in refs)
