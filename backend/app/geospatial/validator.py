from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from shapely.geometry import shape

from app.core.config import get_settings
from app.geospatial.raster_io import RasterMetadata, open_raster_metadata

ALLOWED_EXTENSIONS = {".tif", ".tiff"}
TIFF_MAGIC_HEADERS = (
    b"II*\x00",  # Little-endian TIFF
    b"MM\x00*",  # Big-endian TIFF
    b"II+\x00",  # Little-endian BigTIFF
    b"MM\x00+",  # Big-endian BigTIFF
)
FORBIDDEN_SIGNATURES = (
    b"MZ",       # Windows PE executable
    b"\x7fELF",  # Linux ELF binary
    b"#!",       # Shell/script shebang
    b"<?php",    # PHP script
    b"<script",  # HTML/JS payload
    b"PK\x03\x04",  # Archive/ZIP
)


@dataclass
class ValidatedUpload:
    sanitized_filename: str
    extension: str
    file_size_bytes: int
    sha256_checksum: str
    mime_type: str
    metadata: RasterMetadata
    band_mapping: dict[str, int]
    validation_notes: str


def sanitize_display_filename(filename: str) -> str:
    base = Path(filename or "satellite.tif").name
    cleaned = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in base)
    return cleaned[:180] or "satellite.tif"


def infer_band_mapping(band_count: int) -> tuple[dict[str, int], str]:
    """Infer conservative spectral band mapping without falsely assuming NIR on 3-band RGB."""
    if band_count >= 4:
        return (
            {"blue": 1, "green": 2, "red": 3, "nir": 4},
            "4+ band raster detected; mapped B1=Blue, B2=Green, B3=Red, B4=NIR (configurable per job).",
        )
    if band_count == 3:
        return (
            {"red": 1, "green": 2, "blue": 3},
            "3-band RGB raster detected without NIR band; NDVI requires explicit NIR band mapping or 4+ bands.",
        )
    if band_count == 2:
        return (
            {"red": 1, "nir": 2},
            "2-band raster detected; mapped B1=Red, B2=NIR.",
        )
    return (
        {"gray": 1},
        "Single-band raster detected; spectral NDVI unavailable.",
    )


def summarize_aoi_intersection(
    field_boundary_geojson: dict[str, Any] | None,
    raster_bounds_geojson: dict[str, Any] | None,
) -> str | None:
    """Check WGS84 spatial overlap between the field AOI and uploaded raster footprint."""
    if not field_boundary_geojson or not raster_bounds_geojson:
        return None
    try:
        field_geom = shape(field_boundary_geojson)
        raster_geom = shape(raster_bounds_geojson)
        if field_geom.is_empty or raster_geom.is_empty:
            return None
        if not field_geom.intersects(raster_geom):
            return (
                "Spatial warning: raster WGS84 footprint does not intersect the selected field boundary. "
                "Verify CRS/georeferencing before interpreting field-level area totals."
            )
        inter_area = field_geom.intersection(raster_geom).area
        coverage_pct = min(100.0, max(0.0, (inter_area / max(field_geom.area, 1e-12)) * 100.0))
        return f"AOI spatial check: raster covers {coverage_pct:.1f}% of the field boundary."
    except Exception:
        return None


def validate_geotiff_upload(file_path: Path, original_filename: str) -> ValidatedUpload:
    """Strictly validate uploaded file signature, size, raster structure, and dimensions."""
    settings = get_settings()
    safe_name = sanitize_display_filename(original_filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Only GeoTIFF (.tif, .tiff) files are accepted.",
        )

    size_bytes = file_path.stat().st_size
    if size_bytes <= 16:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty or too small to be a valid GeoTIFF.",
        )
    if size_bytes > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed upload size of {settings.max_upload_size_mb} MB.",
        )

    with file_path.open("rb") as fh:
        header = fh.read(64)

    lower_header = header.lstrip().lower()
    for bad in FORBIDDEN_SIGNATURES:
        if header.startswith(bad) or lower_header.startswith(bad.lower()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rejected file: disallowed executable or archive signature detected.",
            )

    if not any(header.startswith(sig) for sig in TIFF_MAGIC_HEADERS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file content: magic bytes do not match a valid TIFF/GeoTIFF header.",
        )

    try:
        meta = open_raster_metadata(file_path)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed or unreadable GeoTIFF structure: {exc}",
        ) from exc

    if meta.width <= 0 or meta.height <= 0 or meta.band_count <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GeoTIFF dimensions and band count must be positive integers.",
        )

    if (
        meta.width > settings.max_raster_width
        or meta.height > settings.max_raster_height
        or meta.band_count > settings.max_raster_bands
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Raster dimensions ({meta.width}x{meta.height}, {meta.band_count} bands) exceed configured limits "
                f"({settings.max_raster_width}x{settings.max_raster_height}, {settings.max_raster_bands} bands)."
            ),
        )

    sha256 = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha256.update(chunk)

    band_mapping, notes = infer_band_mapping(meta.band_count)
    return ValidatedUpload(
        sanitized_filename=safe_name,
        extension=ext,
        file_size_bytes=size_bytes,
        sha256_checksum=sha256.hexdigest(),
        mime_type="image/tiff",
        metadata=meta,
        band_mapping=band_mapping,
        validation_notes=notes,
    )
