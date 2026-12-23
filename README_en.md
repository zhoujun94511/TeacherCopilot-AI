<div align="center">

<h1 align="center">
  <img src="pic/logo-192.png" width="80" height="80" alt="TeacherCopilot-AI logo" /><br />
  TeacherCopilot-AI
</h1>

**Open-Source AI Teacher Workbench for K–12 Teachers, Homeroom Advisors, and Teaching Teams**

[![Web](https://img.shields.io/badge/Web-Vue%203%20%2B%20TypeScript-4FC08D.svg?logo=vuedotjs&logoColor=white)](apps/web)
[![Android](https://img.shields.io/badge/Android-Kotlin%20%2B%20Compose-3DDC84.svg?logo=android&logoColor=white)](apps/android)
[![iOS](https://img.shields.io/badge/iOS-Swift%206%20%2B%20SwiftUI-000000.svg?logo=apple&logoColor=white)](apps/ios)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20PostgreSQL-009688.svg?logo=fastapi&logoColor=white)](server)
[![OCR](https://img.shields.io/badge/OCR-RapidOCR%20PP--OCRv5-165DFF.svg)](services/ocr)
[![ASR](https://img.shields.io/badge/ASR-faster--whisper-7C3AED.svg)](services/asr)
[![Docker](https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED.svg?logo=docker&logoColor=white)](deploy/docker-compose.yml)
[![i18n](https://img.shields.io/badge/i18n-简体中文%20%7C%20English-F59E0B.svg)](#core-capabilities)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[简体中文](README.md) · [English](README_en.md)

[Core Capabilities](#core-capabilities) · [Feature Overview](#feature-overview) · [Screenshots](#screenshots) · [How It Works](#how-it-works) · [Architecture](#architecture) · [Quick Start](#quick-start) · [Windows Migration Guide](#windows-development--migration-guide) · [Docs](#documentation)

</div>

---

## Why TeacherCopilot-AI?

K–12 teachers and homeroom advisors juggle high-frequency classroom operations (attendance, leave approvals, behavior points, recitation check-ins, parent communication) alongside deep cognitive work (lesson planning, exam grading, wrong-question diagnostics, grade analytics, term comments). Existing tools typically suffer from three gaps:

1. **Desktop–Mobile Fragmentation**: Desktop spreadsheets are cumbersome on phones, while mobile web wrappers fail completely during offline classroom roll call or point recording.
2. **Unverified AI Grading**: Sending raw exam photos directly to an LLM leads to handwriting/shadow misreads and arithmetic hallucinations, with no triage workflow to separate high-confidence papers from uncertain ones.
3. **Data Silos & Privacy Risk**: Student records, attendance, points, and grades are scattered across chat apps and spreadsheets without workspace isolation, Fail-Closed permissions, or audit trails.

**TeacherCopilot-AI (MIT License)** is an open-source reference engineering project combining three native clients, an offline Outbox sync engine, standalone OCR & ASR microservices, SymPy symbolic math verification, 80/20 confidence-triage grading, and pluggable multi-provider LLMs.

---

## Core Capabilities

### 1. Truly Native Across Three Platforms with One Shared Contract
- **Web (Vue 3 + TypeScript + Element Plus + ECharts)**: Built for complex academic management, Excel/CSV batch import/export, score analytics charts, split-screen AI grading review, and **QR-code quick login** from mobile.
- **Android Native (Kotlin + Jetpack Compose + SQLite Outbox + WorkManager)**: One-handed high-density roll call, offline Outbox queues for attendance/points/recitations, automatic reconnection sync, 10-minute pre-class local reminders, GPU vector orbital splash animation, and adaptive tablet/foldable layouts.
- **iOS Native (Swift 6 + SwiftUI + SwiftData)**: Apple HIG-compliant navigation, Keychain credential persistence with automatic 401 token refresh, `NWPathMonitor` / `BGAppRefreshTask` sync, pre-class local notifications, and iPhone/iPad adaptive layouts.
- **Official i18n & Light/Dark Theme**: Unified Design Tokens ([DESIGN.md](docs/ui/DESIGN.md)), native localization resources (`vue-i18n`, Android `strings.xml`, iOS `.lproj/Localizable.strings`), real-time `简体中文 / English` switching, and Light/Dark/System themes.

### 2. AI Exam Grading & 80/20 Anti-Hallucination Loop
- **Aspect-Ratio-Preserving `< 2MB` Image Compression Component (All 4 Tiers)**: Reusable components on Web (`ImageUploadCompressor.vue`), Android (`ImageUploadCompressor.kt`), iOS (`ImageUploadCompressor.swift`), and Backend ([image_compressor.py](server/app/core/image_compressor.py)) perform EXIF normalization, proportional scaling (`maxSide <= 2048px`), and quality-first JPEG stepping strictly `< 2MB`, displaying original → compressed size and a `≤ 2MB` badge inline.
- **Millisecond Pre-Upload Quality Check (`/quality-check`, ~22ms)**: Checks blur, brightness, resolution, and 2×2 quadrant shadow spread before upload so poor photos can be retaken immediately.
- **Batch Exam Scan & Auto-Match**: Upload multiple scanned papers at once; the backend and Celery worker automatically match student names/IDs from filenames and OCR paper headers, with manual student assignment and failed-task retry across Web, Android, and iOS.
- **Standalone OCR Microservice (`services/ocr/`, PP-OCRv5 ONNX)**: EXIF orientation fix, adaptive 2× super-resolution, morphological shadow removal + CLAHE contrast enhancement dual-pass selection, and automatic per-question image cropping (`question_crops`).
- **Dual-Channel Verification + Base64 Prompt Isolation + SymPy Math Check**: [prompt_isolation.py](server/app/ai/prompt_isolation.py) strictly separates system instructions, exam metadata, untrusted OCR text (`<untrusted_ocr_transcript>`), and `< 2MB` multimodal media parts so base64 never mixes into prompt JSON or chat history to blow up tokens; [math_verifier.py](server/app/ai/math_verifier.py) deterministically verifies objective answers, fractions/decimals, polynomials, radicals, and trig expressions, lowering confidence on any mismatch.
- **80/20 Triage Review & Wrong-Question Bank**: High-confidence green papers support **one-click batch adoption** into official grades; yellow/red papers default to collapsing confident questions and spotlighting flagged crops. Reviewed results automatically populate the **Class Wrong-Question Bank** with one-click practice homework generation.

### 3. Offline Attendance / Points / Recitations & Incremental Sync
- Local writes on Android and iOS enqueue atomic Outbox operations so classroom actions never lose data when offline and sync automatically upon reconnection.
- Supports `operation_id` idempotency, `base_version` optimistic locking conflict detection (never silently overwriting), and a Web Conflict Resolution Workbench.

### 4. Multi-Provider LLMs, Self-Hosted ASR & AES-256-GCM Transport Security
- Unified adapter layer supporting **Anthropic Claude, Qwen, Google Gemini, DeepSeek, OpenAI, local Ollama, and any OpenAI-compatible endpoint**, with SSE streaming chat, one-click apply to class homework/student comments, and AES-256-GCM encrypted provider API key storage ([crypto.py](server/app/core/crypto.py)).
- Standalone **faster-whisper ASR microservice (`services/asr/`)**: Cross-platform voice-to-text (60s duration cap) with zero OS-specific speech-engine lock-in.
- **Selective AES-256-GCM API Transport Encryption + Configurable Whitelist**: [aes_transport.py](server/app/core/aes_transport.py) provides ECDH P-256 + HKDF-SHA256 session handshake (`/api/v1/security/handshake`) with automatic transparent encryption/decryption across Web, Android, and iOS for sensitive write endpoints (login, refresh, password change, provider keys, guardians, roster import), plus configurable `.env` rules (`AES_TRANSPORT_WHITELIST_PATHS`, `AES_TRANSPORT_ENCRYPTED_PATHS`, `AES_TRANSPORT_ENFORCE_REQUIRED`) and an Admin Whitelist panel in Web Settings (`/api/v1/security/aes-whitelist`).

---

## Feature Overview

| Module | Core Features | Platforms |
|---|---|---|
| **Teacher Dashboard** | Today's overview, class switcher, analytics KPIs, quick actions, notification center, global AI drawer | Web / Android / iOS |
| **Classes & Students** | Multi-class management, 360° student profile, guardian contacts & quick dial, weekly timetable & 10-min pre-class reminders, interactive seat-map patrol, passcode-protected Growth Report Card share & SVG export, Excel/CSV import/export | Web / Android / iOS |
| **Attendance & Leaves** | High-density roll call (present/late/leave/absent/early leave), offline sync, leave approval & return, attendance export | Web / Android / iOS |
| **Points & Recitations** | Deterministic points ledger (with offline queue), unified quick award panel, recitation/dictation check-in (with offline queue), configurable holistic evaluation | Web / Android / iOS |
| **Teaching & Grades** | Exam management, score entry & Excel/CSV import/export, average/pass/excellent analytics, wrong-question bank & one-click practice homework, homework reminders, parent communication logs | Web / Android / iOS |
| **AI Copilot & Grading** | SSE streaming lesson prep, voice input, conversation history, photo Q&A, multi-provider config, single & batch exam grading, quality check, green-tier batch adoption, per-question review | Web / Android / iOS |
| **Security & Governance** | Mobile QR-code login for Web (camera + photo album), device session management & revocation, Workspace + Class Fail-Closed RBAC, Argon2id + JWT rotation, **AES-256-GCM transport encryption with API whitelist**, encrypted AI provider keys, Android Keystore / iOS Keychain, Redis rate limiting, full audit logs | Web / Android / iOS / Backend |

---

## Screenshots

> All screenshots are compressed into lightweight WebP assets under [`pic/function_pic`](pic/function_pic). **Note: All data shown in the screenshots (including student names, contacts, grades, attendance, and chats) are synthetic test data and not real data.**

### Web Teacher Workbench (Light & Dark Themes)

<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/02-dashboard.webp" alt="Web Teacher Dashboard (Light)" /><br />
      <sub><b>Teacher Dashboard (Light)</b> · Daily tasks, class switcher & schedule</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/12-dashboard-dark.webp" alt="Web Teacher Dashboard (Dark)" /><br />
      <sub><b>Teacher Dashboard (Dark)</b> · Native Light / Dark theme toggle</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/09-ai-chat.webp" alt="Web AI Teaching Copilot" /><br />
      <sub><b>AI Teaching Copilot</b> · Streaming lesson prep, voice/image input & history</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/10-ai-grading.webp" alt="Web AI Exam Grading Studio" /><br />
      <sub><b>AI Grading Studio</b> · 80/20 confidence triage & one-click batch adopt</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/07-grades-wrongbook.webp" alt="Web Grades & Analytics" /><br />
      <sub><b>Grades & Analytics</b> · ECharts distribution & wrong-question bank</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/03-classes-students.webp" alt="Web Student 360° Growth Profile" /><br />
      <sub><b>Student 360° Profile</b> · Score trends, attendance & guardian contacts</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>More Web Screenshots (QR Login / Timetable / Attendance / Points / Teaching Resources / Sync & Audit)</b></summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/01-login-qr.webp" alt="Web Login & QR Sign-In" /><br />
      <sub><b>Account & Mobile QR Quick Sign-In</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/04-schedule-seats.webp" alt="Web Weekly Timetable & Seating" /><br />
      <sub><b>Weekly Timetable & Seating Chart</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/05-attendance-leave.webp" alt="Web Attendance & Leave Management" /><br />
      <sub><b>Roll Call & Leave Approvals</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/06-points-evaluation.webp" alt="Web Points Ledger & Leaderboard" /><br />
      <sub><b>Points Ledger & Class Leaderboard</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/08-teaching-resources.webp" alt="Web Teaching Resources Manager" /><br />
      <sub><b>Homework, Recitations, Parent Comms & Resources</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/11-sync-audit.webp" alt="Web Sync Conflicts & Audit Trail" /><br />
      <sub><b>Sync Conflict Resolution & Full Audit Log</b></sub>
    </td>
  </tr>
</table>
</details>

### Android Native (Kotlin + Jetpack Compose)

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/01-dashboard.webp" width="200" alt="Android Dashboard" /><br />
      <sub><b>Dashboard</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/02-attendance.webp" width="200" alt="Android Quick Roll Call" /><br />
      <sub><b>One-Handed Roll Call</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/05-ai-chat.webp" width="200" alt="Android AI Copilot" /><br />
      <sub><b>AI Copilot</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/06-ai-grading.webp" width="200" alt="Android AI Grading Queue" /><br />
      <sub><b>AI Grading & Review</b></sub>
    </td>
  </tr>
</table>

<details>
<summary><b>More Android Screenshots (Points / Timetable / Student 360° Profile)</b></summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/03-points-recitation.webp" width="200" alt="Android Behavior Points" /><br />
      <sub><b>Quick Points & Presets</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/04-schedule-seats.webp" width="200" alt="Android Class Timetable" /><br />
      <sub><b>Timetable & Reminders</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/07-student-profile.webp" width="200" alt="Android Student 360° Profile" /><br />
      <sub><b>Student 360° Profile</b></sub>
    </td>
  </tr>
</table>
</details>

### iOS Native (Swift 6 + SwiftUI)

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/01-dashboard.webp" width="200" alt="iOS Dashboard" /><br />
      <sub><b>Dashboard</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/02-attendance.webp" width="200" alt="iOS Quick Roll Call" /><br />
      <sub><b>One-Handed Roll Call</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/05-ai-chat.webp" width="200" alt="iOS AI Copilot" /><br />
      <sub><b>AI Copilot</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/06-ai-grading.webp" width="200" alt="iOS AI Grading Queue" /><br />
      <sub><b>AI Grading & Review</b></sub>
    </td>
  </tr>
</table>

<details>
<summary><b>More iOS Screenshots (Points / Timetable / Student 360° Profile)</b></summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/03-points-recitation.webp" width="200" alt="iOS Behavior Points" /><br />
      <sub><b>Quick Points & Presets</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/04-schedule-seats.webp" width="200" alt="iOS Class Timetable" /><br />
      <sub><b>Timetable & Reminders</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/07-student-profile.webp" width="200" alt="iOS Student 360° Profile" /><br />
      <sub><b>Student 360° Profile</b></sub>
    </td>
  </tr>
</table>
</details>

---

## How It Works

```mermaid
flowchart TD
    subgraph T1["① Daily Classroom & Offline Sync Loop (Android / iOS / Web)"]
        A1["Offline Roll Call / Leave Approval / Points / Recitations"] --> A2["Local SQLite / SwiftData<br/>Outbox Queue"]
        A2 --> A3["Auto-Push /sync/push<br/>Idempotent + Optimistic Conflict Resolution"]
    end

    subgraph T2["② AI Exam Grading & Wrong-Question Loop"]
        B1["Single/Batch Scan → 22ms Quality Check"] --> B2["PP-OCRv5 Shadow Removal<br/>+ Header Student Match + Crops"]
        B2 --> B3["Multimodal LLM Grading<br/>+ SymPy Math Verification"]
        B3 --> B4["80/20 Confidence Triage<br/>Batch Adopt → Wrong-Question Bank & Practice"]
    end

    subgraph T3["③ Lesson Prep & Parent Collaboration Loop"]
        C1["Multi-Provider LLM + faster-whisper ASR<br/>Claude / Qwen / Gemini / DeepSeek / Ollama"] --> C2["SSE Streaming Lesson Plans / Comments / Notices"]
        C2 --> C3["Apply to Homework/Notes · Share Report Cards"]
    end

    A3 --> CORE["PostgreSQL Business Core (Fail-Closed RBAC + Full Audit Logs)<br/>→ 360° Student Growth Profile · Class Analytics · Parent Logs"]
    B4 --> CORE
    C3 --> CORE
```

---

## Architecture

### Monorepo Layout

```text
TeacherCopilot-AI/
├── apps/
│   ├── web/                  # Vue 3 + TypeScript + Vite + Pinia + Element Plus + ECharts
│   ├── android/              # Kotlin + Jetpack Compose + Material 3 + WorkManager (API 26–35)
│   └── ios/                  # Swift 6 + SwiftUI + SwiftData + XcodeGen (iOS 17.0+, iPhone & iPad)
├── server/                   # FastAPI + SQLAlchemy 2.x + Alembic + PostgreSQL + Redis + Celery + MinIO + SymPy
├── services/
│   ├── ocr/                  # Standalone OCR service (RapidOCR PP-OCRv5 ONNX + OpenCV preprocessing)
│   └── asr/                  # Standalone ASR service (faster-whisper int8, OpenAI-compatible API)
├── packages/
│   ├── api-contracts/        # OpenAPI 3.1 contract (openapi.json, 125 paths)
│   ├── shared-schemas/       # Shared error codes & business enums
│   ├── sync-protocol/        # Offline sync protocol specification
│   └── design-assets/        # Shared design & motion assets
├── deploy/                   # Docker Compose (9-service stack) & Nginx reverse proxy (SSE unbuffered)
├── scripts/                  # Contract export, i18n gate, demo data seeding, Golden grading eval
├── docs/                     # Architecture, ERD, sync protocol, TODO-ROADMAP, UI Design System
├── run.py                    # Cross-platform one-click launcher (Windows / macOS / Linux)
├── .gitattributes            # Cross-platform LF line-ending enforcement
├── README.md                 # Simplified Chinese README
├── README_en.md              # English README
└── LICENSE                   # MIT License
```

---

## Quick Start

### 1. Full Stack via Docker Compose (Recommended)

```bash
cp .env.example .env
# Edit .env for PostgreSQL, Redis, MinIO, and JWT secrets
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
```

This starts **9 containers** (`postgres`, `redis`, `minio`, `ocr`, `asr`, `api`, `worker`, `web`, `nginx`):
- Web Console: `http://localhost:8080`
- Readiness Probe: `http://localhost:8080/api/v1/health/ready`
- OpenAPI Docs: `http://localhost:8080/api/v1/docs`

> **Default Admin Account (Local Dev / Demo)**
> - **Username**: `admin` (or `admin@teachercopilot.local`)
> - **Password**: `AdminPass2026`
> - **Bootstrap**: Automatically created by `python run.py` or `python scripts/seed_demo_data.py`. On fresh Docker deployments, run migrations and create a custom admin:
>   ```bash
>   docker compose --env-file .env -f deploy/docker-compose.yml run --rm api alembic upgrade head
>   docker compose --env-file .env -f deploy/docker-compose.yml run --rm api \
>     python -m app.cli create-admin --username admin --email admin@teachercopilot.local --display-name "System Admin" --password "AdminPass2026"
>   ```
> - Always change the default password in production via **Settings → Change Password**.

### 2. Native Local Launcher (Windows / macOS / Linux + LAN Mobile Testing)

```bash
python run.py
```

Starts FastAPI (`:8000`), Vite (`:5173`), local PP-OCRv5 (`:8090`), and faster-whisper ASR (`:8867`), printing your LAN IP so Android/iOS devices can connect directly (supports `--no-ocr`, `--no-asr`, `--mode prod`).

### 3. Automated Tests & Quality Gates

```bash
# Backend lint & unit tests (133/133, including AES whitelist, <2MB compression, and Base64 prompt isolation)
.venv/bin/ruff check server services run.py
cd server && ../.venv/bin/pytest -q

# Cross-platform i18n parity gate (0 issues)
python3 scripts/check_i18n.py

# Web typecheck, unit tests (80/80), and production build
cd apps/web && npx vue-tsc --noEmit && npx vitest run && npm run build

# Android sync/crypto unit tests & APK build
cd apps/android && gradle :sync:test :app:testDebugUnitTest :app:assembleDebug

# iOS resource lint, project generation & Swift tests (31 test cases, macOS + Xcode required)
cd apps/ios && plutil -lint TeacherCopilot/Resources/*.lproj/Localizable.strings && xcodegen generate && swift test
```

### 4. End-to-End Golden Grading Evaluation

```bash
.venv/bin/python scripts/eval_grading_golden.py \
  --manifest path/to/golden_manifest.json \
  --ocr-url http://localhost:8866/ocr
```

---

## Windows Development & Migration Guide

The backend, services, and launcher are fully adapted for Windows (including Windows-safe ASR temp-file cleanup, `aiosqlite` in core dependencies, `taskkill /F /T` child process-tree shutdown in `run.py`, automatic Celery `solo` pool on `win32`, and LF enforcement via `.gitattributes`).

### 1. Prerequisites
- **Git for Windows**: [.gitattributes](.gitattributes) enforces LF for `.env*`, `*.conf`, `*.py`, `*.yml`, and `Dockerfile*`.
- **Docker Desktop for Windows (WSL2 backend, recommended)**: Runs the complete 9-service stack.
- **Python 3.11–3.13** & **Node.js 20+**: For native backend/frontend dev and unit tests.
- **Android Studio + JDK 17 + Android SDK (API 35)**: For Android builds and physical device debugging.
- **Platform Note**: Building and signing the **iOS app (`apps/ios`)** requires **macOS + Xcode**.

### 2. Setup (PowerShell)

```powershell
# 1. Clone repo (if copying directly from macOS, skip .venv, node_modules, build, and DerivedData)
git clone <your-repo-url> TeacherCopilot-AI
cd TeacherCopilot-AI

# 2. Initialize environment file (.env is gitignored; copy from macOS or create fresh)
Copy-Item .env.example .env

# 3. Create Python venv and install backend dependencies (includes aiosqlite for local SQLite fallback)
python -m venv .venv
.\.venv\Scripts\pip install -e "server[dev]"

# Optional: for running local OCR / ASR natively without Docker
.\.venv\Scripts\pip install -r services\ocr\requirements.txt
.\.venv\Scripts\pip install -r services\asr\requirements.txt

# 4. Install Web dependencies
npm --prefix apps\web install
```

### 3. Starting Services on Windows

- **One-Click Windows Script Suite (`scripts\windows\`, Easiest)**
  - Double-click [`scripts/windows/start.bat`](scripts/windows/start.bat) for an interactive console, or run directly in PowerShell:
    ```powershell
    # 1) Full Docker stack (preflight check, auto-generate .env secrets, start 9 services & init admin)
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1

    # 2) Start Docker stack and auto-restore latest backups\db\*.dump (plus optional MinIO snapshot) migrated from macOS
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -RestoreBackup

    # 3) Local source dev mode (no Docker; auto-rebuilds Windows .venv & node_modules, runs run.py)
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -Mode local

    # 4) Open Windows Defender Firewall inbound ports (8080/8000/5173) for LAN Android/iOS phones
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\open_firewall.ps1

    # 5) Database maintenance & clean shutdown
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\db_tool.ps1 -Action status
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\stop_all.ps1 -KillLocalDev

    # 6) One-click Android packaging (Debug / Release APK or AAB into dist\android\ with SHA-256)
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 -BuildType debug -UseLanIp -Install
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 -BuildType release -Format apk
    ```

  > **macOS / Linux One-Click Mobile Packaging**:
  > - Android: `./scripts/build_android.sh debug --lan-ip --install` / `./scripts/build_android.sh release [--aab]`
  > - iOS (macOS + Xcode only): `./scripts/build_ios.sh debug --install` / `./scripts/build_ios.sh release --export-method app-store`

- **Option A: Docker Desktop Full Stack (Manual Commands)**
  ```powershell
  docker compose --env-file .env -f deploy\docker-compose.yml up -d --build
  docker compose --env-file .env -f deploy\docker-compose.yml run --rm api alembic upgrade head
  docker compose --env-file .env -f deploy\docker-compose.yml run --rm api python -m app.cli create-admin --username admin --email admin@teachercopilot.local --display-name "System Admin" --password "AdminPass2026"
  Invoke-RestMethod http://localhost:8080/api/v1/health/ready
  ```
- **Option B: Native Python Launcher (Lightweight Dev)**
  ```powershell
  .\.venv\Scripts\python.exe run.py
  # Optional flags: .\.venv\Scripts\python.exe run.py --no-ocr --no-asr
  ```
  > Automatically falls back to local SQLite (`server/dev_teacher_copilot.db`), local object storage, and FastAPI `BackgroundTasks`. Pressing `Ctrl+C` cleans up the entire child process tree (including Vite `node.exe`).

### 4. Windows Tests, LAN Devices & Data Migration
```powershell
# Backend lint & pytest (133/133)
.\.venv\Scripts\ruff.exe check server services run.py
Push-Location server; ..\.venv\Scripts\pytest.exe -q; Pop-Location

# Web unit tests (80/80) & i18n check
npm --prefix apps\web run test:unit
.\.venv\Scripts\python.exe scripts\check_i18n.py

# Android tests & debug APK
Push-Location apps\android; gradle :sync:test :app:testDebugUnitTest :app:assembleDebug; Pop-Location
```

- **LAN Mobile Connection**: Allow inbound TCP port `8080` (Docker) or `8000` (native) in Windows Defender Firewall, find your LAN IPv4 via `ipconfig`, and enter `<LAN-IP>:8080` (Docker) or `<LAN-IP>` (native 8000) in the Android/iOS login screen.
- **Migrating PostgreSQL Data from macOS to Windows**:
  ```bash
  # Export on macOS
  docker compose --env-file .env -f deploy/docker-compose.yml exec -T postgres pg_dump -U teacher_copilot teacher_copilot > backup.sql
  # Import on Windows (PowerShell)
  Get-Content backup.sql | docker compose --env-file .env -f deploy\docker-compose.yml exec -T postgres psql -U teacher_copilot teacher_copilot
  ```

---

## Documentation

| Category | Documents |
|---|---|
| **Architecture** | [System Architecture](docs/architecture/system-architecture.md) · [Module Design](docs/architecture/module-design.md) · [Mobile Compatibility Audit](docs/architecture/mobile-compatibility-audit.md) · [Roadmap](docs/TODO-ROADMAP.md) |
| **Database & Sync** | [Database ERD](docs/database/erd.md) · [Data Dictionary](docs/database/data-dictionary.md) · [Sync Protocol](docs/sync/sync-protocol.md) |
| **API & AI** | [API Contract](docs/api/api-contract.md) · [AI Agent Architecture](docs/ai/agent-architecture.md) · [Security & Privacy](docs/security/security-design.md) |
| **UI / UX** | [DESIGN.md](docs/ui/DESIGN.md) · [UI/UX/UE Audit Report](docs/ui/ui-ux-ue-audit-report.md) |

---

## License

Released under the [MIT License](LICENSE). Contributions, issues, and PRs are welcome!
