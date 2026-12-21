#!/usr/bin/env python3
"""Run the standalone backend + SQLite DB for the Samvaad KSEB voice agent.

Python 3.10+ standard library ONLY (zero pip install needed!).

Examples:
    python run_samvaad_backend.py
    python run_samvaad_backend.py --port 8090
    python run_samvaad_backend.py --port 8000 --api-token mySecretToken123

Endpoints (both also work with /api/... prefix):
    POST /webhook/call-logs   -> receives post-call JSON logs from Samvaad (HTTPS URL only in Samvaad)
    POST /complaints          -> in-call API tool: saves complaint, returns {"complaint_id":"KSEB-10001","status":"registered"}
    GET  /complaints/<id>     -> lookup complaint (also /complaints/lookup?complaint_id=...)
    GET  /                    -> live HTML dashboard showing stored complaints & call logs
    GET  /health              -> health + counts

Database file (auto-created on startup):
    samvaad_backend/data/samvaad_backend.sqlite3   (override with --db or SAMVAAD_DB_PATH)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from samvaad_backend.server import create_backend_server  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone backend + DB for Samvaad KSEB voice agent")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"), help="Bind address (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8090")), help="Port (default 8090, or PORT env)")
    parser.add_argument(
        "--db",
        default=os.environ.get("SAMVAAD_DB_PATH", str(ROOT_DIR / "samvaad_backend" / "data" / "samvaad_backend.sqlite3")),
        help="SQLite database file path",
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

    db_path = Path(args.db).resolve()
    srv = create_backend_server(
        args.host,
        args.port,
        db_path,
        api_token=args.api_token,
        webhook_token=args.webhook_token,
        verbose=args.verbose,
    )
    actual_port = srv.server_address[1]

    print("=" * 78)
    print("  Samvaad Voice Agent — Standalone Backend & SQLite DB")
    print("  (Prototype/demo data storage only — NOT official KSEB WSS portal)")
    print("=" * 78)
    print(f"  Listening on        : http://{args.host}:{actual_port}  (accepts any Host header)")
    print(f"  Local dashboard     : http://127.0.0.1:{actual_port}/")
    print(f"  1) Webhook URL path : POST /webhook/call-logs   (Auth: {'token in ?token= or header' if args.webhook_token else 'none — just paste URL'})")
    print(f"  2) API tool URL path: POST /complaints          (Auth: {'Bearer token' if args.api_token else 'None'})")
    print(f"  SQLite DB file      : {db_path}")
    print(f"  Optional test URLs  : GET /health  |  GET /complaints  |  GET /call-logs")
    print("-" * 78)
    print("  Samvaad requires PUBLIC HTTPS URLs (not http:// and not localhost).")
    print("  - In Arena preview: use the https://<port>-<sandbox>.e2b.app host for this preview.")
    print("  - On Windows PC:    run a tunnel in another terminal, e.g.:")
    print(f"        ngrok http {actual_port}")
    print(f"      or: cloudflared tunnel --url http://localhost:{actual_port}")
    print("=" * 78, flush=True)

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Samvaad backend…")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
