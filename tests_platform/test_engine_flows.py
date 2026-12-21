"""Backend 13-state conversation machine tests — all flows on fresh temp SQLite DBs."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from kseb_platform import complaints, engine, workflow
from kseb_platform.ai import SarvamGateway
from kseb_platform.procedures import CONSENT_POSITION_NOTE_ML, FEE_UNVERIFIED_TEXT
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database

CONSENT_4 = [
    "LINE DRAWN WITHOUT PRIOR CONSENT",
    "POLE ERECTED WITHOUT PRIOR CONSENT",
    "S/W DRAWN WITHOUT PRIOR CONSENT",
    "STREET LIGHT POSITION CHANGE",
]


class EngineFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "engine.sqlite3"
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

    def count_complaints(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]

    # ------------------------------------------------------------------
    def test_01_group_a_full_flow_verification_privacy_and_duplicate_block(self):
        sk = self.new_sk()
        r = self.say(sk, "വീട്ടിൽ കറന്റില്ല")
        self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION")
        self.assertIsNone(r["consumer"])
        self.assertTrue(r["rule"]["consumer_number_required"])

        # 5-digit wrong number -> stays in ID collection
        r5 = self.say(sk, "12345")
        self.assertEqual(r5["state"], "CONSUMER_ID_COLLECTION")
        self.assertIsNone(r5["consumer"])

        # Valid 13-digit number alone NEVER reveals name/address
        r13 = self.say(sk, "6699010000137")
        self.assertEqual(r13["state"], "CONSUMER_VERIFICATION")
        self.assertIsNone(r13["consumer"])
        whole_json = json.dumps(r13, ensure_ascii=False)
        self.assertNotIn("സജീവൻ", whole_json)
        self.assertNotIn("വീട് നം 11", whole_json)

        # Wrong name rejected — stays unverified
        rw = self.say(sk, "രാമഭദ്രൻ നായർ")
        self.assertFalse(rw["is_verified"])
        self.assertNotIn("സജീവൻ", json.dumps(rw, ensure_ascii=False))

        # Real demo name_ml from demo fixtures -> matched, asks caller to confirm connection
        rname = self.say(sk, "സജീവൻ കെ.")
        self.assertFalse(rname["is_verified"])
        self.assertIn(rname["pending_question"], ("confirm_connection", "identity_match", "consumer_identity_detail"))
        self.assertIn("സജീവൻ", rname["reply_ml"])
        self.assertIn("SIMULATED", json.dumps(rname["ui_card"], ensure_ascii=False).upper())

        # Caller confirms connection
        rconf = self.say(sk, "അതെ ശരിയാണ്")
        self.assertTrue(rconf["is_verified"])
        self.assertTrue(rconf["caller_confirmed_connection"])
        self.assertEqual(rconf["state"], "INFORMATION_COLLECTION")

        # Slot outage_scope -> FINAL_CONFIRMATION (skips already-given info)
        rslot = self.say(sk, "ഇത് വീട്ടിൽ മാത്രമാണ്")
        self.assertEqual(rslot["state"], "FINAL_CONFIRMATION", rslot["reply_ml"])
        self.assertEqual(rslot["ui_card"]["type"], "final_confirmation")

        rfin = self.say(sk, "ശരി")
        self.assertEqual(rfin["state"], "REGISTRATION_SUCCESS", rfin["reply_ml"])
        c = rfin["complaint"]
        self.assertEqual(c["kind"], "consumer_complaint")
        self.assertEqual(c["section_office_id"], 1)  # consumer's own section_office_id (FICTIONAL)
        self.assertEqual(c["status"], "Registered")
        self.assertEqual(c["is_official_kseb_ticket"], 0)
        self.assertEqual(c["priority_is_proposed"], 1)
        self.assertTrue(c["reference_number"].startswith("VK-01-"))
        self.assertIn("ഔദ്യോഗിക", rfin["reply_ml"])
        hist = self.conn.execute("SELECT * FROM complaint_status_history WHERE complaint_id=?", (c["id"],)).fetchall()
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["new_status"], "Registered")

        # Second session, SAME consumer & SAME category within 24h -> duplicate blocked, 0 new rows
        before = self.count_complaints()
        sk2 = self.new_sk()
        self.say(sk2, "വീട്ടിൽ കറന്റില്ല")
        self.say(sk2, "6699010000137")
        self.say(sk2, "സജീവൻ കെ.")
        self.say(sk2, "അതെ ശരിയാണ്")
        rd = self.say(sk2, "എല്ലാവർക്കും ഉണ്ട്")  # area / neighbours affected
        if rd["state"] != "FINAL_CONFIRMATION":
            rd = self.say(sk2, "ഇത് വീട്ടിൽ മാത്രമാണ്")
        # Drive readiness -> confirm attempt must NOT create second open row for same consumer+category
        self.say(sk2, "ശരി")
        self.assertEqual(self.count_complaints(), before)

    def test_02_group_b_public_infrastructure_no_consumer_number_keyword_office(self):
        sk = self.new_sk()
        r = self.say(sk, "തെരുവ് വിളക്ക് കത്തുന്നില്ല, കത്തുന്നതുമില്ല")
        self.assertNotEqual(r["state"], "CONSUMER_ID_COLLECTION")
        self.assertFalse(r["rule"]["consumer_number_required"])
        self.assertEqual(r["state"], "INFORMATION_COLLECTION")
        self.assertEqual(r["pending_question"], "slot:location")
        # It must NOT store the problem sentence as a location value silently to finish:
        self.assertNotEqual(r["slots"].get("location"), "തെരുവ് വിളക്ക് കത്തുന്നില്ല, കത്തുന്നതുമില്ല")

        r2 = self.say(sk, "ധർമ്മാടം റോഡിൽ")
        self.assertEqual(r2["state"], "FINAL_CONFIRMATION")
        self.assertEqual(r2["assigned_office"]["id"], 2)  # Dharmadam -> FIC-02 (not random)
        self.assertEqual(r2["assigned_office"]["is_fictional"], 1)

        r3 = self.say(sk, "ശരി")
        self.assertEqual(r3["state"], "REGISTRATION_SUCCESS")
        c = r3["complaint"]
        self.assertEqual(c["kind"], "public_infrastructure_report")
        self.assertIsNone(c["consumer_id"])
        self.assertFalse(c["consumer_number"])
        self.assertEqual(c["section_office_id"], 2)
        self.assertEqual(c["is_official_kseb_ticket"], 0)
        # CHECK constraint on is_official_kseb_ticket=0 in SQLite:
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE complaints SET is_official_kseb_ticket=1 WHERE id=?", (c["id"],))
        self.conn.rollback()

    def test_03_cat11_non_immediate_hazard_and_office_picker_not_random(self):
        sk = self.new_sk()
        r1 = self.say(sk, "ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം")
        self.assertEqual(r1["state"], "FOLLOW_UP")
        self.assertEqual(r1["pending_question"], "hazard_risk_check")
        self.assertEqual(self.count_complaints(), 0)

        # Explicit confirmation nobody injured / not at risk:
        r2 = self.say(sk, "ആരും പരിക്കില്ല")
        self.assertNotEqual(r2["state"], "DOCUMENT_GUIDANCE")
        self.assertEqual(r2["state"], "INFORMATION_COLLECTION")
        self.assertTrue(r2["slots"].get("hazard_non_immediate"))

        # Location given that does not match keywords -> explicit FICTIONAL office choice (never random)
        r3 = self.say(sk, "കൂവളമണ്ട് പുതിയ പാലത്തിന്റെ അടുത്ത്")
        self.assertEqual(r3["state"], "INFORMATION_COLLECTION")
        self.assertIn(r3["pending_question"], ("confirm_public_office", "slot:location"))
        if r3["pending_question"] == "confirm_public_office":
            self.assertEqual(r3["ui_card"]["type"], "office_choice")
            r4 = engine.process_action(self.conn, sk, "select_office", 4)
            self.assertEqual(r4["state"], "FINAL_CONFIRMATION")
            self.assertEqual(r4["assigned_office"]["id"], 4)
            r5 = engine.process_action(self.conn, sk, "confirm_final", True)
        else:
            r4 = self.say(sk, "ധർമ്മാടം റോഡിൽ")
            self.assertEqual(r4["state"], "FINAL_CONFIRMATION")
            r5 = self.say(sk, "ശരി")
        self.assertEqual(r5["state"], "REGISTRATION_SUCCESS")
        c = r5["complaint"]
        self.assertEqual(c["kind"], "hazard_report")
        self.assertIsNone(c["consumer_id"])
        self.assertEqual(c["is_official_kseb_ticket"], 0)

        # Path 2: #11 caller mentions injury at hazard_risk_check -> IMMEDIATE cat10 emergency escalation
        before_c = self.count_complaints()
        before_e = self.conn.execute("SELECT COUNT(*) FROM escalation_records").fetchone()[0]
        sk_inj = self.new_sk()
        self.say(sk_inj, "ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം")
        ri = self.say(sk_inj, "ഒരാൾക്ക് ഷോക്ക് അടിച്ചു പരിക്കുണ്ട്")
        self.assertEqual(ri["state"], "HUMAN_ESCALATION")
        self.assertIsNone(ri["complaint"])
        self.assertEqual(self.count_complaints(), before_c)
        esc_rows = self.conn.execute("SELECT * FROM escalation_records").fetchall()
        self.assertEqual(len(esc_rows), before_e + 1)
        self.assertEqual(esc_rows[-1]["severity"], "Emergency")

    def test_04_cat10_emergency_and_override_at_all_13_states(self):
        before = self.count_complaints()
        for st in workflow.STATES:
            sk = self.new_sk()
            # Place session in each of 13 states with a consumer NOT verified (bypass proof):
            self.conn.execute("UPDATE conversation_sessions SET state=?, is_verified=0, caller_confirmed_connection=0 WHERE session_key=?", (st, sk))
            self.conn.commit()
            re = self.say(sk, "ഉടൻ! ഒരാൾക്ക് ഷോക്ക് അടിച്ചു വീണുകിടക്കുന്നു")
            self.assertEqual(re["state"], "HUMAN_ESCALATION", f"Emergency override failed from {st}")
            self.assertFalse(re["is_verified"])  # Never forced to verify during emergency
            self.assertIsNone(re["complaint"])
            txt = re["reply_ml"] + " " + (re["ui_card"].get("safety_ml", "") if re["ui_card"] else "")
            self.assertIn("മീറ്റർ", txt)
            self.assertTrue("8" in txt or "എട്ട്" in txt)
            for num in ("9496010101", "112", "1912"):
                self.assertTrue(num in re["reply_ml"] or (re["ui_card"] and num in json.dumps(re["ui_card"], ensure_ascii=False)), (st, num))
            if re["ui_card"] and re["ui_card"].get("numbers"):
                nums_in_card = [n["number"] for n in re["ui_card"]["numbers"]]
                self.assertIn("9496010101", nums_in_card)
                self.assertIn("112", nums_in_card)
        self.assertEqual(self.count_complaints(), before)
        # Also by clicking Category 10 button from category list:
        sk10 = self.new_sk()
        r10 = engine.process_action(self.conn, sk10, "choose_category", self._cat_id(10))
        self.assertEqual(r10["state"], "HUMAN_ESCALATION")
        self.assertEqual(self.count_complaints(), before)

    def test_05_human_support_channels_and_no_call_transfer_claim(self):
        sk = self.new_sk()
        r = engine.process_action(self.conn, sk, "human_support")
        blob = r["reply_ml"] + " " + json.dumps(r["ui_card"], ensure_ascii=False)
        for needle in ("1912", "19", "0471-2555544", "9496001912"):
            self.assertIn(needle, blob)
        self.assertIsNone(r["complaint"])
        # Must never claim prototype places or warm-transfers phone calls:
        self.assertTrue("കഴിയില്ല" in blob or "ചെയ്യുന്നില്ല" in blob)
        self.assertEqual(self.count_complaints(), 0)

    def test_06_all_51_guidance_subcategories_never_create_complaints(self):
        self.assertEqual(self.count_complaints(), 0)
        rows = self.conn.execute("""
            SELECT s.id AS sid, s.display_name_en, s.category_id, s.is_placeholder,
                   cat.ordinal AS cat_ord, r.direct_registration_allowed, r.allow_public_report
            FROM complaint_subcategories s
            JOIN complaint_categories cat ON cat.id=s.category_id
            JOIN complaint_workflow_rules r ON r.subcategory_id=s.id AND r.is_active=1
            WHERE r.guidance_only=1 AND r.direct_registration_allowed=0 AND r.allow_public_report=0
              AND cat.ordinal NOT IN (10, 11)
            ORDER BY s.ordinal
        """).fetchall()
        self.assertEqual(len(rows), 51)
        guidance_ids = []
        for row in rows:
            sk = self.new_sk()
            # Bind via real backend action sequence (choose_category -> choose_subcategory if not already bound)
            engine.process_action(self.conn, sk, "choose_category", row["category_id"])
            r = engine.process_action(self.conn, sk, "choose_subcategory", row["sid"])
            self.assertEqual(r["state"], "DOCUMENT_GUIDANCE", (row["display_name_en"], r["state"]))
            self.assertIsNone(r["complaint"])
            g = r["guidance"]
            self.assertIsNotNone(g)
            self.assertFalse(g["processing_time_verified"])
            # Consumer number must NEVER be required by our guidance flow:
            self.assertNotEqual(r["state"], "CONSUMER_ID_COLLECTION")
            self.assertIsNone(r["consumer"])
            sv = engine.process_action(self.conn, sk, "save_guidance")
            self.assertEqual(sv["state"], "CONVERSATION_COMPLETED")
            self.assertIsNotNone(sv["guidance_record"])
            self.assertEqual(sv["guidance_record"]["official_application_submitted"], 0)
            guidance_ids.append(sv["guidance_record"]["id"])
        self.assertEqual(len(set(guidance_ids)), 51)
        self.assertEqual(self.count_complaints(), 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM guidance_records WHERE official_application_submitted=1").fetchone()[0], 0)

    def test_07_four_consent_position_subs_show_consent_note_and_unverified_fee(self):
        for name in CONSENT_4:
            sk = self.new_sk()
            srow = self.conn.execute("SELECT * FROM complaint_subcategories WHERE display_name_en=?", (name,)).fetchone()
            engine.process_action(self.conn, sk, "choose_category", srow["category_id"])
            r = engine.process_action(self.conn, sk, "choose_subcategory", srow["id"])
            self.assertEqual(r["state"], "DOCUMENT_GUIDANCE")
            g = r["guidance"]
            blob = (g["ui_note_ml"] or "") + (g["description_ml"] or "") + (g["spoken_reply_ml"] or "")
            self.assertIn(CONSENT_POSITION_NOTE_ML, blob, name)
            self.assertFalse(g["fee_is_verified"])
            self.assertEqual(g["fee_text"], FEE_UNVERIFIED_TEXT)
            self.assertIsNone(r["consumer"])
            self.assertIn(name, g["description_ml"] + (g["service_name"] or "") + (g.get("subcategory_official_name") or ""))

    def test_08_billing_sads_grievance_theft_misconduct_ask_exact_subtype(self):
        # Explicit generic text check for Billing and Misconduct (never auto-guess):
        sk_b = self.new_sk()
        rb = self.say(sk_b, "ബിൽ പ്രശ്നം ഉണ്ട്")
        self.assertEqual(rb["state"], "CLASSIFICATION")
        self.assertEqual(rb["pending_question"], "choose_subcategory")
        self.assertIsNone(rb["subcategory"])
        self.assertEqual(len(rb["ui_card"]["subcategories"]), 8)
        # Choosing EXCESS BILL -> guidance, never complaint
        ex_sub = next(s for s in rb["ui_card"]["subcategories"] if s["display_name_en"] == "EXCESS BILL")
        r_ex = engine.process_action(self.conn, sk_b, "choose_subcategory", ex_sub["id"])
        self.assertEqual(r_ex["state"], "DOCUMENT_GUIDANCE")
        self.assertEqual(self.count_complaints(), 0)

        sk_m = self.new_sk()
        rm = self.say(sk_m, "ജീവനക്കാരന്റെ പെരുമാറ്റക്കേട് പരാതി ചെയ്യണം")
        self.assertEqual(rm["state"], "CLASSIFICATION")
        self.assertIsNone(rm["subcategory"])
        self.assertEqual(len(rm["ui_card"]["subcategories"]), 2)

        # Category-chip clicks on 12, 13, 14, 17, 18, 19 never silently pick a subtype:
        expected_counts = {12: 8, 13: 14, 14: 1, 17: 13, 18: 4, 19: 2}
        for cat_ord, exp_n in expected_counts.items():
            skx = self.new_sk()
            rr = engine.process_action(self.conn, skx, "choose_category", self._cat_id(cat_ord))
            self.assertEqual(rr["state"], "CLASSIFICATION", cat_ord)
            self.assertIsNone(rr["subcategory"], cat_ord)
            self.assertEqual(len(rr["ui_card"]["subcategories"]), exp_n, cat_ord)

        # Theft category generic click shows 4 exact subs (4 theft categories) — verified above.
        # Verified fee vs unverified fee honesty on OWNERSHIP CHANGE vs Billing EXCESS BILL:
        sk_own = self.new_sk()
        ro = self.say(sk_own, "ownership change cheyyanam application docs")
        self.assertEqual(ro["state"], "DOCUMENT_GUIDANCE")
        self.assertTrue(ro["guidance"]["fee_is_verified"])
        self.assertIn("Rs 10", ro["guidance"]["fee_text"])
        self.assertTrue(ro["guidance"]["source_url"].startswith("https://"))
        self.assertFalse(ro["guidance"]["processing_time_verified"])

    def test_09_backend_invariants_reject_direct_bypass(self):
        sk = self.new_sk()
        self.say(sk, "വീട്ടിൽ കറന്റില്ല")  # direct Group A rule, unverified session
        sess = engine.load_session_any(self.conn, sk)
        with self.assertRaises(workflow.InvalidTransition):
            engine._go(self.conn, sess, "FINAL_CONFIRMATION")

        # Billing guidance session cannot call register_from_session
        sk2 = self.new_sk()
        self.say(sk2, "ബിൽ പ്രശ്നം ഉണ്ട്")
        r_sub = self.conn.execute("SELECT s.id FROM complaint_subcategories s JOIN complaint_categories c ON c.id=s.category_id WHERE c.ordinal=12 AND s.is_placeholder=0 LIMIT 1").fetchone()
        sess2 = engine.load_session_any(self.conn, sk2)
        self.conn.execute("UPDATE conversation_sessions SET category_id=(SELECT category_id FROM complaint_subcategories WHERE id=?), subcategory_id=? WHERE id=?", (r_sub["id"], r_sub["id"], sess2["id"]))
        sess3 = engine.load_session_any(self.conn, sk2)
        with self.assertRaises(complaints.ServiceError):
            complaints.register_from_session(self.conn, sess3)

    def test_10_all_90_sub_rows_exact_routing_matrix(self):
        subs = self.conn.execute("""
            SELECT s.id AS sid, s.display_name_en, s.is_placeholder, c.id AS cid, c.ordinal AS cord,
                   r.direct_registration_allowed AS dreg, r.allow_public_report AS pub,
                   r.guidance_only AS go, r.handler_type AS rh
            FROM complaint_subcategories s
            JOIN complaint_categories c ON c.id=s.category_id
            JOIN complaint_workflow_rules r ON r.subcategory_id=s.id AND r.is_active=1
            ORDER BY s.ordinal
        """).fetchall()
        self.assertEqual(len(subs), 90)
        counts = {"group_a": 0, "group_b": 0, "guidance": 0, "cat10_emg": 0, "cat11_haz": 0}
        for s in subs:
            sk = self.new_sk()
            engine.process_action(self.conn, sk, "choose_category", s["cid"])
            r = engine.process_action(self.conn, sk, "choose_subcategory", s["sid"])
            cord = int(s["cord"])
            if cord == 10:
                self.assertEqual(r["state"], "HUMAN_ESCALATION", s["display_name_en"])
                self.assertIsNone(r["complaint"])
                counts["cat10_emg"] += 1
            elif cord == 11:
                self.assertEqual(r["state"], "FOLLOW_UP", s["display_name_en"])
                self.assertEqual(r["pending_question"], "hazard_risk_check")
                self.assertIsNone(r["complaint"])
                counts["cat11_haz"] += 1
            elif s["dreg"] == 1 and s["pub"] == 0 and s["is_placeholder"] == 0:
                self.assertEqual(r["state"], "CONSUMER_ID_COLLECTION", s["display_name_en"])
                self.assertTrue(r["rule"]["consumer_number_required"])
                self.assertIsNone(r["complaint"])
                counts["group_a"] += 1
            elif s["pub"] == 1 and s["dreg"] == 0 and s["is_placeholder"] == 0:
                self.assertEqual(r["state"], "INFORMATION_COLLECTION", s["display_name_en"])
                self.assertFalse(r["rule"]["consumer_number_required"])
                self.assertIsNone(r["complaint"])
                counts["group_b"] += 1
            elif s["go"] == 1 and s["dreg"] == 0 and s["pub"] == 0:
                self.assertEqual(r["state"], "DOCUMENT_GUIDANCE", s["display_name_en"])
                self.assertIsNotNone(r["guidance"])
                self.assertIsNone(r["complaint"])
                counts["guidance"] += 1
            else:
                self.fail(f"Row {s['display_name_en']} matched no bucket: rule flags {(s['dreg'], s['pub'], s['go'])}")
        self.assertEqual(counts, {"group_a": 17, "group_b": 20, "guidance": 51, "cat10_emg": 1, "cat11_haz": 1})
        # Selecting all 90 via category buttons alone created ZERO complaints:
        self.assertEqual(self.count_complaints(), 0)

    def _cat_id(self, ordinal: int) -> int:
        return int(self.conn.execute("SELECT id FROM complaint_categories WHERE ordinal=?", (ordinal,)).fetchone()[0])


if __name__ == "__main__":
    unittest.main()
