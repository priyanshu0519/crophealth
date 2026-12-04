from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Any

import numpy as np
from PIL import Image

from app.geospatial.area import pixel_area_hectares
from app.geospatial.raster_io import RasterMetadata


@dataclass
class NDVIOutput:
    is_available: bool
    unavailable_reason: str | None
    ndvi_array: np.ndarray | None
    valid_mask: np.ndarray | None
    mean_ndvi: float | None
    min_ndvi: float | None
    max_ndvi: float | None
    std_ndvi: float | None
    valid_pixel_pct: float
    healthy_area_ha: float
    moderate_stress_area_ha: float
    severe_stress_area_ha: float
    histogram: list[dict[str, Any]]
    overlay_png_bytes: bytes | None


def ndvi_to_rgba_array(ndvi: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Convert an NDVI [-1, 1] array and valid mask to an (H, W, 4) uint8 RGBA image array."""
    h, w = ndvi.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)

    # Color stops: severe stress (crimson/amber) -> moderate stress (gold) -> healthy (emerald/deep green)
    clamped = np.clip(ndvi, -0.2, 0.9)
    norm = (clamped - (-0.2)) / 1.1  # 0..1

    r = np.where(
        norm < 0.45,
        215 - (norm / 0.45) * 20,
        np.where(norm < 0.65, 240 - ((norm - 0.45) / 0.20) * 140, 28 + (1.0 - norm) * 60),
    )
    g = np.where(
        norm < 0.45,
        75 + (norm / 0.45) * 115,
        np.where(norm < 0.65, 190 + ((norm - 0.45) / 0.20) * 35, 125 + norm * 80),
    )
    b = np.where(
        norm < 0.45,
        55,
        np.where(norm < 0.65, 60, 75),
    )

    rgba[:, :, 0] = np.clip(r, 0, 255).astype(np.uint8)
    rgba[:, :, 1] = np.clip(g, 0, 255).astype(np.uint8)
    rgba[:, :, 2] = np.clip(b, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.where(valid_mask, 210, 0).astype(np.uint8)
    return rgba


def _ndvi_to_rgba_png(ndvi: np.ndarray, valid_mask: np.ndarray) -> bytes:
    """Render NDVI [-1, 1] into a transparent RGBA PNG overlay using a scientific vegetation palette."""
    rgba = ndvi_to_rgba_array(ndvi, valid_mask)
    buf = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def compute_ndvi_analysis(
    bands_chw: np.ndarray,
    meta: RasterMetadata,
    red_band: int | None,
    nir_band: int | None,
    tile_size: int = 256,
) -> NDVIOutput:
    """Calculate NDVI = (NIR - Red) / (NIR + Red) using windowed tiling and strict band/NoData validation."""
    band_count, height, width = bands_chw.shape

    if red_band is None or nir_band is None:
        return NDVIOutput(
            is_available=False,
            unavailable_reason=(
                "NDVI requires both Red and Near-Infrared (NIR) spectral bands. "
                f"Uploaded imagery has {band_count} band(s) without an explicit NIR band mapping."
            ),
            ndvi_array=None,
            valid_mask=None,
            mean_ndvi=None,
            min_ndvi=None,
            max_ndvi=None,
            std_ndvi=None,
            valid_pixel_pct=0.0,
            healthy_area_ha=0.0,
            moderate_stress_area_ha=0.0,
            severe_stress_area_ha=0.0,
            histogram=[],
            overlay_png_bytes=None,
        )

    if red_band == nir_band:
        return NDVIOutput(
            is_available=False,
            unavailable_reason=(
                f"Invalid band selection (Red={red_band}, NIR={nir_band}) for raster with {band_count} band(s). "
                "Red and NIR must reference distinct spectral bands."
            ),
            ndvi_array=None,
            valid_mask=None,
            mean_ndvi=None,
            min_ndvi=None,
            max_ndvi=None,
            std_ndvi=None,
            valid_pixel_pct=0.0,
            healthy_area_ha=0.0,
            moderate_stress_area_ha=0.0,
            severe_stress_area_ha=0.0,
            histogram=[],
            overlay_png_bytes=None,
        )

    if red_band < 1 or red_band > band_count or nir_band < 1 or nir_band > band_count:
        return NDVIOutput(
            is_available=False,
            unavailable_reason=(
                f"Invalid band selection (Red={red_band}, NIR={nir_band}) for raster with {band_count} band(s). "
                f"Select valid spectral indices within 1..{band_count}, or upload a 4-band / separate Red+NIR GeoTIFF if this is standard RGB imagery."
            ),
            ndvi_array=None,
            valid_mask=None,
            mean_ndvi=None,
            min_ndvi=None,
            max_ndvi=None,
            std_ndvi=None,
            valid_pixel_pct=0.0,
            healthy_area_ha=0.0,
            moderate_stress_area_ha=0.0,
            severe_stress_area_ha=0.0,
            histogram=[],
            overlay_png_bytes=None,
        )

    red = bands_chw[red_band - 1]
    nir = bands_chw[nir_band - 1]

    ndvi = np.full((height, width), np.nan, dtype=np.float32)
    valid_mask = np.zeros((height, width), dtype=bool)

    # Windowed tiled calculation for memory predictability on large rasters
    for y0 in range(0, height, tile_size):
        y1 = min(y0 + tile_size, height)
        for x0 in range(0, width, tile_size):
            x1 = min(x0 + tile_size, width)
            r_tile = red[y0:y1, x0:x1]
            n_tile = nir[y0:y1, x0:x1]

            tile_valid = np.isfinite(r_tile) & np.isfinite(n_tile)
            if meta.nodata is not None:
                tile_valid &= (r_tile != meta.nodata) & (n_tile != meta.nodata)

            denom = n_tile + r_tile
            tile_valid &= np.abs(denom) > 1e-6

            tile_ndvi = np.full_like(r_tile, np.nan, dtype=np.float32)
            tile_ndvi[tile_valid] = np.clip(
                (n_tile[tile_valid] - r_tile[tile_valid]) / denom[tile_valid],
                -1.0,
                1.0,
            )
            ndvi[y0:y1, x0:x1] = tile_ndvi
            valid_mask[y0:y1, x0:x1] = tile_valid

    total_pixels = height * width
    valid_count = int(valid_mask.sum())
    valid_pixel_pct = round((valid_count / max(total_pixels, 1)) * 100.0, 2)

    if valid_count == 0:
        return NDVIOutput(
            is_available=False,
            unavailable_reason="No valid non-NoData/non-zero pixels available to compute NDVI.",
            ndvi_array=None,
            valid_mask=valid_mask,
            mean_ndvi=None,
            min_ndvi=None,
            max_ndvi=None,
            std_ndvi=None,
            valid_pixel_pct=0.0,
            healthy_area_ha=0.0,
            moderate_stress_area_ha=0.0,
            severe_stress_area_ha=0.0,
            histogram=[],
            overlay_png_bytes=None,
        )

    valid_vals = ndvi[valid_mask]
    center_lat = (meta.bounds_wgs84[1] + meta.bounds_wgs84[3]) / 2.0
    px_ha = pixel_area_hectares(meta.crs_epsg, meta.pixel_scale_x, meta.pixel_scale_y, center_lat)

    healthy_px = int((valid_vals >= 0.5).sum())
    moderate_px = int(((valid_vals >= 0.25) & (valid_vals < 0.5)).sum())
    severe_px = int((valid_vals < 0.25).sum())

    # 10-bin histogram across [-0.2, 1.0]
    bins = np.linspace(-0.2, 1.0, 11)
    counts, edges = np.histogram(np.clip(valid_vals, -0.2, 1.0), bins=bins)
    histogram = [
        {
            "range": f"{edges[i]:.2f} to {edges[i + 1]:.2f}",
            "midpoint": round(float((edges[i] + edges[i + 1]) / 2.0), 3),
            "count": int(counts[i]),
            "pct": round(float(counts[i]) / valid_count * 100.0, 2),
        }
        for i in range(len(counts))
    ]

    png_bytes = _ndvi_to_rgba_png(np.nan_to_num(ndvi, nan=0.0), valid_mask)

    return NDVIOutput(
        is_available=True,
        unavailable_reason=None,
        ndvi_array=ndvi,
        valid_mask=valid_mask,
        mean_ndvi=round(float(np.mean(valid_vals)), 4),
        min_ndvi=round(float(np.min(valid_vals)), 4),
        max_ndvi=round(float(np.max(valid_vals)), 4),
        std_ndvi=round(float(np.std(valid_vals)), 4),
        valid_pixel_pct=valid_pixel_pct,
        healthy_area_ha=round(healthy_px * px_ha, 4),
        moderate_stress_area_ha=round(moderate_px * px_ha, 4),
        severe_stress_area_ha=round(severe_px * px_ha, 4),
        histogram=histogram,
        overlay_png_bytes=png_bytes,
    )
