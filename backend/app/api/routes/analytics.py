from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import accessible_farm_ids, get_accessible_field, get_current_user
from app.api.routes.ndvi import _ndvi_to_response
from app.api.routes.processing_jobs import _job_to_response
from app.core.database import get_db
from app.models.analysis import NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField, Farm
from app.models.governance import Notification
from app.models.imagery import ImageProcessingJob, SatelliteImageMetadata
from app.models.user import User
from app.schemas.analysis import DashboardSummaryResponse

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    farm_ids = accessible_farm_ids(db, current_user)
    farms = db.query(Farm).filter(Farm.id.in_(farm_ids)).all() if farm_ids else []

    fields = (
        db.query(AgriculturalField).filter(AgriculturalField.farm_id.in_(farm_ids)).all()
        if farm_ids
        else []
    )
    field_ids = [fld.id for fld in fields]
    total_area = round(sum(fld.area_ha for fld in fields), 2)

    healthy_total = 0.0
    stressed_total = 0.0
    ndvi_means: list[float] = []

    for fld in fields:
        latest_seg = (
            db.query(SegmentationResult)
            .filter(SegmentationResult.field_id == fld.id)
            .order_by(SegmentationResult.created_at.desc())
            .first()
        )
        latest_ndvi = (
            db.query(NDVIAnalysisResult)
            .filter(NDVIAnalysisResult.field_id == fld.id, NDVIAnalysisResult.is_available.is_(True))
            .order_by(NDVIAnalysisResult.created_at.desc())
            .first()
        )
        if latest_seg is not None:
            healthy_total += latest_seg.healthy_area_ha
            stressed_total += latest_seg.affected_area_ha
        elif latest_ndvi is not None:
            healthy_total += latest_ndvi.healthy_area_ha
            stressed_total += latest_ndvi.moderate_stress_area_ha + latest_ndvi.severe_stress_area_ha

        if latest_ndvi is not None and latest_ndvi.mean_ndvi is not None:
            ndvi_means.append(latest_ndvi.mean_ndvi)

    recent_ndvi = (
        db.query(NDVIAnalysisResult)
        .filter(NDVIAnalysisResult.field_id.in_(field_ids))
        .order_by(NDVIAnalysisResult.created_at.desc())
        .limit(6)
        .all()
        if field_ids
        else []
    )

    recent_jobs = (
        db.query(ImageProcessingJob)
        .filter(ImageProcessingJob.field_id.in_(field_ids))
        .order_by(ImageProcessingJob.created_at.desc())
        .limit(6)
        .all()
        if field_ids
        else []
    )

    trend_rows = (
        db.query(NDVIAnalysisResult, SatelliteImageMetadata, AgriculturalField)
        .join(SatelliteImageMetadata, NDVIAnalysisResult.satellite_image_id == SatelliteImageMetadata.id)
        .join(AgriculturalField, NDVIAnalysisResult.field_id == AgriculturalField.id)
        .filter(NDVIAnalysisResult.field_id.in_(field_ids), NDVIAnalysisResult.is_available.is_(True))
        .order_by(SatelliteImageMetadata.acquisition_date.asc())
        .all()
        if field_ids
        else []
    )
    ndvi_trend: list[dict[str, Any]] = [
        {
            "date": sat.acquisition_date.isoformat(),
            "field_name": fld.name,
            "mean_ndvi": ndvi.mean_ndvi,
            "healthy_area_ha": ndvi.healthy_area_ha,
            "stressed_area_ha": round(ndvi.moderate_stress_area_ha + ndvi.severe_stress_area_ha, 4),
            "is_demo": ndvi.is_demo,
        }
        for ndvi, sat, fld in trend_rows
    ]

    notifications = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
        .all()
    )

    return DashboardSummaryResponse(
        total_farms=len(farms),
        total_fields=len(fields),
        total_monitored_area_ha=total_area,
        healthy_crop_area_ha=round(healthy_total, 2),
        stressed_crop_area_ha=round(stressed_total, 2),
        average_ndvi=round(sum(ndvi_means) / len(ndvi_means), 4) if ndvi_means else None,
        includes_demo_data=any(f.is_demo for f in farms),
        recent_analyses=[_ndvi_to_response(db, item) for item in recent_ndvi],
        recent_jobs=[_job_to_response(item) for item in recent_jobs],
        ndvi_trend=ndvi_trend,
        notifications=[
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "severity": n.severity,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in notifications
        ],
    )


@router.get("/field/{field_id}/history")
def get_field_history(
    field_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    field = get_accessible_field(db, field_id, current_user, write=False)
    ndvi_rows = (
        db.query(NDVIAnalysisResult, SatelliteImageMetadata)
        .join(SatelliteImageMetadata, NDVIAnalysisResult.satellite_image_id == SatelliteImageMetadata.id)
        .filter(NDVIAnalysisResult.field_id == field.id)
        .order_by(SatelliteImageMetadata.acquisition_date.asc())
        .all()
    )
    seg_rows = (
        db.query(SegmentationResult, SatelliteImageMetadata)
        .join(SatelliteImageMetadata, SegmentationResult.satellite_image_id == SatelliteImageMetadata.id)
        .filter(SegmentationResult.field_id == field.id)
        .order_by(SatelliteImageMetadata.acquisition_date.asc())
        .all()
    )
    return {
        "field_id": field.id,
        "field_name": field.name,
        "crop_type": field.crop_type,
        "area_ha": field.area_ha,
        "is_demo": field.is_demo,
        "ndvi_series": [
            {
                "id": n.id,
                "acquisition_date": s.acquisition_date.isoformat(),
                "is_available": n.is_available,
                "mean_ndvi": n.mean_ndvi,
                "healthy_area_ha": n.healthy_area_ha,
                "moderate_stress_area_ha": n.moderate_stress_area_ha,
                "severe_stress_area_ha": n.severe_stress_area_ha,
                "valid_pixel_pct": n.valid_pixel_pct,
            }
            for n, s in ndvi_rows
        ],
        "segmentation_series": [
            {
                "id": seg.id,
                "acquisition_date": s.acquisition_date.isoformat(),
                "inference_mode": seg.inference_mode,
                "healthy_area_ha": seg.healthy_area_ha,
                "affected_area_ha": seg.affected_area_ha,
                "affected_pct": seg.affected_pct,
            }
            for seg, s in seg_rows
        ],
    }
