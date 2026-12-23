#!/usr/bin/env bash
set -euo pipefail

# TeacherCopilot-AI PostgreSQL Restore & Verification Script (M3: supports .dump and .dump.enc)
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <path-to-pg-dump-or-enc-file>" >&2
  exit 1
fi

INPUT_FILE="$1"
COMPOSE_FILE="${COMPOSE_FILE:-deploy/docker-compose.yml}"
ENV_FILE="${ENV_FILE:-.env}"
BACKUP_ENCRYPTION_KEY="${BACKUP_ENCRYPTION_KEY:-}"

test -s "${INPUT_FILE}" || { echo "Dump file not found or empty: ${INPUT_FILE}" >&2; exit 1; }

DUMP_FILE="${INPUT_FILE}"
TMP_DEC=""
cleanup() {
  if [[ -n "${TMP_DEC}" && -f "${TMP_DEC}" ]]; then
    rm -f "${TMP_DEC}"
  fi
}
trap cleanup EXIT

if [[ "${INPUT_FILE}" == *.enc ]]; then
  if [[ -z "${BACKUP_ENCRYPTION_KEY}" ]]; then
    echo "ERROR: Encrypted backup (${INPUT_FILE}) requires BACKUP_ENCRYPTION_KEY env var." >&2
    exit 1
  fi
  umask 077
  TMP_DEC="$(mktemp /tmp/tc_restore_XXXXXX.dump)"
  echo "[restore] Decrypting ${INPUT_FILE} with OpenSSL AES-256-CBC (PBKDF2)..."
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 \
    -in "${INPUT_FILE}" -out "${TMP_DEC}" -pass env:BACKUP_ENCRYPTION_KEY
  DUMP_FILE="${TMP_DEC}"
fi

echo "[restore] Stopping api and worker to avoid concurrent writes..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" stop api worker

echo "[restore] Restoring PostgreSQL from ${INPUT_FILE}..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T postgres \
  pg_restore --clean --if-exists --no-owner \
  -U "${POSTGRES_USER:-teacher_copilot}" -d "${POSTGRES_DB:-teacher_copilot}" \
  < "${DUMP_FILE}"

echo "[restore] Starting api and worker..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" start api worker

echo "[restore] Verifying Alembic revision..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T api alembic current
echo "[restore] Restore completed and verified."
