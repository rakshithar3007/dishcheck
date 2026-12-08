from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.audit import record_audit
from backend.auth import (
    create_access_token,
    generate_reset_token,
    get_current_admin,
    hash_password,
    hash_reset_token,
    resolve_user_permissions,
    verify_password,
)
from backend.config import settings
from backend.database import get_db
from backend.models import AdminUser
from backend.schemas import ForgotPasswordRequest, LoginRequest, ResetPasswordRequest

router = APIRouter(prefix="/api/v1/admin/auth", tags=["Admin Auth"])


def _serialize_admin(user: AdminUser) -> dict:
    return {
        "id": user.id,
        "restaurant_id": user.restaurant_id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "permissions": sorted(resolve_user_permissions(user)),
        "is_active": user.is_active,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


@router.post("/login")
def admin_login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    ident = payload.identifier.strip().lower()
    user = (
        db.query(AdminUser)
        .filter((AdminUser.email == ident) | (AdminUser.username == ident))
        .first()
    )
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials or inactive account.")

    user.last_login_at = datetime.now(timezone.utc)
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="admin_login",
        target_type="admin_user",
        target_id=user.id,
        details={"role": user.role},
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user)
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        path="/",
    )
    return {"access_token": token, "token_type": "bearer", "user": _serialize_admin(user)}


@router.post("/logout")
def admin_logout(response: Response, user: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="admin_logout",
        target_type="admin_user",
        target_id=user.id,
        details={},
    )
    db.commit()
    response.delete_cookie(key=settings.AUTH_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def admin_me(user: AdminUser = Depends(get_current_admin)):
    return {"user": _serialize_admin(user)}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    ident = payload.identifier.strip().lower()
    user = (
        db.query(AdminUser)
        .filter((AdminUser.email == ident) | (AdminUser.username == ident))
        .first()
    )
    response_body: dict = {
        "ok": True,
        "message": "If an active administrator account matches that identifier, password reset instructions have been issued.",
    }
    if user and user.is_active:
        raw_token, hashed = generate_reset_token()
        user.reset_token_hash = hashed
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        record_audit(
            db,
            restaurant_id=user.restaurant_id,
            admin_user=user,
            action="password_reset_requested",
            target_type="admin_user",
            target_id=user.id,
            details={},
        )
        db.commit()
        if os.getenv("DISHCHECK_EXPOSE_DEV_RESET_TOKEN", "false").lower() == "true":
            response_body["dev_reset_token"] = raw_token

    return response_body


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    token_hash = hash_reset_token(payload.token.strip())
    now = datetime.now(timezone.utc)
    user = (
        db.query(AdminUser)
        .filter(
            AdminUser.reset_token_hash == token_hash,
            AdminUser.reset_token_expires_at.isnot(None),
        )
        .first()
    )
    expires = user.reset_token_expires_at if user else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not user or not expires or expires < now:
        raise HTTPException(status_code=400, detail="Reset token is invalid or expired.")

    user.password_hash = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    record_audit(
        db,
        restaurant_id=user.restaurant_id,
        admin_user=user,
        action="password_reset_completed",
        target_type="admin_user",
        target_id=user.id,
        details={},
    )
    db.commit()
    return {"ok": True, "message": "Password updated. You may now sign in with your new password."}
