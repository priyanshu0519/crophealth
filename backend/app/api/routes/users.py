from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.auth import _to_user_public
from app.core.database import get_db
from app.core.security import hash_password, verify_password
from app.models.governance import Notification
from app.models.user import User
from app.schemas.analysis import NotificationResponse
from app.schemas.auth import ChangePasswordRequest, ProfileUpdateRequest, UserPublic
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/users", tags=["Users"])


@router.patch("/me", response_model=UserPublic)
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserPublic:
    current_user.full_name = payload.full_name.strip()
    current_user.organization = payload.organization.strip() if payload.organization else None
    db.commit()
    db.refresh(current_user)
    record_audit_log(
        db,
        action="user.profile_updated",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        request=request,
    )
    return _to_user_public(current_user)


@router.post("/me/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    record_audit_log(
        db,
        action="user.password_changed",
        resource_type="user",
        resource_id=current_user.id,
        user_id=current_user.id,
        request=request,
    )
    return {"message": "Password updated."}


@router.get("/me/notifications", response_model=list[NotificationResponse])
def list_my_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationResponse]:
    items = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return [NotificationResponse.model_validate(item) for item in items]


@router.patch("/me/notifications/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    notif = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return NotificationResponse.model_validate(notif)
