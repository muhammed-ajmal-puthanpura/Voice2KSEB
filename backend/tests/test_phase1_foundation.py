"""Phase 1 tests: models, database integrity, health, auth."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_otp,
    hash_otp,
    hash_password,
    mask_consumer_number,
    verify_otp_hash,
    verify_password,
)
from app.models import Complaint, ComplaintStatus, Consumer


class TestModels:
    def test_create_consumer_with_complaint(self, db_session):
        consumer = Consumer(
            consumer_number="1150000000001",
            name="Test Consumer",
            registered_mobile="9847000000",
            address="Test Address",
            section_office="Kannur",
            subdivision="Kannur North",
        )
        db_session.add(consumer)
        db_session.flush()

        complaint = Complaint(
            complaint_reference="KSEB-260101-000002",
            consumer_id=consumer.id,
            complaint_category="power_failure",
            complaint_description="No power",
            location="Kannur",
            section_office="Kannur",
        )
        db_session.add(complaint)
        db_session.commit()

        assert complaint.id is not None
        assert consumer.complaints[0].complaint_reference == "KSEB-260101-000002"
        assert complaint.status == ComplaintStatus.NEW

    def test_duplicate_consumer_number_rejected(self, db_session):
        base = dict(
            name="A", registered_mobile="9847000000", address="X",
            section_office="K", subdivision="K",
        )
        db_session.add(Consumer(consumer_number="1150000000002", **base))
        db_session.commit()
        db_session.add(Consumer(consumer_number="1150000000002", **base))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_duplicate_complaint_reference_rejected(self, db_session):
        c = Consumer(
            consumer_number="1150000000003", name="B", registered_mobile="9847000001",
            address="Y", section_office="K", subdivision="K",
        )
        db_session.add(c)
        db_session.flush()
        for _ in range(2):
            db_session.add(
                Complaint(
                    complaint_reference="KSEB-260101-000003",
                    consumer_id=c.id,
                    complaint_category="meter",
                    complaint_description="x",
                    location="Kannur",
                    section_office="Kannur",
                )
            )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


class TestSecurity:
    def test_password_hash_roundtrip(self):
        hashed = hash_password("s3cret-pass")
        assert hashed != "s3cret-pass"
        assert verify_password("s3cret-pass", hashed)
        assert not verify_password("wrong", hashed)

    def test_jwt_roundtrip(self):
        token = create_access_token("admin@kseb.local", "admin")
        payload = decode_access_token(token)
        assert payload["sub"] == "admin@kseb.local"
        assert payload["role"] == "admin"

    def test_otp_hash_never_plaintext(self):
        otp = generate_otp()
        stored = hash_otp(otp)
        assert otp not in stored
        assert verify_otp_hash(otp, stored)
        assert not verify_otp_hash("000000" if otp != "000000" else "111111", stored)

    def test_mask_consumer_number(self):
        assert mask_consumer_number("1150012345678") == "*********5678"
        assert mask_consumer_number(None) == "***"


class TestHealth:
    def test_health_endpoint(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["database"] == "ok"
        assert "integrations" in body

    def test_root_disclaimer(self, client):
        body = client.get("/").json()
        assert "Not affiliated" in body["disclaimer"]


class TestAuth:
    def test_login_success_and_me(self, seeded_client, admin_token):
        resp = seeded_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert resp.status_code == 200
        assert resp.json()["role"] == "admin"

    def test_login_wrong_password(self, seeded_client):
        from app.core.config import settings

        resp = seeded_client.post(
            "/api/v1/auth/login",
            json={"email": settings.admin_seed_email, "password": "wrong"},
        )
        assert resp.status_code == 401

    def test_me_requires_token(self, seeded_client):
        assert seeded_client.get("/api/v1/auth/me").status_code == 401

    def test_me_rejects_bad_token(self, seeded_client):
        resp = seeded_client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"}
        )
        assert resp.status_code == 401


# --- password hashing is bcrypt-direct (no passlib dependency) ---

def test_hash_password_produces_bcrypt_hash():
    from app.core.security import hash_password, verify_password

    h = hash_password("admin123")
    assert h.startswith("$2b$"), "expected a bcrypt hash"
    assert verify_password("admin123", h)
    assert not verify_password("wrong", h)


def test_hashes_are_salted_and_verifiable_across_instances():
    from app.core.security import hash_password, verify_password

    a, b = hash_password("same-pass"), hash_password("same-pass")
    assert a != b, "bcrypt salts must differ per call"
    assert verify_password("same-pass", a) and verify_password("same-pass", b)


def test_verify_password_handles_garbage_hash_without_raising():
    from app.core.security import verify_password

    assert verify_password("x", "not-a-bcrypt-hash") is False
    assert verify_password("x", "") is False


def test_password_over_bcrypt_limit_is_rejected_not_truncated():
    """bcrypt silently truncates at 72 bytes; we must refuse instead."""
    import pytest

    from app.core.security import hash_password

    with pytest.raises(ValueError, match="72-byte"):
        hash_password("x" * 73)
    assert hash_password("x" * 72).startswith("$2b$")


def test_seeded_admin_password_still_verifies(db_session):
    """The seeded admin hash must remain compatible after dropping passlib."""
    from sqlalchemy import select

    from app.core.security import verify_password
    from app.database.seed import seed_demo_data
    from app.models import AdminUser

    seed_demo_data(db_session, admin_email="a@b.test", admin_password="admin123")
    admin = db_session.scalar(select(AdminUser).where(AdminUser.email == "a@b.test"))
    assert admin is not None
    assert verify_password("admin123", admin.hashed_password)
    assert not verify_password("wrong", admin.hashed_password)
