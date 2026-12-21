"""Sarvam AI Mock honesty tests — never fake mic transcripts or audio_b64."""

from __future__ import annotations

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run_platform
from kseb_platform.ai import SarvamGateway, clean_for_speech
from kseb_platform.procedures import FEE_UNVERIFIED_TEXT, build_guidance_bundle
from kseb_platform.schema import connect


class AiHonestyTests(unittest.TestCase):
    def test_mock_stt_never_fakes_transcript_from_audio(self):
        gw = SarvamGateway(force_mode="mock")
        wav_bytes = b"RIFF\x24\x00\x00\x00WAVEfmt " + os.urandom(64)
        b64 = base64.b64encode(wav_bytes).decode()
        out = gw.transcribe(audio_b64=b64, filename="mic.wav", mime_type="audio/wav")
        self.assertEqual(out["transcript"], "")
        self.assertTrue(out["simulated"])
        self.assertEqual(out["provider"], "mock")
        self.assertTrue(out["mock_mode"])
        self.assertIn("SARVAM_API_KEY", out["error_ml"])

    def test_mock_stt_explicit_simulation_is_labelled_simulated(self):
        gw = SarvamGateway(force_mode="mock")
        out = gw.transcribe(mock_transcript="ധർമ്മാടം റോഡിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല")
        self.assertEqual(out["transcript"], "ധർമ്മാടം റോഡിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല")
        self.assertTrue(out["simulated"])
        self.assertIn("simulated", out["provider"])

    def test_mock_tts_never_returns_fake_audio_b64(self):
        gw = SarvamGateway(force_mode="mock")
        out = gw.synthesize("നമസ്കാരം, ഇത് ഡെമോ മറുപടിയാണ്.", voice="shubh")
        self.assertEqual(out["audio_b64"], "")
        self.assertTrue(out["simulated"])
        self.assertEqual(out["provider"], "mock")

    def test_auto_mode_selection_env_and_health_never_calls_api(self):
        with patch.dict(os.environ, {"SARVAM_API_KEY": "", "KSEB_FORCE_MOCK_AI": "0"}, clear=False):
            gw_auto = SarvamGateway()
            self.assertEqual(gw_auto.mode, "mock")
        with patch.dict(os.environ, {"SARVAM_API_KEY": "dummy-env-key"}, clear=False):
            gw_live = SarvamGateway()
            self.assertEqual(gw_live.mode, "sarvam")
            h = gw_live.health()
            self.assertEqual(h["mode"], "sarvam")
            self.assertTrue(h["stt_ready"])
        with patch.dict(os.environ, {"KSEB_FORCE_MOCK_AI": "1", "SARVAM_API_KEY": "dummy"}, clear=False):
            gw_forced = SarvamGateway()
            self.assertEqual(gw_forced.mode, "mock")

    def test_clean_for_speech_rules(self):
        self.assertIn("ഡബ്ല്യു എസ് എസ്", clean_for_speech("KSEB WSS പോർട്ടൽ"))
        self.assertNotIn("https://", clean_for_speech("Visit https://wss.kseb.in/ now"))
        self.assertLessEqual(len(clean_for_speech("മലയാളം വാചകം പരിശോധനയാണ്. " * 500)), 2200)

    def test_llm_helper_disabled_in_mock_mode(self):
        gw = SarvamGateway(force_mode="mock")

        def boom():
            raise AssertionError("Must never instantiate Sarvam SDK client in mock mode")

        gw._client_instance = boom  # type: ignore[assignment]
        self.assertIsNone(gw.llm_disambiguate_choice("ബിൽ പ്രശ്നം", allowed_category_ids=[12], allowed_subcategory_ids=[], candidates_context="x"))

    def test_launcher_ensure_database_preserves_admin_edits_unless_forced(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "persist.sqlite3"
            run_platform.ensure_database(db)
            conn = connect(db)
            rule_key = conn.execute("SELECT rule_key FROM complaint_workflow_rules ORDER BY id LIMIT 1").fetchone()[0]
            conn.execute("UPDATE complaint_workflow_rules SET priority_label='KEEP_ME_CUSTOM' WHERE rule_key=?", (rule_key,))
            conn.commit()
            conn.close()

            # Non-forced restart keeps edits:
            run_platform.ensure_database(db, force_reseed=False)
            conn2 = connect(db)
            kept = conn2.execute("SELECT priority_label FROM complaint_workflow_rules WHERE rule_key=?", (rule_key,)).fetchone()[0]
            self.assertEqual(kept, "KEEP_ME_CUSTOM")
            self.assertEqual(conn2.execute("SELECT COUNT(*) FROM complaint_categories").fetchone()[0], 19)
            conn2.close()

            # Forced reseed restores Master Mapping for this rule_key:
            run_platform.ensure_database(db, force_reseed=True)
            conn3 = connect(db)
            re_seeded = conn3.execute("SELECT priority_label FROM complaint_workflow_rules WHERE rule_key=?", (rule_key,)).fetchone()[0]
            self.assertNotEqual(re_seeded, "KEEP_ME_CUSTOM")
            self.assertEqual(conn3.execute("SELECT COUNT(*) FROM complaint_workflow_rules WHERE is_active=1").fetchone()[0], 90)
            conn3.close()

    def test_fee_unverified_text_constant_non_empty(self):
        self.assertIn("ഫീസ്", FEE_UNVERIFIED_TEXT)


if __name__ == "__main__":
    unittest.main()
