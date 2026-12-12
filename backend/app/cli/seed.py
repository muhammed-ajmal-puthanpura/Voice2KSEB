"""Seed the database with fictional demo data.

Usage:
    python -m app.cli.seed          # create admin + 6 demo consumers
    python -m app.cli.seed --reset  # drop and recreate all tables first (DEV ONLY)

Every consumer is fictional. Never run --reset against production.
"""

from __future__ import annotations

import argparse
import sys

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.database.base import Base
from app.database.seed import seed_demo_data
from app.database.session import SessionLocal, engine

logger = get_logger("cli.seed")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Voice2KSEB demo data")
    parser.add_argument("--reset", action="store_true", help="drop and recreate all tables")
    args = parser.parse_args()

    configure_logging()
    if args.reset:
        if settings.app_env == "production":
            logger.error("Refusing --reset in production environment.")
            return 1
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        logger.info("Dropped and recreated all tables.")

    with SessionLocal() as db:
        created = seed_demo_data(
            db,
            admin_email=settings.admin_seed_email,
            admin_password=settings.admin_seed_password,
        )
    logger.info("Seed complete: %s", created)
    print(
        f"\nDemo admin login:\n  email:    {settings.admin_seed_email}\n"
        f"  password: {settings.admin_seed_password}\n"
        f"Demo consumer numbers: 1150012345678, 1150098765432, 1170055512345, "
        f"1120044433221, 1180077712345, 1140022233344\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
