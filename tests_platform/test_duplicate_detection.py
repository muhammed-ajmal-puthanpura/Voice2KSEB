"""Tests for smart time-based + status-based duplicate complaint detection.

Covers the A/B/C/D decision matrix from the spec:
- A: within window + active      -> suppress, existing ref, no new row
- B: within window + resolved    -> ask caller to confirm a new outage, then register new
- C: older than window + active  -> no new row, existing ref, flagged for follow-up
- D: older than window + resolved-> register a new complaint
plus street-light exact-location matching, uncertain-location handling, the
configurable window (SAMVAAD_DUPLICATE_WINDOW_HOURS), concurrent duplicate
registrations collapsing to one row, and resolved complaints staying unchanged.
"""

from __future__ import annotations

import http.client
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from samvaad_backend.db import utc_now_iso
from samvaad_backend.duplicate_db import duplicate_window_hours, status_bucket
from samvaad_backend.server import create_backend_server


def _iso_hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


class DuplicateDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "dup_test.sqlite3"
        self.srv = create_backend_server("127.0.0.1", 0, self.db)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.th.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.th.join(timeout=3)
        self.tmp.cleanup()

    def req(self, method, path, body=None, token=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        h = {"Content-Type": "application/json"} if data is not None else {}
        if token:
            h["Authorization"] = f"Bearer {token}"
        rq = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(rq, timeout=10) as rp:
                raw = rp.read().decode("utf-8")
                if "json" in rp.headers.get("Content-Type", ""):
                    return rp.status, json.loads(raw)
                return rp.status, raw
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"raw": raw}

    def insert_direct(self, ref, category, location, status="registered", age_hours=0.0, consumer_number="", description="Power issue reported"):
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute(
                "INSERT INTO complaints (complaint_id, status, consumer_number, complaint_category, subcategory, "
                "description, contact_number, caller_name, location, call_id, is_official_kseb_ticket, extra_json, raw_json, created_at, section_office_id) "
                "VALUES (?,?,?,?,?, ?, '', '', ?, '', 0, '{}', '{}', ?, NULL)",
                (ref, status, consumer_number or None, category, None, description, location, _iso_hours_ago(age_hours)),
            )
            conn.commit()
        finally:
            conn.close()
        return ref

    def db_one(self, sql, params=()):
        conn = sqlite3.connect(str(self.db))
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def db_count(self, where="", params=()):
        conn = sqlite3.connect(str(self.db))
        try:
            return int(conn.execute(f"SELECT COUNT(*) FROM complaints {where}", params).fetchone()[0])
        finally:
            conn.close()

    def check_dup(self, **kw):
        st, r = self.req("POST", "/complaints/duplicate-check", kw)
        self.assertEqual(st, 200, r)
        return r

    # ---------------- unit: status mapping + window config ----------------
    def test_01_status_buckets_and_window_config(self):
        self.assertEqual(status_bucket("registered"), ("active", "Pending"))
        self.assertEqual(status_bucket("assigned")[0], "active")
        self.assertEqual(status_bucket("in_progress"), ("active", "In Progress"))
        self.assertEqual(status_bucket("resolved")[0], "resolved")
        self.assertEqual(status_bucket("closed")[0], "resolved")
        self.assertEqual(status_bucket("cancelled"), ("inactive", "Cancelled"))
        self.assertEqual(status_bucket("something_else")[0], "inactive")

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(duplicate_window_hours(), 6.0)
        with mock.patch.dict(os.environ, {"SAMVAAD_DUPLICATE_WINDOW_HOURS": "7"}):
            self.assertEqual(duplicate_window_hours(), 7.0)
        with mock.patch.dict(os.environ, {"SAMVAAD_DUPLICATE_WINDOW_HOURS": "garbage"}):
            self.assertEqual(duplicate_window_hours(), 6.0)

    # ---------------- Scenario A ----------------
    def test_02_scenario_a_active_within_window_suppresses(self):
        ref = self.insert_direct("KSEB-20001", "NO POWER", "Logeshwaram junction", status="in_progress", age_hours=1)
        r = self.check_dup(location="Logeshwaram, Thalassery North", complaint_category="NO POWER")
        self.assertTrue(r["is_duplicate"], r)
        self.assertEqual(r["scenario"], "A")
        self.assertEqual(r["decision"], "duplicate_active_within_window")
        self.assertFalse(r["register_new_complaint"])
        self.assertEqual(r["existing_complaint_id"], ref)
        self.assertIn(ref, r["message_for_caller"])
        self.assertTrue(r["message_for_caller_ml"])
        self.assertEqual(r["window_hours"], 6.0)

        # Registration path also suppresses (no consumer number) and returns existing ref:
        before = self.db_count()
        st, reg = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "location": "Logeshwaram junction", "description": "Still no power here"})
        self.assertEqual(st, 200, reg)
        self.assertEqual(reg["complaint_id"], ref)
        self.assertEqual(self.db_count(), before)

    # ---------------- Scenario B ----------------
    def test_03_scenario_b_resolved_recent_asks_then_registers_new(self):
        ref = self.insert_direct("KSEB-20002", "NO POWER", "Dharmadam beach road", status="resolved", age_hours=2)
        r = self.check_dup(location="Dharmadam beach road", complaint_category="Power outage")
        self.assertFalse(r["is_duplicate"], r)
        self.assertEqual(r["scenario"], "B")
        self.assertTrue(r["confirm_with_caller"])
        self.assertFalse(r["register_new_complaint"])
        self.assertIn("interrupted again", r["message_for_caller"])

        # Caller confirms (agent passes confirm_new_issue) -> NEW complaint, old stays resolved/untouched:
        st, reg = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER", "location": "Dharmadam beach road",
            "description": "Power went off again after restoration", "confirm_new_issue": True,
        })
        self.assertEqual(st, 200, reg)
        self.assertNotEqual(reg["complaint_id"], ref)
        self.assertEqual(reg["status"], "registered")
        old = self.db_one("SELECT * FROM complaints WHERE complaint_id=?", (ref,))
        self.assertEqual(old["status"], "resolved")
        hist = self.db_one("SELECT COUNT(*) AS n FROM complaint_status_history WHERE complaint_id=?", (ref,))
        self.assertEqual(hist["n"], 0)

        # A further identical report now collapses onto the NEW active complaint (Scenario A),
        # while the old resolved complaint remains untouched:
        before = self.db_count("WHERE location='Dharmadam beach road'")
        st, reg2 = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "location": "Dharmadam beach road", "description": "Again no power"})
        self.assertEqual(st, 200, reg2)
        self.assertEqual(reg2["complaint_id"], reg["complaint_id"])
        self.assertEqual(self.db_count("WHERE location='Dharmadam beach road'"), before)
        self.assertEqual(self.db_one("SELECT status FROM complaints WHERE complaint_id=?", (ref,))["status"], "resolved")

    # ---------------- Scenario C ----------------
    def test_04_scenario_c_older_active_flags_followup_no_new_row(self):
        ref = self.insert_direct("KSEB-20003", "NO POWER", "Pinarayi school junction", status="assigned", age_hours=10)
        # GET check never flags:
        st, r_get = self.req("GET", "/complaints/duplicate-check?" + urllib.parse.urlencode({"location": "Pinarayi school junction", "complaint_category": "NO POWER"}))
        self.assertEqual(st, 200, r_get)
        self.assertEqual(r_get["scenario"], "C")
        self.assertFalse(r_get["followup_flagged"])

        # POST check flags for follow-up:
        r = self.check_dup(location="Pinarayi, school junction", complaint_category="NO POWER")
        self.assertEqual(r["scenario"], "C", r)
        self.assertEqual(r["decision"], "duplicate_active_older_flagged")
        self.assertTrue(r["is_duplicate"])
        self.assertFalse(r["register_new_complaint"])
        self.assertTrue(r["followup_flagged"], r)
        self.assertIn(ref, r["message_for_caller"])
        row = self.db_one("SELECT * FROM complaints WHERE complaint_id=?", (ref,))
        self.assertEqual(row["status"], "assigned")  # status untouched by flagging
        extra = json.loads(row["extra_json"] or "{}")
        self.assertEqual(extra.get("duplicate_followup_count"), 1)
        hist = self.db_one("SELECT COUNT(*) AS n FROM complaint_status_history WHERE complaint_id=? AND remark LIKE '%Flagged for follow-up%'", (ref,))
        self.assertEqual(hist["n"], 1)

        # Registration path: no new row, existing ref, flag count grows:
        before = self.db_count()
        st, reg = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "location": "Pinarayi school junction", "description": "Still no power since morning"})
        self.assertEqual(st, 200, reg)
        self.assertEqual(reg["complaint_id"], ref)
        self.assertEqual(self.db_count(), before)
        row2 = self.db_one("SELECT extra_json FROM complaints WHERE complaint_id=?", (ref,))
        self.assertEqual(json.loads(row2["extra_json"] or "{}").get("duplicate_followup_count"), 2)

    # ---------------- Scenario D ----------------
    def test_05_scenario_d_older_resolved_registers_new(self):
        ref = self.insert_direct("KSEB-20004", "NO POWER", "Peravoor town", status="closed", age_hours=30)
        r = self.check_dup(location="Peravoor town", complaint_category="NO POWER")
        self.assertEqual(r["scenario"], "D", r)
        self.assertTrue(r["register_new_complaint"])
        self.assertFalse(r["is_duplicate"])

        st, reg = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "location": "Peravoor town", "description": "Power off again"})
        self.assertEqual(st, 200, reg)
        self.assertNotEqual(reg["complaint_id"], ref)
        self.assertEqual(self.db_one("SELECT status FROM complaints WHERE complaint_id=?", (ref,))["status"], "closed")

    # ---------------- Street lights: exact location only ----------------
    def test_06_streetlight_matches_exact_location_not_same_locality(self):
        ref = self.insert_direct("KSEB-20005", "Street light not working", "Dharmadam beach road, opposite school gate", status="registered", age_hours=1)
        # Same exact street light (word order differs) -> duplicate:
        r = self.check_dup(location="school gate opposite, Dharmadam beach road", complaint_category="Street light not working")
        self.assertTrue(r["is_duplicate"], r)
        self.assertEqual(r["existing_complaint_id"], ref)

        # Different street light in the same locality -> NOT merged:
        r2 = self.check_dup(location="Dharmadam school junction", complaint_category="Street light not working")
        self.assertFalse(r2["is_duplicate"], r2)
        st, reg = self.req("POST", "/complaints", {
            "complaint_category": "Street light not working", "location": "Dharmadam school junction",
            "description": "Street light near school is off",
        })
        self.assertEqual(st, 200, reg)
        self.assertNotEqual(reg["complaint_id"], ref)

    # ---------------- Uncertain locations ----------------
    def test_07_uncertain_generic_match_asks_for_landmark_never_suppresses_on_register(self):
        self.insert_direct("KSEB-20006", "NO POWER", "Thalassery", status="registered", age_hours=1)
        r = self.check_dup(location="Thalassery North, Palayam", complaint_category="NO POWER")
        self.assertEqual(r["decision"], "possible_duplicate_uncertain_location", r)
        self.assertFalse(r["is_duplicate"])
        self.assertFalse(r["register_new_complaint"])
        self.assertIn("landmark", r["message_for_caller"].lower())

        # Registration itself never suppresses on an uncertain match:
        st, reg = self.req("POST", "/complaints", {"complaint_category": "NO POWER", "location": "Thalassery North, Palayam", "description": "No power in Palayam"})
        self.assertEqual(st, 200, reg)
        self.assertNotEqual(reg["complaint_id"], "KSEB-20006")

        # No location at all -> ask for exact place + landmark:
        r2 = self.check_dup(complaint_category="NO POWER")
        self.assertEqual(r2["decision"], "possible_duplicate_uncertain_location")
        self.assertEqual(r2["action_for_agent"], "collect_exact_location_then_recheck")

    # ---------------- consumer-number reports are out of scope for suppression ----------------
    def test_08_with_consumer_number_registration_never_suppressed_but_check_matches_consumer(self):
        ref = self.insert_direct("KSEB-20007", "NO POWER", "Logeshwaram", status="registered", age_hours=1, consumer_number="6000100001")
        st, reg = self.req("POST", "/complaints", {
            "consumer_number": "6000100001", "complaint_category": "NO POWER", "location": "Logeshwaram", "description": "No power at my home",
        })
        self.assertEqual(st, 200, reg)
        self.assertNotEqual(reg["complaint_id"], ref)

        # The check tool itself can still match by consumer + category:
        r = self.check_dup(location="Some other wording", complaint_category="NO POWER", consumer_number="6000100001")
        self.assertTrue(r["is_duplicate"], r)
        self.assertEqual(r["primary_match"]["match_type"], "consumer+category")

    # ---------------- cancelled never blocks; window config drives A vs C ----------------
    def test_09_cancelled_existing_and_window_boundary(self):
        ref = self.insert_direct("KSEB-20008", "NO POWER", "Chokli market road", status="cancelled", age_hours=1)
        r = self.check_dup(location="Chokli market road", complaint_category="NO POWER")
        self.assertFalse(r["is_duplicate"], r)
        self.assertTrue(r["register_new_complaint"])

        ref2 = self.insert_direct("KSEB-20009", "NO POWER", "Pokkunnu junction", status="in_progress", age_hours=10)
        with mock.patch.dict(os.environ, {"SAMVAAD_DUPLICATE_WINDOW_HOURS": "24"}):
            r2 = self.check_dup(location="Pokkunnu junction", complaint_category="NO POWER")
        self.assertEqual(r2["scenario"], "A", r2)  # 10h < 24h window now
        self.assertEqual(r2["window_hours"], 24.0)
        r3 = self.check_dup(location="Pokkunnu junction", complaint_category="NO POWER")
        self.assertEqual(r3["scenario"], "C", r3)  # default 6h window again

    # ---------------- concurrency: simultaneous duplicates collapse to one row ----------------
    def test_10_concurrent_duplicate_registrations_collapse_to_one(self):
        payload = {"complaint_category": "NO POWER", "location": "Parallelpuram test locality", "description": "No power"}
        results: list[str] = []
        errors: list[str] = []

        def worker():
            try:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
                conn.request("POST", "/complaints", body=json.dumps(payload), headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                data = json.loads(resp.read().decode("utf-8"))
                conn.close()
                if resp.status == 200 and data.get("complaint_id"):
                    results.append(data["complaint_id"])
                else:
                    errors.append(f"{resp.status} {data}")
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=30)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 8)
        self.assertEqual(len(set(results)), 1, results)  # everyone got the same single complaint
        self.assertEqual(self.db_count("WHERE location='Parallelpuram test locality'"), 1)

    # ---------------- regression: contract + fresh status read ----------------
    def test_11_latest_status_is_read_fresh_and_contract_kept(self):
        ref = self.insert_direct("KSEB-20010", "NO POWER", "Kannavam school junction", status="registered", age_hours=1)
        r1 = self.check_dup(location="Kannavam school junction", complaint_category="NO POWER")
        self.assertEqual(r1["scenario"], "A")

        # Officer resolves it -> the very next check must see Resolved (no caching):
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute("UPDATE complaints SET status='resolved', updated_at=? WHERE complaint_id=?", (utc_now_iso(), ref))
            conn.commit()
        finally:
            conn.close()
        r2 = self.check_dup(location="Kannavam school junction", complaint_category="NO POWER")
        self.assertEqual(r2["scenario"], "B", r2)
        self.assertEqual(r2["existing_status"], "resolved")

        # Normal registration shape unchanged:
        st, reg = self.req("POST", "/complaints", {"complaint_category": "METER BURNT", "location": "Kannavam", "description": "Meter burnt smell", "confirm_new_issue": True})
        self.assertEqual(st, 200, reg)
        self.assertEqual(set(reg.keys()), {"complaint_id", "status"})


if __name__ == "__main__":
    unittest.main()
