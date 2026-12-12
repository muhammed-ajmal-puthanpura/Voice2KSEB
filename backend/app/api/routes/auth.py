"""Admin authentication endpoints (JWT)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import DbSession, CurrentAdmin
from app.core.audit import record_audit
from app.core.config import settings
from app.core.security import create_access_token, verify_password
from app.database.base import utcnow
from app.models import AdminUser
from app.schemas import AdminOut, LoginRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: DbSession) -> TokenResponse:
    admin = db.scalar(select(AdminUser).where(AdminUser.email == payload.email.lower()))
    if admin is None or not admin.is_active or not verify_password(payload.password, admin.hashed_password):
        record_audit(
            db, actor=payload.email, action="admin.login", outcome="denied", detail="bad credentials"
        )
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    admin.last_login_at = utcnow()
    record_audit(db, actor=admin.email, action="admin.login", outcome="success")
    db.commit()
    token = create_access_token(subject=admin.email, role=admin.role)
    return TokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        admin=AdminOut.model_validate(admin),
    )


@router.get("/me", response_model=AdminOut)
async def me(admin: CurrentAdmin) -> AdminOut:
    return AdminOut.model_validate(admin)
