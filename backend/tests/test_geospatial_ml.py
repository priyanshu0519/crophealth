from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
for p in (str(REPO_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.database import SpatialGeometry
from app.geospatial.area import pixel_area_hectares, polygon_area_hectares
from app.geospatial.ndvi import compute_ndvi_analysis
from app.geospatial.preprocessing import preprocess_for_analysis, stack_separate_band_rasters
from app.geospatial.raster_io import RasterMetadata, render_composite_preview_png, write_geotiff
from app.geospatial.validator import summarize_aoi_intersection
from app.ml.segmentation import run_segmentation_pipeline
from app.services.satellite_stac import _validate_safe_satellite_url

from ml_models.training.dataset_builder import build_patch_manifest
from ml_models.training.train_unet import (
    compute_segmentation_metrics,
    validate_spatial_splits,
)


def _sample_meta(width: int = 32, height: int = 32, band_count: int = 4, nodata: float | None = -9999.0) -> RasterMetadata:
    return RasterMetadata(
        width=width,
        height=height,
        band_count=band_count,
        dtype="float32",
        crs_epsg=32643,  # UTM Zone 43N (metric)
        crs_proj4="EPSG:32643",
        nodata=nodata,
        pixel_scale_x=10.0,
        pixel_scale_y=10.0,
        origin_x=370000.0,
        origin_y=2210000.0,
        bounds=(370000.0, 2209680.0, 370320.0, 2210000.0),
        bounds_wgs84=[73.762, 19.993, 73.771, 20.000],
        bounds_geojson={},
        backend_used="test",
    )


def test_ndvi_formula_nodata_and_zero_denominator():
    meta = _sample_meta(width=10, height=10, band_count=4, nodata=-9999.0)
    bands = np.zeros((4, 10, 10), dtype=np.float32)
    # Healthy: Red=1000, NIR=3000 -> NDVI = (3000-1000)/(3000+1000) = 0.50
    bands[2, :, :] = 1000.0
    bands[3, :, :] = 3000.0
    # Stress patch (2x2): Red=2000, NIR=2200 -> NDVI = 200/4200 = 0.0476
    bands[2, 0:2, 0:2] = 2000.0
    bands[3, 0:2, 0:2] = 2200.0
    # Zero denominator pixel
    bands[2, 9, 9] = 0.0
    bands[3, 9, 9] = 0.0
    # NoData pixel
    bands[2, 8, 8] = -9999.0
    bands[3, 8, 8] = -9999.0

    out = compute_ndvi_analysis(bands, meta, red_band=3, nir_band=4)
    assert out.is_available is True
    assert out.valid_pixel_pct == 98.0
    assert np.isnan(out.ndvi_array[9, 9])
    assert np.isnan(out.ndvi_array[8, 8])
    assert pytest.approx(out.ndvi_array[5, 5], abs=1e-4) == 0.5
    assert out.healthy_area_ha > 0
    assert out.severe_stress_area_ha > 0


def test_ndvi_unavailable_for_rgb_without_nir():
    meta = _sample_meta(width=16, height=16, band_count=3)
    bands = np.ones((3, 16, 16), dtype=np.float32) * 1000.0
    out = compute_ndvi_analysis(bands, meta, red_band=1, nir_band=None)
    assert out.is_available is False
    assert out.unavailable_reason is not None
    assert "NIR" in out.unavailable_reason


def test_geodesic_and_pixel_area_calculations():
    # ~1km x 1km box near Nashik (73.76..73.77, 19.99..20.00) -> roughly 80-120 ha
    poly = {
        "type": "Polygon",
        "coordinates": [[[73.760, 19.990], [73.770, 19.990], [73.770, 20.000], [73.760, 20.000], [73.760, 19.990]]],
    }
    ha = polygon_area_hectares(poly)
    assert 100.0 < ha < 130.0

    # 10m x 10m pixel in UTM = 100 m^2 = 0.01 ha
    assert pytest.approx(pixel_area_hectares(32643, 10.0, 10.0, 20.0), rel=1e-5) == 0.01


def test_segmentation_exploratory_mode_and_spatial_split_check():
    meta = _sample_meta(width=64, height=64, band_count=4)
    bands = np.ones((4, 64, 64), dtype=np.float32) * 500.0
    bands[3, :, :] = 3500.0
    # Stressed patch (20x20)
    bands[2, 20:40, 20:40] = 2200.0
    bands[3, 20:40, 20:40] = 1600.0
    valid_mask = np.ones((64, 64), dtype=bool)
    ndvi_out = compute_ndvi_analysis(bands, meta, red_band=3, nir_band=4)
    seg = run_segmentation_pipeline(bands, meta, valid_mask, ndvi_array=ndvi_out.ndvi_array, min_component_pixels=16)

    assert seg.inference_mode == "demo_exploratory"
    assert "DEMONSTRATION" in seg.disclaimer
    assert seg.affected_area_ha > 0
    assert seg.healthy_area_ha > 0

    # Spatial split check
    with pytest.raises(ValueError, match="Spatial leakage"):
        validate_spatial_splits(
            {
                "train": [{"field_id": "f1"}],
                "val": [{"field_id": "f1"}],
                "test": [{"field_id": "f2"}],
            }
        )

    metrics = compute_segmentation_metrics(np.array([[1, 0], [1, 0]]), np.array([[1, 0], [0, 0]]))
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 1.0


def test_composite_preview_aoi_intersection_and_multipolygon_promotion():
    meta = _sample_meta(width=24, height=24, band_count=4)
    bands = np.ones((4, 24, 24), dtype=np.float32) * 900.0
    bands[3, 4:16, 4:16] = 3100.0
    true_png = render_composite_preview_png(bands, meta, {"blue": 1, "green": 2, "red": 3, "nir": 4}, "true_color")
    false_png = render_composite_preview_png(bands, meta, {"blue": 1, "green": 2, "red": 3, "nir": 4}, "false_color")
    assert true_png.startswith(b"\x89PNG")
    assert false_png.startswith(b"\x89PNG")

    field_poly = {
        "type": "Polygon",
        "coordinates": [[[73.760, 19.990], [73.770, 19.990], [73.770, 20.000], [73.760, 20.000], [73.760, 19.990]]],
    }
    disjoint_poly = {
        "type": "Polygon",
        "coordinates": [[[75.000, 21.000], [75.010, 21.000], [75.010, 21.010], [75.000, 21.010], [75.000, 21.000]]],
    }
    assert "covers 100.0%" in (summarize_aoi_intersection(field_poly, field_poly) or "")
    assert "Spatial warning" in (summarize_aoi_intersection(field_poly, disjoint_poly) or "")

    class DummyDialect:
        name = "postgresql"

    col_type = SpatialGeometry("MULTIPOLYGON", srid=4326)
    bound = col_type.process_bind_param(field_poly, DummyDialect())
    assert bound.startswith("SRID=4326;MULTIPOLYGON")


def test_unified_separate_band_stacking_scl_masking_and_ssrf_guard():
    # SSRF guard verification
    assert _validate_safe_satellite_url("https://catalogue.dataspace.copernicus.eu/stac/search").startswith("https://")
    with pytest.raises(ValueError):
        _validate_safe_satellite_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError):
        _validate_safe_satellite_url("https://evil.example.com/band.tif")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        meta = RasterMetadata(
            width=32,
            height=32,
            band_count=1,
            dtype="float32",
            crs_epsg=4326,
            crs_proj4="EPSG:4326",
            nodata=-9999.0,
            pixel_scale_x=0.0001,
            pixel_scale_y=0.0001,
            origin_x=73.76,
            origin_y=20.00,
            bounds=(73.76, 19.9968, 73.7632, 20.00),
            bounds_wgs84=[73.76, 19.9968, 73.7632, 20.00],
            bounds_geojson={},
            backend_used="test",
        )
        red_arr = np.full((32, 32), 600.0, dtype=np.float32)
        nir_arr = np.full((32, 32), 3000.0, dtype=np.float32)
        scl_arr = np.full((32, 32), 4.0, dtype=np.float32)  # Vegetation class 4
        scl_arr[0:8, 0:8] = 9.0  # High-probability cloud

        red_path = tmp_dir / "B04.tif"
        nir_path = tmp_dir / "B08.tif"
        scl_path = tmp_dir / "SCL.tif"
        write_geotiff(red_path, red_arr, meta, nodata=-9999.0)
        write_geotiff(nir_path, nir_arr, meta, nodata=-9999.0)
        write_geotiff(scl_path, scl_arr, meta, nodata=0.0)

        out_stack = tmp_dir / "stack.tif"
        out_scl = tmp_dir / "scl_aligned.tif"
        aoi = {
            "type": "Polygon",
            "coordinates": [[[73.7602, 19.9970], [73.7630, 19.9970], [73.7630, 19.9998], [73.7602, 19.9998], [73.7602, 19.9970]]],
        }
        stack_meta, band_map, _ = stack_separate_band_rasters(
            {"red": red_path, "nir": nir_path},
            out_stack,
            field_boundary_geojson=aoi,
            scl_path=scl_path,
            scl_output_path=out_scl,
        )
        assert band_map == {"red": 1, "nir": 2}
        bands_chw, proc_meta, valid_mask, notes = preprocess_for_analysis(out_stack, aoi, out_scl)
        assert not valid_mask.all()  # Cloud pixels excluded
        assert any("SCL quality mask" in n for n in notes)
        ndvi_out = compute_ndvi_analysis(bands_chw, proc_meta, red_band=1, nir_band=2)
        assert ndvi_out.is_available is True
        assert ndvi_out.valid_pixel_pct < 100.0


def test_dataset_builder_field_level_splits():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        records = []
        for idx in range(4):
            img_p = tmp_dir / f"field_{idx}_img.npy"
            mask_p = tmp_dir / f"field_{idx}_mask.npy"
            np.save(img_p, np.ones((4, 64, 64), dtype=np.float32))
            np.save(mask_p, np.zeros((64, 64), dtype=np.int64))
            records.append({"field_id": f"field_{idx}", "image_npy": img_p, "mask_npy": mask_p})

        manifest_path = build_patch_manifest(records, tmp_dir / "out", patch_size=32, stride=32)
        import json

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert len(manifest["train"]) > 0
        assert len(manifest["val"]) > 0
        assert len(manifest["test"]) > 0
        validate_spatial_splits(manifest)
