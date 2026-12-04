# Operations, configuration, and security

## Runtime services

The default Compose stack defines PostgreSQL/PostGIS, Redis, Versity Gateway (S3-compatible storage), FastAPI, a Celery worker, Next.js, and optional Nginx under the `production` profile.

Useful commands:

~~~bash
docker compose ps
docker compose logs --tail=200 backend
docker compose logs --tail=200 worker
docker compose logs --tail=200 frontend
docker compose restart backend worker
docker compose down
~~~

Compose volumes `pgdata`, `redisdata`, and `miniodata` persist data across container recreation. `docker compose down -v` deletes these persisted volumes.

## Environment and secrets

Use `.env.example` as a variable reference, not a production secrets file. Store production secrets in a secret manager. Required controls:
- Unique database and object-storage credentials.
- Random `JWT_SECRET_KEY` of at least 32 characters.
- `APP_ENV=production` and `DEBUG=false`.
- Exact trusted `ALLOWED_ORIGINS`.
- HTTPS with secure cookies and an intentional `SameSite` policy.
- Private network access for database, Redis, and object storage.
- Durable, access-controlled object storage and tested backups.

The settings validator rejects production configuration with debug enabled, a short JWT secret, or the CHANGE_ME placeholder. Compose supplies development fallback values for some services; override them before public deployment.

## Database migrations

The backend container starts the API after running `alembic upgrade head`. For manual operations:

~~~bash
cd backend
alembic upgrade head
alembic current
~~~

Back up the database before production migrations and validate against staging first.

## Object storage

API and worker must use the same storage backend, endpoint, bucket, and credentials. Ensure the bucket exists or the service account can create it. Local storage requires a persistent writable directory shared with the worker. S3-compatible storage requires a reachable endpoint and durable backing volume/service.

## Monitoring and recovery

- Monitor backend, worker, database, Redis, and object-storage health.
- Track failed/long-running processing jobs and inspect worker logs.
- Alert on upload failures, object retrieval errors, elevated 5xx responses, and storage capacity.
- Back up database metadata and original/derived raster objects together.
- Test restoring both database and object storage; metadata without raster objects is incomplete.
- Avoid logging credentials, tokens, or raw uploaded file contents.

## External services

Satellite catalogue, Sentinel Hub/Copernicus authentication, and basemap tile services are external dependencies. Configure provider credentials only on the server. Review terms, quotas, attribution, rate limits, and coverage.

## Scientific and operational limitations

NDVI thresholds and segmentation masks are screening aids. Model outputs depend on training data, crop type, acquisition timing, sensor calibration, cloud/shadow masking, and georeferencing quality. Do not use candidate stress areas as confirmed disease findings or automated pesticide prescriptions.
