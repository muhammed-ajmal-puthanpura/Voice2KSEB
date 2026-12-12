"""SQLAlchemy engine / session management.

Supports PostgreSQL (production) and SQLite (local development + tests).
Session handling is FastAPI-dependency friendly and transaction-safe.
"""

from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.database.base import Base


def _build_engine() -> Engine:
    kwargs: dict = {"echo": settings.db_echo, "future": True}
    if settings.is_sqlite:
        # check_same_thread=False is required because Pipecat pipelines run
        # audio processing in worker threads.
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
        )
    return create_engine(settings.database_url, **kwargs)


engine = _build_engine()

if settings.is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - glue
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope usable outside request handlers (tools, workers)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Intended for tests and first-run bootstrap only.

    Production schema changes always go through Alembic migrations.
    """
    from app import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)


def metadata_for_models():
    """Return Base.metadata with every mapper imported (used by tests)."""
    from app import models  # noqa: F401

    return Base.metadata
