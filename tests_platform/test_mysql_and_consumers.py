"""Tests for:
1) consumers master table (demo seeding, CSV/form add/edit/delete, RBAC & office isolation)
2) Consumer-number -> section_office_id routing in POST /complaints (with safe fallbacks)
3) Follow-up status lookup endpoint /complaints/status (GET & POST, Auth None) reflecting officer updates
4) MySQL 8 mode via a simulated mysql.connector driver (runs MySQLConn SQL, %s binding, migration copy)
   (Optional sqlglot MySQL-dialect parse checks run automatically if sqlglot is installed.)
"""

from __future__ import annotations

import http.client
import json
import re
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from urllib.parse import quote, urlencode

from samvaad_backend.consumers_db import demo_consumer_number
from samvaad_backend.db import init_db
from samvaad_backend.db_backend import MySQLConfig, mysql_statement
from samvaad_backend.migration import check_mysql_connection, migrate_sqlite_to_mysql
from samvaad_backend.server import create_backend_server

try:
    import sqlglot  # type: ignore
except Exception:
    sqlglot = None


def http_req(port: int, method: str, path: str, body=None, token: str = "", raw_text: str | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    payload = None
    if raw_text is not None:
        payload = raw_text.encode("utf-8")
    elif body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {"raw": raw}
        return resp.status, data
    finally:
        conn.close()


# ==============================================================================
# 1) SQLite-mode HTTP tests for consumers, routing, and /complaints/status
# ==============================================================================
class ConsumersAndFollowupSqliteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "consumers_test.sqlite3"
        cls.srv = create_backend_server("127.0.0.1", 0, cls.db_path)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmpdir.cleanup()

    def login(self, username: str, password: str | None = None) -> str:
        pw = password if password is not None else ("admin123" if username == "admin" else "kseb123")
        st, d = http_req(self.port, "POST", "/api/officer/login", {"username": username, "password": pw})
        self.assertEqual(st, 200, d)
        return d["token"]

    def db_query(self, sql: str, params=()):
        c = sqlite3.connect(str(self.db_path))
        try:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute(sql, params).fetchall()]
        finally:
            c.close()

    def test_01_demo_consumers_seeded_and_health_reports_backend(self):
        st, h = http_req(self.port, "GET", "/health")
        self.assertEqual(st, 200)
        self.assertEqual(h["db_backend"], "sqlite")
        self.assertEqual(h["consumers_count"], 60)

        rows = self.db_query("SELECT section_office_id, COUNT(*) AS n, SUM(is_demo) AS demos FROM consumers GROUP BY section_office_id ORDER BY section_office_id")
        self.assertEqual(len(rows), 6)
        for idx, r in enumerate(rows, 1):
            self.assertEqual(r["section_office_id"], idx)
            self.assertEqual(r["n"], 10)
            self.assertEqual(int(r["demos"]), 10)
        # Spot-check first & last demo numbers:
        self.assertIsNotNone(self.db_query("SELECT 1 FROM consumers WHERE consumer_number=?", (demo_consumer_number(1, 1),)))
        self.assertIsNotNone(self.db_query("SELECT 1 FROM consumers WHERE consumer_number=?", (demo_consumer_number(6, 10),)))

    def test_02_consumer_number_routes_to_its_section_office_even_over_location(self):
        cn5 = demo_consumer_number(5, 3)  # SEC-05 Pinarayi consumer
        # Location mentions Thalassery North (office 1) on purpose -> consumer master mapping must win!
        st, res = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn5,
            "complaint_category": "LOW VOLTAGE",
            "description": "വോൾട്ടേജ് കുറവ്",
            "contact_number": "9847001122",
            "location": "Logeshwaram Thalassery North",
        })
        self.assertEqual(st, 200)
        self.assertEqual(set(res.keys()), {"complaint_id", "status"})
        self.assertEqual(res["status"], "registered")
        rows = self.db_query("SELECT section_office_id, is_official_kseb_ticket FROM complaints WHERE complaint_id=?", (res["complaint_id"],))
        self.assertEqual(rows[0]["section_office_id"], 5)
        self.assertEqual(int(rows[0]["is_official_kseb_ticket"]), 0)

        # Only sec5 sees it in their default office queue; sec1 must NOT see it in their office queue:
        t5 = self.login("sec5")
        t1 = self.login("sec1")
        _, d5 = http_req(self.port, "GET", "/api/officer/dashboard?scope=office", token=t5)
        self.assertIn(res["complaint_id"], [x["complaint_id"] for x in d5["complaints"]])
        _, d1 = http_req(self.port, "GET", "/api/officer/dashboard?scope=office", token=t1)
        self.assertNotIn(res["complaint_id"], [x["complaint_id"] for x in d1["complaints"]])

    def test_03_unknown_or_missing_consumer_number_graceful_fallbacks_never_rejected(self):
        # (a) Unknown consumer + known location keyword -> routed by location:
        st1, r1 = http_req(self.port, "POST", "/complaints", {
            "consumer_number": "999999999999",
            "complaint_category": "Street light not working",
            "description": "Light is off near market",
            "location": "Anjarakandy town centre",
        })
        self.assertEqual(st1, 200)
        row1 = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r1["complaint_id"],))[0]
        self.assertEqual(row1["section_office_id"], 4)  # SEC-04 Anjarakandy

        # (b) No consumer number + known location:
        st2, r2 = http_req(self.port, "POST", "/complaints", {
            "complaint_category": "NO POWER",
            "location": "Peravoor town",
        })
        self.assertEqual(st2, 200)
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r2["complaint_id"],))[0]["section_office_id"], 6)

        # (c) Unknown consumer + no matching location -> Unassigned Pool (section_office_id IS NULL):
        st3, r3 = http_req(self.port, "POST", "/complaints", {
            "consumer_number": "8888888888",
            "complaint_category": "FUSE BLOWN",
            "location": "Somewhere unmapped test place",
        })
        self.assertEqual(st3, 200)
        self.assertEqual(set(r3.keys()), {"complaint_id", "status"})
        row3 = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r3["complaint_id"],))[0]
        self.assertIsNone(row3["section_office_id"])
        # And it appears in admin's Unassigned Pool:
        ta = self.login("admin")
        _, ad = http_req(self.port, "GET", "/api/officer/dashboard?scope=unassigned", token=ta)
        self.assertIn(r3["complaint_id"], [x["complaint_id"] for x in ad["complaints"]])

    def test_04_public_consumer_lookup_is_open_and_returns_name_and_phone(self):
        cn2 = demo_consumer_number(2, 4)
        st, d = http_req(self.port, "GET", "/consumers/lookup?consumer_number=" + cn2)
        self.assertEqual(st, 200)
        self.assertTrue(d["found"])
        self.assertTrue(d["verified"])
        self.assertEqual(d["section_office_id"], 2)
        self.assertIn("consumer_name", d)
        self.assertIn("phone", d)
        self.assertTrue(d["phone"])
        self.assertEqual(d["phone_number"], d["phone"])

        st2, d2 = http_req(self.port, "POST", "/consumers/lookup", {"consumer_number": "777777777777"})
        self.assertEqual(st2, 200)
        self.assertFalse(d2["found"])
        self.assertTrue(d2["message_for_caller"])

    def test_05_consumer_rbac_and_csv_import_and_delete_rules(self):
        # Unauthenticated blocked:
        self.assertEqual(http_req(self.port, "GET", "/api/officer/consumers")[0], 401)
        # Section officer sees ONLY their own office consumers (even with office_id override):
        t3 = self.login("sec3")
        st, d = http_req(self.port, "GET", "/api/officer/consumers?office_id=1&q=", token=t3)
        self.assertEqual(st, 200)
        self.assertTrue(len(d["consumers"]) >= 10)
        self.assertTrue(all(c["section_office_id"] == 3 for c in d["consumers"]))
        self.assertEqual(len(d["demo_consumer_sheet"]), 1)
        self.assertEqual(d["demo_consumer_sheet"][0]["office_id"], 3)

        # Section officer cannot create, import, or delete consumers:
        self.assertEqual(http_req(self.port, "POST", "/api/officer/consumers", {
            "consumer_number": "6300000001", "section_office_id": 3
        }, token=t3)[0], 403)
        self.assertEqual(http_req(self.port, "POST", "/api/officer/consumers/import", {
            "csv": "consumer_number,section_office_id\n6300000002,3\n"
        }, token=t3)[0], 403)
        self.assertEqual(http_req(self.port, "POST", "/api/officer/consumers/delete", {
            "consumer_number": demo_consumer_number(3, 1)
        }, token=t3)[0], 403)

        # Admin CAN create via form, import via CSV (flexible office formats), and delete:
        ta = self.login("admin")
        st_f, df = http_req(self.port, "POST", "/api/officer/consumers", {
            "consumer_number": "6300111222", "consumer_name": "Anwar Sadath", "section_office_id": 2, "area": "Dharmadam"
        }, token=ta)
        self.assertEqual(st_f, 200, df)
        self.assertEqual(df["consumer"]["section_office_id"], 2)

        csv_text = (
            "consumer_number,consumer_name,section_office,area,phone\n"
            "6300222333,Meera Krishnan,SEC-04,Anjarakandy,9847111111\n"
            "6300333444,Binoy Joseph,5,Keezhallur,9847222222\n"
            "6300444555,Thalassery Test Office,Pinarayi,Kadirur,9847333333\n"
            "6300555666,Bad Office Person,999,Nowhere,\n"
        )
        # Use plain office name in 'section_office' column for row 3 test as well:
        csv_text = csv_text.replace("6300333444,Binoy Joseph,5,", "6300333444,Binoy Joseph,6,")
        st_i, di = http_req(self.port, "POST", "/api/officer/consumers/import", {"csv": csv_text}, token=ta)
        self.assertEqual(st_i, 200, di)
        self.assertEqual(di["created"], 3)
        self.assertEqual(di["skipped"], 1)
        self.assertEqual(len(di["errors"]), 1)

        # Test that 'office' column header with office name works via rows import too:
        st_r, dr = http_req(self.port, "POST", "/api/officer/consumers/import", {
            "rows": [{"consumer_number": "6300666777", "consumer_name": "Area Based", "office": "Pinarayi", "area": "Pinarayi town"}]
        }, token=ta)
        self.assertEqual(st_r, 200, dr)
        self.assertEqual(dr["created"], 1)

        # Routing follows the newly imported consumers immediately:
        for cn, expected_oid in (("6300111222", 2), ("6300222333", 4), ("6300333444", 6), ("6300666777", 5)):
            _, cr = http_req(self.port, "POST", "/complaints", {
                "consumer_number": cn, "complaint_category": "NO POWER", "description": "Test routing after import"
            })
            row = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cr["complaint_id"],))[0]
            self.assertEqual(row["section_office_id"], expected_oid, f"Consumer {cn} not mapped to office {expected_oid}")

        # Deleting consumer removes master mapping for future routing, never deletes logged complaints:
        st_del, d_del = http_req(self.port, "POST", "/api/officer/consumers/delete", {"consumer_number": "6300111222"}, token=ta)
        self.assertEqual(st_del, 200)
        self.assertTrue(d_del["deleted"])
        self.assertFalse(http_req(self.port, "GET", "/consumers/lookup?consumer_number=6300111222")[1]["found"])
        # Previously logged complaint with that consumer still exists:
        still = self.db_query("SELECT complaint_id FROM complaints WHERE consumer_number='6300111222'")
        self.assertEqual(len(still), 1)

    def test_06_followup_status_by_ref_or_consumer_reflects_officer_updates(self):
        cn = demo_consumer_number(3, 7)  # SEC-03 Tellicherry Seaport
        st1, c1 = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn, "complaint_category": "METER BURNT",
            "description": "മീറ്റർ കത്തി കരിയിച്ചു", "location": "Fort Road"
        })
        self.assertEqual(st1, 200)
        cid1 = c1["complaint_id"]
        # Add a second complaint for same consumer so consumer_number lookup returns latest:
        _, c2 = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn, "complaint_category": "LOW VOLTAGE", "description": "Fan running slow"
        })
        cid2 = c2["complaint_id"]

        # 1) GET by ref_number (Auth None):
        st, s1 = http_req(self.port, "GET", f"/complaints/status?ref_number={quote(cid1)}")
        self.assertEqual(st, 200)
        self.assertTrue(s1["found"])
        self.assertEqual(s1["status"], "registered")
        self.assertEqual(s1["status_label"], "Registered")
        self.assertEqual(s1["section_office_id"], 3)
        self.assertIn("Tellicherry Seaport", s1["section_office_name"])
        self.assertIn(cid1, s1["message_for_caller"])
        for key in ("status", "status_label", "complaint_category", "location", "section_office_name"):
            self.assertIn(key, s1)

        # Also complaint_id query param, and normalised "kseb" without hyphen:
        _, s1b = http_req(self.port, "GET", "/complaints/status?complaint_id=" + quote(cid1.lower()))
        self.assertEqual(s1b["complaint_id"], cid1)

        # 2) Section officer sec3 updates status to in_progress, then admin sets resolved:
        t3 = self.login("sec3")
        st_u, du = http_req(self.port, "POST", f"/api/officer/complaints/{quote(cid1)}/update", {
            "status": "in_progress", "remark": "Staff checking meter at Fort Road"
        }, token=t3)
        self.assertEqual(st_u, 200, du)

        _, s_inp = http_req(self.port, "GET", f"/complaints/status?complaint_id={quote(cid1)}")
        self.assertEqual(s_inp["status"], "in_progress")
        self.assertEqual(s_inp["status_label"], "In Progress")
        self.assertIn("in progress", s_inp["message_for_caller"].lower())

        ta = self.login("admin")
        st_u2, _ = http_req(self.port, "POST", f"/api/officer/complaints/{quote(cid1)}/update", {
            "status": "resolved", "remark": "New meter installed"
        }, token=ta)
        self.assertEqual(st_u2, 200)

        # POST /complaints/status with JSON body ref_number:
        stp, sp = http_req(self.port, "POST", "/complaints/status", {"ref_number": cid1})
        self.assertEqual(stp, 200)
        self.assertEqual(sp["status"], "resolved")
        self.assertEqual(sp["status_label"], "Resolved")
        self.assertIn("resolved", sp["message_for_caller"].lower())

        # 3) Follow-up lookup by consumer_number returns most recent complaint + summary list:
        _, by_cn = http_req(self.port, "POST", "/complaints/status", {"consumer_number": cn})
        self.assertTrue(by_cn["found"])
        self.assertEqual(by_cn["complaint_id"], cid2)  # latest id first
        self.assertEqual(by_cn["matched_by"], "consumer_number")
        self.assertEqual(len(by_cn["recent_complaints"]), 2)

        # 4) Missing ref or missing consumer -> HTTP 200 with found=False and polite message_for_caller:
        for body in ({"ref_number": "KSEB-99999999"}, {"consumer_number": "700000000099"}):
            st_nf, d_nf = http_req(self.port, "POST", "/complaints/status", body)
            self.assertEqual(st_nf, 200)
            self.assertFalse(d_nf["found"])
            self.assertTrue(len(d_nf["message_for_caller"]) > 15)
        # And route never collided with generic /complaints/<complaint_id> handler:
        st_g, d_g = http_req(self.port, "GET", "/complaints/" + quote(cid1))
        self.assertEqual(st_g, 200)
        self.assertEqual(d_g["complaint_id"], cid1)

    def test_07_new_issues_route_to_corresponding_section_via_area_phone_or_consumer(self):
        # (a) English "Thalassery" and tester-style strings now map to SEC-03 (Thalassery Town):
        for loc in ("Thalassery", "Thalassery test road, sector 3", "Thalassery Town", "Tellicherry"):
            _, r = http_req(self.port, "POST", "/complaints", {
                "consumer_number": "5551234567", "complaint_category": "NO POWER", "location": loc
            })
            soid = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r["complaint_id"],))[0]["section_office_id"]
            self.assertEqual(soid, 3, f"Expected {loc!r} -> SEC-03, got {soid}")

        # (b) Malayalam localities map to their section offices:
        ml_cases = [
            ("ധർമ്മാടം", 2), ("പൊക്കുന്ന്", 2), ("ചോക്ലി", 2),
            ("തലശ്ശേരി", 3), ("തലശേരി", 3), ("തലശ്ശേരി വടക്ക്", 1),
            ("ലോഗേശ്വരം", 1), ("നീർക്കുന്നം", 1),
            ("അഞ്ചരക്കണ്ടി", 4), ("മാമ്പലം", 4), ("കണ്ണവം", 4),
            ("പിന്നറായി", 5), ("കീഴല്ലൂർ", 5), ("കാദിരൂർ", 5),
            ("പേരാവൂർ", 6), ("കൂട്ടുപുഴ", 6), ("കാനിച്ചാർ", 6),
        ]
        for loc, expected_oid in ml_cases:
            _, r = http_req(self.port, "POST", "/complaints", {
                "complaint_category": "NO POWER", "location": loc  # no consumer number at all!
            })
            soid = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r["complaint_id"],))[0]["section_office_id"]
            self.assertEqual(soid, expected_oid, f"Malayalam {loc!r} should route to office {expected_oid}, got {soid}")

        # Specific locality beats generic "Thalassery" in same location string:
        for loc, expected_oid in (("Dharmadam, Thalassery", 2), ("Dharmadam beach road", 2), ("Logeshwaram, Thalassery", 1), ("Pinarayi, Kannur road", 5)):
            _, r = http_req(self.port, "POST", "/complaints", {"complaint_category": "LOW VOLTAGE", "location": loc})
            soid = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r["complaint_id"],))[0]["section_office_id"]
            self.assertEqual(soid, expected_oid, f"{loc!r} should map to office {expected_oid}")

        # Area passed inside description OR `area` field alias OR `ward` alias:
        _, rd = http_req(self.port, "POST", "/complaints", {"complaint_category": "NO POWER", "description": "ഞങ്ങളുടെ പിന്നറായിൽ കറന്റ് ഇല്ല"})
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (rd["complaint_id"],))[0]["section_office_id"], 5)
        _, ra = http_req(self.port, "POST", "/complaints", {"complaint_category": "NO POWER", "area": "Peravoor town"})
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (ra["complaint_id"],))[0]["section_office_id"], 6)

        # Phone fallback: caller doesn't give consumer number, gives phone registered in consumers table -> their office:
        known_phone = self.db_query("SELECT phone FROM consumers WHERE section_office_id=5 LIMIT 1")[0]["phone"]
        _, rp = http_req(self.port, "POST", "/complaints", {"complaint_category": "NO POWER", "contact_number": "+91 " + known_phone})
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (rp["complaint_id"],))[0]["section_office_id"], 5)

        # Malayalam numerals in consumer_number map via consumers master:
        cn1 = demo_consumer_number(1, 4)
        ml_cn = "".join(chr(0x0D66 + int(c)) if c.isdigit() else c for c in cn1)
        _, rm = http_req(self.port, "POST", "/complaints", {"consumer_number": ml_cn, "complaint_category": "NO POWER"})
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (rm["complaint_id"],))[0]["section_office_id"], 1)

        # Unknown place outside the 6 demo areas -> Unassigned Pool (never rejected), and auto-route leaves true unknowns alone:
        _, ru0 = http_req(self.port, "POST", "/complaints", {"consumer_number": "9990001112", "complaint_category": "NO POWER", "location": "Kasaragod distant town"})
        cid_un = ru0["complaint_id"]
        self.assertIsNone(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cid_un,))[0]["section_office_id"])

        # Auto-route endpoint RBAC:
        self.assertEqual(http_req(self.port, "POST", "/api/officer/route-unassigned", {})[0], 401)
        t1 = self.login("sec1")
        self.assertEqual(http_req(self.port, "POST", "/api/officer/route-unassigned", {}, token=t1)[0], 403)

        # Put 2 directly-created unassigned rows with recoverable area into DB (simulate older unassigned rows) and auto-route:
        from samvaad_backend.db import insert_complaint
        # Force insert with section_office_id NULL after disabling location? Insert via SQL to simulate old rows:
        c = sqlite3.connect(str(self.db_path))
        try:
            for ref, loc in (("KSEB-OLD-TEST-1", "Dharmadam market"), ("KSEB-OLD-TEST-2", "Peravoor junction")):
                c.execute("INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, description, location, raw_json, created_at, section_office_id) VALUES (?,?,?,?,?,?,?,?,NULL)",
                          (ref, "registered", "", "NO POWER", "Old unassigned test", loc, "{}", "2026-12-01T00:00:00Z"))
            c.commit()
        finally:
            c.close()

        ta = self.login("admin")
        st_ar, r_ar = http_req(self.port, "POST", "/api/officer/route-unassigned", {}, token=ta)
        self.assertEqual(st_ar, 200, r_ar)
        self.assertGreaterEqual(r_ar["routed"], 2)
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id='KSEB-OLD-TEST-1'")[0]["section_office_id"], 2)
        self.assertEqual(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id='KSEB-OLD-TEST-2'")[0]["section_office_id"], 6)
        # Truly unknown place stays safely in Unassigned Pool:
        self.assertIsNone(self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cid_un,))[0]["section_office_id"])

        # /tester raw tester HTML includes demo consumer numbers & mapping display helper:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/tester")
        thtml = conn.getresponse().read().decode("utf-8")
        conn.close()
        self.assertIn("POST /complaints", thtml)
        self.assertIn("DEMO_ROUTE_SAMPLES", thtml)
        self.assertIn("6000500001", thtml)

    def test_08_agent_validates_by_consumer_number_last5_or_phone_with_name_and_phone(self):
        # Columns exist in DB:
        c = sqlite3.connect(str(self.db_path))
        try:
            cols = {r[1] for r in c.execute("PRAGMA table_info(consumers)").fetchall()}
        finally:
            c.close()
        self.assertIn("consumer_name", cols)
        self.assertIn("phone", cols)

        # 1) Full consumer number -> unique verified match with name + phone:
        st, r = http_req(self.port, "GET", "/consumers/lookup?consumer_number=6000500003")
        self.assertEqual(st, 200)
        self.assertTrue(r["found"] and r["verified"])
        self.assertFalse(r["multiple_matches"])
        self.assertEqual(r["consumer_name"], "Suresh Kumar A.")
        self.assertEqual(r["phone"], "9440050003")
        self.assertEqual(r["phone_number"], "9440050003")
        self.assertEqual(r["last5"], "00003")
        self.assertEqual(r["section_office_id"], 5)
        self.assertEqual(r["section_office_short_name"], "Pinarayi")

        # 2) By PHONE number (GET query 'phone', 'phone_number', with +91 & dashes, and POST body):
        st, p1 = http_req(self.port, "GET", "/consumers/lookup?phone=9440050003")
        self.assertEqual(st, 200)
        self.assertTrue(p1["verified"])
        self.assertEqual(p1["consumer_number"], "6000500003")
        self.assertEqual(p1["consumer_name"], "Suresh Kumar A.")
        self.assertEqual(p1["phone"], "9440050003")

        _, p2 = http_req(self.port, "GET", "/consumers/lookup?phone_number=%2B91-94400-50003")
        self.assertTrue(p2["verified"], p2)
        self.assertEqual(p2["consumer_number"], "6000500003")

        _, p3 = http_req(self.port, "POST", "/consumers/lookup", {"phone": "9440010001"})
        self.assertTrue(p3["verified"], p3)
        self.assertEqual(p3["consumer_number"], "6000100001")
        self.assertEqual(p3["section_office_id"], 1)

        _, p4 = http_req(self.port, "POST", "/consumers/lookup", {"contact_number": "9440060010"})
        self.assertTrue(p4["verified"], p4)
        self.assertEqual(p4["consumer_number"], "6000600010")
        self.assertEqual(p4["section_office_id"], 6)

        # 3) By LAST 5 DIGITS (multi-match on demo numbering -> asks for area or phone, doesn't guess one person):
        st, m = http_req(self.port, "GET", "/consumers/lookup?last5=00003")
        self.assertEqual(st, 200)
        self.assertTrue(m["found"])
        self.assertFalse(m["verified"])
        self.assertTrue(m["multiple_matches"])
        self.assertEqual(m["match_count"], 6)  # one consumer ending 00003 in each of SEC-01..SEC-06
        self.assertEqual(len(m["matches"]), 6)
        self.assertNotIn("consumer_name", m)  # no single top-level name to accidentally read to wrong person!
        self.assertTrue(all("consumer_name" in item and "phone" in item and "consumer_number" in item for item in m["matches"]))

        # Narrow last5 by area -> unique verified consumer (6000500003's office is Pinarayi SEC-05):
        _, m2 = http_req(self.port, "GET", "/consumers/lookup?last5=00003&area=Pinarayi")
        self.assertTrue(m2["verified"], m2)
        self.assertEqual(m2["consumer_number"], "6000500003")

        # 4) Custom real-style consumer (11 digits so last5 '67890' is unique!) added via admin API:
        ta = self.login("admin")
        st_c, cres = http_req(self.port, "POST", "/api/officer/consumers", {
            "consumer_number": "61234567890", "consumer_name": "Sajid Real Test", "section_office_id": 3,
            "area": "Fort Road", "phone": "9847098765"
        }, token=ta)
        self.assertEqual(st_c, 200, cres)

        _, by_l5 = http_req(self.port, "GET", "/consumers/lookup?last5=67890")
        self.assertTrue(by_l5["verified"], by_l5)
        self.assertEqual(by_l5["consumer_number"], "61234567890")
        self.assertEqual(by_l5["consumer_name"], "Sajid Real Test")
        self.assertEqual(by_l5["phone"], "9847098765")
        self.assertEqual(by_l5["section_office_id"], 3)

        # Passing last-5 inside `consumer_number` itself (so existing Samvaad param name works too!):
        _, by_c_short = http_req(self.port, "POST", "/consumers/lookup", {"consumer_number": "67890"})
        self.assertTrue(by_c_short["verified"], by_c_short)
        self.assertEqual(by_c_short["consumer_number"], "61234567890")

        # 5) Not found & empty input -> HTTP 200 with found=false & polite message (never rejects tool call):
        st_n, n1 = http_req(self.port, "GET", "/consumers/lookup?phone=9000000001")
        self.assertEqual(st_n, 200)
        self.assertFalse(n1["found"])
        self.assertFalse(n1["verified"])
        self.assertTrue(n1["message_for_caller"])
        st_e, e1 = http_req(self.port, "GET", "/consumers/lookup")
        self.assertEqual(st_e, 200)
        self.assertFalse(e1["found"])
        self.assertTrue(e1["message_for_caller"])

        # 6) Full end-to-end agent flow: validated by phone -> uses returned full consumer_number in POST /complaints:
        _, new_c = http_req(self.port, "POST", "/complaints", {
            "consumer_number": p1["consumer_number"], "complaint_category": "NO POWER", "contact_number": p1["phone"]
        })
        self.assertEqual(new_c["status"], "registered")
        self.assertEqual(set(new_c.keys()), {"complaint_id", "status"})
        self.assertEqual(
            self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (new_c["complaint_id"],))[0]["section_office_id"],
            5,
        )

        # Officer dashboard HTML includes Phone column and validation tester card:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/officer")
        ohtml = conn.getresponse().read().decode("utf-8")
        conn.close()
        self.assertIn("<th>Phone</th>", ohtml)
        self.assertIn("Agent DB Validation Lookup", ohtml)

    def test_09_seeded_rows_use_real_names_and_old_demo_labels_migrate_on_restart(self):
        # Fresh seed: real office / consumer / officer names, no demo labels:
        self.assertEqual(self.db_query("SELECT name FROM section_offices WHERE id=2")[0]["name"], "Thalassery South Section")
        self.assertEqual(self.db_query("SELECT consumer_name FROM consumers WHERE consumer_number='6000500003'")[0]["consumer_name"], "Suresh Kumar A.")
        self.assertNotIn("Demo", self.db_query("SELECT full_name FROM officer_users WHERE username='admin'")[0]["full_name"])
        self.assertEqual(self.db_query("SELECT COUNT(*) AS n FROM consumers WHERE consumer_name LIKE 'Demo Consumer%'")[0]["n"], 0)

        # Simulate an OLD database (labels from before the real-name rename) + one manual edit:
        c = sqlite3.connect(str(self.db_path))
        try:
            c.execute("UPDATE section_offices SET name='Thalassery South Demo Section' WHERE id=2")
            c.execute("UPDATE officer_users SET full_name='Supervising Officer (All Sections - Demo)' WHERE username='admin'")
            c.execute("UPDATE consumers SET consumer_name='Demo Consumer 5-03' WHERE consumer_number='6000500003'")
            c.execute("UPDATE consumers SET consumer_name='Manually Edited Name' WHERE consumer_number='6000100001'")
            c.commit()
        finally:
            c.close()

        init_db(self.db_path)  # server-restart path: migrates seeded demo labels only

        self.assertEqual(self.db_query("SELECT name FROM section_offices WHERE id=2")[0]["name"], "Thalassery South Section")
        self.assertEqual(self.db_query("SELECT full_name FROM officer_users WHERE username='admin'")[0]["full_name"], "Supervising Officer (All Sections)")
        self.assertEqual(self.db_query("SELECT consumer_name FROM consumers WHERE consumer_number='6000500003'")[0]["consumer_name"], "Suresh Kumar A.")
        # A name edited manually is preserved (only still-demo-labelled rows are renamed):
        self.assertEqual(self.db_query("SELECT consumer_name FROM consumers WHERE consumer_number='6000100001'")[0]["consumer_name"], "Manually Edited Name")
        self.assertEqual(self.db_query("SELECT COUNT(*) AS n FROM consumers WHERE consumer_name LIKE 'Demo Consumer%'")[0]["n"], 0)

        # Public lookup still returns the real name + clean short office name:
        st, r = http_req(self.port, "GET", "/consumers/lookup?consumer_number=6000500003")
        self.assertEqual(st, 200, r)
        self.assertEqual(r["consumer_name"], "Suresh Kumar A.")
        self.assertEqual(r["section_office_short_name"], "Pinarayi")

    def test_10_section_verify_endpoint_and_agent_section_office_routing(self):
        # --- POST /sections/verify: exact, fuzzy and none (exact response keys) ---
        exact_keys = {"found", "section_office_short_name", "match_type", "message_for_caller"}
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Pinarayi"})
        self.assertEqual(st, 200, r)
        self.assertEqual(set(r.keys()), exact_keys)
        self.assertEqual(r, {
            "found": True,
            "section_office_short_name": "Pinarayi",
            "match_type": "exact",
            "message_for_caller": "Section office confirmed: Pinarayi section.",
        })

        # Case/extra spaces and "Section Office" wording still match cleanly:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "  thalassery   NORTH section office "})
        self.assertEqual((r["section_office_short_name"], r["match_type"]), ("Thalassery North", "exact"))

        # Close-but-not-exact spoken spellings are fuzzy (never the neighbouring office):
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "thalassery norht"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Thalassery North", "fuzzy"))
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Anjarakandi", "area": "Kannavam"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Anjarakandy", "fuzzy"))

        # Office codes verify exactly; GET + /api alias work too:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "5"})
        self.assertEqual((r["section_office_short_name"], r["match_type"]), ("Pinarayi", "exact"))
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "SEC-04"})
        self.assertEqual((r["section_office_short_name"], r["match_type"]), ("Anjarakandy", "exact"))
        st, r = http_req(self.port, "GET", "/sections/verify?section_name=Peravoor")
        self.assertEqual((r["found"], r["section_office_short_name"]), (True, "Peravoor"))
        st, r = http_req(self.port, "POST", "/api/sections/verify", {"section_name": "Pinarayi"})
        self.assertEqual(st, 200, r)

        # Unknown / empty names: found=false, match_type "none", empty short name:
        for body in ({"section_name": "Kozhikode"}, {"section_name": ""}, {}):
            st, r = http_req(self.port, "POST", "/sections/verify", body)
            self.assertEqual(st, 200, r)
            self.assertEqual(set(r.keys()), exact_keys)
            self.assertEqual(r["found"], False)
            self.assertEqual(r["section_office_short_name"], "")
            self.assertEqual(r["match_type"], "none")

        # --- Area cross-check: reported area must fall under the matched section ---
        # The Dharmadam scenario from the live call: North must NOT verify, South must:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery North", "area": "Dharmadam"})
        self.assertEqual(st, 200, r)
        self.assertEqual(set(r.keys()), exact_keys)
        self.assertEqual(r["found"], False)
        self.assertEqual(r["section_office_short_name"], "")
        self.assertEqual(r["match_type"], "none")
        self.assertIn("does not cover Dharmadam", r["message_for_caller"])
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery South", "area": "Dharmadam"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Thalassery South", "exact"))
        # Fuzzy section name with a mismatched area is likewise not found:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "thalassery norht", "area": "Dharmadam"})
        self.assertEqual((r["found"], r["match_type"]), (False, "none"))
        # Area under the matched section (incl. fuzzy-spoken "Lokeshwaram") verifies:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery North", "area": "Lokeshwaram"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Thalassery North", "exact"))
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery South", "area": "Lokeshwaram"})
        self.assertEqual((r["found"], r["match_type"]), (False, "none"))
        # Long area phrases containing a covered locality still cross-check:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery North", "area": "Dharmadam near Govt School"})
        self.assertEqual((r["found"], r["match_type"]), (False, "none"))
        # An area recognisable under no section does not confirm the named section:
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery North", "area": "Zzzzzunknown"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (False, "", "none"))
        # No area reported: the section name alone decides (unchanged):
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Thalassery North"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Thalassery North", "exact"))

        # Wide sound-alike set applies to the section check too (fold-equal
        # spellings come back as fuzzy with the canonical short name):
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Perapur", "area": "Peravoor"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Peravoor", "fuzzy"))
        st, r = http_req(self.port, "POST", "/sections/verify", {"section_name": "Talassery South", "area": "Dharmadam"})
        self.assertEqual((r["found"], r["section_office_short_name"], r["match_type"]), (True, "Thalassery South", "fuzzy"))

        # --- register_complaint accepts section_office; stored + routed ---
        st, res = http_req(self.port, "POST", "/complaints", {
            "complaint_category": "NO POWER RELATED",
            "description": "Power off since morning",
            "location": "Somewhere near temple",
            "section_office": "Pinarayi",
        })
        self.assertEqual(st, 200, res)
        self.assertEqual(set(res.keys()), {"complaint_id", "status"})
        row = self.db_query("SELECT section_office_id, section_office, extra_json FROM complaints WHERE complaint_id=?", (res["complaint_id"],))[0]
        self.assertEqual(row["section_office_id"], 5)
        self.assertEqual(row["section_office"], "Pinarayi")
        self.assertEqual(json.loads(row["extra_json"]).get("office_routing_source"), "agent_section_office")

        # Code form works, and a theft report without a consumer number is
        # still registered (flagged in extra_json, never rejected):
        st, res = http_req(self.port, "POST", "/complaints", {
            "complaint_category": "THEFT RELATED",
            "description": "Cable stolen from the line",
            "location": "Beach Road",
            "section_office": "SEC-03",
        })
        self.assertEqual(st, 200, res)
        row = self.db_query("SELECT section_office_id, section_office, extra_json FROM complaints WHERE complaint_id=?", (res["complaint_id"],))[0]
        self.assertEqual(row["section_office_id"], 3)
        self.assertEqual(row["section_office"], "SEC-03")
        self.assertTrue(json.loads(row["extra_json"]).get("theft_without_consumer_number"))

        # Agent-sent section wins over the consumer-number mapping:
        cn1 = demo_consumer_number(1, 1)  # SEC-01 consumer
        st, res = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn1,
            "complaint_category": "LINE RELATED",
            "description": "Line low lying",
            "location": "Palayam",
            "section_office": "Pinarayi",
        })
        self.assertEqual(st, 200, res)
        row = self.db_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (res["complaint_id"],))[0]
        self.assertEqual(row["section_office_id"], 5)

        # Empty section_office routes exactly as before (consumer number wins):
        cn5 = demo_consumer_number(5, 3)
        st, res = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn5,
            "complaint_category": "METER RELATED",
            "description": "Meter burnt",
            "location": "Logeshwaram Thalassery North",
            "section_office": "",
        })
        self.assertEqual(st, 200, res)
        row = self.db_query("SELECT section_office_id, section_office FROM complaints WHERE complaint_id=?", (res["complaint_id"],))[0]
        self.assertEqual(row["section_office_id"], 5)
        self.assertIn(row["section_office"], ("", None))

        # An unrecognised section_office falls through to today's routing (never rejected):
        st, res = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn1,
            "complaint_category": "LINE RELATED",
            "description": "Conductor snapped",
            "location": "Palayam",
            "section_office": "Nowhereville",
        })
        self.assertEqual(st, 200, res)
        row = self.db_query("SELECT section_office_id, section_office FROM complaints WHERE complaint_id=?", (res["complaint_id"],))[0]
        self.assertEqual(row["section_office_id"], 1)
        self.assertEqual(row["section_office"], "Nowhereville")


# ==============================================================================
# 2) Simulated mysql.connector driver backed by an isolated per-DB SQLite store
#    (so MySQLConn SQL translation, schema init, routes & migration run end-to-end)
# ==============================================================================

def _split_top_level_commas(body: str) -> list[str]:
    parts, cur, depth = [], [], 0
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _col_def_to_sqlite(raw: str) -> str:
    m = re.match(r"^(`?\w+`?)\s+(.+)$", raw.strip(), flags=re.S)
    if not m:
        return raw
    name, rest = m.group(1).strip("`"), m.group(2)
    up = rest.upper()
    # PRIMARY KEY / UNIQUE / NOT NULL / DEFAULT '...' kept; strip MySQL engine/key clauses separately
    tail_pk = " PRIMARY KEY AUTOINCREMENT" if "AUTO_INCREMENT" in up else ""
    if "INT" in up:
        typ = "INTEGER"
    elif "DOUBLE" in up or "FLOAT" in up or "REAL" in up:
        typ = "REAL"
    else:
        typ = "TEXT"
    nn = " NOT NULL" if "NOT NULL" in up else ""
    dm = re.search(r"DEFAULT\s+('(?:[^']|'')*'|\d+)", rest, flags=re.I)
    default = f" DEFAULT {dm.group(1)}" if dm else ""
    pk_only = ""
    if "PRIMARY KEY" in up and not tail_pk:
        pk_only = " PRIMARY KEY"
    uq = " UNIQUE" if re.search(r"\bUNIQUE\b", up) and "UNIQUE KEY" not in up else ""
    return f"{name} {typ}{tail_pk}{pk_only}{nn}{default}{uq}"


def mysql_ddl_to_sqlite_table(ddl: str) -> str:
    m = re.search(r"CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\(", ddl, flags=re.I)
    tname = m.group(1)
    start = ddl.index("(", m.start()) + 1
    # Find matching closing paren of the column list:
    depth, end = 1, start
    while end < len(ddl) and depth > 0:
        if ddl[end] == "(":
            depth += 1
        elif ddl[end] == ")":
            depth -= 1
        end += 1
    inner = ddl[start:end - 1]
    cols_sql: list[str] = []
    uniques: list[str] = []
    for part in _split_top_level_commas(inner):
        pu = part.upper()
        if pu.startswith("KEY "):
            continue
        if pu.startswith("UNIQUE KEY"):
            kpos = part.find("(")
            kend = part.rfind(")")
            uniques.append("UNIQUE (" + part[kpos + 1:kend] + ")")
            continue
        cols_sql.append(_col_def_to_sqlite(part))
    all_defs = cols_sql + uniques
    return f"CREATE TABLE IF NOT EXISTS {tname} ({', '.join(all_defs)})"


class _FakeMysqlServerState:
    def __init__(self):
        self.databases: dict[str, sqlite3.Connection] = {}
        self.databases_created: list[str] = []
        self.sql_seen: list[str] = []
        self.closed_conns = 0

    def db_conn(self, db_name: str) -> sqlite3.Connection:
        key = db_name or "__server__"
        if key not in self.databases:
            c = sqlite3.connect(":memory:", check_same_thread=False)
            self.databases[key] = c
        return self.databases[key]


class _FakeCursor:
    def __init__(self, conn: "_FakeMysqlConnection"):
        self.c = conn
        self._results: list[tuple] = []
        self._col_names: list[str] = []
        self.rowcount = 0
        self.lastrowid = None
        self.with_rows = False

    @property
    def column_names(self):
        return self._col_names

    def close(self):
        pass

    def execute(self, sql: str, params=None):
        params = tuple(params or ())
        state: _FakeMysqlServerState = self.c.state
        state.sql_seen.append(sql)
        # Invariants of our MySQL driver wrapper:
        # - mysql_statement must have converted every '?' to '%s' before mysql.connector runs.
        assert "?" not in sql, f"Unconverted '?' placeholder reached MySQL driver: {sql}"
        # - sqlite-only statements must never be sent to MySQL:
        up_check = sql.lstrip().upper()
        assert not up_check.startswith("PRAGMA"), f"PRAGMA sent to MySQL: {sql}"
        assert not up_check.startswith("BEGIN IMMEDIATE"), f"BEGIN IMMEDIATE sent to MySQL: {sql}"

        # Optional static SQL grammar validation via sqlglot in MySQL dialect (with safely interpolated literals):
        if sqlglot is not None and not up_check.startswith("ALTER TABLE") and "information_schema.columns" not in sql.lower():
            try:
                safe_lits = []
                for p in params:
                    if p is None:
                        safe_lits.append("NULL")
                    elif isinstance(p, (int, float)):
                        safe_lits.append(str(p))
                    else:
                        sval = str(p).replace("\\", "\\\\").replace("'", "\\'")
                        safe_lits.append("'" + sval + "'")
                it = iter(safe_lits)
                lit_sql = re.sub(r"%s", lambda _m: next(it), sql)
                sqlglot.parse(lit_sql, read="mysql")
            except AssertionError:
                raise
            except Exception as exc:
                raise AssertionError(f"sqlglot MySQL parse failed for: {sql}\nError: {exc}") from exc

        low = sql.lower()
        sqlite_db = state.db_conn(self.c.database)

        # 1) CREATE DATABASE
        if up_check.startswith("CREATE DATABASE"):
            m = re.search(r"CREATE DATABASE IF NOT EXISTS\s+`?(\w+)`?", sql, flags=re.I)
            dbn = m.group(1) if m else self.c.database
            state.databases_created.append(dbn)
            state.db_conn(dbn)  # ensure exists
            self.rowcount = 0
            self.lastrowid = 0
            self.with_rows = False
            self._results, self._col_names = [], []
            return

        # 2) SELECT VERSION()
        if "select version()" in low:
            self._results = [("8.0.39-fake",)]
            self._col_names = ["VERSION()"]
            self.rowcount = len(self._results)
            self.with_rows = True
            return

        # 3) information_schema.columns lookups (from MySQLConn.table_columns)
        if "information_schema.columns" in low:
            tbl = params[1] if len(params) > 1 else params[0]
            rows = sqlite_db.execute(f"PRAGMA table_info({tbl})").fetchall()
            self._results = [(r[1],) for r in rows]
            self._col_names = ["COLUMN_NAME"]
            self.rowcount = len(self._results)
            self.with_rows = True
            return

        # 4) MySQL DDL
        if "create table" in low and "engine=" in low:
            s_ddl = mysql_ddl_to_sqlite_table(sql)
            # Remove NOT NULL on extra TEXT cols? SQLite enforces NOT NULL when provided — our inserts provide values.
            try:
                sqlite_db.execute(s_ddl)
                sqlite_db.commit()
            except Exception as e:
                raise AssertionError(f"Fake MySQL DDL execution failed:\nSQLITE DDL: {s_ddl}\nFROM MYSQL: {sql}\n{e}") from e
            self.rowcount, self.lastrowid, self.with_rows = 0, 0, False
            self._results, self._col_names = [], []
            return

        if up_check.startswith("ALTER TABLE"):
            if "auto_increment" in low:
                m = re.search(r"AUTO_INCREMENT\s*=\s*(\d+)", sql, flags=re.I)
                nxt = int(m.group(1)) if m else 1
                tbl = "complaints"
                sqlite_db.execute("DELETE FROM sqlite_sequence WHERE name=?", (tbl,))
                sqlite_db.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (tbl, max(0, nxt - 1)))
                sqlite_db.commit()
            else:
                # ALTER TABLE complaints ADD COLUMN col TYPE ...
                m = re.match(r"ALTER TABLE\s+(\w+)\s+ADD COLUMN\s+(.+)$", sql.strip(), flags=re.I | re.S)
                tbl = m.group(1)
                col_sql = _col_def_to_sqlite(m.group(2))
                # DROP AUTO_INCREMENT / primary keywords never occur in ADD COLUMN compat path
                sqlite_db.execute(f"ALTER TABLE {tbl} ADD COLUMN {col_sql}")
                sqlite_db.commit()
            self.rowcount, self.lastrowid, self.with_rows = 0, 0, False
            self._results, self._col_names = [], []
            return

        # 5) Convert MySQL query to SQLite-executable SQL for functional simulation:
        s_sql = re.sub(r"\bINSERT\s+IGNORE\b", "INSERT OR IGNORE", sql, flags=re.I)
        s_sql = s_sql.replace("%s", "?")
        try:
            cur = sqlite_db.execute(s_sql, params)
        except Exception as e:
            raise AssertionError(f"Simulated MySQL statement failed:\nSQL: {sql}\nSQLITE: {s_sql}\nPARAMS: {params}\nERR: {e}") from e

        self.rowcount = max(0, cur.rowcount) if cur.rowcount is not None else 0
        self.lastrowid = cur.lastrowid or 0
        if cur.description is not None:
            self._col_names = [d[0] for d in cur.description]
            self._results = cur.fetchall()
            self.rowcount = len(self._results)
            self.with_rows = True
        else:
            self._col_names, self._results = [], []
            self.with_rows = False

    def fetchall(self):
        return self._results

    def fetchone(self):
        return self._results.pop(0) if self._results else None


class _FakeMysqlConnection:
    def __init__(self, state: _FakeMysqlServerState, database: str = ""):
        self.state = state
        self.database = database or ""
        self.closed = False

    def cursor(self, buffered: bool = True):
        return _FakeCursor(self)

    def commit(self):
        self.state.db_conn(self.database).commit()

    def rollback(self):
        self.state.db_conn(self.database).rollback()

    def close(self):
        if not self.closed:
            self.closed = True
            self.state.closed_conns += 1


class _FakeMysqlDriver(types.ModuleType):
    def __init__(self, state: _FakeMysqlServerState):
        super().__init__("mysql.connector")
        self.state = state

    def connect(self, **kwargs):
        dbn = kwargs.get("database", "")
        return _FakeMysqlConnection(self.state, database=dbn)


class MySQLBackendSimulatedDriverTests(unittest.TestCase):
    """Runs full server in MySQL mode (MySQLConfig target + MySQLConn wrapper) against simulated mysql.connector."""

    def setUp(self):
        self.state = _FakeMysqlServerState()
        self.fake_driver = _FakeMysqlDriver(self.state)
        self._saved_mods = {}
        for name in ("mysql", "mysql.connector"):
            if name in sys.modules:
                self._saved_mods[name] = sys.modules[name]
        fake_root = types.ModuleType("mysql")
        fake_root.connector = self.fake_driver
        self.fake_driver.__path__ = []  # behave like package module attribute for import system
        sys.modules["mysql"] = fake_root
        sys.modules["mysql.connector"] = self.fake_driver

        self.tmpdir = tempfile.TemporaryDirectory()
        self.mcfg = MySQLConfig(host="127.0.0.1", port=3306, user="root", password="test_pw_secret", database="kseb_samvaad")
        self.srv = create_backend_server("127.0.0.1", 0, self.mcfg)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmpdir.cleanup()
        for k in ("mysql", "mysql.connector"):
            sys.modules.pop(k, None)
        sys.modules.update(self._saved_mods)

    def mysql_query(self, sql: str, params=()):
        from samvaad_backend.db_backend import open_db_conn
        with open_db_conn(self.mcfg) as mc:
            rows = mc.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def login(self, u: str) -> str:
        pw = "admin123" if u == "admin" else "kseb123"
        st, d = http_req(self.port, "POST", "/api/officer/login", {"username": u, "password": pw})
        self.assertEqual(st, 200, d)
        return d["token"]

    def test_01_mysql_backend_health_schema_consumer_mapping_webhook_dedup_and_status(self):
        self.assertEqual(self.srv.db_backend, "mysql")
        self.assertIsInstance(self.srv.db_path, MySQLConfig)
        self.assertIn("kseb_samvaad", self.state.databases_created)

        st, h = http_req(self.port, "GET", "/health")
        self.assertEqual(st, 200)
        self.assertEqual(h["db_backend"], "mysql")
        self.assertEqual(h["database"], "kseb_samvaad")
        self.assertEqual(h["consumers_count"], 60)

        # Login works against MySQL officer_users table:
        t4 = self.login("sec4")
        ta = self.login("admin")

        # Consumer mapped to SEC-04 Anjarakandy:
        cn4 = demo_consumer_number(4, 2)
        st_c, cr = http_req(self.port, "POST", "/complaints", {
            "consumer_number": cn4, "complaint_category": "NO POWER", "description": "കറന്റ് ഇല്ല"
        })
        self.assertEqual(st_c, 200)
        self.assertEqual(set(cr.keys()), {"complaint_id", "status"})
        rows = self.mysql_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cr["complaint_id"],))
        self.assertEqual(rows[0]["section_office_id"], 4)

        # Webhook saved & deduplicated via MySQL `INSERT IGNORE` + SELECT check:
        hook = {"interaction_id": "int_mysql_1", "call_id": "call_mysql_1", "caller_phone": "+919876543210", "status": "COMPLETED", "summary": "Power cut at Anjarakandy"}
        _, w1 = http_req(self.port, "POST", "/webhook/call-logs", hook)
        _, w2 = http_req(self.port, "POST", "/webhook/call-logs", hook)
        self.assertTrue(w1["saved"])
        self.assertFalse(w1["duplicate"])
        self.assertFalse(w2["saved"])
        self.assertTrue(w2["duplicate"])
        self.assertEqual(len(self.mysql_query("SELECT id FROM call_logs WHERE external_call_id=?", ("int_mysql_1",))), 1)

        # Officer sec4 updates status -> follow-up endpoint in MySQL mode returns updated status:
        st_up, _ = http_req(self.port, "POST", f"/api/officer/complaints/{cr['complaint_id']}/update", {
            "status": "in_progress", "remark": "Crew informed"
        }, token=t4)
        self.assertEqual(st_up, 200)
        _, s1 = http_req(self.port, "GET", f"/complaints/status?consumer_number={cn4}")
        self.assertTrue(s1["found"])
        self.assertEqual(s1["status"], "in_progress")
        self.assertEqual(s1["section_office_id"], 4)

        # Unassigned fallback in MySQL mode too:
        _, cu = http_req(self.port, "POST", "/complaints", {"consumer_number": "888888888888", "complaint_category": "Street light not working"})
        rows_u = self.mysql_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (cu["complaint_id"],))
        self.assertIsNone(rows_u[0]["section_office_id"])

        # Demo-sample button uses backend-aware connection (not hardcoded sqlite3.connect):
        st_d, ds = http_req(self.port, "POST", "/api/officer/demo-sample", {}, token=t4)
        self.assertEqual(st_d, 200, ds)
        self.assertEqual(http_req(self.port, "GET", f"/api/officer/complaints/{ds['complaint_id']}", token=t4)[0], 200)

        # Consumers CSV import in MySQL mode + RBAC:
        st_imp, di = http_req(self.port, "POST", "/api/officer/consumers/import", {
            "csv": "consumer_number,consumer_name,section_office_id,area\n6444455555,Anu S,3,Beach Road\n"
        }, token=ta)
        self.assertEqual(st_imp, 200)
        self.assertEqual(di["created"], 1)
        self.assertEqual(http_req(self.port, "POST", "/api/officer/consumers", {"consumer_number": "6999999", "section_office_id": 4}, token=t4)[0], 403)

        # New consumer immediately routes POST /complaints to office 3:
        _, r_new = http_req(self.port, "POST", "/complaints", {"consumer_number": "6444455555", "complaint_category": "BILL ISSUE"})
        self.assertEqual(self.mysql_query("SELECT section_office_id FROM complaints WHERE complaint_id=?", (r_new["complaint_id"],))[0]["section_office_id"], 3)

        # Consumer list for section officer sec4 shows ONLY office 4 consumers:
        _, cl4 = http_req(self.port, "GET", "/api/officer/consumers", token=t4)
        self.assertTrue(cl4["consumers"])
        self.assertTrue(all(c["section_office_id"] == 4 for c in cl4["consumers"]))

        # Self-test checker (check_mysql_connection) works cleanly too — and never prints password:
        messages: list[str] = []
        ok_chk = check_mysql_connection(self.mcfg, log=messages.append)
        self.assertTrue(ok_chk, messages)
        self.assertFalse(any("test_pw_secret" in m for m in messages))

    def test_02_sqlite_to_mysql_one_time_migration_preserves_ids_statuses_offices_logs(self):
        # Build a realistic pre-existing SQLite DB (simulating the user's PC .sqlite3 file):
        sp = Path(self.tmpdir.name) / "old_pc_backend.sqlite3"
        init_db(sp)
        sc = sqlite3.connect(str(sp))
        try:
            # Add old complaint with custom status + specific office + Malayalam text, and another unassigned:
            sc.execute("INSERT INTO consumers (consumer_number, consumer_name, section_office_id, area, phone, is_demo, created_at) VALUES (?,?,?,?,?,0,?)",
                       ("677788899900", "Old DB Consumer", 2, "Dharmadam", "9847999999", "2026-12-01T10:00:00Z"))
            sc.execute("INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, description, contact_number, location, is_official_kseb_ticket, raw_json, created_at, section_office_id, remarks) VALUES (?,?,?,?,?,?,?,0,?,?,?,?)",
                       ("KSEB-10005", "in_progress", "6000200004", "BILL ISSUE", "വലിയ ബിൽ വന്നിട്ടുണ്ട്", "9847000010", "Dharmadam", '{"old":true}', "2026-12-10T08:00:00Z", 2, "Checking bill details"))
            # Manually force row id = 42 by inserting explicit id 42 row so AUTO_INCREMENT sequence check is tested!
            sc.execute("INSERT INTO complaints (id, complaint_id, status, consumer_number, complaint_category, description, is_official_kseb_ticket, raw_json, created_at, section_office_id) VALUES (42, 'KSEB-10042', 'resolved', '6000100005', 'NO POWER', 'Power restored', 0, '{}', '2026-12-11T09:00:00Z', 1)")
            sc.execute("INSERT INTO call_logs (external_call_id, call_id, phone_number, duration_seconds, call_status, transcript_text, raw_json, received_at) VALUES (?,?,?,?,?,?,?,?)",
                       ("int_old_99", "call_old_99", "+919845011223", 88.5, "COMPLETED", "agent: നമസ്കാരം\nuser: കറന്റ് ഇല്ല", "{}", "2026-12-11T09:05:00Z"))
            sc.commit()
        finally:
            sc.close()

        # Copy into the simulated MySQL kseb_samvaad database:
        logs: list[str] = []
        summary = migrate_sqlite_to_mysql(sp, self.mcfg, log=logs.append)
        self.assertEqual(summary["complaints"], 2)
        self.assertEqual(summary["call_logs"], 1)
        self.assertGreaterEqual(summary["consumers"], 1)

        # Verify migrated rows in MySQL preserved everything:
        mrow = self.mysql_query("SELECT * FROM complaints WHERE complaint_id=?", ("KSEB-10005",))[0]
        self.assertEqual(mrow["status"], "in_progress")
        self.assertEqual(mrow["section_office_id"], 2)
        self.assertEqual(mrow["description"], "വലിയ ബിൽ വന്നിട്ടുണ്ട്")
        self.assertEqual(mrow["remarks"], "Checking bill details")
        self.assertEqual(int(mrow["id"]), 1)

        mrow42 = self.mysql_query("SELECT * FROM complaints WHERE complaint_id=?", ("KSEB-10042",))[0]
        self.assertEqual(int(mrow42["id"]), 42)
        self.assertEqual(mrow42["status"], "resolved")

        mlog = self.mysql_query("SELECT * FROM call_logs WHERE external_call_id=?", ("int_old_99",))[0]
        self.assertIn("കറന്റ് ഇല്ല", mlog["transcript_text"])

        mcons = self.mysql_query("SELECT * FROM consumers WHERE consumer_number=?", ("677788899900",))[0]
        self.assertEqual(int(mcons["section_office_id"]), 2)

        # Running migration a second time must be idempotent (no duplicate complaints/call logs/history):
        summary2 = migrate_sqlite_to_mysql(sp, self.mcfg, log=lambda _: None)
        self.assertEqual(summary2["complaints"], 0)
        self.assertEqual(summary2["call_logs"], 0)
        self.assertEqual(len(self.mysql_query("SELECT id FROM complaints")), 2)

        # Restart backend server on MySQL AFTER migration -> data not wiped, new IDs continue above id=42:
        init_db(self.mcfg)
        self.assertEqual(len(self.mysql_query("SELECT id FROM complaints")), 2)

        # Consumer that existed in old SQLite consumers table now maps new complaints to SEC-02!
        r1 = http_req(self.port, "POST", "/complaints", {"consumer_number": "677788899900", "complaint_category": "NO POWER"})
        cid_new = r1[1]["complaint_id"]
        row_new = self.mysql_query("SELECT id, section_office_id FROM complaints WHERE complaint_id=?", (cid_new,))[0]
        self.assertGreater(int(row_new["id"]), 42)  # AUTO_INCREMENT advanced past 42!
        self.assertEqual(row_new["id"], 43)
        self.assertEqual(cid_new, "KSEB-10043")
        self.assertEqual(int(row_new["section_office_id"]), 2)

    def test_03_mysql_statement_helper_never_leaves_question_mark_or_sqlite_clauses(self):
        self.assertEqual(mysql_statement("SELECT 1 WHERE a=? AND b=?"), "SELECT 1 WHERE a=%s AND b=%s")
        self.assertEqual(mysql_statement("INSERT OR IGNORE INTO t (a) VALUES (?)"), "INSERT IGNORE INTO t (a) VALUES (%s)")

    def test_04_dotenv_file_loaded_only_when_env_not_already_set(self):
        import os
        from run_samvaad_backend import load_dotenv_local
        from samvaad_backend.migration import build_mysql_config_from_args
        env_file = Path(self.tmpdir.name) / ".env"
        # utf-8-sig (Notepad BOM) + quoted password + comment line:
        env_file.write_text("# mysql settings\nSAMVAAD_MYSQL_PASSWORD=\"MyPw@123\"\nSAMVAAD_MYSQL_DATABASE=kseb_from_dotenv\n", encoding="utf-8-sig")
        old_pw = os.environ.pop("SAMVAAD_MYSQL_PASSWORD", None)
        old_db = os.environ.pop("SAMVAAD_MYSQL_DATABASE", None)
        try:
            load_dotenv_local(env_file)
            self.assertEqual(os.environ.get("SAMVAAD_MYSQL_PASSWORD"), "MyPw@123")
            args_ns = types.SimpleNamespace()
            cfg = build_mysql_config_from_args(args_ns)
            self.assertEqual(cfg.password, "MyPw@123")
            self.assertEqual(cfg.database, "kseb_from_dotenv")
            # Explicit PowerShell $env: variable overrides .env value:
            os.environ["SAMVAAD_MYSQL_PASSWORD"] = "FromPowerShell"
            load_dotenv_local(env_file)
            self.assertEqual(build_mysql_config_from_args(types.SimpleNamespace()).password, "FromPowerShell")
        finally:
            if old_pw is None:
                os.environ.pop("SAMVAAD_MYSQL_PASSWORD", None)
            else:
                os.environ["SAMVAAD_MYSQL_PASSWORD"] = old_pw
            if old_db is None:
                os.environ.pop("SAMVAAD_MYSQL_DATABASE", None)
            else:
                os.environ["SAMVAAD_MYSQL_DATABASE"] = old_db


if __name__ == "__main__":
    unittest.main()
