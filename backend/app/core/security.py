"""Security primitives: password hashing, JWT issue/verify, OTP hashing.

Notes
-----
* OTPs are stored as salted hashes (PBKDF2-HMAC-SHA256) with constant-time
  comparison. Plaintext OTPs never touch the database.
* JWTs use PyJWT (installed via ``python-jose``'s dependency tree is avoided;
  see requirements.txt).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import settings

#: bcrypt silently truncates beyond 72 bytes, so we reject longer inputs
#: explicitly instead of letting two different passwords collide.
_BCRYPT_MAX_BYTES = 72


# --------------------------------------------------------------- passwords
def _password_bytes(password: str) -> bytes:
    raw = password.encode("utf-8")
    if len(raw) > _BCRYPT_MAX_BYTES:
        raise ValueError(
            f"Password exceeds the {_BCRYPT_MAX_BYTES}-byte bcrypt limit "
            f"({len(raw)} bytes)."
        )
    return raw


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (cost 12) and return the encoded string.

    ``bcrypt`` is called directly rather than through ``passlib``: passlib
    1.7.4 is unmaintained and logs a spurious ``AttributeError`` traceback on
    every call when paired with bcrypt >= 4, which is alarming in a fresh
    install even though hashing still works.
    """
    return bcrypt.hashpw(_password_bytes(password), bcrypt.gensalt(rounds=12)).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_password_bytes(plain), hashed.encode())
    except (ValueError, TypeError):
        return False


# -------------------------------------------------------------------- JWT
def create_access_token(subject: str, role: str, expires_minutes: int | None = None) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "access",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Raises jwt.PyJWTError on invalid/expired tokens."""
    return jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])


# -------------------------------------------------------------------- OTP
def generate_otp(length: int = 6) -> str:
    """Cryptographically secure numeric OTP."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp(otp: str, salt: str | None = None) -> str:
    """Return ``salt$hash`` using PBKDF2-HMAC-SHA256 (300k iterations)."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", otp.encode(), salt.encode(), 300_000)
    return f"{salt}${digest.hex()}"


def verify_otp_hash(otp: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_otp(otp, salt), stored)


# ------------------------------------------------------------- data masking
def mask_consumer_number(value: str | None) -> str:
    if not value:
        return "***"
    return "*" * max(len(value) - 4, 0) + value[-4:]


def mask_phone(value: str | None) -> str:
    if not value:
        return "***"
    digits = "".join(ch for ch in value if ch.isdigit())
    return "******" + digits[-4:] if len(digits) >= 4 else "***"


class TokenBucket:
    """Tiny in-process rate limiter.

    Adequate for a single backend process. Multi-replica deployments should
    move this to Redis (documented in docs/deployment.md).
    """

    def __init__(self, rate_per_minute: int) -> None:
        self.capacity = rate_per_minute
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        tokens, last = self._buckets.get(key, (float(self.capacity), now))
        tokens = min(self.capacity, tokens + (now - last) * (self.capacity / 60.0))
        if tokens < 1.0:
            self._buckets[key] = (tokens, now)
            return False
        self._buckets[key] = (tokens - 1.0, now)
        return True
