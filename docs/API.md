# API overview

## Base URL and interactive schema

The default API prefix is `/api`. When `APP_ENV` is not `production`, FastAPI exposes Swagger UI at `/docs` and ReDoc at `/redoc`. The application disables these interactive documentation routes in production. Use the running development API as the source of truth for exact methods, parameters, and schemas.

## Route groups

The application registers these route modules under the configured prefix:

| Route group | Responsibility |
|---|---|
| Authentication | Registration, login, refresh/logout, password recovery |
| Users | Current user and profile operations |
| Farms | Farm records and access-scoped farm operations |
| Fields | Field records and geospatial boundaries |
| Location | GPS coordinate inspection and field matching |
| Satellite imagery | GeoTIFF upload, separate-band upload, imagery metadata, composite tiles |
| Processing jobs | Submit and monitor image-processing jobs |
| NDVI | Result listing/detail, PNG overlay, XYZ/TMS tiles, GeoTIFF download |
| Segmentation | Model metadata/results, overlay, XYZ/TMS tiles, mask and GeoJSON downloads |
| Analytics | Aggregated crop-health metrics |
| Reports | Report generation and download |
| Sharing | Share field/farm resources with authorized users |
| Administration | Administrative operations |

## Important raster endpoints

The route patterns include:

- `GET /api/ndvi/{ndvi_id}/tiles/{z}/{x}/{y}.png?scheme=xyz`
- `GET /api/segmentation/{seg_id}/tiles/{z}/{x}/{y}.png?scheme=xyz`
- Satellite composite tile routes are exposed by the satellite imagery router.

Tile endpoints require an authenticated user with access to the underlying field. They return `image/png`; `X-Tile-Status` is `data` or `empty`. Empty tiles are transparent rather than errors.

Other useful routes include `GET /api/health`, NDVI overlay/download routes, and segmentation overlay/mask/GeoJSON downloads.

## Browser authentication

The frontend API helper uses `credentials: "include"`. For non-GET/HEAD/OPTIONS methods it sends `X-CSRF-Token` when available. The backend CORS configuration must list the exact frontend origin and allow credentials.

Do not put access tokens or secrets in browser-visible environment variables. `NEXT_PUBLIC_*` values are public build-time configuration.

## Common errors

- `400`: invalid request, band mapping, or tile coordinate.
- `401`: missing/expired authentication.
- `403`: authenticated user lacks permission/resource access.
- `404`: result or stored raster object is unavailable.
- `413`: upload exceeds configured size limit.
- `500`: unexpected server failure; inspect backend logs.

The global exception handler returns a generic 500 detail to clients and records the exception in server logs.
