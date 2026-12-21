#!/usr/bin/env python3
"""Standalone launcher for the Voice-to-KSEB Malayalam voice & text platform.

Run on Windows (Command Prompt / PowerShell) or macOS/Linux:
    python run_platform.py
    python run_platform.py --port 8765

Optional flags:
    --host 0.0.0.0         Bind host (default 0.0.0.0 so LAN and preview proxies can connect).
    --port 8765            Port to listen on (or set PORT env variable).
    --db <path.sqlite3>    SQLite database path (default data/kseb_platform.sqlite3).
                           NEVER touches legacy data/voice2kseb.db.
    --mock                 Force Mock AI mode even if SARVAM_API_KEY is set.
    --force-reseed         Re-run Master Mapping seed (default seeds only on first launch so
                           Knowledge Base / Rule edits persist across restarts).

Optional live Sarvam voice (Saaras v4 STT + Bulbul v3 TTS + sarvam-105b LLM):
    pip install -r requirements-sarvam.txt
    set SARVAM_API_KEY=sk-...        (Windows CMD)
    $env:SARVAM_API_KEY="sk-..."     (PowerShell)
  Or put SARVAM_API_KEY=... inside a local `.env` file (never commit `.env`).

Mock mode requires NO third-party Python packages — Python 3.10+ standard library only!
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _configure_console_utf8() -> None:
    for stream_name in ("stdout", "stderr"):
        s = getattr(sys, stream_name, None)
        if s is not None and hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def ensure_database(db_path: Path, force_reseed: bool = False) -> dict:
    """Initialise schema and seed demo data safely without wiping prior runs."""
    from kseb_platform.schema import connect, init_db

    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Safety guard: never open legacy voice2kseb.db
    if db_path.name.lower() in ("voice2kseb.db", "voice2kseb.sqlite"):
        raise SystemExit("Refusing to use legacy data/voice2kseb.db — this platform uses its own database.")

    init_db(db_path)
    needs_seed = force_reseed or not db_path.exists() or db_path.stat().st_size == 0
    if not needs_seed:
        conn = connect(db_path)
        try:
            r = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='complaint_categories'"
            ).fetchone()
            if not r:
                needs_seed = True
            else:
                n = conn.execute("SELECT COUNT(*) FROM complaint_categories").fetchone()[0]
                if int(n or 0) < 19:
                    needs_seed = True
        finally:
            conn.close()

    if needs_seed:
        from kseb_platform.seed import bootstrap_database
        return bootstrap_database(db_path, with_auth=True)

    conn = connect(db_path)
    try:
        from kseb_platform.auth import ensure_demo_users
        ensure_demo_users(conn)
        return {"seeded_now": 0, "preserved_existing_data": True}
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    _configure_console_utf8()
    parser = argparse.ArgumentParser(description="Voice-to-KSEB Standalone Malayalam Platform Launcher")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")), help="Port (default: 8765)")
    parser.add_argument("--db", default=str(ROOT / "data" / "kseb_platform.sqlite3"), help="SQLite database path (standalone)")
    parser.add_argument("--mock", action="store_true", help="Force Mock AI mode (no Sarvam network calls)")
    parser.add_argument("--force-reseed", action="store_true", help="Re-seed Master Mapping data on startup")
    args = parser.parse_args(argv)

    db_path = Path(args.db).resolve()
    legacy = (ROOT / "data" / "voice2kseb.db").resolve()
    if db_path == legacy:
        print("ERROR: Refusing to use legacy data/voice2kseb.db.", file=sys.stderr)
        return 2

    counts = ensure_database(db_path, force_reseed=args.force_reseed)

    from kseb_platform.ai import SarvamGateway
    from kseb_platform.server import create_http_server
    from kseb_platform.auth import DEMO_CREDENTIALS

    gateway = SarvamGateway(force_mode="mock" if args.mock else None)
    server = create_http_server(args.host, args.port, db_path=db_path, ai_gateway=gateway)

    sep = "=" * 72
    print("\n" + sep)
    print("  Voice-to-KSEB — Malayalam Phone-Call Voice Agent (Web UI = Phone Call Simulator, PROTOTYPE)")
    print("  സ്വതന്ത്ര ഡെമോ പ്ലാറ്റ്ഫോം — ഇത് ഔദ്യോഗിക KSEB വെബ്സൈറ്റ് അല്ല!")
    print(sep)
    print(f"  Open in browser : http://localhost:{args.port}")
    print(f"  Bind address    : http://{args.host}:{args.port}")
    print(f"  Database (NEW)  : {db_path}  [separate from legacy data/voice2kseb.db]")
    print(f"  AI Mode         : {gateway.mode.upper()}  (STT: saaras:v4, TTS: bulbul:v3, LLM: sarvam-105b-conversations)")
    if gateway.mode == "mock":
        print("  Mock note       : SARVAM_API_KEY missing -> STT never fakes mic transcripts; TTS returns no fake audio_b64.")
        print("                    Type Malayalam text or use on-screen demo buttons (and optional browser ml-IN mic).")
    print("\n  Demo Login Accounts (RBAC — Prototype only, NOT official KSEB accounts):")
    for d in DEMO_CREDENTIALS:
        print(f"    [{d['role']}]  {d['username']}  /  {d['password']}")
    print("\n  Honesty labels:")
    print("    - Consumers are SYNTHETIC, offices are FICTIONAL, consumer verification is SIMULATED.")
    print("    - VK-... refs are standalone demo references (is_official_kseb_ticket = 0), NOT KSEB WSS tickets.")
    print("    - Prototype cannot place or warm-transfer phone calls. Emergency: 9496010101 / 112 / 1912.")
    print(sep + "\n", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nStopping server (Ctrl+C)…", flush=True)
    finally:
        try:
            server.shutdown()
        except Exception:
            pass
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
