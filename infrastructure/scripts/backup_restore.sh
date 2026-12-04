#!/usr/bin/env bash
set -euo pipefail

# CropSight PostgreSQL/PostGIS Backup & Recovery Verification Script
BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
DB_CONTAINER="${DB_CONTAINER:-crop-health-postgres}"
POSTGRES_USER="${POSTGRES_USER:-crop_app}"
POSTGRES_DB="${POSTGRES_DB:-crop_health}"
DUMP_FILE="${BACKUP_DIR}/crop_health_${TIMESTAMP}.dump"

mkdir -p "${BACKUP_DIR}"

echo "[1/3] Creating compressed PostGIS custom-format backup: ${DUMP_FILE}"
docker exec -t "${DB_CONTAINER}" pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -Fc > "${DUMP_FILE}"

echo "[2/3] Verifying archive integrity with pg_restore --list"
docker exec -i "${DB_CONTAINER}" pg_restore --list < "${DUMP_FILE}" > /dev/null

echo "[3/3] Backup verified successfully ($(du -h "${DUMP_FILE}" | cut -f1))."
