"""Standalone backend + SQLite DB for the Samvaad KSEB voice agent.

Purpose-built for Samvaad's two integration points:
1. Post-call webhook (`POST /webhook/call-logs`) — saves call logs delivered after every call.
2. In-call API tool (`POST /complaints`) — stores a caller's complaint during the call and
   returns a small JSON `{ "complaint_id": "KSEB-...", "status": "registered" }` that the
   Samvaad agent can read aloud to the caller.

Pure Python standard library (sqlite3 + http.server) — no pip packages required.
Completely separate from the older `kseb_platform` prototype and never touches `data/voice2kseb.db`.
"""

__version__ = "1.0.0"
