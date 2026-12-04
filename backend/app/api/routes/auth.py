from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import client_ip_from_request, rate_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_csrf_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import RefreshToken, Role, User
from app.schemas.auth import (
    AuthSessionResponse,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
)
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_public(user: User) -> UserPublic:
    return UserPublic(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        organization=user.organization,
        role_name=user.role.name,
        permissions=[p.code for p in user.role.permissions],
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def _issue_session_cookies(response: Response, db: Session, user: User) -> tuple[str, str]:
    settings = get_settings()
    perms = [p.code for p in user.role.permissions]
    access_token = create_access_token(user.id, user.role.name, perms)
    refresh_token, refresh_exp = create_refresh_token(user.id)
    csrf_token = generate_csrf_token()

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_exp,
        )
    )
    db.commit()

    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/auth",
    )
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/",
    )
    return access_token, csrf_token


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserRegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    rate_limiter.check(f"register:{client_ip_from_request(request)}", max_requests=10, window_seconds=300)

    normalized_email = payload.email.lower().strip()
    if db.query(User).filter(User.email == normalized_email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    analyst_role = db.query(Role).filter(Role.name == "analyst").first()
    if analyst_role is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Default role not initialized.")

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        organization=payload.organization.strip() if payload.organization else None,
        password_hash=hash_password(payload.password),
        role_id=analyst_role.id,
        is_active=True,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    access_token, csrf_token = _issue_session_cookies(response, db, user)
    record_audit_log(
        db,
        action="user.register",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        request=request,
    )
    return AuthSessionResponse(user=_to_user_public(user), csrf_token=csrf_token, access_token=access_token)


@router.post("/login", response_model=AuthSessionResponse)
def login(
    payload: UserLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    ip = client_ip_from_request(request)
    rate_limiter.check(f"login:{ip}", max_requests=20, window_seconds=300)

    normalized_email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == normalized_email).first()
    now = datetime.now(UTC)

    if user is not None and user.locked_until is not None:
        locked_until = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=UTC)
        if locked_until > now:
            record_audit_log(
                db,
                action="user.login_locked",
                resource_type="user",
                resource_id=user.id,
                user_id=user.id,
                status="denied",
                request=request,
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
            )

    if user is None or not verify_password(payload.password, user.password_hash):
        if user is not None:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=10)
            db.commit()
        record_audit_log(
            db,
            action="user.login_failed",
            resource_type="user",
            resource_id=user.id if user else None,
            status="denied",
            details={"email": normalized_email},
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()

    access_token, csrf_token = _issue_session_cookies(response, db, user)
    record_audit_log(
        db,
        action="user.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        request=request,
    )
    return AuthSessionResponse(user=_to_user_public(user), csrf_token=csrf_token, access_token=access_token)


@router.post("/refresh", response_model=AuthSessionResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    raw_refresh = request.cookies.get("refresh_token")
    if not raw_refresh:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token missing.")

    try:
        payload = decode_token(raw_refresh, expected_type="refresh")
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token.") from exc

    token_rec = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(raw_refresh), RefreshToken.revoked.is_(False))
        .first()
    )
    if token_rec is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked.")

    now = datetime.now(UTC)
    exp = token_rec.expires_at if token_rec.expires_at.tzinfo else token_rec.expires_at.replace(tzinfo=UTC)
    if exp < now:
        token_rec.revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.query(User).filter(User.id == payload.get("sub")).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive.")

    token_rec.revoked = True
    db.commit()

    access_token, csrf_token = _issue_session_cookies(response, db, user)
    return AuthSessionResponse(user=_to_user_public(user), csrf_token=csrf_token, access_token=access_token)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    raw_refresh = request.cookies.get("refresh_token")
    if raw_refresh:
        rec = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw_refresh)).first()
        if rec is not None:
            rec.revoked = True
            db.commit()

    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/api/auth")
    response.delete_cookie("csrf_token", path="/")
    return {"message": "Signed out cleanly."}


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str | None]:
    rate_limiter.check(f"forgot:{client_ip_from_request(request)}", max_requests=8, window_seconds=300)
    settings = get_settings()
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    dev_preview_token: str | None = None

    if user is not None and user.is_active:
        raw_token = secrets.token_urlsafe(32)
        user.password_reset_token_hash = hash_token(raw_token)
        user.password_reset_expires_at = datetime.now(UTC) + timedelta(minutes=30)
        db.commit()
        record_audit_log(
            db,
            action="user.password_reset_requested",
            resource_type="user",
            resource_id=user.id,
            user_id=user.id,
            request=request,
        )
        if settings.app_env != "production":
            dev_preview_token = raw_token

    return {
        "message": "If an account exists for this email, password reset instructions have been issued.",
        "dev_reset_token": dev_preview_token,
    }


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    token_digest = hash_token(payload.token)
    user = db.query(User).filter(User.password_reset_token_hash == token_digest).first()
    now = datetime.now(UTC)
    if user is None or user.password_reset_expires_at is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token.")

    exp = (
        user.password_reset_expires_at
        if user.password_reset_expires_at.tzinfo
        else user.password_reset_expires_at.replace(tzinfo=UTC)
    )
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired.")

    user.password_hash = hash_password(payload.new_password)
    user.password_reset_token_hash = None
    user.password_reset_expires_at = None
    user.failed_login_attempts = 0
    user.locked_until = None
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id).update({"revoked": True})
    db.commit()

    record_audit_log(
        db,
        action="user.password_reset_completed",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        request=request,
    )
    return {"message": "Password updated successfully."}


@router.get("/me", response_model=AuthSessionResponse)
def get_me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
) -> AuthSessionResponse:
    settings = get_settings()
    csrf_token = request.cookies.get("csrf_token") or generate_csrf_token()
    if not request.cookies.get("csrf_token"):
        response.set_cookie(
            key="csrf_token",
            value=csrf_token,
            httponly=False,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            max_age=settings.refresh_token_expire_days * 86400,
            path="/",
        )
    return AuthSessionResponse(user=_to_user_public(current_user), csrf_token=csrf_token)
