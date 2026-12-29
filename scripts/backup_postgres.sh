#!/usr/bin/env bash
set -euo pipefail

# Timestamped PostgreSQL backup script for Erris.
# Credentials are read from environment variables (PGHOST, PGPORT, PGUSER, PGDATABASE, PGPASSWORD).
# Usage: BACKUP_DIR=/var/backups/erris RETENTION_DAYS=14 ./scripts/backup_postgres.sh

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET_FILE="${BACKUP_DIR}/erris_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"

if [[ -e "${TARGET_FILE}" ]]; then
  echo "ERROR: Backup file ${TARGET_FILE} already exists; refusing to overwrite." >&2
  exit 1
fi

echo "Starting PostgreSQL backup to ${TARGET_FILE}..."
pg_dump --format=plain --no-owner --no-acl | gzip -9 > "${TARGET_FILE}.tmp"
mv "${TARGET_FILE}.tmp" "${TARGET_FILE}"

echo "Backup complete: ${TARGET_FILE}"

if [[ "${RETENTION_DAYS}" -gt 0 ]]; then
  find "${BACKUP_DIR}" -name "erris_*.sql.gz" -type f -mtime +"${RETENTION_DAYS}" -delete
fi
