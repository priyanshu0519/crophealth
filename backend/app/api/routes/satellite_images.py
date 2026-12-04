from __future__ import annotations

import hashlib
import tempfile
from datetime import date
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import (
    accessible_farm_ids,
    get_accessible_field,
    get_accessible_image,
    get_current_user,
    require_permission,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.logging import logger
from app.core.rate_limit import client_ip_from_request, rate_limiter
from app.core.storage import generate_storage_key, storage_service
from app.geospatial.preprocessing import stack_separate_band_rasters
from app.geospatial.raster_io import read_raster_bands, render_composite_preview_png
from app.geospatial.tiles import estimate_zoom_from_width, extract_wgs84_bounds, render_raster_tile_png
from app.geospatial.validator import summarize_aoi_intersection, validate_geotiff_upload
from app.models.farm import AgriculturalField
from app.models.imagery import ImageProcessingJob, SatelliteImageMetadata
from app.models.user import User
from app.schemas.analysis import (
    ProcessingJobResponse,
    SatelliteImageResponse,
    STACAcquireRequest,
    STACAcquireResponse,
    STACSceneItem,
    STACSearchRequest,
    STACSearchResponse,
)
from app.services.audit_service import record_audit_log
from app.services.satellite_stac import retrieve_sentinel2_scene_for_field, search_sentinel2_scenes
from app.tasks.jobs import dispatch_processing_job

router = APIRouter(prefix="/satellite-images", tags=["Satellite Imagery"])


def _image_to_response(img: SatelliteImageMetadata) -> SatelliteImageResponse:
    bounds_wgs84 = extract_wgs84_bounds(bounds_geojson=img.bounds_geojson)
    minz, maxz = estimate_zoom_from_width(img.width_px, bounds_wgs84)
    return SatelliteImageResponse(
        id=img.id,
        field_id=img.field_id,
        field_name=img.field.name if img.field else None,
        uploaded_by_id=img.uploaded_by_id,
        original_filename=img.original_filename,
        file_size_bytes=img.file_size_bytes,
        sha256_checksum=img.sha256_checksum,
        mime_type=img.mime_type,
        source_sensor=img.source_sensor,
        acquisition_mode=img.acquisition_mode,
        stac_collection=img.stac_collection,
        stac_item_id=img.stac_item_id,
        source_assets_json=img.source_assets_json or {},
        acquisition_date=img.acquisition_date,
        crs_epsg=img.crs_epsg,
        width_px=img.width_px,
        height_px=img.height_px,
        band_count=img.band_count,
        band_mapping_json=img.band_mapping_json,
        nodata_value=img.nodata_value,
        cloud_cover_pct=img.cloud_cover_pct,
        bounds_geojson=img.bounds_geojson,
        true_color_preview_url=f"/api/satellite-images/{img.id}/preview?composite=true_color",
        false_color_preview_url=f"/api/satellite-images/{img.id}/preview?composite=false_color",
        true_color_tile_url=f"/api/satellite-images/{img.id}/tiles/{{z}}/{{x}}/{{y}}.png?composite=true_color",
        false_color_tile_url=f"/api/satellite-images/{img.id}/tiles/{{z}}/{{x}}/{{y}}.png?composite=false_color",
        tile_minzoom=minz,
        tile_maxzoom=maxz,
        upload_status=img.upload_status,
        validation_notes=img.validation_notes,
        is_demo=img.is_demo,
        created_at=img.created_at,
    )


@router.get("", response_model=list[SatelliteImageResponse])
def list_satellite_images(
    field_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SatelliteImageResponse]:
    allowed_farms = accessible_farm_ids(db, current_user)
    if not allowed_farms:
        return []
    query = (
        db.query(SatelliteImageMetadata)
        .join(AgriculturalField, SatelliteImageMetadata.field_id == AgriculturalField.id)
        .filter(AgriculturalField.farm_id.in_(allowed_farms))
    )
    if field_id:
        query = query.filter(SatelliteImageMetadata.field_id == field_id)
    items = query.order_by(SatelliteImageMetadata.acquisition_date.desc()).offset(skip).limit(limit).all()
    return [_image_to_response(item) for item in items]


@router.post("/upload", response_model=SatelliteImageResponse, status_code=status.HTTP_201_CREATED)
async def upload_satellite_image(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    field_id: str = Form(...),
    acquisition_date: date = Form(...),
    source_sensor: str = Form(default="Sentinel-2 L2A", max_length=100),
    cloud_cover_pct: float | None = Form(default=None, ge=0.0, le=100.0),
    red_band: int | None = Form(default=None, ge=1, le=16),
    nir_band: int | None = Form(default=None, ge=1, le=16),
    auto_process: bool = Form(default=False),
    current_user: User = Depends(require_permission("imagery:upload")),
    db: Session = Depends(get_db),
) -> SatelliteImageResponse:
    rate_limiter.check(f"upload:{current_user.id}:{client_ip_from_request(request)}", max_requests=15, window_seconds=300)
    settings = get_settings()
    field = get_accessible_field(db, field_id, current_user, min_role="analyst")

    with tempfile.TemporaryDirectory(prefix="sat_upload_") as tmp_dir_str:
        tmp_path = Path(tmp_dir_str) / "upload.tif"
        total_bytes = 0
        with tmp_path.open("wb") as out_fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Upload exceeds {settings.max_upload_size_mb} MB limit.",
                    )
                out_fh.write(chunk)

        validated = validate_geotiff_upload(tmp_path, file.filename or "upload.tif")
        band_mapping = dict(validated.band_mapping)
        if (red_band is None) != (nir_band is None):
            raise HTTPException(
                status_code=400,
                detail="Provide both red_band and nir_band indices together, or omit both to use automatic band detection.",
            )
        if red_band is not None and nir_band is not None:
            if red_band == nir_band:
                raise HTTPException(
                    status_code=400,
                    detail="Red and NIR bands cannot reference the same raster band index.",
                )
            if red_band > validated.metadata.band_count or nir_band > validated.metadata.band_count:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Invalid band selection (Red={red_band}, NIR={nir_band}) for raster with "
                        f"{validated.metadata.band_count} band(s). Valid band indices are 1..{validated.metadata.band_count}."
                    ),
                )
            band_mapping["red"] = red_band
            band_mapping["nir"] = nir_band

        storage_key = generate_storage_key(f"imagery/{field.id}", validated.extension)
        storage_service.put_file(storage_key, tmp_path, content_type=validated.mime_type)

    aoi_note = summarize_aoi_intersection(field.boundary, validated.metadata.bounds_geojson)
    full_notes = f"{validated.validation_notes} {aoi_note}".strip() if aoi_note else validated.validation_notes

    sat_img = SatelliteImageMetadata(
        field_id=field.id,
        uploaded_by_id=current_user.id,
        original_filename=validated.sanitized_filename,
        storage_key=storage_key,
        file_size_bytes=validated.file_size_bytes,
        sha256_checksum=validated.sha256_checksum,
        mime_type=validated.mime_type,
        source_sensor=source_sensor.strip() or "Sentinel-2 L2A",
        acquisition_date=acquisition_date,
        crs_epsg=validated.metadata.crs_epsg,
        crs_proj4=validated.metadata.crs_proj4,
        width_px=validated.metadata.width,
        height_px=validated.metadata.height,
        band_count=validated.metadata.band_count,
        band_mapping_json=band_mapping,
        nodata_value=validated.metadata.nodata,
        cloud_cover_pct=cloud_cover_pct,
        bounds_geojson=validated.metadata.bounds_geojson,
        footprint=validated.metadata.bounds_geojson,
        upload_status="validated",
        validation_notes=full_notes,
        is_demo=False,
    )
    db.add(sat_img)
    db.commit()
    db.refresh(sat_img)

    record_audit_log(
        db,
        action="imagery.uploaded",
        resource_type="satellite_image",
        resource_id=sat_img.id,
        user_id=current_user.id,
        details={"filename": sat_img.original_filename, "bands": sat_img.band_count},
        request=request,
    )

    if auto_process:
        job = ImageProcessingJob(
            satellite_image_id=sat_img.id,
            field_id=field.id,
            submitted_by_id=current_user.id,
            status="queued",
            progress_pct=0,
            current_stage="Queued for analysis",
            config_json={
                "red_band": band_mapping.get("red"),
                "nir_band": band_mapping.get("nir"),
                "green_band": band_mapping.get("green"),
                "blue_band": band_mapping.get("blue"),
                "ndvi_stress_threshold": 0.35,
                "min_component_pixels": 16,
                "run_segmentation": True,
            },
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        task_id = dispatch_processing_job(job.id, background_tasks=background_tasks)
        job.celery_task_id = task_id
        db.commit()

    return _image_to_response(sat_img)


@router.post("/upload-bands", response_model=SatelliteImageResponse, status_code=status.HTTP_201_CREATED)
async def upload_separate_band_geotiffs(
    request: Request,
    background_tasks: BackgroundTasks,
    red_file: UploadFile = File(...),
    nir_file: UploadFile = File(...),
    green_file: UploadFile | None = File(default=None),
    blue_file: UploadFile | None = File(default=None),
    scl_file: UploadFile | None = File(default=None),
    field_id: str = Form(...),
    acquisition_date: date = Form(...),
    source_sensor: str = Form(default="Sentinel-2 L2A (Separate Bands)", max_length=100),
    cloud_cover_pct: float | None = Form(default=None, ge=0.0, le=100.0),
    auto_process: bool = Form(default=True),
    current_user: User = Depends(require_permission("imagery:upload")),
    db: Session = Depends(get_db),
) -> SatelliteImageResponse:
    """Path B: Upload separate Red (B04) and NIR (B08) GeoTIFF files (+ optional Green, Blue, SCL)."""
    rate_limiter.check(f"upload:{current_user.id}:{client_ip_from_request(request)}", max_requests=15, window_seconds=300)
    settings = get_settings()
    field = get_accessible_field(db, field_id, current_user, min_role="analyst")

    async def _save_and_validate(upload: UploadFile, band_name: str, tmp_dir: Path) -> tuple[Path, str]:
        dest = tmp_dir / f"{band_name}.tif"
        total_bytes = 0
        with dest.open("wb") as fh:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Band '{band_name}' exceeds {settings.max_upload_size_mb} MB limit.",
                    )
                fh.write(chunk)
        validated = validate_geotiff_upload(dest, upload.filename or f"{band_name}.tif")
        return dest, validated.sanitized_filename

    with tempfile.TemporaryDirectory(prefix="sat_bands_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        band_paths: dict[str, Path] = {}
        provenance_files: dict[str, str] = {}

        red_path, red_name = await _save_and_validate(red_file, "red", tmp_dir)
        band_paths["red"] = red_path
        provenance_files["red"] = red_name

        nir_path, nir_name = await _save_and_validate(nir_file, "nir", tmp_dir)
        band_paths["nir"] = nir_path
        provenance_files["nir"] = nir_name

        if green_file is not None:
            g_path, g_name = await _save_and_validate(green_file, "green", tmp_dir)
            band_paths["green"] = g_path
            provenance_files["green"] = g_name

        if blue_file is not None:
            b_path, b_name = await _save_and_validate(blue_file, "blue", tmp_dir)
            band_paths["blue"] = b_path
            provenance_files["blue"] = b_name

        scl_local: Path | None = None
        if scl_file is not None:
            scl_local, scl_name = await _save_and_validate(scl_file, "scl", tmp_dir)
            provenance_files["scl"] = scl_name

        stacked_path = tmp_dir / "unified_stack.tif"
        scl_aligned_path = tmp_dir / "unified_scl.tif"
        try:
            meta, band_mapping, prep_notes = stack_separate_band_rasters(
                band_paths=band_paths,
                output_path=stacked_path,
                field_boundary_geojson=field.boundary,
                scl_path=scl_local,
                scl_output_path=scl_aligned_path if scl_local is not None else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        raw_bytes = stacked_path.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        storage_key = generate_storage_key(f"imagery/{field.id}", "tif")
        storage_service.put_bytes(storage_key, raw_bytes, content_type="image/tiff")

        scl_storage_key = None
        if scl_local is not None and scl_aligned_path.exists():
            scl_storage_key = generate_storage_key(f"imagery/{field.id}/scl", "tif")
            storage_service.put_file(scl_storage_key, scl_aligned_path, content_type="image/tiff")

    aoi_note = summarize_aoi_intersection(field.boundary, meta.bounds_geojson)
    full_notes = f"{prep_notes} {aoi_note}".strip() if aoi_note else prep_notes

    sat_img = SatelliteImageMetadata(
        field_id=field.id,
        uploaded_by_id=current_user.id,
        original_filename=f"{provenance_files['red']}+{provenance_files['nir']}",
        storage_key=storage_key,
        scl_storage_key=scl_storage_key,
        file_size_bytes=len(raw_bytes),
        sha256_checksum=sha256,
        mime_type="image/tiff",
        source_sensor=source_sensor.strip() or "Sentinel-2 L2A (Separate Bands)",
        acquisition_mode="manual_separate_bands",
        source_assets_json={"uploaded_bands": provenance_files},
        acquisition_date=acquisition_date,
        crs_epsg=meta.crs_epsg,
        crs_proj4=meta.crs_proj4,
        width_px=meta.width,
        height_px=meta.height,
        band_count=meta.band_count,
        band_mapping_json=band_mapping,
        nodata_value=meta.nodata,
        cloud_cover_pct=cloud_cover_pct,
        bounds_geojson=meta.bounds_geojson,
        footprint=meta.bounds_geojson,
        upload_status="validated",
        validation_notes=full_notes,
        is_demo=False,
    )
    db.add(sat_img)
    db.commit()
    db.refresh(sat_img)

    record_audit_log(
        db,
        action="imagery.separate_bands_uploaded",
        resource_type="satellite_image",
        resource_id=sat_img.id,
        user_id=current_user.id,
        details={"bands": list(provenance_files.keys())},
        request=request,
    )

    if auto_process:
        job = ImageProcessingJob(
            satellite_image_id=sat_img.id,
            field_id=field.id,
            submitted_by_id=current_user.id,
            status="queued",
            progress_pct=0,
            current_stage="Queued for unified analysis",
            config_json={
                "red_band": band_mapping.get("red"),
                "nir_band": band_mapping.get("nir"),
                "green_band": band_mapping.get("green"),
                "blue_band": band_mapping.get("blue"),
                "ndvi_stress_threshold": 0.35,
                "min_component_pixels": 16,
                "run_segmentation": True,
            },
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        task_id = dispatch_processing_job(job.id, background_tasks=background_tasks)
        job.celery_task_id = task_id
        db.commit()

    return _image_to_response(sat_img)


@router.post("/stac/search", response_model=STACSearchResponse)
def discover_sentinel2_scenes(
    payload: STACSearchRequest,
    current_user: User = Depends(require_permission("imagery:upload")),
    db: Session = Depends(get_db),
) -> STACSearchResponse:
    """Path A: Discover Sentinel-2 L2A observations intersecting the field AOI via Copernicus STAC / Earth Search."""
    field = get_accessible_field(db, payload.field_id, current_user, min_role="analyst")
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must be >= start_date.")

    candidates, provider = search_sentinel2_scenes(
        field_boundary_geojson=field.boundary,
        start_date=payload.start_date,
        end_date=payload.end_date,
        max_cloud_cover=payload.max_cloud_cover,
        limit=payload.limit,
    )
    return STACSearchResponse(
        provider=provider,
        field_id=field.id,
        scenes=[
            STACSceneItem(
                stac_item_id=c.stac_item_id,
                collection=c.collection,
                provider=c.provider,
                acquisition_date=c.acquisition_date,
                cloud_cover_pct=c.cloud_cover_pct,
                footprint_geojson=c.footprint_geojson,
                assets=c.assets,
                has_red_nir=c.has_red_nir,
                has_scl=c.has_scl,
            )
            for c in candidates
        ],
    )


@router.post("/stac/acquire", response_model=STACAcquireResponse, status_code=status.HTTP_201_CREATED)
def acquire_sentinel2_scene(
    payload: STACAcquireRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_permission("imagery:upload")),
    db: Session = Depends(get_db),
) -> STACAcquireResponse:
    """Path A: Retrieve Sentinel-2 B04/B08 (+ B02/B03/SCL) for a field AOI and feed the unified pipeline."""
    rate_limiter.check(f"stac_acquire:{current_user.id}", max_requests=10, window_seconds=300)
    field = get_accessible_field(db, payload.field_id, current_user, min_role="analyst")

    with tempfile.TemporaryDirectory(prefix="stac_acq_") as tmp_dir_str:
        work_dir = Path(tmp_dir_str)
        try:
            stack_path, scl_path, meta, band_map, prep_notes = retrieve_sentinel2_scene_for_field(
                field_boundary_geojson=field.boundary,
                acquisition_date=payload.acquisition_date.isoformat(),
                assets=payload.assets,
                work_dir=work_dir,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Automatic Sentinel-2 retrieval failed: {exc}",
            ) from exc

        raw_bytes = stack_path.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        storage_key = generate_storage_key(f"imagery/{field.id}", "tif")
        storage_service.put_bytes(storage_key, raw_bytes, content_type="image/tiff")

        scl_storage_key = None
        if scl_path is not None and scl_path.exists():
            scl_storage_key = generate_storage_key(f"imagery/{field.id}/scl", "tif")
            storage_service.put_file(scl_storage_key, scl_path, content_type="image/tiff")

    sat_img = SatelliteImageMetadata(
        field_id=field.id,
        uploaded_by_id=current_user.id,
        original_filename=f"{payload.stac_item_id}.tif",
        storage_key=storage_key,
        scl_storage_key=scl_storage_key,
        file_size_bytes=len(raw_bytes),
        sha256_checksum=sha256,
        mime_type="image/tiff",
        source_sensor="Sentinel-2 L2A (STAC Auto-Retrieved)",
        acquisition_mode="automatic_stac",
        stac_collection=payload.collection,
        stac_item_id=payload.stac_item_id,
        source_assets_json={"provider": payload.provider, "assets": payload.assets},
        acquisition_date=payload.acquisition_date,
        crs_epsg=meta.crs_epsg,
        crs_proj4=meta.crs_proj4,
        width_px=meta.width,
        height_px=meta.height,
        band_count=meta.band_count,
        band_mapping_json=band_map,
        nodata_value=meta.nodata,
        cloud_cover_pct=payload.cloud_cover_pct,
        bounds_geojson=meta.bounds_geojson,
        footprint=meta.bounds_geojson,
        upload_status="validated",
        validation_notes=prep_notes,
        is_demo=False,
    )
    db.add(sat_img)
    db.commit()
    db.refresh(sat_img)

    record_audit_log(
        db,
        action="imagery.stac_acquired",
        resource_type="satellite_image",
        resource_id=sat_img.id,
        user_id=current_user.id,
        details={"stac_item_id": payload.stac_item_id, "provider": payload.provider},
        request=request,
    )

    job_resp: ProcessingJobResponse | None = None
    if payload.auto_process:
        job = ImageProcessingJob(
            satellite_image_id=sat_img.id,
            field_id=field.id,
            submitted_by_id=current_user.id,
            status="queued",
            progress_pct=0,
            current_stage="Queued for unified analysis",
            config_json={
                "red_band": band_map.get("red"),
                "nir_band": band_map.get("nir"),
                "green_band": band_map.get("green"),
                "blue_band": band_map.get("blue"),
                "ndvi_stress_threshold": payload.ndvi_stress_threshold,
                "min_component_pixels": payload.min_component_pixels,
                "run_segmentation": payload.run_segmentation,
            },
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        task_id = dispatch_processing_job(job.id, background_tasks=background_tasks)
        job.celery_task_id = task_id
        db.commit()
        db.refresh(job)
        job_resp = ProcessingJobResponse(
            id=job.id,
            satellite_image_id=job.satellite_image_id,
            field_id=job.field_id,
            field_name=field.name,
            status=job.status,
            progress_pct=job.progress_pct,
            current_stage=job.current_stage,
            config_json=job.config_json,
            error_message=job.error_message,
            started_at=job.started_at,
            completed_at=job.completed_at,
            created_at=job.created_at,
        )

    return STACAcquireResponse(satellite_image=_image_to_response(sat_img), job=job_resp)


@router.get("/{image_id}", response_model=SatelliteImageResponse)
def get_satellite_image(
    image_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SatelliteImageResponse:
    img = get_accessible_image(db, image_id, current_user, write=False)
    return _image_to_response(img)


@router.get("/{image_id}/preview")
def get_satellite_image_preview(
    image_id: str,
    composite: str = Query(default="true_color", pattern="^(true_color|false_color)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Render or serve cached True-Color / False-Color (NIR-R-G) RGBA preview PNG."""
    img = get_accessible_image(db, image_id, current_user, write=False)
    cache_key = f"overlays/preview/{img.id}_{composite}.png"
    try:
        cached = storage_service.get_bytes(cache_key)
        return Response(
            content=cached,
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=300"},
        )
    except FileNotFoundError:
        pass
    except Exception as exc:
        logger.debug("Preview cache miss for %s: %s", cache_key, exc)

    with tempfile.TemporaryDirectory(prefix="sat_preview_") as tmp_dir_str:
        local_raster = storage_service.materialize_temp_path(img.storage_key, Path(tmp_dir_str))
        bands_chw, meta = read_raster_bands(local_raster)
        png_bytes = render_composite_preview_png(
            bands_chw=bands_chw,
            meta=meta,
            band_mapping=img.band_mapping_json or {},
            composite=composite,
        )

    try:
        storage_service.put_bytes(cache_key, png_bytes, content_type="image/png")
    except Exception as exc:
        logger.debug("Failed to cache preview %s: %s", cache_key, exc)

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.get("/{image_id}/tiles/{z}/{x}/{y}.png")
def get_satellite_image_tile(
    image_id: str,
    z: int,
    x: int,
    y: int,
    composite: str = Query(default="true_color", pattern="^(true_color|false_color)$"),
    scheme: str = Query(default="xyz", pattern="^(xyz|tms)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve dynamic EPSG:3857 Web Mercator XYZ/TMS raster PNG tiles for satellite composites."""
    img = get_accessible_image(db, image_id, current_user, write=False)
    try:
        png_bytes, has_data = render_raster_tile_png(
            storage_key=img.storage_key,
            mode="composite",
            z=z,
            x=x,
            y=y,
            scheme=scheme,
            band_mapping=img.band_mapping_json or {},
            composite=composite,
            bounds_wgs84=extract_wgs84_bounds(bounds_geojson=img.bounds_geojson),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Raster object missing from storage.") from exc

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Tile-Status": "data" if has_data else "empty",
        },
    )


@router.delete("/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_satellite_image(
    image_id: str,
    request: Request,
    current_user: User = Depends(require_permission("imagery:upload")),
    db: Session = Depends(get_db),
) -> None:
    img = get_accessible_image(db, image_id, current_user, min_role="editor")
    storage_key = img.storage_key
    db.delete(img)
    db.commit()
    try:
        storage_service.delete(storage_key)
    except Exception as exc:
        logger.warning("Failed to delete storage object %s: %s", storage_key, exc)
    record_audit_log(
        db,
        action="imagery.deleted",
        resource_type="satellite_image",
        resource_id=image_id,
        user_id=current_user.id,
        request=request,
    )
