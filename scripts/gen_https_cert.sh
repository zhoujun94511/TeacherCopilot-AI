#!/usr/bin/env bash
set -euo pipefail

# TeacherCopilot-AI Self-Signed / LAN SAN HTTPS Certificate Generator (H2)
# Usage: ./scripts/gen_https_cert.sh [domain_or_ip] [days]
# Example: ./scripts/gen_https_cert.sh 192.168.1.100 365

HOST="${1:-localhost}"
DAYS="${2:-365}"
OUT_DIR="${OUT_DIR:-deploy/nginx/certs}"

mkdir -p "${OUT_DIR}"
chmod 700 "${OUT_DIR}"

SAN="DNS:localhost,IP:127.0.0.1"
if [[ "${HOST}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  SAN="${SAN},IP:${HOST}"
elif [[ "${HOST}" != "localhost" ]]; then
  SAN="${SAN},DNS:${HOST}"
fi

echo "[https-cert] Generating RSA-2048 self-signed certificate for ${HOST} (SAN: ${SAN}, ${DAYS} days)..."
MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL="*" openssl req -x509 -nodes -newkey rsa:2048 \
  -keyout "${OUT_DIR}/privkey.pem" \
  -out "${OUT_DIR}/fullchain.pem" \
  -days "${DAYS}" \
  -subj "/CN=${HOST}/O=TeacherCopilot-AI" \
  -addext "subjectAltName=${SAN}"

chmod 600 "${OUT_DIR}/privkey.pem"
chmod 644 "${OUT_DIR}/fullchain.pem"

echo "[https-cert] Generated:"
echo "  Certificate : ${OUT_DIR}/fullchain.pem"
echo "  Private Key : ${OUT_DIR}/privkey.pem"
echo "[https-cert] Mount ${OUT_DIR} to /etc/nginx/certs in deploy/docker-compose.yml and enable the 443 block in deploy/nginx/nginx.conf."
