#!/usr/bin/env bash
# TeacherCopilot-AI Android 一键打包脚本（macOS / Linux，支持 debug / release、APK / AAB、ADB 真机安装）
# 用法:
#   ./scripts/build_android.sh debug [--lan-ip | --api-url URL] [--install] [--test]
#   ./scripts/build_android.sh release [--aab] [--api-url URL] [--install] [--test]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ANDROID_DIR="${PROJECT_ROOT}/apps/android"
DIST_DIR="${PROJECT_ROOT}/dist/android"

BUILD_TYPE="debug"
FORMAT="apk"
API_URL=""
USE_LAN_IP=0
DO_INSTALL=0
RUN_TESTS=0

usage() {
  cat <<'EOF'
Usage: ./scripts/build_android.sh [debug|release] [options]
Options:
  --aab               Build Play Store AAB bundle instead of APK
  --api-url <url>     Inject API base URL (or bare IP, auto-expanded to http://<ip>:8080/api/v1)
  --lan-ip            Auto-detect local LAN IPv4 for debug build (http://<ip>:8080/api/v1)
  --install           Install built APK onto connected ADB device and launch
  --test              Run :sync:test and :app:testDebugUnitTest before packaging
  -h, --help          Show this help
EOF
}

if [[ $# -gt 0 && ( "$1" == "debug" || "$1" == "release" ) ]]; then
  BUILD_TYPE="$1"
  shift
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --aab)       FORMAT="aab"; shift ;;
    --api-url)   API_URL="${2:-}"; shift 2 ;;
    --lan-ip)    USE_LAN_IP=1; shift ;;
    --install)   DO_INSTALL=1; shift ;;
    --test)      RUN_TESTS=1; shift ;;
    -h|--help)   usage; exit 0 ;;
    *)           echo "[ERR] Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

detect_lan_ip() {
  python3 -c '
import socket
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("8.8.8.8", 80))
    print(s.getsockname()[0])
    s.close()
except Exception:
    print("127.0.0.1")
'
}

normalize_url() {
  local raw="$1"
  raw="${raw%/}"
  [[ -z "$raw" ]] && return 0
  if [[ ! "$raw" =~ ^https?:// ]]; then
    if [[ ! "$raw" =~ :[0-9]+(/|$) ]]; then
      raw="${raw}:8080"
    fi
    raw="http://${raw}"
  fi
  if [[ ! "$raw" =~ /api/v1$ ]]; then
    raw="${raw}/api/v1"
  fi
  echo "$raw"
}

echo "============================================================"
echo "  TeacherCopilot-AI Android Build (${BUILD_TYPE} / ${FORMAT})"
echo "============================================================"

if [[ -x "${ANDROID_DIR}/gradlew" ]]; then
  GRADLE_CMD="${ANDROID_DIR}/gradlew"
elif command -v gradle >/dev/null 2>&1; then
  GRADLE_CMD="gradle"
else
  echo "[ERR] gradle / gradlew not found in PATH." >&2
  exit 1
fi

CAP_TYPE="Debug"
[[ "$BUILD_TYPE" == "release" ]] && CAP_TYPE="Release"

GRADLE_ARGS=()
[[ "$RUN_TESTS" -eq 1 ]] && GRADLE_ARGS+=(":sync:test" ":app:testDebugUnitTest")
if [[ "$FORMAT" == "aab" ]]; then
  GRADLE_ARGS+=(":app:bundle${CAP_TYPE}")
else
  GRADLE_ARGS+=(":app:assemble${CAP_TYPE}")
fi

RESOLVED_URL=""
if [[ -n "$API_URL" ]]; then
  RESOLVED_URL="$(normalize_url "$API_URL")"
elif [[ "$USE_LAN_IP" -eq 1 && "$BUILD_TYPE" == "debug" ]]; then
  LAN_IP="$(detect_lan_ip)"
  RESOLVED_URL="http://${LAN_IP}:8080/api/v1"
fi

if [[ -n "$RESOLVED_URL" ]]; then
  PROP_KEY="TC_DEV_API_BASE_URL"
  [[ "$BUILD_TYPE" == "release" ]] && PROP_KEY="TC_PROD_API_BASE_URL"
  GRADLE_ARGS+=("-P${PROP_KEY}=${RESOLVED_URL}")
  echo "  [OK] Injected ${PROP_KEY}=${RESOLVED_URL}"
fi

if [[ "$BUILD_TYPE" == "release" && ! -f "${ANDROID_DIR}/release.properties" && -z "${TC_RELEASE_STORE_FILE:-}" ]]; then
  echo "  [WARN] apps/android/release.properties not found; Release APK/AAB will be unsigned."
fi

echo "  Running: ${GRADLE_CMD} ${GRADLE_ARGS[*]}"
(cd "${ANDROID_DIR}" && "${GRADLE_CMD}" "${GRADLE_ARGS[@]}")

if [[ "$FORMAT" == "aab" ]]; then
  SEARCH_DIR="${ANDROID_DIR}/app/build/outputs/bundle/${BUILD_TYPE}"
  ARTIFACT="$(ls -t "${SEARCH_DIR}"/*.aab 2>/dev/null | head -n 1 || true)"
else
  SEARCH_DIR="${ANDROID_DIR}/app/build/outputs/apk/${BUILD_TYPE}"
  ARTIFACT="$(ls -t "${SEARCH_DIR}"/*.apk 2>/dev/null | head -n 1 || true)"
fi

if [[ -z "$ARTIFACT" || ! -f "$ARTIFACT" ]]; then
  echo "[ERR] Build finished but no .${FORMAT} artifact found in ${SEARCH_DIR}" >&2
  exit 1
fi

mkdir -p "${DIST_DIR}"
STAMP="$(date +%Y%m%d_%H%M)"
DEST_PATH="${DIST_DIR}/TeacherCopilot-${BUILD_TYPE}-${STAMP}.${FORMAT}"
cp -f "${ARTIFACT}" "${DEST_PATH}"

SIZE_HUMAN="$(du -h "${DEST_PATH}" | awk '{print $1}')"
SHA256="$(shasum -a 256 "${DEST_PATH}" 2>/dev/null | awk '{print $1}' || sha256sum "${DEST_PATH}" | awk '{print $1}')"

echo ""
echo "  [OK] Build succeeded!"
echo "  [OK] Artifact: ${DEST_PATH}"
echo "  [OK] Size:     ${SIZE_HUMAN}"
echo "  [OK] SHA-256:  ${SHA256}"

if [[ "$DO_INSTALL" -eq 1 ]]; then
  if [[ "$FORMAT" != "apk" ]]; then
    echo "  [WARN] --install only supports APK (got AAB); skipped."
  elif ! command -v adb >/dev/null 2>&1; then
    echo "  [WARN] adb not found in PATH; install manually: ${DEST_PATH}"
  else
    echo "  Installing via adb..."
    adb install -r "${DEST_PATH}"
    adb shell am start -n com.teachercopilot.app/.MainActivity >/dev/null 2>&1 || true
    echo "  [OK] Installed and launched TeacherCopilot on connected Android device!"
  fi
fi
