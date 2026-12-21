"""Authentication, role-based access control (RBAC), sessions, office isolation & audit logs.

Uses only Python stdlib:
- Password hashing: hashlib.pbkdf2_hmac('sha256') with per-user random salt + 200k iterations
- Session tokens: secrets.token_urlsafe(32), stored in DB ONLY as SHA-256 hashes
- Three roles:
  * Super Admin             -> all offices, global management, procedure KB & rules
  * Section Office Admin    -> only their section_office_id records
  * Section Office Staff    -> only their section_office_id records (view, status update with remarks)
- Every protected API verifies office ownership server-side (never trusts client-supplied office_id for scope).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from typing import Any

from .config import PBKDF2_ITERATIONS, SESSION_TTL_SECONDS
from .schema import transaction

ROLES = ("Super Admin", "Section Office Admin", "Section Office Staff")

# Clearly labelled demo credentials for prototype use ONLY (user can change on Windows).
DEMO_PASSWORDS = {
    "super_admin": "KSEB@Admin123",
    "office_admin": "KSEB@Office123",
    "office_staff": "KSEB@Staff123",
}

DEMO_CREDENTIALS = [
    {"role": "Super Admin", "username": "super_admin", "password": DEMO_PASSWORDS["super_admin"], "scope": "എല്ലാ ഓഫീസുകളും + Knowledge Base & Rule സെറ്റിംഗ്സ്"},
    {"role": "Section Office Admin", "username": "sec1_admin", "password": DEMO_PASSWORDS["office_admin"], "scope": "FIC-01 (FICTIONAL — Thalassery North ഡെമോ) ഓഫീസ് മാത്രം"},
    {"role": "Section Office Staff", "username": "sec1_staff", "password": DEMO_PASSWORDS["office_staff"], "scope": "FIC-01 (FICTIONAL ഓഫീസ്) പരാതികൾ ട്രാക്ക് ചെയ്യുക / സ്റ്റാറ്റസ് മാറ്റുക മാത്രം"},
    {"role": "Section Office Admin", "username": "sec2_admin", "password": DEMO_PASSWORDS["office_admin"], "scope": "FIC-02 (FICTIONAL — Dharmadam ഡെമോ) ഓഫീസ് മാത്രം"},
    {"role": "Section Office Staff", "username": "sec2_staff", "password": DEMO_PASSWORDS["office_staff"], "scope": "FIC-02 (FICTIONAL ഓഫീസ്) ടിക്കറ്റുകൾ മാത്രം"},
]


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


def hash_password(password: str, salt_hex: str | None = None) -> str:
    if not password:
        raise ValueError("Password cannot be empty")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def log_audit(
    conn: sqlite3.Connection,
    action: str,
    *,
    actor: dict | None = None,
    entity_type: str = "",
    entity_id: str | int = "",
    details: dict | None = None,
) -> None:
    actor = actor or {}
    safe_details = dict(details or {})
    for secret_key in ("password", "password_hash", "token", "session_token"):
        safe_details.pop(secret_key, None)
    conn.execute(
        """
        INSERT INTO audit_logs (actor_username, actor_role, actor_office_id, action, entity_type, entity_id, details_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(actor.get("username", "") or "anonymous"),
            str(actor.get("role", "") or "public"),
            actor.get("section_office_id"),
            action,
            entity_type,
            str(entity_id or ""),
            json.dumps(safe_details, ensure_ascii=False),
        ),
    )


def ensure_demo_users(conn: sqlite3.Connection) -> int:
    with transaction(conn) as c:
        c.execute(
            """
            INSERT INTO admin_users (username, display_name, password_hash, role, is_active)
            VALUES ('super_admin', 'Demo Super Admin (Central)', ?, 'Super Admin', 1)
            ON CONFLICT(username) DO NOTHING
            """,
            (hash_password(DEMO_PASSWORDS["super_admin"]),),
        )
        offices = c.execute("SELECT id, code FROM section_offices WHERE code LIKE 'FIC-%' ORDER BY id").fetchall()
        for idx, off in enumerate(offices, start=1):
            ou_name = f"sec{idx}_admin"
            st_name = f"sec{idx}_staff"
            c.execute(
                """
                INSERT INTO office_users (username, display_name, password_hash, role, section_office_id, is_active)
                VALUES (?, ?, ?, 'Section Office Admin', ?, 1)
                ON CONFLICT(username) DO NOTHING
                """,
                (ou_name, f"Demo Admin {off['code']} (Fictional Office {idx})", hash_password(DEMO_PASSWORDS["office_admin"]), off["id"]),
            )
            c.execute(
                """
                INSERT INTO office_users (username, display_name, password_hash, role, section_office_id, is_active)
                VALUES (?, ?, ?, 'Section Office Staff', ?, 1)
                ON CONFLICT(username) DO NOTHING
                """,
                (st_name, f"Demo Staff {off['code']} (Fictional Office {idx})", hash_password(DEMO_PASSWORDS["office_staff"]), off["id"]),
            )
    return conn.execute("SELECT (SELECT COUNT(*) FROM admin_users) + (SELECT COUNT(*) FROM office_users)").fetchone()[0]


def authenticate_user(conn: sqlite3.Connection, username: str, password: str) -> dict:
    username = (username or "").strip()
    row = conn.execute(
        "SELECT id, username, display_name, password_hash, role, is_active, NULL AS section_office_id FROM admin_users WHERE username=?",
        (username,),
    ).fetchone()
    user_kind = "admin"
    if row is None:
        row = conn.execute(
            "SELECT id, username, display_name, password_hash, role, is_active, section_office_id FROM office_users WHERE username=?",
            (username,),
        ).fetchone()
        user_kind = "office"
    if row is None or not row["is_active"] or not verify_password(password or "", row["password_hash"]):
        raise AuthError("ഉപയോക്തൃനാമം അല്ലെങ്കിൽ പാസ്‌വേഡ് തെറ്റാണ്. ദയവായി വീണ്ടും പരിശോധിക്കുക.", 401)
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "section_office_id": row["section_office_id"],
        "user_kind": user_kind,
    }


def create_session(conn: sqlite3.Connection, user: dict) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with transaction(conn) as c:
        c.execute("DELETE FROM auth_sessions WHERE expires_at_epoch < ?", (now,))
        c.execute(
            """
            INSERT INTO auth_sessions (token_hash, user_kind, user_id, role, section_office_id, expires_at_epoch)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (_token_hash(token), user["user_kind"], user["id"], user["role"], user["section_office_id"], now + SESSION_TTL_SECONDS),
        )
        log_audit(c, "login", actor=user)
    return token


def resolve_session(conn: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = conn.execute(
        "SELECT user_kind, user_id, role, section_office_id, expires_at_epoch FROM auth_sessions WHERE token_hash=?",
        (_token_hash(token),),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at_epoch"] < time.time():
        return None
    if row["user_kind"] == "admin":
        u = conn.execute(
            "SELECT id, username, display_name, role, is_active, NULL AS section_office_id FROM admin_users WHERE id=?",
            (row["user_id"],),
        ).fetchone()
    else:
        u = conn.execute(
            "SELECT id, username, display_name, role, is_active, section_office_id FROM office_users WHERE id=?",
            (row["user_id"],),
        ).fetchone()
    if u is None or not u["is_active"]:
        return None
    return {
        "id": u["id"],
        "username": u["username"],
        "display_name": u["display_name"],
        "role": u["role"],
        "section_office_id": u["section_office_id"],
        "user_kind": row["user_kind"],
    }


def destroy_session(conn: sqlite3.Connection, token: str | None, actor: dict | None = None) -> None:
    if not token:
        return
    with transaction(conn) as c:
        c.execute("DELETE FROM auth_sessions WHERE token_hash=?", (_token_hash(token),))
        if actor:
            log_audit(c, "logout", actor=actor)


def require_auth(user: dict | None) -> dict:
    if not user:
        raise AuthError("ഈ ഡാഷ്ബോർഡ് ഉപയോഗിക്കാൻ ഔദ്യോഗിക ഡെമോ ലോഗിൻ ആവശ്യമാണ്. ദയവായി ലോഗിൻ ചെയ്യുക.", 401)
    return user


def can_access_office(user: dict | None, office_id: int | None) -> bool:
    if not user:
        return False
    if user["role"] == "Super Admin":
        return True
    if office_id is None or user.get("section_office_id") is None:
        return False
    return int(user["section_office_id"]) == int(office_id)


def require_office_access(conn: sqlite3.Connection, user: dict | None, office_id: int | None, action_note: str = "view office records") -> None:
    require_auth(user)
    if not can_access_office(user, office_id):
        log_audit(conn, "cross_office_denied", actor=user, entity_type="section_office", entity_id=str(office_id or ""), details={"attempted_action": action_note})
        raise AuthError("മറ്റൊരു സെക്ഷൻ ഓഫീസിന്റെ രേഖകൾ കാണാൻ അല്ലെങ്കിൽ മാറ്റം വരുത്താൻ താങ്കൾക്ക് അനുമതിയില്ല.", 403)
