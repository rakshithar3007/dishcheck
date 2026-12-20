from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Iterable

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import AdminUser

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": {
        "menu.read",
        "menu.write",
        "menu.delete",
        "menu.availability",
        "categories.write",
        "orders.read",
        "orders.update",
        "payments.read",
        "payments.refund",
        "reviews.read",
        "reviews.moderate",
        "customers.read",
        "customers.pii",
        "inventory.read",
        "inventory.write",
        "analytics.read",
        "analytics.export",
        "content.write",
        "staff.manage",
        "settings.write",
        "audit.read",
        "tables.read",
        "tables.write",
        "reservations.read",
        "reservations.write",
    },
    "restaurant_manager": {
        "menu.read",
        "menu.write",
        "menu.delete",
        "menu.availability",
        "categories.write",
        "orders.read",
        "orders.update",
        "payments.read",
        "reviews.read",
        "reviews.moderate",
        "customers.read",
        "customers.pii",
        "inventory.read",
        "inventory.write",
        "analytics.read",
        "analytics.export",
        "content.write",
        "audit.read",
        "tables.read",
        "tables.write",
        "reservations.read",
        "reservations.write",
    },
    "staff": {
        "menu.read",
        "menu.availability",
        "orders.read",
        "orders.update",
        "inventory.read",
        "tables.read",
        "reservations.read",
        "reservations.write",
    },
}


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def hash_reset_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_reset_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_reset_token(raw)


def resolve_user_permissions(user: AdminUser) -> set[str]:
    if user.role == "super_admin":
        return set(ROLE_PERMISSIONS["super_admin"])
    base = set(ROLE_PERMISSIONS.get(user.role, set()))
    if isinstance(user.permissions, list) and user.permissions:
        return set(user.permissions)
    return base


def create_access_token(user: AdminUser) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": user.id,
        "username": user.username,
        "role": user.role,
        "restaurant_id": user.restaurant_id,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def extract_token_from_request(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    return cookie_token.strip() if cookie_token else None


def decode_user_from_token(token: str, db: Session) -> AdminUser | None:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None

    user_id = payload.get("sub")
    if not user_id:
        return None
    user = db.query(AdminUser).filter(AdminUser.id == user_id).first()
    if not user or not user.is_active:
        return None
    return user


def get_current_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    user = decode_user_from_token(token, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session.")
    return user


def require_permissions(*required: str):
    """Dependency factory enforcing RBAC permissions strictly on the backend."""

    def _checker(user: AdminUser = Depends(get_current_admin)) -> AdminUser:
        perms = resolve_user_permissions(user)
        missing = [p for p in required if p not in perms]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions ({', '.join(missing)}).",
            )
        return user

    return _checker


def require_roles(roles: Iterable[str]):
    allowed = set(roles)

    def _checker(user: AdminUser = Depends(get_current_admin)) -> AdminUser:
        if user.role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role not permitted.")
        return user

    return _checker
