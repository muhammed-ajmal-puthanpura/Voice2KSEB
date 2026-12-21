"""Phone-call voice agent tests — natural Malayalam spoken turns, zero web jargon,
non-repeating prompts, privacy on repeats, guidance voice honesty, safety & Mock TTS/STT honesty.
"""

from __future__ import annotations

import base64
import json
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from kseb_platform import engine
from kseb_platform.ai import SarvamGateway, clean_for_speech
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database
from kseb_platform.server import create_http_server
from kseb_platform.voice_persona import speak_small_num_ml

# Spoken `reply_ml` must NEVER contain web-form instructions, mapping group codes, raw URLs or screen buttons:
SPOKEN_FORBIDDEN = [
    "ടൈപ്പ് ചെയ്യൂ", "ടൈപ്പ് ചെയ്യുക", "ടൈപ്പ് ചെയ്ത്",
    "സ്ക്രീനിൽ", "സ്ക്രീൻ", "ബട്ടൺ അമർത്തൂ", "ബട്ടൺ ക്ലിക്ക്",
    "Group A", "Group B", "group a", "group b",
    "https://", "http://", "wss.kseb.in", "FIC-0",
]

SLOT_GOOD_ANSWERS = {
    "slot:outage_scope": "വീട്ടിൽ മാത്രം",
    "slot:wire_condition": "സർവീസ് വയർ ഒടിഞ്ഞു നിലത്ത് കിടക്കുന്നു",
    "slot:since_when": "ഇന്നലെ മുതൽ",
    "slot:neighbours_affected": "അയൽവാസികൾക്കും ഉണ്ട്",
    "slot:frequency_pattern": "ദിവസവും പല തവണ പോകുന്നു",
    "slot:symptom_details": "മീറ്റർ കത്തിപ്പോയി",
    "slot:location": "ധർമ്മാടം റോഡിൽ കൃത്യ സ്ഥലം",
    "slot:landmark": "അഞ്ചരക്കണ്ടി പാലത്തിന് അടുത്ത്",
    "slot:callback_number": "9496000000",
}


class VoicePersonaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "voice_persona.sqlite3"
        bootstrap_database(self.db, with_auth=False)
        self.conn = connect(self.db)
        self.ai = SarvamGateway(force_mode="mock")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def new_sk(self) -> str:
        return engine.create_session(self.conn)["session_key"]

    def say(self, sk, text):
        return engine.process_user_turn(self.conn, sk, text, ai=self.ai)

    def assert_clean_spoken(self, out, max_len=430):
        text = out["reply_ml"]
        self.assertTrue(text and len(text.strip()) > 5, f"Empty spoken reply: {out}")
        self.assertLessEqual(len(text), max_len, f"Spoken turn too long for phone ({len(text)} chars): {text}")
        for bad in SPOKEN_FORBIDDEN:
            self.assertNotIn(bad, text, f"Forbidden spoken jargon {bad!r} in: {text}")
        # Voice text and reply_ml stay aligned for UI, logs and TTS:
        self.assertEqual(out.get("spoken_reply_ml"), text)

    def count_table(self, table: str) -> int:
        return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def test_01_welcome_and_greeting_phone_malayalam_not_platform_speech(self):
        w = engine.WELCOME_ML
        self.assertLess(len(w), 230)
        self.assertIn("നമസ്കാരം", w)
        self.assertIn("ടെസ്റ്റ്", w)
        self.assertIn("കോൾ സെന്റർ അല്ല", w)
        self.assertNotIn("ടൈപ്പ്", w)
        self.assertNotIn("Voice-to-KSEB", w)

        sk = self.new_sk()
        r1 = self.say(sk, "നമസ്കാരം")
        self.assertEqual(r1["state"], "GREETING")
        self.assert_clean_spoken(r1, 220)
        r2 = self.say(sk, "ഹലോ കേൾക്കുന്നുണ്ടോ")
        self.assertEqual(r2["state"], "GREETING")
        self.assert_clean_spoken(r2, 220)
        self.assertNotEqual(r1["reply_ml"], r2["reply_ml"])

    def test_02_group_a_phone_flow_privacy_on_repeats_and_demo_honesty(self):
        before_c = self.count_table("complaints")
        sk = self.new_sk()
        r = self.say(sk, "വീട്ടിൽ കറന്റില്ല")
        self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION")
        self.assert_clean_spoken(r)

        r_rep = self.say(sk, "കേട്ടില്ല വീണ്ടും പറയൂ")
        self.assertEqual(r_rep["state"], "CONSUMER_ID_COLLECTION")
        self.assert_clean_spoken(r_rep)
        self.assertNotEqual(r_rep["reply_ml"], r["reply_ml"])

        r_conf = self.say(sk, "മനസ്സിലായില്ല എന്താ പറയുന്നേ")
        self.assertEqual(r_conf["state"], "CONSUMER_ID_COLLECTION")
        self.assert_clean_spoken(r_conf)
        self.assertNotEqual(r_conf["reply_ml"], r_rep["reply_ml"])

        r_nobill = self.say(sk, "ബിൽ കൈയ്യിലില്ല നമ്പർ അറിയില്ല")
        self.assertEqual(r_nobill["state"], "CONSUMER_ID_COLLECTION")
        self.assert_clean_spoken(r_nobill)
        self.assertTrue("1912" in r_nobill["reply_ml"] or "9496010101" in r_nobill["reply_ml"])
        self.assertIsNone(r_nobill["complaint"])

        r13 = self.say(sk, "6699010000137")
        self.assertEqual(r13["state"], "CONSUMER_VERIFICATION")
        self.assertIsNone(r13["consumer"])
        self.assertNotIn("സജീവൻ", r13["reply_ml"])
        self.assert_clean_spoken(r13)

        # Even when caller asks repeat/confusion right after 13-digit number, NEVER reveal name!
        r_p1 = self.say(sk, "കേട്ടില്ല")
        self.assertNotIn("സജീവൻ", r_p1["reply_ml"])
        self.assert_clean_spoken(r_p1)
        r_p2 = self.say(sk, "മീണ്ടും പറയൂ")
        self.assertNotIn("സജീവൻ", r_p2["reply_ml"])
        self.assert_clean_spoken(r_p2)
        self.assertNotEqual(r_p1["reply_ml"], r_p2["reply_ml"])

        w1 = self.say(sk, "രാമഭദ്രൻ നായർ")
        self.assertFalse(w1["is_verified"])
        self.assertNotIn("സജീവൻ", w1["reply_ml"])
        self.assert_clean_spoken(w1)
        w2 = self.say(sk, "രാമഭദ്രൻ നായർ")
        self.assertFalse(w2["is_verified"])
        self.assertNotIn("സജീവൻ", w2["reply_ml"])
        self.assertNotEqual(w1["reply_ml"], w2["reply_ml"])

        ok_name = self.say(sk, "സജീവൻ കെ.")
        self.assertFalse(ok_name["is_verified"])
        self.assertIn("സജീവൻ", ok_name["reply_ml"])
        self.assert_clean_spoken(ok_name)

        conf = self.say(sk, "അതെ ശരിയാണ്")
        self.assertTrue(conf["is_verified"])
        self.assert_clean_spoken(conf)

        for _ in range(6):
            if conf["state"] == "FINAL_CONFIRMATION":
                break
            pq = conf.get("pending_question") or ""
            ans = SLOT_GOOD_ANSWERS.get(pq, "വീട്ടിൽ മാത്രം")
            conf = self.say(sk, ans)
            self.assert_clean_spoken(conf)
        self.assertEqual(conf["state"], "FINAL_CONFIRMATION")

        reg = self.say(sk, "ശരി")
        self.assertEqual(reg["state"], "REGISTRATION_SUCCESS")
        self.assert_clean_spoken(reg)
        self.assertIn("ഔദ്യോഗിക", reg["reply_ml"])
        self.assertTrue("ടെസ്റ്റ്" in reg["reply_ml"] or "ഡെമോ" in reg["reply_ml"])
        self.assertNotIn("VK-", reg["reply_ml"])  # Spoken as Malayalam words, not 'VK hyphen' code
        self.assertIsNotNone(reg["complaint"])
        self.assertTrue(reg["complaint"]["reference_number"].startswith("VK-"))
        self.assertEqual(reg["complaint"]["is_official_kseb_ticket"], 0)
        self.assertEqual(reg["complaint"]["kind"], "consumer_complaint")
        self.assertEqual(self.count_table("complaints"), before_c + 1)

    def test_03_never_repeats_same_prompt_verbatim_on_confusion_in_multiple_states(self):
        probes = [
            ["ഹഹഹ വേറെ എന്തോ", "xyz random", "എന്തായാലും പറയൂ", "മനസ്സിലായില്ല", "എന്താ പറയുന്നേ", "എന്താ പറയുന്നേ", "മനസ്സിലായില്ല", "പറയൂക്കേ", "ശേഷം"],
        ]
        sk = self.new_sk()
        self.say(sk, "തെരുവ് വിളക്ക് കത്തുന്നില്ല")  # Group B slot:location
        spoken_hist = []
        for u in probes[0]:
            out = self.say(sk, u)
            self.assert_clean_spoken(out, 470)
            spoken_hist.append(out["reply_ml"])
        for a, b in zip(spoken_hist, spoken_hist[1:]):
            self.assertNotEqual(a, b, f"Bot repeated identical prompt on confusion: {b}")

        # In CONSUMER_ID_COLLECTION confusion sequence also never loops verbatim:
        sk2 = self.new_sk()
        self.say(sk2, "മീറ്റർ കത്തിപ്പോയി")
        h2 = [self.say(sk2, x)["reply_ml"] for x in ("എന്ത് പറയണം", "എന്ത് പറയണം", "മനസ്സിലായില്ല", "കേട്ടില്ല", "മീണ്ടും പറയൂ")]
        for a, b in zip(h2, h2[1:]):
            self.assertNotEqual(a, b)

    def test_04_group_b_streetlight_voice_location_without_cn(self):
        sk = self.new_sk()
        r = self.say(sk, "തെരുവ് വിളക്ക് കത്തുന്നില്ല")
        self.assertEqual(r["state"], "INFORMATION_COLLECTION")
        self.assertTrue(r["pending_question"].startswith("slot:location"))
        self.assertTrue(r["rule"]["allow_public_report"])
        self.assertFalse(r["rule"]["direct_registration_allowed"])
        self.assert_clean_spoken(r)

        r2 = self.say(sk, "ധർമ്മാടം റോഡിൽ പെരുന്ത്‌സ്റ്റാൻഡ് അടുത്ത് നമ്പർ 812")
        if r2["state"] != "FINAL_CONFIRMATION":
            self.assert_clean_spoken(r2)
            self.assertTrue(r2.get("pending_question") == "confirm_public_office")
            r2 = self.say(sk, "ധർമ്മാടം")
        self.assertEqual(r2["state"], "FINAL_CONFIRMATION")
        self.assert_clean_spoken(r2)
        reg = self.say(sk, "അതെ ശരിയാണ്")
        self.assertEqual(reg["state"], "REGISTRATION_SUCCESS", reg["reply_ml"])
        self.assertEqual(reg["complaint"]["kind"], "public_infrastructure_report")
        self.assertEqual(reg["complaint"]["is_official_kseb_ticket"], 0)
        self.assert_clean_spoken(reg)

    def test_05_guidance_voice_qna_no_urls_no_autosave_no_complaints_and_save_gd(self):
        before_comp = self.count_table("complaints")
        sk = self.new_sk()
        r_cat = self.say(sk, "ബിൽ പ്രശ്നം ഉണ്ട്")
        self.assertEqual(r_cat["state"], "CLASSIFICATION")
        self.assert_clean_spoken(r_cat, 360)
        self.assertNotIn("EXCESS BILL", r_cat["reply_ml"])  # Never read English subtype codes on phone!

        row = self.conn.execute(
            "SELECT s.id, s.category_id FROM complaint_subcategories s WHERE s.display_name_en='EXCESS BILL'"
        ).fetchone()
        r = engine.process_action(self.conn, sk, "choose_subcategory", int(row["id"]))
        self.assertEqual(r["state"], "DOCUMENT_GUIDANCE")
        self.assert_clean_spoken(r, 380)
        self.assertNotIn("EXCESS BILL", r["reply_ml"])
        self.assertIn("ഫീസ്", r["reply_ml"])
        # Full reference URLs live on the UI/test-monitor card — never read as URLs on phone:
        self.assertIsNotNone((r["ui_card"] or {}).get("portal_url") or (r["ui_card"] or {}).get("source_url"))
        self.assertEqual(self.count_table("complaints"), before_comp)
        self.assertEqual(self.count_table("guidance_records"), 0)

        for q in (
            "രേഖകൾ ഏതൊക്കെയാണ്?",
            "ഫീസ് എത്രയാണ്?",
            "ശരി ഫീസ് എത്രയാണ് പറയൂ",  # Contains 'ശരി' — must NOT be misread as save consent!
            "ഓൺലൈനായി അപേക്ഷിക്കാമോ?",
            "എത്ര ദിവസം കിട്ടും?",
        ):
            g = self.say(sk, q)
            self.assertEqual(g["state"], "DOCUMENT_GUIDANCE", f"Left guidance unexpectedly on {q!r}: {g['state']}")
            self.assertIsNone(g.get("guidance_record"))
            self.assert_clean_spoken(g, 380)
            self.assertNotIn("http", g["reply_ml"])
        self.assertEqual(self.count_table("guidance_records"), 0)
        self.assertEqual(self.count_table("complaints"), before_comp)

        gsave = self.say(sk, "ഗൈഡൻസ് കുറിപ്പ് സേവ് ചെയ്യൂ")
        self.assertEqual(gsave["state"], "CONVERSATION_COMPLETED")
        self.assert_clean_spoken(gsave)
        self.assertIsNotNone(gsave["guidance_record"])
        self.assertTrue(gsave["guidance_record"]["reference_number"].startswith("GD-"))
        self.assertIn("അപേക്ഷ", gsave["reply_ml"])
        self.assertEqual(self.count_table("complaints"), before_comp)  # 0 complaints ever in guidance flow

    def test_06_consent_guidance_spoken_without_english_codes_or_urls(self):
        for en in (
            "LINE DRAWN WITHOUT PRIOR CONSENT",
            "POLE ERECTED WITHOUT PRIOR CONSENT",
            "S/W DRAWN WITHOUT PRIOR CONSENT",
            "STREET LIGHT POSITION CHANGE",
        ):
            sk = self.new_sk()
            s_row = self.conn.execute("SELECT id FROM complaint_subcategories WHERE display_name_en=?", (en,)).fetchone()
            s_dict = dict(self.conn.execute("SELECT * FROM complaint_subcategories WHERE id=?", (int(s_row["id"]),)).fetchone())
            cat_db = dict(self.conn.execute("SELECT * FROM complaint_categories WHERE id=?", (int(s_dict["category_id"]),)).fetchone())
            rule = engine.get_rule_for_subcategory(self.conn, int(s_dict["id"]))
            session = engine.load_session_any(self.conn, sk)
            out = engine._enter_guidance(self.conn, session, cat_db, s_dict, rule)
            self.assertEqual(out["state"], "DOCUMENT_GUIDANCE")
            self.assert_clean_spoken(out, 390)
            self.assertNotIn(en, out["reply_ml"])

    def test_07_cat10_emergency_safety_lines_and_no_repeat_breaker_downgrade(self):
        before_c = self.count_table("complaints")
        sk = self.new_sk()
        self.say(sk, "മീറ്റർ കത്തിപ്പോയി")
        self.say(sk, "6699010000137")
        for u in ("ഷോക്ക് അടിച്ചു ഒരാൾ വീണുകിടക്കുന്നു", "ഇതൊക്കെ ശേഷം"):
            e = self.say(sk, u)
            self.assertEqual(e["state"], "HUMAN_ESCALATION")
            for num in ("9496010101", "112", "1912"):
                self.assertIn(num, e["reply_ml"])
            self.assertIn("മീറ്റർ", e["reply_ml"])
            self.assertIn("8", e["reply_ml"])
            self.assertIsNone(e["complaint"])
        self.assertEqual(self.count_table("complaints"), before_c)

    def test_08_cat11_hazard_by_voice_and_clean_spoken(self):
        sk = self.new_sk()
        r1 = self.say(sk, "ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം")
        self.assertEqual(r1["state"], "FOLLOW_UP")
        self.assertEqual(r1["pending_question"], "hazard_risk_check")
        self.assert_clean_spoken(r1)
        self.assertIn("പരിക്ക", r1["reply_ml"])

        r2 = self.say(sk, "ആരും പരിക്കില്ല")
        self.assertEqual(r2["state"], "INFORMATION_COLLECTION")
        self.assert_clean_spoken(r2)

        r3 = self.say(sk, "പേരാവൂർ ടൗൺ റോഡ് 993")
        if r3["state"] != "FINAL_CONFIRMATION" and r3["state"] != "REGISTRATION_SUCCESS":
            if r3.get("pending_question") == "confirm_public_office":
                r3 = self.say(sk, "പേരാവൂർ")
            elif r3.get("pending_question", "").startswith("slot:"):
                r3 = self.say(sk, "പേരാവൂർ മുഖ്യ റോഡിൽ 993")
        self.assertIn(r3["state"], ("FINAL_CONFIRMATION", "REGISTRATION_SUCCESS"), r3["reply_ml"])
        self.assert_clean_spoken(r3)
        if r3["state"] == "FINAL_CONFIRMATION":
            r3 = self.say(sk, "ശരി")
        self.assertEqual(r3["state"], "REGISTRATION_SUCCESS", r3["reply_ml"])
        self.assertEqual(r3["complaint"]["kind"], "hazard_report")
        self.assert_clean_spoken(r3)

    def test_09_clean_for_speech_and_bulbul_v3_call_params(self):
        txt = clean_for_speech(
            "Group A പരാതി — https://wss.kseb.in/selfservices/showAnonymousComplaint.do കാണുക, VK-01-000009 ഫോണിൽ ടൈപ്പ്."
        )
        self.assertNotIn("https://", txt)
        self.assertNotIn("wss.kseb.in", txt)
        self.assertNotIn("Group A", txt)

        # Simulate real Sarvam client SDK to verify synthesize sends bulbul:v3, ml-IN, valid speaker and clamped pace:
        gw = SarvamGateway(api_key="dummy-offline-test-key", force_mode="sarvam")
        captured = {}

        class FakeTts:
            def convert(self, **kw):
                captured.update(kw)
                return SimpleNamespace(audios=[base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEfmt ").decode()])

        fake_client = SimpleNamespace(text_to_speech=FakeTts())
        gw._client_instance = lambda: fake_client  # type: ignore[assignment]
        out = gw.synthesize("നമസ്കാരം https://wss.kseb.in/ KSEB കേൾക്കൂ.", voice="kavitha", pace=1.12)
        self.assertTrue(out["audio_b64"])
        self.assertFalse(out["simulated"])
        self.assertEqual(captured["model"], "bulbul:v3")
        self.assertEqual(captured["language_code"], "ml-IN")
        self.assertEqual(captured["speaker"], "kavitha")
        self.assertAlmostEqual(captured["pace"], 1.12, places=2)
        self.assertTrue(captured["enable_preprocessing"])
        self.assertNotIn("wss.kseb.in", captured["text"])

        # Clamp pace to Bulbul's 0.5..2.0 safe bounds and fallback invalid speaker to DEFAULT_TTS_VOICE:
        gw.synthesize("പരിശോധന", voice="not-a-speaker", pace=9.5)
        self.assertEqual(captured["pace"], 2.0)
        self.assertEqual(captured["speaker"], "shubh")

    def test_10_speak_small_num_ml_natural_reference_reading(self):
        self.assertEqual(speak_small_num_ml(1), "ഒന്ന്")
        self.assertEqual(speak_small_num_ml(12), "പന്ത്രണ്ട്")
        self.assertEqual(speak_small_num_ml(18), "പതിനെട്ട്")
        self.assertEqual(speak_small_num_ml(19), "പത്തൊൻപത്")
        self.assertEqual(speak_small_num_ml(21), "ഇരുപത്തി ഒന്ന്")
        self.assertEqual(speak_small_num_ml(100), "നൂറ്")
        self.assertEqual(speak_small_num_ml(101), "നൂറ്റി ഒന്ന്")


    def test_12_mid_call_topic_switch_from_pre_cn_still_respects_group_b_locks(self):
        sk = self.new_sk()
        r0 = self.say(sk, "വീട്ടിൽ ലൈറ്റ് പോയി")
        self.assertEqual(r0["state"], "CONSUMER_ID_COLLECTION")
        self.assert_clean_spoken(r0)

        # Caller changes their mind before giving consumer number -> Group B public street light flow:
        r1 = self.say(sk, "തെരുവ് വിളക്ക് കത്തുന്നില്ല")
        self.assertEqual(r1["state"], "INFORMATION_COLLECTION")
        self.assertTrue(r1["pending_question"].startswith("slot:location"))
        self.assertTrue(r1["rule"]["allow_public_report"])
        self.assertFalse(r1["rule"]["consumer_number_required"])
        self.assert_clean_spoken(r1)

        r2 = self.say(sk, "ധർമ്മാടം റോഡിൽ നൂറ്റി മൂന്ന് റോഡിൽ")
        self.assertIn(r2["state"], ("FINAL_CONFIRMATION", "INFORMATION_COLLECTION"), r2["reply_ml"])
        self.assert_clean_spoken(r2)
        r3 = self.say(sk, "ധർമ്മാടം")
        if r3["state"] != "FINAL_CONFIRMATION" and r3["state"] != "REGISTRATION_SUCCESS":
            r3 = r2 if r2["state"] == "FINAL_CONFIRMATION" else self.say(sk, "ധർമ്മാടം റോഡിൽ")
        self.assertIn(r3["state"], ("FINAL_CONFIRMATION", "REGISTRATION_SUCCESS"), f"{r3['state']}: {r3['reply_ml']}")
        reg = self.say(sk, "ശരി") if r3["state"] == "FINAL_CONFIRMATION" else r3
        self.assertEqual(reg["state"], "REGISTRATION_SUCCESS", reg["reply_ml"])
        self.assertEqual(reg["complaint"]["kind"], "public_infrastructure_report")
        self.assertEqual(reg["complaint"]["is_official_kseb_ticket"], 0)
        self.assert_clean_spoken(reg)

    def test_13_emergency_greeting_and_repeat_stay_safety_focused(self):
        sk = self.new_sk()
        e = self.say(sk, "ഷോക്ക് അടിച്ചു ഒരാൾ വീണുകിടക്കുന്നു")
        self.assertEqual(e["state"], "HUMAN_ESCALATION")
        for u in ("ഹലോ", "കേട്ടില്ല", "വീണ്ടും പറയൂ", "നമസ്കാരം"):
            r = self.say(sk, u)
            self.assertEqual(r["state"], "HUMAN_ESCALATION")
            self.assertIsNone(r["complaint"])
            self.assertFalse(r["is_verified"])
            self.assert_clean_spoken(r, 330)
            self.assertIn("മീറ്റർ", r["reply_ml"])
            self.assertTrue("9496010101" in r["reply_ml"] or "112" in r["reply_ml"] or "1912" in r["reply_ml"])


class VoiceHttpMockHonestyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "voice_http.sqlite3"
        bootstrap_database(cls.db_path, with_auth=False)
        cls.srv = create_http_server("0.0.0.0", 0, db_path=cls.db_path, ai_gateway=SarvamGateway(force_mode="mock"))
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.thread.join(timeout=3)
        cls.tmp.cleanup()

    def req(self, method, path, body=None):
        data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
        headers = {"Content-Type": "application/json"} if data else {}
        rq = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(rq, timeout=20) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_11_http_voice_turn_empty_mic_never_fakes_transcript_or_audio_and_speaks_retry(self):
        st, start = self.req("POST", "/api/session/start", {"wantAudio": True})
        self.assertEqual(st, 200)
        self.assertEqual(start["audio_b64"], "")  # Mock TTS never fakes audio bytes
        self.assertIn("നമസ്കാരം", start["reply_ml"])
        self.assertNotIn("ടൈപ്പ്", start["reply_ml"])

        sk = start["session_key"]
        for k in range(2):
            st, r = self.req("POST", "/api/voice/turn", {
                "session_key": sk, "audio": "", "wantAudio": True,
            })
            self.assertEqual(st, 200)
            self.assertEqual(r["transcript"], "")  # Mock STT never invents a caller transcript
            self.assertTrue(r["stt"]["simulated"])
            self.assertEqual(r["audio_b64"], "")  # Mock TTS honest even when wantAudio=True
            self.assertTrue(r.get("stt_note_ml"))
            self.assertIn("SARVAM_API_KEY", r["stt_note_ml"])
            for bad in ("ടൈപ്പ് ചെയ്യൂ", "സ്ക്രീനിൽ", "Group A"):
                self.assertNotIn(bad, r["reply_ml"])

        # Explicit simulated caller phrase through /api/voice/turn is labelled simulated in stt:
        st, sim = self.req("POST", "/api/voice/turn", {
            "session_key": sk, "simulate": True,
            "mock_transcript": "ബിൽ പ്രശ്നം ഉണ്ട്", "wantAudio": False,
        })
        self.assertEqual(st, 200)
        self.assertEqual(sim["transcript"], "ബിൽ പ്രശ്നം ഉണ്ട്")
        self.assertTrue(sim["stt"]["simulated"])
        self.assertNotIn("ടൈപ്പ്", sim["reply_ml"])


if __name__ == "__main__":
    unittest.main()
