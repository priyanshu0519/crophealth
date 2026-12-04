from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_accessible_farm, get_current_user
from app.core.database import get_db
from app.core.security import hash_token
from app.models.analysis import CropHealthReport, NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField, Farm, FarmShare, PublicShareLink
from app.models.user import User
from app.schemas.farm import (
    FarmShareCreateRequest,
    FarmShareResponse,
    PublicSharedViewResponse,
    PublicShareLinkCreateRequest,
    PublicShareLinkResponse,
)
from app.services.audit_service import create_notification, record_audit_log

router = APIRouter(tags=["Farm Sharing & Public Links"])


def _share_to_response(db: Session, share: FarmShare) -> FarmShareResponse:
    target_user = db.query(User).filter(User.id == share.user_id).first()
    return FarmShareResponse(
        id=share.id,
        farm_id=share.farm_id,
        user_id=share.user_id,
        user_email=target_user.email if target_user else "unknown",
        user_name=target_user.full_name if target_user else "Unknown User",
        role=share.role,
        created_at=share.created_at,
        updated_at=share.updated_at,
    )


@router.get("/farms/{farm_id}/shares", response_model=list[FarmShareResponse])
def list_farm_shares(
    farm_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FarmShareResponse]:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    shares = (
        db.query(FarmShare)
        .filter(FarmShare.farm_id == farm.id)
        .order_by(FarmShare.created_at.desc())
        .all()
    )
    return [_share_to_response(db, s) for s in shares]


@router.post("/farms/{farm_id}/shares", response_model=FarmShareResponse, status_code=status.HTTP_201_CREATED)
def upsert_farm_share(
    farm_id: str,
    payload: FarmShareCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FarmShareResponse:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    target_email = payload.user_email.lower().strip()
    target_user = db.query(User).filter(User.email == target_email, User.is_active.is_(True)).first()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active CropSight account found for that email address.",
        )
    if target_user.id == farm.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The primary farm owner already has full owner permissions.",
        )

    existing = (
        db.query(FarmShare)
        .filter(FarmShare.farm_id == farm.id, FarmShare.user_id == target_user.id)
        .first()
    )
    if existing is not None:
        existing.role = payload.role
        existing.granted_by_id = current_user.id
        db.commit()
        db.refresh(existing)
        share = existing
    else:
        share = FarmShare(
            farm_id=farm.id,
            user_id=target_user.id,
            role=payload.role,
            granted_by_id=current_user.id,
        )
        db.add(share)
        db.commit()
        db.refresh(share)

    create_notification(
        db,
        user_id=target_user.id,
        title=f"Farm shared with you: {farm.name}",
        message=f"You have been granted '{payload.role}' access to {farm.name}.",
        severity="info",
        related_entity_type="farm",
        related_entity_id=farm.id,
    )
    record_audit_log(
        db,
        action="farm.share_granted",
        resource_type="farm_share",
        resource_id=share.id,
        user_id=current_user.id,
        details={"farm_id": farm.id, "target_user_id": target_user.id, "role": payload.role},
        request=request,
    )
    return _share_to_response(db, share)


@router.delete("/farms/{farm_id}/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_farm_share(
    farm_id: str,
    share_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    share = (
        db.query(FarmShare)
        .filter(FarmShare.id == share_id, FarmShare.farm_id == farm.id)
        .first()
    )
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Farm share record not found.")

    target_user_id = share.user_id
    db.delete(share)
    db.commit()
    record_audit_log(
        db,
        action="farm.share_revoked",
        resource_type="farm_share",
        resource_id=share_id,
        user_id=current_user.id,
        details={"farm_id": farm.id, "revoked_user_id": target_user_id},
        request=request,
    )


@router.get("/farms/{farm_id}/public-links", response_model=list[PublicShareLinkResponse])
def list_public_share_links(
    farm_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PublicShareLinkResponse]:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    links = (
        db.query(PublicShareLink)
        .filter(PublicShareLink.farm_id == farm.id)
        .order_by(PublicShareLink.created_at.desc())
        .all()
    )
    return [
        PublicShareLinkResponse(
            id=lnk.id,
            farm_id=lnk.farm_id,
            report_id=lnk.report_id,
            token_prefix=lnk.token_prefix,
            label=lnk.label,
            is_active=lnk.is_active,
            expires_at=lnk.expires_at,
            created_at=lnk.created_at,
            share_token=None,
        )
        for lnk in links
    ]


@router.post("/farms/{farm_id}/public-links", response_model=PublicShareLinkResponse, status_code=status.HTTP_201_CREATED)
def create_public_share_link(
    farm_id: str,
    payload: PublicShareLinkCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicShareLinkResponse:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")

    if payload.report_id:
        report = (
            db.query(CropHealthReport)
            .join(AgriculturalField, CropHealthReport.field_id == AgriculturalField.id)
            .filter(CropHealthReport.id == payload.report_id, AgriculturalField.farm_id == farm.id)
            .first()
        )
        if report is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report does not belong to this farm.")

    raw_token = secrets.token_urlsafe(32)
    expires_at = (
        datetime.now(UTC) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    link = PublicShareLink(
        farm_id=farm.id,
        report_id=payload.report_id,
        token_hash=hash_token(raw_token),
        token_prefix=raw_token[:10],
        label=payload.label.strip() if payload.label else None,
        created_by_id=current_user.id,
        expires_at=expires_at,
        is_active=True,
    )
    db.add(link)
    db.commit()
    db.refresh(link)

    record_audit_log(
        db,
        action="farm.public_link_created",
        resource_type="public_share_link",
        resource_id=link.id,
        user_id=current_user.id,
        details={"farm_id": farm.id, "report_id": payload.report_id, "expires_in_days": payload.expires_in_days},
        request=request,
    )
    return PublicShareLinkResponse(
        id=link.id,
        farm_id=link.farm_id,
        report_id=link.report_id,
        token_prefix=link.token_prefix,
        label=link.label,
        is_active=link.is_active,
        expires_at=link.expires_at,
        created_at=link.created_at,
        share_token=raw_token,
    )


@router.delete("/farms/{farm_id}/public-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_public_share_link(
    farm_id: str,
    link_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    link = (
        db.query(PublicShareLink)
        .filter(PublicShareLink.id == link_id, PublicShareLink.farm_id == farm.id)
        .first()
    )
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Public share link not found.")
    link.is_active = False
    db.commit()
    record_audit_log(
        db,
        action="farm.public_link_revoked",
        resource_type="public_share_link",
        resource_id=link.id,
        user_id=current_user.id,
        details={"farm_id": farm.id},
        request=request,
    )


@router.get("/public/shared/{token}", response_model=PublicSharedViewResponse)
def get_public_shared_report(
    token: str,
    db: Session = Depends(get_db),
) -> PublicSharedViewResponse:
    """Sanitized public read-only view; never exposes private owner PII."""
    token_digest = hash_token(token.strip())
    link = db.query(PublicShareLink).filter(PublicShareLink.token_hash == token_digest).first()
    if link is None or not link.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared link is invalid or has been revoked.")

    now = datetime.now(UTC)
    if link.expires_at is not None:
        exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=UTC)
        if exp < now:
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Shared link has expired.")

    farm = db.query(Farm).filter(Farm.id == link.farm_id).first()
    if farm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared farm no longer exists.")

    fields = db.query(AgriculturalField).filter(AgriculturalField.farm_id == farm.id).all()
    field_summaries: list[dict[str, Any]] = []
    for fld in fields:
        latest_ndvi = (
            db.query(NDVIAnalysisResult)
            .filter(NDVIAnalysisResult.field_id == fld.id, NDVIAnalysisResult.is_available.is_(True))
            .order_by(NDVIAnalysisResult.created_at.desc())
            .first()
        )
        latest_seg = (
            db.query(SegmentationResult)
            .filter(SegmentationResult.field_id == fld.id)
            .order_by(SegmentationResult.created_at.desc())
            .first()
        )
        field_summaries.append(
            {
                "name": fld.name,
                "crop_type": fld.crop_type,
                "planting_date": fld.planting_date.isoformat() if fld.planting_date else None,
                "area_ha": fld.area_ha,
                "boundary": fld.boundary,
                "latest_ndvi": latest_ndvi.mean_ndvi if latest_ndvi else None,
                "healthy_area_ha": latest_seg.healthy_area_ha if latest_seg else (latest_ndvi.healthy_area_ha if latest_ndvi else None),
                "affected_area_ha": latest_seg.affected_area_ha if latest_seg else None,
                "affected_pct": latest_seg.affected_pct if latest_seg else None,
            }
        )

    rep_query = (
        db.query(CropHealthReport, AgriculturalField)
        .join(AgriculturalField, CropHealthReport.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id == farm.id)
    )
    if link.report_id:
        rep_query = rep_query.filter(CropHealthReport.id == link.report_id)
    rep_rows = rep_query.order_by(CropHealthReport.created_at.desc()).limit(10).all()

    return PublicSharedViewResponse(
        farm_name=farm.name,
        region=farm.region,
        country=farm.country,
        total_area_ha=farm.total_area_ha,
        label=link.label,
        generated_at=link.created_at,
        expires_at=link.expires_at,
        fields=field_summaries,
        reports=[
            {
                "title": rep.title,
                "field_name": fld.name,
                "health_status": rep.health_status,
                "ndvi_mean": rep.ndvi_mean,
                "affected_pct": rep.affected_pct,
                "summary_text": rep.summary_text,
                "created_at": rep.created_at.isoformat(),
            }
            for rep, fld in rep_rows
        ],
        disclaimer=(
            "Read-only CropSight shared screening summary. Satellite vegetation stress indicators and segmentation "
            "outputs require in-field agronomic verification and do not constitute pathogen diagnosis."
        ),
    )
