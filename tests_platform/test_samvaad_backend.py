"""Tests for the standalone Samvaad backend (`samvaad_backend/` + `run_samvaad_backend.py`).

Completely independent of `kseb_platform`: uses temp SQLite DBs inside TemporaryDirectory and
local ephemeral ports. Never touches `data/` or legacy files.
"""

from __future__ import annotations

import concurrent.futures
import http.client
import json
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

from samvaad_backend.db import canonicalize_existing_complaint_categories, enrich_existing_complaint_descriptions
from samvaad_backend.server import create_backend_server


class SamvaadBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "samvaad.sqlite3"
        self.srv = create_backend_server("127.0.0.1", 0, self.db_path)  # default: no auth on either endpoint
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def req(self, method: str, path: str, body=None, headers=None):
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(raw) if "json" in ctype else raw), dict(resp.headers.items())
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = raw
            return e.code, parsed, dict(e.headers.items())

    def db_count(self, table: str) -> int:
        conn = sqlite3.connect(str(self.db_path))
        try:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        finally:
            conn.close()

    # ------------------ Endpoint 2: API tool during call ------------------
    def test_01_register_complaint_returns_exact_small_json_and_saves_all_fields_in_sqlite(self):
        payload = {
            "consumer_number": "6699010000137",
            "complaint_category": "NO POWER",
            "description": "രാവിലെ മുതൽ വീട്ടിൽ കറന്റ് ഇല്ല",
            "contact_number": "9876543210",
            "caller_name": "Ajmal",
        }
        st, res, hdrs = self.req("POST", "/complaints", payload)
        self.assertEqual(st, 200)
        # Exact tiny shape Samvaad example asked for:
        self.assertEqual(set(res.keys()), {"complaint_id", "status"})
        self.assertTrue(res["complaint_id"].startswith("KSEB-"))
        self.assertEqual(res["status"], "registered")
        self.assertIn("application/json", hdrs.get("Content-Type", ""))

        # Verify directly in SQLite DB!
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM complaints WHERE complaint_id=?", (res["complaint_id"],)).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(row["consumer_number"], "6699010000137")  # exact string, no float conversion
        # Agent wording is mapped to the ONE standard category; original kept as subcategory:
        self.assertEqual(row["complaint_category"], "NO POWER RELATED")
        self.assertEqual(row["subcategory"], "NO POWER")
        # Stored description keeps the caller's words first, then the received details:
        self.assertTrue(row["description"].startswith("രാവിലെ മുതൽ വീട്ടിൽ കറന്റ് ഇല്ല"))
        self.assertIn("Received details: Category: NO POWER RELATED", row["description"])
        self.assertIn("Caller: Ajmal", row["description"])
        self.assertIn("Phone: 9876543210", row["description"])
        self.assertIn("Consumer No.: 6699010000137", row["description"])
        self.assertEqual(row["contact_number"], "9876543210")
        self.assertEqual(row["caller_name"], "Ajmal")
        self.assertEqual(row["status"], "registered")
        self.assertEqual(int(row["is_official_kseb_ticket"]), 0)
        raw_saved = json.loads(row["raw_json"])
        self.assertEqual(raw_saved, payload)

    def test_02_consumer_number_optional_for_public_faults_and_flexible_key_names(self):
        # Public street light — no consumer number! Extra fields preserved in extra_json!
        st, r1, _ = self.req("POST", "/complaints", {
            "complaint_category": "Street light not working",
            "description": "Road light dark for two nights",
            "contact_number": 9876500001,  # sent as number in JSON
            "location": "Dharmadam beach road",
            "landmark_extra_hint": "Opposite school gate",
        })
        self.assertEqual(st, 200)
        self.assertEqual(r1["status"], "registered")

        # camelCase keys + numeric consumer_number (must not become float string `.0`):
        st, r2, _ = self.req("POST", "/api/complaints", {
            "consumerNumber": 6699010000999,
            "category": "LOW VOLTAGE",
            "subCategory": "LOW VOLTAGE",
            "complaintDescription": "Fan runs slow every evening",
            "phoneNumber": "9123456789",
            "callerName": "Fathima",
        })
        self.assertEqual(st, 200)
        self.assertNotEqual(r1["complaint_id"], r2["complaint_id"])

        g1 = self.req("GET", f"/complaints/{urllib.parse.quote(r1['complaint_id'])}")[1]
        self.assertEqual(g1["consumer_number"], "")
        self.assertEqual(g1["contact_number"], "9876500001")
        self.assertEqual(g1["extra"].get("landmark_extra_hint"), "Opposite school gate")
        # Received details (incl. the separately-sent landmark) are in the stored description:
        self.assertIn("Road light dark for two nights", g1["description"])
        self.assertIn("Location: Dharmadam beach road", g1["description"])
        self.assertIn("Landmark: Opposite school gate", g1["description"])
        self.assertEqual(g1["complaint_category"], "STREETLIGHT RELATED")

        g2 = self.req("GET", "/complaints/lookup?complaint_id=" + r2["complaint_id"])[1]
        self.assertEqual(g2["consumer_number"], "6699010000999")
        self.assertEqual(g2["complaint_category"], "VOLTAGE RELATED")
        self.assertEqual(g2["subcategory"], "LOW VOLTAGE")
        self.assertEqual(g2["caller_name"], "Fathima")

        # Unknown ID returns clean JSON 404:
        st404, nf, _ = self.req("GET", "/complaints/KSEB-999999")
        self.assertEqual(st404, 404)
        self.assertEqual(nf["status"], "not_found")

    def test_03_incomplete_or_bad_json_returns_clean_400_never_500_and_saves_zero_rows(self):
        before = self.db_count("complaints")
        st1, e1, _ = self.req("POST", "/complaints", {})
        self.assertEqual(st1, 400)
        self.assertEqual(e1["complaint_id"], None)
        self.assertIn("status", e1)

        st2, e2, _ = self.req("POST", "/complaints", b"{not valid json", headers={"Content-Type": "application/json"})
        self.assertEqual(st2, 400)
        self.assertIn("status", e2)
        self.assertEqual(self.db_count("complaints"), before)

        # Separate `location` + `contact_number` alone without category/description -> asks gently with 400 JSON:
        st3, e3, _ = self.req("POST", "/complaints", {"contact_number": "9999999999"})
        self.assertEqual(st3, 400)
        self.assertEqual(e3["complaint_id"], None)

        # Only description (no formal category name) IS accepted — never block an emergency/caller:
        st4, ok, _ = self.req("POST", "/complaints", {"description": "പോൾ തീയായി പുകയുന്നു", "location": "Mananthavady"})
        self.assertEqual(st4, 200)
        self.assertEqual(ok["status"], "registered")

    # ------------------ Endpoint 1: Call-log webhook ------------------
    def test_04_webhook_saves_raw_body_with_no_auth_and_deduplicates_retries(self):
        samvaad_payload = {
            "attempt_id": "attempt_123",
            "interaction_id": "int_samvaad_9911",
            "call_id": "call_samvaad_9911",
            "caller_phone": "+919876500099",
            "duration_seconds": 92,
            "status": "COMPLETED",
            "ai_summary": "Caller reported power outage; complaint registered.",
            "interaction_transcript": [
                {"speaker": "agent", "text": "നമസ്കാരം, എന്ത് സഹായം വേണം?"},
                {"speaker": "user", "text": "വീട്ടിൽ കറന്റില്ല"},
            ],
            "final_agent_variables": {"complaint_category": "NO POWER"},
            "webhook_config": {"url": "https://example.test/webhook/call-logs"},
            "custom_unknown_field": {"nested": [1, 2, 3]},
        }
        st1, r1, _ = self.req("POST", "/webhook/call-logs", samvaad_payload)
        self.assertEqual(st1, 200)
        self.assertTrue(r1["ok"])
        self.assertTrue(r1["received"])
        self.assertFalse(r1["duplicate"])
        self.assertEqual(self.db_count("call_logs"), 1)

        # Retried delivery with same interaction_id -> 200 OK (so Samvaad stops retrying) but NO duplicate DB row!
        st2, r2, _ = self.req("POST", "/webhook/call-logs", samvaad_payload)
        self.assertEqual(st2, 200)
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["duplicate"])
        self.assertEqual(r1["log_id"], r2["log_id"])
        self.assertEqual(self.db_count("call_logs"), 1)

        # Check stored raw JSON matches 1:1 and extracted transcript text is human-readable:
        st, ls, _ = self.req("GET", "/call-logs")
        self.assertEqual(st, 200)
        self.assertEqual(ls["count"], 1)
        log = ls["call_logs"][0]
        self.assertEqual(log["raw"], samvaad_payload)
        self.assertEqual(log["phone_number"], "+919876500099")
        self.assertEqual(log["duration_seconds"], 92.0)
        self.assertIn("കറന്റില്ല", log["transcript_text"])

        # Also works for minimal/other shapes — saves whatever JSON arrives, never crashes:
        st3, r3, _ = self.req("POST", "/webhook/call-logs", {"hello": "world"})
        self.assertEqual(st3, 200)
        self.assertEqual(self.db_count("call_logs"), 2)

        # Invalid JSON to webhook -> clean 400 JSON, existing logs intact:
        st4, r4, _ = self.req("POST", "/webhook/call-logs", b"not-json", headers={"Content-Type": "application/json"})
        self.assertEqual(st4, 400)
        self.assertFalse(r4["received"])
        self.assertEqual(self.db_count("call_logs"), 2)

        # GET ping on webhook URL also returns 200 OK JSON (handy for checking URL in browser):
        st5, ping, _ = self.req("GET", "/webhook/call-logs")
        self.assertEqual(st5, 200)
        self.assertTrue(ping["ok"])

    def test_05_webhook_bridges_agent_variables_call_id_to_complaints(self):
        # Tool passes call_id + agent puts same call_id in webhook payload -> both stored & queryable
        st, c, _ = self.req("POST", "/complaints", {
            "call_id": "call_shared_42",
            "complaint_category": "STREETLIGHT",
            "description": "Street light blinking near mosque",
            "location": "Kannur",
        })
        self.assertEqual(st, 200)
        self.req("POST", "/webhook/call-logs", {"interaction_id": "interaction_77", "call_id": "call_shared_42", "status": "completed"})

        st, items, _ = self.req("GET", "/complaints")
        self.assertEqual(st, 200)
        self.assertEqual(items["count"], 1)
        self.assertEqual(items["complaints"][0]["call_id"], "call_shared_42")
        self.assertEqual(items["complaints"][0]["complaint_id"], c["complaint_id"])

    # ------------------ Auth options ------------------
    def test_06_optional_bearer_or_api_key_auth_when_token_configured_webhook_stays_simple(self):
        srv = create_backend_server("127.0.0.1", 0, Path(self.tmp.name) / "auth.sqlite3", api_token="TopSecret123")
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            port = srv.server_address[1]

            def send(path, payload, headers=None):
                data = json.dumps(payload).encode("utf-8")
                h = {"Content-Type": "application/json"}
                h.update(headers or {})
                rq = urllib.request.Request(f"http://127.0.0.1:{port}" + path, data=data, headers=h, method="POST")
                try:
                    with urllib.request.urlopen(rq, timeout=5) as rp:
                        return rp.status, json.loads(rp.read().decode())
                except urllib.error.HTTPError as ex:
                    return ex.code, json.loads(ex.read().decode())

            # Without token -> clean JSON 401 (still has complaint_id & status keys!):
            st0, r0 = send("/complaints", {"description": "Power cut"}, headers={})
            self.assertEqual(st0, 401)
            self.assertEqual(r0["status"], "unauthorized")
            self.assertIn("complaint_id", r0)

            # With Bearer header -> 200:
            st1, r1 = send("/complaints", {"description": "Power cut"}, headers={"Authorization": "Bearer TopSecret123"})
            self.assertEqual(st1, 200)
            self.assertEqual(r1["status"], "registered")

            # With X-API-Key header -> 200:
            st2, r2 = send("/complaints", {"description": "Meter issue"}, headers={"X-API-Key": "TopSecret123"})
            self.assertEqual(st2, 200)

            # Wrong token -> 401:
            st3, _ = send("/complaints", {"description": "x"}, headers={"Authorization": "Bearer wrong"})
            self.assertEqual(st3, 401)

            # Webhook works without auth headers (only the URL) even when API tool has token!
            stw, rw = send("/webhook/call-logs", {"call_id": "c_noauth_1"})
            self.assertEqual(stw, 200)
            self.assertTrue(rw["ok"])
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(timeout=3)

    # ------------------ Keep-alive, concurrency & dashboard ------------------
    def test_07_keep_alive_single_socket_multiple_requests_and_404_never_desync(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            for i in range(4):
                body = json.dumps({"complaint_category": "METER", "description": f"meter issue {i}"}).encode("utf-8")
                conn.request("POST", "/complaints", body=body, headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                res = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertEqual(res["status"], "registered")

            # Unknown POST path with body -> 404 JSON, body drained cleanly:
            conn.request("POST", "/does-not-exist", body=b'{"abc": 123}', headers={"Content-Type": "application/json"})
            r404 = conn.getresponse()
            self.assertEqual(r404.status, 404)
            json.loads(r404.read().decode("utf-8"))

            # Health on same persistent socket:
            conn.request("GET", "/health")
            rh = conn.getresponse()
            self.assertEqual(rh.status, 200)
            h = json.loads(rh.read().decode("utf-8"))
            self.assertEqual(h["complaints_count"], 4)
        finally:
            conn.close()
        self.assertEqual(self.db_count("complaints"), 4)

    def test_08_concurrent_complaints_get_unique_ids(self):
        def worker(i: int):
            st, res, _ = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "description": f"parallel {i}"})
            return st, res["complaint_id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(worker, range(24)))
        self.assertTrue(all(st == 200 for st, _ in results))
        refs = [ref for _, ref in results]
        self.assertEqual(len(set(refs)), 24)
        self.assertEqual(self.db_count("complaints"), 24)

    def test_09_dashboard_and_health_and_node_check(self):
        st, h, _ = self.req("GET", "/health")
        self.assertEqual(st, 200)
        self.assertTrue(h["ok"])
        self.assertEqual(h["complaint_auth"], "none")
        self.assertFalse(h["is_official_kseb_website"])

        # '/' and '/officer' now serve the Section Officer Desk portal:
        st, html, _ = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("Section Officer Desk", html)
        self.assertIn("complaint_id", html)

        # Old raw API tester dashboard moved to '/tester':
        st, thtml, _ = self.req("GET", "/tester")
        self.assertEqual(st, 200)
        self.assertIn("POST /complaints", thtml)
        self.assertIn("POST /webhook/call-logs", thtml)

        if shutil.which("node"):
            import re
            for idx, htxt in enumerate((html, thtml)):
                m = re.search(r"<script>([\s\S]*)</script>", htxt)
                self.assertIsNotNone(m)
                js_file = Path(self.tmp.name) / f"dash_{idx}.js"
                js_file.write_text(m.group(1), encoding="utf-8")
                r = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


    def test_10_stored_description_carries_received_details_and_backfill_is_idempotent(self):
        # Full received details: separate landmark + an extra field (urgency):
        st, res, _ = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER",
            "description": "No current since morning",
            "location": "Logeshwaram junction",
            "landmark": "Near temple",
            "caller_name": "Sajeev Kumar K.",
            "contact_number": "9440010001",
            "consumer_number": "6000100001",
            "urgency": "high",
        })
        self.assertEqual(st, 200, res)
        self.assertEqual(set(res.keys()), {"complaint_id", "status"})  # contract unchanged

        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT description FROM complaints WHERE complaint_id=?", (res["complaint_id"],)).fetchone()
        desc = row["description"]
        self.assertTrue(desc.startswith("No current since morning"))
        self.assertIn("Received details: Category: NO POWER RELATED", desc)
        self.assertIn("Location: Logeshwaram junction", desc)
        self.assertIn("Landmark: Near temple", desc)
        self.assertIn("Caller: Sajeev Kumar K.", desc)
        self.assertIn("Phone: 9440010001", desc)
        self.assertIn("Consumer No.: 6000100001", desc)
        self.assertIn("Urgency: high", desc)

        # Category-only complaint (no description text) still gets a readable stored description:
        st2, res2, _ = self.req("POST", "/complaints", {
            "complaint_category": "Street light not working", "location": "Dharmadam beach road",
        })
        self.assertEqual(st2, 200, res2)
        desc2 = conn.execute("SELECT description FROM complaints WHERE complaint_id=?", (res2["complaint_id"],)).fetchone()["description"]
        self.assertTrue(desc2.startswith("Received details: Category: STREETLIGHT RELATED"))
        self.assertIn("Location: Dharmadam beach road", desc2)
        conn.close()

        # The exact field names the Samvaad agent sends (complaint_details / locality / phone_number):
        agent_payload = {
            "caller_name": "Sunitha Devi M.",
            "complaint_category": "Meter Complaint",
            "complaint_details": "Meter box not working for a week, completely failed today. Location: Palayam.",
            "confirm_new_issue": "false",
            "consumer_number": "6000100004",
            "locality": "Palayam",
            "phone_number": "9440010004",
        }
        st3, res3, _ = self.req("POST", "/complaints", agent_payload)
        self.assertEqual(st3, 200, res3)
        self.assertEqual(set(res3.keys()), {"complaint_id", "status"})
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        desc3 = conn.execute("SELECT description FROM complaints WHERE complaint_id=?", (res3["complaint_id"],)).fetchone()["description"]
        conn.close()
        self.assertTrue(desc3.startswith("Meter box not working for a week"))
        self.assertIn("Received details: Category: METER RELATED", desc3)
        self.assertIn("Caller: Sunitha Devi M.", desc3)
        self.assertIn("Phone: 9440010004", desc3)
        self.assertIn("Consumer No.: 6000100004", desc3)
        # ...and the website (officer API) serves that same description text:
        g3 = self.req("GET", f"/complaints/{urllib.parse.quote(res3['complaint_id'])}")[1]
        self.assertTrue(g3["description"].startswith("Meter box not working for a week"))

        # Backfill: a pre-existing bare row gains the received details once, then never again:
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(
                "INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, description, "
                "contact_number, caller_name, location, raw_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("KSEB-10099", "registered", "6000500003", "METER BURNT", "Meter burnt smell",
                 "9440050003", "Suresh Kumar A.", "Pinarayi",
                 json.dumps({"landmark_extra_hint": "Near panchayat office"}), "2026-12-01T10:00:00Z"),
            )
            conn.commit()
        finally:
            conn.close()
        canonicalize_existing_complaint_categories(self.db_path)
        self.assertGreaterEqual(enrich_existing_complaint_descriptions(self.db_path), 1)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        brow = conn.execute("SELECT complaint_category, subcategory FROM complaints WHERE complaint_id='KSEB-10099'").fetchone()
        conn.close()
        self.assertEqual(brow["complaint_category"], "METER RELATED")
        self.assertEqual(brow["subcategory"], "METER BURNT")
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        after1 = conn.execute("SELECT description FROM complaints WHERE complaint_id='KSEB-10099'").fetchone()["description"]
        conn.close()
        self.assertTrue(after1.startswith("Meter burnt smell"))
        self.assertIn("Received details: Category: METER RELATED", after1)
        self.assertIn("Landmark: Near panchayat office", after1)
        self.assertIn("Consumer No.: 6000500003", after1)
        # Second run: nothing left to enrich (already-enriched rows untouched):
        # A row received BEFORE complaint_details was a known alias (empty description,
        # text only inside raw_json) also regains its complaint text from the raw payload:
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(
                "INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, description, "
                "contact_number, caller_name, location, raw_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("KSEB-10098", "registered", "6000100004", "Meter Complaint", "",
                 "9440010004", "Sunitha Devi M.", "Palayam",
                 json.dumps(agent_payload), "2026-12-01T11:00:00Z"),
            )
            conn.commit()
        finally:
            conn.close()
        canonicalize_existing_complaint_categories(self.db_path)
        enrich_existing_complaint_descriptions(self.db_path)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        old3 = conn.execute("SELECT description, complaint_category, subcategory FROM complaints WHERE complaint_id='KSEB-10098'").fetchone()
        conn.close()
        self.assertTrue(old3["description"].startswith("Meter box not working for a week"))
        self.assertIn("Received details: Category: METER RELATED", old3["description"])
        self.assertEqual(old3["complaint_category"], "METER RELATED")
        self.assertEqual(old3["subcategory"], "Meter Complaint")
        self.assertEqual(enrich_existing_complaint_descriptions(self.db_path), 0)
        self.assertEqual(canonicalize_existing_complaint_categories(self.db_path), 0)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        after2 = conn.execute("SELECT description FROM complaints WHERE complaint_id='KSEB-10099'").fetchone()["description"]
        conn.close()
        self.assertEqual(after1, after2)


if __name__ == "__main__":
    unittest.main()
