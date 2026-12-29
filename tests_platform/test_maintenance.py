"""Tests for Scheduled Maintenance (`scheduled_maintenance` table + officer API + public lookup).

Covers: table columns/FKs/indexes created on fresh and pre-existing DBs, officer create/list/
get/edit/cancel with strict section-office scoping (another section's records are 403 and never
listed), end_time > start_time validation, status lifecycle, admin cross-section management,
the public Auth-None voice-agent lookup (`/maintenance/lookup`), and that complaint
registration keeps its exact {complaint_id, status} contract.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from samvaad_backend.server import create_backend_server

FUTURE_START = "2027-01-05T10:00"
FUTURE_END = "2027-01-05T12:30"


def sample_body(**over):
    body = {
        "maintenance_title": "Feeder maintenance shutdown",
        "description": "Planned line maintenance; supply resumes after work.",
        "affected_area": "Logeshwaram, Thalassery North",
        "start_time": FUTURE_START,
        "end_time": FUTURE_END,
        "status": "scheduled",
    }
    body.update(over)
    return body


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "maint_test.sqlite3"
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

    def login(self, username):
        pw = "admin123" if username == "admin" else "kseb123"
        st, r = self.req("POST", "/api/officer/login", {"username": username, "password": pw})
        self.assertEqual(st, 200, r)
        return r["token"], r["user"]

    def create(self, token, **over):
        st, r = self.req("POST", "/api/officer/maintenance", sample_body(**over), token=token)
        self.assertEqual(st, 200, r)
        self.assertTrue(r["ok"])
        return r["maintenance"]

    # ---------------- schema ----------------
    def test_01_table_columns_fks_and_indexes(self):
        conn = sqlite3.connect(str(self.db))
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(scheduled_maintenance)").fetchall()]
            self.assertEqual(
                cols,
                ["id", "section_id", "maintenance_title", "description", "affected_area",
                 "start_time", "end_time", "status", "created_by", "created_at", "updated_at"],
            )
            fks = {(r[2], r[3], r[4]) for r in conn.execute("PRAGMA foreign_key_list(scheduled_maintenance)").fetchall()}
            self.assertIn(("section_offices", "section_id", "id"), fks)
            self.assertIn(("officer_users", "created_by", "id"), fks)
            idx_names = {r[1] for r in conn.execute("PRAGMA index_list(scheduled_maintenance)").fetchall()}
            self.assertIn("idx_sm_section_start", idx_names)
            self.assertIn("idx_sm_status_start", idx_names)
            self.assertIn("idx_sm_area", idx_names)
        finally:
            conn.close()

    def test_02_old_db_without_maintenance_table_is_migrated_safely(self):
        # Simulate a pre-feature database: only the original base tables + one complaint row.
        old_path = Path(self.tmp.name) / "old.sqlite3"
        from samvaad_backend.db import DDL as BASE_DDL
        conn = sqlite3.connect(str(old_path))
        conn.executescript(BASE_DDL)
        conn.execute(
            "INSERT INTO complaints (complaint_id, status, complaint_category, description, raw_json, created_at) "
            "VALUES ('KSEB-10001','registered','NO POWER','old row','{}','2026-01-01T00:00:00Z')"
        )
        conn.commit()
        conn.close()

        srv = create_backend_server("127.0.0.1", 0, old_path)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            conn = sqlite3.connect(str(old_path))
            try:
                self.assertIsNotNone(conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='scheduled_maintenance'").fetchone())
                self.assertEqual(conn.execute("SELECT complaint_id FROM complaints").fetchone()[0], "KSEB-10001")
            finally:
                conn.close()
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(timeout=3)

    # ---------------- auth & validation ----------------
    def test_03_officer_routes_require_auth(self):
        st, _ = self.req("GET", "/api/officer/maintenance")
        self.assertEqual(st, 401)
        st, _ = self.req("POST", "/api/officer/maintenance", sample_body())
        self.assertEqual(st, 401)
        st, _ = self.req("GET", "/api/officer/maintenance/" + str(uuid.uuid4()))
        self.assertEqual(st, 401)

    def test_04_create_validation_end_after_start_and_required_fields(self):
        tok, _u = self.login("sec1")
        # end <= start rejected (both equal and earlier)
        for start, end in ((FUTURE_START, FUTURE_START), (FUTURE_END, FUTURE_START)):
            st, r = self.req("POST", "/api/officer/maintenance", sample_body(start_time=start, end_time=end), token=tok)
            self.assertEqual(st, 400, r)
            self.assertIn("end_time must be later than start_time", r["error"])
        # missing title / area / times / bad status
        for mut in (
            {"maintenance_title": ""},
            {"affected_area": ""},
            {"start_time": ""},
            {"end_time": ""},
            {"status": "paused"},
        ):
            st, r = self.req("POST", "/api/officer/maintenance", sample_body(**mut), token=tok)
            self.assertEqual(st, 400, r)
            self.assertFalse(r["ok"])
        # garbage datetime
        st, r = self.req("POST", "/api/officer/maintenance", sample_body(start_time="not-a-date"), token=tok)
        self.assertEqual(st, 400, r)

    def test_05_create_forces_own_section_and_records_creator(self):
        tok, user = self.login("sec1")
        item = self.create(tok)  # no section in body -> own section (1)
        self.assertEqual(item["section_id"], 1)
        self.assertEqual(item["section_office_id"], 1)
        self.assertIn("Thalassery North", item["section_office_name"])
        self.assertEqual(item["created_by"], user["id"])
        self.assertEqual(item["created_by_username"], "sec1")
        self.assertEqual(item["status"], "scheduled")
        self.assertEqual(item["status_label"], "Scheduled")
        # UUID primary key
        self.assertEqual(str(uuid.UUID(item["id"])), item["id"])
        # ISO output round-trips the submitted local times
        self.assertTrue(item["start_time"].startswith("2027-01-05T10:00"), item)
        self.assertTrue(item["end_time"].startswith("2027-01-05T12:30"), item)
        self.assertTrue(item["created_at"])
        self.assertTrue(item["updated_at"])
        # Row really is in the DB table with the FK columns:
        conn = sqlite3.connect(str(self.db))
        try:
            row = conn.execute(
                "SELECT section_id, created_by, status FROM scheduled_maintenance WHERE id=?", (item["id"],)
            ).fetchone()
            self.assertEqual(row, (1, user["id"], "scheduled"))
        finally:
            conn.close()

    # ---------------- section scoping ----------------
    def test_06_officer_cannot_access_another_sections_records(self):
        tok1, _ = self.login("sec1")
        tok2, _ = self.login("sec2")
        item1 = self.create(tok1)
        item2 = self.create(tok2, maintenance_title="South feeder work", affected_area="Dharmadam", start_time="2027-01-06T09:00", end_time="2027-01-06T11:00")

        # Lists are scoped: sec1 sees only its own, even with a section filter for sec2
        st, lst = self.req("GET", "/api/officer/maintenance", token=tok1)
        self.assertEqual(st, 200, lst)
        ids = [m["id"] for m in lst["maintenances"]]
        self.assertIn(item1["id"], ids)
        self.assertNotIn(item2["id"], ids)
        self.assertTrue(all(m["section_id"] == 1 for m in lst["maintenances"]))

        st, r = self.req("GET", "/api/officer/maintenance?section_id=2", token=tok1)
        self.assertEqual(st, 403, r)

        # Direct get / update / cancel of sec2's record as sec1 -> 403
        st, r = self.req("GET", f"/api/officer/maintenance/{item2['id']}", token=tok1)
        self.assertEqual(st, 403, r)
        st, r = self.req("POST", f"/api/officer/maintenance/{item2['id']}/update", {"status": "completed"}, token=tok1)
        self.assertEqual(st, 403, r)
        st, r = self.req("POST", f"/api/officer/maintenance/{item2['id']}/cancel", {}, token=tok1)
        self.assertEqual(st, 403, r)

        # Creating into another section -> 403
        st, r = self.req("POST", "/api/officer/maintenance", sample_body(section_id=2), token=tok1)
        self.assertEqual(st, 403, r)

        # And sec2's record is untouched:
        st, got = self.req("GET", f"/api/officer/maintenance/{item2['id']}", token=tok2)
        self.assertEqual(st, 200, got)
        self.assertEqual(got["maintenance"]["status"], "scheduled")

    def test_07_admin_manages_all_sections_and_filter(self):
        tok1, _ = self.login("sec1")
        tok2, _ = self.login("sec2")
        tokA, _ = self.login("admin")
        a = self.create(tok1)
        b = self.create(tok2, maintenance_title="South work", affected_area="Chokli", start_time="2027-01-07T09:00", end_time="2027-01-07T10:00")

        st, lst = self.req("GET", "/api/officer/maintenance", token=tokA)
        self.assertEqual(st, 200, lst)
        ids = {m["id"] for m in lst["maintenances"]}
        self.assertTrue({a["id"], b["id"]} <= ids)
        self.assertEqual(lst["stats"]["total"], 2)

        st, lst2 = self.req("GET", "/api/officer/maintenance?section_id=2", token=tokA)
        self.assertEqual([m["id"] for m in lst2["maintenances"]], [b["id"]])

        # Admin creates in a chosen section (by code too) and created_by is admin:
        st, r = self.req("POST", "/api/officer/maintenance", sample_body(section_id="SEC-05", maintenance_title="Pinarayi work"), token=tokA)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["maintenance"]["section_id"], 5)
        self.assertEqual(r["maintenance"]["created_by_username"], "admin")

        # Admin may move a record to another section; officer may not:
        st, r = self.req("POST", f"/api/officer/maintenance/{a['id']}/update", {"section_id": 3}, token=tokA)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["maintenance"]["section_id"], 3)
        st, r = self.req("POST", f"/api/officer/maintenance/{b['id']}/update", {"section_id": 1}, token=tok2)
        self.assertEqual(st, 403, r)

    # ---------------- edit / status / cancel ----------------
    def test_08_edit_status_lifecycle_and_cancel(self):
        tok, _ = self.login("sec1")
        item = self.create(tok)

        # Edit fields + validate merged end>start:
        st, r = self.req("POST", f"/api/officer/maintenance/{item['id']}/update",
                         {"affected_area": "Neerkunnam", "end_time": "2027-01-05T09:00"}, token=tok)
        self.assertEqual(st, 400, r)  # new end is before existing start
        st, r = self.req("POST", f"/api/officer/maintenance/{item['id']}/update",
                         {"affected_area": "Neerkunnam", "status": "ongoing"}, token=tok)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["maintenance"]["affected_area"], "Neerkunnam")
        self.assertEqual(r["maintenance"]["status"], "ongoing")
        self.assertEqual(r["maintenance"]["maintenance_title"], "Feeder maintenance shutdown")  # untouched field kept

        # REST-style PUT also updates:
        st, r = self.req("PUT", f"/api/officer/maintenance/{item['id']}", {"status": "completed"}, token=tok)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["maintenance"]["status"], "completed")

        # Cancel via endpoint (and record remains, marked cancelled):
        st, r = self.req("POST", f"/api/officer/maintenance/{item['id']}/cancel", {}, token=tok)
        self.assertEqual(st, 200, r)
        self.assertEqual(r["action"], "cancelled")
        self.assertEqual(r["maintenance"]["status"], "cancelled")
        st, got = self.req("GET", f"/api/officer/maintenance/{item['id']}", token=tok)
        self.assertEqual(got["maintenance"]["status"], "cancelled")

        # Unknown id -> 404; invalid status -> 400
        st, _r = self.req("GET", "/api/officer/maintenance/" + str(uuid.uuid4()), token=tok)
        self.assertEqual(st, 404)
        st, r = self.req("POST", f"/api/officer/maintenance/{item['id']}/update", {"status": "bogus"}, token=tok)
        self.assertEqual(st, 400, r)

        # Status filter + stats work:
        st, lst = self.req("GET", "/api/officer/maintenance?status=cancelled", token=tok)
        self.assertEqual([m["id"] for m in lst["maintenances"]], [item["id"]])
        self.assertEqual(lst["stats"]["cancelled"], 1)
        st, lst = self.req("GET", "/api/officer/maintenance?q=neerkunnam", token=tok)
        self.assertEqual([m["id"] for m in lst["maintenances"]], [item["id"]])

    # ---------------- public voice-agent lookup ----------------
    def test_09_public_lookup_by_area_section_and_date(self):
        tok, _ = self.login("sec1")
        item = self.create(tok)
        cancelled = self.create(tok, maintenance_title="Withdrawn work", affected_area="Logeshwaram cancelled zone",
                                start_time="2027-01-05T14:00", end_time="2027-01-05T15:00")
        st, _r = self.req("POST", f"/api/officer/maintenance/{cancelled['id']}/cancel", {}, token=tok)
        self.assertEqual(st, 200)

        # No auth needed; found by area on that date, speaks a message:
        st, r = self.req("GET", "/maintenance/lookup?" + urllib.parse.urlencode({"area": "Logeshwaram", "date": "2027-01-05"}))
        self.assertEqual(st, 200, r)
        self.assertTrue(r["found"], r)
        self.assertEqual(r["maintenance"]["id"], item["id"])
        self.assertIn("Feeder maintenance shutdown", r["message_for_caller"])
        self.assertIn("Logeshwaram", r["message_for_caller"])
        self.assertNotIn(cancelled["id"], [m["id"] for m in r["maintenances"]])

        # POST body style (how a Samvaad tool sends it), filtered by section + q:
        st, r = self.req("POST", "/maintenance/lookup", {"section_office_id": 1, "q": "feeder"})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["found"], r)
        self.assertEqual(r["maintenance"]["section_office_short_name"], "Thalassery North")

        # List endpoint: only scheduled (our record is future-dated relative to test run):
        st, r = self.req("GET", "/maintenance?area=Logeshwaram")
        self.assertEqual(st, 200, r)
        self.assertTrue(any(m["id"] == item["id"] for m in r["maintenances"]), r)

        # No match -> HTTP 200 found=false with polite message:
        st, r = self.req("GET", "/maintenance/lookup?area=Nowhereville&date=2027-01-01")
        self.assertEqual(st, 200, r)
        self.assertFalse(r["found"])
        self.assertIsNone(r["maintenance"])
        self.assertIn("No scheduled maintenance", r["message_for_caller"])

        # Explicit cancelled status can still be listed publicly if asked:
        st, r = self.req("GET", "/maintenance?status=cancelled&area=Logeshwaram")
        self.assertEqual(st, 200, r)
        self.assertTrue(any(m["id"] == cancelled["id"] for m in r["maintenances"]), r)

    # ---------------- regression ----------------
    def test_10_complaint_registration_contract_unchanged(self):
        st, r = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER",
            "description": "No power in Logeshwaram",
            "location": "Logeshwaram",
            "contact_number": "9847000001",
        })
        self.assertEqual(st, 200, r)
        self.assertEqual(set(r.keys()), {"complaint_id", "status"})
        self.assertEqual(r["status"], "registered")

        st, health = self.req("GET", "/health")
        self.assertEqual(st, 200, health)
        self.assertIn("scheduled_maintenance_count", health)

    def test_11_dashboard_html_has_maintenance_view(self):
        st, html = self.req("GET", "/officer")
        self.assertEqual(st, 200)
        for needle in ("Scheduled Maintenance", "maintenanceViewWrap", "openMaintenanceView",
                       "maint_title", "maint_start_time", "maint_affected_area", "+ Add Maintenance",
                       "Section Officer Desk", "loginUser", "<th>Phone</th>", "Agent DB Validation Lookup"):
            self.assertIn(needle, html)
        self.assertEqual(html.count("<script"), 1)
        self.assertEqual(html.count("</script>"), 1)


if __name__ == "__main__":
    unittest.main()
