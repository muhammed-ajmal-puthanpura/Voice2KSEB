"""LLM-first classification tests using an OFFLINE simulated Sarvam `chat.completions` endpoint.

Proves `sarvam-105b-conversations` is connected as the primary classifier in Live Sarvam mode,
handles Malayalam sentences that failed keyword classification, never bypasses Master Mapping /
emergency locks, never runs LLM in Mock mode, and falls back honestly on LLM errors.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from kseb_platform import engine
from kseb_platform.ai import SarvamGateway
from kseb_platform.llm_classifier import LLM_MODEL, build_catalogue_text
from kseb_platform.classifier import classify as kw_classify, load_taxonomy
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database


class FakeChatEndpoint:
    """Simulates `client.chat.completions` returning `sarvam-105b-conversations` JSON responses."""

    def __init__(self, responder):
        self.responder = responder
        self.calls: list[dict] = []

    def completions(self, **kw):
        self.calls.append(kw)
        # Mirror real Sarvam contract assertions on every live LLM classification call:
        assert kw.get("model") == "sarvam-105b-conversations", f"Wrong LLM model: {kw.get('model')}"
        assert kw.get("response_format") == {"type": "json_object"}, f"Expected json_object response_format: {kw}"
        out = self.responder(kw, len(self.calls))
        if isinstance(out, str):
            content = out
        elif out is None:
            content = "Sorry, I cannot help."  # Non-JSON model response to test parser resilience
        else:
            content = json.dumps(out, ensure_ascii=False)
        msg = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def make_fake_ai(mode: str = "sarvam", responder=None) -> tuple[SarvamGateway, FakeChatEndpoint]:
    gw = SarvamGateway(api_key="offline-test-key-123", force_mode=mode)
    fake = FakeChatEndpoint(responder or (lambda kw, n: {"category_id": None, "subcategory_id": None}))

    class FakeClient:
        chat = fake

    # Bind `chat` onto instance (SimpleNamespace with attribute chat = fake):
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=fake.completions))
    gw._client_instance = lambda: fake_client  # type: ignore[method-assign]
    return gw, fake


class LlmClassifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "llm_test.sqlite3"
        bootstrap_database(self.db, with_auth=False)
        self.conn = connect(self.db)
        self.tax = load_taxonomy(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def new_session(self) -> str:
        return engine.create_session(self.conn)["session_key"]

    def sub_id(self, en: str) -> int:
        r = self.conn.execute("SELECT id FROM complaint_subcategories WHERE display_name_en=?", (en,)).fetchone()
        return int(r["id"])

    def test_13_local_ollama_llm_opt_in_and_sarvam_stays_primary(self):
        import os

        from kseb_platform.llm_classifier import llm_classification_enabled

        sid = self.sub_id("NO POWER")
        prev_local = os.environ.get("KSEB_LOCAL_LLM")
        prev_model = os.environ.get("KSEB_OLLAMA_MODEL")
        os.environ["KSEB_LOCAL_LLM"] = "1"
        os.environ.pop("KSEB_OLLAMA_MODEL", None)
        try:
            def fake_ollama(messages):
                return json.dumps({
                    "category_id": 1, "subcategory_id": sid,
                    "confidence": 0.9, "is_immediate_emergency": False,
                })

            # Sarvam absent (mock) + KSEB_LOCAL_LLM=1 -> local Ollama classifies, labelled honestly:
            gw, _fake = make_fake_ai("mock")
            gw._ollama_chat_content = fake_ollama  # type: ignore[method-assign]
            self.assertTrue(llm_classification_enabled(gw))
            h = gw.health()
            self.assertTrue(h["local_llm_enabled"])
            self.assertEqual(h["local_llm_model"], "ollama:qwen3:4b")
            self.assertEqual(h["classifier_label"], "ollama:qwen3:4b")
            pick = gw.llm_classify_issue(
                "വീട്ടിൽ കറന്റ് ഇല്ല", catalogue_text="cat",
                allowed_category_ids=[1], allowed_subcategory_ids=[sid],
            )
            self.assertIsNotNone(pick)
            self.assertEqual((pick["category_id"], pick["subcategory_id"]), (1, sid))
            self.assertEqual(pick["provider"], "ollama:qwen3:4b")

            # Sarvam configured -> Sarvam stays PRIMARY; Ollama not called on success:
            gw2, fake2 = make_fake_ai(
                "sarvam",
                lambda kw, n: {"category_id": 1, "subcategory_id": sid, "confidence": 0.95, "is_immediate_emergency": False},
            )
            def _boom(messages):
                raise AssertionError("Ollama called while Sarvam succeeded")
            gw2._ollama_chat_content = _boom  # type: ignore[method-assign]
            pick2 = gw2.llm_classify_issue(
                "വീട്ടിൽ കറന്റ് ഇല്ല", catalogue_text="cat",
                allowed_category_ids=[1], allowed_subcategory_ids=[sid],
            )
            self.assertIsNotNone(pick2)
            self.assertEqual(pick2["provider"], LLM_MODEL)
            self.assertGreaterEqual(len(fake2.calls), 1)

            # Sarvam call fails -> Ollama fallback (labelled) instead of breaking the call:
            gw3, _fake3 = make_fake_ai("sarvam")
            def _boom_client(**kw):
                raise RuntimeError("network down (simulated)")
            gw3._client_instance = lambda: SimpleNamespace(  # type: ignore[method-assign]
                chat=SimpleNamespace(completions=_boom_client)
            )
            gw3._ollama_chat_content = fake_ollama  # type: ignore[method-assign]
            pick3 = gw3.llm_classify_issue(
                "വീട്ടിൽ കറന്റ് ഇല്ല", catalogue_text="cat",
                allowed_category_ids=[1], allowed_subcategory_ids=[sid],
            )
            self.assertIsNotNone(pick3)
            self.assertEqual(pick3["provider"], "ollama:qwen3:4b")
        finally:
            if prev_local is None:
                os.environ.pop("KSEB_LOCAL_LLM", None)
            else:
                os.environ["KSEB_LOCAL_LLM"] = prev_local
            if prev_model is None:
                os.environ.pop("KSEB_OLLAMA_MODEL", None)
            else:
                os.environ["KSEB_OLLAMA_MODEL"] = prev_model

    def test_01_catalogue_contains_all_90_subs_and_19_cats_in_compact_prompt(self):
        cat_txt = build_catalogue_text(self.tax, self.conn)
        self.assertLess(len(cat_txt), 30000)  # Well inside 32K context of sarvam-105b-conversations
        for c in self.tax["categories"]:
            self.assertIn(f"category_id={c['id']}", cat_txt)
        for s in self.tax["subs"]:
            self.assertIn(f"subcategory_id={s['id']}", cat_txt)
        self.assertIn("OWNERSHIP CHANGE", cat_txt)
        self.assertIn("മീറ്റർ", cat_txt)
        self.assertTrue(any("\u0d00" <= ch <= "\u0d7f" for ch in cat_txt))

    def test_02_llm_handles_real_spoken_malayalam_where_keyword_classifier_failed(self):
        # Sanity: plain keyword classify returns ambiguous for these Malayalam phrases (that's what the user complained about!):
        kw_probe = kw_classify("ഇവിടെ മൂന്ന് ദിവസമായി കറന്റ് വന്നിട്ടില്ല", self.tax)
        self.assertTrue(kw_probe.get("ambiguous"), "Probe phrase unexpectedly solved by keywords — pick another")

        sid_nopower = self.sub_id("NO POWER")
        sid_single = self.sub_id("NO POWER SINGLE PHASE")

        def responder(kw, n):
            u = kw["messages"][-1]["content"]
            if "ഇവിടെ മൂന്ന് ദിവസമായി കറന്റ് വന്നിട്ടില്ല" in u:
                return {"category_id": 1, "subcategory_id": sid_nopower, "confidence": 0.97, "is_immediate_emergency": False}
            if "വീട്ടിലെ ഫേസ് ഒന്ന് പോയി മറ്റൊന്ന് ഉണ്ട്" in u:
                return {"category_id": 1, "subcategory_id": sid_single, "confidence": 0.96, "is_immediate_emergency": False}
            return {"category_id": None, "subcategory_id": None}

        gw, fake = make_fake_ai("sarvam", responder)

        sk1 = self.new_session()
        r1 = engine.process_user_turn(self.conn, sk1, "ഇവിടെ മൂന്ന് ദിവസമായി കറന്റ് വന്നിട്ടില്ല", ai=gw)
        self.assertEqual(r1["state"], "CONSUMER_ID_COLLECTION", r1["reply_ml"])
        self.assertEqual(r1["subcategory"]["display_name_en"], "NO POWER")
        self.assertEqual(r1["classifier_provider"], "sarvam-105b-conversations")

        sk2 = self.new_session()
        r2 = engine.process_user_turn(self.conn, sk2, "വീട്ടിലെ ഫേസ് ഒന്ന് പോയി മറ്റൊന്ന് ഉണ്ട്", ai=gw)
        self.assertEqual(r2["subcategory"]["display_name_en"], "NO POWER SINGLE PHASE")
        self.assertEqual(r2["state"], "CONSUMER_ID_COLLECTION")
        self.assertEqual(r2["classifier_provider"], "sarvam-105b-conversations")
        self.assertGreaterEqual(len(fake.calls), 2)

    def test_03_llm_routes_ownership_application_to_guidance_never_complaint(self):
        sid_own = self.sub_id("OWNERSHIP CHANGE")
        sid_newconn = self.sub_id("NEW CONNECTION")

        def responder(kw, n):
            u = kw["messages"][-1]["content"]
            if "വീട് വാങ്ങിയിട്ട്" in u:
                return {"category_id": 13, "subcategory_id": sid_own, "confidence": 0.98, "is_immediate_emergency": False}
            if "പുതിയ വീട് പണിഞ്ഞതാ" in u:
                return {"category_id": 14, "subcategory_id": sid_newconn, "confidence": 0.95, "is_immediate_emergency": False}
            return {"category_id": None, "subcategory_id": None}

        gw, _ = make_fake_ai("sarvam", responder)
        before_c = int(self.conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0])

        sk = self.new_session()
        r1 = engine.process_user_turn(self.conn, sk, "നമ്മൾ വീട് വാങ്ങിയിട്ട് കണക്ഷന്റെ പേര് ഇപ്പോഴും മുമ്പ് ഉടമയ്ക്കാണ്", ai=gw)
        self.assertEqual(r1["state"], "DOCUMENT_GUIDANCE")
        self.assertEqual(r1["subcategory"]["display_name_en"], "OWNERSHIP CHANGE")
        self.assertEqual(r1["ui_card"]["type"], "guidance")
        self.assertIsNone(r1["complaint"])
        self.assertTrue(len(r1["reply_ml"]) > 20)

        # New connection application for a newly built house -> cat 14 guidance (NOT cat 1 NO POWER fault!)
        sk2 = self.new_session()
        r2 = engine.process_user_turn(self.conn, sk2, "പുതിയ വീട് പണിഞ്ഞതാ അവിടെ വൈദ്യുതി കണക്ഷൻ വേണം", ai=gw)
        self.assertEqual(r2["state"], "DOCUMENT_GUIDANCE")
        self.assertEqual(r2["subcategory"]["display_name_en"], "NEW CONNECTION")

        after_c = int(self.conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0])
        self.assertEqual(after_c, before_c)  # Zero complaints created in guidance flows!

    def test_04_llm_routes_public_pole_leaning_group_b_without_consumer_number(self):
        sid_lean = self.sub_id("POLE LEANING /SLANTED")
        gw, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 3, "subcategory_id": sid_lean, "confidence": 0.97, "is_immediate_emergency": False})
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "കാറ്റത്തിൽ പോൾ ഒത്തിരി ചായ്ന്നു കിടക്കുന്നു", ai=gw)
        self.assertEqual(r["state"], "INFORMATION_COLLECTION", r["reply_ml"])
        self.assertEqual(r["subcategory"]["display_name_en"], "POLE LEANING /SLANTED")
        self.assertTrue(r["pending_question"].startswith("slot:location"))
        self.assertFalse(r["rule"]["consumer_number_required"])
        self.assertTrue(r["rule"]["allow_public_report"])

    def test_05_llm_uncertain_sub_keeps_choose_subcategory_never_guesses(self):
        gw, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 12, "subcategory_id": None, "confidence": 0.55, "is_immediate_emergency": False})
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "ബിൽ കാര്യത്തിലാണ് എന്തോ പറയാൻ തോന്നുന്നു", ai=gw)
        self.assertEqual(r["state"], "CLASSIFICATION")
        self.assertEqual(r["pending_question"], "choose_subcategory")
        self.assertIsNone(r["subcategory"])
        self.assertEqual(len(r["ui_card"]["subcategories"]), 8)
        self.assertEqual(r["category"]["ordinal"], 12)
        self.assertEqual(r["classifier_provider"], "sarvam-105b-conversations")

    def test_06_llm_answers_followup_subtype_question_by_meaning(self):
        sid_excess = self.sub_id("EXCESS BILL")

        # `llm_disambiguate_choice` puts candidates under unique heading "Subcategories (Malayalam meaning + official name)":
        def responder2(kw, n):
            sys_p = kw["messages"][0]["content"]
            if "Subcategories (Malayalam meaning + official name)" in sys_p:
                return {"category_id": 12, "subcategory_id": sid_excess}
            return {"category_id": 12, "subcategory_id": None, "is_immediate_emergency": False}

        gw, fake = make_fake_ai("sarvam", responder2)
        sk = self.new_session()
        r0 = engine.process_user_turn(self.conn, sk, "ബിൽ പ്രശ്നം ഉണ്ട്", ai=gw)
        self.assertEqual(r0["state"], "CLASSIFICATION")
        self.assertEqual(r0["pending_question"], "choose_subcategory")

        r1 = engine.process_user_turn(self.conn, sk, "ശരിയതാ പറഞ്ഞത് പോലെ തുക ഒരുപാട് വർദ്ധിച്ചിട്ടുണ്ട്", ai=gw)
        self.assertEqual(r1["state"], "DOCUMENT_GUIDANCE", r1["reply_ml"])
        self.assertEqual(r1["subcategory"]["display_name_en"], "EXCESS BILL")
        self.assertEqual(r1["classifier_provider"], "sarvam-105b-conversations")

    def test_07_master_mapping_locks_hold_even_if_llm_returns_bad_combos(self):
        # A) Cross-mismatched sub from cat 1 sent along with cat 12 category -> NEVER cross-binds!
        sid_no_power = self.sub_id("NO POWER")  # belongs to cat 1, NOT cat 12!
        gw, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 12, "subcategory_id": sid_no_power, "confidence": 0.9})
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "ബിൽ പ്രശ്നം പറയാൻ വന്നതാണ്", ai=gw)
        self.assertNotEqual(r["subcategory"] and r["subcategory"]["display_name_en"], "NO POWER")
        self.assertEqual(r["state"], "CLASSIFICATION")

        # B) LLM chooses cat 11 hazard -> STILL requires hazard_risk_check confirmation before any hazard ticket!
        sid_cat11 = int(next(s for s in self.tax["subs_by_cat"][11] if s["is_placeholder"])["id"])
        gw11, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 11, "subcategory_id": sid_cat11, "confidence": 0.9})
        sk2 = self.new_session()
        r2 = engine.process_user_turn(self.conn, sk2, "ഇവിടെ ഒരു പ്രശ്നം ഉണ്ട് പറയാൻ", ai=gw11)
        self.assertEqual(r2["state"], "FOLLOW_UP")
        self.assertEqual(r2["pending_question"], "hazard_risk_check")
        self.assertIsNone(r2["complaint"])

    def test_08_emergency_guard_overrides_llm_and_never_calls_llm(self):
        gw, fake = make_fake_ai("sarvam", lambda kw, n: {"category_id": 11, "subcategory_id": None, "is_immediate_emergency": False})
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "ഷോക്ക് അടിച്ചു ഒരാൾ വീണുകിടക്കുന്നു", ai=gw)
        self.assertEqual(r["state"], "HUMAN_ESCALATION")
        self.assertIsNone(r["complaint"])
        self.assertEqual(r["classifier_provider"], "deterministic_emergency_guard")
        self.assertEqual(len(fake.calls), 0, "LLM was called for acute emergency — hard emergency guard must run first!")

        # Also if LLM itself marks is_immediate_emergency=True on non-keyword text, it routes to emergency with 0 complaints:
        gw2, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 11, "subcategory_id": None, "is_immediate_emergency": True, "confidence": 0.95})
        sk2 = self.new_session()
        r2 = engine.process_user_turn(self.conn, sk2, "ഒരു പേര് പറയുന്നു കഴിയുന്ന പ്രശ്നം", ai=gw2)
        self.assertEqual(r2["state"], "HUMAN_ESCALATION")
        self.assertIsNone(r2["complaint"])

    def test_09_mock_mode_never_calls_llm_and_reports_keyword_provider(self):
        gw, fake = make_fake_ai("mock", lambda kw, n: (_ for _ in ()).throw(RuntimeError("Mock must never call LLM!")))
        self.assertFalse(gw.health()["llm_classifier_enabled"])
        self.assertEqual(gw.health()["classifier_label"], "keyword_rules")

        sk = self.new_session()
        # Ordinary clear keyword phrase works offline in Mock mode via keyword rules:
        r = engine.process_user_turn(self.conn, sk, "വീട്ടിൽ കറന്റില്ല", ai=gw)
        self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION")
        self.assertEqual(r["classifier_provider"], "keyword_rules")
        self.assertEqual(len(fake.calls), 0)
        # llm_disambiguate_choice still returns None in mock (test_ai_honesty lock):
        self.assertIsNone(gw.llm_disambiguate_choice("ബിൽ", allowed_category_ids=[12], allowed_subcategory_ids=[44], candidates_context="x"))

    def test_10_llm_api_failure_or_hallucinated_cat_falls_back_honestly(self):
        # A) Network / 401 error in chat.completions:
        def boom(**kw):
            raise RuntimeError("401 Invalid subscription key")

        gw = SarvamGateway(api_key="bad-key", force_mode="sarvam")
        gw._client_instance = lambda: SimpleNamespace(chat=SimpleNamespace(completions=boom))  # type: ignore[method-assign]
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "വീട്ടിൽ കറന്റില്ല", ai=gw)
        self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION")  # Keyword rules saved the conversation!
        self.assertEqual(r["classifier_provider"], "keyword_fallback_after_llm_error")
        self.assertIn("401", r.get("llm_error_note", ""))

        # B) Hallucinated category_id outside 1..19 allowed IDs:
        gw2, _ = make_fake_ai("sarvam", lambda kw, n: {"category_id": 999, "subcategory_id": None})
        sk2 = self.new_session()
        r2 = engine.process_user_turn(self.conn, sk2, "വീട്ടിൽ കറന്റില്ല", ai=gw2)
        self.assertEqual(r2["state"], "CONSUMER_ID_COLLECTION")
        self.assertEqual(r2["classifier_provider"], "keyword_fallback_after_llm_error")
        self.assertNotEqual(r2.get("category") and r2["category"].get("id"), 999)

    def test_11_llm_unclear_conversation_does_not_hallucinate_keyword_category(self):
        # Caller makes small talk that keyword rules might match weird words in — LLM returns category_id null -> gentle phone question:
        gw, fake = make_fake_ai("sarvam", lambda kw, n: {"category_id": None, "subcategory_id": None, "confidence": 0.1, "is_immediate_emergency": False})
        sk = self.new_session()
        r = engine.process_user_turn(self.conn, sk, "നമസ്കാരം സാറേ എങ്ങനെയുണ്ട്", ai=gw)
        self.assertIn(r["state"], ("ISSUE_IDENTIFICATION", "CLASSIFICATION"))
        self.assertIsNone(r["complaint"])
        self.assertNotEqual(r["state"], "CONSUMER_ID_COLLECTION")
        self.assertEqual(r["classifier_provider"], "sarvam-105b-conversations")
        self.assertTrue(r["reply_ml"])

    def test_12_kseb_llm_classify_zero_env_switch_disables_llm_cleanly(self):
        import os
        from unittest.mock import patch
        gw, fake = make_fake_ai("sarvam", lambda kw, n: (_ for _ in ()).throw(AssertionError("LLM disabled!")))
        with patch.dict(os.environ, {"KSEB_LLM_CLASSIFY": "0"}):
            self.assertFalse(gw.health()["llm_classifier_enabled"])
            sk = self.new_session()
            r = engine.process_user_turn(self.conn, sk, "വീട്ടിൽ കറന്റില്ല", ai=gw)
            self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION")
            self.assertEqual(r["classifier_provider"], "keyword_rules")
            self.assertEqual(len(fake.calls), 0)


class LlmSdkWireContractTests(unittest.TestCase):
    """Drive the REAL `sarvamai` Python package with an in-memory HTTP response (no network) to
    prove our call signature, JSON body (`sarvam-105b-conversations` + `json_object`), auth header,
    and response-object parsing match Sarvam's official SDK exactly."""

    def test_real_sarvam_sdk_sends_expected_http_request_and_parses_response(self):
        try:
            import httpx
            import sarvamai  # noqa: F401
        except ImportError:
            self.skipTest("sarvamai SDK not installed in this environment (install requirements-sarvam.txt on live machine)")

        captured: list[dict] = []

        def fake_request(self_http, method, url, **kwargs):
            captured.append({"method": method, "url": str(url), "headers": dict(kwargs.get("headers") or {}), "json": kwargs.get("json")})
            return httpx.Response(
                200,
                request=httpx.Request(method, url),
                json={
                    "id": "chatcmpl-offline-check",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": LLM_MODEL,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": '{"category_id": 13, "subcategory_id": 52, "confidence": 0.97}'},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 600, "completion_tokens": 20, "total_tokens": 620},
                },
            )

        orig_req = httpx.Client.request
        httpx.Client.request = fake_request
        try:
            gw = SarvamGateway(api_key="sk_test_offline_not_real", force_mode="sarvam")
            out = gw.llm_classify_issue(
                "പേര് മാറ്റണം",
                catalogue_text="category_id=13 subcategory_id=52 OWNERSHIP CHANGE",
                allowed_category_ids=list(range(1, 20)),
                allowed_subcategory_ids=[52],
            )
        finally:
            httpx.Client.request = orig_req

        self.assertEqual(out["category_id"], 13)
        self.assertEqual(out["subcategory_id"], 52)
        self.assertEqual(out["provider"], LLM_MODEL)
        self.assertIsNone(gw.last_llm_error)
        self.assertEqual(len(captured), 1)
        self.assertTrue(captured[0]["url"].endswith("/v1/chat/completions"), captured[0]["url"])
        self.assertTrue(any(k.lower() == "api-subscription-key" for k in captured[0]["headers"]))
        j = captured[0]["json"]
        self.assertEqual(j["model"], "sarvam-105b-conversations")
        self.assertEqual(j["response_format"], {"type": "json_object"})
        self.assertEqual(j["temperature"], 0.0)


if __name__ == "__main__":
    unittest.main()
