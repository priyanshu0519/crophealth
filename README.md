# Crop Health Monitoring & Disease Region Segmentation

A geospatial crop-monitoring platform for managing farms and fields, inspecting satellite imagery, calculating NDVI, screening candidate vegetation-stress regions with a U-Net workflow, and reviewing results on an interactive MapLibre map.

> **Scientific-use notice:** NDVI and segmentation outputs indicate vegetation reflectance patterns and candidate stress areas. They do not confirm a plant pathogen or diagnose a disease. Validate findings through field scouting, agronomic expertise, and laboratory testing where appropriate.

## Capabilities

- Authentication, role/permission checks, farm and field management.
- Georeferenced field boundaries and interactive GeoJSON overlays.
- GeoTIFF upload and validation, including separate spectral-band uploads.
- Satellite catalogue/acquisition integrations using STAC and Copernicus Data Space / Sentinel Hub configuration.
- NDVI computation, validity masks, summary statistics, histograms, area estimates, and rendered overlays.
- U-Net vegetation-stress segmentation, mask post-processing, candidate-region geometry, and model/runtime metadata.
- Dynamic Web Mercator raster tiles for composite imagery, NDVI, and segmentation overlays.
- Background processing with Celery/Redis or the configured in-process mode.
- Analytics, reports, downloads, and field-sharing endpoints.

Feature availability depends on valid imagery, provider credentials, model weights, storage configuration, and processing mode.

## Architecture

| Layer | Implementation |
|---|---|
| Web application | Next.js 15, React 19, TypeScript, Tailwind CSS |
| Interactive map | MapLibre GL JS; Esri World Imagery, OpenStreetMap, CARTO Light |
| API | FastAPI, Pydantic, SQLAlchemy |
| Spatial database | PostgreSQL/PostGIS; SQLite for lightweight development |
| Raster processing | Rasterio/GDAL, NumPy, Pillow, GeoPandas, Shapely, PyProj |
| Segmentation | PyTorch when available; explicitly labelled exploratory fallback |
| Background jobs | Celery + Redis in Compose |
| Object storage | S3-compatible storage or local filesystem |
| Quality | Pytest, Ruff, Bandit, pip-audit, Vitest, TypeScript, ESLint, npm audit |

### Request flow

1. The browser sends authenticated requests to FastAPI.
2. The API validates permissions and uploads, persists metadata, and stores raster objects.
3. Processing jobs calculate indices and segmentation outputs and persist derived artifacts.
4. MapLibre requests XYZ raster tiles for the current viewport and zoom.
5. The UI presents maps, statistics, and downloadable artifacts.

## Repository layout

~~~text
.
├── backend/
│   ├── app/
│   │   ├── api/routes/       # FastAPI route modules
│   │   ├── core/             # settings, auth, database, storage, logging
│   │   ├── geospatial/       # raster IO, validation, NDVI, area, tiles
│   │   ├── ml/               # inference and segmentation helpers
│   │   ├── models/            # SQLAlchemy models
│   │   ├── schemas/           # API schemas
│   │   ├── services/          # domain services
│   │   └── tasks/             # background task integration
│   ├── migrations/
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── app/                  # Next.js App Router pages
│   ├── components/           # UI, layout, charts, maps
│   ├── lib/                  # API client, auth, utilities
│   └── tests/
├── infrastructure/
│   ├── database/
│   ├── docker/
│   ├── nginx/
│   └── scripts/
├── ml_models/
├── docs/
├── .env.example
└── docker-compose.yml
~~~

## Requirements

For Docker: Docker Engine/Desktop with Compose v2, Git, and network access to configured imagery providers. At least 8 GB RAM is recommended for geospatial and ML processing.

For local development: Python 3.12, Node.js 22, npm, GDAL system libraries/tools, and optionally PostgreSQL/PostGIS and Redis.

## Quick start with Docker Compose

1. Clone the repository:

~~~bash
git clone https://github.com/priyanshu0519/crophealth.git
cd crophealth
~~~

2. Create a local environment file:

~~~bash
# macOS/Linux
cp .env.example .env
# Windows PowerShell
Copy-Item .env.example .env
~~~

3. Edit `.env`. Replace every `CHANGE_ME` value, use a unique database password, and generate a JWT secret of at least 32 characters:

~~~bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
~~~

4. Build and start the stack:

~~~bash
docker compose up --build -d
~~~

5. Inspect service state and logs:

~~~bash
docker compose ps
docker compose logs --tail=100 backend frontend worker
~~~

6. Open the local services:

- Frontend: http://localhost:3000
- API health: http://localhost:8000/api/health
- Swagger UI: http://localhost:8000/docs (not exposed in production mode)
- ReDoc: http://localhost:8000/redoc (not exposed in production mode)
- Object-storage console: http://localhost:9001

Compose includes PostgreSQL/PostGIS, Redis, Versity Gateway (S3-compatible storage), FastAPI, a Celery worker, and Next.js. Nginx is optional under the `production` Compose profile and is not started by the default command.

Stop containers with `docker compose down`. To also delete the persistent database, Redis, and object-storage volumes, run `docker compose down -v` (destructive).

## Run services locally

### Backend

~~~bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
~~~

The settings loader reads the root `.env` file when present. Configure database, storage, task backend, and authentication variables for your chosen local setup.

### Frontend

~~~bash
cd frontend
npm ci
npm run dev
~~~

The frontend API default is `http://localhost:8000/api`. Set `NEXT_PUBLIC_API_BASE_URL` before starting/rebuilding Next.js if the API runs elsewhere.

## Configuration

See [.env.example](.env.example) for the full variable template. Important settings:

| Variable | Purpose |
|---|---|
| `APP_ENV`, `DEBUG` | Runtime mode; production requires debug false |
| `DATABASE_URL` | SQLAlchemy database URL |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Compose database bootstrap |
| `STORAGE_BACKEND`, `LOCAL_STORAGE_ROOT` | Local or S3-compatible storage selection |
| `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET_NAME`, `S3_REGION` | S3-compatible object storage |
| `TASK_BACKEND`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Background task execution |
| `JWT_SECRET_KEY`, `COOKIE_SECURE`, `COOKIE_SAMESITE` | Authentication and cookie security |
| `ALLOWED_ORIGINS` | Comma-separated trusted browser origins |
| `MAX_UPLOAD_SIZE_MB`, `MAX_RASTER_WIDTH`, `MAX_RASTER_HEIGHT`, `MAX_RASTER_BANDS` | Upload and raster validation limits |
| `TILE_SIZE`, `UNET_WEIGHTS_PATH` | Raster processing and model checkpoint |
| `STAC_API_URL`, `STAC_COLLECTION`, `STAC_FALLBACK_URL` | Satellite catalogue endpoints |
| `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` | Optional Copernicus Data Space credentials |
| `SENTINEL_HUB_CLIENT_ID`, `SENTINEL_HUB_CLIENT_SECRET` | Optional Sentinel Hub credentials |
| `NEXT_PUBLIC_API_BASE_URL` | Browser-visible API base URL |

Compose overrides several settings for its container topology (PostgreSQL, S3-compatible storage, Celery/Redis). Review `docker-compose.yml` and `.env.example` together when changing runtime mode.

## Typical user workflow

1. Register/sign in.
2. Create a farm and define field boundaries.
3. Upload a georeferenced multispectral GeoTIFF or aligned individual spectral bands.
4. Confirm acquisition date and Red/NIR band mapping.
5. Start processing and monitor the job.
6. Review NDVI statistics and overlays.
7. Review segmentation output, candidate regions, inference mode, and model metadata.
8. Inspect the field on the map and toggle overlays.
9. Download available raster, mask, GeoJSON, or report artifacts.

A standard Sentinel-2 NDVI workflow uses B04 (Red) and B08 (NIR). A rendered RGB image is not enough to reconstruct an NIR channel.

## Geospatial processing notes

- NDVI is `(NIR - Red) / (NIR + Red)`; non-finite, NoData, and near-zero-denominator pixels are excluded.
- Preserve and validate CRS, geotransform, pixel size, bounds, and band order.
- Separate spectral bands must be aligned to a common grid before stacking.
- Dynamic tile endpoints render 256-pixel PNGs in EPSG:3857 and use XYZ addressing by default; the backend also accepts TMS.
- Empty/out-of-footprint tiles are transparent.
- Satellite/OSM/CARTO basemaps are external tile services. Their coverage and zoom availability are independent of this application's analytical raster API.
- Segmentation may run with trained weights or an exploratory fallback. Check inference metadata before interpreting results.

See [Geospatial processing](docs/GEOSPATIAL.md).

## API documentation

The API registers route groups for authentication, users, farms, fields, location, satellite imagery, processing jobs, NDVI, segmentation, analytics, reports, sharing, and administration under the default `/api` prefix.

For exact methods, request parameters, and response schemas, use Swagger UI at `/docs` or ReDoc at `/redoc` in a non-production environment. These interactive docs are disabled in production. See [API overview](docs/API.md).

## Tests and quality checks

Backend (repository root):

~~~bash
pip install -r backend/requirements.txt
ruff check backend ml_models
bandit -r backend/app ml_models -ll
pip-audit -r backend/requirements.txt
pytest backend/tests -v
~~~

Frontend (from `frontend/`):

~~~bash
npm ci
npm run typecheck
npm run lint
npm test
npm run build
npm audit --audit-level=high
~~~

GitHub Actions runs backend and frontend quality/security jobs on pushes and pull requests to `main`. The frontend CI installs the matching Linux Rollup native binary after `npm ci` because the current lockfile omits its platform-specific package entry.

## Troubleshooting

### Map shows “Map data not yet available” after zooming

Switch between **Sat**, **OSM**, and **Light** in the map layer selector.

- If OSM/Light work but Satellite does not, the message is likely from the external Esri World Imagery service or its coverage/zoom availability. It does not by itself prove that the backend NDVI endpoint failed.
- If basemaps work but an analytical overlay is blank, confirm that the selected field has a processed image/result, that the result reports `is_available=true`, and that the derived raster object exists.
- In browser DevTools → Network, inspect requests to `/api/ndvi/.../tiles/{z}/{x}/{y}.png`, `/api/segmentation/.../tiles/{z}/{x}/{y}.png`, and satellite composite tile routes.
- Check HTTP status and `X-Tile-Status`: `data` means the tile contains pixels; `empty` means it is transparent by design. A `401` suggests authentication, `404` a missing result/object, and `500` a backend error.
- Verify raster bounds, CRS, geotransform, and that the current tile intersects the raster footprint.

### NDVI unavailable

NDVI requires both distinct Red and NIR bands. RGB-only imagery is insufficient. Upload multispectral data, provide valid 1-based band indices, or use the separate Red/NIR upload workflow. Check NoData and reflectance values.

### Tile requests return 401/403

Confirm the user is signed in, the API base URL is correct, cookies are sent, the frontend origin is included in `ALLOWED_ORIGINS`, and cookie settings are consistent with the HTTPS deployment.

### Processing remains queued

Check `docker compose ps redis worker` and `docker compose logs --tail=200 worker`. Verify that API and worker can reach the same Redis broker and object storage.

### Upload/storage errors

Check upload limits, raster dimensions/band limits, S3/local storage configuration, bucket permissions, and worker access to the same persistent objects.

## Security and production checklist

- Replace all development passwords/secrets. Never commit `.env`, credentials, tokens, or private data.
- Use a unique random `JWT_SECRET_KEY` (at least 32 characters); keep `DEBUG=false`.
- Serve over HTTPS; configure secure cookies and an intentional `SameSite` policy.
- Set `ALLOWED_ORIGINS` to exact trusted origins.
- Use durable PostgreSQL/PostGIS and object storage with tested backups.
- Restrict database, Redis, and object-storage network access.
- Run migrations and verify backup/restore procedures.
- Monitor API, worker, storage capacity, and processing failures.
- Review external provider terms, attribution, rate limits, and coverage.
- Verify model checkpoint provenance, training/validation data, class definitions, and metrics before operational use.
- Do not present candidate stress polygons as confirmed disease detections or pesticide prescriptions.

## Further documentation

- [Architecture and data flow](docs/ARCHITECTURE.md)
- [API overview](docs/API.md)
- [Development and testing](docs/DEVELOPMENT.md)
- [Geospatial and raster processing](docs/GEOSPATIAL.md)
- [Operations and security](docs/OPERATIONS.md)
