from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image
from shapely.geometry import MultiPolygon, Polygon, mapping

from app.core.config import get_settings
from app.geospatial.area import pixel_area_hectares
from app.geospatial.raster_io import RasterMetadata

try:
    from ml_models.inference.unet import TORCH_AVAILABLE, CropStressUNet
except ImportError:
    TORCH_AVAILABLE = False
    CropStressUNet = None  # type: ignore[misc,assignment]

if TORCH_AVAILABLE:
    import torch


@dataclass
class SegmentationOutput:
    model_name: str
    model_version: str
    inference_mode: str  # "trained_weights" | "demo_exploratory"
    healthy_area_ha: float
    affected_area_ha: float
    affected_pct: float
    mean_confidence: float | None
    mask_array: np.ndarray  # uint8 (H, W): 0=healthy, 1=potentially_affected, 255=nodata
    overlay_png_bytes: bytes
    affected_regions_geojson: dict[str, Any] | None
    class_breakdown: dict[str, Any]
    disclaimer: str


def _preprocess_bands(bands_chw: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Normalize spectral channels robustly per band over valid pixels (2nd-98th percentile)."""
    c, h, w = bands_chw.shape
    out = np.zeros((4, h, w), dtype=np.float32)
    for idx in range(min(c, 4)):
        band = bands_chw[idx]
        vals = band[valid_mask]
        if vals.size == 0:
            continue
        p2, p98 = np.percentile(vals, [2.0, 98.0])
        scale = max(float(p98 - p2), 1e-5)
        normed = np.clip((band - p2) / scale, 0.0, 1.0)
        normed[~valid_mask] = 0.0
        out[idx] = normed
    if c < 4:
        for idx in range(c, 4):
            out[idx] = out[min(idx, c - 1)]
    return out


def _run_unet_weights_inference(
    tensor_4hw: np.ndarray,
    weights_path: Path,
    tile_size: int = 256,
) -> tuple[np.ndarray, np.ndarray]:
    """Run tiled PyTorch U-Net inference when trained weights exist."""
    assert TORCH_AVAILABLE and CropStressUNet is not None
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt = torch.load(weights_path, map_location=device, weights_only=True)
    in_channels = int(ckpt.get("in_channels", 4))
    model = CropStressUNet(in_channels=in_channels, num_classes=2).to(device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    _, h, w = tensor_4hw.shape
    prob_map = np.zeros((h, w), dtype=np.float32)

    with torch.no_grad():
        for y0 in range(0, h, tile_size):
            y1 = min(y0 + tile_size, h)
            for x0 in range(0, w, tile_size):
                x1 = min(x0 + tile_size, w)
                patch = tensor_4hw[:in_channels, y0:y1, x0:x1]
                pad_h = tile_size - patch.shape[1]
                pad_w = tile_size - patch.shape[2]
                if pad_h > 0 or pad_w > 0:
                    patch = np.pad(patch, ((0, 0), (0, pad_h), (0, pad_w)), mode="reflect")
                inp = torch.from_numpy(patch[np.newaxis, ...]).to(device)
                logits = model(inp)
                probs = torch.softmax(logits, dim=1)[0, 1].cpu().numpy()
                prob_map[y0:y1, x0:x1] = probs[: y1 - y0, : x1 - x0]

    binary_mask = (prob_map >= 0.5).astype(np.uint8)
    return binary_mask, prob_map


def _run_exploratory_demo_segmentation(
    ndvi_array: np.ndarray | None,
    tensor_4hw: np.ndarray,
    valid_mask: np.ndarray,
    ndvi_stress_threshold: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Clearly labeled exploratory baseline segmentation when no trained U-Net checkpoint is present."""
    if ndvi_array is not None:
        # Smooth NDVI spatially to reduce single-pixel speckle, then compute soft stress score
        filled = np.where(valid_mask, ndvi_array, ndvi_stress_threshold + 0.2).astype(np.float32)
        smoothed = cv2.GaussianBlur(filled, (5, 5), sigmaX=1.0)
        # Sigmoid stress likelihood centered at ndvi_stress_threshold
        logit = (ndvi_stress_threshold - smoothed) * 10.0
        prob_map = (1.0 / (1.0 + np.exp(-np.clip(logit, -20.0, 20.0)))).astype(np.float32)
    else:
        # RGB-only fallback: Excess Green Index (ExG = 2G - R - B) low-vigor proxy
        # Note: canonical tensor_4hw channel order is [Blue, Green, Red, NIR]
        blue, green, red = tensor_4hw[0], tensor_4hw[1], tensor_4hw[2]
        exg = 2.0 * green - red - blue
        smoothed = cv2.GaussianBlur(exg.astype(np.float32), (5, 5), sigmaX=1.0)
        logit = (0.08 - smoothed) * 12.0
        prob_map = (1.0 / (1.0 + np.exp(-np.clip(logit, -20.0, 20.0)))).astype(np.float32)

    prob_map[~valid_mask] = 0.0
    binary_mask = ((prob_map >= 0.5) & valid_mask).astype(np.uint8)
    return binary_mask, prob_map


def _postprocess_mask(binary_mask: np.ndarray, valid_mask: np.ndarray, min_component_pixels: int) -> np.ndarray:
    """Remove isolated tiny components smaller than min_component_pixels using connected components."""
    cleaned = np.zeros_like(binary_mask, dtype=np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary_mask.astype(np.uint8), connectivity=8)
    for label_id in range(1, num_labels):
        if int(stats[label_id, cv2.CC_STAT_AREA]) >= min_component_pixels:
            cleaned[labels == label_id] = 1
    cleaned[~valid_mask] = 255
    return cleaned


def _mask_to_multipolygon_geojson(mask: np.ndarray, meta: RasterMetadata) -> dict[str, Any] | None:
    """Vectorize affected mask pixels (value == 1) into georeferenced WGS84 GeoJSON MultiPolygon."""
    affected_u8 = (mask == 1).astype(np.uint8)
    contours, _ = cv2.findContours(affected_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    min_lon, min_lat, max_lon, max_lat = meta.bounds_wgs84
    lon_span = max_lon - min_lon
    lat_span = max_lat - min_lat
    h, w = mask.shape

    polygons: list[Polygon] = []
    for cnt in contours:
        if len(cnt) < 3:
            continue
        ring: list[tuple[float, float]] = []
        for pt in cnt.reshape(-1, 2):
            px_x, px_y = float(pt[0]), float(pt[1])
            lon = min_lon + (px_x / max(w, 1)) * lon_span
            lat = max_lat - (px_y / max(h, 1)) * lat_span
            ring.append((round(lon, 6), round(lat, 6)))
        if len(ring) >= 3:
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            poly = Polygon(ring).buffer(0)
            if not poly.is_empty and poly.is_valid:
                if isinstance(poly, Polygon):
                    polygons.append(poly)
                elif isinstance(poly, MultiPolygon):
                    polygons.extend(list(poly.geoms))

    if not polygons:
        return None
    # Keep top 50 largest contours to prevent overly dense GeoJSON payloads
    polygons.sort(key=lambda p: p.area, reverse=True)
    return mapping(MultiPolygon(polygons[:50]))


def mask_to_rgba_array(mask: np.ndarray) -> np.ndarray:
    """Convert a binary/nodata segmentation mask (0/1/255) to an (H, W, 4) uint8 RGBA array."""
    h, w = mask.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    affected = mask == 1
    healthy = mask == 0
    # Affected stressed zones: vivid amber-coral
    rgba[affected] = [234, 88, 12, 195]
    # Healthy crop zones: subtle translucent emerald tint
    rgba[healthy] = [34, 197, 94, 45]
    return rgba


def _mask_to_rgba_png(mask: np.ndarray) -> bytes:
    """Render segmentation mask as transparent RGBA PNG (amber-coral for stressed regions)."""
    rgba = mask_to_rgba_array(mask)
    buf = BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")
    return buf.getvalue()


def run_segmentation_pipeline(
    bands_chw: np.ndarray,
    meta: RasterMetadata,
    valid_mask: np.ndarray,
    ndvi_array: np.ndarray | None = None,
    ndvi_stress_threshold: float = 0.35,
    min_component_pixels: int = 16,
) -> SegmentationOutput:
    """Modular segmentation inference pipeline (Trained U-Net or clearly labeled exploratory mode)."""
    settings = get_settings()
    weights_path = settings.resolved_unet_weights_path
    tensor_4hw = _preprocess_bands(bands_chw, valid_mask)

    if TORCH_AVAILABLE and weights_path.exists():
        raw_mask, prob_map = _run_unet_weights_inference(
            tensor_4hw,
            weights_path=weights_path,
            tile_size=settings.tile_size,
        )
        inference_mode = "trained_weights"
        model_name = "CropStressUNet (PyTorch)"
        model_version = "1.0.0"
        disclaimer = (
            "Predictions generated by loaded U-Net weights represent candidate vegetation stress/affected zones "
            "and require field agronomic verification before confirming disease."
        )
    else:
        raw_mask, prob_map = _run_exploratory_demo_segmentation(
            ndvi_array=ndvi_array,
            tensor_4hw=tensor_4hw,
            valid_mask=valid_mask,
            ndvi_stress_threshold=ndvi_stress_threshold,
        )
        inference_mode = "demo_exploratory"
        model_name = "CropStressUNet Baseline (Exploratory Mode - Uncalibrated Weights)"
        model_version = "0.1.0-demo"
        disclaimer = (
            "DEMONSTRATION / EXPLORATORY MODE: No trained U-Net checkpoint is loaded at "
            f"{weights_path.name}. Regions are highlighted using an exploratory spectral stress baseline "
            "and MUST NOT be interpreted as a confirmed crop disease or pathogen diagnosis."
        )

    cleaned_mask = _postprocess_mask(raw_mask, valid_mask, min_component_pixels=min_component_pixels)

    healthy_px = int((cleaned_mask == 0).sum())
    affected_px = int((cleaned_mask == 1).sum())
    valid_px = healthy_px + affected_px

    center_lat = (meta.bounds_wgs84[1] + meta.bounds_wgs84[3]) / 2.0
    px_ha = pixel_area_hectares(meta.crs_epsg, meta.pixel_scale_x, meta.pixel_scale_y, center_lat)

    healthy_area_ha = round(healthy_px * px_ha, 4)
    affected_area_ha = round(affected_px * px_ha, 4)
    affected_pct = round((affected_px / max(valid_px, 1)) * 100.0, 2)

    valid_probs = prob_map[valid_mask]
    mean_conf = round(float(np.mean(np.maximum(valid_probs, 1.0 - valid_probs))), 4) if valid_probs.size else None

    return SegmentationOutput(
        model_name=model_name,
        model_version=model_version,
        inference_mode=inference_mode,
        healthy_area_ha=healthy_area_ha,
        affected_area_ha=affected_area_ha,
        affected_pct=affected_pct,
        mean_confidence=mean_conf,
        mask_array=cleaned_mask,
        overlay_png_bytes=_mask_to_rgba_png(cleaned_mask),
        affected_regions_geojson=_mask_to_multipolygon_geojson(cleaned_mask, meta),
        class_breakdown={
            "healthy_pixels": healthy_px,
            "potentially_affected_pixels": affected_px,
            "excluded_nodata_pixels": int((cleaned_mask == 255).sum()),
            "min_component_pixels": min_component_pixels,
        },
        disclaimer=disclaimer,
    )
