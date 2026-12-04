# Architecture and data flow

## System boundaries

The browser owns presentation and interactive map state. FastAPI owns authorization, metadata persistence, raster validation, processing orchestration, and file/tile delivery.

## Components

- **Next.js frontend**: App Router pages, UI, charts, authentication context, typed API client, and MapLibre maps.
- **FastAPI backend**: API route groups, Pydantic schemas, permission dependencies, services, and SQLAlchemy models.
- **PostgreSQL/PostGIS**: users, farms, field geometry, imagery metadata, processing jobs, analysis outputs, and sharing records.
- **Object storage**: original imagery and derived rasters/masks/overlays. Local filesystem and S3-compatible backends are supported.
- **Task execution**: in-process background execution or Celery through Redis.
- **Geospatial/ML**: Rasterio/GDAL, NumPy, Pillow, GeoPandas, Shapely, PyProj, and PyTorch when available.

## Processing flow

1. A user creates a farm and field boundary.
2. An authorized user uploads a GeoTIFF or separate aligned spectral-band files.
3. The API validates file type, dimensions, band count, CRS/georeferencing, file size, and band mapping.
4. The API stores raster bytes and metadata, then creates/dispatches a processing job.
5. The worker computes NDVI and segmentation, then persists derived rasters, statistics, and metadata.
6. The API exposes summary records, downloads, GeoJSON candidate regions, and raster tile endpoints.
7. MapLibre overlays those results on a third-party basemap and requests only tiles in the current viewport.

## Raster tiles

Analytical tile endpoints use Web Mercator (EPSG:3857), 256-pixel PNG tiles, and XYZ `{z}/{x}/{y}` addressing by default. The backend also accepts `scheme=tms` and normalizes the row index to XYZ. Rasterio's `WarpedVRT` is used when available; a NumPy sampler is retained for lightweight fallback/test environments. Empty tiles are transparent and report `X-Tile-Status: empty`; tiles containing pixels report `X-Tile-Status: data`.

Basemaps are independent services:
- Esri World Imagery (Satellite)
- OpenStreetMap
- CARTO Light

A basemap provider's coverage notice does not establish that an application raster tile failed. Diagnose basemaps and analytical overlays independently.

## Authentication and authorization

The frontend API client sends browser credentials, adds the CSRF token to unsafe requests, and attempts token refresh after eligible 401 responses. Backend route dependencies enforce authentication, permissions, and farm/field access. Configure CORS origins and cookie attributes for the actual deployment origin.

## Trust boundaries

- Uploaded rasters are untrusted input and must pass backend validation.
- Object storage is private application storage; never expose its credentials to the browser.
- Model predictions are screening signals, not confirmed disease diagnoses.
- Basemap and satellite catalogue services are external dependencies with independent uptime, coverage, attribution, and terms.
