from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import (
    accessible_farm_ids,
    get_accessible_farm,
    get_current_user,
    get_farm_effective_role,
    require_permission,
)
from app.core.database import get_db
from app.geospatial.area import polygon_area_hectares
from app.models.farm import AgriculturalField, Farm
from app.models.user import User
from app.schemas.farm import FarmCreateRequest, FarmResponse, FarmUpdateRequest
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/farms", tags=["Farms"])


def _farm_to_response(db: Session, farm: Farm, user: User) -> FarmResponse:
    field_count = db.query(AgriculturalField).filter(AgriculturalField.farm_id == farm.id).count()
    return FarmResponse(
        id=farm.id,
        owner_id=farm.owner_id,
        name=farm.name,
        region=farm.region,
        country=farm.country,
        description=farm.description,
        boundary=farm.boundary,
        total_area_ha=farm.total_area_ha,
        field_count=field_count,
        access_role=get_farm_effective_role(db, farm, user) or "viewer",
        is_demo=farm.is_demo,
        created_at=farm.created_at,
        updated_at=farm.updated_at,
    )


@router.get("", response_model=list[FarmResponse])
def list_farms(
    search: str | None = Query(default=None, max_length=100),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FarmResponse]:
    farm_ids = accessible_farm_ids(db, current_user)
    if not farm_ids:
        return []
    query = db.query(Farm).filter(Farm.id.in_(farm_ids))
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(or_(Farm.name.ilike(pattern), Farm.region.ilike(pattern)))
    farms = query.order_by(Farm.created_at.desc()).offset(skip).limit(limit).all()
    return [_farm_to_response(db, farm, current_user) for farm in farms]


@router.post("", response_model=FarmResponse, status_code=status.HTTP_201_CREATED)
def create_farm(
    payload: FarmCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> FarmResponse:
    area_ha = polygon_area_hectares(payload.boundary) if payload.boundary else 0.0
    farm = Farm(
        owner_id=current_user.id,
        name=payload.name.strip(),
        region=payload.region.strip(),
        country=payload.country.strip(),
        description=payload.description.strip() if payload.description else None,
        boundary=payload.boundary,
        total_area_ha=area_ha,
        is_demo=False,
    )
    db.add(farm)
    db.commit()
    db.refresh(farm)
    record_audit_log(
        db,
        action="farm.created",
        resource_type="farm",
        resource_id=farm.id,
        user_id=current_user.id,
        request=request,
    )
    return _farm_to_response(db, farm, current_user)


@router.get("/{farm_id}", response_model=FarmResponse)
def get_farm(
    farm_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FarmResponse:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="viewer")
    return _farm_to_response(db, farm, current_user)


@router.patch("/{farm_id}", response_model=FarmResponse)
def update_farm(
    farm_id: str,
    payload: FarmUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> FarmResponse:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="editor")
    if payload.name is not None:
        farm.name = payload.name.strip()
    if payload.region is not None:
        farm.region = payload.region.strip()
    if payload.country is not None:
        farm.country = payload.country.strip()
    if payload.description is not None:
        farm.description = payload.description.strip()
    if payload.boundary is not None:
        farm.boundary = payload.boundary
        farm.total_area_ha = polygon_area_hectares(payload.boundary)
    db.commit()
    db.refresh(farm)
    record_audit_log(
        db,
        action="farm.updated",
        resource_type="farm",
        resource_id=farm.id,
        user_id=current_user.id,
        request=request,
    )
    return _farm_to_response(db, farm, current_user)


@router.delete("/{farm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_farm(
    farm_id: str,
    request: Request,
    current_user: User = Depends(require_permission("farms:write")),
    db: Session = Depends(get_db),
) -> None:
    farm = get_accessible_farm(db, farm_id, current_user, min_role="owner")
    db.delete(farm)
    db.commit()
    record_audit_log(
        db,
        action="farm.deleted",
        resource_type="farm",
        resource_id=farm_id,
        user_id=current_user.id,
        request=request,
    )
