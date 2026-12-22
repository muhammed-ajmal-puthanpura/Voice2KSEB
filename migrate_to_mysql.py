#!/usr/bin/env python3
"""One-time copy helper: copy existing SQLite backend data into MySQL `kseb_samvaad`.

Usage (PowerShell inside Voice2KSEB folder):
    $env:SAMVAAD_MYSQL_PASSWORD = "YourRootPassword"   # only set in your terminal, never in code
    python migrate_to_mysql.py                          # uses default samvaad_backend/data/samvaad_backend.sqlite3
    python migrate_to_mysql.py path\\to\\my_backup.sqlite3

What it copies (never deletes the source .sqlite3 file!):
    - All complaints (preserving KSEB-xxxxx IDs, status, section_office_id, Malayalam text, timestamps)
    - All call logs from the post-call webhook (deduplicated by external_call_id / id)
    - All consumers in the consumers table + seeds demo consumers for SEC-01..SEC-06
    - Complaint status history and officer users (existing MySQL usernames are left untouched)

Safe to run more than once (uses INSERT IGNORE).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from run_samvaad_backend import main as backend_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    sqlite_arg = args.pop(0) if args and not args[0].startswith("-") else None
    cli = ["--migrate-from-sqlite", *( [sqlite_arg] if sqlite_arg else [] ), *args]
    return backend_main(cli)


if __name__ == "__main__":
    raise SystemExit(main())
