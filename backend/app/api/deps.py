"""FastAPI dependencies: DB session, admin auth, internal-key guard, rate limit."""

from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import TokenBucket, decode_access_token
from app.database.session import get_db
from app.models import AdminUser

bearer_scheme = HTTPBearer(auto_error=False)
rate_limiter = TokenBucket(settings.rate_limit_per_minute)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> AdminUser:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    if payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    admin = db.scalar(select(AdminUser).where(AdminUser.email == payload.get("sub")))
    if admin is None or not admin.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Admin not found or inactive")
    return admin


CurrentAdmin = Annotated[AdminUser, Depends(get_current_admin)]


def require_internal_key(x_internal_key: Annotated[str | None, Header()] = None) -> None:
    """Guard for internal tool/agent endpoints that are never browser-facing."""
    if x_internal_key != settings.internal_api_key:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid internal API key")


def rate_limit(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    key = f"{client}:{request.url.path}"
    if not rate_limiter.allow(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded")
