from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import accessible_farm_ids, get_accessible_field, get_current_user, require_permission
from app.core.database import get_db
from app.models.analysis import CropHealthReport, NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField
from app.models.user import User
from app.schemas.analysis import ReportCreateRequest, ReportResponse
from app.services.audit_service import record_audit_log
from app.services.report_service import generate_report_csv, generate_report_pdf

router = APIRouter(prefix="/reports", tags=["Crop Health Reports"])


def _report_to_response(rep: CropHealthReport) -> ReportResponse:
    return ReportResponse(
        id=rep.id,
        field_id=rep.field_id,
        field_name=rep.field.name if rep.field else None,
        job_id=rep.job_id,
        title=rep.title,
        summary_text=rep.summary_text,
        health_status=rep.health_status,
        ndvi_mean=rep.ndvi_mean,
        affected_pct=rep.affected_pct,
        metadata_json=rep.metadata_json,
        is_demo=rep.is_demo,
        created_at=rep.created_at,
    )


@router.get("", response_model=list[ReportResponse])
def list_reports(
    field_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReportResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = (
        db.query(CropHealthReport)
        .join(AgriculturalField, CropHealthReport.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id.in_(allowed_farms))
    )
    if field_id:
        query = query.filter(CropHealthReport.field_id == field_id)
    rows = query.order_by(CropHealthReport.created_at.desc()).offset(skip).limit(limit).all()
    return [_report_to_response(row) for row in rows]


@router.post("", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> ReportResponse:
    field = get_accessible_field(db, payload.field_id, current_user, min_role="analyst")

    ndvi_q = db.query(NDVIAnalysisResult).filter(NDVIAnalysisResult.field_id == field.id)
    seg_q = db.query(SegmentationResult).filter(SegmentationResult.field_id == field.id)
    if payload.job_id:
        ndvi_q = ndvi_q.filter(NDVIAnalysisResult.job_id == payload.job_id)
        seg_q = seg_q.filter(SegmentationResult.job_id == payload.job_id)

    ndvi = ndvi_q.order_by(NDVIAnalysisResult.created_at.desc()).first()
    seg = seg_q.order_by(SegmentationResult.created_at.desc()).first()

    affected_pct = seg.affected_pct if seg else 0.0
    ndvi_mean = ndvi.mean_ndvi if ndvi else None
    if affected_pct >= 25.0 or (ndvi_mean is not None and ndvi_mean < 0.35):
        health_status = "High Stress Indicator"
    elif affected_pct >= 10.0 or (ndvi_mean is not None and ndvi_mean < 0.5):
        health_status = "Moderate Stress Watch"
    else:
        health_status = "Healthy Canopy Indicator"

    summary_text = (
        f"Custom report for {field.name} ({field.crop_type}, {field.area_ha:.2f} ha). "
        f"Mean NDVI: {f'{ndvi_mean:.3f}' if ndvi_mean is not None else 'Unavailable'}. "
        f"Segmented candidate stress coverage: {affected_pct:.2f}%."
    )

    report = CropHealthReport(
        field_id=field.id,
        job_id=payload.job_id or (ndvi.job_id if ndvi else None),
        generated_by_id=current_user.id,
        title=payload.title.strip(),
        summary_text=summary_text,
        health_status=health_status,
        ndvi_mean=ndvi_mean,
        affected_pct=affected_pct,
        metadata_json={"crs_epsg": field.crs_epsg, "area_ha": field.area_ha},
        is_demo=field.is_demo,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    record_audit_log(
        db,
        action="report.created",
        resource_type="crop_health_report",
        resource_id=report.id,
        user_id=current_user.id,
        request=request,
    )
    return _report_to_response(report)


def _load_report_bundle(db: Session, report_id: str, user: User):
    report = db.query(CropHealthReport).filter(CropHealthReport.id == report_id).first()
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    field = get_accessible_field(db, report.field_id, user, write=False)
    ndvi = (
        db.query(NDVIAnalysisResult)
        .filter(NDVIAnalysisResult.job_id == report.job_id)
        .first()
        if report.job_id
        else None
    )
    seg = (
        db.query(SegmentationResult)
        .filter(SegmentationResult.job_id == report.job_id)
        .first()
        if report.job_id
        else None
    )
    return report, field, ndvi, seg


@router.get("/{report_id}/pdf")
def download_report_pdf(
    report_id: str,
    current_user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> Response:
    report, field, ndvi, seg = _load_report_bundle(db, report_id, current_user)
    pdf_bytes = generate_report_pdf(report, field, ndvi, seg)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="crop_health_report_{report.id[:8]}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{report_id}/csv")
def download_report_csv(
    report_id: str,
    current_user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> Response:
    report, field, ndvi, seg = _load_report_bundle(db, report_id, current_user)
    csv_bytes = generate_report_csv(report, field, ndvi, seg)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="crop_health_report_{report.id[:8]}.csv"',
            "Cache-Control": "no-store",
        },
    )
