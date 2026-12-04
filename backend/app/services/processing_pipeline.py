from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.logging import logger
from app.core.storage import generate_storage_key, storage_service
from app.geospatial.ndvi import compute_ndvi_analysis
from app.geospatial.preprocessing import preprocess_for_analysis
from app.geospatial.raster_io import write_geotiff
from app.ml.segmentation import run_segmentation_pipeline
from app.models.analysis import CropHealthReport, NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField
from app.models.imagery import ImageProcessingJob, SatelliteImageMetadata
from app.services.audit_service import create_notification


def _update_job_progress(db, job: ImageProcessingJob, status: str, pct: int, stage: str) -> None:
    job.status = status
    job.progress_pct = pct
    job.current_stage = stage
    db.add(job)
    db.commit()


def execute_processing_job(job_id: str) -> None:
    """Execute full geospatial & U-Net segmentation pipeline for a queued job."""
    settings = get_settings()
    db = SessionLocal()
    try:
        job = db.query(ImageProcessingJob).filter(ImageProcessingJob.id == job_id).first()
        if job is None:
            logger.error("Processing job %s not found.", job_id)
            return

        sat_img = db.query(SatelliteImageMetadata).filter(SatelliteImageMetadata.id == job.satellite_image_id).first()
        field = db.query(AgriculturalField).filter(AgriculturalField.id == job.field_id).first()
        if sat_img is None or field is None:
            job.status = "failed"
            job.error_message = "Associated satellite image or field record was deleted."
            job.completed_at = datetime.now(UTC)
            db.commit()
            return

        job.started_at = datetime.now(UTC)
        _update_job_progress(db, job, "validating", 10, "Validating raster integrity and band mapping")

        with tempfile.TemporaryDirectory(prefix="crop_job_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            local_raster = storage_service.materialize_temp_path(sat_img.storage_key, tmp_dir)
            local_scl: Path | None = None
            if sat_img.scl_storage_key:
                try:
                    local_scl = storage_service.materialize_temp_path(sat_img.scl_storage_key, tmp_dir)
                except Exception:
                    local_scl = None

            _update_job_progress(db, job, "preprocessing", 25, "Aligning bands, clipping AOI, and masking clouds/NoData")
            bands_chw, meta, preproc_valid_mask, preproc_notes = preprocess_for_analysis(
                raster_path=local_raster,
                field_boundary_geojson=field.boundary,
                scl_path=local_scl,
            )

            cfg = job.config_json or {}
            band_map = sat_img.band_mapping_json or {}
            red_band = cfg.get("red_band") or band_map.get("red")
            nir_band = cfg.get("nir_band") or band_map.get("nir")

            _update_job_progress(db, job, "computing_ndvi", 45, "Calculating tiled NDVI = (NIR - Red) / (NIR + Red)")
            ndvi_out = compute_ndvi_analysis(
                bands_chw=bands_chw,
                meta=meta,
                red_band=int(red_band) if red_band is not None else None,
                nir_band=int(nir_band) if nir_band is not None else None,
                tile_size=settings.tile_size,
            )

            ndvi_overlay_key = None
            ndvi_tif_key = None
            if ndvi_out.is_available and ndvi_out.overlay_png_bytes is not None and ndvi_out.ndvi_array is not None:
                ndvi_overlay_key = generate_storage_key(f"overlays/ndvi/{field.id}", "png")
                storage_service.put_bytes(ndvi_overlay_key, ndvi_out.overlay_png_bytes, content_type="image/png")

                ndvi_tif_path = tmp_dir / "ndvi.tif"
                write_geotiff(ndvi_tif_path, ndvi_out.ndvi_array.astype(np.float32), meta, nodata=-9999.0)
                ndvi_tif_key = generate_storage_key(f"rasters/ndvi/{field.id}", "tif")
                storage_service.put_file(ndvi_tif_key, ndvi_tif_path, content_type="image/tiff")

            ndvi_record = NDVIAnalysisResult(
                job_id=job.id,
                field_id=field.id,
                satellite_image_id=sat_img.id,
                is_available=ndvi_out.is_available,
                unavailable_reason=ndvi_out.unavailable_reason,
                mean_ndvi=ndvi_out.mean_ndvi,
                min_ndvi=ndvi_out.min_ndvi,
                max_ndvi=ndvi_out.max_ndvi,
                std_ndvi=ndvi_out.std_ndvi,
                valid_pixel_pct=ndvi_out.valid_pixel_pct,
                healthy_area_ha=ndvi_out.healthy_area_ha,
                moderate_stress_area_ha=ndvi_out.moderate_stress_area_ha,
                severe_stress_area_ha=ndvi_out.severe_stress_area_ha,
                histogram_json=ndvi_out.histogram,
                overlay_storage_key=ndvi_overlay_key,
                ndvi_raster_storage_key=ndvi_tif_key,
                overlay_bounds_json=meta.bounds_wgs84,
                is_demo=sat_img.is_demo,
            )
            db.add(ndvi_record)
            db.commit()

            # Valid mask for segmentation (combine NDVI valid mask and unified preprocessing cloud/AOI mask)
            if ndvi_out.valid_mask is not None:
                valid_mask = ndvi_out.valid_mask & preproc_valid_mask
            else:
                valid_mask = preproc_valid_mask

            seg_record: SegmentationResult | None = None
            if cfg.get("run_segmentation", True):
                _update_job_progress(db, job, "segmenting", 70, "Running U-Net crop stress segmentation inference")
                # Align channels to canonical [Blue, Green, Red, NIR] order expected by CropStressUNet
                c_count = bands_chw.shape[0]
                b_idx = int(cfg.get("blue_band") or band_map.get("blue") or 1)
                g_idx = int(cfg.get("green_band") or band_map.get("green") or min(2, c_count))
                r_idx = int(red_band) if red_band is not None else int(band_map.get("red") or min(3, c_count))
                n_idx = int(nir_band) if nir_band is not None else int(band_map.get("nir") or min(4, c_count))
                canonical_indices = [
                    max(0, min(c_count - 1, idx - 1))
                    for idx in (b_idx, g_idx, r_idx, n_idx)
                ]
                aligned_bands = bands_chw[canonical_indices]

                seg_out = run_segmentation_pipeline(
                    bands_chw=aligned_bands,
                    meta=meta,
                    valid_mask=valid_mask,
                    ndvi_array=ndvi_out.ndvi_array,
                    ndvi_stress_threshold=float(cfg.get("ndvi_stress_threshold", 0.35)),
                    min_component_pixels=int(cfg.get("min_component_pixels", 16)),
                )

                _update_job_progress(db, job, "calculating_area", 90, "Computing projected areas and vectorizing stress zones")
                seg_overlay_key = generate_storage_key(f"overlays/seg/{field.id}", "png")
                storage_service.put_bytes(seg_overlay_key, seg_out.overlay_png_bytes, content_type="image/png")

                mask_tif_path = tmp_dir / "seg_mask.tif"
                write_geotiff(mask_tif_path, seg_out.mask_array.astype(np.uint8), meta, nodata=255)
                mask_tif_key = generate_storage_key(f"rasters/seg/{field.id}", "tif")
                storage_service.put_file(mask_tif_key, mask_tif_path, content_type="image/tiff")

                seg_record = SegmentationResult(
                    job_id=job.id,
                    field_id=field.id,
                    satellite_image_id=sat_img.id,
                    model_name=seg_out.model_name,
                    model_version=seg_out.model_version,
                    inference_mode=seg_out.inference_mode,
                    healthy_area_ha=seg_out.healthy_area_ha,
                    affected_area_ha=seg_out.affected_area_ha,
                    affected_pct=seg_out.affected_pct,
                    mean_confidence=seg_out.mean_confidence,
                    mask_storage_key=mask_tif_key,
                    overlay_storage_key=seg_overlay_key,
                    overlay_bounds_json=meta.bounds_wgs84,
                    affected_regions=seg_out.affected_regions_geojson,
                    affected_regions_geojson=seg_out.affected_regions_geojson,
                    class_breakdown_json=seg_out.class_breakdown,
                    disclaimer=seg_out.disclaimer,
                    is_demo=sat_img.is_demo,
                )
                db.add(seg_record)
                db.commit()

            # Auto-create summary report entry
            affected_pct = seg_record.affected_pct if seg_record else 0.0
            if affected_pct >= 25.0 or (ndvi_out.mean_ndvi is not None and ndvi_out.mean_ndvi < 0.35):
                health_status = "High Stress Indicator"
            elif affected_pct >= 10.0 or (ndvi_out.mean_ndvi is not None and ndvi_out.mean_ndvi < 0.5):
                health_status = "Moderate Stress Watch"
            else:
                health_status = "Healthy Canopy Indicator"

            summary_parts = [
                f"Satellite observation ({sat_img.source_sensor}, {sat_img.acquisition_date}) processed for {field.name}."
            ]
            if ndvi_out.is_available and ndvi_out.mean_ndvi is not None:
                summary_parts.append(
                    f"Mean NDVI is {ndvi_out.mean_ndvi:.3f} across {ndvi_out.valid_pixel_pct:.1f}% valid pixels."
                )
            elif ndvi_out.unavailable_reason:
                summary_parts.append(f"NDVI unavailable: {ndvi_out.unavailable_reason}")
            if seg_record is not None:
                summary_parts.append(
                    f"Segmentation ({seg_record.inference_mode}) flagged {seg_record.affected_area_ha:.3f} ha "
                    f"({seg_record.affected_pct:.1f}%) as potentially stressed/affected."
                )

            report = CropHealthReport(
                field_id=field.id,
                job_id=job.id,
                generated_by_id=job.submitted_by_id,
                title=f"{field.name} — {sat_img.acquisition_date} Analysis",
                summary_text=" ".join(summary_parts),
                health_status=health_status,
                ndvi_mean=ndvi_out.mean_ndvi,
                affected_pct=affected_pct,
                metadata_json={
                    "source_sensor": sat_img.source_sensor,
                    "acquisition_mode": sat_img.acquisition_mode,
                    "stac_collection": sat_img.stac_collection,
                    "stac_item_id": sat_img.stac_item_id,
                    "acquisition_date": sat_img.acquisition_date.isoformat(),
                    "crs_epsg": meta.crs_epsg,
                    "raster_backend": meta.backend_used,
                    "preprocessing_notes": preproc_notes,
                    "inference_mode": seg_record.inference_mode if seg_record else "skipped",
                },
                is_demo=sat_img.is_demo,
            )
            db.add(report)

            job.status = "completed"
            job.progress_pct = 100
            job.current_stage = "Analysis complete"
            job.completed_at = datetime.now(UTC)
            db.commit()

            if job.submitted_by_id:
                severity = "warning" if affected_pct >= 15.0 else "success"
                create_notification(
                    db,
                    user_id=job.submitted_by_id,
                    title=f"Analysis completed: {field.name}",
                    message=f"{health_status} ({affected_pct:.1f}% candidate stress area).",
                    severity=severity,
                    related_entity_type="processing_job",
                    related_entity_id=job.id,
                )
    except Exception as exc:
        logger.exception("Processing job %s failed", job_id)
        job = db.query(ImageProcessingJob).filter(ImageProcessingJob.id == job_id).first()
        if job is not None:
            job.status = "failed"
            job.current_stage = "Processing failed"
            job.error_message = str(exc)[:500]
            job.completed_at = datetime.now(UTC)
            db.commit()
    finally:
        db.close()
