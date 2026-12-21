"""End-to-end HTTP + RBAC + inline UI tests via urllib.request against local test server.

Uses temporary SQLite databases and a test server bound on port 0.
Never touches legacy data/voice2kseb.db. Exercises Bearer tokens (works even inside
sandboxed preview iframes without cookies) AND verifies HttpOnly cookies are set on login.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from kseb_platform.ai import SarvamGateway
from kseb_platform.auth import DEMO_PASSWORDS
from kseb_platform.config import VERIFIED_DATE_TODAY
from kseb_platform.schema import connect
from kseb_platform.seed import bootstrap_database
from kseb_platform.server import create_http_server


class HttpRbacAndUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "http_platform.sqlite3"
        bootstrap_database(cls.db_path, with_auth=True)
        cls.srv = create_http_server("0.0.0.0", 0, db_path=cls.db_path, ai_gateway=SarvamGateway(force_mode="mock"))
        cls.port = cls.srv.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.thread.join(timeout=3)
        cls.tmp.cleanup()

    def req(self, method: str, path: str, body: dict | None = None, token: str | None = None, extra_headers: dict | None = None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = dict(extra_headers or {})
        if data is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                ctype = resp.headers.get("Content-Type", "")
                parsed = json.loads(raw) if "application/json" in ctype else raw
                return resp.status, parsed, dict(resp.headers.items())
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = {"raw": raw}
            return e.code, parsed, dict(e.headers.items())

    def login(self, username: str) -> str:
        pw = DEMO_PASSWORDS["super_admin"] if username == "super_admin" else (DEMO_PASSWORDS["office_admin"] if username.endswith("_admin") else DEMO_PASSWORDS["office_staff"])
        st, res, _ = self.req("POST", "/api/auth/login", {"username": username, "password": pw})
        self.assertEqual(st, 200, res)
        return res["token"]

    # ------------------ Static UI & Health ------------------
    def test_01_index_html_inline_offline_safe_and_js_node_check(self):
        st, html, hdrs = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIsInstance(html, str)
        self.assertIn("Voice2KSEB", html)
        self.assertIn("FREQUENT INTERRRUPTION", html)
        # No external script/link/img tags (must work inside preview sandbox with no network!):
        self.assertEqual(re.findall(r"<script[^>]+src\s*=", html), [])
        self.assertEqual(re.findall(r"<link[^>]+href\s*=\s*['\"]https?://", html), [])
        self.assertEqual(re.findall(r"<img[^>]+src\s*=\s*['\"]https?://", html), [])
        # Inline JS must never call browser localhost or hardcoded 127.0.0.1:
        scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
        self.assertEqual(len(scripts), 1)
        js = scripts[0]
        self.assertNotIn("http://localhost", js)
        self.assertNotIn("https://localhost", js)
        self.assertNotIn("127.0.0.1", js)
        if shutil.which("node"):
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as f:
                f.write(js)
                jpath = f.name
            try:
                proc = subprocess.run(["node", "--check", jpath], capture_output=True, text=True, timeout=20)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            finally:
                Path(jpath).unlink(missing_ok=True)
        else:
            self.skipTest("node not installed on this host; HTTP/UI assertions above passed")

    def test_02_health_taxonomy_fixtures_procedures_public_endpoints(self):
        st, h, _ = self.req("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertFalse(h["is_official_kseb_website"])
        self.assertFalse(h["legacy_db_used"])
        self.assertEqual(len(h["workflow_states"]), 13)
        self.assertEqual(h["counts"]["complaint_categories"], 19)
        self.assertEqual(h["counts"]["section_offices"], 6)

        st, tax, _ = self.req("GET", "/api/taxonomy")
        self.assertEqual(st, 200)
        self.assertEqual(len(tax["categories"]), 19)
        self.assertEqual(tax["categories"][6]["name"], "FREQUENT INTERRRUPTION")
        cnt = tax["subcategory_counts"]
        self.assertEqual((cnt["group_a_direct_rules"], cnt["group_b_public_rules"], cnt["guidance_only_subcategories"]), (17, 20, 51))
        # Cat 11 subs must be routing_mode hazard_report, NOT emergency or guidance:
        cat11 = next(c for c in tax["categories"] if c["ordinal"] == 11)
        self.assertTrue(all(s["routing_mode"] == "hazard_report" for s in cat11["subcategories"]))
        cat10 = next(c for c in tax["categories"] if c["ordinal"] == 10)
        self.assertTrue(all(s["routing_mode"] == "emergency" for s in cat10["subcategories"]))

        st, fx, _ = self.req("GET", "/api/demo/fixtures")
        self.assertEqual(st, 200)
        self.assertFalse(fx["is_official_kseb_data"])
        self.assertTrue(all(o["is_fictional"] == 1 for o in fx["offices"]))
        self.assertTrue(all(c["is_synthetic"] == 1 and len(c["consumer_number"]) == 13 for c in fx["consumers"]))

        st, pr, _ = self.req("GET", "/api/procedures")
        self.assertEqual(st, 200)
        self.assertEqual(len(pr["procedures"]), 58)
        self.assertTrue(all(p["processing_time_verified"] == 0 for p in pr["procedures"]))

    # ------------------ Session Flow via HTTP ------------------
    def _session_start(self) -> str:
        st, s, _ = self.req("POST", "/api/session/start", {"wantAudio": False})
        self.assertEqual(st, 200)
        return s["session_key"]

    def _create_group_b_at_office(self, office_id: int, street_label: str | None = None) -> str:
        import uuid
        if street_label is None:
            street_label = f"ഡെമോ റോഡ് ഓഫീസ് {office_id} ക്രമം {uuid.uuid4().hex[:6]}"
        sk = self._session_start()
        st, tax, _ = self.req("GET", "/api/taxonomy")
        cat9 = next(c for c in tax["categories"] if c["ordinal"] == 9)
        sub_sl = next(s for s in cat9["subcategories"] if s["display_name_en"] == "STREET LIGHT NOT WORKING")

        st, r1, _ = self.req("POST", "/api/session/action", {"session_key": sk, "action": "choose_category", "value": cat9["id"]})
        self.assertEqual(st, 200)
        st, r2, _ = self.req("POST", "/api/session/action", {"session_key": sk, "action": "choose_subcategory", "value": sub_sl["id"]})
        self.assertEqual(st, 200)
        self.assertEqual(r2["state"], "INFORMATION_COLLECTION")
        self.assertFalse(r2["rule"]["consumer_number_required"])

        st, r3, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": street_label})
        self.assertEqual(st, 200)
        if r3["pending_question"] == "confirm_public_office" or r3["state"] != "FINAL_CONFIRMATION":
            _, r4, _ = self.req("POST", "/api/session/action", {"session_key": sk, "action": "select_office", "value": office_id})
            self.assertEqual(r4["state"], "FINAL_CONFIRMATION", r4)
        st, rf, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ശരി"})
        self.assertEqual(st, 200)
        self.assertEqual(rf["state"], "REGISTRATION_SUCCESS", rf)
        self.assertFalse(rf["complaint"]["is_official_kseb_ticket"])
        self.assertIsNone(rf["complaint"]["consumer_id"])
        return rf["complaint"]["reference_number"]

    def test_03b_public_report_location_duplicate_prevented_via_http(self):
        c = connect(self.db_path)
        try:
            before = c.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
        finally:
            c.close()
        street = "ഡ്യൂപ്ലിക്കറ്റ് പരിശോധന റോഡ് 98765 പാലത്തിന്റെ അരികിൽ"
        self._create_group_b_at_office(2, street_label=street)
        # Second attempt at SAME street + same sub within 24h must NOT create a second complaint:
        sk = self._session_start()
        st, tax, _ = self.req("GET", "/api/taxonomy")
        cat9 = next(cat for cat in tax["categories"] if cat["ordinal"] == 9)
        sub_sl = next(s for s in cat9["subcategories"] if s["display_name_en"] == "STREET LIGHT NOT WORKING")
        self.req("POST", "/api/session/action", {"session_key": sk, "action": "choose_category", "value": cat9["id"]})
        self.req("POST", "/api/session/action", {"session_key": sk, "action": "choose_subcategory", "value": sub_sl["id"]})
        _, rm, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": street})
        if rm["state"] != "FINAL_CONFIRMATION":
            _, rm, _ = self.req("POST", "/api/session/action", {"session_key": sk, "action": "select_office", "value": 2})
        _, rfin, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ശരി"})
        self.assertIsNone(rfin["complaint"])
        self.assertTrue((rfin.get("duplicate_info") or {}).get("duplicate_found"))
        c2 = connect(self.db_path)
        try:
            self.assertEqual(c2.execute("SELECT COUNT(*) FROM complaints").fetchone()[0], before + 1)
        finally:
            c2.close()

    def test_03_session_group_b_and_public_tracking_and_hazard_http(self):
        ref = self._create_group_b_at_office(2)
        st, tr, _ = self.req("GET", f"/api/complaints/track?ref={ref}")
        self.assertEqual(st, 200)
        self.assertEqual(tr["result"]["status"], "Registered")
        self.assertFalse(tr["result"]["is_official_kseb_ticket"])

        # Hazard flow via HTTP: #11 -> no injury -> location -> FINAL -> hazard_report
        sk = self._session_start()
        _, r1, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ഹസാർഡ് റിപ്പോർട്ട് ചെയ്യണം"})
        self.assertEqual(r1["state"], "FOLLOW_UP")
        _, r2, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ആരും പരിക്കില്ല"})
        self.assertEqual(r2["state"], "INFORMATION_COLLECTION")
        _, r3, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ധർമ്മാടം റോഡിൽ"})
        if r3["state"] == "INFORMATION_COLLECTION":
            _, r3, _ = self.req("POST", "/api/session/action", {"session_key": sk, "action": "select_office", "value": 2})
        self.assertEqual(r3["state"], "FINAL_CONFIRMATION")
        _, r4, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ശരി"})
        self.assertEqual(r4["state"], "REGISTRATION_SUCCESS")
        self.assertEqual(r4["complaint"]["kind"], "hazard_report")
        self.assertEqual(r4["complaint"]["is_official_kseb_ticket"], 0)

    def test_04_voice_endpoints_mock_honesty_via_http(self):
        # STT without explicit simulate flag -> NO fake transcript even if random audio sent
        st, stt, _ = self.req("POST", "/api/voice/stt", {"audio_b64": "AAAA", "mimeType": "audio/wav"})
        self.assertEqual(st, 200)
        self.assertEqual(stt.get("transcript"), "")
        self.assertTrue(stt["simulated"])

        # TTS mock returns NO audio_b64
        st, tts, _ = self.req("POST", "/api/voice/tts", {"text": "നമസ്കാരം വോയ്‌സ് പരിശോധന"})
        self.assertEqual(st, 200)
        self.assertEqual(tts.get("audio_b64"), "")
        self.assertTrue(tts["simulated"])

        # Explicit simulate=True test harness is labelled simulated
        st, sim, _ = self.req("POST", "/api/voice/turn", {"simulate": True, "mock_transcript": "ധർമ്മാടം റോഡിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല", "wantAudio": False})
        self.assertEqual(st, 200)
        self.assertEqual(sim["transcript"], "ധർമ്മാടം റോഡിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല")
        self.assertTrue(sim["stt"]["simulated"])

    def test_05_emergency_and_guidance_isolation_in_http_and_dashboard_lists(self):
        # Emergency -> escalation_records row, NEVER complaint
        sk = self._session_start()
        st, em, _ = self.req("POST", "/api/session/message", {"session_key": sk, "text": "ഷോക്ക് അടിച്ചു ഒരാൾ വീണുകിടക്കുന്നു"})
        self.assertEqual(st, 200)
        self.assertEqual(em["state"], "HUMAN_ESCALATION")
        self.assertIsNone(em["complaint"])
        self.assertTrue(em["escalation"]["reference_number"].startswith("ESC"))

        # Guidance -> guidance_records row, NEVER complaint
        skg = self._session_start()
        _, gg, _ = self.req("POST", "/api/session/message", {"session_key": skg, "text": "ബിൽ പ്രശ്നം ഉണ്ട്"})
        sub_id = gg["subcategory"] and gg["subcategory"]["id"]
        if not sub_id:
            sub_id = gg["ui_card"]["subcategories"][0]["id"]
        _, gb, _ = self.req("POST", "/api/session/action", {"session_key": skg, "action": "choose_subcategory", "value": sub_id})
        self.assertEqual(gb["state"], "DOCUMENT_GUIDANCE")
        st, gs, _ = self.req("POST", "/api/session/action", {"session_key": skg, "action": "save_guidance"})
        self.assertEqual(st, 200)
        self.assertEqual(gs["guidance_record"]["official_application_submitted"], 0)
        self.assertIsNone(gs["complaint"])
        gd_ref = gs["guidance_record"]["reference_number"]

        c = connect(self.db_path)
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM complaints WHERE reference_number LIKE 'ESC%' OR reference_number=?", (gd_ref,)).fetchone()[0], 0)
        finally:
            c.close()

        # Public GD tracking shows official_application_submitted=0
        _, gt, _ = self.req("GET", f"/api/guidance/track?ref={gd_ref}")
        self.assertEqual(gt["result"]["official_application_submitted"], 0)

    def test_06_rbac_3_roles_office_isolation_and_status_rules(self):
        # Ensure known complaints in offices 1, 2, 3 via fresh registrations:
        r_off1 = self._create_group_b_at_office(1)
        r_off2 = self._create_group_b_at_office(2)
        r_off3 = self._create_group_b_at_office(3)

        sa = self.login("super_admin")
        a1 = self.login("sec1_admin")
        s1 = self.login("sec1_staff")
        a2 = self.login("sec2_admin")
        a3 = self.login("sec3_admin")

        # Login sets HttpOnly cookie (for normal browser usage too)
        st_l, _, hdr_l = self.req("POST", "/api/auth/login", {"username": "super_admin", "password": DEMO_PASSWORDS["super_admin"]})
        set_cookie = hdr_l.get("Set-Cookie") or hdr_l.get("set-cookie") or ""
        self.assertIn("vkseb_session=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)

        # Unauthenticated forbidden
        st_u, _, _ = self.req("GET", "/api/dashboard/complaints")
        self.assertEqual(st_u, 401)
        st_u2, _, _ = self.req("GET", "/api/admin/rules")
        self.assertEqual(st_u2, 401)

        # Super Admin sees all offices' complaints
        _, sa_l, _ = self.req("GET", "/api/dashboard/complaints", token=sa)
        ids_by_ref = {c["reference_number"]: c for c in sa_l["complaints"]}
        for ref in (r_off1, r_off2, r_off3):
            self.assertIn(ref, ids_by_ref)
        cid1, cid2, cid3 = ids_by_ref[r_off1]["id"], ids_by_ref[r_off2]["id"], ids_by_ref[r_off3]["id"]

        # sec1_admin & sec1_staff ONLY see office_id 1
        for tok in (a1, s1):
            _, lst, _ = self.req("GET", "/api/dashboard/complaints", token=tok)
            self.assertTrue(all(row["section_office_id"] == 1 for row in lst["complaints"]))
            refs_visible = {row["reference_number"] for row in lst["complaints"]}
            self.assertIn(r_off1, refs_visible)
            self.assertNotIn(r_off2, refs_visible)
            _, sm, _ = self.req("GET", "/api/dashboard/summary", token=tok)
            self.assertEqual(sm["scoped_office_id"], 1)
            self.assertIsNone(sm["per_office"])
            self.assertEqual(sm["total"], len(lst["complaints"]))

            # Cross-office detail & status updates -> 403
            for target in (cid2, cid3):
                st_g, _, _ = self.req("GET", f"/api/dashboard/complaints/{target}", token=tok)
                self.assertEqual(st_g, 403)
                st_p, _, _ = self.req("POST", f"/api/dashboard/complaints/{target}/status", {"status": "In Progress", "remarks": "cross office"}, token=tok)
                self.assertEqual(st_p, 403)

            # Office consumers endpoint returns ONLY own office consumers
            _, cl, _ = self.req("GET", "/api/dashboard/consumers", token=tok)
            self.assertTrue(all(row["section_office_id"] == 1 for row in cl["consumers"]))

            # Office users cannot touch admin endpoints -> 403
            self.assertEqual(self.req("GET", "/api/admin/rules", token=tok)[0], 403)
            self.assertEqual(self.req("GET", "/api/admin/audit", token=tok)[0], 403)

        # sec2_admin sees office 2 but NOT office 3:
        _, l2, _ = self.req("GET", "/api/dashboard/complaints", token=a2)
        self.assertTrue(l2["complaints"] and all(r["section_office_id"] == 2 for r in l2["complaints"]))
        self.assertEqual(self.req("GET", f"/api/dashboard/complaints/{cid3}", token=a2)[0], 403)
        _, l3, _ = self.req("GET", "/api/dashboard/complaints", token=a3)
        self.assertTrue(l3["complaints"] and all(r["section_office_id"] == 3 for r in l3["complaints"]))

        # Forward-only manual status updates with history (Staff can update own office tickets):
        self.assertEqual(self.req("POST", f"/api/dashboard/complaints/{cid1}/status", {"status": "Under Review", "remarks": "Staff checking"}, token=s1)[0], 200)
        self.assertEqual(self.req("POST", f"/api/dashboard/complaints/{cid1}/status", {"status": "In Progress", "remarks": "Visiting site"}, token=a1)[0], 200)
        # Cannot go backwards:
        self.assertEqual(self.req("POST", f"/api/dashboard/complaints/{cid1}/status", {"status": "Registered", "remarks": "back"}, token=a1)[0], 409)
        # Invalid status label:
        self.assertEqual(self.req("POST", f"/api/dashboard/complaints/{cid1}/status", {"status": "MagicSolved"}, token=a1)[0], 400)
        # Auto-resolve never happens; detail carries complete history:
        _, det, _ = self.req("GET", f"/api/dashboard/complaints/{cid1}", token=a1)
        self.assertEqual(det["complaint"]["status"], "In Progress")
        self.assertGreaterEqual(len(det["complaint"]["history"]), 3)
        self.assertEqual(det["complaint"]["history"][-1]["new_status"], "In Progress")
        # Public track reflects new status:
        _, tr, _ = self.req("GET", f"/api/complaints/track?ref={r_off1}")
        self.assertEqual(tr["result"]["status"], "In Progress")

    def test_07_admin_kb_and_rule_settings_locked_scope_flags(self):
        sa = self.login("super_admin")
        a1 = self.login("sec1_admin")

        _, rls, _ = self.req("GET", "/api/admin/rules", token=sa)
        self.assertEqual(len(rls["rules"]), 90)

        # Even Super Admin cannot flip fixed Excel mapping routing flags via settings:
        some_id = rls["rules"][0]["id"]
        self.assertEqual(self.req("PUT", f"/api/admin/rules/{some_id}", {"direct_registration_allowed": 0}, token=sa)[0], 403)
        self.assertEqual(self.req("PUT", f"/api/admin/rules/{some_id}", {"allow_public_report": 1}, token=sa)[0], 403)
        self.assertEqual(self.req("PUT", f"/api/admin/rules/{some_id}", {"handler_type": "direct"}, token=sa)[0], 403)
        self.assertEqual(self.req("PUT", f"/api/admin/rules/{some_id}", {"consumer_number_required": 0}, token=sa)[0], 403)

        # Super Admin CAN edit allowed presentation/slot fields:
        st_ok, up, _ = self.req("PUT", f"/api/admin/rules/{some_id}", {"priority_label": "P2 Custom Demo Label", "required_slots": ["location", "landmark"]}, token=sa)
        self.assertEqual(st_ok, 200, up)
        # Office admin cannot:
        self.assertEqual(self.req("PUT", f"/api/admin/rules/{some_id}", {"priority_label": "X"}, token=a1)[0], 403)

        # Procedure KB update: non-https source rejected (400); valid https allowed; office user forbidden:
        _, procs, _ = self.req("GET", "/api/procedures")
        target_p = next(p for p in procs["procedures"] if p["fee_is_verified"] == 0)
        st_bad, _, _ = self.req("POST", f"/api/admin/procedures/{target_p['id']}", {"fee_is_verified": 1, "source_url": "http://insecure.example.com"}, token=sa)
        self.assertEqual(st_bad, 400)
        self.assertEqual(self.req("POST", f"/api/admin/procedures/{target_p['id']}", {"fee_is_verified": 0}, token=a1)[0], 403)
        st_good, pg, _ = self.req("POST", f"/api/admin/procedures/{target_p['id']}", {"fee_is_verified": 0, "fee_text": target_p["fee_text"]}, token=sa)
        self.assertEqual(st_good, 200)
        self.assertEqual(pg["procedure"]["last_verified_date"], VERIFIED_DATE_TODAY)

        # Users & Audit & Sessions endpoints respond for Super Admin:
        self.assertEqual(len(self.req("GET", "/api/admin/users", token=sa)[1]["users"]), 13)
        self.assertGreater(len(self.req("GET", "/api/admin/audit", token=sa)[1]["audit"]), 0)
        self.assertIsInstance(self.req("GET", "/api/admin/sessions", token=sa)[1]["sessions"], list)

    def test_08_http_keepalive_connection_never_corrupts_bodies(self):
        """Single persistent TCP connection reusing requests with different-sized bodies (incl. '{}')."""
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            def call(method, path, body_obj):
                payload = json.dumps(body_obj, ensure_ascii=False).encode("utf-8") if body_obj is not None else b""
                headers = {"Content-Type": "application/json"} if payload else {}
                conn.request(method, path, body=payload, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                return resp.status, json.loads(raw.decode("utf-8"))

            st1, s1 = call("POST", "/api/session/start", {"wantAudio": False})
            self.assertEqual(st1, 200)
            sk = s1["session_key"]
            # Different, longer UTF-8 Malayalam body on SAME connection:
            st2, m1 = call("POST", "/api/session/message", {"session_key": sk, "text": "ധർമ്മാടം റോഡിൽ തെരുവ് വിളക്ക് കത്തുന്നില്ല"})
            self.assertEqual(st2, 200)
            self.assertIn(m1["state"], ("INFORMATION_COLLECTION", "FINAL_CONFIRMATION", "CLASSIFICATION", "FOLLOW_UP", "DOCUMENT_GUIDANCE", "ISSUE_IDENTIFICATION"))

            # POST with '{}' body to endpoint that does NOT read JSON (logout), then follow-up requests:
            st3, _ = call("POST", "/api/auth/logout", {})
            self.assertEqual(st3, 200)
            st4, l1 = call("POST", "/api/auth/login", {"username": "sec1_admin", "password": DEMO_PASSWORDS["office_admin"]})
            self.assertEqual(st4, 200)
            self.assertEqual(l1["user"]["role"], "Section Office Admin")
            st5, l2 = call("POST", "/api/auth/login", {"username": "sec3_staff", "password": DEMO_PASSWORDS["office_staff"]})
            self.assertEqual(st5, 200)
            self.assertEqual(l2["user"]["section_office_id"], 3)
            st6, h = call("GET", "/api/health", None)
            self.assertEqual(st6, 200)
            self.assertTrue(h["ok"])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
