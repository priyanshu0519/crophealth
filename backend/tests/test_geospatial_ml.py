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


def test_sentinel_hub_token_cache_refresh_and_secret_safety(monkeypatch):
    import httpx
    from app.services import satellite_stac

    class DummySettings:
        sentinel_hub_client_id = ""
        sentinel_hub_client_secret = ""
        cdse_client_id = "demo-cdse-id"
        cdse_client_secret = "super-secret-value-xyz"
        cdse_token_url = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"

    satellite_stac._token_cache.invalidate()
    monkeypatch.setattr(satellite_stac, "get_settings", lambda: DummySettings())

    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(200, json={"access_token": "tok-1", "expires_in": 300})
        if calls["count"] == 2:
            return httpx.Response(200, json={"access_token": "tok-2", "expires_in": 300})
        return httpx.Response(401, json={"error": "invalid_client"})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        # First fetch populates cache
        assert satellite_stac._get_sentinel_hub_access_token(client) == "tok-1"
        # Second call reuses cached token without HTTP call
        assert satellite_stac._get_sentinel_hub_access_token(client) == "tok-1"
        assert calls["count"] == 1
        # Force refresh fetches a new token
        assert satellite_stac._get_sentinel_hub_access_token(client, force_refresh=True) == "tok-2"
        assert calls["count"] == 2
        # Failure never leaks client_secret in raised exception message
        with pytest.raises(RuntimeError, match="HTTP 401") as exc_info:
            satellite_stac._get_sentinel_hub_access_token(client, force_refresh=True)
        assert "super-secret-value-xyz" not in str(exc_info.value)

    satellite_stac._token_cache.invalidate()


def test_tile_coordinate_math_xyz_tms_and_rendering():
    import math
    from io import BytesIO

    from app.core.storage import storage_service
    from app.geospatial.tiles import (
        clear_tile_caches,
        estimate_zoom_from_width,
        normalize_tile_y,
        render_raster_tile_png,
        tile_bounds_mercator,
        tile_bounds_wgs84,
        validate_tile_coords,
    )
    from PIL import Image

    clear_tile_caches()

    # Invalid coordinates raise ValueError
    with pytest.raises(ValueError):
        validate_tile_coords(-1, 0, 0)
    with pytest.raises(ValueError):
        validate_tile_coords(25, 0, 0)
    with pytest.raises(ValueError):
        validate_tile_coords(2, 4, 0)

    # XYZ vs TMS scheme conversion consistency
    assert normalize_tile_y(4, 5, "xyz") == 5
    assert normalize_tile_y(4, 10, "tms") == 5
    assert tile_bounds_wgs84(4, 11, 5, "xyz") == tile_bounds_wgs84(4, 11, 10, "tms")
    m_minx, m_miny, m_maxx, m_maxy = tile_bounds_mercator(4, 11, 5, "xyz")
    assert m_maxx > m_minx and m_maxy > m_miny

    # Resolution-based maxzoom calculation
    _, maxz_s2 = estimate_zoom_from_width(100, [75.80, 30.88, 75.81, 30.89])
    assert 14 <= maxz_s2 <= 18

    # Create a real 4-band + NDVI GeoTIFF in object storage and render multiple zooms
    def deg2num(lat: float, lon: float, z: int) -> tuple[int, int]:
        lat_r = math.radians(lat)
        n = 2**z
        return int((lon + 180.0) / 360.0 * n), int((1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        meta = RasterMetadata(
            width=48,
            height=48,
            band_count=4,
            dtype="float32",
            crs_epsg=4326,
            crs_proj4="EPSG:4326",
            nodata=-9999.0,
            pixel_scale_x=0.0002,
            pixel_scale_y=0.0002,
            origin_x=75.80,
            origin_y=30.90,
            bounds=(75.80, 30.8904, 75.8096, 30.90),
            bounds_wgs84=[75.80, 30.8904, 75.8096, 30.90],
            bounds_geojson={},
            backend_used="test",
        )
        arr = np.ones((4, 48, 48), dtype=np.float32) * 900.0
        arr[2, :, :] = 600.0
        arr[3, :, :] = 3000.0
        arr[:, 0:4, 0:4] = -9999.0  # NoData corner
        sat_tif = tmp_dir / "tile_test_sat.tif"
        write_geotiff(sat_tif, arr, meta, nodata=-9999.0)
        storage_service.put_file("test_tiles/sat.tif", sat_tif, content_type="image/tiff")

        ndvi_meta = RasterMetadata(**{**meta.__dict__, "band_count": 1})
        ndvi_arr = np.full((1, 48, 48), 0.66, dtype=np.float32)
        ndvi_arr[0, 0:4, 0:4] = -9999.0
        ndvi_tif = tmp_dir / "tile_test_ndvi.tif"
        write_geotiff(ndvi_tif, ndvi_arr, ndvi_meta, nodata=-9999.0)
        storage_service.put_file("test_tiles/ndvi.tif", ndvi_tif, content_type="image/tiff")

        for z in (12, 14, 16, 18):
            tx, ty = deg2num(30.895, 75.805, z)
            png_sat, has_sat = render_raster_tile_png(
                storage_key="test_tiles/sat.tif",
                mode="composite",
                z=z,
                x=tx,
                y=ty,
                band_mapping={"blue": 1, "green": 2, "red": 3, "nir": 4},
                composite="false_color",
                bounds_wgs84=meta.bounds_wgs84,
            )
            assert has_sat is True
            im = Image.open(BytesIO(png_sat))
            assert im.size == (256, 256)
            assert im.mode == "RGBA"

            # Equivalent TMS coordinate renders identical data
            ty_tms = (1 << z) - 1 - ty
            png_ndvi_xyz, has_ndvi_xyz = render_raster_tile_png(
                storage_key="test_tiles/ndvi.tif",
                mode="ndvi",
                z=z,
                x=tx,
                y=ty,
                scheme="xyz",
                bounds_wgs84=meta.bounds_wgs84,
            )
            png_ndvi_tms, has_ndvi_tms = render_raster_tile_png(
                storage_key="test_tiles/ndvi.tif",
                mode="ndvi",
                z=z,
                x=tx,
                y=ty_tms,
                scheme="tms",
                bounds_wgs84=meta.bounds_wgs84,
            )
            assert has_ndvi_xyz is True and has_ndvi_tms is True
            assert png_ndvi_xyz == png_ndvi_tms

        # Tile outside raster coverage safely returns empty transparent 256x256 PNG
        empty_png, has_empty = render_raster_tile_png(
            storage_key="test_tiles/ndvi.tif",
            mode="ndvi",
            z=14,
            x=0,
            y=0,
            bounds_wgs84=meta.bounds_wgs84,
        )
        assert has_empty is False
        assert Image.open(BytesIO(empty_png)).getextrema()[3] == (0, 0)

    clear_tile_caches()
