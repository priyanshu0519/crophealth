from __future__ import annotations

import hashlib
import math
import tempfile
import threading
from collections import OrderedDict
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import numpy as np
from PIL import Image

from app.core.storage import storage_service
from app.geospatial.ndvi import ndvi_to_rgba_array
from app.geospatial.raster_io import RASTERIO_AVAILABLE, RasterMetadata, open_raster_metadata, read_raster_bands
from app.ml.segmentation import mask_to_rgba_array

if RASTERIO_AVAILABLE:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT

TileScheme = Literal["xyz", "tms"]
TileMode = Literal["composite", "ndvi", "segmentation"]

TILE_SIZE = 256
EARTH_HALF_CIRC_M = 20037508.342789244
MAX_TILE_ZOOM = 22
_MAX_CACHED_RASTERS = 16
_MAX_RENDERED_TILES = 512

_CACHE_LOCK = threading.Lock()
_RASTER_CACHE_DIR = Path(tempfile.gettempdir()) / "canopysight_tile_rasters"
_RASTER_FILES: OrderedDict[str, Path] = OrderedDict()
_COMPOSITE_STATS: OrderedDict[str, list[tuple[float, float]]] = OrderedDict()
_RENDERED_TILES: OrderedDict[tuple[Any, ...], tuple[bytes, bool]] = OrderedDict()


def _build_empty_tile_png() -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


EMPTY_TILE_PNG_BYTES = _build_empty_tile_png()


def validate_tile_coords(z: int, x: int, y: int) -> None:
    """Validate Web Mercator tile indices (0 <= z <= 22, 0 <= x, y < 2**z)."""
    if z < 0 or z > MAX_TILE_ZOOM:
        raise ValueError(f"Tile zoom z={z} is outside supported range 0..{MAX_TILE_ZOOM}.")
    limit = 1 << z
    if x < 0 or x >= limit or y < 0 or y >= limit:
        raise ValueError(f"Tile coordinates (z={z}, x={x}, y={y}) exceed grid bounds 0..{limit - 1}.")


def normalize_tile_y(z: int, y: int, scheme: str = "xyz") -> int:
    """Convert XYZ or TMS y-index to canonical top-down XYZ row index."""
    if scheme not in ("xyz", "tms"):
        raise ValueError(f"Unsupported tile scheme '{scheme}'. Expected 'xyz' or 'tms'.")
    validate_tile_coords(z, 0, y)
    return ((1 << z) - 1 - y) if scheme == "tms" else y


def tile_bounds_mercator(z: int, x: int, y: int, scheme: str = "xyz") -> tuple[float, float, float, float]:
    """Return EPSG:3857 (minx, miny, maxx, maxy) bounds for a 256x256 tile."""
    validate_tile_coords(z, x, y)
    y_xyz = normalize_tile_y(z, y, scheme)
    span = (2.0 * EARTH_HALF_CIRC_M) / float(1 << z)
    minx = -EARTH_HALF_CIRC_M + x * span
    maxx = minx + span
    maxy = EARTH_HALF_CIRC_M - y_xyz * span
    miny = maxy - span
    return minx, miny, maxx, maxy


def tile_bounds_wgs84(z: int, x: int, y: int, scheme: str = "xyz") -> tuple[float, float, float, float]:
    """Return WGS84 EPSG:4326 (min_lon, min_lat, max_lon, max_lat) bounds for a tile."""
    validate_tile_coords(z, x, y)
    y_xyz = normalize_tile_y(z, y, scheme)
    n = float(1 << z)
    lon_min = (x / n) * 360.0 - 180.0
    lon_max = ((x + 1) / n) * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1.0 - (2.0 * y_xyz) / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1.0 - (2.0 * (y_xyz + 1)) / n))))
    return lon_min, lat_min, lon_max, lat_max


def extract_wgs84_bounds(
    bounds_list: list[float] | None = None,
    bounds_geojson: dict[str, Any] | None = None,
) -> list[float] | None:
    """Normalize `[min_lon, min_lat, max_lon, max_lat]` from list or GeoJSON polygon."""
    if bounds_list and len(bounds_list) == 4:
        return [float(v) for v in bounds_list]
    if not bounds_geojson:
        return None
    pts: list[list[float]] = []
    gtype = bounds_geojson.get("type")
    coords = bounds_geojson.get("coordinates")
    if gtype == "Polygon" and isinstance(coords, list):
        for ring in coords:
            pts.extend(ring)
    elif gtype == "MultiPolygon" and isinstance(coords, list):
        for poly in coords:
            for ring in poly:
                pts.extend(ring)
    if not pts:
        return None
    lons = [float(p[0]) for p in pts]
    lats = [float(p[1]) for p in pts]
    return [min(lons), min(lats), max(lons), max(lats)]


def tiles_intersect_bounds(tile_wgs84: tuple[float, float, float, float], raster_bounds: list[float]) -> bool:
    """Check whether a tile WGS84 extent intersects raster WGS84 bounds."""
    t_minx, t_miny, t_maxx, t_maxy = tile_wgs84
    r_minx, r_miny, r_maxx, r_maxy = raster_bounds
    return not (t_maxx <= r_minx or t_minx >= r_maxx or t_maxy <= r_miny or t_miny >= r_maxy)


def estimate_tile_zoom_range(
    *,
    crs_epsg: int | None,
    pixel_scale_x: float,
    pixel_scale_y: float,
    bounds_wgs84: list[float] | None,
) -> tuple[int, int]:
    """Estimate appropriate (minzoom, maxzoom) from raster ground resolution so MapLibre overzooms cleanly."""
    sx = abs(float(pixel_scale_x or 0.0001))
    sy = abs(float(pixel_scale_y or 0.0001))
    center_lat = ((bounds_wgs84[1] + bounds_wgs84[3]) / 2.0) if bounds_wgs84 and len(bounds_wgs84) == 4 else 20.0
    cos_lat = max(math.cos(math.radians(center_lat)), 0.1)

    if crs_epsg in (4326, 4269, None) and sx < 1.0 and sy < 1.0:
        meters_per_px = max(sx * 111320.0 * cos_lat, sy * 110540.0, 0.2)
    else:
        meters_per_px = max(sx, sy, 0.2)

    # Web Mercator resolution at equator ~ 156543.0339 / (2 ** z) meters/pixel
    native_z = math.log2((156543.03392804097 * cos_lat) / meters_per_px)
    maxzoom = max(14, min(18, int(round(native_z + 1.0))))
    return 0, maxzoom


def estimate_zoom_from_width(width_px: int | None, bounds_wgs84: list[float] | None) -> tuple[int, int]:
    """Estimate (minzoom, maxzoom) quickly from stored raster width and WGS84 longitude span."""
    if not width_px or width_px <= 0 or not bounds_wgs84 or len(bounds_wgs84) != 4:
        return 0, 16
    lon_span = max(float(bounds_wgs84[2]) - float(bounds_wgs84[0]), 1e-6)
    center_lat = (float(bounds_wgs84[1]) + float(bounds_wgs84[3])) / 2.0
    cos_lat = max(math.cos(math.radians(center_lat)), 0.1)
    meters_per_px = max((lon_span * 111320.0 * cos_lat) / float(width_px), 0.2)
    native_z = math.log2((156543.03392804097 * cos_lat) / meters_per_px)
    return 0, max(14, min(18, int(round(native_z + 1.0))))


def clear_tile_caches() -> None:
    """Clear in-memory tile and stats caches (used in tests or updates)."""
    with _CACHE_LOCK:
        _COMPOSITE_STATS.clear()
        _RENDERED_TILES.clear()
        for path in _RASTER_FILES.values():
            path.unlink(missing_ok=True)
        _RASTER_FILES.clear()


def _materialize_cached_raster(storage_key: str) -> Path:
    """Download/reuse raster from object storage on local fast scratch disk."""
    with _CACHE_LOCK:
        cached = _RASTER_FILES.get(storage_key)
        if cached is not None and cached.exists():
            _RASTER_FILES.move_to_end(storage_key)
            return cached

    _RASTER_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(storage_key.encode("utf-8")).hexdigest()[:24]
    suffix = Path(storage_key).suffix or ".tif"
    target = _RASTER_CACHE_DIR / f"{digest}{suffix}"

    if not target.exists():
        data = storage_service.get_bytes(storage_key)
        tmp_path = target.with_name(f"{digest}.tmp")
        tmp_path.write_bytes(data)
        tmp_path.replace(target)

    with _CACHE_LOCK:
        _RASTER_FILES[storage_key] = target
        _RASTER_FILES.move_to_end(storage_key)
        while len(_RASTER_FILES) > _MAX_CACHED_RASTERS:
            _, oldest_path = _RASTER_FILES.popitem(last=False)
            oldest_path.unlink(missing_ok=True)
    return target


def _select_composite_band_indices(
    band_count: int,
    band_mapping: dict[str, int] | None,
    composite: str,
) -> list[int]:
    """Return 1-based [R, G, B] band indices for true_color or false_color composite rendering."""
    bm = band_mapping or {}

    def _clamp(idx: int | None, fallback: int) -> int:
        chosen = idx if (idx is not None and 1 <= idx <= band_count) else min(max(1, fallback), band_count)
        return chosen

    if composite == "false_color" and (bm.get("nir") or band_count >= 4):
        return [
            _clamp(bm.get("nir"), 4 if band_count >= 4 else 1),
            _clamp(bm.get("red"), 3 if band_count >= 4 else 1),
            _clamp(bm.get("green"), 2 if band_count >= 3 else 1),
        ]
    if band_count >= 4:
        return [_clamp(bm.get("red"), 3), _clamp(bm.get("green"), 2), _clamp(bm.get("blue"), 1)]
    if band_count == 3:
        return [_clamp(bm.get("red"), 1), _clamp(bm.get("green"), 2), _clamp(bm.get("blue"), 3)]
    return [1, 1, 1]


def _get_composite_stretch_stats(
    raster_path: Path,
    storage_key: str,
    band_indices: list[int],
    nodata_val: float | None,
) -> list[tuple[float, float]]:
    """Compute seam-free 2%-98% stretch statistics once per raster/composite using a fast downsampled read."""
    stats_key = f"{storage_key}:{','.join(str(i) for i in band_indices)}"
    with _CACHE_LOCK:
        hit = _COMPOSITE_STATS.get(stats_key)
        if hit is not None:
            _COMPOSITE_STATS.move_to_end(stats_key)
            return hit

    stats: list[tuple[float, float]] = []
    if RASTERIO_AVAILABLE and rasterio is not None:
        with rasterio.open(raster_path) as src:
            out_h = min(int(src.height), 512)
            out_w = min(int(src.width), 512)
            nodata = src.nodata if src.nodata is not None else nodata_val
            for b_idx in band_indices:
                arr = src.read(b_idx, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(np.float32)
                valid = np.isfinite(arr)
                if nodata is not None:
                    valid &= arr != nodata
                vals = arr[valid]
                if vals.size == 0:
                    stats.append((0.0, 1.0))
                else:
                    p2, p98 = np.percentile(vals, [2.0, 98.0])
                    stats.append((float(p2), max(float(p98 - p2), 1e-5)))
    else:
        bands_chw, meta = read_raster_bands(raster_path)
        nodata = meta.nodata if meta.nodata is not None else nodata_val
        for b_idx in band_indices:
            arr = bands_chw[b_idx - 1]
            valid = np.isfinite(arr)
            if nodata is not None:
                valid &= arr != nodata
            vals = arr[valid]
            if vals.size == 0:
                stats.append((0.0, 1.0))
            else:
                p2, p98 = np.percentile(vals, [2.0, 98.0])
                stats.append((float(p2), max(float(p98 - p2), 1e-5)))

    with _CACHE_LOCK:
        _COMPOSITE_STATS[stats_key] = stats
        _COMPOSITE_STATS.move_to_end(stats_key)
        if len(_COMPOSITE_STATS) > 64:
            _COMPOSITE_STATS.popitem(last=False)
    return stats


def _encode_png(rgba: np.ndarray) -> bytes:
    buf = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def _render_via_warped_vrt(
    raster_path: Path,
    storage_key: str,
    mode: TileMode,
    mercator_bounds: tuple[float, float, float, float],
    band_mapping: dict[str, int] | None,
    composite: str,
) -> tuple[bytes, bool]:
    minx, miny, maxx, maxy = mercator_bounds
    dst_transform = from_bounds(minx, miny, maxx, maxy, TILE_SIZE, TILE_SIZE)

    with rasterio.open(raster_path) as src:
        is_seg = mode == "segmentation"
        src_dtype = np.dtype(src.dtypes[0])
        if is_seg:
            vrt_nodata: float | int = 255
        elif np.issubdtype(src_dtype, np.floating):
            vrt_nodata = float("nan")
        else:
            vrt_nodata = src.nodata if src.nodata is not None else -9999.0

        with WarpedVRT(
            src,
            src_crs=src.crs or rasterio.CRS.from_epsg(4326),
            crs="EPSG:3857",
            transform=dst_transform,
            width=TILE_SIZE,
            height=TILE_SIZE,
            resampling=Resampling.nearest if is_seg else Resampling.bilinear,
            src_nodata=src.nodata,
            nodata=vrt_nodata,
        ) as vrt:
            if mode == "ndvi":
                arr = vrt.read(1).astype(np.float32)
                valid = np.isfinite(arr)
                if src.nodata is not None:
                    valid &= arr != float(src.nodata)
                valid &= arr != -9999.0
                if not np.any(valid):
                    return EMPTY_TILE_PNG_BYTES, False
                rgba = ndvi_to_rgba_array(np.nan_to_num(arr, nan=0.0), valid)
                return _encode_png(rgba), True

            if mode == "segmentation":
                mask = vrt.read(1).astype(np.uint8)
                rgba = mask_to_rgba_array(mask)
                if int(rgba[:, :, 3].max()) == 0:
                    return EMPTY_TILE_PNG_BYTES, False
                return _encode_png(rgba), True

            # Composite True Color / False Color
            indices = _select_composite_band_indices(int(src.count), band_mapping, composite)
            stretch = _get_composite_stretch_stats(raster_path, storage_key, indices, src.nodata)
            tile_bands = [vrt.read(idx).astype(np.float32) for idx in indices]

            valid = np.ones((TILE_SIZE, TILE_SIZE), dtype=bool)
            for b_arr in tile_bands:
                valid &= np.isfinite(b_arr)
                if src.nodata is not None:
                    valid &= b_arr != float(src.nodata)
                if not np.issubdtype(src_dtype, np.floating) and src.nodata is None:
                    valid &= b_arr != -9999.0

            if not np.any(valid):
                return EMPTY_TILE_PNG_BYTES, False

            rgba = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
            for ch_idx, (b_arr, (p2, scale)) in enumerate(zip(tile_bands, stretch, strict=True)):
                norm = np.clip((np.nan_to_num(b_arr, nan=p2) - p2) / scale, 0.0, 1.0)
                rgba[:, :, ch_idx] = (norm * 255.0).astype(np.uint8)
            rgba[:, :, 3] = np.where(valid, 255, 0).astype(np.uint8)
            return _encode_png(rgba), True


def _render_via_numpy_fallback(
    raster_path: Path,
    storage_key: str,
    mode: TileMode,
    tile_wgs84: tuple[float, float, float, float],
    band_mapping: dict[str, int] | None,
    composite: str,
) -> tuple[bytes, bool]:
    """Fallback tile sampler when Rasterio/GDAL is unavailable in lightweight test environments."""
    bands_chw, meta = read_raster_bands(raster_path)
    r_minx, r_miny, r_maxx, r_maxy = meta.bounds_wgs84
    r_lon_span = max(r_maxx - r_minx, 1e-12)
    r_lat_span = max(r_maxy - r_miny, 1e-12)
    _, h, w = bands_chw.shape

    t_minx, t_miny, t_maxx, t_maxy = tile_wgs84
    px_lons = np.linspace(t_minx, t_maxx, TILE_SIZE, endpoint=False) + (t_maxx - t_minx) / (2.0 * TILE_SIZE)
    px_lats = np.linspace(t_maxy, t_miny, TILE_SIZE, endpoint=False) - (t_maxy - t_miny) / (2.0 * TILE_SIZE)
    cols = np.floor(((px_lons - r_minx) / r_lon_span) * w).astype(np.int32)
    rows = np.floor(((r_maxy - px_lats) / r_lat_span) * h).astype(np.int32)
    in_x = (cols >= 0) & (cols < w)
    in_y = (rows >= 0) & (rows < h)
    in_bounds = np.outer(in_y, in_x)
    if not np.any(in_bounds):
        return EMPTY_TILE_PNG_BYTES, False

    safe_cols = np.clip(cols, 0, w - 1)
    safe_rows = np.clip(rows, 0, h - 1)

    if mode == "ndvi":
        arr = bands_chw[0][np.ix_(safe_rows, safe_cols)]
        valid = in_bounds & np.isfinite(arr)
        if meta.nodata is not None:
            valid &= arr != meta.nodata
        if not np.any(valid):
            return EMPTY_TILE_PNG_BYTES, False
        return _encode_png(ndvi_to_rgba_array(np.nan_to_num(arr, nan=0.0), valid)), True

    if mode == "segmentation":
        sampled = bands_chw[0][np.ix_(safe_rows, safe_cols)].astype(np.uint8)
        sampled[~in_bounds] = 255
        rgba = mask_to_rgba_array(sampled)
        if int(rgba[:, :, 3].max()) == 0:
            return EMPTY_TILE_PNG_BYTES, False
        return _encode_png(rgba), True

    indices = _select_composite_band_indices(bands_chw.shape[0], band_mapping, composite)
    stretch = _get_composite_stretch_stats(raster_path, storage_key, indices, meta.nodata)
    rgba = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
    valid = in_bounds.copy()
    sampled_bands = []
    for idx in indices:
        sb = bands_chw[idx - 1][np.ix_(safe_rows, safe_cols)]
        valid &= np.isfinite(sb)
        if meta.nodata is not None:
            valid &= sb != meta.nodata
        sampled_bands.append(sb)
    if not np.any(valid):
        return EMPTY_TILE_PNG_BYTES, False
    for ch_idx, (sb, (p2, scale)) in enumerate(zip(sampled_bands, stretch, strict=True)):
        norm = np.clip((np.nan_to_num(sb, nan=p2) - p2) / scale, 0.0, 1.0)
        rgba[:, :, ch_idx] = (norm * 255.0).astype(np.uint8)
    rgba[:, :, 3] = np.where(valid, 255, 0).astype(np.uint8)
    return _encode_png(rgba), True


def render_raster_tile_png(
    *,
    storage_key: str,
    mode: TileMode,
    z: int,
    x: int,
    y: int,
    scheme: str = "xyz",
    band_mapping: dict[str, int] | None = None,
    composite: str = "true_color",
    bounds_wgs84: list[float] | None = None,
) -> tuple[bytes, bool]:
    """Render a 256x256 RGBA PNG Web Mercator XYZ/TMS tile for composite imagery, NDVI, or segmentation masks.

    Returns:
        `(png_bytes, has_data)` where `has_data=False` indicates an out-of-bounds or fully transparent tile.
    """
    validate_tile_coords(z, x, y)
    y_xyz = normalize_tile_y(z, y, scheme)
    cache_key = (storage_key, mode, composite if mode == "composite" else "", z, x, y_xyz)

    with _CACHE_LOCK:
        cached_tile = _RENDERED_TILES.get(cache_key)
        if cached_tile is not None:
            _RENDERED_TILES.move_to_end(cache_key)
            return cached_tile

    tile_wgs84 = tile_bounds_wgs84(z, x, y_xyz, scheme="xyz")
    if bounds_wgs84 and len(bounds_wgs84) == 4 and not tiles_intersect_bounds(tile_wgs84, bounds_wgs84):
        return EMPTY_TILE_PNG_BYTES, False

    raster_path = _materialize_cached_raster(storage_key)
    if not bounds_wgs84:
        meta: RasterMetadata = open_raster_metadata(raster_path)
        if not tiles_intersect_bounds(tile_wgs84, meta.bounds_wgs84):
            return EMPTY_TILE_PNG_BYTES, False

    if RASTERIO_AVAILABLE and rasterio is not None:
        merc_bounds = tile_bounds_mercator(z, x, y_xyz, scheme="xyz")
        result = _render_via_warped_vrt(raster_path, storage_key, mode, merc_bounds, band_mapping, composite)
    else:
        result = _render_via_numpy_fallback(raster_path, storage_key, mode, tile_wgs84, band_mapping, composite)

    with _CACHE_LOCK:
        _RENDERED_TILES[cache_key] = result
        _RENDERED_TILES.move_to_end(cache_key)
        while len(_RENDERED_TILES) > _MAX_RENDERED_TILES:
            _RENDERED_TILES.popitem(last=False)
    return result
