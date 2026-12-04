from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    accessible_farm_ids,
    get_accessible_image,
    get_accessible_job,
    get_current_user,
    require_permission,
)
from app.core.database import get_db
from app.core.rate_limit import rate_limiter
from app.models.farm import AgriculturalField
from app.models.imagery import ImageProcessingJob
from app.models.user import User
from app.schemas.analysis import ProcessingJobCreateRequest, ProcessingJobResponse
from app.services.audit_service import record_audit_log
from app.tasks.jobs import dispatch_processing_job

router = APIRouter(prefix="/processing-jobs", tags=["Processing Jobs"])


def _job_to_response(job: ImageProcessingJob) -> ProcessingJobResponse:
    return ProcessingJobResponse(
        id=job.id,
        satellite_image_id=job.satellite_image_id,
        field_id=job.field_id,
        field_name=job.field.name if job.field else None,
        status=job.status,
        progress_pct=job.progress_pct,
        current_stage=job.current_stage,
        config_json=job.config_json,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


@router.get("", response_model=list[ProcessingJobResponse])
def list_processing_jobs(
    field_id: str | None = Query(default=None),
    job_status: str | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProcessingJobResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = (
        db.query(ImageProcessingJob)
        .join(AgriculturalField, ImageProcessingJob.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id.in_(allowed_farms))
    )
    if field_id:
        query = query.filter(ImageProcessingJob.field_id == field_id)
    if job_status:
        query = query.filter(ImageProcessingJob.status == job_status)
    jobs = query.order_by(ImageProcessingJob.created_at.desc()).offset(skip).limit(limit).all()
    return [_job_to_response(job) for job in jobs]


@router.post("", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_processing_job(
    payload: ProcessingJobCreateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_permission("jobs:run")),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    rate_limiter.check(f"jobs:{current_user.id}", max_requests=20, window_seconds=300)
    sat_img = get_accessible_image(db, payload.satellite_image_id, current_user, min_role="analyst")

    band_map = sat_img.band_mapping_json or {}
    config = {
        "red_band": payload.red_band if payload.red_band is not None else band_map.get("red"),
        "nir_band": payload.nir_band if payload.nir_band is not None else band_map.get("nir"),
        "green_band": payload.green_band if payload.green_band is not None else band_map.get("green"),
        "blue_band": payload.blue_band if payload.blue_band is not None else band_map.get("blue"),
        "ndvi_stress_threshold": payload.ndvi_stress_threshold,
        "min_component_pixels": payload.min_component_pixels,
        "run_segmentation": payload.run_segmentation,
    }

    job = ImageProcessingJob(
        satellite_image_id=sat_img.id,
        field_id=sat_img.field_id,
        submitted_by_id=current_user.id,
        status="queued",
        progress_pct=0,
        current_stage="Queued for processing",
        config_json=config,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    task_id = dispatch_processing_job(job.id, background_tasks=background_tasks)
    job.celery_task_id = task_id
    db.commit()
    db.refresh(job)

    record_audit_log(
        db,
        action="job.submitted",
        resource_type="processing_job",
        resource_id=job.id,
        user_id=current_user.id,
        request=request,
    )
    return _job_to_response(job)


@router.get("/{job_id}", response_model=ProcessingJobResponse)
def get_processing_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    job = get_accessible_job(db, job_id, current_user)
    return _job_to_response(job)
