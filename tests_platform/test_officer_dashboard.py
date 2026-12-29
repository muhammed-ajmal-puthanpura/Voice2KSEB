"""Tests for the Section Officer Dashboard & Officer API inside `samvaad_backend`.

Covers login, token sessions, office-level isolation enforced by backend, finding complaints
by consumer/phone/ref/name/place, unassigned claiming, super-admin reassignment, status history,
linked Samvaad call transcripts, safe DB migration on pre-existing SQLite files, and HTML/JS validity.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from samvaad_backend.db import DDL as BASE_DDL
from samvaad_backend.officer_db import STANDARD_CATEGORIES
from samvaad_backend.server import create_backend_server


class OfficerDashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "officer_test.sqlite3"
        self.srv = create_backend_server("127.0.0.1", 0, self.db)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()
        self.tokens: dict[str, str] = {}

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.th.join(timeout=3)
        self.tmp.cleanup()

    def req(self, method: str, path: str, body=None, token: str | None = None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        h = {"Content-Type": "application/json"} if data is not None else {}
        if token:
            h["Authorization"] = f"Bearer {token}"
        rq = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(rq, timeout=10) as rp:
                raw_txt = rp.read().decode("utf-8")
                if "json" in rp.headers.get("Content-Type", ""):
                    return rp.status, json.loads(raw_txt)
                return rp.status, raw_txt
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"raw": raw}

    def login(self, username: str, password: str | None = None) -> str:
        pw = password if password is not None else ("admin123" if username == "admin" else "kseb123")
        st, r = self.req("POST", "/api/officer/login", {"username": username, "password": pw})
        self.assertEqual(st, 200, r)
        self.tokens[username] = r["token"]
        return r["token"]

    def new_complaint(self, **kwargs) -> str:
        st, r = self.req("POST", "/complaints", kwargs)
        self.assertEqual(st, 200)
        self.assertEqual(set(r.keys()), {"complaint_id", "status"})
        return r["complaint_id"]

    def db_exec(self, sql: str, params=()):
        c = sqlite3.connect(str(self.db))
        try:
            cur = c.execute(sql, params)
            rows = cur.fetchall()
            c.commit()
            return rows
        finally:
            c.close()

    # ---------------- Authentication & sessions ----------------
    def test_01_login_me_logout_and_wrong_password(self):
        st, r = self.req("POST", "/api/officer/login", {"username": "sec1", "password": "wrong-pass"})
        self.assertEqual(st, 401)
        self.assertFalse(r["ok"])

        tok = self.login("sec1")
        st, me = self.req("GET", "/api/officer/me", token=tok)
        self.assertEqual(st, 200)
        self.assertEqual(me["user"]["role"], "section_officer")
        self.assertEqual(me["user"]["section_office_id"], 1)
        self.assertIn("Thalassery North", me["user"]["section_office_name"])
        self.assertEqual(len(me["offices"]), 6)

        st_b, dash_b = self.req("GET", "/api/officer/dashboard", token=tok)
        self.assertEqual(st_b, 200)
        self.assertIn("badges", dash_b)
        self.assertIn("my_office", dash_b["badges"])
        self.assertIn("unassigned", dash_b["badges"])

        st, r2 = self.req("POST", "/api/officer/logout", {}, token=tok)
        self.assertEqual(st, 200)
        st, after = self.req("GET", "/api/officer/dashboard", token=tok)
        self.assertEqual(st, 401)
        self.assertEqual(after.get("code"), "AUTH_REQUIRED")

    def test_02_unauthenticated_officer_routes_blocked_and_passwords_tokens_hashed(self):
        st1, _ = self.req("GET", "/api/officer/dashboard")
        self.assertEqual(st1, 401)
        st2, _ = self.req("GET", "/api/officer/complaints/KSEB-10001")
        self.assertEqual(st2, 401)
        st3, _ = self.req("POST", "/api/officer/complaints/KSEB-10001/update", {"status": "resolved"})
        self.assertEqual(st3, 401)

        tok = self.login("admin")
        rows = self.db_exec("SELECT username, password_hash FROM officer_users")
        self.assertEqual(len(rows), 7)
        for uname, ph in rows:
            self.assertNotIn(ph, ("kseb123", "admin123"))
            self.assertIn("$", ph)
        srows = self.db_exec("SELECT token_hash FROM officer_sessions")
        self.assertTrue(any(th != tok and tok not in th for (th,) in srows))

    # ---------------- Office isolation & RBAC (enforced by server, not UI) ----------------
    def test_03_section_officer_only_sees_own_office_and_params_cannot_override(self):
        c1 = self.new_complaint(consumer_number="6699010000001", complaint_category="NO POWER", description="North area cut", location="Logeshwaram, Thalassery North")
        c2 = self.new_complaint(consumer_number="6699010000002", complaint_category="NO POWER", description="Dharmadam cut", location="Dharmadam beach road")
        self.assertNotEqual(c1, c2)

        t_sec1 = self.login("sec1")
        # Even with scope=all or office_id=2, section officer receives ONLY office 1 complaints:
        for qs in ("", "?scope=all", "?scope=office&office_id=2"):
            st, d = self.req("GET", "/api/officer/dashboard" + qs, token=t_sec1)
            self.assertEqual(st, 200)
            ids = [x["complaint_id"] for x in d["complaints"]]
            self.assertIn(c1, ids, f"Expected own complaint in {qs}")
            self.assertNotIn(c2, ids, f"Office 2 complaint LEAKED into office 1 view via {qs}!")
        # Searching explicitly for office 2's complaint ID by sec1 returns 0 results:
        stq, dq = self.req("GET", "/api/officer/dashboard?q=" + c2, token=t_sec1)
        self.assertEqual(stq, 200)
        self.assertEqual([x["complaint_id"] for x in dq["complaints"]], [])
        self.assertTrue(all(x["section_office_id"] == 1 for x in dq["complaints"]))

        # Direct detail and update on another office's complaint -> 403, data unchanged:
        stg, g = self.req("GET", f"/api/officer/complaints/{c2}", token=t_sec1)
        self.assertEqual(stg, 403)
        stu, u = self.req("POST", f"/api/officer/complaints/{c2}/update", {"status": "closed"}, token=t_sec1)
        self.assertEqual(stu, 403)
        row_status = self.db_exec("SELECT status FROM complaints WHERE complaint_id=?", (c2,))[0][0]
        self.assertEqual(row_status, "registered")

        # Supervising Officer (admin) CAN see both offices:
        t_admin = self.login("admin")
        st, d_all = self.req("GET", "/api/officer/dashboard?scope=all", token=t_admin)
        self.assertEqual(st, 200)
        ids_all = [x["complaint_id"] for x in d_all["complaints"]]
        self.assertIn(c1, ids_all)
        self.assertIn(c2, ids_all)

    def test_04_samvaad_return_contract_and_initial_status_stay_unchanged(self):
        cid = self.new_complaint(complaint_category="METER BURNT", consumer_number="6699010000555", location="Logeshwaram road")
        # Initial status is 'registered' for Samvaad, and Samvaad response is only those 2 keys (checked in helper).
        t1 = self.login("sec1")
        st, d1 = self.req("GET", "/api/officer/dashboard?status=registered", token=t1)
        self.assertEqual(d1["count"], 1)
        # Officer updates it to resolved; later Samvaad posts a NEW complaint -> Samvaad gets 'registered' cleanly:
        self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "resolved", "remark": "Meter replaced"}, token=t1)
        st, l2 = self.req("GET", "/api/officer/dashboard?status=resolved", token=t1)
        self.assertEqual(l2["count"], 1)
        self.assertEqual(l2["complaints"][0]["complaint_id"], cid)

    def test_05_unassigned_pool_claim_and_assignment_permission_rules(self):
        # No location -> auto-suggest finds nothing -> section_office_id is NULL (unassigned):
        cid = self.new_complaint(complaint_category="LINE LOW LYING", description="Wire sagging", contact_number="9000111222")
        self.assertIsNone(self.db_exec("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cid,))[0][0])

        t_sec2 = self.login("sec2")  # Thalassery South (office 2)
        st, unp = self.req("GET", "/api/officer/dashboard?scope=unassigned", token=t_sec2)
        self.assertIn(cid, [x["complaint_id"] for x in unp["complaints"]])

        # Section officer CANNOT assign to office 1 (someone else's office) -> 403:
        st1, r1 = self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "assigned", "section_office_id": 1}, token=t_sec2)
        self.assertEqual(st1, 403)

        # Section officer claims it to their OWN office (office 2) by updating -> auto-assigned to office 2!
        st2, r2 = self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "assigned", "assigned_to_name": "LI Suresh"}, token=t_sec2)
        self.assertEqual(st2, 200)
        self.assertEqual(r2["complaint"]["section_office_id"], 2)
        self.assertEqual(r2["complaint"]["section_office_name"], "Thalassery South Section")

        # It now appears under sec2's My Office list, and NOT under unassigned:
        st, my = self.req("GET", "/api/officer/dashboard", token=t_sec2)
        self.assertIn(cid, [x["complaint_id"] for x in my["complaints"]])

        # Section officer cannot unassign (office 0) -> 403:
        st3, _ = self.req("POST", f"/api/officer/complaints/{cid}/update", {"section_office_id": 0}, token=t_sec2)
        self.assertEqual(st3, 403)

        # Supervising Officer CAN reassign it to office 5 (Pinarayi) -> 200:
        t_admin = self.login("admin")
        st4, r4 = self.req("POST", f"/api/officer/complaints/{cid}/update", {"section_office_id": 5, "status": "in_progress", "remark": "Transferred to Pinarayi section crew"}, token=t_admin)
        self.assertEqual(st4, 200)
        self.assertEqual(r4["complaint"]["section_office_id"], 5)

        # Now sec2 can no longer update it (it belongs to office 5):
        st5, _ = self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "closed"}, token=t_sec2)
        self.assertEqual(st5, 403)

    # ---------------- Finding complaints & statuses & history ----------------
    def test_06_find_complaints_by_consumer_phone_name_location_description_and_filters(self):
        cid_target = self.new_complaint(
            consumer_number="6699010000777",
            complaint_category="LOW VOLTAGE",
            description="വെളിച്ചം കുറവാണ് സിനിമ മീട്ടർ ഫാൻ മുരങ്ങുന്നു",
            contact_number="9123456780",
            caller_name="Zuhair Rahman",
            location="Pinarayi school junction",
        )
        self.new_complaint(complaint_category="METER", description="Burnt meter smell", contact_number="9800000001", caller_name="Other Person")

        t_admin = self.login("admin")
        for query in (cid_target, "6699010000777", "123456780", "Zuhair", "Pinarayi", "വെളിച്ചം"):
            st, d = self.req("GET", "/api/officer/dashboard?q=" + urllib.parse.quote(query) + "&scope=all", token=t_admin)
            self.assertEqual(st, 200)
            self.assertIn(cid_target, [x["complaint_id"] for x in d["complaints"]], f"Search failed for {query!r}")

        # Category filter:
        st, dc = self.req("GET", "/api/officer/dashboard?scope=all&category=LOW%20VOLTAGE", token=t_admin)
        self.assertEqual(dc["count"], 1)
        self.assertEqual(dc["complaints"][0]["complaint_id"], cid_target)

        # Status filter before/after update + invalid status rejected cleanly:
        t_admin = self.tokens["admin"]
        st_bad, eb = self.req("POST", f"/api/officer/complaints/{cid_target}/update", {"status": "not_a_status"}, token=t_admin)
        self.assertEqual(st_bad, 400)
        self.assertIn("allowed_statuses", eb)

        self.req("POST", f"/api/officer/complaints/{cid_target}/update", {"status": "closed", "remark": "Voltage corrected"}, token=t_admin)
        _, d_closed = self.req("GET", "/api/officer/dashboard?scope=all&status=closed", token=t_admin)
        self.assertIn(cid_target, [x["complaint_id"] for x in d_closed["complaints"]])

    def test_07_status_history_records_actor_old_new_office_and_remark(self):
        cid = self.new_complaint(complaint_category="NO POWER", description="Full village out", location="Logeshwaram")
        t_sec1 = self.login("sec1")
        self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "assigned", "assigned_to_name": "Gang 3", "remark": "Sent team to feeder"}, token=t_sec1)
        self.req("POST", f"/api/officer/complaints/{cid}/update", {"status": "resolved", "remark": "Fuse replaced at pole 14"}, token=t_sec1)

        st, d = self.req("GET", f"/api/officer/complaints/{cid}", token=t_sec1)
        self.assertEqual(st, 200)
        c = d["complaint"]
        self.assertEqual(c["status"], "resolved")
        self.assertEqual(len(c["history"]), 2)
        self.assertEqual(c["history"][0]["old_status"], "assigned")
        self.assertEqual(c["history"][0]["new_status"], "resolved")
        self.assertIn("Fuse replaced", c["history"][0]["remark"])
        self.assertIn("sec1", c["history"][0]["changed_by"])

    def test_08_linked_call_transcript_and_related_consumer_complaints(self):
        self.req("POST", "/webhook/call-logs", {
            "call_id": "call_777",
            "caller_phone": "9876500011",
            "duration_seconds": 80,
            "ai_summary": "Caller complained about voltage",
            "transcript": [{"speaker": "user", "text": "ലൈറ്റ് വളരെ മങ്ങിയാണ്"}],
        })
        c1 = self.new_complaint(complaint_category="LOW VOLTAGE", consumer_number="6699010000888", contact_number="9876500011", call_id="call_777", location="Pinarayi")
        c2 = self.new_complaint(complaint_category="NO POWER", consumer_number="6699010000888", contact_number="9876500011", location="Pinarayi")

        t5 = self.login("sec5")  # Pinarayi
        st, d = self.req("GET", f"/api/officer/complaints/{c1}", token=t5)
        self.assertEqual(st, 200)
        c = d["complaint"]
        self.assertIsNotNone(c["call_log"])
        self.assertIn("മങ്ങിയാണ്", c["call_log"]["transcript_text"])
        rel_ids = [x["complaint_id"] for x in c["related"]]
        self.assertIn(c2, rel_ids)
        self.assertNotIn(c1, rel_ids)

    def test_09_demo_sample_button_works_for_section_officer_and_admin(self):
        t4 = self.login("sec4")  # Anjarakandy
        st, r = self.req("POST", "/api/officer/demo-sample", {}, token=t4)
        self.assertEqual(st, 200)
        cid = r["complaint_id"]
        st2, det = self.req("GET", f"/api/officer/complaints/{cid}", token=t4)
        self.assertEqual(st2, 200)  # immediately visible to that section officer!
        self.assertEqual(det["complaint"]["section_office_id"], 4)
        self.assertIsNotNone(det["complaint"]["call_log"])

        ta = self.login("admin")
        st3, r3 = self.req("POST", "/api/officer/demo-sample", {}, token=ta)
        self.assertEqual(st3, 200)
        self.assertNotEqual(r3["complaint_id"], cid)

    # ---------------- Migration on user's existing DB ----------------
    def test_10_existing_old_db_migrated_without_losing_rows_and_idempotent(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            old_db = Path(tmp.name) / "pre_existing.sqlite3"
            c = sqlite3.connect(str(old_db))
            c.executescript(BASE_DDL)  # ONLY the original complaints/call_logs schema (no officer columns yet!)
            c.execute(
                "INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, description, raw_json, created_at) VALUES (?,?,?,?,?,?,?)",
                ("KSEB-55555", "registered", "6699010000009", "OLD CATEGORY", "Saved before upgrade", '{"old": true}', "2026-12-20T10:00:00Z"),
            )
            c.commit()
            cols_before = [r[1] for r in c.execute("PRAGMA table_info(complaints)").fetchall()]
            self.assertNotIn("section_office_id", cols_before)
            c.close()

            # Starting server runs init_db -> migration adds columns + officer tables:
            srv = create_backend_server("127.0.0.1", 0, old_db)
            try:
                self.assertEqual(self.db_exec_count(old_db, "complaints"), 1)
                c2 = sqlite3.connect(str(old_db))
                cols_after = [r[1] for r in c2.execute("PRAGMA table_info(complaints)").fetchall()]
                c2.close()
                for col in ("section_office_id", "assigned_to_name", "remarks", "updated_at"):
                    self.assertIn(col, cols_after)
                self.assertEqual(self.db_exec_count(old_db, "officer_users"), 7)
            finally:
                srv.server_close()

            # Change a password in DB, run init_db again (restart) -> custom hash preserved, no duplicate users:
            c3 = sqlite3.connect(str(old_db))
            c3.execute("UPDATE officer_users SET password_hash='custom_hash_keep' WHERE username='admin'")
            c3.commit()
            c3.close()
            srv2 = create_backend_server("127.0.0.1", 0, old_db)
            srv2.server_close()
            self.assertEqual(self.db_exec_count(old_db, "officer_users"), 7)
            self.assertEqual(self.db_exec_one(old_db, "SELECT password_hash FROM officer_users WHERE username='admin'"), "custom_hash_keep")
        finally:
            tmp.cleanup()

    def db_exec_count(self, db_path: Path, tbl: str) -> int:
        c = sqlite3.connect(str(db_path))
        try:
            return int(c.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        finally:
            c.close()

    def db_exec_one(self, db_path: Path, sql: str):
        c = sqlite3.connect(str(db_path))
        try:
            return c.execute(sql).fetchone()[0]
        finally:
            c.close()

    # ---------------- HTML & JS syntax ----------------
    def test_11_officer_dashboard_html_offline_safe_and_js_valid(self):
        st, html = self.req("GET", "/officer")
        self.assertEqual(st, 200)
        for token in ("Section Officer Desk", "loginUser", "statusFilter", "catFilter", "mStatus"):
            self.assertIn(token, html)
        # No external CDN CSS or JS links that would fail offline:
        self.assertNotIn('<script src="http', html)
        self.assertNotIn('<link rel="stylesheet" href="http', html)

        st2, hroot = self.req("GET", "/")
        self.assertEqual(st2, 200)
        self.assertIn("Section Officer Desk", hroot)

        if shutil.which("node"):
            m = re.search(r"<script>([\s\S]*)</script>", html)
            self.assertIsNotNone(m)
            jsf = Path(self.tmp.name) / "officer_ui.js"
            jsf.write_text(m.group(1), encoding="utf-8")
            r = subprocess.run(["node", "--check", str(jsf)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


    def test_12_category_filter_lists_standard_categories_plus_db_categories(self):
        tok = self.login("admin")

        # Even with zero complaints, the filter offers the full standard list:
        st, r = self.req("GET", "/api/officer/dashboard", token=tok)
        self.assertEqual(st, 200, r)
        for cat in STANDARD_CATEGORIES:
            self.assertIn(cat, r["categories"])
        self.assertIn("NO POWER RELATED", r["categories"])
        self.assertIn("STREETLIGHT RELATED", r["categories"])
        self.assertIn("HAZARD/ACCIDENT RELATED", r["categories"])
        self.assertIn("BILLING RELATED", r["categories"])
        self.assertIn("THEFT RELATED", r["categories"])
        self.assertIn("NEW CONNECTION AT DOORSTEPS", r["categories"])
        self.assertIn("MISCONDUCT BY EMPLOYEES", r["categories"])
        self.assertEqual(len(STANDARD_CATEGORIES), 19)
        # Groups by disposition (tickets / report / emergency / guidance / inform):
        groups = r.get("category_groups") or {}
        self.assertIn("BILLING RELATED", groups.get("Registered on the call (tickets)", []))
        self.assertEqual(groups.get("Registered as a report (no WSS ticket number)"), ["THEFT RELATED"])
        self.assertIn("ACCIDENT/EMERGENCY RELATED", groups.get("Emergency hand-off (safety first, then a complaint)", []))
        self.assertIn("SERVICE AT DOORSTEPS", groups.get("Guidance only (procedure, documents, where to apply)", []))
        self.assertIn("DATA CORRECTION", groups.get("Inform and redirect, no ticket (the agent never registers these)", []))
        # ONE canonical list only: free-form stored forms are not separate entries:
        self.assertNotIn("NO POWER", r["categories"])
        self.assertEqual(len(r["categories"]), len(STANDARD_CATEGORIES))

        c_meter = self.new_complaint(
            consumer_number="6000100004", complaint_category="Meter Complaint",
            description="Meter box not working", location="Palayam",
        )
        c_burnt = self.new_complaint(
            consumer_number="6000100005", complaint_category="METER BURNT",
            description="Meter burnt smell", location="Logeshwaram",
        )
        c_bill = self.new_complaint(
            consumer_number="6000100002", complaint_category="BILLING RELATED",
            description="Excess bill amount", location="Neerkunnam",
        )
        c_power = self.new_complaint(
            consumer_number="6000100001", complaint_category="NO POWER",
            description="No current", location="Logeshwaram junction",
        )
        c_street = self.new_complaint(
            complaint_category="Street light not working",
            description="Light off", location="Dharmadam beach road, opposite school gate",
            contact_number="9000000001",
        )
        c_freeform = self.new_complaint(
            consumer_number="6000100007", complaint_category="Vegetation Trimming Request",
            description="Unusual humming sound", location="Neerkunnam",
        )

        # DB-only free-form agent categories are merged into the filter list too:
        st, r = self.req("GET", "/api/officer/dashboard", token=tok)
        self.assertEqual(st, 200, r)
        self.assertIn("Vegetation Trimming Request", r["categories"])
        # Agent wording is stored as subcategory under the one canonical category:
        self.assertNotIn("Meter Complaint", r["categories"])
        self.assertIn("METER RELATED", r["categories"])

        def filtered_ids(category):
            st, rr = self.req("GET", "/api/officer/dashboard?" + urllib.parse.urlencode({"category": category}), token=tok)
            self.assertEqual(st, 200, rr)
            return {c["complaint_id"] for c in rr["complaints"]}

        # Official category names match the subcategory-style values stored on complaints:
        meter_ids = filtered_ids("METER RELATED")
        self.assertIn(c_meter, meter_ids)
        self.assertIn(c_burnt, meter_ids)
        self.assertNotIn(c_power, meter_ids)

        self.assertEqual(filtered_ids("BILLING RELATED"), {c_bill})
        self.assertIn(c_power, filtered_ids("NO POWER RELATED"))
        self.assertIn(c_power, filtered_ids("NO POWER"))
        self.assertIn(c_street, filtered_ids("STREETLIGHT RELATED"))
        self.assertIn(c_street, filtered_ids("Street light not working"))
        self.assertEqual(filtered_ids("Vegetation Trimming Request"), {c_freeform})
        # Original agent wording still finds the complaint via its subcategory:
        self.assertEqual(filtered_ids("Meter Complaint"), {c_meter})


if __name__ == "__main__":
    unittest.main()
