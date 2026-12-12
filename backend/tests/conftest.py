"""Shared pytest fixtures."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# Force test settings before any app import.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_voice2kseb.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-for-hs256")
os.environ.setdefault("OTP_REQUIRED", "false")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.database.session import get_db  # noqa: E402


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session(db_engine):
    TestingSession = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_engine, monkeypatch):
    """FastAPI client wired to the in-memory test database."""
    from app.database import session as session_module

    TestingSession = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(session_module, "SessionLocal", TestingSession)

    from app.main import create_app

    app = create_app()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    # Rebind the session factory used by session_scope() inside tools.
    monkeypatch.setattr(session_module, "SessionLocal", TestingSession)

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def seeded_client(client, db_engine):
    """Client whose database contains demo consumers and an admin user."""
    from sqlalchemy.orm import sessionmaker

    from app.core.config import settings
    from app.database.seed import seed_demo_data

    TestingSession = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    db = TestingSession()
    seed_demo_data(db, admin_email=settings.admin_seed_email, admin_password=settings.admin_seed_password)
    db.close()
    return client


@pytest.fixture()
def admin_token(seeded_client) -> str:
    from app.core.config import settings

    resp = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": settings.admin_seed_email, "password": settings.admin_seed_password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(autouse=True)
def _cleanup_demo_db():
    """Remove the on-disk sqlite file created by app startup, if any."""
    yield
    for name in ("test_voice2kseb.db",):
        path = Path(name)
        if path.exists():
            path.unlink(missing_ok=True)
