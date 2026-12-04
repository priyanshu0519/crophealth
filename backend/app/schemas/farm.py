from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from shapely.geometry import shape


def _validate_polygon_geojson(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Boundary must be a valid GeoJSON Polygon or MultiPolygon.")
    geom = shape(value)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("Boundary geometry is invalid or self-intersecting.")
    minx, miny, maxx, maxy = geom.bounds
    if not (-180 <= minx <= 180 and -180 <= maxx <= 180 and -90 <= miny <= 90 and -90 <= maxy <= 90):
        raise ValueError("Boundary coordinates must be valid WGS84 longitude/latitude degrees.")
    return value


class FarmCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    region: str = Field(min_length=2, max_length=120)
    country: str = Field(default="India", min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    boundary: dict[str, Any] | None = None

    @field_validator("boundary")
    @classmethod
    def check_boundary(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return _validate_polygon_geojson(value)


class FarmUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    region: str | None = Field(default=None, min_length=2, max_length=120)
    country: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    boundary: dict[str, Any] | None = None

    @field_validator("boundary")
    @classmethod
    def check_boundary(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return _validate_polygon_geojson(value)


class FarmResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    region: str
    country: str
    description: str | None
    boundary: dict[str, Any] | None
    total_area_ha: float
    field_count: int = 0
    access_role: str = "owner"
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class FieldCreateRequest(BaseModel):
    farm_id: str
    name: str = Field(min_length=2, max_length=150)
    crop_type: str = Field(min_length=2, max_length=100)
    planting_date: date | None = None
    boundary: dict[str, Any]
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("boundary")
    @classmethod
    def check_boundary(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_polygon_geojson(value)


class FieldUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    crop_type: str | None = Field(default=None, min_length=2, max_length=100)
    planting_date: date | None = None
    boundary: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("boundary")
    @classmethod
    def check_boundary(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return _validate_polygon_geojson(value)


class FieldResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    farm_id: str
    farm_name: str | None = None
    name: str
    crop_type: str
    planting_date: date | None
    boundary: dict[str, Any]
    area_ha: float
    crs_epsg: int
    notes: str | None
    is_demo: bool
    latest_ndvi: float | None = None
    latest_affected_pct: float | None = None
    created_at: datetime
    updated_at: datetime


class FarmShareCreateRequest(BaseModel):
    user_email: EmailStr
    role: Literal["viewer", "analyst", "editor", "owner"] = "viewer"


class FarmShareResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    farm_id: str
    user_id: str
    user_email: str
    user_name: str
    role: str
    created_at: datetime
    updated_at: datetime


class PublicShareLinkCreateRequest(BaseModel):
    report_id: str | None = None
    label: str | None = Field(default=None, max_length=120)
    expires_in_days: int | None = Field(default=30, ge=1, le=365)


class PublicShareLinkResponse(BaseModel):
    id: str
    farm_id: str
    report_id: str | None
    token_prefix: str
    label: str | None
    is_active: bool
    expires_at: datetime | None
    created_at: datetime
    share_token: str | None = None


class PublicSharedViewResponse(BaseModel):
    farm_name: str
    region: str
    country: str
    total_area_ha: float
    label: str | None
    generated_at: datetime
    expires_at: datetime | None
    fields: list[dict[str, Any]]
    reports: list[dict[str, Any]]
    disclaimer: str
