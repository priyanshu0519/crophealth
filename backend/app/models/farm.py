from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, SpatialGeometry
from app.models.user import new_uuid, utcnow


class Farm(Base):
    __tablename__ = "farms"
    __table_args__ = (
        Index("ix_farms_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    region: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[str] = mapped_column(String(80), default="India", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    boundary: Mapped[dict[str, Any] | None] = mapped_column(
        SpatialGeometry("POLYGON", srid=4326), nullable=True
    )
    total_area_ha: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    owner: Mapped[User] = relationship("User", back_populates="farms")
    fields: Mapped[list[AgriculturalField]] = relationship(
        "AgriculturalField", back_populates="farm", cascade="all, delete-orphan"
    )
    shares: Mapped[list[FarmShare]] = relationship(
        "FarmShare", back_populates="farm", cascade="all, delete-orphan"
    )
    public_links: Mapped[list[PublicShareLink]] = relationship(
        "PublicShareLink", back_populates="farm", cascade="all, delete-orphan"
    )


class AgriculturalField(Base):
    __tablename__ = "agricultural_fields"
    __table_args__ = (
        Index("ix_fields_farm_crop", "farm_id", "crop_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    farm_id: Mapped[str] = mapped_column(String(36), ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    crop_type: Mapped[str] = mapped_column(String(100), nullable=False)
    planting_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    boundary: Mapped[dict[str, Any]] = mapped_column(
        SpatialGeometry("POLYGON", srid=4326), nullable=False
    )
    area_ha: Mapped[float] = mapped_column(Float, nullable=False)
    crs_epsg: Mapped[int] = mapped_column(Integer, default=4326, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    farm: Mapped[Farm] = relationship("Farm", back_populates="fields")
    satellite_images: Mapped[list[SatelliteImageMetadata]] = relationship(
        "SatelliteImageMetadata", back_populates="field", cascade="all, delete-orphan"
    )
    processing_jobs: Mapped[list[ImageProcessingJob]] = relationship(
        "ImageProcessingJob", back_populates="field", cascade="all, delete-orphan"
    )
    ndvi_results: Mapped[list[NDVIAnalysisResult]] = relationship(
        "NDVIAnalysisResult", back_populates="field", cascade="all, delete-orphan"
    )
    segmentation_results: Mapped[list[SegmentationResult]] = relationship(
        "SegmentationResult", back_populates="field", cascade="all, delete-orphan"
    )
    reports: Mapped[list[CropHealthReport]] = relationship(
        "CropHealthReport", back_populates="field", cascade="all, delete-orphan"
    )


class FarmShare(Base):
    __tablename__ = "farm_shares"
    __table_args__ = (
        UniqueConstraint("farm_id", "user_id", name="uq_farm_share_farm_user"),
        Index("ix_farm_shares_user_farm", "user_id", "farm_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    farm_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="viewer", nullable=False)
    granted_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    farm: Mapped[Farm] = relationship("Farm", back_populates="shares")
    user: Mapped[User] = relationship("User", foreign_keys=[user_id])


class PublicShareLink(Base):
    __tablename__ = "public_share_links"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_public_share_token_hash"),
        Index("ix_public_share_farm_active", "farm_id", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    farm_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("farms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("crop_health_reports.id", ondelete="CASCADE"), nullable=True, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    farm: Mapped[Farm] = relationship("Farm", back_populates="public_links")
