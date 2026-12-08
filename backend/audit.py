from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from backend.models import AdminUser, AuditLog


def record_audit(
    db: Session,
    *,
    restaurant_id: str,
    admin_user: AdminUser | None,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an administrative audit log entry inside the current DB session."""
    entry = AuditLog(
        restaurant_id=restaurant_id,
        admin_user_id=admin_user.id if admin_user else None,
        admin_username=admin_user.username if admin_user else "system",
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=details or {},
    )
    db.add(entry)
    return entry
