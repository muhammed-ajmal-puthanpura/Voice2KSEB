"""HTTP server for the standalone Samvaad backend (Python stdlib ThreadingHTTPServer).

Designed for Samvaad's cloud servers calling over public HTTPS:
- Binds 0.0.0.0, accepts any Host header (works behind Arena preview proxy, ngrok, Cloudflare).
- No Host allowlist, no origin rejection, permissive CORS headers on JSON responses.
- Full body drain on every request + cached body bytes so HTTP/1.1 keep-alive never desyncs.
- Always returns compact JSON (never HTML tracebacks) on API routes.
"""

from __future__ import annotations

import csv
import hmac
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import consumers_db, duplicate_db, maintenance_db, officer_db
from .dashboard import DASHBOARD_HTML
from .db_backend import MySQLConfig, is_mysql, open_db_conn
from .officer_dashboard import OFFICER_DASHBOARD_HTML
from .db import (
    get_complaint,
    init_db,
    insert_call_log,
    insert_complaint,
    list_call_logs,
    list_complaints,
    summary_snapshot,
    validate_complaint_payload,
)

WEBHOOK_PATHS = {
    "/webhook/call-logs",
    "/api/webhook/call-logs",
    "/webhooks/call-logs",
    "/webhook/samvaad",
    "/api/webhooks/sarvam",
    "/webhook",
    "/webhooks",
}

SECTION_VERIFY_PATHS = {
    "/sections/verify",
    "/api/sections/verify",
    "/section/verify",
    "/api/section/verify",
}

COMPLAINT_POST_PATHS = {
    "/complaints",
    "/api/complaints",
    "/complaints/register",
    "/api/register-complaint",
}

MAX_BODY_BYTES = 20 * 1024 * 1024  # 20 MB ceiling (protects memory from runaway bodies)



def _safe_print(text: str) -> None:
    """Print safely on Windows cp1252 consoles when logs contain Malayalam UTF-8."""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        enc = (sys.stdout.encoding or "ascii")
        print(text.encode(enc, errors="backslashreplace").decode(enc, errors="replace"), flush=True)

class SamvaadBackendHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        db_path: Any,
        api_token: str = "",
        webhook_token: str = "",
        verbose: bool = False,
    ):
        # db_path is either a Path/str (SQLite file) or a MySQLConfig instance (MySQL server).
        self.db_path: Any = db_path if is_mysql(db_path) else Path(db_path)
        self.db_backend = "mysql" if is_mysql(db_path) else "sqlite"
        self.api_token = (api_token or "").strip()
        self.webhook_token = (webhook_token or "").strip()
        self.verbose = bool(verbose)
        init_db(self.db_path)
        super().__init__(server_address, SamvaadBackendHandler)


class SamvaadBackendHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Voice2KSEB-SamvaadBackend/1.0"

    # Reset per-request caches on every keep-alive cycle.
    def handle_one_request(self) -> None:
        self._body_bytes: bytes | None = None
        try:
            super().handle_one_request()
        finally:
            self._body_bytes = None

    # ---------------- Low-level HTTP helpers ----------------
    def _read_chunked(self) -> bytes:
        chunks: list[bytes] = []
        total = 0
        while True:
            line = self.rfile.readline(65537)
            if not line:
                break
            size_str = line.split(b";", 1)[0].strip()
            try:
                size = int(size_str, 16)
            except ValueError:
                self.close_connection = True
                break
            if size == 0:
                # Consume trailing headers until blank line:
                while True:
                    trailer = self.rfile.readline(65537)
                    if trailer in (b"\r\n", b"\n", b""):
                        break
                break
            total += size
            if total > MAX_BODY_BYTES:
                self.close_connection = True
                raise ValueError("Request body too large.")
            data = self.rfile.read(size)
            chunks.append(data)
            self.rfile.read(2)  # trailing \r\n
        return b"".join(chunks)

    def _read_body(self) -> bytes:
        if self._body_bytes is not None:
            return self._body_bytes
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            raw = self._read_chunked()
        else:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = 0
            if length < 0:
                length = 0
            if length > MAX_BODY_BYTES:
                self.close_connection = True
                raise ValueError("Request body too large.")
            raw = self.rfile.read(length) if length else b""
        self._body_bytes = raw
        return raw

    def _cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key")
        self.send_header("Access-Control-Max-Age", "86400")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_empty_204(self) -> None:
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._cors_headers()
        self.end_headers()

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_OPTIONS(self) -> None:
        try:
            self._read_body()
        except Exception:
            self.close_connection = True
        self._send_empty_204()

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    # ---------------- Auth helpers ----------------
    def _bearer_token(self) -> str:
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _provided_token(self, query: dict[str, list[str]]) -> str:
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        api_key_hdr = (self.headers.get("X-API-Key") or "").strip()
        if api_key_hdr:
            return api_key_hdr
        return (query.get("token") or [""])[0].strip()

    def _check_token(self, expected: str, query: dict[str, list[str]]) -> bool:
        if not expected:
            return True
        got = self._provided_token(query)
        return bool(got) and hmac.compare_digest(got, expected)

    # ---------------- Dispatch ----------------
    def _dispatch(self, method: str) -> None:
        # ALWAYS drain request body first so keep-alive connections stay clean on every path (200, 400, 404, ...).
        try:
            raw_body = self._read_body()
        except Exception:
            self._send_json(413, {"ok": False, "complaint_id": None, "status": "too_large", "message": "Request body too large."})
            return

        parsed = urlparse(self.path)
        path = unquote(parsed.path).rstrip("/") or "/"
        query = parse_qs(parsed.query)

        try:
            # 0) Section Officer Portal API routes (/api/officer/...)
            if path.startswith("/api/officer/"):
                self._handle_officer_api(method, path, query, raw_body)
                return

            # 1) Post-call webhook (open by default — Samvaad needs ONLY the HTTPS URL!)
            if path in WEBHOOK_PATHS:
                if method in ("GET", "HEAD"):
                    self._send_json(200, {
                        "ok": True,
                        "service": "Samvaad call-log webhook",
                        "method_for_samvaad": "POST",
                        "status": "ready",
                    })
                    return
                if method in ("POST", "PUT"):
                    srv = self.server  # type: ignore[assignment]
                    if not self._check_token(srv.webhook_token, query):
                        self._send_json(401, {"ok": False, "received": False, "status": "unauthorized", "error": "Invalid webhook token."})
                        return
                    try:
                        payload = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "null")
                    except Exception:
                        self._send_json(400, {"ok": False, "received": False, "status": "invalid_json", "error": "Webhook body must be valid JSON."})
                        return
                    if payload is None:
                        self._send_json(400, {"ok": False, "received": False, "status": "invalid_json", "error": "Webhook body must not be empty/null."})
                        return
                    log_id, duplicate = insert_call_log(srv.db_path, payload)
                    _safe_print(f"[samvaad-webhook] saved call log #{log_id} (duplicate={duplicate})")
                    if srv.verbose:
                        _safe_print(json.dumps(payload, ensure_ascii=False, indent=2)[:6000])
                    self._send_json(200, {"ok": True, "received": True, "saved": not duplicate, "duplicate": duplicate, "log_id": log_id})
                    return

            # 2) API tool during call: register a complaint -> small JSON {complaint_id, status}
            if method == "POST" and path in COMPLAINT_POST_PATHS:
                srv = self.server  # type: ignore[assignment]
                if not self._check_token(srv.api_token, query):
                    self._send_json(401, {"complaint_id": None, "status": "unauthorized", "message": "Valid Bearer token or API key required."})
                    return

                ctype = (self.headers.get("Content-Type") or "").lower()
                payload: Any = None
                if "application/x-www-form-urlencoded" in ctype and raw_body:
                    payload = {k: v[-1] for k, v in parse_qs(raw_body.decode("utf-8", errors="replace")).items()}
                else:
                    try:
                        payload = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "null")
                    except Exception:
                        payload = None
                    if isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], dict):
                        # Handle tools that wrap single payload in an array:
                        payload = payload[0]

                if not isinstance(payload, dict):
                    self._send_json(400, {
                        "complaint_id": None,
                        "status": "incomplete",
                        "missing_fields": ["complaint_category", "description"],
                        "message": "Send a JSON object with complaint_category or description.",
                    })
                    return

                missing = validate_complaint_payload(payload)
                if missing:
                    self._send_json(400, {
                        "complaint_id": None,
                        "status": "incomplete",
                        "missing_fields": missing,
                        "message": "Send at least complaint_category or description.",
                    })
                    return

                out = insert_complaint(srv.db_path, payload)
                cat_log = payload.get("complaint_category") or payload.get("category") or ""
                _safe_print(f"[complaint-tool] registered {out['complaint_id']} category={cat_log}")
                if srv.verbose:
                    _safe_print(json.dumps(payload, ensure_ascii=False, indent=2)[:6000])
                # Exact clean response Samvaad's voice agent reads back:
                self._send_json(200, out)
                return

            # 2b) Follow-up call tool: status lookup by ref_number/complaint_id OR consumer_number.
            # Auth None (open by default). Always HTTP 200 with found=true/false and speakable message_for_caller.
            if path in ("/complaints/status", "/api/complaints/status") and method in ("GET", "HEAD", "POST"):
                srv = self.server  # type: ignore[assignment]
                data: dict[str, Any] = {}
                if method in ("GET", "HEAD"):
                    for key in ("ref_number", "complaint_id", "ref", "consumer_number"):
                        vals = query.get(key)
                        if vals:
                            data[key] = vals[0]
                else:
                    ctype_s = (self.headers.get("Content-Type") or "").lower()
                    if "application/x-www-form-urlencoded" in ctype_s and raw_body:
                        data = {k: v[-1] for k, v in parse_qs(raw_body.decode("utf-8", errors="replace")).items() if v}
                    elif raw_body:
                        try:
                            obj_s = json.loads(raw_body.decode("utf-8-sig", errors="replace"))
                            if isinstance(obj_s, dict):
                                data = obj_s
                        except Exception:
                            data = {}
                    # Also allow query params alongside POST body
                    for key in ("ref_number", "complaint_id", "ref", "consumer_number"):
                        if key not in data and query.get(key):
                            data[key] = query[key][0]
                out_status = consumers_db.lookup_status_for_caller(srv.db_path, data)
                self._send_json(200, out_status)
                return

            # 2c) Public consumer master validation lookup (read-only, Auth None always) — Samvaad can verify
            # a caller by full consumer_number, last 5 digits (last5, or short consumer_number), or phone number.
            # Returns consumer_name, phone (plus phone_number), area and section_office_* fields when 1 match.
            if path in ("/consumers/lookup", "/api/consumers/lookup") and method in ("GET", "HEAD", "POST"):
                srv = self.server  # type: ignore[assignment]
                allowed_lk = (
                    "consumer_number", "consumerNumber", "consumer_no",
                    "last5", "last_five", "last_5", "consumer_last5", "last5digits",
                    "phone", "phone_number", "contact_number", "contact_no", "mobile_number", "mobile",
                    "area", "location", "place", "locality",
                )
                lk_data: dict[str, Any] = {}
                for k in allowed_lk:
                    vals = query.get(k) or []
                    if vals and vals[0] is not None and str(vals[0]).strip() != "":
                        lk_data[k] = vals[0]
                if method == "POST" and raw_body:
                    try:
                        obj_c = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "{}")
                        if isinstance(obj_c, dict):
                            for k in allowed_lk:
                                if k in obj_c and obj_c[k] is not None and str(obj_c[k]).strip() != "":
                                    lk_data[k] = obj_c[k]
                    except Exception:
                        pass
                self._send_json(200, consumers_db.public_lookup_consumer(srv.db_path, lk_data))
                return

            # 2d) Public scheduled-maintenance read (Auth None) — the Voice Agent can tell callers
            # about upcoming/planned maintenance for an area/section/date. Read-only; cancelled
            # records are hidden unless status=cancelled is explicitly requested.
            if path in ("/maintenance", "/api/maintenance", "/scheduled-maintenance", "/api/scheduled-maintenance",
                        "/maintenance/lookup", "/api/maintenance/lookup",
                        "/scheduled-maintenance/lookup", "/api/scheduled-maintenance/lookup") and method in ("GET", "HEAD", "POST"):
                srv = self.server  # type: ignore[assignment]
                allowed_mt = (
                    "id", "maintenance_id", "title", "q", "search",
                    "affected_area", "area", "location", "locality", "place",
                    "section_id", "section_office_id", "office_id", "section", "office",
                    "status", "date", "day", "from", "start_from", "from_time", "to", "start_to", "to_time", "limit",
                )
                mt_data: dict[str, Any] = {}
                for k in allowed_mt:
                    vals = query.get(k) or []
                    if vals and vals[0] is not None and str(vals[0]).strip() != "":
                        mt_data[k] = vals[0]
                if method == "POST" and raw_body:
                    try:
                        obj_m = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "{}")
                        if isinstance(obj_m, dict):
                            for k in allowed_mt:
                                if k in obj_m and obj_m[k] is not None and str(obj_m[k]).strip() != "":
                                    mt_data[k] = obj_m[k]
                    except Exception:
                        pass
                if path.endswith("/lookup"):
                    self._send_json(200, maintenance_db.public_lookup_maintenance(srv.db_path, mt_data))
                else:
                    self._send_json(200, maintenance_db.public_list_maintenance(srv.db_path, mt_data))
                return

            # 2e) Smart duplicate check for the Voice Agent (Auth None) — call BEFORE
            # POST /complaints for reports without a consumer number. Reads the LATEST
            # status fresh from DB and compares registration time (configurable window,
            # default 6h via SAMVAAD_DUPLICATE_WINDOW_HOURS) + status:
            #   A within window + active  -> is_duplicate, give existing ref, do not register
            #   B within window + resolved-> ask caller to confirm a NEW outage, then register
            #   C older + active          -> still attended; POST flags it for follow-up
            #   D older + resolved        -> proceed as a new complaint
            if path in ("/complaints/duplicate-check", "/api/complaints/duplicate-check", "/duplicate-check", "/api/duplicate-check") and method in ("GET", "HEAD", "POST"):
                srv = self.server  # type: ignore[assignment]
                allowed_dup = (
                    "location", "area", "affected_area", "place", "locality", "address", "ward", "landmark", "nearby_landmark", "landmark_extra_hint", "nearby",
                    "complaint_category", "category", "complaintCategory", "subcategory", "description", "complaint_description", "complaint_details", "complaintDetails",
                    "consumer_number", "consumerNumber", "consumer_no",
                    "confirm_new_issue", "caller_confirmed_new_issue", "confirmed_new_issue", "force_register", "force_new_complaint",
                    "flag_followup",
                )
                dup_data: dict[str, Any] = {}
                for k in allowed_dup:
                    vals = query.get(k) or []
                    if vals and vals[0] is not None and str(vals[0]).strip() != "":
                        dup_data[k] = vals[0]
                if method == "POST" and raw_body:
                    try:
                        obj_d = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "{}")
                        if isinstance(obj_d, dict):
                            for k in allowed_dup:
                                if k in obj_d and obj_d[k] is not None and str(obj_d[k]).strip() != "":
                                    dup_data[k] = obj_d[k]
                    except Exception:
                        pass
                _allow_dup_flag = (method == "POST" and duplicate_db.truthy(dup_data.get("flag_followup", True) if "flag_followup" in dup_data else True))
                self._send_json(200, duplicate_db.check_duplicate(srv.db_path, dup_data, allow_flag=_allow_dup_flag))
                return

            # 2f) Section office verify for the Voice Agent (Auth None) — fuzzy-match the
            # caller-spoken section name against the `section_offices` table.
            # Response keys are exactly what the agent reads:
            # {"found", "section_office_short_name", "match_type", "message_for_caller"}.
            if path in SECTION_VERIFY_PATHS and method in ("GET", "HEAD", "POST"):
                srv = self.server  # type: ignore[assignment]
                allowed_sv = (
                    "section_name", "sectionName", "section_office_short_name", "section_office_name",
                    "section_office", "sectionOffice", "section", "office", "name",
                    "area", "location", "locality", "place",
                )
                sv_data: dict[str, Any] = {}
                for k in allowed_sv:
                    vals = query.get(k) or []
                    if vals and vals[0] is not None and str(vals[0]).strip() != "":
                        sv_data[k] = vals[0]
                if method == "POST" and raw_body:
                    ctype_sv = (self.headers.get("Content-Type") or "").lower()
                    if "application/x-www-form-urlencoded" in ctype_sv:
                        for k, v in parse_qs(raw_body.decode("utf-8", errors="replace")).items():
                            if k in allowed_sv and v and str(v[-1]).strip() != "":
                                sv_data[k] = v[-1]
                    else:
                        try:
                            obj_sv = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "{}")
                            if isinstance(obj_sv, dict):
                                for k in allowed_sv:
                                    if k in obj_sv and obj_sv[k] is not None and str(obj_sv[k]).strip() != "":
                                        sv_data[k] = obj_sv[k]
                        except Exception:
                            pass
                _sv_name = ""
                for _k in ("section_name", "sectionName", "section_office_short_name", "section_office_name", "section_office", "sectionOffice", "section", "office", "name"):
                    if sv_data.get(_k) is not None and str(sv_data[_k]).strip() != "":
                        _sv_name = sv_data[_k]
                        break
                _sv_area = ""
                for _k in ("area", "location", "locality", "place"):
                    if sv_data.get(_k) is not None and str(sv_data[_k]).strip() != "":
                        _sv_area = sv_data[_k]
                        break
                self._send_json(200, officer_db.verify_section_office(srv.db_path, _sv_name, _sv_area))
                return

            # 3) Read/list/lookup endpoints
            if method in ("GET", "HEAD"):
                srv = self.server  # type: ignore[assignment]
                db = srv.db_path

                if path in ("/health", "/api/health"):
                    snap = summary_snapshot(db, limit=1)
                    c_consumers = 0
                    try:
                        with open_db_conn(db) as conn_c:
                            c_consumers = int(conn_c.execute("SELECT COUNT(*) FROM consumers").fetchone()[0])
                    except Exception:
                        c_consumers = 0
                    c_maintenance = 0
                    try:
                        with open_db_conn(db) as conn_m:
                            c_maintenance = int(conn_m.execute("SELECT COUNT(*) FROM scheduled_maintenance").fetchone()[0])
                    except Exception:
                        c_maintenance = 0
                    self._send_json(200, {
                        "ok": True,
                        "status": "ok",
                        "service": "Voice2KSEB Samvaad Backend",
                        "db_backend": getattr(srv, "db_backend", "sqlite"),
                        "database": (db.database if is_mysql(db) else str(getattr(db, "name", db))),
                        "consumers_count": c_consumers,
                        "scheduled_maintenance_count": c_maintenance,
                        "complaints_count": snap["complaints_count"],
                        "call_logs_count": snap["call_logs_count"],
                        "complaint_auth": ("none" if not srv.api_token else "bearer_or_api_key"),
                        "is_official_kseb_website": False,
                    })
                    return

                if path in ("/api/summary", "/summary"):
                    lim = int((query.get("limit") or ["50"])[0] or 50)
                    out_s = summary_snapshot(db, limit=lim)
                    out_s["api_auth_required"] = bool(srv.api_token)
                    self._send_json(200, out_s)
                    return

                if path in ("/complaints", "/api/complaints"):
                    if (query.get("complaint_id") or [""])[0].strip():
                        cid = query["complaint_id"][0].strip()
                        found = get_complaint(db, cid)
                        if found is None:
                            self._send_json(404, {"complaint_id": cid, "status": "not_found"})
                        else:
                            self._send_json(200, found)
                        return
                    lim = int((query.get("limit") or ["50"])[0] or 50)
                    items = list_complaints(
                        db,
                        limit=lim,
                        phone=(query.get("phone") or query.get("contact_number") or [""])[0],
                        consumer_number=(query.get("consumer_number") or [""])[0],
                    )
                    self._send_json(200, {"ok": True, "count": len(items), "complaints": items})
                    return

                if path in ("/complaints/lookup", "/api/complaints/lookup", "/status", "/api/status"):
                    cid = (query.get("complaint_id") or query.get("ref") or [""])[0].strip()
                    found = get_complaint(db, cid) if cid else None
                    if found is None:
                        self._send_json(404, {"complaint_id": cid, "status": "not_found"})
                    else:
                        self._send_json(200, found)
                    return

                if path.startswith("/complaints/") or path.startswith("/api/complaints/"):
                    cid = path.rsplit("/", 1)[-1].strip()
                    found = get_complaint(db, cid)
                    if found is None:
                        self._send_json(404, {"complaint_id": cid, "status": "not_found"})
                    else:
                        self._send_json(200, found)
                    return

                if path in ("/call-logs", "/api/call-logs"):
                    lim = int((query.get("limit") or ["50"])[0] or 50)
                    logs = list_call_logs(db, limit=lim)
                    self._send_json(200, {"ok": True, "count": len(logs), "call_logs": logs})
                    return

                if path in ("/", "/officer", "/index.html"):
                    self._send_html(OFFICER_DASHBOARD_HTML)
                    return

                if path in ("/tester", "/tester-dashboard", "/dashboard"):
                    self._send_html(DASHBOARD_HTML)
                    return

                if path == "/favicon.ico":
                    self._send_empty_204()
                    return

            self._send_json(404, {
                "ok": False,
                "status": "not_found",
                "message": f"No route for {method} {path}.",
                "available": [
                    "POST /complaints",
                    "POST /webhook/call-logs",
                    "GET|POST /complaints/status",
                    "GET|POST /consumers/lookup",
                    "GET|POST /maintenance/lookup",
                    "GET|POST /complaints/duplicate-check",
                    "GET /complaints/<complaint_id>",
                    "GET /health",
                    "GET /",
                ],
            })
        except Exception:
            import traceback
            traceback.print_exc()
            self.close_connection = True
            try:
                self._send_json(500, {"complaint_id": None, "status": "error", "message": "Server error while saving."})
            except Exception:
                pass



    # ---------------- Section Officer API Handler ----------------
    def _handle_officer_api(self, method: str, path: str, query: dict[str, list[str]], raw_body: bytes) -> None:
        db = self.server.db_path  # type: ignore[attr-defined]

        def _json_dict() -> dict[str, Any] | None:
            try:
                obj = json.loads(raw_body.decode("utf-8-sig", errors="replace") or "{}")
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None

        # Public login route:
        if method == "POST" and path == "/api/officer/login":
            b = _json_dict()
            if b is None:
                self._send_json(400, {"ok": False, "error": "Invalid JSON body."})
                return
            res = officer_db.login(db, str(b.get("username") or ""), str(b.get("password") or ""))
            if res is None:
                self._send_json(401, {"ok": False, "error": "Invalid username or password."})
                return
            self._send_json(200, {"ok": True, "token": res["token"], "user": res["user"], "offices": officer_db.list_offices(db)})
            return

        # Everything else under /api/officer requires a valid bearer session token:
        tok = self._bearer_token()
        user = officer_db.user_for_token(db, tok)
        if user is None:
            self._send_json(401, {"ok": False, "error": "Please sign in to continue.", "code": "AUTH_REQUIRED"})
            return

        if method == "POST" and path == "/api/officer/logout":
            officer_db.logout(db, tok)
            self._send_json(200, {"ok": True})
            return

        if method in ("GET", "HEAD") and path == "/api/officer/me":
            self._send_json(200, {"ok": True, "user": user, "offices": officer_db.list_offices(db)})
            return

        if method in ("GET", "HEAD") and path == "/api/officer/dashboard":
            office_raw = (query.get("office_id") or [""])[0]
            office_id = None
            if office_raw.strip():
                try:
                    office_id = int(office_raw)
                except ValueError:
                    office_id = None
            lim_raw = (query.get("limit") or ["200"])[0]
            try:
                lim = int(lim_raw)
            except ValueError:
                lim = 200
            out = officer_db.list_for_officer(
                db,
                user,
                scope=(query.get("scope") or ["office"])[0],
                status=(query.get("status") or [""])[0],
                q=(query.get("q") or [""])[0],
                category=(query.get("category") or [""])[0],
                office_id=office_id,
                limit=lim,
            )
            out["offices"] = officer_db.list_offices(db)
            self._send_json(200, out)
            return

        if method == "POST" and path == "/api/officer/demo-sample":
            import random
            import secrets
            import time
            # Section officers get a sample in THEIR OWN office so they see it immediately;
            # Supervising Officer gets a random one across the 6 demo offices:
            if user["role"] == "section_officer" and user["section_office_id"] is not None:
                oid = int(user["section_office_id"])
            else:
                req_off = 0
                try:
                    body_opt = json.loads(raw_body.decode("utf-8") or "{}") if raw_body else {}
                    if isinstance(body_opt, dict):
                        req_off = int(body_opt.get("office_id") or 0)
                except Exception:
                    req_off = 0
                oid = req_off if req_off in officer_db.SAMPLE_COMPLAINT_PROFILES else random.choice(sorted(officer_db.SAMPLE_COMPLAINT_PROFILES.keys()))
            prof = random.choice(officer_db.SAMPLE_COMPLAINT_PROFILES[oid])
            suffix = secrets.token_hex(4)
            call_id = f"samvaad_call_{int(time.time())}_{suffix}"
            phone = "98" + "".join(str(secrets.randbelow(10)) for _ in range(8))
            insert_call_log(db, {
                "call_id": call_id,
                "interaction_id": "int_" + suffix,
                "caller_phone": "+91" + phone,
                "duration_seconds": 65,
                "status": "COMPLETED",
                "ai_summary": f"Caller reported {prof['category']} at {prof['location']}.",
                "transcript": [
                    {"speaker": "agent", "text": "നമസ്കാരം, കെ എസ് ഇ ബി സഹായ കേന്ദ്രത്തിലേക്ക് വിളിച്ചതിന് നന്ദി. എന്ത് പ്രശ്നമാണ്?"},
                    {"speaker": "user", "text": prof["desc"]},
                    {"speaker": "user", "text": f"ഞങ്ങളുടെ പ്രദേശം {prof['location']} ആണ്."},
                    {"speaker": "agent", "text": "നിങ്ങളുടെ പരാതി രേഖപ്പെടുത്തി. റഫറൻസ് നമ്പർ ഞാൻ പറഞ്ഞുതരാം."},
                ],
            })
            payload: dict[str, Any] = {
                "complaint_category": prof["category"],
                "description": prof["desc"],
                "contact_number": phone,
                "caller_name": prof["caller"],
                "location": prof["location"],
                "call_id": call_id,
            }
            if prof["has_cn"]:
                # Use an actual demo consumer of this office so demo button also exercises consumer routing:
                try:
                    payload["consumer_number"] = consumers_db.sample_consumer_for_office(db, oid)
                except Exception:
                    payload["consumer_number"] = consumers_db.demo_consumer_number(oid, 1)
            out_c = insert_complaint(db, payload)
            cid = out_c["complaint_id"]
            # Pin demo sample to target office deterministically (real /complaints uses consumer mapping then location fallback):
            with open_db_conn(db) as _sc:
                _sc.execute("UPDATE complaints SET section_office_id=? WHERE complaint_id=?", (oid, cid))
            c_row = officer_db.get_for_officer(db, user, cid)
            office_name = c_row[1].get("complaint", {}).get("section_office_name") if c_row[0] == 200 else None
            # Safety: if section officer could not see returned row for any reason (e.g. non-office auto-match), still return id
            self._send_json(200, {"ok": True, "complaint_id": cid, "status": out_c["status"], "office_name": office_name})
            return

        if path == "/api/officer/route-unassigned" and method == "POST":
            if user.get("role") != "super_admin":
                self._send_json(403, {"ok": False, "error": "Only the Supervising Officer (admin) can auto-route the Unassigned Pool."})
                return
            actor = f"{user.get('full_name') or 'Admin'} ({user.get('username') or 'admin'})"
            out_ru = consumers_db.route_unassigned_complaints(db, actor)
            self._send_json(200, out_ru)
            return

        # Consumer master management:
        #   - Supervising Officer (admin) sees all offices' consumers and can add/update/delete/import CSV.
        #   - Section Officers (sec1..sec6) can VIEW (read-only) consumers of their OWN section office
        #     (server-enforced office scope, so section_office_id query param cannot override it).
        if path == "/api/officer/consumers":
            if method in ("GET", "HEAD"):
                out_con = consumers_db.list_for_officer(
                    db,
                    user,
                    office_id=(query.get("office_id") or [""])[0],
                    q=(query.get("q") or [""])[0],
                    limit=int((query.get("limit") or ["1000"])[0] or 1000),
                )
                self._send_json(200, out_con)
                return
            if method == "POST":
                b_con = _json_dict()
                if b_con is None:
                    self._send_json(400, {"ok": False, "error": "Request body must be a JSON object."})
                    return
                code, out_sc = consumers_db.save_consumer(db, user, b_con)
                self._send_json(code, out_sc)
                return

        if path == "/api/officer/consumers/import" and method == "POST":
            b_imp = _json_dict()
            if b_imp is None:
                self._send_json(400, {"ok": False, "error": "Request body must be a JSON object with csv or rows."})
                return
            rows_imp: list[dict[str, Any]] = []
            csv_text = b_imp.get("csv")
            if isinstance(csv_text, str) and csv_text.strip():
                try:
                    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
                    for raw_row in reader:
                        rows_imp.append({(k or "").strip().lower().replace(" ", "_"): (v or "").strip() for k, v in raw_row.items() if k is not None})
                except Exception:
                    self._send_json(400, {"ok": False, "error": "Could not parse CSV text. Use header consumer_number,consumer_name,section_office_id,area"})
                    return
            elif isinstance(b_imp.get("rows"), list):
                rows_imp = b_imp["rows"]
            else:
                self._send_json(400, {"ok": False, "error": "Send either csv (CSV text with header) or rows (array of consumer objects)."})
                return
            code, out_imp = consumers_db.import_consumers(db, user, rows_imp)
            self._send_json(code, out_imp)
            return

        if path == "/api/officer/consumers/delete" and method == "POST":
            b_del = _json_dict() or {}
            code, out_del = consumers_db.delete_consumer(db, user, b_del.get("consumer_number") or b_del.get("cn") or "")
            self._send_json(code, out_del)
            return

        # Scheduled Maintenance management (auth required):
        #   - Section Officers create/view/edit/cancel ONLY their own section's records
        #     (enforced in maintenance_db SQL; query/body section params cannot widen scope).
        #   - Supervising Officer (admin) manages all sections (section_id filter optional).
        if path == "/api/officer/maintenance":
            if method in ("GET", "HEAD"):
                mt_section = (query.get("section_id") or query.get("section_office_id") or query.get("office_id") or [""])[0]
                try:
                    mt_limit = int((query.get("limit") or ["200"])[0] or 200)
                except ValueError:
                    mt_limit = 200
                code_mt, out_mt = maintenance_db.list_for_officer(
                    db, user,
                    section_raw=mt_section,
                    status=(query.get("status") or [""])[0],
                    q=(query.get("q") or [""])[0],
                    area=(query.get("area") or query.get("affected_area") or [""])[0],
                    date_day=(query.get("date") or [""])[0],
                    start_from=(query.get("from") or [""])[0],
                    start_to=(query.get("to") or [""])[0],
                    limit=mt_limit,
                )
                self._send_json(code_mt, out_mt)
                return
            if method == "POST":
                b_mt = _json_dict()
                if b_mt is None:
                    self._send_json(400, {"ok": False, "error": "Request body must be a JSON object."})
                    return
                code_mt, out_mt = maintenance_db.create_maintenance(db, user, b_mt)
                self._send_json(code_mt, out_mt)
                return

        if path.startswith("/api/officer/maintenance/"):
            mt_rest = path[len("/api/officer/maintenance/"):]
            mt_id = mt_rest.split("/", 1)[0]
            mt_action = mt_rest.split("/", 1)[1] if "/" in mt_rest else ""
            if method in ("GET", "HEAD") and not mt_action:
                code_mt, out_mt = maintenance_db.get_maintenance(db, user, mt_id)
                self._send_json(code_mt, out_mt)
                return
            if method in ("POST", "PUT") and mt_action in ("update", ""):
                b_mt = _json_dict()
                if b_mt is None:
                    self._send_json(400, {"ok": False, "error": "Request body must be a JSON object."})
                    return
                code_mt, out_mt = maintenance_db.update_maintenance(db, user, mt_id, b_mt)
                self._send_json(code_mt, out_mt)
                return
            if method in ("POST", "PUT") and mt_action == "cancel":
                b_mt = _json_dict() or {}
                code_mt, out_mt = maintenance_db.cancel_maintenance(db, user, mt_id)
                self._send_json(code_mt, out_mt)
                return
            if method == "DELETE" and not mt_action:
                # Cancelling (status=cancelled), not hard-deleting, keeps the audit trail:
                code_mt, out_mt = maintenance_db.cancel_maintenance(db, user, mt_id)
                self._send_json(code_mt, out_mt)
                return

        if path.startswith("/api/officer/complaints/"):
            rest = path[len("/api/officer/complaints/"):]
            if method in ("GET", "HEAD") and rest and not rest.endswith("/update"):
                code, out_c = officer_db.get_for_officer(db, user, rest)
                self._send_json(code, out_c)
                return
            if method == "POST" and rest.endswith("/update"):
                cid = rest[:-len("/update")]
                b = _json_dict()
                if b is None:
                    self._send_json(400, {"ok": False, "error": "Request body must be a JSON object."})
                    return
                code, out_u = officer_db.update_for_officer(db, user, cid, b)
                self._send_json(code, out_u)
                return

        self._send_json(404, {"ok": False, "error": f"No officer route for {method} {path}."})


def create_backend_server(
    host: str,
    port: int,
    db_path: Any,
    *,
    api_token: str = "",
    webhook_token: str = "",
    verbose: bool = False,
) -> SamvaadBackendHTTPServer:
    """Factory used by both `run_samvaad_backend.py` and automated tests.

    Pass `db_path` as a Path/str for SQLite, or a `MySQLConfig` for MySQL 8.x.
    """
    target = db_path if is_mysql(db_path) else Path(db_path)
    return SamvaadBackendHTTPServer(
        (host, int(port)),
        db_path=target,
        api_token=api_token,
        webhook_token=webhook_token,
        verbose=verbose,
    )
