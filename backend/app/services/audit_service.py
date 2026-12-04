from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.rate_limit import client_ip_from_request
from app.models.governance import AuditLog, Notification


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    user_id: str | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    ip_addr = client_ip_from_request(request) if request is not None else None
    ua = request.headers.get("user-agent", "")[:250] if request is not None else None
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_addr,
        user_agent=ua,
        status=status,
        details_json=details or {},
    )
    db.add(entry)
    db.commit()
    return entry


def create_notification(
    db: Session,
    *,
    user_id: str,
    title: str,
    message: str,
    severity: str = "info",
    related_entity_type: str | None = None,
    related_entity_id: str | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title[:160],
        message=message,
        severity=severity,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
    )
    db.add(notif)
    db.commit()
    return notif
