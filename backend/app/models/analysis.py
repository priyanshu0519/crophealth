from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, SpatialGeometry
from app.models.user import new_uuid, utcnow


class NDVIAnalysisResult(Base):
    __tablename__ = "ndvi_results"
    __table_args__ = (
        Index("ix_ndvi_field_created", "field_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("processing_jobs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    field_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agricultural_fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    satellite_image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("satellite_images.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    unavailable_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    mean_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True)
    min_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True)
    std_ndvi: Mapped[float | None] = mapped_column(Float, nullable=True)
    valid_pixel_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    healthy_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    moderate_stress_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    severe_stress_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    histogram_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    overlay_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ndvi_raster_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    overlay_bounds_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    disclaimer: Mapped[str] = mapped_column(
        Text,
        default="NDVI indicates relative vegetation vigor and stress patterns; it is not a confirmed disease diagnosis.",
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    job: Mapped[ImageProcessingJob] = relationship("ImageProcessingJob", back_populates="ndvi_result")
    field: Mapped[AgriculturalField] = relationship("AgriculturalField", back_populates="ndvi_results")


class SegmentationResult(Base):
    __tablename__ = "segmentation_results"
    __table_args__ = (
        Index("ix_seg_field_created", "field_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("processing_jobs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    field_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agricultural_fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    satellite_image_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("satellite_images.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_name: Mapped[str] = mapped_column(String(120), default="U-Net Baseline", nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), default="1.0.0", nullable=False)
    inference_mode: Mapped[str] = mapped_column(String(40), default="demo_exploratory", nullable=False)
    healthy_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    affected_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    affected_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mean_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    mask_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    overlay_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    overlay_bounds_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    affected_regions: Mapped[dict[str, Any] | None] = mapped_column(
        SpatialGeometry("MULTIPOLYGON", srid=4326), nullable=True
    )
    affected_regions_geojson: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    class_breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    disclaimer: Mapped[str] = mapped_column(
        Text,
        default=(
            "AI segmentation highlights potentially stressed/affected crop zones for field screening only "
            "and does not constitute a laboratory-confirmed pathogen or disease diagnosis."
        ),
        nullable=False,
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    job: Mapped[ImageProcessingJob] = relationship("ImageProcessingJob", back_populates="segmentation_result")
    field: Mapped[AgriculturalField] = relationship("AgriculturalField", back_populates="segmentation_results")


class CropHealthReport(Base):
    __tablename__ = "crop_health_reports"
    __table_args__ = (
        Index("ix_reports_field_created", "field_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    field_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agricultural_fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    generated_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    health_status: Mapped[str] = mapped_column(String(40), nullable=False)
    ndvi_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    affected_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    pdf_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    csv_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    field: Mapped[AgriculturalField] = relationship("AgriculturalField", back_populates="reports")
