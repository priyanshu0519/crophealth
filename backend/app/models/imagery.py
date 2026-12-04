from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, SpatialGeometry
from app.models.user import new_uuid, utcnow


class SatelliteImageMetadata(Base):
    __tablename__ = "satellite_images"
    __table_args__ = (
        Index("ix_sat_images_field_acq", "field_id", "acquisition_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    field_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agricultural_fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    source_sensor: Mapped[str] = mapped_column(String(100), default="Sentinel-2 L2A", nullable=False)
    acquisition_mode: Mapped[str] = mapped_column(String(40), default="manual_upload", nullable=False)
    stac_collection: Mapped[str | None] = mapped_column(String(80), nullable=True)
    stac_item_id: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    source_assets_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    scl_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False)
    crs_epsg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    crs_proj4: Mapped[str | None] = mapped_column(String(255), nullable=True)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False)
    height_px: Mapped[int] = mapped_column(Integer, nullable=False)
    band_count: Mapped[int] = mapped_column(Integer, nullable=False)
    band_mapping_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    nodata_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    bounds_geojson: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    footprint: Mapped[dict[str, Any] | None] = mapped_column(
        SpatialGeometry("POLYGON", srid=4326), nullable=True
    )
    upload_status: Mapped[str] = mapped_column(String(40), default="validated", nullable=False)
    validation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    field: Mapped[AgriculturalField] = relationship("AgriculturalField", back_populates="satellite_images")
    processing_jobs: Mapped[list[ImageProcessingJob]] = relationship(
        "ImageProcessingJob", back_populates="satellite_image", cascade="all, delete-orphan"
    )


class ImageProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index("ix_jobs_status_created", "status", "created_at"),
        Index("ix_jobs_field_created", "field_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    satellite_image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("satellite_images.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agricultural_fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submitted_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="queued", nullable=False, index=True)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_stage: Mapped[str] = mapped_column(String(100), default="Queued for processing", nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    satellite_image: Mapped[SatelliteImageMetadata] = relationship(
        "SatelliteImageMetadata", back_populates="processing_jobs"
    )
    field: Mapped[AgriculturalField] = relationship("AgriculturalField", back_populates="processing_jobs")
    ndvi_result: Mapped[NDVIAnalysisResult | None] = relationship(
        "NDVIAnalysisResult", back_populates="job", uselist=False, cascade="all, delete-orphan"
    )
    segmentation_result: Mapped[SegmentationResult | None] = relationship(
        "SegmentationResult", back_populates="job", uselist=False, cascade="all, delete-orphan"
    )
