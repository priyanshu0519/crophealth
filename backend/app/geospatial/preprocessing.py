from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from shapely.geometry import shape

from app.geospatial.raster_io import (
    RASTERIO_AVAILABLE,
    RasterMetadata,
    open_raster_metadata,
    read_raster_bands,
    write_geotiff,
)

if RASTERIO_AVAILABLE:
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import Resampling, reproject, transform_geom

# Sentinel-2 L2A Scene Classification Layer (SCL) classes to exclude as clouds/shadows/invalid
SCL_INVALID_CLASSES = {0, 1, 3, 8, 9, 10}


def _reproject_band_to_reference(
    src_path: Path,
    ref_crs: Any,
    ref_transform: Any,
    ref_width: int,
    ref_height: int,
    *,
    nearest: bool = False,
    nodata_out: float = -9999.0,
) -> np.ndarray:
    """Reproject and resample a single-band raster to match a reference grid."""
    assert RASTERIO_AVAILABLE
    with rasterio.open(src_path) as src:
        dst = np.full((ref_height, ref_width), nodata_out, dtype=np.float32)
        src_arr = src.read(1).astype(np.float32)
        reproject(
            source=src_arr,
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs or ref_crs,
            src_nodata=src.nodata,
            dst_transform=ref_transform,
            dst_crs=ref_crs,
            dst_nodata=nodata_out,
            resampling=Resampling.nearest if nearest else Resampling.bilinear,
        )
        return dst


def stack_separate_band_rasters(
    band_paths: dict[str, Path],
    output_path: Path,
    field_boundary_geojson: dict[str, Any] | None = None,
    scl_path: Path | None = None,
    scl_output_path: Path | None = None,
) -> tuple[RasterMetadata, dict[str, int], str]:
    """Align separate band GeoTIFFs (e.g., B04 Red + B08 NIR) onto a common grid, clip to AOI, and stack.

    Produces a canonical GeoTIFF with Band order [Blue, Green, Red, NIR] (or [Red, NIR] when only Red & NIR
    are supplied) and optionally writes a grid-aligned SCL raster.
    """
    if "red" not in band_paths or "nir" not in band_paths:
        raise ValueError("Both 'red' and 'nir' band files are required.")

    ordered_names = [name for name in ("blue", "green", "red", "nir") if name in band_paths]
    nodata_val = -9999.0
    notes: list[str] = []

    if RASTERIO_AVAILABLE:
        ref_path = band_paths["red"]
        with rasterio.open(ref_path) as ref_src:
            ref_crs = ref_src.crs or rasterio.CRS.from_epsg(4326)
            ref_transform = ref_src.transform
            ref_width = int(ref_src.width)
            ref_height = int(ref_src.height)

        aligned_bands: list[np.ndarray] = []
        for name in ordered_names:
            arr = _reproject_band_to_reference(
                band_paths[name],
                ref_crs=ref_crs,
                ref_transform=ref_transform,
                ref_width=ref_width,
                ref_height=ref_height,
                nearest=False,
                nodata_out=nodata_val,
            )
            aligned_bands.append(arr)

        stack = np.stack(aligned_bands, axis=0).astype(np.float32)

        scl_arr: np.ndarray | None = None
        if scl_path is not None and scl_path.exists():
            scl_arr = _reproject_band_to_reference(
                scl_path,
                ref_crs=ref_crs,
                ref_transform=ref_transform,
                ref_width=ref_width,
                ref_height=ref_height,
                nearest=True,
                nodata_out=0.0,
            )
            notes.append("Applied Sentinel-2 SCL cloud/shadow alignment.")

        # Write unclipped stack first, then clip cleanly to AOI if intersecting
        unclipped_path = output_path.with_name(f"_unclipped_{output_path.name}")
        with rasterio.open(
            unclipped_path,
            "w",
            driver="GTiff",
            height=ref_height,
            width=ref_width,
            count=stack.shape[0],
            dtype="float32",
            crs=ref_crs,
            transform=ref_transform,
            nodata=nodata_val,
            compress="deflate",
        ) as dst:
            dst.write(stack)

        clipped = False
        if field_boundary_geojson is not None:
            try:
                with rasterio.open(unclipped_path) as src:
                    geom_in_crs = (
                        transform_geom("EPSG:4326", src.crs, field_boundary_geojson)
                        if src.crs and src.crs.to_epsg() != 4326
                        else field_boundary_geojson
                    )
                    out_image, out_transform = rio_mask(
                        src, [geom_in_crs], crop=True, nodata=nodata_val, all_touched=True
                    )
                    out_meta = src.meta.copy()
                    out_meta.update(
                        {
                            "height": out_image.shape[1],
                            "width": out_image.shape[2],
                            "transform": out_transform,
                            "nodata": nodata_val,
                            "compress": "deflate",
                        }
                    )
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    with rasterio.open(output_path, "w", **out_meta) as clipped_dst:
                        clipped_dst.write(out_image)
                    clipped = True
                    notes.append("Clipped and aligned bands to field AOI boundary.")

                    if scl_arr is not None and scl_output_path is not None:
                        scl_tmp = output_path.with_name("_unclipped_scl.tif")
                        with rasterio.open(
                            scl_tmp,
                            "w",
                            driver="GTiff",
                            height=ref_height,
                            width=ref_width,
                            count=1,
                            dtype="float32",
                            crs=ref_crs,
                            transform=ref_transform,
                            nodata=0.0,
                        ) as sd:
                            sd.write(scl_arr[np.newaxis, :, :])
                        with rasterio.open(scl_tmp) as s_src:
                            s_img, s_tr = rio_mask(s_src, [geom_in_crs], crop=True, nodata=0.0, all_touched=True)
                            s_meta = s_src.meta.copy()
                            s_meta.update(
                                {"height": s_img.shape[1], "width": s_img.shape[2], "transform": s_tr, "nodata": 0.0}
                            )
                            with rasterio.open(scl_output_path, "w", **s_meta) as s_dst:
                                s_dst.write(s_img)
                        scl_tmp.unlink(missing_ok=True)
            except Exception:
                clipped = False

        if not clipped:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(unclipped_path.read_bytes())
            if scl_arr is not None and scl_output_path is not None:
                with rasterio.open(
                    scl_output_path,
                    "w",
                    driver="GTiff",
                    height=ref_height,
                    width=ref_width,
                    count=1,
                    dtype="float32",
                    crs=ref_crs,
                    transform=ref_transform,
                    nodata=0.0,
                ) as s_dst:
                    s_dst.write(scl_arr[np.newaxis, :, :])

        unclipped_path.unlink(missing_ok=True)
        meta = open_raster_metadata(output_path)
    else:
        # Pure-NumPy fallback when Rasterio is unavailable
        arrays: list[np.ndarray] = []
        ref_meta = open_raster_metadata(band_paths["red"])
        for name in ordered_names:
            arr, _ = read_raster_bands(band_paths[name])
            if arr.shape[1:] != (ref_meta.height, ref_meta.width):
                raise ValueError(f"Band '{name}' dimensions {arr.shape[1:]} do not match Red band {(ref_meta.height, ref_meta.width)}.")
            arrays.append(arr[0])
        stack = np.stack(arrays, axis=0).astype(np.float32)
        write_geotiff(output_path, stack, ref_meta, nodata=nodata_val)
        meta = open_raster_metadata(output_path)

    band_mapping = {name: idx + 1 for idx, name in enumerate(ordered_names)}
    notes.append(f"Unified band stack created with mapping: {band_mapping}.")
    return meta, band_mapping, " ".join(notes)


def preprocess_for_analysis(
    raster_path: Path,
    field_boundary_geojson: dict[str, Any] | None = None,
    scl_path: Path | None = None,
) -> tuple[np.ndarray, RasterMetadata, np.ndarray, list[str]]:
    """Unified preprocessing for both Path A (STAC) and Path B (Manual GeoTIFF).

    Clips to the field AOI when intersecting, masks Sentinel-2 SCL clouds/shadows if available,
    and returns (bands_chw, metadata, valid_mask, preprocessing_notes).
    """
    notes: list[str] = []
    bands_chw, meta = read_raster_bands(raster_path)
    active_crs: Any = None
    active_transform: Any = None

    if RASTERIO_AVAILABLE:
        with rasterio.open(raster_path) as base_src:
            active_crs = base_src.crs
            active_transform = base_src.transform

    # Optional AOI clipping when rasterio is available and geometries intersect
    if RASTERIO_AVAILABLE and field_boundary_geojson is not None:
        try:
            raster_poly = shape(meta.bounds_geojson)
            field_poly = shape(field_boundary_geojson)
            if not raster_poly.is_empty and not field_poly.is_empty and raster_poly.intersects(field_poly):
                with rasterio.open(raster_path) as src:
                    geom_in_crs = (
                        transform_geom("EPSG:4326", src.crs, field_boundary_geojson)
                        if src.crs and src.crs.to_epsg() != 4326
                        else field_boundary_geojson
                    )
                    nodata_fill = src.nodata if src.nodata is not None else -9999.0
                    clipped_arr, clipped_transform = rio_mask(
                        src, [geom_in_crs], crop=True, nodata=nodata_fill, all_touched=True
                    )
                    clipped_path = raster_path.with_name(f"_aoi_{raster_path.name}")
                    out_meta = src.meta.copy()
                    out_meta.update(
                        {
                            "height": clipped_arr.shape[1],
                            "width": clipped_arr.shape[2],
                            "transform": clipped_transform,
                            "nodata": nodata_fill,
                        }
                    )
                    with rasterio.open(clipped_path, "w", **out_meta) as dst:
                        dst.write(clipped_arr)
                    bands_chw, meta = read_raster_bands(clipped_path)
                    active_crs = src.crs
                    active_transform = clipped_transform
                    clipped_path.unlink(missing_ok=True)
                    notes.append("Clipped imagery to field AOI polygon.")
        except Exception as exc:
            notes.append(f"AOI clip skipped ({exc}); using full raster extent.")

    valid_mask = np.all(np.isfinite(bands_chw), axis=0)
    if meta.nodata is not None:
        valid_mask &= np.all(bands_chw != meta.nodata, axis=0)

    # Apply Sentinel-2 SCL cloud / shadow / saturated pixel masking if provided
    if scl_path is not None and scl_path.exists():
        try:
            scl_arr, _ = read_raster_bands(scl_path)
            scl_2d = scl_arr[0]
            if scl_2d.shape != valid_mask.shape and RASTERIO_AVAILABLE and active_transform is not None:
                scl_2d = _reproject_band_to_reference(
                    scl_path,
                    ref_crs=active_crs or rasterio.CRS.from_epsg(4326),
                    ref_transform=active_transform,
                    ref_width=valid_mask.shape[1],
                    ref_height=valid_mask.shape[0],
                    nearest=True,
                    nodata_out=0.0,
                )
            if scl_2d.shape == valid_mask.shape:
                cloud_mask = np.isin(np.round(scl_2d).astype(np.int32), list(SCL_INVALID_CLASSES))
                masked_pct = round(float(cloud_mask.sum()) / max(cloud_mask.size, 1) * 100.0, 2)
                valid_mask &= ~cloud_mask
                bands_chw[:, ~valid_mask] = meta.nodata if meta.nodata is not None else -9999.0
                notes.append(f"SCL quality mask excluded {masked_pct:.1f}% cloud/shadow/invalid pixels.")
        except Exception as exc:
            notes.append(f"SCL cloud mask skipped ({exc}).")

    return bands_chw, meta, valid_mask, notes
