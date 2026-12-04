from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.api.routes.auth import _to_user_public
from app.core.config import get_settings
from app.core.database import engine, get_db
from app.core.storage import storage_service
from app.geospatial.raster_io import RASTERIO_AVAILABLE
from app.ml.segmentation import TORCH_AVAILABLE
from app.models.governance import AuditLog
from app.models.user import Role, User
from app.schemas.admin import AuditLogResponse, RoleResponse, SystemHealthResponse
from app.schemas.auth import AdminUserUpdateRequest, UserPublic
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/admin", tags=["Administration"])


@router.get("/users", response_model=list[UserPublic])
def list_users(
    current_user: User = Depends(require_permission("admin:users")),
    db: Session = Depends(get_db),
) -> list[UserPublic]:
    users = db.query(User).order_by(User.created_at.desc()).all()
    return [_to_user_public(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserPublic)
def update_user_admin(
    user_id: str,
    payload: AdminUserUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission("admin:users")),
    db: Session = Depends(get_db),
) -> UserPublic:
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if payload.role_name is not None:
        role = db.query(Role).filter(Role.name == payload.role_name).first()
        if role is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
        target.role_id = role.id
    if payload.is_active is not None:
        if target.id == current_user.id and not payload.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own admin account.")
        target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    record_audit_log(
        db,
        action="admin.user_updated",
        resource_type="user",
        resource_id=target.id,
        user_id=current_user.id,
        details=payload.model_dump(exclude_none=True),
        request=request,
    )
    return _to_user_public(target)


@router.get("/roles", response_model=list[RoleResponse])
def list_roles(
    current_user: User = Depends(require_permission("admin:users")),
    db: Session = Depends(get_db),
) -> list[RoleResponse]:
    roles = db.query(Role).order_by(Role.name.asc()).all()
    return [
        RoleResponse(
            id=r.id,
            name=r.name,
            description=r.description,
            permissions=[p.code for p in r.permissions],
        )
        for r in roles
    ]


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_permission("admin:audit")),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    user_emails = {u.id: u.email for u in db.query(User.id, User.email).all()}
    return [
        AuditLogResponse(
            id=log.id,
            user_id=log.user_id,
            user_email=user_emails.get(log.user_id) if log.user_id else None,
            action=log.action,
            resource_type=log.resource_type,
            resource_id=log.resource_id,
            ip_address=log.ip_address,
            status=log.status,
            details_json=log.details_json,
            created_at=log.created_at,
        )
        for log in logs
    ]


@router.get("/health", response_model=SystemHealthResponse)
def system_health(
    current_user: User = Depends(require_permission("admin:health")),
    db: Session = Depends(get_db),
) -> SystemHealthResponse:
    settings = get_settings()
    weights_loaded = settings.resolved_unet_weights_path.exists()

    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    storage_ok = True
    try:
        storage_service.ensure_bucket()
    except Exception:
        storage_ok = False

    redis_ok: bool | None = None
    if settings.task_backend == "celery":
        try:
            import redis

            client = redis.from_url(settings.celery_broker_url, socket_connect_timeout=2)
            redis_ok = bool(client.ping())
        except Exception:
            redis_ok = False

    overall = "healthy" if (db_ok and storage_ok and (redis_ok is not False)) else "degraded"
    return SystemHealthResponse(
        status=overall,
        app_env=settings.app_env,
        database_dialect=engine.dialect.name,
        postgis_enabled=engine.dialect.name == "postgresql",
        storage_backend=settings.storage_backend,
        task_backend=settings.task_backend,
        ml_runtime="pytorch" if TORCH_AVAILABLE else "numpy_fallback",
        ml_weights_loaded=weights_loaded,
        raster_backend="rasterio" if RASTERIO_AVAILABLE else "tifffile_fallback",
        database_connected=db_ok,
        storage_connected=storage_ok,
        redis_connected=redis_ok,
        timestamp=datetime.now(UTC),
    )
