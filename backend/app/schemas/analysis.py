from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SatelliteImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    field_id: str
    field_name: str | None = None
    uploaded_by_id: str | None
    original_filename: str
    file_size_bytes: int
    sha256_checksum: str
    mime_type: str
    source_sensor: str
    acquisition_mode: str = "manual_upload"
    stac_collection: str | None = None
    stac_item_id: str | None = None
    source_assets_json: dict[str, Any] = Field(default_factory=dict)
    acquisition_date: date
    crs_epsg: int | None
    width_px: int
    height_px: int
    band_count: int
    band_mapping_json: dict[str, Any]
    nodata_value: float | None
    cloud_cover_pct: float | None
    bounds_geojson: dict[str, Any] | None
    true_color_preview_url: str | None = None
    false_color_preview_url: str | None = None
    true_color_tile_url: str | None = None
    false_color_tile_url: str | None = None
    tile_minzoom: int = 0
    tile_maxzoom: int = 16
    upload_status: str
    validation_notes: str | None
    is_demo: bool
    created_at: datetime


class ProcessingJobCreateRequest(BaseModel):
    satellite_image_id: str
    red_band: int | None = Field(default=None, ge=1, le=16)
    nir_band: int | None = Field(default=None, ge=1, le=16)
    green_band: int | None = Field(default=None, ge=1, le=16)
    blue_band: int | None = Field(default=None, ge=1, le=16)
    ndvi_stress_threshold: float = Field(default=0.35, ge=-0.5, le=0.8)
    min_component_pixels: int = Field(default=16, ge=1, le=5000)
    run_segmentation: bool = True


class ProcessingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    satellite_image_id: str
    field_id: str
    field_name: str | None = None
    status: str
    progress_pct: int
    current_stage: str
    config_json: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class NDVIResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: str
    field_id: str
    field_name: str | None = None
    satellite_image_id: str
    acquisition_date: date | None = None
    is_available: bool
    unavailable_reason: str | None
    mean_ndvi: float | None
    min_ndvi: float | None
    max_ndvi: float | None
    std_ndvi: float | None
    valid_pixel_pct: float
    healthy_area_ha: float
    moderate_stress_area_ha: float
    severe_stress_area_ha: float
    histogram_json: list[dict[str, Any]]
    overlay_url: str | None = None
    tile_url: str | None = None
    tile_minzoom: int = 0
    tile_maxzoom: int = 16
    overlay_bounds_json: list[float] | None = None
    disclaimer: str
    is_demo: bool
    created_at: datetime


class SegmentationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_id: str
    field_id: str
    field_name: str | None = None
    satellite_image_id: str
    acquisition_date: date | None = None
    model_name: str
    model_version: str
    inference_mode: str
    healthy_area_ha: float
    affected_area_ha: float
    affected_pct: float
    mean_confidence: float | None
    overlay_url: str | None = None
    tile_url: str | None = None
    tile_minzoom: int = 0
    tile_maxzoom: int = 16
    overlay_bounds_json: list[float] | None = None
    affected_regions_geojson: dict[str, Any] | None
    class_breakdown_json: dict[str, Any]
    disclaimer: str
    is_demo: bool
    created_at: datetime


class ReportCreateRequest(BaseModel):
    field_id: str
    job_id: str | None = None
    title: str = Field(min_length=3, max_length=200)


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    field_id: str
    field_name: str | None = None
    job_id: str | None
    title: str
    summary_text: str
    health_status: str
    ndvi_mean: float | None
    affected_pct: float
    metadata_json: dict[str, Any]
    is_demo: bool
    created_at: datetime


class DashboardSummaryResponse(BaseModel):
    total_farms: int
    total_fields: int
    total_monitored_area_ha: float
    healthy_crop_area_ha: float
    stressed_crop_area_ha: float
    average_ndvi: float | None
    includes_demo_data: bool
    recent_analyses: list[NDVIResultResponse]
    recent_jobs: list[ProcessingJobResponse]
    ndvi_trend: list[dict[str, Any]]
    notifications: list[dict[str, Any]]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    message: str
    severity: Literal["info", "warning", "critical", "success"]
    is_read: bool
    related_entity_type: str | None
    related_entity_id: str | None
    created_at: datetime


class STACSearchRequest(BaseModel):
    field_id: str
    start_date: date
    end_date: date
    max_cloud_cover: float = Field(default=30.0, ge=0.0, le=100.0)
    limit: int = Field(default=12, ge=1, le=30)


class STACSceneItem(BaseModel):
    stac_item_id: str
    collection: str
    provider: str
    acquisition_date: str
    cloud_cover_pct: float | None
    footprint_geojson: dict[str, Any] | None
    assets: dict[str, str]
    has_red_nir: bool
    has_scl: bool


class STACSearchResponse(BaseModel):
    provider: str
    field_id: str
    scenes: list[STACSceneItem]


class STACAcquireRequest(BaseModel):
    field_id: str
    stac_item_id: str = Field(min_length=2, max_length=160)
    collection: str = Field(default="sentinel-2-l2a", max_length=80)
    provider: str = Field(default="earth_search_cog", max_length=60)
    acquisition_date: date
    cloud_cover_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    assets: dict[str, str] = Field(default_factory=dict)
    auto_process: bool = True
    ndvi_stress_threshold: float = Field(default=0.35, ge=-0.5, le=0.8)
    min_component_pixels: int = Field(default=16, ge=1, le=5000)
    run_segmentation: bool = True


class STACAcquireResponse(BaseModel):
    satellite_image: SatelliteImageResponse
    job: ProcessingJobResponse | None = None


class ModelInfoResponse(BaseModel):
    architecture: str
    framework: str
    runtime_mode: str
    weights_loaded: bool
    weights_filename: str
    tile_size_px: int
    input_channels: list[str]
    classes: list[str]
    postprocessing: str
    evaluation_available: bool
    evaluation_metrics: dict[str, Any] | None = None
    evaluation_note: str
    limitations: list[str]
