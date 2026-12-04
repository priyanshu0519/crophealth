from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.farm import AgriculturalField, Farm, FarmShare
from app.models.imagery import ImageProcessingJob, SatelliteImageMetadata
from app.models.user import User

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
FARM_ROLE_RANK = {"viewer": 1, "analyst": 2, "editor": 3, "owner": 4}


def _extract_token(request: Request) -> tuple[str | None, bool]:
    """Return (token, came_from_cookie)."""
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip(), False
    cookie_token = request.cookies.get("access_token")
    if cookie_token:
        return cookie_token, True
    return None, False


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token, from_cookie = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    if from_cookie and request.method.upper() not in SAFE_METHODS:
        csrf_cookie = request.cookies.get("csrf_token")
        csrf_header = request.headers.get("x-csrf-token")
        if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token validation failed.",
            )

    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please refresh or sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or unavailable.",
        )
    return user


def require_permission(permission_code: str) -> Callable[[User], User]:
    def _checker(current_user: User = Depends(get_current_user)) -> User:
        perms = {p.code for p in current_user.role.permissions}
        if permission_code not in perms and current_user.role.name != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission_code}",
            )
        return current_user

    return _checker


def get_farm_effective_role(db: Session, farm: Farm, user: User) -> str | None:
    """Return user's effective role on a farm ('owner'|'editor'|'analyst'|'viewer') or None."""
    if user.role.name == "admin" or farm.owner_id == user.id:
        return "owner"
    share = (
        db.query(FarmShare)
        .filter(FarmShare.farm_id == farm.id, FarmShare.user_id == user.id)
        .first()
    )
    if share is not None and share.role in FARM_ROLE_RANK:
        return share.role
    return None


def accessible_farm_ids(db: Session, user: User) -> list[str]:
    """Return IDs of farms owned by or explicitly shared with the user (never mixing demo data)."""
    if user.role.name == "admin":
        return [row[0] for row in db.query(Farm.id).all()]
    owned_ids = [row[0] for row in db.query(Farm.id).filter(Farm.owner_id == user.id).all()]
    shared_ids = [row[0] for row in db.query(FarmShare.farm_id).filter(FarmShare.user_id == user.id).all()]
    return list(dict.fromkeys(owned_ids + shared_ids))


def get_accessible_farm(
    db: Session,
    farm_id: str,
    user: User,
    *,
    write: bool = False,
    min_role: str | None = None,
) -> Farm:
    farm = db.query(Farm).filter(Farm.id == farm_id).first()
    if farm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farm not found.")

    required_role = min_role or ("editor" if write else "viewer")
    effective_role = get_farm_effective_role(db, farm, user)
    if effective_role is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this farm.")
    if FARM_ROLE_RANK.get(effective_role, 0) < FARM_ROLE_RANK.get(required_role, 1):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Insufficient farm permission: requires '{required_role}' role.",
        )
    return farm


def get_accessible_field(
    db: Session,
    field_id: str,
    user: User,
    *,
    write: bool = False,
    min_role: str | None = None,
) -> AgriculturalField:
    field = db.query(AgriculturalField).filter(AgriculturalField.id == field_id).first()
    if field is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agricultural field not found.")
    get_accessible_farm(db, field.farm_id, user, write=write, min_role=min_role)
    return field


def get_accessible_image(
    db: Session,
    image_id: str,
    user: User,
    *,
    write: bool = False,
    min_role: str | None = None,
) -> SatelliteImageMetadata:
    img = db.query(SatelliteImageMetadata).filter(SatelliteImageMetadata.id == image_id).first()
    if img is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Satellite image not found.")
    get_accessible_field(db, img.field_id, user, write=write, min_role=min_role)
    return img


def get_accessible_job(
    db: Session,
    job_id: str,
    user: User,
) -> ImageProcessingJob:
    job = db.query(ImageProcessingJob).filter(ImageProcessingJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processing job not found.")
    get_accessible_field(db, job.field_id, user, write=False)
    return job
