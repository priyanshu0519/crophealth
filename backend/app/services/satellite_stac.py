from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import numpy as np
from shapely.geometry import shape

from app.core.config import get_settings
from app.core.logging import logger
from app.geospatial.preprocessing import stack_separate_band_rasters
from app.geospatial.raster_io import RASTERIO_AVAILABLE, RasterMetadata

if RASTERIO_AVAILABLE:
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds

ALLOWED_SATELLITE_HOSTS = {
    "catalogue.dataspace.copernicus.eu",
    "zipper.dataspace.copernicus.eu",
    "eodata.dataspace.copernicus.eu",
    "sh.dataspace.copernicus.eu",
    "earth-search.aws.element84.com",
    "sentinel-cogs.s3.us-west-2.amazonaws.com",
    "roda.sentinel-hub.com",
}


class _SentinelHubTokenCache:
    """Thread-safe in-memory OAuth2 bearer token cache with expiry tracking."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._access_token: str | None = None
        self._expires_at: float = 0.0

    def get(self, margin_sec: float = 60.0) -> str | None:
        with self._lock:
            if self._access_token and time.monotonic() < (self._expires_at - margin_sec):
                return self._access_token
            return None

    def set(self, token: str, expires_in_sec: int) -> None:
        with self._lock:
            self._access_token = token
            self._expires_at = time.monotonic() + max(int(expires_in_sec), 30)

    def invalidate(self) -> None:
        with self._lock:
            self._access_token = None
            self._expires_at = 0.0


_token_cache = _SentinelHubTokenCache()


def _resolve_sentinel_hub_credentials(settings: Any) -> tuple[str, str] | None:
    """Return configured Sentinel Hub or CDSE OAuth client credentials if non-empty."""
    sh_id = str(getattr(settings, "sentinel_hub_client_id", "") or "").strip()
    sh_secret = str(getattr(settings, "sentinel_hub_client_secret", "") or "").strip()
    if sh_id and sh_secret:
        return sh_id, sh_secret
    cdse_id = str(getattr(settings, "cdse_client_id", "") or "").strip()
    cdse_secret = str(getattr(settings, "cdse_client_secret", "") or "").strip()
    if cdse_id and cdse_secret:
        return cdse_id, cdse_secret
    return None


def _get_sentinel_hub_access_token(client: httpx.Client, force_refresh: bool = False) -> str:
    """Fetch or reuse Sentinel Hub / CDSE OAuth2 client-credentials token without exposing secrets."""
    settings = get_settings()
    creds = _resolve_sentinel_hub_credentials(settings)
    if creds is None:
        raise RuntimeError(
            "Sentinel Hub / CDSE OAuth credentials are not configured (set SENTINEL_HUB_CLIENT_ID and SENTINEL_HUB_CLIENT_SECRET)."
        )

    if not force_refresh:
        cached = _token_cache.get()
        if cached:
            return cached

    token_url = settings.cdse_token_url
    _validate_safe_satellite_url(token_url)
    client_id, client_secret = creds

    try:
        tok_resp = client.post(
            token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        tok_resp.raise_for_status()
        tok_data = tok_resp.json()
    except httpx.HTTPStatusError as exc:
        _token_cache.invalidate()
        raise RuntimeError(
            f"Sentinel Hub / CDSE OAuth authentication failed (HTTP {exc.response.status_code})."
        ) from exc
    except Exception as exc:
        _token_cache.invalidate()
        raise RuntimeError("Sentinel Hub / CDSE OAuth token request failed.") from exc

    access_token = str(tok_data.get("access_token") or "").strip()
    if not access_token:
        _token_cache.invalidate()
        raise RuntimeError("Sentinel Hub / CDSE OAuth response omitted access_token.")

    expires_in = int(tok_data.get("expires_in") or 300)
    _token_cache.set(access_token, expires_in)
    return access_token


@dataclass
class STACSceneCandidate:
    stac_item_id: str
    collection: str
    provider: str
    acquisition_date: str
    cloud_cover_pct: float | None
    footprint_geojson: dict[str, Any] | None
    assets: dict[str, str]
    has_red_nir: bool
    has_scl: bool


def _validate_safe_satellite_url(url: str) -> str:
    """Prevent SSRF by restricting external fetches to HTTPS on allowlisted Copernicus/Sentinel hosts."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Refused non-HTTPS satellite asset URL.")
    host = parsed.hostname.lower()
    if host not in ALLOWED_SATELLITE_HOSTS and not host.endswith(".dataspace.copernicus.eu"):
        raise ValueError(f"Satellite asset host '{host}' is not in the allowlist.")
    return url


def _extract_s2_assets(raw_assets: dict[str, Any]) -> dict[str, str]:
    """Map Earth Search / Copernicus STAC asset keys to canonical band URLs."""
    mapping: dict[str, str] = {}
    key_candidates = {
        "red": ("red", "B04", "B04_10m"),
        "nir": ("nir", "B08", "B08_10m"),
        "green": ("green", "B03", "B03_10m"),
        "blue": ("blue", "B02", "B02_10m"),
        "scl": ("scl", "SCL", "SCL_20m"),
    }
    for canon, aliases in key_candidates.items():
        for alias in aliases:
            asset = raw_assets.get(alias)
            if isinstance(asset, dict) and isinstance(asset.get("href"), str):
                href = asset["href"]
                if href.startswith("https://"):
                    try:
                        mapping[canon] = _validate_safe_satellite_url(href)
                        break
                    except ValueError:
                        continue
    return mapping


def search_sentinel2_scenes(
    field_boundary_geojson: dict[str, Any],
    start_date: date,
    end_date: date,
    max_cloud_cover: float = 30.0,
    limit: int = 12,
) -> tuple[list[STACSceneCandidate], str]:
    """Discover Sentinel-2 L2A scenes via Copernicus Data Space STAC with Element84 Earth Search fallback."""
    settings = get_settings()
    dt_range = f"{start_date.isoformat()}T00:00:00Z/{end_date.isoformat()}T23:59:59Z"

    # Primary: Copernicus Data Space STAC API; Fallback: Earth Search Sentinel-2 L2A COGs
    endpoints = [
        ("copernicus_stac", f"{settings.stac_api_url.rstrip('/')}/search", settings.stac_collection),
        ("earth_search_cog", f"{settings.stac_fallback_url.rstrip('/')}/search", settings.stac_collection),
    ]

    for provider, search_url, collection in endpoints:
        try:
            _validate_safe_satellite_url(search_url)
            payload = {
                "collections": [collection],
                "intersects": field_boundary_geojson,
                "datetime": dt_range,
                "limit": min(max(limit, 1), 30),
                "query": {"eo:cloud_cover": {"lte": max_cloud_cover}},
            }
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(search_url, json=payload)
                resp.raise_for_status()
                data = resp.json()

            features = data.get("features") or []
            candidates: list[STACSceneCandidate] = []
            for feat in features:
                props = feat.get("properties") or {}
                dt_str = str(props.get("datetime") or "")[:10]
                if not dt_str:
                    continue
                assets = _extract_s2_assets(feat.get("assets") or {})
                # Copernicus STAC often returns s3:// eodata hrefs unless COG/HTTP assets exist;
                # if no HTTPS red+nir assets exist on CDSE without Sentinel Hub credentials, fall back to Earth Search
                if provider == "copernicus_stac" and not ("red" in assets and "nir" in assets):
                    if _resolve_sentinel_hub_credentials(settings) is None:
                        continue
                candidates.append(
                    STACSceneCandidate(
                        stac_item_id=str(feat.get("id")),
                        collection=collection,
                        provider=provider,
                        acquisition_date=dt_str,
                        cloud_cover_pct=float(props["eo:cloud_cover"]) if props.get("eo:cloud_cover") is not None else None,
                        footprint_geojson=feat.get("geometry"),
                        assets=assets,
                        has_red_nir=("red" in assets and "nir" in assets),
                        has_scl=("scl" in assets),
                    )
                )

            if candidates:
                return candidates, provider
        except Exception as exc:
            logger.warning("STAC search on %s failed: %s", provider, exc)

    return [], "none"


def _fetch_cog_window_to_geotiff(
    asset_url: str,
    field_boundary_geojson: dict[str, Any],
    out_path: Path,
) -> None:
    """Read only the buffered AOI window from a Cloud-Optimized GeoTIFF over HTTPS."""
    _validate_safe_satellite_url(asset_url)
    if not RASTERIO_AVAILABLE:
        raise RuntimeError("Rasterio is required for windowed Sentinel-2 COG retrieval.")

    geom = shape(field_boundary_geojson)
    min_lon, min_lat, max_lon, max_lat = geom.bounds
    pad = 0.002  # ~200m buffer around field boundary
    padded_wgs84 = (min_lon - pad, min_lat - pad, max_lon + pad, max_lat + pad)

    with rasterio.Env(GDAL_HTTP_TIMEOUT="30", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(asset_url) as src:
            if src.crs and src.crs.to_epsg() != 4326:
                minx, miny, maxx, maxy = transform_bounds("EPSG:4326", src.crs, *padded_wgs84)
            else:
                minx, miny, maxx, maxy = padded_wgs84

            win = from_bounds(minx, miny, maxx, maxy, transform=src.transform)
            win = win.round_offsets().round_lengths()
            if win.width <= 0 or win.height <= 0:
                raise ValueError("Requested AOI window falls outside satellite tile extent.")
            if win.width > 4096 or win.height > 4096:
                raise ValueError("AOI window exceeds 4096x4096 pixel safeguard for automatic retrieval.")

            data = src.read(1, window=win)
            win_transform = src.window_transform(win)
            meta = src.meta.copy()
            meta.update(
                {
                    "driver": "GTiff",
                    "height": data.shape[0],
                    "width": data.shape[1],
                    "count": 1,
                    "transform": win_transform,
                    "compress": "deflate",
                }
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with rasterio.open(out_path, "w", **meta) as dst:
                dst.write(data, 1)


def _fetch_sentinel_hub_process_geotiff(
    field_boundary_geojson: dict[str, Any],
    acquisition_date: str,
    out_stack_path: Path,
    out_scl_path: Path,
) -> tuple[RasterMetadata, dict[str, int], str]:
    """Retrieve aligned B02, B03, B04, B08 + SCL from Sentinel Hub Process API using OAuth2."""
    settings = get_settings()
    process_url = f"{settings.sentinel_hub_base_url.rstrip('/')}/api/v1/process"
    _validate_safe_satellite_url(process_url)

    evalscript = """
    //VERSION=3
    function setup() {
      return {
        input: [{ bands: ["B02", "B03", "B04", "B08", "SCL"], units: "DN" }],
        output: { id: "default", bands: 5, sampleType: "FLOAT32" }
      };
    }
    function evaluatePixel(s) {
      return [s.B02, s.B03, s.B04, s.B08, s.SCL];
    }
    """
    geom = shape(field_boundary_geojson)
    minx, miny, maxx, maxy = geom.bounds
    req_body = {
        "input": {
            "bounds": {"bbox": [minx, miny, maxx, maxy], "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
            "data": [
                {
                    "type": "sentinel-2-l2a",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{acquisition_date}T00:00:00Z",
                            "to": f"{acquisition_date}T23:59:59Z",
                        }
                    },
                }
            ],
        },
        "output": {
            "resx": 0.0001,
            "resy": 0.0001,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": evalscript,
    }

    with httpx.Client(timeout=float(settings.auto_acquisition_timeout_sec)) as client:
        access_token = _get_sentinel_hub_access_token(client)
        proc_resp = client.post(
            process_url,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "image/tiff"},
            json=req_body,
        )
        if proc_resp.status_code == 401:
            _token_cache.invalidate()
            access_token = _get_sentinel_hub_access_token(client, force_refresh=True)
            proc_resp = client.post(
                process_url,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "image/tiff"},
                json=req_body,
            )
        proc_resp.raise_for_status()

    raw_5band = out_stack_path.with_name("_sh_5band.tif")
    raw_5band.write_bytes(proc_resp.content)

    with rasterio.open(raw_5band) as src:
        arr = src.read().astype(np.float32)
        meta_4 = src.meta.copy()
        meta_4.update({"count": 4, "nodata": -9999.0, "compress": "deflate"})
        with rasterio.open(out_stack_path, "w", **meta_4) as d4:
            d4.write(arr[:4])
        meta_1 = src.meta.copy()
        meta_1.update({"count": 1, "nodata": 0.0, "compress": "deflate"})
        with rasterio.open(out_scl_path, "w", **meta_1) as d1:
            d1.write(arr[4:5])

    raw_5band.unlink(missing_ok=True)
    from app.geospatial.raster_io import open_raster_metadata

    return (
        open_raster_metadata(out_stack_path),
        {"blue": 1, "green": 2, "red": 3, "nir": 4},
        "Retrieved aligned Sentinel-2 L2A bands via Sentinel Hub Process API.",
    )


def retrieve_sentinel2_scene_for_field(
    *,
    field_boundary_geojson: dict[str, Any],
    acquisition_date: str,
    assets: dict[str, str],
    work_dir: Path,
) -> tuple[Path, Path | None, RasterMetadata, dict[str, int], str]:
    """Download Sentinel-2 B04/B08 (+ optional B02/B03/SCL) and feed unified preprocessing stack."""
    settings = get_settings()
    out_stack = work_dir / "sentinel2_stack.tif"
    out_scl = work_dir / "sentinel2_scl.tif"

    if not ("red" in assets and "nir" in assets) and _resolve_sentinel_hub_credentials(settings) is not None:
        meta, band_map, notes = _fetch_sentinel_hub_process_geotiff(
            field_boundary_geojson=field_boundary_geojson,
            acquisition_date=acquisition_date,
            out_stack_path=out_stack,
            out_scl_path=out_scl,
        )
        return out_stack, out_scl if out_scl.exists() else None, meta, band_map, notes

    band_paths: dict[str, Path] = {}
    for band_name in ("blue", "green", "red", "nir"):
        if band_name in assets:
            band_file = work_dir / f"{band_name}.tif"
            _fetch_cog_window_to_geotiff(assets[band_name], field_boundary_geojson, band_file)
            band_paths[band_name] = band_file

    scl_file: Path | None = None
    if "scl" in assets:
        try:
            candidate_scl = work_dir / "scl_raw.tif"
            _fetch_cog_window_to_geotiff(assets["scl"], field_boundary_geojson, candidate_scl)
            scl_file = candidate_scl
        except Exception as exc:
            logger.warning("Optional SCL band fetch skipped: %s", exc)

    meta, band_map, notes = stack_separate_band_rasters(
        band_paths=band_paths,
        output_path=out_stack,
        field_boundary_geojson=field_boundary_geojson,
        scl_path=scl_file,
        scl_output_path=out_scl if scl_file is not None else None,
    )
    return out_stack, out_scl if out_scl.exists() else None, meta, band_map, notes
