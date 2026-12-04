from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    accessible_farm_ids,
    get_accessible_farm,
    get_accessible_field,
    get_current_user,
    require_permission,
)
from app.core.database import get_db
from app.geospatial.area import polygon_area_hectares
from app.models.analysis import NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField, Farm
from app.models.user import User
from app.schemas.farm import FieldCreateRequest, FieldResponse, FieldUpdateRequest
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/fields", tags=["Agricultural Fields"])


def _field_to_response(db: Session, field: AgriculturalField) -> FieldResponse:
    latest_ndvi = (
        db.query(NDVIAnalysisResult)
        .filter(NDVIAnalysisResult.field_id == field.id, NDVIAnalysisResult.is_available.is_(True))
        .order_by(NDVIAnalysisResult.created_at.desc())
        .first()
    )
    latest_seg = (
        db.query(SegmentationResult)
        .filter(SegmentationResult.field_id == field.id)
        .order_by(SegmentationResult.created_at.desc())
        .first()
    )
    return FieldResponse(
        id=field.id,
        farm_id=field.farm_id,
        farm_name=field.farm.name if field.farm else None,
        name=field.name,
        crop_type=field.crop_type,
        planting_date=field.planting_date,
        boundary=field.boundary,
        area_ha=field.area_ha,
        crs_epsg=field.crs_epsg,
        notes=field.notes,
        is_demo=field.is_demo,
        latest_ndvi=latest_ndvi.mean_ndvi if latest_ndvi else None,
        latest_affected_pct=latest_seg.affected_pct if latest_seg else None,
        created_at=field.created_at,
        updated_at=field.updated_at,
    )


def _sync_farm_area(db: Session, farm: Farm) -> None:
    fields = db.query(AgriculturalField).filter(AgriculturalField.farm_id == farm.id).all()
    if fields and farm.boundary is None:
        farm.total_area_ha = round(sum(f.area_ha for f in fields), 4)
        db.commit()


@router.get("", response_model=list[FieldResponse])
def list_fields(
    farm_id: str | None = Query(default=None),
    crop_type: str | None = Query(default=None, max_length=100),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FieldResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = db.query(AgriculturalField).filter(AgriculturalField.farm_id.in_(allowed_farms))
    if farm_id:
        query = query.filter(AgriculturalField.farm_id == farm_id)
    if crop_type:
        query = query.filter(AgriculturalField.crop_type.ilike(f"%{crop_type.strip()}%"))
    fields = query.order_by(AgriculturalField.created_at.desc()).offset(skip).limit(limit).all()
    return [_field_to_response(db, field) for field in fields]


@router.post("", response_model=FieldResponse, status_code=status.HTTP_201_CREATED)
def create_field(
    payload: FieldCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> FieldResponse:
    farm = get_accessible_farm(db, payload.farm_id, current_user, min_role="editor")
    area_ha = polygon_area_hectares(payload.boundary)
    field = AgriculturalField(
        farm_id=farm.id,
        name=payload.name.strip(),
        crop_type=payload.crop_type.strip(),
        planting_date=payload.planting_date,
        boundary=payload.boundary,
        area_ha=area_ha,
        crs_epsg=4326,
        notes=payload.notes.strip() if payload.notes else None,
        is_demo=False,
    )
    db.add(field)
    db.commit()
    db.refresh(field)
    _sync_farm_area(db, farm)
    record_audit_log(
        db,
        action="field.created",
        resource_type="field",
        resource_id=field.id,
        user_id=current_user.id,
        request=request,
    )
    return _field_to_response(db, field)


@router.get("/{field_id}", response_model=FieldResponse)
def get_field(
    field_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FieldResponse:
    field = get_accessible_field(db, field_id, current_user, write=False)
    return _field_to_response(db, field)


@router.patch("/{field_id}", response_model=FieldResponse)
def update_field(
    field_id: str,
    payload: FieldUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> FieldResponse:
    field = get_accessible_field(db, field_id, current_user, min_role="editor")
    if payload.name is not None:
        field.name = payload.name.strip()
    if payload.crop_type is not None:
        field.crop_type = payload.crop_type.strip()
    if payload.planting_date is not None:
        field.planting_date = payload.planting_date
    if payload.notes is not None:
        field.notes = payload.notes.strip()
    if payload.boundary is not None:
        field.boundary = payload.boundary
        field.area_ha = polygon_area_hectares(payload.boundary)
    db.commit()
    db.refresh(field)
    record_audit_log(
        db,
        action="field.updated",
        resource_type="field",
        resource_id=field.id,
        user_id=current_user.id,
        request=request,
    )
    return _field_to_response(db, field)


@router.delete("/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(
    field_id: str,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> None:
    field = get_accessible_field(db, field_id, current_user, min_role="editor")
    db.delete(field)
    db.commit()
    record_audit_log(
        db,
        action="field.deleted",
        resource_type="field",
        resource_id=field_id,
        user_id=current_user.id,
        request=request,
    )
