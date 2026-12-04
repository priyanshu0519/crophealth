from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LocationDetectRequest(BaseModel):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: float | None = Field(default=None, ge=0.0, le=1_000_000.0)


class NearbyFieldMatch(BaseModel):
    field_id: str
    farm_id: str
    field_name: str
    farm_name: str | None = None
    crop_type: str
    area_ha: float
    inside_boundary: bool
    distance_m: float
    latest_ndvi: float | None = None


class ReverseGeocodeInfo(BaseModel):
    display_name: str
    locality: str | None = None
    region: str | None = None
    country: str | None = None
    source: str = "nominatim"


class LocationDetectResponse(BaseModel):
    latitude: float
    longitude: float
    accuracy_m: float | None = None
    point_geojson: dict[str, Any]
    containing_fields: list[NearbyFieldMatch]
    nearest_field: NearbyFieldMatch | None = None
    nearby_fields: list[NearbyFieldMatch]
    reverse_geocode: ReverseGeocodeInfo | None = None
    detected_at: datetime
