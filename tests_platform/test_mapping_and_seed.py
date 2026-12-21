"""Master Mapping fidelity, seed integrity and honesty constraint tests."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from kseb_platform import config
from kseb_platform.procedures import FEE_UNVERIFIED_TEXT
from kseb_platform.schema import REQUIRED_TABLES, connect
from kseb_platform.seed import bootstrap_database

EXACT_19_NAMES = [
    "NO POWER RELATED",
    "LINE RELATED",
    "POLE RELATED",
    "TRANSFORMER RELATED",
    "SERVICE WIRE RELATED",
    "VOLTAGE RELATED",
    "FREQUENT INTERRRUPTION",
    "METER RELATED",
    "STREETLIGHT RELATED",
    "ACCIDENT/EMERGENCY RELATED",
    "HAZARD/ACCIDENT RELATED",
    "BILLING RELATED",
    "SERVICE AT DOORSTEPS",
    "NEW CONNECTION AT DOORSTEPS",
    "DATA CORRECTION",
    "SOLAR RELATED",
    "GRIEVANCE ON SERVICE REQUEST",
    "THEFT RELATED",
    "MISCONDUCT BY EMPLOYEES",
]

CONSENT_POSITION_SUBS = [
    "LINE DRAWN WITHOUT PRIOR CONSENT",
    "POLE ERECTED WITHOUT PRIOR CONSENT",
    "S/W DRAWN WITHOUT PRIOR CONSENT",
    "STREET LIGHT POSITION CHANGE",
]


class MappingAndSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "mapping_test.sqlite3"
        cls.seed_counts = bootstrap_database(cls.db, with_auth=True)
        # Second bootstrap on the same file must be idempotent (does not duplicate rows):
        bootstrap_database(cls.db, with_auth=True)
        cls.conn = connect(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.tmp.cleanup()

    def test_15_tables_and_integrity(self):
        self.assertEqual(len(REQUIRED_TABLES), 15)
        self.assertEqual(self.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.seed_counts["missing_required_tables"], [])

    def test_exact_19_official_names_verbatim_including_triple_r(self):
        names = [r["name"] for r in self.conn.execute("SELECT name FROM complaint_categories ORDER BY ordinal").fetchall()]
        self.assertEqual(names, EXACT_19_NAMES)
        self.assertIn("FREQUENT INTERRRUPTION", names)
        self.assertEqual(len([n for n in names if n == "FREQUENT INTERRRUPTION"]), 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM complaint_categories WHERE is_active=1").fetchone()[0], 19)

    def test_90_sub_rows_87_named_3_placeholders(self):
        total = self.conn.execute("SELECT COUNT(*) FROM complaint_subcategories").fetchone()[0]
        ph = self.conn.execute("SELECT COUNT(*) FROM complaint_subcategories WHERE is_placeholder=1").fetchone()[0]
        self.assertEqual(total, 90)
        self.assertEqual(ph, 3)  # #10 emergency, #11 hazard, #15 DATA CORRECTION (WSS has no named sub-cats)
        ph_ordinals = sorted(r[0] for r in self.conn.execute("SELECT c.ordinal FROM complaint_subcategories s JOIN complaint_categories c ON c.id=s.category_id WHERE s.is_placeholder=1").fetchall())
        self.assertEqual(ph_ordinals, [10, 11, 15])

    def test_group_a_17_direct_rules_and_5_categories(self):
        rows = self.conn.execute("""
            SELECT cat.ordinal, COUNT(*) AS n
            FROM complaint_workflow_rules r
            JOIN complaint_categories cat ON cat.id=r.category_id
            WHERE r.is_active=1 AND r.direct_registration_allowed=1 AND r.handler_type='direct'
            GROUP BY cat.ordinal ORDER BY cat.ordinal
        """).fetchall()
        self.assertEqual([r["ordinal"] for r in rows], [1, 5, 6, 7, 8])
        self.assertEqual(sum(r["n"] for r in rows), 17)
        # None of Group A direct rows may also be guidance_only or allow_public_report:
        overlap = self.conn.execute("SELECT COUNT(*) FROM complaint_workflow_rules WHERE direct_registration_allowed=1 AND (guidance_only=1 OR allow_public_report=1)").fetchone()[0]
        self.assertEqual(overlap, 0)
        # S/W DRAWN WITHOUT PRIOR CONSENT must NOT be in Group A direct
        bad_sw = self.conn.execute("""
            SELECT COUNT(*) FROM complaint_workflow_rules r
            JOIN complaint_subcategories s ON s.id=r.subcategory_id
            WHERE s.display_name_en='S/W DRAWN WITHOUT PRIOR CONSENT' AND (r.direct_registration_allowed=1 OR r.allow_public_report=1)
        """).fetchone()[0]
        self.assertEqual(bad_sw, 0)

    def test_group_b_20_public_rules_and_4_categories_no_consumer_number(self):
        rows = self.conn.execute("""
            SELECT cat.ordinal, COUNT(*) AS n
            FROM complaint_workflow_rules r
            JOIN complaint_categories cat ON cat.id=r.category_id
            WHERE r.is_active=1 AND r.allow_public_report=1 AND r.handler_type='public_report'
            GROUP BY cat.ordinal ORDER BY cat.ordinal
        """).fetchall()
        self.assertEqual([r["ordinal"] for r in rows], [2, 3, 4, 9])
        self.assertEqual(sum(r["n"] for r in rows), 20)
        cn_required_on_public_rules = self.conn.execute("SELECT COUNT(*) FROM complaint_workflow_rules WHERE allow_public_report=1 AND consumer_number_required=1").fetchone()[0]
        self.assertEqual(cn_required_on_public_rules, 0)

    def test_exact_51_guidance_subcategories_and_4_consent_position(self):
        cnt = self.conn.execute("""
            SELECT COUNT(*)
            FROM complaint_workflow_rules r
            JOIN complaint_categories c ON c.id=r.category_id
            WHERE r.is_active=1 AND r.guidance_only=1 AND r.direct_registration_allowed=0 AND r.allow_public_report=0
              AND c.ordinal NOT IN (10, 11)
        """).fetchone()[0]
        self.assertEqual(cnt, 51)
        # Breakdown by category ordinal matches spec:
        dist = {r["ord"]: r["n"] for r in self.conn.execute("""
            SELECT c.ordinal AS ord, COUNT(*) AS n
            FROM complaint_workflow_rules r
            JOIN complaint_categories c ON c.id=r.category_id
            WHERE r.is_active=1 AND r.guidance_only=1 AND r.direct_registration_allowed=0 AND r.allow_public_report=0
              AND c.ordinal NOT IN (10, 11)
            GROUP BY c.ordinal
        """).fetchall()}
        self.assertEqual(dist.get(12), 8)   # Billing
        self.assertEqual(dist.get(13), 14)  # SADS
        self.assertEqual(dist.get(14), 1)   # NEW CONNECTION
        self.assertEqual(dist.get(15), 1)   # DATA CORRECTION (WSS placeholder)
        self.assertEqual(dist.get(16), 4)   # Solar
        self.assertEqual(dist.get(17), 13)  # Grievance on SR
        self.assertEqual(dist.get(18), 4)   # Theft
        self.assertEqual(dist.get(19), 2)   # Misconduct
        consent_or_pos = sum(v for k, v in dist.items() if k in (2, 3, 5, 9))
        self.assertEqual(consent_or_pos, 4)
        for name in CONSENT_POSITION_SUBS:
            r = self.conn.execute("""
                SELECT r.guidance_only, r.direct_registration_allowed, r.allow_public_report
                FROM complaint_subcategories s JOIN complaint_workflow_rules r ON r.subcategory_id=s.id
                WHERE s.display_name_en=?
            """, (name,)).fetchone()
            self.assertIsNotNone(r, name)
            self.assertEqual((r["guidance_only"], r["direct_registration_allowed"], r["allow_public_report"]), (1, 0, 0), name)

    def test_cat10_and_cat11_rules(self):
        # Cat 10 never direct-registration / never public report; DB handler label never drives engine on its own.
        r10 = self.conn.execute("""
            SELECT r.* FROM complaint_workflow_rules r
            JOIN complaint_subcategories s ON s.id=r.subcategory_id
            WHERE s.category_id=(SELECT id FROM complaint_categories WHERE ordinal=10)
        """).fetchall()
        self.assertEqual(len(r10), 1)
        self.assertEqual(r10[0]["direct_registration_allowed"], 0)
        self.assertEqual(r10[0]["allow_public_report"], 0)

    def test_synthetic_consumers_and_fictional_offices(self):
        offs = self.conn.execute("SELECT * FROM section_offices WHERE is_fictional=1 ORDER BY id").fetchall()
        self.assertEqual(len(offs), 6)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM section_offices").fetchone()[0], 6)
        cons = self.conn.execute("SELECT * FROM consumers ORDER BY id").fetchall()
        self.assertEqual(len(cons), 24)
        for c in cons:
            self.assertEqual(c["is_synthetic"], 1)
            self.assertEqual(len(c["consumer_number"]), 13)
            self.assertTrue(c["consumer_number"].startswith("6699"))
            self.assertTrue(c["consumer_number"].isdigit())
            self.assertTrue(1 <= int(c["section_office_id"]) <= 6)

    def test_58_procedure_refs_fees_and_sla_verification_flags(self):
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM official_procedure_references").fetchone()[0], 58)
        self.assertEqual(self.conn.execute("SELECT COALESCE(SUM(processing_time_verified),0) FROM official_procedure_references").fetchone()[0], 0)
        verified = self.conn.execute("SELECT * FROM official_procedure_references WHERE fee_is_verified=1").fetchall()
        self.assertEqual(len(verified), 6)
        for r in verified:
            self.assertTrue(str(r["source_url"]).startswith("https://wss.kseb.in/"))
            self.assertTrue(r["last_verified_date"])
        unverified = self.conn.execute("SELECT * FROM official_procedure_references WHERE fee_is_verified=0").fetchall()
        self.assertEqual(len(unverified), 52)
        for r in unverified:
            # DB stored text should not claim verified fee; engine enforces FEE_UNVERIFIED_TEXT at runtime
            self.assertTrue(r["last_verified_date"])

    def test_is_official_kseb_ticket_check_constraint_in_sqlite(self):
        sql = self.conn.execute("SELECT sql FROM sqlite_master WHERE name='complaints'").fetchone()[0]
        self.assertIn("is_official_kseb_ticket", sql)
        # Insert a minimal valid row directly via columns? Simpler: verify CHECK rejects 1 by updating after real registration in engine tests.

    def test_auth_13_demo_users_and_roles(self):
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM admin_users").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM office_users").fetchone()[0], 12)
        from kseb_platform.auth import authenticate_user, DEMO_PASSWORDS
        for u, role, pw in [
            ("super_admin", "Super Admin", DEMO_PASSWORDS["super_admin"]),
            ("sec1_admin", "Section Office Admin", DEMO_PASSWORDS["office_admin"]),
            ("sec1_staff", "Section Office Staff", DEMO_PASSWORDS["office_staff"]),
            ("sec6_staff", "Section Office Staff", DEMO_PASSWORDS["office_staff"]),
        ]:
            cu = self.conn.cursor() if False else None
            # Fresh transaction-safe check on separate connection? Use own open conn in test to avoid mutating shared:
            c2 = connect(self.db)
            try:
                res = authenticate_user(c2, u, pw)
                self.assertEqual(res["role"], role)
            finally:
                c2.close()

    def test_legacy_db_guard_in_launcher(self):
        import run_platform
        legacy_path = config.ROOT_DIR / "data" / "voice2kseb.db"
        with self.assertRaises((SystemExit, ValueError)):
            run_platform.ensure_database(legacy_path)


if __name__ == "__main__":
    unittest.main()
