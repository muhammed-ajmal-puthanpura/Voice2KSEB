"""Tests for Sarvam API-key failure handling (403 invalid_api_key_error, 402 credits, env/.env loading).

Uses temporary SQLite databases, local ephemeral HTTP servers, and stubbed Sarvam clients — no network.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kseb_platform import config as cfg
from kseb_platform.ai import (
    SarvamGateway,
    api_error_kind,
    extract_api_error_details,
    friendly_ai_error_ml,
    friendly_error_summary,
)
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database
from kseb_platform.server import create_http_server


class SimulatedSarvamApiError(Exception):
    """Mimics `sarvamai.core.api_error.ApiError` (e.g. ForbiddenError) __str__ and attributes exactly."""

    def __init__(self, status_code: int, body: dict):
        super().__init__(f"headers: {{'content-type': 'application/json', 'server': 'uvicorn', 'x-secret-auth': 'do-not-leak'}}, status_code: {status_code}, body: {body}")
        self.status_code = status_code
        self.body = body
        self.headers = {"content-type": "application/json", "x-secret-auth": "do-not-leak"}


def make_forbidden_403() -> SimulatedSarvamApiError:
    return SimulatedSarvamApiError(403, {
        "error": {
            "message": "Invalid or missing authentication credentials",
            "code": "invalid_api_key_error",
            "request_id": "20261221_test-forbidden",
        }
    })


class ApiErrorParsingAndEnvTests(unittest.TestCase):
    def test_01_distinguishes_invalid_key_from_credits_permissions_rate_limit(self):
        e_key = make_forbidden_403()
        self.assertEqual(api_error_kind(e_key), "invalid_api_key")
        summ = friendly_error_summary(e_key)
        self.assertEqual(summ, "HTTP 403 invalid_api_key_error: Invalid or missing authentication credentials")
        self.assertNotIn("headers", summ)
        self.assertNotIn("uvicorn", summ)
        self.assertIn("invalid_api_key_error", friendly_ai_error_ml(e_key))

        e_credit = SimulatedSarvamApiError(402, {"error": {"code": "insufficient_quota_error", "message": "No credits available."}})
        self.assertEqual(api_error_kind(e_credit), "no_credits")
        self.assertIn("ക്രെഡിറ്റ്", friendly_ai_error_ml(e_credit))
        self.assertNotIn("Invalid or missing authentication", friendly_ai_error_ml(e_credit))

        # 403 with a DIFFERENT error.code (permission forbidden) is NOT invalid_api_key:
        e_perm = SimulatedSarvamApiError(403, {"error": {"code": "model_permission_denied", "message": "Model not enabled"}})
        self.assertEqual(api_error_kind(e_perm), "permission_denied")
        self.assertEqual(extract_api_error_details(e_perm)["code"], "model_permission_denied")

        e_rl = SimulatedSarvamApiError(429, {"error": {"code": "rate_limit_exceeded_error", "message": "Too many requests"}})
        self.assertEqual(api_error_kind(e_rl), "rate_limit")

    def test_02_load_env_key_tolerates_spaces_quotes_export_bearer_comments(self):
        saved = os.environ.pop("SARVAM_API_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp_root = Path(td)
                with patch.object(cfg, "ROOT_DIR", tmp_root):
                    # Spaces around '=', quotes, and trailing comment:
                    (tmp_root / ".env").write_text('SARVAM_API_KEY = "sk_env_clean123"  # my kseb key\n', encoding="utf-8")
                    self.assertEqual(cfg.load_env_key(), "sk_env_clean123")

                    # Clear env again -> export + single quotes + Bearer prefix:
                    os.environ.pop("SARVAM_API_KEY", None)
                    (tmp_root / ".env").write_text("export SARVAM_API_KEY='Bearer sk_bearer_test99'\n", encoding="utf-8")
                    self.assertEqual(cfg.load_env_key(), "sk_bearer_test99")

                    # Non-empty process env variable overrides .env value (and diagnostics flag it!):
                    os.environ["SARVAM_API_KEY"] = "sk_from_os_env_777"
                    (tmp_root / ".env").write_text("SARVAM_API_KEY=sk_from_dotenv_888\n", encoding="utf-8")
                    self.assertEqual(cfg.load_env_key(), "sk_from_os_env_777")
                    gw = SarvamGateway(api_key="sk_from_os_env_777", force_mode="mock")
                    diag = gw.key_diagnostics()
                    self.assertTrue(diag["dotenv_differs_from_env_value"])
                    self.assertTrue(diag["warnings_ml"])
                    # Key value itself is NEVER included in diagnostic dict!
                    self.assertNotIn("sk_from_os_env_777", json.dumps(diag, ensure_ascii=False))
                    self.assertNotIn("sk_from_dotenv_888", json.dumps(diag, ensure_ascii=False))
        finally:
            os.environ.pop("SARVAM_API_KEY", None)
            if saved is not None:
                os.environ["SARVAM_API_KEY"] = saved

    def test_03_mock_gateway_check_api_key_never_calls_sarvam_client(self):
        gw = SarvamGateway(force_mode="mock", api_key="")
        def forbidden_call():
            raise AssertionError("Mock check_api_key must never instantiate Sarvam client!")
        gw._client_instance = forbidden_call  # type: ignore[method-assign]
        out = gw.check_api_key()
        self.assertFalse(out["key_valid"])
        self.assertFalse(out["checked_api"])
        self.assertEqual(out["mode"], "mock")


class HttpTtsSttLlmKeyFailureTests(unittest.TestCase):
    """End-to-end HTTP server test with a bad key — reproduces user's exact 403 and proves no 500 / no header dump."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "key_err.sqlite3"
        bootstrap_database(self.db, with_auth=False)

        self.state = {"key_ok": False}

        def chat_ok(**kw):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content='{"category_id": 1, "subcategory_id": 1, "confidence": 0.99}'
            ))])

        fake_client = SimpleNamespace(
            chat=SimpleNamespace(completions=lambda **kw: (chat_ok(**kw) if self.state["key_ok"] else (_ for _ in ()).throw(make_forbidden_403()))),
            text_to_speech=SimpleNamespace(convert=lambda **kw: (
                SimpleNamespace(audios=[base64.b64encode(b"RIFFfake-ok-wav").decode()])
                if self.state["key_ok"] else (_ for _ in ()).throw(make_forbidden_403())
            )),
            speech_to_text=SimpleNamespace(transcribe=lambda **kw: (
                SimpleNamespace(transcript="വീട്ടിൽ കറന്റില്ല")
                if self.state["key_ok"] else (_ for _ in ()).throw(make_forbidden_403())
            )),
        )

        self.gw = SarvamGateway(api_key="sk_super_secret_bad_value_do_not_print", force_mode="sarvam")
        self.gw._client_instance = lambda: fake_client  # type: ignore[method-assign]

        self.srv = create_http_server("0.0.0.0", 0, db_path=self.db, ai_gateway=self.gw)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = {"raw": raw}
            return e.code, parsed

    def test_04_bad_api_key_never_crashes_chat_turns_or_leaks_headers(self):
        st, s0 = self.req("POST", "/api/session/start", {"wantAudio": True})
        self.assertEqual(st, 200, s0)
        self.assertTrue(s0["reply_ml"])
        self.assertEqual(s0.get("audio_b64", ""), "")
        self.assertFalse(s0.get("tts_simulated"))  # never claim simulated audio for failed live TTS!
        self.assertEqual(s0.get("tts_provider"), "sarvam_tts_error")
        self.assertNotIn("headers", json.dumps(s0, ensure_ascii=False))

        sk = s0["session_key"]
        st, m = self.req("POST", "/api/session/message", {
            "session_key": sk, "text": "വീട്ടിൽ കറന്റില്ല", "wantAudio": True, "input_mode": "text",
        })
        # BEFORE our fix this was HTTP 500 with stack trace `raise ForbiddenError(` in console!
        self.assertEqual(st, 200, m)
        self.assertEqual(m["state"], "CONSUMER_ID_COLLECTION")  # keyword fallback kept the phone conversation going
        self.assertEqual(m["classifier_provider"], "keyword_fallback_after_llm_error")
        self.assertEqual(m.get("llm_error_note"), "HTTP 403 invalid_api_key_error: Invalid or missing authentication credentials")
        self.assertEqual(m.get("audio_b64", ""), "")
        self.assertEqual(m.get("tts_error_kind"), "invalid_api_key")
        self.assertIn("invalid_api_key_error", m.get("tts_note", ""))
        dumped = json.dumps(m, ensure_ascii=False)
        self.assertNotIn("headers:", dumped)
        self.assertNotIn("sk_super_secret_bad_value", dumped)

        # STT endpoints also return clean Malayalam JSON without headers dump:
        wav_b64 = base64.b64encode(b"RIFF12345678WAVEfmt " + os.urandom(30)).decode()
        st, stt = self.req("POST", "/api/voice/stt", {"audio_b64": wav_b64, "mimeType": "audio/wav"})
        self.assertEqual(st, 502)
        self.assertFalse(stt["ok"])
        self.assertEqual(stt["ai_error_kind"], "invalid_api_key")
        self.assertIn("invalid_api_key_error", stt["error"])
        self.assertNotIn("headers", json.dumps(stt))

        st, vt = self.req("POST", "/api/voice/turn", {"audio": wav_b64, "mimeType": "audio/wav"})
        self.assertEqual(st, 502)
        self.assertEqual(vt.get("ai_error_kind"), "invalid_api_key")
        self.assertIn("invalid_api_key_error", vt["error"])
        self.assertNotIn("headers", json.dumps(vt))

        st, tt = self.req("POST", "/api/voice/tts", {"text": "നമസ്കാരം"})
        self.assertEqual(st, 502)
        self.assertNotIn("headers", json.dumps(tt))
        self.assertIn("invalid_api_key_error", tt["error"])

        # Health reflects honest last_key_issue warning while still reporting configured mode truthfully:
        st, h = self.req("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(h["ai"]["mode"], "sarvam")
        self.assertEqual(h["ai"]["last_key_issue"]["kind"], "invalid_api_key")
        self.assertTrue(h["ai"]["key_warning_ml"])

        # check-key button endpoint gives actionable guidance and NEVER returns secret key:
        st, chk = self.req("POST", "/api/ai/check-key", {})
        self.assertEqual(st, 200)
        self.assertTrue(chk["ok"])
        self.assertFalse(chk["key_valid"])
        self.assertTrue(chk["checked_api"])
        self.assertIn("403", chk["message_ml"])
        self.assertNotIn("sk_super_secret_bad_value", json.dumps(chk))
        self.assertNotIn("headers", json.dumps(chk))

        # Now key is 'fixed' (simulated working Sarvam endpoint in process) -> check-key turns True and LLM classifies live:
        self.state["key_ok"] = True
        st, chk2 = self.req("POST", "/api/ai/check-key", {})
        self.assertEqual(st, 200)
        self.assertTrue(chk2["key_valid"], chk2)
        self.assertEqual(chk2["llm_model"], "sarvam-105b-conversations")

        st, s2 = self.req("POST", "/api/session/start", {"wantAudio": True})
        self.assertEqual(st, 200)
        self.assertTrue(s2.get("audio_b64"))  # Real Bulbul audio from gateway -> returned to tester!
        sk2 = s2["session_key"]
        st, m2 = self.req("POST", "/api/session/message", {"session_key": sk2, "text": "വീട്ടിൽ കറന്റില്ല", "wantAudio": True})
        self.assertEqual(st, 200)
        self.assertEqual(m2["classifier_provider"], "sarvam-105b-conversations")
        self.assertEqual(m2.get("tts_provider") and m2.get("tts_error_kind"), None)
        self.assertTrue(m2.get("audio_b64"))


if __name__ == "__main__":
    unittest.main()
