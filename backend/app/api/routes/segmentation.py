from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import accessible_farm_ids, get_accessible_field, get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.storage import storage_service
from app.geospatial.tiles import estimate_zoom_from_width, extract_wgs84_bounds, render_raster_tile_png
from app.ml.segmentation import TORCH_AVAILABLE
from app.models.analysis import SegmentationResult
from app.models.farm import AgriculturalField
from app.models.imagery import SatelliteImageMetadata
from app.models.user import User
from app.schemas.analysis import ModelInfoResponse, SegmentationResultResponse

router = APIRouter(prefix="/segmentation", tags=["Disease Region Segmentation"])


def _seg_to_response(db: Session, rec: SegmentationResult) -> SegmentationResultResponse:
    sat_img = db.query(SatelliteImageMetadata).filter(SatelliteImageMetadata.id == rec.satellite_image_id).first()
    bounds_wgs84 = extract_wgs84_bounds(
        bounds_list=rec.overlay_bounds_json,
        bounds_geojson=sat_img.bounds_geojson if sat_img else None,
    )
    minz, maxz = estimate_zoom_from_width(sat_img.width_px if sat_img else None, bounds_wgs84)
    return SegmentationResultResponse(
        id=rec.id,
        job_id=rec.job_id,
        field_id=rec.field_id,
        field_name=rec.field.name if rec.field else None,
        satellite_image_id=rec.satellite_image_id,
        acquisition_date=sat_img.acquisition_date if sat_img else None,
        model_name=rec.model_name,
        model_version=rec.model_version,
        inference_mode=rec.inference_mode,
        healthy_area_ha=rec.healthy_area_ha,
        affected_area_ha=rec.affected_area_ha,
        affected_pct=rec.affected_pct,
        mean_confidence=rec.mean_confidence,
        overlay_url=f"/api/segmentation/{rec.id}/overlay" if rec.overlay_storage_key else None,
        tile_url=f"/api/segmentation/{rec.id}/tiles/{{z}}/{{x}}/{{y}}.png" if rec.mask_storage_key else None,
        tile_minzoom=minz,
        tile_maxzoom=maxz,
        overlay_bounds_json=rec.overlay_bounds_json,
        affected_regions_geojson=rec.affected_regions_geojson,
        class_breakdown_json=rec.class_breakdown_json,
        disclaimer=rec.disclaimer,
        is_demo=rec.is_demo,
        created_at=rec.created_at,
    )


@router.get("", response_model=list[SegmentationResultResponse])
def list_segmentation_results(
    field_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SegmentationResultResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = (
        db.query(SegmentationResult)
        .join(AgriculturalField, SegmentationResult.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id.in_(allowed_farms))
    )
    if field_id:
        query = query.filter(SegmentationResult.field_id == field_id)
    rows = query.order_by(SegmentationResult.created_at.desc()).offset(skip).limit(limit).all()
    return [_seg_to_response(db, row) for row in rows]


@router.get("/model-info", response_model=ModelInfoResponse)
def get_model_info(
    current_user: User = Depends(get_current_user),
) -> ModelInfoResponse:
    """Return transparent U-Net architecture details and held-out evaluation status (never fabricated)."""
    settings = get_settings()
    weights_path = settings.resolved_unet_weights_path
    weights_loaded = TORCH_AVAILABLE and weights_path.exists()
    eval_path = weights_path.with_suffix(".eval.json")

    eval_metrics: dict[str, Any] | None = None
    eval_available = False
    if weights_loaded and eval_path.exists():
        try:
            eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
            if isinstance(eval_data, dict) and "test_metrics" in eval_data:
                eval_metrics = {
                    "test_metrics": eval_data["test_metrics"],
                    "best_val_dice": eval_data.get("best_val_dice"),
                    "split_counts": eval_data.get("split_counts"),
                    "spatial_leakage_checked": eval_data.get("spatial_leakage_checked", False),
                }
                eval_available = True
        except Exception:
            eval_available = False

    if eval_available:
        eval_note = "Held-out spatial test split metrics loaded from verified training evaluation artifact."
    elif weights_loaded:
        eval_note = (
            "Trained U-Net weights are loaded, but no held-out evaluation artifact (.eval.json) was found alongside "
            "the checkpoint."
        )
    else:
        eval_note = (
            "No trained U-Net checkpoint is present; system is running in transparent exploratory spectral-stress "
            "baseline mode. Held-out IoU/Dice test metrics are intentionally omitted rather than fabricated."
        )

    return ModelInfoResponse(
        architecture="CropStressUNet (4-level encoder-decoder U-Net with BatchNorm + skip connections)",
        framework="PyTorch" if TORCH_AVAILABLE else "NumPy/OpenCV exploratory fallback",
        runtime_mode="trained_weights" if weights_loaded else "demo_exploratory",
        weights_loaded=weights_loaded,
        weights_filename=weights_path.name,
        tile_size_px=settings.tile_size,
        input_channels=["Blue (B2)", "Green (B3)", "Red (B4)", "NIR (B8)"],
        classes=["0: Healthy / Normal Canopy", "1: Potentially Stressed / Affected Crop Zone", "255: Excluded NoData"],
        postprocessing="8-connected component filtering removing isolated noise regions below min_component_pixels.",
        evaluation_available=eval_available,
        evaluation_metrics=eval_metrics,
        evaluation_note=eval_note,
        limitations=[
            "Satellite imagery reveals canopy reflectance anomalies and vegetation stress, not confirmed pathogens.",
            "Clouds, shadows, bare soil, and NoData pixels are excluded from healthy/affected area denominators.",
            "Training requires field-verified or documented reference masks split strictly by field/scene to prevent spatial leakage.",
            "Field scouting and agronomic inspection are required before applying crop protection treatments.",
        ],
    )


@router.get("/{seg_id}", response_model=SegmentationResultResponse)
def get_segmentation_result(
    seg_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SegmentationResultResponse:
    rec = db.query(SegmentationResult).filter(SegmentationResult.id == seg_id).first()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation result not found.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    return _seg_to_response(db, rec)


@router.get("/{seg_id}/overlay")
def get_segmentation_overlay_png(
    seg_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rec = db.query(SegmentationResult).filter(SegmentationResult.id == seg_id).first()
    if rec is None or not rec.overlay_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation overlay not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    png_bytes = storage_service.get_bytes(rec.overlay_storage_key)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{seg_id}/tiles/{z}/{x}/{y}.png")
def get_segmentation_tile(
    seg_id: str,
    z: int,
    x: int,
    y: int,
    scheme: str = Query(default="xyz", pattern="^(xyz|tms)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve dynamic Web Mercator XYZ/TMS PNG tiles from stored U-Net segmentation mask GeoTIFF."""
    rec = db.query(SegmentationResult).filter(SegmentationResult.id == seg_id).first()
    if rec is None or not rec.mask_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation tiles not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    try:
        png_bytes, has_data = render_raster_tile_png(
            storage_key=rec.mask_storage_key,
            mode="segmentation",
            z=z,
            x=x,
            y=y,
            scheme=scheme,
            bounds_wgs84=extract_wgs84_bounds(bounds_list=rec.overlay_bounds_json),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation mask object missing.") from exc

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Tile-Status": "data" if has_data else "empty",
        },
    )


@router.get("/{seg_id}/mask")
def download_segmentation_mask(
    seg_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rec = db.query(SegmentationResult).filter(SegmentationResult.id == seg_id).first()
    if rec is None or not rec.mask_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation mask not available.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    data = storage_service.get_bytes(rec.mask_storage_key)
    return Response(
        content=data,
        media_type="image/tiff",
        headers={
            "Content-Disposition": f'attachment; filename="field_{rec.field_id[:8]}_seg_mask.tif"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{seg_id}/geojson")
def download_segmentation_geojson(
    seg_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    rec = db.query(SegmentationResult).filter(SegmentationResult.id == seg_id).first()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Segmentation result not found.")
    get_accessible_field(db, rec.field_id, current_user, write=False)
    feature_collection: dict[str, Any] = {
        "type": "FeatureCollection",
        "properties": {
            "segmentation_id": rec.id,
            "field_id": rec.field_id,
            "inference_mode": rec.inference_mode,
            "affected_area_ha": rec.affected_area_ha,
            "affected_pct": rec.affected_pct,
            "disclaimer": rec.disclaimer,
        },
        "features": (
            [
                {
                    "type": "Feature",
                    "properties": {"class": "potentially_stressed_vegetation"},
                    "geometry": rec.affected_regions_geojson,
                }
            ]
            if rec.affected_regions_geojson
            else []
        ),
    }
    return Response(
        content=json.dumps(feature_collection, indent=2),
        media_type="application/geo+json",
        headers={
            "Content-Disposition": f'attachment; filename="field_{rec.field_id[:8]}_affected_zones.geojson"',
            "Cache-Control": "no-store",
        },
    )
