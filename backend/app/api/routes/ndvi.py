from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import accessible_farm_ids, get_accessible_field, get_current_user
from app.core.database import get_db
from app.core.storage import storage_service
from app.geospatial.tiles import estimate_zoom_from_width, extract_wgs84_bounds, render_raster_tile_png
from app.models.analysis import NDVIAnalysisResult
from app.models.farm import AgriculturalField
from app.models.imagery import SatelliteImageMetadata
from app.models.user import User
from app.schemas.analysis import NDVIResultResponse

router = APIRouter(prefix="/ndvi", tags=["NDVI Analysis"])


def _ndvi_to_response(db: Session, rec: NDVIAnalysisResult) -> NDVIResultResponse:
    sat_img = db.query(SatelliteImageMetadata).filter(SatelliteImageMetadata.id == rec.satellite_image_id).first()
    bounds_wgs84 = extract_wgs84_bounds(
        bounds_list=rec.overlay_bounds_json,
        bounds_geojson=sat_img.bounds_geojson if sat_img else None,
    )
    minz, maxz = estimate_zoom_from_width(sat_img.width_px if sat_img else None, bounds_wgs84)
    return NDVIResultResponse(
        id=rec.id,
        job_id=rec.job_id,
        field_id=rec.field_id,
        field_name=rec.field.name if rec.field else None,
        satellite_image_id=rec.satellite_image_id,
        acquisition_date=sat_img.acquisition_date if sat_img else None,
        is_available=rec.is_available,
        unavailable_reason=rec.unavailable_reason,
        mean_ndvi=rec.mean_ndvi,
        min_ndvi=rec.min_ndvi,
        max_ndvi=rec.max_ndvi,
        std_ndvi=rec.std_ndvi,
        valid_pixel_pct=rec.valid_pixel_pct,
        healthy_area_ha=rec.healthy_area_ha,
        moderate_stress_area_ha=rec.moderate_stress_area_ha,
        severe_stress_area_ha=rec.severe_stress_area_ha,
        histogram_json=rec.histogram_json,
        overlay_url=f"/api/ndvi/{rec.id}/overlay" if rec.overlay_storage_key else None,
        tile_url=f"/api/ndvi/{rec.id}/tiles/{{z}}/{{x}}/{{y}}.png" if rec.ndvi_raster_storage_key else None,
        tile_minzoom=minz,
        tile_maxzoom=maxz,
        overlay_bounds_json=rec.overlay_bounds_json,
        disclaimer=rec.disclaimer,
        is_demo=rec.is_demo,
        created_at=rec.created_at,
    )


@router.get("", response_model=list[NDVIResultResponse])
def list_ndvi_results(
    field_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NDVIResultResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = (
        db.query(NDVIAnalysisResult)
        .join(AgriculturalField, NDVIAnalysisResult.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id.in_(allowed_farms))
    )
    if field_id:
        query = query.filter(NDVIAnalysisResult.field_id == field_id)
    rows = query.order_by(NDVIAnalysisResult.created_at.desc()).offset(skip).limit(limit).all()
    return [_ndvi_to_response(db, row) for row in rows]


@router.get("/{ndvi_id}", response_model=NDVIResultResponse)
def get_ndvi_result(
    ndvi_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NDVIResultResponse:
    rec = db.query(NDVIAnalysisResult).filter(NDVIAnalysisResult.id == ndvi_id).first()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI result not found.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    return _ndvi_to_response(db, rec)


@router.get("/{ndvi_id}/overlay")
def get_ndvi_overlay_png(
    ndvi_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rec = db.query(NDVIAnalysisResult).filter(NDVIAnalysisResult.id == ndvi_id).first()
    if rec is None or not rec.overlay_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI overlay not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    png_bytes = storage_service.get_bytes(rec.overlay_storage_key)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{ndvi_id}/tiles/{z}/{x}/{y}.png")
def get_ndvi_tile(
    ndvi_id: str,
    z: int,
    x: int,
    y: int,
    scheme: str = Query(default="xyz", pattern="^(xyz|tms)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve dynamic Web Mercator XYZ/TMS PNG tiles generated directly from stored NDVI GeoTIFF."""
    rec = db.query(NDVIAnalysisResult).filter(NDVIAnalysisResult.id == ndvi_id).first()
    if rec is None or not rec.ndvi_raster_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI raster tiles not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    try:
        png_bytes, has_data = render_raster_tile_png(
            storage_key=rec.ndvi_raster_storage_key,
            mode="ndvi",
            z=z,
            x=x,
            y=y,
            scheme=scheme,
            bounds_wgs84=extract_wgs84_bounds(bounds_list=rec.overlay_bounds_json),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI raster object missing from storage.") from exc

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Tile-Status": "data" if has_data else "empty",
        },
    )


@router.get("/{ndvi_id}/download")
def download_ndvi_geotiff(
    ndvi_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rec = db.query(NDVIAnalysisResult).filter(NDVIAnalysisResult.id == ndvi_id).first()
    if rec is None or not rec.ndvi_raster_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="NDVI GeoTIFF not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    data = storage_service.get_bytes(rec.ndvi_raster_storage_key)
    return Response(
        content=data,
        media_type="image/tiff",
        headers={
            "Content-Disposition": f'attachment; filename="field_{rec.field_id[:8]}_ndvi.tif"',
            "Cache-Control": "no-store",
        },
    )
