#!/usr/bin/env bash
# TeacherCopilot-AI iOS 一键打包脚本（macOS + Xcode 专用，支持 debug / release、真机安装与 .xcarchive / .ipa 导出）
# 用法:
#   ./scripts/build_ios.sh debug [--sim] [--install] [--device-id UDID] [--test]
#   ./scripts/build_ios.sh release [--api-url URL] [--export-method app-store|ad-hoc|development] [--unsigned] [--test]

set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "[ERR] iOS builds require macOS + Xcode (detected: $(uname -s))." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
IOS_DIR="${PROJECT_ROOT}/apps/ios"
DIST_DIR="${PROJECT_ROOT}/dist/ios"
DERIVED_DIR="/tmp/tc_ios_pkg_derived"

BUILD_TYPE="debug"
USE_SIM=0
DO_INSTALL=0
DEVICE_ID=""
API_URL=""
EXPORT_METHOD="development"
UNSIGNED=0
RUN_TESTS=0

usage() {
  cat <<'EOF'
Usage: ./scripts/build_ios.sh [debug|release] [options]
Options:
  --sim                     Build for iOS Simulator (debug mode)
  --install                 Install & launch Debug .app on connected physical iPhone (via devicectl, no WDA)
  --device-id <id>          Target physical iPhone CoreDevice UUID (auto-detected if omitted)
  --api-url <url>           Override TC_API_BASE_URL for this build
  --export-method <method>  IPA export method for release: development | ad-hoc | app-store (default: development)
  --unsigned                Skip signing & IPA export (CI build / archive validation only)
  --test                    Run swift test and plutil lint before building
  -h, --help                Show this help
EOF
}

if [[ $# -gt 0 && ( "$1" == "debug" || "$1" == "release" ) ]]; then
  BUILD_TYPE="$1"
  shift
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --sim)           USE_SIM=1; shift ;;
    --install)       DO_INSTALL=1; shift ;;
    --device-id)     DEVICE_ID="${2:-}"; shift 2 ;;
    --api-url)       API_URL="${2:-}"; shift 2 ;;
    --export-method) EXPORT_METHOD="${2:-development}"; shift 2 ;;
    --unsigned)      UNSIGNED=1; shift ;;
    --test)          RUN_TESTS=1; shift ;;
    -h|--help)       usage; exit 0 ;;
    *)               echo "[ERR] Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

echo "============================================================"
echo "  TeacherCopilot-AI iOS Build (${BUILD_TYPE})"
echo "============================================================"

# 1. 基础资源与工程同步
plutil -lint "${IOS_DIR}/TeacherCopilot/Resources/"*.lproj/Localizable.strings "${IOS_DIR}/TeacherCopilot/Info.plist"
if command -v xcodegen >/dev/null 2>&1; then
  echo "  [OK] Regenerating Xcode project via xcodegen..."
  (cd "${IOS_DIR}" && xcodegen generate >/dev/null)
fi

if [[ "$RUN_TESTS" -eq 1 ]]; then
  echo "  Running SwiftPM unit tests..."
  (cd "${IOS_DIR}" && swift test)
fi

EXTRA_XCODE_ARGS=()
if [[ -n "$API_URL" ]]; then
  EXTRA_XCODE_ARGS+=("TC_API_BASE_URL=${API_URL}")
  echo "  [OK] Injected TC_API_BASE_URL=${API_URL}"
fi

mkdir -p "${DIST_DIR}"
STAMP="$(date +%Y%m%d_%H%M)"

if [[ "$BUILD_TYPE" == "debug" ]]; then
  DEST="generic/platform=iOS"
  PRODUCT_SUBDIR="Debug-iphoneos"
  if [[ "$USE_SIM" -eq 1 ]]; then
    DEST="generic/platform=iOS Simulator"
    PRODUCT_SUBDIR="Debug-iphonesimulator"
  fi

  SIGN_ARGS=()
  if [[ "$UNSIGNED" -eq 1 ]]; then
    SIGN_ARGS+=("CODE_SIGNING_ALLOWED=NO")
  else
    SIGN_ARGS+=("-allowProvisioningUpdates")
  fi

  echo "  Building Debug .app (${DEST})..."
  (cd "${IOS_DIR}" && xcodebuild \
    -project TeacherCopilot.xcodeproj \
    -scheme TeacherCopilot \
    -configuration Debug \
    -destination "${DEST}" \
    -derivedDataPath "${DERIVED_DIR}" \
    "${SIGN_ARGS[@]}" \
    "${EXTRA_XCODE_ARGS[@]}" \
    build)

  APP_PATH="${DERIVED_DIR}/Build/Products/${PRODUCT_SUBDIR}/TeacherCopilot.app"
  if [[ ! -d "${APP_PATH}" ]]; then
    echo "[ERR] Expected .app not found at ${APP_PATH}" >&2
    exit 1
  fi

  DIST_APP="${DIST_DIR}/TeacherCopilot-debug-${STAMP}.app"
  rm -rf "${DIST_APP}"
  cp -R "${APP_PATH}" "${DIST_APP}"
  SIZE_HUMAN="$(du -sh "${DIST_APP}" | awk '{print $1}')"
  echo ""
  echo "  [OK] iOS Debug build succeeded!"
  echo "  [OK] App bundle: ${DIST_APP} (${SIZE_HUMAN})"

  if [[ "$DO_INSTALL" -eq 1 && "$USE_SIM" -eq 0 ]]; then
    if [[ -z "$DEVICE_ID" ]]; then
      DEVICE_ID="$(xcrun devicectl list devices 2>/dev/null | awk '/connected/ {for(i=1;i<=NF;i++) if($i ~ /^[0-9A-F-]{36}$/) {print $i; exit}}')"
    fi
    if [[ -z "$DEVICE_ID" ]]; then
      echo "  [WARN] No connected physical iPhone found via devicectl; skipped install."
    else
      echo "  Installing to iPhone (${DEVICE_ID})..."
      xcrun devicectl device install app --device "${DEVICE_ID}" "${APP_PATH}"
      xcrun devicectl device process launch --device "${DEVICE_ID}" com.teachercopilot.ios || true
      echo "  [OK] Installed and launched TeacherCopilot on iPhone!"
    fi
  fi
else
  # Release Archive (+ optional IPA export)
  if [[ ! -f "${IOS_DIR}/Configuration/Release.local.xcconfig" && -z "${API_URL}" ]]; then
    echo "  [WARN] apps/ios/Configuration/Release.local.xcconfig not found and --api-url not provided."
  fi

  ARCHIVE_PATH="${DIST_DIR}/TeacherCopilot-release-${STAMP}.xcarchive"
  SIGN_ARGS=()
  if [[ "$UNSIGNED" -eq 1 ]]; then
    SIGN_ARGS+=("CODE_SIGNING_ALLOWED=NO")
  else
    SIGN_ARGS+=("-allowProvisioningUpdates")
  fi

  echo "  Archiving Release .xcarchive..."
  (cd "${IOS_DIR}" && xcodebuild \
    -project TeacherCopilot.xcodeproj \
    -scheme TeacherCopilot \
    -configuration Release \
    -destination "generic/platform=iOS" \
    -archivePath "${ARCHIVE_PATH}" \
    "${SIGN_ARGS[@]}" \
    "${EXTRA_XCODE_ARGS[@]}" \
    archive)

  echo "  [OK] Archive created: ${ARCHIVE_PATH} ($(du -sh "${ARCHIVE_PATH}" | awk '{print $1}'))"

  if [[ "$UNSIGNED" -eq 0 ]]; then
    EXPORT_DIR="${DIST_DIR}/ipa-${STAMP}"
    EXPORT_PLIST="$(mktemp /tmp/tc_export_options_XXXXXX.plist)"
    trap 'rm -f "${EXPORT_PLIST}"' EXIT
    cat > "${EXPORT_PLIST}" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>method</key>
  <string>${EXPORT_METHOD}</string>
  <key>signingStyle</key>
  <string>automatic</string>
  <key>stripSwiftSymbols</key>
  <true/>
  <key>compileBitcode</key>
  <false/>
</dict>
</plist>
PLIST
    echo "  Exporting IPA (method=${EXPORT_METHOD})..."
    xcodebuild -exportArchive \
      -archivePath "${ARCHIVE_PATH}" \
      -exportOptionsPlist "${EXPORT_PLIST}" \
      -exportPath "${EXPORT_DIR}" \
      -allowProvisioningUpdates
    IPA_FILE="$(ls -t "${EXPORT_DIR}"/*.ipa 2>/dev/null | head -n 1 || true)"
    if [[ -n "$IPA_FILE" && -f "$IPA_FILE" ]]; then
      FINAL_IPA="${DIST_DIR}/TeacherCopilot-release-${STAMP}.ipa"
      cp -f "${IPA_FILE}" "${FINAL_IPA}"
      echo "  [OK] IPA exported: ${FINAL_IPA} ($(du -h "${FINAL_IPA}" | awk '{print $1}'))"
      echo "  [OK] SHA-256:      $(shasum -a 256 "${FINAL_IPA}" | awk '{print $1}')"
    fi
  fi
fi
