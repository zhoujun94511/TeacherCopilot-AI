#!/usr/bin/env bash
set -euo pipefail

# TeacherCopilot-AI PostgreSQL + MinIO Backup Script (M3: restricted permissions + optional AES-256 encryption)
umask 077

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
COMPOSE_FILE="${COMPOSE_FILE:-deploy/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"
BACKUP_ENCRYPTION_KEY="${BACKUP_ENCRYPTION_KEY:-}"

mkdir -p "${BACKUP_DIR}/pg" "${BACKUP_DIR}/minio"
chmod 700 "${BACKUP_DIR}" "${BACKUP_DIR}/pg" "${BACKUP_DIR}/minio"

PG_OUT="${BACKUP_DIR}/pg/tc_${TIMESTAMP}.dump"
MINIO_OUT="${BACKUP_DIR}/minio/minio_${TIMESTAMP}.tar.gz"

echo "[backup] Dumping PostgreSQL..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T postgres \
  pg_dump --format=custom --no-owner -U "${POSTGRES_USER:-teacher_copilot}" "${POSTGRES_DB:-teacher_copilot}" \
  > "${PG_OUT}"

echo "[backup] Verifying dump file is non-empty..."
test -s "${PG_OUT}"

echo "[backup] Archiving MinIO /data volume..."
MINIO_TMP="${BACKUP_DIR}/minio/.tmp_${TIMESTAMP}"
rm -rf "${MINIO_TMP}"
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" cp minio:/data "${MINIO_TMP}"
tar -czf "${MINIO_OUT}" -C "${MINIO_TMP}" .
rm -rf "${MINIO_TMP}"
test -s "${MINIO_OUT}"

if [ -n "${BACKUP_ENCRYPTION_KEY}" ]; then
  echo "[backup] Encrypting backups with OpenSSL AES-256-CBC (PBKDF2)..."
  openssl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -in "${PG_OUT}" -out "${PG_OUT}.enc" -pass env:BACKUP_ENCRYPTION_KEY
  openssl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -in "${MINIO_OUT}" -out "${MINIO_OUT}.enc" -pass env:BACKUP_ENCRYPTION_KEY
  rm -f "${PG_OUT}" "${MINIO_OUT}"
  PG_OUT="${PG_OUT}.enc"
  MINIO_OUT="${MINIO_OUT}.enc"
  chmod 600 "${PG_OUT}" "${MINIO_OUT}"
else
  chmod 600 "${PG_OUT}" "${MINIO_OUT}"
  echo "[backup] WARN: BACKUP_ENCRYPTION_KEY not set; backup files stored unencrypted (mode 600)."
fi

echo "[backup] Pruning backups older than 30 days..."
find "${BACKUP_DIR}/pg" \( -name "tc_*.dump" -o -name "tc_*.dump.enc" \) -mtime +30 -delete
find "${BACKUP_DIR}/minio" \( -name "minio_*.tar.gz" -o -name "minio_*.tar.gz.enc" \) -mtime +30 -delete

echo "[backup] Completed: ${PG_OUT} & ${MINIO_OUT}"
