"""HTTP server & REST API for standalone Voice-to-KSEB platform (Python stdlib only).

- Binds 0.0.0.0 by default so the Arena live preview and LAN/Windows demos both work.
- Uses its own SQLite database (`data/kseb_platform.sqlite3` by default) — never touches
  legacy `data/voice2kseb.db`.
- Authentication: session cookie `vkseb_session` (HttpOnly, SameSite=Lax) OR `Authorization: Bearer <token>`.
  RBAC roles from `auth.py`:
    * Super Admin              -> all offices, KB & rule settings management, users, audit logs
    * Section Office Admin     -> own section_office_id only; status updates forward-only
    * Section Office Staff     -> own section_office_id only; status updates with remarks
- All workflow decisions go through `engine.py` (backend-enforced state machine).
"""

from __future__ import annotations

import json
import mimetypes
import re
import sqlite3
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .ai import SarvamGateway, api_error_kind, friendly_ai_error_ml
from .auth import (
    ROLES,
    AuthError,
    authenticate_user,
    can_access_office,
    create_session as auth_create_session,
    destroy_session,
    log_audit,
    require_auth,
    require_office_access,
    resolve_session,
)
from .complaints import (
    STANDALONE_REG_NOTE,
    ServiceError,
    get_complaint_full,
    update_complaint_status,
)
from .config import (
    DEFAULT_DB_PATH,
    DEFAULT_TTS_VOICE, DEFAULT_TTS_PACE,
    SESSION_COOKIE_NAME,
    STATUSES,
    WEB_DIR,
)
from . import engine
from .schema import connect, transaction
from .verification import SIMULATED_LABEL_ML
from .workflow import ALLOWED_TRANSITIONS, InvalidTransition

MAX_BODY_BYTES = 30 * 1024 * 1024

EDITABLE_RULE_SLOTS = {
    "outage_scope", "wire_condition", "since_when", "neighbours_affected", "frequency_pattern",
    "symptom_details", "location", "landmark", "callback_number", "application_reference",
}

ALLOWED_RULE_UPDATE_COLS = (
    "required_slots_json", "optional_slots_json", "priority_rank", "priority_label", "doc_guidance_json",
)


class PlatformServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address, RequestHandlerClass, *, db_path: str | Path = DEFAULT_DB_PATH, ai_gateway: SarvamGateway | None = None):
        self.db_path = str(db_path)
        self.ai_gateway = ai_gateway or SarvamGateway()
        super().__init__(server_address, RequestHandlerClass)

    def open_db(self) -> sqlite3.Connection:
        return connect(self.db_path)


def make_handler_class():
    class Handler(BaseHTTPRequestHandler):
        server_version = "Voice2KSEBStandalone/1.0"
        protocol_version = "HTTP/1.1"

        # Quiet noisy access log slightly but keep one-line summaries
        def log_message(self, format: str, *args: Any) -> None:
            try:
                print(f"[HTTP] {self.address_string()} - {format % args}", flush=True)
            except Exception:
                pass

        @property
        def app(self) -> PlatformServer:
            return self.server  # type: ignore[return-value]

        # ------------------------- Helpers -------------------------
        def _cors_and_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "same-origin")

        def send_json(self, status: int, payload: Any, extra_headers: list[tuple[str, str]] | None = None) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self._cors_and_security_headers()
            for k, v in (extra_headers or []):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def handle_one_request(self) -> None:
            # BaseHTTPRequestHandler reuses ONE Handler instance across keep-alive requests.
            # Reset per-request body cache BEFORE parsing the next request on this socket.
            self._body_bytes = None
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def _drain_request_body(self) -> bytes:
            """Read the full request body exactly once per HTTP request (keep-alive safe)."""
            cached = getattr(self, "_body_bytes", None)
            if cached is not None:
                return cached
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                self._body_bytes = b""
                return b""
            if length > MAX_BODY_BYTES:
                # Never leave unread oversized bytes on a persistent socket.
                self.close_connection = True
                raise ServiceError("Request body too large.", 413)
            self._body_bytes = self.rfile.read(length)
            return self._body_bytes

        def read_json(self) -> dict:
            raw = self._drain_request_body()
            if not raw:
                return {}
            try:
                val = json.loads(raw.decode("utf-8"))
            except Exception:
                raise ServiceError("Request body must be valid UTF-8 JSON.", 400)
            if not isinstance(val, dict):
                raise ServiceError("JSON body must be an object.", 400)
            return val

        def token_from_request(self) -> str | None:
            auth_h = self.headers.get("Authorization") or ""
            if auth_h.lower().startswith("bearer "):
                return auth_h.split(" ", 1)[1].strip()
            cookie_hdr = self.headers.get("Cookie") or ""
            if cookie_hdr:
                ck = SimpleCookie()
                try:
                    ck.load(cookie_hdr)
                    if SESSION_COOKIE_NAME in ck:
                        return ck[SESSION_COOKIE_NAME].value
                except Exception:
                    pass
            return None

        def current_user(self, conn: sqlite3.Connection) -> dict | None:
            return resolve_session(conn, self.token_from_request())

        def send_tts_in_payload(self, reply_ml: str, want_audio: bool, voice: str = DEFAULT_TTS_VOICE, pace: Any = DEFAULT_TTS_PACE) -> dict[str, Any]:
            from .ai import clean_for_speech
            clean_txt = clean_for_speech(reply_ml)
            try:
                pace_val = float(pace)
            except Exception:
                pace_val = DEFAULT_TTS_PACE
            pace_val = max(0.5, min(2.0, pace_val))
            if not want_audio or not clean_txt:
                return {
                    "audio_b64": "", "audio_mime": "audio/wav",
                    "tts_provider": "disabled" if not want_audio else "mock",
                    "tts_simulated": False, "tts_text": clean_txt,
                    "tts_note": "Audio playback disabled or empty reply.",
                }
            try:
                syn = self.app.ai_gateway.synthesize(clean_txt, voice=voice, pace=pace_val)
            except Exception as e:
                # TTS failure (e.g. SARVAM_API_KEY rejected with 403 invalid_api_key_error) must NEVER
                # crash a chat turn with HTTP 500 or print a giant headers stack trace. Never fake audio!
                msg_ml = friendly_ai_error_ml(e)
                return {
                    "audio_b64": "", "audio_mime": "audio/wav",
                    "tts_provider": "sarvam_tts_error",
                    "tts_simulated": False, "tts_text": clean_txt,
                    "tts_note": msg_ml,
                    "tts_error_kind": api_error_kind(e),
                }
            return {
                "audio_b64": syn.get("audio_b64") or "",
                "audio_mime": syn.get("mime_type") or "audio/wav",
                "tts_provider": syn.get("provider"),
                "tts_simulated": bool(syn.get("simulated")),
                "tts_text": clean_txt,
                "tts_note": syn.get("note_ml", ""),
            }

        # ------------------------- Dispatchers -------------------------
        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Allow", "GET, POST, PUT, OPTIONS")
            self.send_header("Content-Length", "0")
            self._cors_and_security_headers()
            self.end_headers()

        def _dispatch(self, method: str) -> None:
            # Always drain request body BEFORE routing so handlers that ignore bodies
            # (e.g., POST /api/auth/logout with '{}') never corrupt keep-alive connections.
            try:
                self._drain_request_body()
            except ServiceError as e:
                self.send_json(e.status, {"ok": False, "error": str(e)})
                return
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)

            if path.startswith("/api/"):
                conn = self.app.open_db()
                try:
                    self._handle_api(conn, method, path, qs)
                except ServiceError as e:
                    self.send_json(e.status, {"ok": False, "error": str(e), "missingFields": e.missing_fields, **e.extra})
                except AuthError as e:
                    self.send_json(e.status, {"ok": False, "error": str(e)})
                except InvalidTransition as e:
                    self.send_json(409, {"ok": False, "error": str(e), "code": "INVALID_TRANSITION"})
                except ValueError as e:
                    self.send_json(400, {"ok": False, "error": str(e)})
                except Exception as e:  # pragma: no cover - defensive
                    traceback.print_exc()
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    self.send_json(500, {"ok": False, "error": f"Internal server error: {type(e).__name__}"})
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass
                return

            if method == "GET":
                self._serve_static(path)
            else:
                self.send_json(405, {"ok": False, "error": "Method not allowed"})

        def _serve_static(self, path: str) -> None:
            rel = path.lstrip("/")
            if not rel:
                rel = "index.html"
            # Never serve files outside web/ or private files
            target = (WEB_DIR / rel).resolve()
            web_root = WEB_DIR.resolve()
            try:
                target.relative_to(web_root)
            except Exception:
                self.send_json(403, {"ok": False, "error": "Forbidden path"})
                return
            if not target.is_file():
                # SPA fallback for clean routes like /dashboard or /track
                if "." not in Path(rel).name:
                    target = (web_root / "index.html").resolve()
                else:
                    self.send_json(404, {"ok": False, "error": "File not found"})
                    return
            body = target.read_bytes()
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if target.suffix in (".html", ".js", ".css"):
                ctype = {".html": "text/html", ".js": "application/javascript", ".css": "text/css"}[target.suffix] + "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self._cors_and_security_headers()
            self.end_headers()
            self.wfile.write(body)

        # ------------------------- API handlers -------------------------
        def _handle_api(self, conn: sqlite3.Connection, method: str, path: str, qs: dict[str, list[str]]) -> None:
            # Health & public config
            if method == "GET" and path in ("/api/health", "/api/ai/status"):
                health = self.app.ai_gateway.health()
                counts = {}
                for t in ("section_offices", "consumers", "complaint_categories", "complaint_subcategories", "complaint_workflow_rules", "complaints", "guidance_records", "escalation_records", "official_procedure_references"):
                    counts[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                self.send_json(200, {
                    "ok": True,
                    "platform": "Voice-to-KSEB Standalone Malayalam Voice & Support Platform (Prototype)",
                    "is_official_kseb_website": False,
                    "standalone_database": True,
                    "legacy_db_used": False,
                    "ai": health,
                    "counts": counts,
                    "statuses": list(STATUSES),
                    "roles": list(ROLES),
                    "workflow_states": list(ALLOWED_TRANSITIONS.keys()),
                    "demo_credentials": __import__("kseb_platform.auth", fromlist=["DEMO_CREDENTIALS"]).DEMO_CREDENTIALS,
                    "demo_credentials_note": "Prototype demo accounts only. Not official KSEB credentials.",
                    "official_channels": {
                        "customer_care_kerala": "1912",
                        "outside_kerala": "0471-2555544",
                        "ivr_and_whatsapp": "9496001912",
                        "electrical_emergency": "9496010101",
                        "fire_rescue": "112",
                        "wss_portal": "https://wss.kseb.in/",
                    },
                })
                return

            # Taxonomy (public categories & subcategories, read-only; official names verbatim)
            if method == "GET" and path == "/api/taxonomy":
                cats = [dict(r) for r in conn.execute("""
                    SELECT id, ordinal, name, display_name, display_name_ml, group_code, group_label, tier,
                           consumer_number_required, handler_type, routing_mode
                    FROM complaint_categories WHERE is_active=1 ORDER BY ordinal
                """).fetchall()]
                subs = [dict(r) for r in conn.execute("""
                    SELECT s.id, s.category_id, s.ordinal, s.name_en, s.display_name_en, s.name_ml, s.is_placeholder,
                           s.tier, s.consumer_number_required, s.documents_note,
                           r.direct_registration_allowed, r.allow_public_report, r.guidance_only, r.handler_type AS rule_handler,
                           r.consumer_number_required AS rule_consumer_number_required,
                           (SELECT priority_label FROM complaint_subcategories s2 WHERE s2.id=s.id) AS priority_label
                    FROM complaint_subcategories s
                    LEFT JOIN complaint_workflow_rules r ON r.subcategory_id = s.id AND r.is_active = 1
                    ORDER BY s.ordinal
                """).fetchall()]
                cats_by_id = {c["id"]: c for c in cats}
                for s in subs:
                    c_ord = cats_by_id[s["category_id"]]["ordinal"]
                    if s["is_placeholder"]:
                        s["display_label_ml"] = "ഔദ്യോഗിക WSS-ൽ ഇതിന് പ്രത്യേക ഉപവിഭാഗം ഇല്ല"
                    else:
                        s["display_label_ml"] = s["name_ml"] if s["name_ml"] and s["name_ml"] != s["display_name_en"] else ""
                    if c_ord == 10:
                        s["routing_mode"] = "emergency"
                        s["badge_ml"] = "അടിയന്തര ഹാൻഡ്-ഓഫ് (#10 — പരാതി ടിക്കറ്റ് അല്ല)"
                    elif c_ord == 11:
                        s["routing_mode"] = "hazard_report"
                        s["badge_ml"] = "ഹസാർഡ് റിപ്പോർട്ട് (#11 — ആരും അപകടത്തിലില്ലെന്ന് ഉറപ്പിച്ചാൽ മാത്രം)"
                    elif s.get("direct_registration_allowed"):
                        s["routing_mode"] = "group_a"
                        s["badge_ml"] = "Group A · ഉപഭോക്തൃ പരാതി (13 അക്ക നമ്പർ ആവശ്യം)"
                    elif s.get("allow_public_report"):
                        s["routing_mode"] = "public_report"
                        s["badge_ml"] = "Group B · പൊതു റിപ്പോർട്ട് (കൺസ്യൂമർ നമ്പർ ആവശ്യമില്ല)"
                    else:
                        s["routing_mode"] = "guidance"
                        s["badge_ml"] = "ഗൈഡൻസ് മാത്രം (പരാതി ടിക്കറ്റ് റജിസ്റ്റർ ചെയ്യില്ല)"
                for c in cats:
                    ordn = c["ordinal"]
                    if ordn in (1, 5, 6, 7, 8):
                        c["routing_group"] = "A"
                    elif ordn in (2, 3, 4, 9):
                        c["routing_group"] = "B"
                    elif ordn == 10:
                        c["routing_group"] = "EMG"
                    elif ordn == 11:
                        c["routing_group"] = "HAZ"
                    else:
                        c["routing_group"] = "GUIDE"
                    c["subcategories"] = [s for s in subs if s["category_id"] == c["id"]]
                self.send_json(200, {"ok": True, "categories": cats, "subcategories": subs, "subcategory_counts": {"total_sub_rows": len(subs), "group_a_direct_rules": sum(1 for s in subs if s["routing_mode"] == "group_a"), "group_b_public_rules": sum(1 for s in subs if s["routing_mode"] == "public_report"), "guidance_only_subcategories": sum(1 for s in subs if s["routing_mode"] == "guidance")}})
                return

            # Public demo fixtures (all FICTIONAL offices / SYNTHETIC consumers clearly labelled)
            if method == "GET" and path == "/api/demo/fixtures":
                self.send_json(200, {"ok": True, **engine.get_demo_fixtures(conn), "is_official_kseb_data": False})
                return

            # Public procedure references KB (transparency: sources, verified dates, fees & processing times marked!)
            if method == "GET" and path == "/api/procedures":
                rows = [dict(r) for r in conn.execute("""
                    SELECT p.*, c.name AS category_official_name, c.ordinal AS category_ordinal, c.display_name_ml AS category_ml,
                           s.display_name_en AS subcategory_en
                    FROM official_procedure_references p
                    LEFT JOIN complaint_categories c ON c.id = p.category_id
                    LEFT JOIN complaint_subcategories s ON s.id = p.subcategory_id
                    ORDER BY c.ordinal, p.id
                """).fetchall()]
                from .procedures import decode_ref
                self.send_json(200, {"ok": True, "procedures": [decode_ref(r) for r in rows]})
                return

            # Session workflow endpoints (public voice assistant)
            if method == "POST" and path == "/api/session/start":
                body = self.read_json()
                s = engine.create_session(conn, initial_message=None)
                want_audio = bool(body.get("wantAudio", False))
                reply_ml = engine.WELCOME_ML
                audio_part = self.send_tts_in_payload(reply_ml, want_audio, str(body.get("voice") or DEFAULT_TTS_VOICE), body.get("pace") or DEFAULT_TTS_PACE)
                with transaction(conn) as c:
                    engine._log_message(c, s["id"], "assistant", reply_ml, input_mode="system", state_at_time="GREETING")
                self.send_json(200, {"ok": True, "session_key": s["session_key"], "session_id": s["id"], "state": s["state"], "state_label_ml": s["state_label_ml"], "reply_ml": reply_ml, "reply_text": reply_ml, "quick_replies": ["വീട്ടിൽ കറന്റില്ല", "തെരുവ് വിളക്ക് കത്തുന്നില്ല", "ബിൽ കൂടി വന്നു", "മോഷണം റിപ്പോർട്ട്"], **audio_part})
                return

            if method == "GET" and path.startswith("/api/session/"):
                skey = path.split("/")[-1]
                s = engine.load_session_any(conn, skey)
                if not s:
                    raise ServiceError("Session not found.", 404)
                msgs = [dict(r) for r in conn.execute(
                    "SELECT id, role, content, input_mode, intent_summary, state_at_time, created_at FROM conversation_messages WHERE session_id=? ORDER BY id LIMIT 300",
                    (s["id"],),
                ).fetchall()]
                self.send_json(200, {
                    "ok": True, "session": {
                        "session_id": s["id"], "session_key": s["session_key"], "state": s["state"],
                        "state_label_ml": s["state_label_ml"], "category_id": s["category_id"], "subcategory_id": s["subcategory_id"],
                        "is_verified": bool(s["is_verified"]), "caller_confirmed_connection": bool(s["caller_confirmed_connection"]),
                        "pending_question": s["pending_question"], "result_ref": s["result_ref"],
                    },
                    "messages": msgs,
                })
                return

            if method == "POST" and path == "/api/session/message":
                body = self.read_json()
                sref = body.get("session_key") or body.get("sessionId") or body.get("session_id")
                text = str(body.get("text") or body.get("message") or "").strip()
                if not sref:
                    s = engine.create_session(conn)
                    sref = s["session_key"]
                if not text:
                    raise ServiceError("Message text is required.", 400, missing_fields=["text"])
                input_mode = str(body.get("input_mode") or "text")
                want_audio = bool(body.get("wantAudio", body.get("want_audio", False)))
                with transaction(conn) as c:
                    out = engine.process_user_turn(conn, sref, text, input_mode=input_mode, ai=self.app.ai_gateway)
                out.update(self.send_tts_in_payload(out["reply_ml"], want_audio, str(body.get("voice") or DEFAULT_TTS_VOICE), body.get("pace") or DEFAULT_TTS_PACE))
                out["ok"] = True
                out["workflow_states"] = list(ALLOWED_TRANSITIONS.keys())
                self.send_json(200, out)
                return

            if method == "POST" and path == "/api/session/action":
                body = self.read_json()
                sref = body.get("session_key") or body.get("sessionId") or body.get("session_id")
                action = str(body.get("action") or "").strip()
                if not sref or not action:
                    raise ServiceError("session_key and action are required.", 400, missing_fields=["session_key", "action"] if not sref else ["action"])
                want_audio = bool(body.get("wantAudio", body.get("want_audio", False)))
                with transaction(conn) as c:
                    out = engine.process_action(
                        conn, sref, action,
                        body.get("value"),
                        extra=body.get("extra") if isinstance(body.get("extra"), dict) else ({k: v for k, v in body.items() if k not in ("session_key", "action", "value", "wantAudio", "session_id")}),
                    )
                out.update(self.send_tts_in_payload(out["reply_ml"], want_audio, str(body.get("voice") or DEFAULT_TTS_VOICE), body.get("pace") or DEFAULT_TTS_PACE))
                out["ok"] = True
                self.send_json(200, out)
                return

            # Voice endpoints (Sarvam STT / TTS with honest mock fallback when key missing)
            if method == "POST" and path == "/api/voice/stt":
                body = self.read_json()
                mock_t = body.get("mock_transcript") if body.get("simulate") else None
                try:
                    stt_res = self.app.ai_gateway.transcribe(
                        audio_b64=str(body.get("audio") or body.get("audio_b64") or ""),
                        filename=str(body.get("filename") or "voice.webm"),
                        mime_type=str(body.get("mimeType") or body.get("mime_type") or "audio/webm"),
                        mock_transcript=mock_t,
                    )
                except ValueError as e:
                    raise ServiceError(str(e), 400)
                except Exception as e:
                    msg_ml = friendly_ai_error_ml(e)
                    raise ServiceError(msg_ml, 502, extra={"ai_error_kind": api_error_kind(e), "ai_error_ml": msg_ml})
                stt_res["ok"] = True
                stt_res["ai_mode"] = self.app.ai_gateway.mode
                self.send_json(200, stt_res)
                return

            if method == "POST" and path == "/api/voice/tts":
                body = self.read_json()
                text = str(body.get("text") or "").strip()
                if not text:
                    self.send_json(200, {"ok": True, "audio_b64": "", "provider": self.app.ai_gateway.mode, "simulated": self.app.ai_gateway.mode == "mock"})
                    return
                try:
                    res = self.app.ai_gateway.synthesize(text[:1800], voice=str(body.get("voice") or DEFAULT_TTS_VOICE), pace=body.get("pace") or DEFAULT_TTS_PACE)
                except Exception as e:
                    msg_ml = friendly_ai_error_ml(e)
                    raise ServiceError(msg_ml, 502, extra={"ai_error_kind": api_error_kind(e), "ai_error_ml": msg_ml})
                res["ok"] = True
                self.send_json(200, res)
                return

            if method == "POST" and path == "/api/ai/check-key":
                out = self.app.ai_gateway.check_api_key()
                out["ok"] = True
                self.send_json(200, out)
                return

            if method == "POST" and path == "/api/voice/turn":
                body = self.read_json()
                mock_t = body.get("mock_transcript") if body.get("simulate") else None
                try:
                    stt_res = self.app.ai_gateway.transcribe(
                        audio_b64=str(body.get("audio") or ""),
                        filename=str(body.get("filename") or "voice.webm"),
                        mime_type=str(body.get("mimeType") or "audio/webm"),
                        mock_transcript=mock_t,
                    )
                except Exception as e:
                    msg_ml = friendly_ai_error_ml(e)
                    raise ServiceError(msg_ml, 502, extra={"ai_error_kind": api_error_kind(e), "ai_error_ml": msg_ml})
                sref = body.get("session_key") or body.get("sessionId")
                if not sref:
                    sref = engine.create_session(conn)["session_key"]
                transcript = stt_res.get("transcript") or ""
                if not transcript:
                    # Phone-call reality: a voice agent says a short 'didn't catch that' line to the caller.
                    # NEVER invents a caller transcript in Mock mode (transcript stays '', stt block stays honest),
                    # and ALWAYS runs TTS when wantAudio=True so real Bulbul speaks the retry line when key is set.
                    want_audio = bool(body.get("wantAudio", True))
                    with transaction(conn) as c:
                        out = engine.process_user_turn(conn, sref, "", input_mode="voice", ai=self.app.ai_gateway)
                    out.update(self.send_tts_in_payload(
                        out["reply_ml"], want_audio,
                        str(body.get("voice") or DEFAULT_TTS_VOICE),
                        body.get("pace") or DEFAULT_TTS_PACE,
                    ))
                    out["session_key"] = sref
                    out["transcript"] = ""
                    out["stt"] = stt_res
                    out["stt_note_ml"] = stt_res.get("error_ml") or ""
                    out["is_hearing_retry"] = True
                    out["ok"] = True
                    self.send_json(200, out)
                    return
                want_audio = bool(body.get("wantAudio", True))
                with transaction(conn) as c:
                    out = engine.process_user_turn(conn, sref, transcript, input_mode="voice", ai=self.app.ai_gateway)
                out.update(self.send_tts_in_payload(out["reply_ml"], want_audio, str(body.get("voice") or DEFAULT_TTS_VOICE), body.get("pace") or DEFAULT_TTS_PACE))
                out["stt"] = stt_res
                out["transcript"] = transcript
                out["ok"] = True
                self.send_json(200, out)
                return

            # Public complaint status tracking (minimal non-PII info, from OUR standalone DB only!)
            if method == "GET" and path == "/api/complaints/track":
                ref = (qs.get("ref", [""])[0] or "").strip()
                if not ref:
                    raise ServiceError("Reference number (ref) is required.", 400)
                row = conn.execute(
                    """
                    SELECT c.reference_number, c.kind, c.status, c.created_at, c.updated_at,
                           cat.name AS category_name, cat.display_name_ml AS category_ml,
                           s.official_display_name AS office_name, s.is_fictional AS office_is_fictional
                    FROM complaints c
                    JOIN complaint_categories cat ON cat.id = c.category_id
                    JOIN section_offices s ON s.id = c.section_office_id
                    WHERE c.reference_number = ?
                    """,
                    (ref,),
                ).fetchone()
                if not row:
                    self.send_json(404, {"ok": False, "error": "ഈ റഫറൻസ് നമ്പർ നമ്മുടെ ഡെമോ ഡാറ്റാബേസിൽ കണ്ടെത്തിയില്ല.", "is_official_kseb_ticket": False})
                    return
                d = dict(row)
                cid = conn.execute("SELECT id FROM complaints WHERE reference_number=?", (ref,)).fetchone()["id"]
                hist = [
                    {"old_status": h["old_status"], "new_status": h["new_status"], "changed_at": h["changed_at"]}
                    for h in conn.execute("SELECT * FROM complaint_status_history WHERE complaint_id=? ORDER BY id", (cid,)).fetchall()
                ]
                self.send_json(200, {
                    "ok": True,
                    "result": {**d, "history": hist, "is_official_kseb_ticket": False, "standalone_notice_ml": STANDALONE_REG_NOTE},
                })
                return

            # Guidance record public lookup by GD reference (non-PII)
            if method == "GET" and path == "/api/guidance/track":
                ref = (qs.get("ref", [""])[0] or "").strip()
                row = conn.execute("SELECT reference_number, requested_topic, fee_text, fee_is_verified, source_url, last_verified_date, official_application_submitted, created_at FROM guidance_records WHERE reference_number=?", (ref,)).fetchone()
                if not row:
                    raise ServiceError("Guidance reference not found.", 404)
                d = dict(row)
                self.send_json(200, {"ok": True, "result": d, "note_ml": "ഗൈഡൻസ് കുറിപ്പ് മാത്രം — ഔദ്യോഗിക അപേക്ഷ അല്ലെങ്കിൽ പരാതി അല്ല."})
                return

            # ------------------------- Auth endpoints -------------------------
            if method == "POST" and path == "/api/auth/login":
                body = self.read_json()
                username = str(body.get("username") or "").strip()
                password = str(body.get("password") or "")
                user = authenticate_user(conn, username, password)
                token = auth_create_session(conn, user)
                off = None
                if user["section_office_id"]:
                    off = dict(conn.execute("SELECT id, code, name, official_display_name, is_fictional FROM section_offices WHERE id=?", (user["section_office_id"],)).fetchone())
                cookie = f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=43200"
                self.send_json(200, {
                    "ok": True, "token": token, "user": {**user, "office": off},
                    "statuses": list(STATUSES),
                }, extra_headers=[("Set-Cookie", cookie)])
                return

            if method == "POST" and path == "/api/auth/logout":
                user = self.current_user(conn)
                destroy_session(conn, self.token_from_request(), actor=user)
                cookie = f"{SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
                self.send_json(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie)])
                return

            if method == "GET" and path == "/api/auth/me":
                user = self.current_user(conn)
                if not user:
                    self.send_json(401, {"ok": False, "user": None, "error": "Not logged in"})
                    return
                off = None
                if user["section_office_id"]:
                    off = dict(conn.execute("SELECT id, code, name, official_display_name, is_fictional FROM section_offices WHERE id=?", (user["section_office_id"],)).fetchone())
                self.send_json(200, {"ok": True, "user": {**user, "office": off}})
                return

            # ------------------------- Protected Dashboard endpoints -------------------------
            if path.startswith("/api/dashboard/") or path.startswith("/api/admin/"):
                user = self.current_user(conn)
                require_auth(user)
                self._handle_protected(conn, method, path, qs, user)
                return

            self.send_json(404, {"ok": False, "error": "API endpoint not found"})

        def _office_scope_clause(self, user: dict, alias: str = "c") -> tuple[str, list[Any]]:
            if user["role"] == "Super Admin":
                return "1=1", []
            return f"{alias}.section_office_id = ?", [user["section_office_id"]]

        def _handle_protected(self, conn: sqlite3.Connection, method: str, path: str, qs: dict[str, list[str]], user: dict) -> None:
            # Complaint status update endpoint: POST /api/dashboard/complaints/{id}/status
            m_st = re.fullmatch(r"/api/dashboard/complaints/(\d+)/status", path)
            if m_st and method == "POST":
                body = self.read_json()
                new_status = str(body.get("new_status") or body.get("status") or "").strip()
                remarks = str(body.get("remarks") or "").strip()
                full = update_complaint_status(conn, int(m_st.group(1)), new_status, remarks, user)
                self.send_json(200, {"ok": True, "complaint": full})
                return

            # Single complaint detail (office scoped!)
            m_det = re.fullmatch(r"/api/dashboard/complaints/(\d+)", path)
            if m_det and method == "GET":
                row = conn.execute("SELECT section_office_id FROM complaints WHERE id=?", (int(m_det.group(1)),)).fetchone()
                if not row:
                    raise ServiceError("Complaint not found.", 404)
                require_office_access(conn, user, row["section_office_id"], "view complaint detail")
                full = get_complaint_full(conn, int(m_det.group(1)))
                # Include customer name only for authorised office staff of that office (they own this row)
                if full.get("consumer"):
                    cr = conn.execute("SELECT phone_number FROM consumers WHERE id=?", (full["consumer"]["id"],)).fetchone()
                    if cr:
                        full["consumer"]["phone_number"] = cr["phone_number"]
                self.send_json(200, {"ok": True, "complaint": full})
                return

            # Complaints list (filtered strictly server-side by user's office unless Super Admin)
            if method == "GET" and path == "/api/dashboard/complaints":
                clauses = []
                args: list[Any] = []
                if user["role"] != "Super Admin":
                    clauses.append("c.section_office_id = ?")
                    args.append(int(user["section_office_id"]))
                else:
                    if qs.get("office_id") and qs["office_id"][0].isdigit():
                        clauses.append("c.section_office_id = ?")
                        args.append(int(qs["office_id"][0]))
                if qs.get("status") and qs["status"][0] in STATUSES:
                    clauses.append("c.status = ?")
                    args.append(qs["status"][0])
                if qs.get("category_ordinal") and qs["category_ordinal"][0].isdigit():
                    clauses.append("cat.ordinal = ?")
                    args.append(int(qs["category_ordinal"][0]))
                if qs.get("kind") and qs["kind"][0] in ("consumer_complaint", "public_infrastructure_report", "hazard_report"):
                    clauses.append("c.kind = ?")
                    args.append(qs["kind"][0])
                where = " AND ".join(clauses) if clauses else "1=1"
                rows = [dict(r) for r in conn.execute(
                    f"""
                    SELECT c.id, c.reference_number, c.kind, c.category_id, c.subcategory_id, c.subcategory_text,
                           c.consumer_number, c.contact_number, c.location_text, c.description, c.priority_label,
                           c.priority_rank, c.status, c.section_office_id, c.simulated_verification, c.verification_mode,
                           c.is_official_kseb_ticket, c.created_at, c.updated_at,
                           cat.name AS category_name, cat.ordinal AS category_ordinal, cat.display_name_ml AS category_ml,
                           sub.display_name_en AS subcategory_en, sub.name_ml AS subcategory_ml,
                           s.official_display_name AS office_name, s.code AS office_code
                    FROM complaints c
                    JOIN complaint_categories cat ON cat.id = c.category_id
                    LEFT JOIN complaint_subcategories sub ON sub.id = c.subcategory_id
                    JOIN section_offices s ON s.id = c.section_office_id
                    WHERE {where}
                    ORDER BY c.id DESC LIMIT 500
                    """,
                    tuple(args),
                ).fetchall()]
                self.send_json(200, {
                    "ok": True, "complaints": rows, "statuses": list(STATUSES),
                    "scoped_office_id": None if user["role"] == "Super Admin" else user["section_office_id"],
                    "is_official_kseb_ticket": False,
                })
                return

            # Escalations (Super Admin sees all; office users only escalations linked to their office's session consumer/office or assigned_office)
            if method == "GET" and path == "/api/dashboard/escalations":
                args: list[Any] = []
                if user["role"] != "Super Admin":
                    where = "(sess.assigned_office_id = ? OR EXISTS (SELECT 1 FROM consumers cu WHERE cu.consumer_number = e.consumer_number AND cu.section_office_id = ?))"
                    args.extend([int(user["section_office_id"]), int(user["section_office_id"])])
                else:
                    where = "1=1"
                rows = [dict(r) for r in conn.execute(
                    f"""
                    SELECT e.*, sess.state AS session_state
                    FROM escalation_records e
                    LEFT JOIN conversation_sessions sess ON sess.id = e.session_id
                    WHERE {where}
                    ORDER BY e.id DESC LIMIT 300
                    """,
                    tuple(args),
                ).fetchall()]
                self.send_json(200, {"ok": True, "escalations": rows, "note_ml": "ഇത് ഡെമോ പ്ലാറ്റ്ഫോമിലെ റിക്കോർഡ് മാത്രം — ഔദ്യോഗിക KSEB അപകട രേഖ അല്ല."})
                return

            # Guidance records (Super Admin all; office users only guidance rows linked to their consumers)
            if method == "GET" and path == "/api/dashboard/guidance":
                args: list[Any] = []
                if user["role"] != "Super Admin":
                    where = "EXISTS (SELECT 1 FROM consumers cu WHERE (g.consumer_id = cu.id OR (g.consumer_number != '' AND cu.consumer_number = g.consumer_number)) AND cu.section_office_id = ?)"
                    args.append(int(user["section_office_id"]))
                else:
                    where = "1=1"
                rows = [dict(r) for r in conn.execute(
                    f"""
                    SELECT g.id, g.reference_number, g.subcategory_text, g.consumer_number, g.requested_topic,
                           g.fee_text, g.fee_is_verified, g.source_url, g.last_verified_date,
                           g.official_application_submitted, g.created_at,
                           c.name AS category_official_name, s.name AS office_name
                    FROM guidance_records g
                    JOIN complaint_categories c ON c.id = g.category_id
                    LEFT JOIN consumers cu ON g.consumer_id = cu.id
                    LEFT JOIN section_offices s ON s.id = cu.section_office_id
                    WHERE {where}
                    ORDER BY g.id DESC LIMIT 300
                    """,
                    tuple(args),
                ).fetchall()]
                self.send_json(200, {"ok": True, "guidance": rows})
                return

            # Summary metrics — office scoped for Office Admin & Staff, global for Super Admin!
            if method == "GET" and path == "/api/dashboard/summary":
                where_off, params_off = ("1=1", ()) if user["role"] == "Super Admin" else ("c.section_office_id = ?", (int(user["section_office_id"]),))
                by_status = {st: 0 for st in STATUSES}
                for r in conn.execute(f"SELECT c.status, COUNT(*) n FROM complaints c WHERE {where_off} GROUP BY c.status", params_off).fetchall():
                    by_status[r["status"]] = r["n"]
                total = sum(by_status.values())
                by_cat = [dict(r) for r in conn.execute(
                    f"SELECT cat.ordinal, cat.name, cat.display_name_ml, COUNT(c.id) AS n FROM complaints c JOIN complaint_categories cat ON cat.id=c.category_id WHERE {where_off} GROUP BY cat.id ORDER BY n DESC",
                    params_off,
                ).fetchall()]
                by_kind = {r["kind"]: r["n"] for r in conn.execute(
                    f"SELECT c.kind, COUNT(*) AS n FROM complaints c WHERE {where_off} GROUP BY c.kind", params_off
                ).fetchall()}
                per_office = None
                if user["role"] == "Super Admin":
                    per_office = [dict(r) for r in conn.execute("""
                        SELECT s.id, s.code, s.official_display_name, s.name, s.is_fictional,
                               (SELECT COUNT(*) FROM complaints c WHERE c.section_office_id=s.id) AS total_complaints,
                               (SELECT COUNT(*) FROM complaints c WHERE c.section_office_id=s.id AND c.status NOT IN ('Resolved','Closed')) AS active_complaints
                        FROM section_offices s ORDER BY s.id
                    """).fetchall()]
                guidance_total = conn.execute("SELECT COUNT(*) FROM guidance_records").fetchone()[0] if user["role"] == "Super Admin" else conn.execute("SELECT COUNT(*) FROM guidance_records g WHERE EXISTS (SELECT 1 FROM consumers cu WHERE (g.consumer_id=cu.id OR (g.consumer_number!='' AND cu.consumer_number=g.consumer_number)) AND cu.section_office_id=?)", (int(user["section_office_id"]),)).fetchone()[0]
                esc_total = conn.execute("SELECT COUNT(*) FROM escalation_records").fetchone()[0] if user["role"] == "Super Admin" else conn.execute("SELECT COUNT(*) FROM escalation_records e LEFT JOIN conversation_sessions sess ON sess.id=e.session_id WHERE sess.assigned_office_id=? OR EXISTS (SELECT 1 FROM consumers cu WHERE cu.consumer_number=e.consumer_number AND cu.section_office_id=?)", (int(user["section_office_id"]), int(user["section_office_id"]))).fetchone()[0]
                self.send_json(200, {
                    "ok": True,
                    "role": user["role"],
                    "scoped_office_id": None if user["role"] == "Super Admin" else user["section_office_id"],
                    "total": total,
                    "by_status": by_status,
                    "by_category": by_cat,
                    "by_kind": by_kind,
                    "per_office": per_office,
                    "guidance_total": guidance_total,
                    "escalations_total": esc_total,
                    "statuses": list(STATUSES),
                    "is_official_kseb_system": False,
                })
                return

            # Office consumers for office users (ONLY their own office consumers; Super Admin all) — explicitly labelled SYNTHETIC
            if method == "GET" and path == "/api/dashboard/consumers":
                args: list[Any] = []
                if user["role"] == "Super Admin":
                    if qs.get("office_id") and qs["office_id"][0].isdigit():
                        where = "c.section_office_id=?"
                        args.append(int(qs["office_id"][0]))
                    else:
                        where = "1=1"
                else:
                    where = "c.section_office_id=?"
                    args.append(int(user["section_office_id"]))
                rows = [dict(r) for r in conn.execute(
                    f"SELECT c.id, c.consumer_number, c.name, c.name_ml, c.registered_address, c.connection_type, c.section_office_id, c.is_synthetic FROM consumers c WHERE {where} ORDER BY c.consumer_number",
                    tuple(args),
                ).fetchall()]
                self.send_json(200, {"ok": True, "consumers": rows, "synthetic_notice": "SYNTHETIC DEMO CONSUMER records — not real KSEB customers."})
                return

            # ------------------------- Super Admin only endpoints -------------------------
            if path.startswith("/api/admin/"):
                if user["role"] != "Super Admin":
                    raise AuthError("Super Admin role required for system settings.", 403)

                if method == "GET" and path == "/api/admin/rules":
                    rows = [dict(r) for r in conn.execute("""
                        SELECT r.*, c.ordinal AS category_ordinal, c.name AS category_name, c.display_name_ml AS category_ml,
                               s.display_name_en AS subcategory_en, s.name_ml AS subcategory_ml
                        FROM complaint_workflow_rules r
                        JOIN complaint_categories c ON c.id=r.category_id
                        LEFT JOIN complaint_subcategories s ON s.id=r.subcategory_id
                        WHERE r.is_active=1
                        ORDER BY c.ordinal, s.ordinal
                    """).fetchall()]
                    self.send_json(200, {"ok": True, "rules": rows, "allowed_edit_fields": list(ALLOWED_RULE_UPDATE_COLS), "note_ml": "Group A direct (17), Group B public report (20) and guidance-only (51) boundaries from Excel mapping cannot be bypassed via rule editing."})
                    return

                m_rule = re.fullmatch(r"/api/admin/rules/(\d+)", path)
                if m_rule and method in ("POST", "PUT"):
                    rid = int(m_rule.group(1))
                    exists = conn.execute("SELECT * FROM complaint_workflow_rules WHERE id=? AND is_active=1", (rid,)).fetchone()
                    if not exists:
                        raise ServiceError("Workflow rule not found.", 404)
                    body = self.read_json()
                    updates: dict[str, Any] = {}
                    # Never allow flipping registration flags via rule edit (preserves Excel Group boundaries)
                    for blocked in ("direct_registration_allowed", "allow_public_report", "guidance_only", "handler_type", "consumer_number_required", "category_id", "subcategory_id"):
                        if blocked in body:
                            raise ServiceError(f"Field '{blocked}' is fixed by Master Mapping and cannot be changed via settings.", 403)
                    if "required_slots" in body:
                        req = list(body["required_slots"] or [])
                        if any(k not in EDITABLE_RULE_SLOTS for k in req):
                            raise ServiceError("Unknown slot key in required_slots.", 400)
                        updates["required_slots_json"] = json.dumps(req, ensure_ascii=False)
                    if "optional_slots" in body:
                        opt = list(body["optional_slots"] or [])
                        if any(k not in EDITABLE_RULE_SLOTS for k in opt):
                            raise ServiceError("Unknown slot key in optional_slots.", 400)
                        updates["optional_slots_json"] = json.dumps(opt, ensure_ascii=False)
                    if "priority_label" in body:
                        updates["priority_label"] = str(body["priority_label"]).strip()[:160]
                    if "priority_rank" in body:
                        pr = int(body["priority_rank"])
                        if pr < 1 or pr > 4:
                            raise ServiceError("priority_rank must be 1..4.", 400)
                        updates["priority_rank"] = pr
                    if "doc_guidance" in body:
                        docs = body["doc_guidance"]
                        if not isinstance(docs, list):
                            raise ServiceError("doc_guidance must be a list.", 400)
                        updates["doc_guidance_json"] = json.dumps(docs[:30], ensure_ascii=False)

                    # NOTE: Subcategory rule_id selection in engine is linked to rule_id stored in sessions!
                    # Updating rows in complaint_workflow_rules directly will apply on next session refresh because engine reads rule by subcategory_id.
                    if updates:
                        with transaction(conn) as c:
                            set_sql = ", ".join(f"{k}=?" for k in updates)
                            c.execute(f"UPDATE complaint_workflow_rules SET {set_sql} WHERE id=?", (*updates.values(), rid))
                            log_audit(c, "workflow_rule_updated", actor=user, entity_type="workflow_rule", entity_id=rid, details={"updated_fields": list(updates.keys())})
                    fresh = dict(conn.execute("SELECT * FROM complaint_workflow_rules WHERE id=?", (rid,)).fetchone())
                    self.send_json(200, {"ok": True, "rule": fresh})
                    return

                # Procedure KB update (Super Admin) — never mark fee verified unless source_url https official and text present; track source & date
                m_proc = re.fullmatch(r"/api/admin/procedures/(\d+)", path)
                if m_proc and method in ("POST", "PUT"):
                    pid = int(m_proc.group(1))
                    prow = conn.execute("SELECT * FROM official_procedure_references WHERE id=?", (pid,)).fetchone()
                    if not prow:
                        raise ServiceError("Procedure reference not found.", 404)
                    body = self.read_json()
                    allowed_p_cols = ("service_name_ml", "description_ml", "eligibility_text", "application_requirements_text", "documents_json", "steps_json", "fee_text", "fee_is_verified", "office_contact_info", "source_url", "verify_notes")
                    updates: dict[str, Any] = {}
                    for col in allowed_p_cols:
                        if col in body:
                            v = body[col]
                            if col in ("documents_json", "steps_json"):
                                v = json.dumps(v, ensure_ascii=False) if isinstance(v, list) else str(v)
                            if col == "fee_is_verified":
                                v = 1 if v else 0
                            if col == "source_url":
                                s = str(v).strip()
                                if not s.startswith("https://"):
                                    raise ServiceError("source_url must be a verified https:// URL.", 400)
                            updates[col] = str(v) if not isinstance(v, int) else v
                    if "fee_is_verified" in updates and updates["fee_is_verified"] == 1:
                        ftext = updates.get("fee_text", prow["fee_text"])
                        surl = updates.get("source_url", prow["source_url"])
                        if not ftext or not str(surl).startswith("https://"):
                            raise ServiceError("Verified fee requires fee_text and official https source_url.", 400)
                    # Always update last_verified_date to today per config
                    from .config import VERIFIED_DATE_TODAY
                    updates["last_verified_date"] = VERIFIED_DATE_TODAY
                    if updates:
                        with transaction(conn) as c:
                            set_sql = ", ".join(f"{k}=?" for k in updates) + ", updated_at=strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
                            c.execute(f"UPDATE official_procedure_references SET {set_sql} WHERE id=?", (*updates.values(), pid))
                            log_audit(c, "procedure_kb_updated", actor=user, entity_type="procedure_ref", entity_id=pid, details={"fields": list(updates.keys())})
                    fresh = dict(conn.execute("SELECT * FROM official_procedure_references WHERE id=?", (pid,)).fetchone())
                    self.send_json(200, {"ok": True, "procedure": fresh})
                    return

                if method == "GET" and path == "/api/admin/users":
                    rows = [dict(r) for r in conn.execute("""
                        SELECT id, username, display_name, role, section_office_id, NULL AS admin_flag, is_active FROM office_users
                        UNION ALL
                        SELECT id, username, display_name, role, NULL AS section_office_id, 1 AS admin_flag, is_active FROM admin_users
                        ORDER BY role, username
                    """).fetchall()]
                    self.send_json(200, {"ok": True, "users": rows})
                    return

                if method == "GET" and path == "/api/admin/audit":
                    rows = [dict(r) for r in conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 200").fetchall()]
                    self.send_json(200, {"ok": True, "audit": rows})
                    return

                if method == "GET" and path == "/api/admin/sessions":
                    rows = [dict(r) for r in conn.execute("""
                        SELECT s.id, s.session_key, s.state, s.category_id, s.subcategory_id, s.is_verified, s.result_ref, s.result_kind, s.created_at, s.updated_at,
                               c.name AS category_name
                        FROM conversation_sessions s
                        LEFT JOIN complaint_categories c ON c.id=s.category_id
                        ORDER BY s.id DESC LIMIT 200
                    """).fetchall()]
                    self.send_json(200, {"ok": True, "sessions": rows})
                    return

            self.send_json(404, {"ok": False, "error": "Endpoint not found."})

    return Handler


def create_http_server(
    host: str = "0.0.0.0",
    port: int = 8765,
    *,
    db_path: str | Path = DEFAULT_DB_PATH,
    ai_gateway: SarvamGateway | None = None,
) -> PlatformServer:
    HandlerClass = make_handler_class()
    return PlatformServer((host, int(port)), HandlerClass, db_path=db_path, ai_gateway=ai_gateway)
