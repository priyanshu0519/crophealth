from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from PIL import Image

try:
    import rasterio
    from rasterio.windows import Window

    RASTERIO_AVAILABLE = True
except (ImportError, OSError):
    rasterio = None  # type: ignore[assignment]
    Window = None  # type: ignore[assignment]
    RASTERIO_AVAILABLE = False


@dataclass
class RasterMetadata:
    width: int
    height: int
    band_count: int
    dtype: str
    crs_epsg: int | None
    crs_proj4: str | None
    nodata: float | None
    pixel_scale_x: float
    pixel_scale_y: float
    origin_x: float
    origin_y: float
    bounds: tuple[float, float, float, float]  # (minx, miny, maxx, maxy)
    bounds_wgs84: list[float]  # [min_lon, min_lat, max_lon, max_lat]
    bounds_geojson: dict[str, Any]
    backend_used: str


def _bounds_to_polygon_geojson(bounds: list[float]) -> dict[str, Any]:
    minx, miny, maxx, maxy = bounds
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [minx, miny],
                [maxx, miny],
                [maxx, maxy],
                [minx, maxy],
                [minx, miny],
            ]
        ],
    }


def _parse_geokeys_from_tifffile(tif: tifffile.TiffFile) -> tuple[int | None, float, float, float, float, float | None]:
    page = tif.pages[0]
    tags = page.tags

    epsg: int | None = None
    if "GeoKeyDirectoryTag" in tags:
        gk = tags["GeoKeyDirectoryTag"].value
        # GeoKeyDirectory format: [KeyDirectoryVersion, KeyRevision, MinorRevision, NumberOfKeys, (KeyID, TIFFTagLocation, Count, Value_Offset)...]
        if len(gk) >= 4:
            num_keys = int(gk[3])
            for i in range(num_keys):
                base = 4 + i * 4
                if base + 3 < len(gk):
                    key_id, loc, _cnt, val = int(gk[base]), int(gk[base + 1]), int(gk[base + 2]), int(gk[base + 3])
                    # 2048 = GeographicTypeGeoKey, 3072 = ProjectedCSTypeGeoKey
                    if key_id in (2048, 3072) and loc == 0 and val > 0 and val != 32767:
                        epsg = val
                        if key_id == 3072:
                            break

    scale_x, scale_y = 0.0001, 0.0001
    if "ModelPixelScaleTag" in tags:
        mps = tags["ModelPixelScaleTag"].value
        if len(mps) >= 2 and float(mps[0]) > 0 and float(mps[1]) > 0:
            scale_x, scale_y = float(mps[0]), float(mps[1])

    origin_x, origin_y = 73.75, 20.0
    if "ModelTiepointTag" in tags:
        mtp = tags["ModelTiepointTag"].value
        if len(mtp) >= 6:
            origin_x = float(mtp[3])
            origin_y = float(mtp[4])

    nodata: float | None = None
    if 42113 in tags:  # GDAL_NODATA
        raw_nd = str(tags[42113].value).strip("\x00 ").strip()
        try:
            nodata = float(raw_nd)
        except ValueError:
            nodata = None

    return epsg, scale_x, scale_y, origin_x, origin_y, nodata


def open_raster_metadata(file_path: Path) -> RasterMetadata:
    """Read geospatial raster metadata using Rasterio or pure-Python tifffile fallback."""
    if RASTERIO_AVAILABLE and rasterio is not None:
        with rasterio.open(file_path) as src:
            epsg = src.crs.to_epsg() if src.crs else None
            transform = src.transform
            scale_x = abs(float(transform.a))
            scale_y = abs(float(transform.e))
            origin_x = float(transform.c)
            origin_y = float(transform.f)
            b = src.bounds
            bounds = (float(b.left), float(b.bottom), float(b.right), float(b.top))
            bounds_wgs84 = [float(b.left), float(b.bottom), float(b.right), float(b.top)]
            if src.crs and epsg != 4326:
                try:
                    from rasterio.warp import transform_bounds

                    wb = transform_bounds(src.crs, "EPSG:4326", *bounds)
                    bounds_wgs84 = [float(wb[0]), float(wb[1]), float(wb[2]), float(wb[3])]
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).debug("CRS bounds reprojection skipped: %s", exc)
            return RasterMetadata(
                width=int(src.width),
                height=int(src.height),
                band_count=int(src.count),
                dtype=str(src.dtypes[0]),
                crs_epsg=epsg,
                crs_proj4=src.crs.to_string() if src.crs else None,
                nodata=float(src.nodata) if src.nodata is not None else None,
                pixel_scale_x=scale_x,
                pixel_scale_y=scale_y,
                origin_x=origin_x,
                origin_y=origin_y,
                bounds=bounds,
                bounds_wgs84=bounds_wgs84,
                bounds_geojson=_bounds_to_polygon_geojson(bounds_wgs84),
                backend_used="rasterio",
            )

    with tifffile.TiffFile(file_path) as tif:
        page = tif.pages[0]
        shape = page.shape
        if len(shape) == 2:
            height, width = int(shape[0]), int(shape[1])
            band_count = 1
        elif len(shape) == 3:
            # Handle (C, H, W) vs (H, W, C)
            if page.planarconfig == 2 or shape[0] <= 16 and shape[0] < shape[1] and shape[0] < shape[2]:
                band_count, height, width = int(shape[0]), int(shape[1]), int(shape[2])
            else:
                height, width, band_count = int(shape[0]), int(shape[1]), int(shape[2])
        else:
            raise ValueError(f"Unsupported TIFF array shape: {shape}")

        epsg, scale_x, scale_y, origin_x, origin_y, nodata = _parse_geokeys_from_tifffile(tif)
        minx = origin_x
        maxx = origin_x + width * scale_x
        maxy = origin_y
        miny = origin_y - height * scale_y
        bounds = (minx, miny, maxx, maxy)
        bounds_wgs84 = [minx, miny, maxx, maxy]
        return RasterMetadata(
            width=width,
            height=height,
            band_count=band_count,
            dtype=str(page.dtype),
            crs_epsg=epsg or 4326,
            crs_proj4=f"EPSG:{epsg or 4326}",
            nodata=nodata,
            pixel_scale_x=scale_x,
            pixel_scale_y=scale_y,
            origin_x=origin_x,
            origin_y=origin_y,
            bounds=bounds,
            bounds_wgs84=bounds_wgs84,
            bounds_geojson=_bounds_to_polygon_geojson(bounds_wgs84),
            backend_used="tifffile_fallback",
        )


def read_raster_bands(file_path: Path) -> tuple[np.ndarray, RasterMetadata]:
    """Read raster array as (bands, height, width) float32 alongside metadata."""
    meta = open_raster_metadata(file_path)

    if RASTERIO_AVAILABLE and rasterio is not None:
        with rasterio.open(file_path) as src:
            arr = src.read().astype(np.float32)
            return arr, meta

    with tifffile.TiffFile(file_path) as tif:
        arr = tif.asarray()
        if arr.ndim == 2:
            arr = arr[np.newaxis, :, :]
        elif arr.ndim == 3:
            page = tif.pages[0]
            if not (page.planarconfig == 2 or (arr.shape[0] <= 16 and arr.shape[0] < arr.shape[1] and arr.shape[0] < arr.shape[2])):
                arr = np.transpose(arr, (2, 0, 1))
        return arr.astype(np.float32), meta


def write_geotiff(
    output_path: Path,
    array: np.ndarray,
    meta: RasterMetadata,
    nodata: float | None = None,
) -> None:
    """Write a georeferenced single-band or multi-band GeoTIFF."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if array.ndim == 2:
        data = array[np.newaxis, :, :]
    else:
        data = array

    if RASTERIO_AVAILABLE and rasterio is not None:
        from rasterio.transform import from_origin

        transform = from_origin(meta.origin_x, meta.origin_y, meta.pixel_scale_x, meta.pixel_scale_y)
        crs = f"EPSG:{meta.crs_epsg}" if meta.crs_epsg else "EPSG:4326"
        with rasterio.open(
            output_path,
            "w",
            driver="GTiff",
            height=data.shape[1],
            width=data.shape[2],
            count=data.shape[0],
            dtype=str(data.dtype),
            crs=crs,
            transform=transform,
            nodata=nodata,
            compress="deflate",
        ) as dst:
            dst.write(data)
        return

    # Pure-Python GeoTIFF tags via tifffile
    epsg = meta.crs_epsg or 4326
    model_type = 2 if epsg == 4326 else 1
    crs_key = 2048 if epsg == 4326 else 3072
    extratags = [
        (33550, "d", 3, (meta.pixel_scale_x, meta.pixel_scale_y, 0.0), True),  # ModelPixelScaleTag
        (33922, "d", 6, (0.0, 0.0, 0.0, meta.origin_x, meta.origin_y, 0.0), True),  # ModelTiepointTag
        (
            34735,
            "H",
            16,
            (
                1, 1, 0, 3,
                1024, 0, 1, model_type,
                1025, 0, 1, 1,
                crs_key, 0, 1, epsg,
            ),
            True,
        ),
    ]
    if nodata is not None:
        extratags.append((42113, "s", len(str(nodata)) + 1, str(nodata), True))

    tifffile.imwrite(
        output_path,
        data[0] if data.shape[0] == 1 else data,
        photometric="minisblack",
        extratags=extratags,
    )


def render_composite_preview_png(
    bands_chw: np.ndarray,
    meta: RasterMetadata,
    band_mapping: dict[str, int] | None = None,
    composite: str = "true_color",
) -> bytes:
    """Render a 2%-98% percentile-stretched RGBA PNG composite (true_color or false_color)."""
    c, h, w = bands_chw.shape
    bm = band_mapping or {}

    def _pick_band(idx_1based: int | None, fallback_idx: int) -> np.ndarray:
        idx = (idx_1based - 1) if (idx_1based is not None and 1 <= idx_1based <= c) else min(fallback_idx, c - 1)
        return bands_chw[idx]

    if composite == "false_color" and (bm.get("nir") or c >= 4):
        # False-color vegetation composite: R=NIR, G=Red, B=Green
        b_r = _pick_band(bm.get("nir"), 3 if c >= 4 else 0)
        b_g = _pick_band(bm.get("red"), 2 if c >= 4 else 0)
        b_b = _pick_band(bm.get("green"), 1 if c >= 3 else 0)
    else:
        # True-color composite: R=Red, G=Green, B=Blue
        if c >= 4:
            b_r = _pick_band(bm.get("red"), 2)
            b_g = _pick_band(bm.get("green"), 1)
            b_b = _pick_band(bm.get("blue"), 0)
        elif c == 3:
            b_r = _pick_band(bm.get("red"), 0)
            b_g = _pick_band(bm.get("green"), 1)
            b_b = _pick_band(bm.get("blue"), 2)
        else:
            b_r = b_g = b_b = bands_chw[0]

    valid = np.isfinite(b_r) & np.isfinite(b_g) & np.isfinite(b_b)
    if meta.nodata is not None:
        valid &= (b_r != meta.nodata) & (b_g != meta.nodata) & (b_b != meta.nodata)

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for ch_idx, band in enumerate((b_r, b_g, b_b)):
        vals = band[valid]
        if vals.size == 0:
            continue
        p2, p98 = np.percentile(vals, [2.0, 98.0])
        scale = max(float(p98 - p2), 1e-5)
        norm = np.clip((band - p2) / scale, 0.0, 1.0)
        rgba[:, :, ch_idx] = (norm * 255.0).astype(np.uint8)

    rgba[:, :, 3] = np.where(valid, 255, 0).astype(np.uint8)
    buf = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()
