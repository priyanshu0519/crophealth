from __future__ import annotations

import math
from typing import Any

from shapely.geometry import MultiPolygon, Polygon, shape

try:
    from pyproj import Geod

    _WGS84_GEOD = Geod(ellps="WGS84")
    PYPROJ_AVAILABLE = True
except (ImportError, OSError):
    _WGS84_GEOD = None
    PYPROJ_AVAILABLE = False

_WGS84_A = 6378137.0
_WGS84_E2 = 0.00669437999014


def _ring_geodesic_area_m2(coords: list[tuple[float, float]]) -> float:
    """Compute signed geodesic area (m^2) on WGS84 sphere/ellipsoid for a closed lon/lat ring."""
    if len(coords) < 4:
        return 0.0
    area = 0.0
    n = len(coords)
    for i in range(n - 1):
        lon1, lat1 = math.radians(coords[i][0]), math.radians(coords[i][1])
        lon2, lat2 = math.radians(coords[i + 1][0]), math.radians(coords[i + 1][1])
        area += (lon2 - lon1) * (2.0 + math.sin(lat1) + math.sin(lat2))
    # Mean authalic radius of WGS84 ellipsoid
    r_authalic = 6371007.1809
    return abs(area * (r_authalic**2) / 2.0)


def _polygon_area_m2_fallback(poly: Polygon) -> float:
    ext_area = _ring_geodesic_area_m2(list(poly.exterior.coords))
    holes_area = sum(_ring_geodesic_area_m2(list(ring.coords)) for ring in poly.interiors)
    return max(0.0, ext_area - holes_area)


def polygon_area_hectares(geojson_geom: dict[str, Any]) -> float:
    """Compute accurate geodesic area in hectares for a WGS84 GeoJSON Polygon/MultiPolygon."""
    geom = shape(geojson_geom)
    if geom.is_empty:
        return 0.0

    if PYPROJ_AVAILABLE and _WGS84_GEOD is not None:
        area_m2, _ = _WGS84_GEOD.geometry_area_perimeter(geom)
        return round(abs(area_m2) / 10000.0, 4)

    if isinstance(geom, Polygon):
        return round(_polygon_area_m2_fallback(geom) / 10000.0, 4)
    if isinstance(geom, MultiPolygon):
        total = sum(_polygon_area_m2_fallback(p) for p in geom.geoms)
        return round(total / 10000.0, 4)
    return 0.0


def pixel_area_hectares(
    crs_epsg: int | None,
    pixel_scale_x: float,
    pixel_scale_y: float,
    center_lat_deg: float = 0.0,
) -> float:
    """Compute single-pixel area in hectares, handling geographic vs projected CRSs."""
    sx = abs(float(pixel_scale_x))
    sy = abs(float(pixel_scale_y))
    if sx == 0 or sy == 0:
        return 0.0

    # Geographic CRS (e.g., EPSG:4326 or degree-scale fallback)
    if crs_epsg in (4326, 4269, None) and sx < 1.0 and sy < 1.0:
        lat_rad = math.radians(center_lat_deg)
        sin_lat = math.sin(lat_rad)
        denom = math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
        # Meters per degree latitude & longitude on WGS84 ellipsoid
        m_per_deg_lat = (math.pi / 180.0) * (_WGS84_A * (1.0 - _WGS84_E2)) / (denom**3)
        m_per_deg_lon = (math.pi / 180.0) * (_WGS84_A * math.cos(lat_rad)) / denom
        area_m2 = (sx * m_per_deg_lon) * (sy * m_per_deg_lat)
        return area_m2 / 10000.0

    # Web Mercator (EPSG:3857) requires cos^2(lat) scale factor
    if crs_epsg == 3857:
        lat_rad = math.radians(center_lat_deg)
        scale_factor = math.cos(lat_rad) ** 2
        return (sx * sy * scale_factor) / 10000.0

    # Projected metric CRS (e.g., UTM zones)
    return (sx * sy) / 10000.0


def geodesic_distance_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Compute geodesic surface distance in meters between two WGS84 lon/lat coordinates."""
    if PYPROJ_AVAILABLE and _WGS84_GEOD is not None:
        _, _, distance_m = _WGS84_GEOD.inv(lon1, lat1, lon2, lat2)
        return round(abs(float(distance_m)), 2)

    r_earth = 6371008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return round(2.0 * r_earth * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a))), 2)
