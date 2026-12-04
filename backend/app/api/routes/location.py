from __future__ import annotations

from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, Request
from shapely.geometry import Point, shape
from shapely.ops import nearest_points
from sqlalchemy.orm import Session

from app.api.deps import accessible_farm_ids, get_current_user
from app.core.database import get_db
from app.core.logging import logger
from app.core.rate_limit import rate_limiter
from app.geospatial.area import geodesic_distance_meters
from app.models.analysis import NDVIAnalysisResult
from app.models.farm import AgriculturalField
from app.models.user import User
from app.schemas.location import (
    LocationDetectRequest,
    LocationDetectResponse,
    NearbyFieldMatch,
    ReverseGeocodeInfo,
)
from app.services.audit_service import record_audit_log

router = APIRouter(prefix="/location", tags=["Location & Geolocation"])


def _reverse_geocode(latitude: float, longitude: float) -> ReverseGeocodeInfo | None:
    """Best-effort reverse geocoding via Nominatim without blocking core detection."""
    try:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "format": "jsonv2",
                    "lat": f"{latitude:.6f}",
                    "lon": f"{longitude:.6f}",
                    "zoom": 14,
                    "addressdetails": 1,
                },
                headers={"User-Agent": "CropSight-AgriIntelligence/1.0", "Accept": "application/json"},
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            display_name = data.get("display_name")
            if not display_name:
                return None
            addr = data.get("address") or {}
            locality = addr.get("village") or addr.get("town") or addr.get("city") or addr.get("suburb")
            region = addr.get("state_district") or addr.get("county") or addr.get("state")
            return ReverseGeocodeInfo(
                display_name=str(display_name),
                locality=str(locality) if locality else None,
                region=str(region) if region else None,
                country=str(addr["country"]) if addr.get("country") else None,
                source="nominatim",
            )
    except (httpx.HTTPError, ValueError):
        return None


@router.post("/detect", response_model=LocationDetectResponse)
def detect_user_location(
    payload: LocationDetectRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LocationDetectResponse:
    """Resolve user GPS coordinates against accessible farm fields and reverse-geocode locality."""
    rate_limiter.check(f"location_detect:{current_user.id}", max_requests=30, window_seconds=60)

    user_point = Point(payload.longitude, payload.latitude)
    allowed_farms = accessible_farm_ids(db, current_user)
    matches: list[NearbyFieldMatch] = []

    if allowed_farms:
        fields = (
            db.query(AgriculturalField)
            .filter(AgriculturalField.farm_id.in_(allowed_farms))
            .all()
        )
        for field in fields:
            try:
                geom = shape(field.boundary)
                if geom.is_empty:
                    continue
                inside = bool(geom.covers(user_point))
                if inside:
                    dist_m = 0.0
                else:
                    nearest_geom_pt = nearest_points(geom, user_point)[0]
                    dist_m = geodesic_distance_meters(
                        payload.longitude,
                        payload.latitude,
                        nearest_geom_pt.x,
                        nearest_geom_pt.y,
                    )
            except Exception as exc:
                logger.warning("Skipping field %s geometry during location detection: %s", field.id, exc)
                continue

            latest_ndvi = (
                db.query(NDVIAnalysisResult)
                .filter(
                    NDVIAnalysisResult.field_id == field.id,
                    NDVIAnalysisResult.is_available.is_(True),
                )
                .order_by(NDVIAnalysisResult.created_at.desc())
                .first()
            )
            matches.append(
                NearbyFieldMatch(
                    field_id=field.id,
                    farm_id=field.farm_id,
                    field_name=field.name,
                    farm_name=field.farm.name if field.farm else None,
                    crop_type=field.crop_type,
                    area_ha=field.area_ha,
                    inside_boundary=inside,
                    distance_m=dist_m,
                    latest_ndvi=latest_ndvi.mean_ndvi if latest_ndvi else None,
                )
            )

    matches.sort(key=lambda item: (0 if item.inside_boundary else 1, item.distance_m))
    containing_fields = [item for item in matches if item.inside_boundary]
    nearby_fields = matches[:5]
    nearest_field = nearby_fields[0] if nearby_fields else None
    reverse_info = _reverse_geocode(payload.latitude, payload.longitude)

    record_audit_log(
        db,
        action="location.detected",
        resource_type="location",
        user_id=current_user.id,
        details={
            "latitude": round(payload.latitude, 6),
            "longitude": round(payload.longitude, 6),
            "accuracy_m": payload.accuracy,
            "containing_field_count": len(containing_fields),
            "nearest_field_id": nearest_field.field_id if nearest_field else None,
        },
        request=request,
    )

    return LocationDetectResponse(
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy,
        point_geojson={"type": "Point", "coordinates": [payload.longitude, payload.latitude]},
        containing_fields=containing_fields,
        nearest_field=nearest_field,
        nearby_fields=nearby_fields,
        reverse_geocode=reverse_info,
        detected_at=datetime.now(UTC),
    )
