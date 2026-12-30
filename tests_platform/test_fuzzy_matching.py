"""Tests for fuzzy locality matching (normalize -> phonetic fold -> >=80 similarity).

Covers the shared helper plus its use in:
- scheduled-maintenance endpoints (public lookup + officer list area filter)
- public consumer lookup area narrowing (misheard area still verifies the consumer)
- duplicate-complaint location matching (folded variants match; different
  localities and vague generic overlaps still do NOT suppress)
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

from samvaad_backend.fuzzy_match import (
    area_fuzzy_ratio,
    area_matches,
    fold_name,
    fuzzy_ratio,
    fuzzy_threshold,
    normalize_name,
)
from samvaad_backend.duplicate_db import location_match
from samvaad_backend.server import create_backend_server


def _future(days=7):
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


class FuzzyUnitTests(unittest.TestCase):
    def test_01_normalize_and_fold(self):
        self.assertEqual(normalize_name("  Logeshwaram   Junction "), "logeshwaram junction")
        self.assertEqual(normalize_name("LOGESHWARAM,"), "logeshwaram")
        # The spec example: k/g fold makes the misheard variant fold-equal:
        self.assertEqual(fold_name("Lokeshwaram"), fold_name("Logeshwaram"))
        # Doubled letters written single or double now fold equal too:
        self.assertEqual(fold_name("Pinnarayi"), fold_name("Pinarayi"))
        self.assertGreaterEqual(area_fuzzy_ratio("Pinnarayi", "Pinarayi"), 80)
        self.assertEqual(fuzzy_threshold(), 80.0)

    def test_01b_wide_sound_alike_set(self):
        # Consonant groups: th/t, dh/d, ch/j, labials p/b/v, zh/l, doubled letters:
        self.assertEqual(fold_name("Thalassery"), fold_name("Talassery"))
        self.assertEqual(fold_name("Dharmadam"), fold_name("Darmadam"))
        self.assertEqual(fold_name("Chokli"), fold_name("Jokli"))
        self.assertEqual(fold_name("Palayam"), fold_name("Valayam"))
        self.assertEqual(fold_name("Kannavam"), fold_name("Kanavam"))
        self.assertEqual(fold_name("Keezhallur"), fold_name("Kizhallur"))
        # Vowel groups: oo/u, o/oo, aa/a:
        self.assertEqual(fold_name("Peravoor"), fold_name("Peravur"))
        self.assertEqual(fold_name("Kadirur"), fold_name("Kaadirur"))
        self.assertEqual(fold_name("Logeshwaram"), fold_name("Lugeshwaram"))
        # Combined vowel + consonant swap in one retry ("Peravoor" -> "Perapur"):
        self.assertEqual(fold_name("Peravoor"), fold_name("Perapur"))
        self.assertTrue(area_matches("Perapur", "Peravoor"))
        # The wider net still does not pull in different localities:
        self.assertFalse(area_matches("Kadirur", "Keezhallur"))
        self.assertFalse(area_matches("Logeshwaram", "Neerkunnam"))
        self.assertFalse(area_matches("Pinarayi", "Peravoor"))

    def test_02_threshold_guards_against_nearby_localities(self):
        self.assertTrue(area_matches("Lokeshwaram", "Logeshwaram, Thalassery North"))
        self.assertTrue(area_matches("Pinnarayi", "Pinarayi"))
        self.assertTrue(area_matches("Dharmadam", "Dharmadam beach road"))
        self.assertFalse(area_matches("Lokeshwaram", "Neerkunnam"))
        self.assertFalse(area_matches("Palayam", "Logeshwaram, Thalassery North"))
        self.assertFalse(area_matches("Kadirur", "Keezhallur"))
        self.assertGreaterEqual(area_fuzzy_ratio("Lokeshwaram", "Logeshwaram"), 80)
        self.assertLess(area_fuzzy_ratio("Logeshwaram", "Neerkunnam"), 80)
        # Whole-string ratio alone is not used for area filters (parts/tokens are):
        self.assertLess(fuzzy_ratio("Lokeshwaram", "Logeshwaram, Thalassery North"), 80)

    def test_02b_duplicate_location_match_uses_token_fuzzy(self):
        # Double-letter variant inside a longer stored location: whole strings are
        # dissimilar (~55) but the fuzzy token pair is >=80 -> strong for outages:
        lvl, _score, shared = location_match("Pinnarayi", "Pinarayi temple road", "outage")
        self.assertEqual(lvl, "strong")
        self.assertTrue(shared)
        # Dropped-letter variant:
        self.assertEqual(location_match("Logeswaram", "Logeshwaram", "outage")[0], "strong")
        # Different nearby locality stays below threshold -> no match:
        self.assertEqual(location_match("Neerkunnam temple road", "Logeshwaram junction", "outage")[0], "none")
        self.assertEqual(location_match("Kadirur", "Keezhallur", "outage")[0], "none")
        # Generic-only overlap stays uncertain (never suppresses on its own):
        self.assertEqual(location_match("Thalassery North, Palayam", "Thalassery", "outage")[0], "possible")
        # Street lights: same light with a misheard locality matches, a different
        # light in the same locality still does not merge:
        self.assertEqual(location_match("Pinnarayi temple road", "Pinarayi temple road", "streetlight")[0], "strong")
        self.assertEqual(
            location_match("Dharmadam school junction", "Dharmadam beach road, opposite school gate", "streetlight")[0],
            "possible",
        )


class FuzzyEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "fuzzy_test.sqlite3"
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
            with urllib.request.urlopen(rq, timeout=10) as r:
                raw = r.read().decode("utf-8")
                return r.status, json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw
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
        return r["token"]

    def create_maintenance(self, token, area):
        day = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
        st, r = self.req("POST", "/api/officer/maintenance", {
            "maintenance_title": "Feeder shutdown",
            "description": "Planned work",
            "affected_area": area,
            "start_time": f"{day}T10:00",
            "end_time": f"{day}T12:00",
            "status": "scheduled",
        }, token=token)
        self.assertEqual(st, 200, r)
        return r["maintenance"]

    def test_03_maintenance_public_lookup_fuzzy_area(self):
        tok = self.login("sec1")
        item = self.create_maintenance(tok, "Logeshwaram, Thalassery North")

        # Misheard variant (k for g) found via public voice-agent lookup:
        st, r = self.req("GET", "/maintenance/lookup?" + urllib.parse.urlencode({"area": "Lokeshwaram"}))
        self.assertEqual(st, 200, r)
        self.assertTrue(r["found"], r)
        self.assertEqual(r["maintenance"]["id"], item["id"])

        # Double-letter variant + case/space noise:
        st, r = self.req("GET", "/maintenance?area=" + urllib.parse.quote("  LOGESHWARAM "))
        self.assertEqual(st, 200, r)
        self.assertTrue(any(m["id"] == item["id"] for m in r["maintenances"]), r)

        # A different nearby locality must NOT match:
        st, r = self.req("GET", "/maintenance/lookup?" + urllib.parse.urlencode({"area": "Neerkunnam"}))
        self.assertEqual(st, 200, r)
        self.assertFalse(r["found"], r)

    def test_04_maintenance_officer_list_fuzzy_area(self):
        tok = self.login("sec1")
        item = self.create_maintenance(tok, "Logeshwaram, Thalassery North")
        st, r = self.req("GET", "/api/officer/maintenance?area=Lokeshwaram", token=tok)
        self.assertEqual(st, 200, r)
        self.assertIn(item["id"], [m["id"] for m in r["maintenances"]])
        st, r = self.req("GET", "/api/officer/maintenance?area=Palayam", token=tok)
        self.assertEqual(st, 200, r)
        self.assertNotIn(item["id"], [m["id"] for m in r["maintenances"]])

    def test_05_consumer_lookup_fuzzy_area_narrows_last5_collision(self):
        # Seeded consumer SEC-01 seq2 (Fathima Suhara P.): number 6000100002, area Logeshwaram, last5=00002
        # shared across offices -> area must disambiguate. Mishear Logeshwaram as Lokeshwaram:
        st, r = self.req("GET", "/consumers/lookup?" + urllib.parse.urlencode({"last5": "00002", "area": "Lokeshwaram"}))
        self.assertEqual(st, 200, r)
        self.assertTrue(r["verified"], r)
        self.assertEqual(r["consumer_number"], "6000100002")
        self.assertIn("Logeshwaram", r["area"])

    def test_06_duplicate_detection_fuzzy_location_variant(self):
        st, reg = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER", "location": "Logeshwaram junction",
            "description": "No power since morning",
        })
        self.assertEqual(st, 200, reg)

        # Misheard locality variant folds to the same tokens -> Scenario A duplicate:
        st, r = self.req("POST", "/complaints/duplicate-check", {
            "location": "Lokeshwaram", "complaint_category": "NO POWER",
        })
        self.assertEqual(st, 200, r)
        self.assertTrue(r["is_duplicate"], r)
        self.assertEqual(r["existing_complaint_id"], reg["complaint_id"])

        # A genuinely different locality is not suppressed:
        st, r = self.req("POST", "/complaints/duplicate-check", {
            "location": "Neerkunnam temple road", "complaint_category": "NO POWER",
        })
        self.assertEqual(st, 200, r)
        self.assertFalse(r["is_duplicate"], r)

    def test_07_duplicate_check_token_fuzzy_beyond_fold(self):
        # Stored with single 'n'; caller says double 'n' — not a fold pair, the
        # >=80 token similarity must catch it in both the check tool AND the
        # registration guard (POST /complaints returns the existing ref, no new row):
        st, reg = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER", "location": "Pinarayi temple road",
            "description": "No power since morning",
        })
        self.assertEqual(st, 200, reg)

        st, r = self.req("POST", "/complaints/duplicate-check", {
            "location": "Pinnarayi", "complaint_category": "NO POWER",
        })
        self.assertEqual(st, 200, r)
        self.assertTrue(r["is_duplicate"], r)
        self.assertEqual(r["scenario"], "A")
        self.assertEqual(r["existing_complaint_id"], reg["complaint_id"])

        # Registration guard: same misheard variant, no consumer number -> existing ref:
        st, reg2 = self.req("POST", "/complaints", {
            "complaint_category": "NO POWER", "location": "Pinnarayi",
            "description": "Still no power",
        })
        self.assertEqual(st, 200, reg2)
        self.assertEqual(reg2["complaint_id"], reg["complaint_id"])

    def test_08_maintenance_lookup_wide_variant_spellings(self):
        tok = self.login("sec6")
        item = self.create_maintenance(tok, "Peravoor")
        # Combined vowel+consonant variant and oo/u variant both find it:
        for variant in ("Perapur", "Peravur", "PERAVOOR"):
            st, r = self.req("GET", "/maintenance/lookup?" + urllib.parse.urlencode({"area": variant}))
            self.assertEqual(st, 200, r)
            self.assertTrue(r["found"], (variant, r))
            self.assertEqual(r["maintenance"]["id"], item["id"], variant)
        # A different locality still does not match:
        st, r = self.req("GET", "/maintenance/lookup?" + urllib.parse.urlencode({"area": "Kannavam"}))
        self.assertEqual(st, 200, r)
        self.assertFalse(r["found"], r)


if __name__ == "__main__":
    unittest.main()
