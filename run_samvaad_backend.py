#!/usr/bin/env python3
"""Run the standalone Samvaad KSEB backend + DB (SQLite default, MySQL 8 supported).

SQLite mode needs Python 3.10+ standard library ONLY (zero pip install).
MySQL 8 mode needs the driver:  python -m pip install mysql-connector-python

Examples (PowerShell on Windows):
    # SQLite (default — works immediately without MySQL):
    python run_samvaad_backend.py

    # One-time check of MySQL connection + auto-create kseb_samvaad tables:
    $env:SAMVAAD_MYSQL_PASSWORD = "YourRootPassword"
    python run_samvaad_backend.py --check-mysql

    # One-time copy of existing SQLite records into MySQL:
    python run_samvaad_backend.py --migrate-from-sqlite

    # Run backend on MySQL kseb_samvaad database:
    python run_samvaad_backend.py --mysql
    # (or $env:SAMVAAD_DB_BACKEND = "mysql" then python run_samvaad_backend.py)

Endpoints for Samvaad (all open with Auth = None by default):
    POST /webhook/call-logs     -> post-call webhook (deduplicated by interaction_id / call_id)
    POST /complaints           -> in-call tool -> exact JSON {"complaint_id":"KSEB-...","status":"registered"}
    GET|POST /complaints/status-> follow-up tool by ref_number/complaint_id OR consumer_number -> message_for_caller
    GET|POST /consumers/lookup -> optional in-call consumer master lookup by consumer_number -> office & name
    GET  /                     -> Section Officer Dashboard (sec1..sec6 / kseb123 | admin / admin123)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def load_dotenv_local(path: Path | None = None) -> None:
    """Load optional .env file in project folder (already gitignored) so PowerShell users
    don't have to re-run $env:SAMVAAD_MYSQL_PASSWORD in every new window.
    Existing environment variables (like $env:...) always win over .env values.
    """
    p = path or (ROOT_DIR / ".env")
    if not p.exists():
        return
    try:
        for raw in p.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            if k and k.replace("_", "").isalnum():
                os.environ.setdefault(k, v)
    except Exception:
        pass

from samvaad_backend.db_backend import MySQLConfig, is_mysql  # noqa: E402
from samvaad_backend.migration import (  # noqa: E402
    build_mysql_config_from_args,
    check_mysql_connection,
    migrate_sqlite_to_mysql,
)
from samvaad_backend.server import create_backend_server  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    load_dotenv_local()
    parser = argparse.ArgumentParser(description="Standalone backend + DB for Samvaad KSEB voice agent")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"), help="Bind address (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8090")), help="Port (default 8090, or PORT env)")
    parser.add_argument(
        "--db",
        default=os.environ.get("SAMVAAD_DB_PATH", str(ROOT_DIR / "samvaad_backend" / "data" / "samvaad_backend.sqlite3")),
        help="SQLite database file path (used when DB backend is sqlite)",
    )
    parser.add_argument(
        "--db-backend",
        default=os.environ.get("SAMVAAD_DB_BACKEND", "mysql" if os.environ.get("USE_MYSQL", "").lower() in ("1", "true", "yes") else "sqlite"),
        choices=["sqlite", "mysql"],
        help="Database backend: sqlite (default) or mysql",
    )
    parser.add_argument("--mysql", action="store_true", help="Shortcut for --db-backend mysql (connects to MySQL 8)")
    parser.add_argument("--mysql-host", default=os.environ.get("SAMVAAD_MYSQL_HOST") or os.environ.get("MYSQL_HOST", "127.0.0.1"))
    parser.add_argument("--mysql-port", type=int, default=int(os.environ.get("SAMVAAD_MYSQL_PORT") or os.environ.get("MYSQL_PORT", "3306")))
    parser.add_argument("--mysql-user", default=os.environ.get("SAMVAAD_MYSQL_USER") or os.environ.get("MYSQL_USER", "root"))
    parser.add_argument("--mysql-password", default=None, help="Prefer setting $env:SAMVAAD_MYSQL_PASSWORD in PowerShell instead of putting password in CLI")
    parser.add_argument("--mysql-db", dest="mysql_database", default=os.environ.get("SAMVAAD_MYSQL_DATABASE") or os.environ.get("MYSQL_DATABASE", "kseb_samvaad"), help="MySQL database name (default kseb_samvaad)")

    parser.add_argument("--check-mysql", action="store_true", help="Test MySQL connection, create kseb_samvaad + tables, and exit")
    parser.add_argument(
        "--migrate-from-sqlite",
        nargs="?",
        const="__use_default_db__",
        default=None,
        help="Copy SQLite records into MySQL and exit (optionally give .sqlite3 path; defaults to --db file)",
    )

    parser.add_argument(
        "--api-token",
        default=os.environ.get("SAMVAAD_API_TOKEN", ""),
        help="Optional token for POST /complaints (default: none — auth 'None' in Samvaad)",
    )
    parser.add_argument(
        "--webhook-token",
        default=os.environ.get("SAMVAAD_WEBHOOK_TOKEN", ""),
        help="Optional secret for webhook (default: none — works with just the URL)",
    )
    parser.add_argument("--verbose", action="store_true", help="Print full received JSON bodies to console as well")
    args = parser.parse_args(argv)

    use_mysql = bool(args.mysql or str(args.db_backend).lower() == "mysql")
    mysql_cfg = build_mysql_config_from_args(args)

    try:
        if args.check_mysql:
            ok = check_mysql_connection(mysql_cfg)
            return 0 if ok else 1
        if args.migrate_from_sqlite is not None:
            spath = args.db if args.migrate_from_sqlite == "__use_default_db__" else args.migrate_from_sqlite
            try:
                migrate_sqlite_to_mysql(spath, mysql_cfg)
                return 0
            except FileNotFoundError as fe:
                print(f"[migrate] {fe}")
                return 2
        target = mysql_cfg if use_mysql else Path(args.db).resolve()
        srv = create_backend_server(
            args.host,
            args.port,
            target,
            api_token=args.api_token,
            webhook_token=args.webhook_token,
            verbose=args.verbose,
        )
    except RuntimeError as exc:
        # Friendly error for missing mysql-connector-python package:
        print("=" * 76)
        print("MYSQL DRIVER MISSING")
        print(str(exc))
        print("=" * 76)
        return 2
    except Exception as exc:
        msg = str(exc)
        if mysql_cfg.password:
            msg = msg.replace(mysql_cfg.password, "****")
        mysql_task = use_mysql or args.check_mysql or (args.migrate_from_sqlite is not None)
        print("=" * 76)
        print("MYSQL CONNECTION ERROR" if mysql_task else "DATABASE STARTUP ERROR")
        print("  " + msg)
        if "using password: NO" in msg:
            print("\n>>> REASON: MySQL received an EMPTY password. SAMVAAD_MYSQL_PASSWORD is not set")
            print(">>> in this PowerShell window (or in .env). '$env:' settings reset in new windows!")
        elif "Access denied" in msg or "1045" in msg:
            print("\n>>> REASON: Password was sent, but MySQL rejected it (wrong password or wrong user).")
        if mysql_task:
            print("\nQuick fix (run in THIS PowerShell window):")
            print('  $env:SAMVAAD_MYSQL_PASSWORD = "YourRealMySQLRootPassword"')
            print("  python run_samvaad_backend.py --check-mysql")
            print("\n(Or save it once in .env so new PowerShell windows also work:)")
            print("  notepad .env    -> put this 1 line inside and save: SAMVAAD_MYSQL_PASSWORD=YourRealPassword")
            print("  .env is already in .gitignore so Git will never upload it.")
        print("=" * 76)
        return 1

    actual_port = srv.server_address[1]
    print("=" * 78)
    print("  Samvaad Voice Agent - Backend & Section Officer Dashboard")
    print("  (Prototype/demo records only - NOT official KSEB WSS portal)")
    print("=" * 78)
    print(f"  Listening on        : http://{args.host}:{actual_port}  (accepts any Host header)")
    print(f"  Officer Dashboard   : http://localhost:{actual_port}/  (or /officer)")
    print("  Demo logins         : sec1..sec6 pass 'kseb123' (own office) | admin pass 'admin123' (all offices + consumers)")
    print(f"  Raw API tester page : http://localhost:{actual_port}/tester")
    print(f"  1) Webhook URL path : POST /webhook/call-logs     (Auth: {'token required' if args.webhook_token else 'None - just paste URL'})")
    print(f"  2) Register tool    : POST /complaints            (Auth: {'Bearer token' if args.api_token else 'None'}) -> {{complaint_id, status}}")
    print("  3) Follow-up tool   : GET/POST /complaints/status (Auth: None) -> found, status, status_label, message_for_caller")
    print("     Optional master  : GET/POST /consumers/lookup (Auth: None) -> consumer name, area, section office")
    print("  4) Maintenance tool: GET|POST /maintenance/lookup (Auth: None) -> upcoming scheduled maintenance for an area/date")
    print("  5) Duplicate check : GET|POST /complaints/duplicate-check (Auth: None) -> call BEFORE POST /complaints for no-consumer-number reports")
    print("     Officer UI/API   : 'Scheduled Maintenance' in dashboard | /api/officer/maintenance (Bearer login, own section only)")
    if is_mysql(target):
        print(f"  MySQL DB            : mysql://{target.user}@{target.host}:{target.port}/{target.database} (utf8mb4, password hidden)")
    else:
        print(f"  SQLite DB file      : {target}")
    print(f"  Health & JSON URLs  : GET /health  |  GET /complaints  |  GET /call-logs")
    print("-" * 78)
    print("  Samvaad cloud needs PUBLIC HTTPS URLs (not http:// and not localhost).")
    print("  - On Windows PC:    run a tunnel in another PowerShell window, e.g.:")
    print(f"        .\\cloudflared.exe tunnel --url http://localhost:{actual_port}")
    print("=" * 78, flush=True)

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Samvaad backend...")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
