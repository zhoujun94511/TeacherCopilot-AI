<div align="center">

<h1 align="center">
  <img src="pic/logo-192.png" width="76" height="76" alt="TeacherCopilot-AI logo" /><br />
  TeacherCopilot-AI
</h1>

<p>Open-source AI Teacher Workbench for K-12 Teachers, Homeroom Leads, and Small Faculty Teams</p>

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" /></a>
  <a href="apps/web"><img src="https://img.shields.io/badge/Platforms-Web%20%7C%20Android%20%7C%20iOS-165DFF.svg" alt="Platforms" /></a>
  <a href="server"><img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20PostgreSQL-009688.svg" alt="Backend" /></a>
  <a href="deploy/docker-compose.yml"><img src="https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED.svg" alt="Docker Compose" /></a>
  <a href="README.md"><img src="https://img.shields.io/badge/i18n-简中%20%7C%20English-F59E0B.svg" alt="i18n" /></a>
</p>

<p>
  <a href="README.md">简体中文</a> ·
  <a href="README_en.md">English</a>
</p>

<p>
  <a href="#core-capabilities">Capabilities</a> ·
  <a href="#feature-overview">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#how-it-works">Workflow</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#documentation">Docs</a>
</p>

<br />

<img src="pic/function_pic/web/02-dashboard.webp" width="92%" alt="TeacherCopilot-AI Web Workbench Preview" />

<sub>Web Teacher Workbench (Light Theme) · All displayed data are synthetic test data, not real student records</sub>

</div>

---

## Why TeacherCopilot-AI?

K-12 teachers juggle high-frequency classroom routines (roll call, leave approvals, points, recitation check-ins, parent communication) alongside deep cognitive work (lesson prep, exam grading, wrong-question curation, analytics, term comments). Existing tools leave three gaps:

- **Desktop vs. Mobile disconnect**: Complex spreadsheets on desktop and scaled-down web pages on mobile fail completely when classroom Wi-Fi drops.
- **Unguarded AI grading**: Sending raw exam photos directly to an LLM causes arithmetic hallucinations under shadows or messy handwriting, with no confidence triage to save review time.
- **Data silos & privacy exposure**: Student profiles, attendance, points, and grades scattered across chat groups and spreadsheets lack workspace isolation, RBAC, and audit trails.

TeacherCopilot-AI is an open-source reference project (MIT) combining native Web/Android/iOS apps, an offline Outbox sync engine, self-hosted OCR/ASR microservices, SymPy math verification, 80/20 confidence-triage grading, and multi-provider LLM streaming.

---

## Core Capabilities

### Native Tri-Platform Experience

- **Web App**: Vue 3 + TypeScript + Element Plus + ECharts for roster management, Excel/CSV import/export, grade trend analytics, split-screen AI grading review, and mobile QR sign-in.
- **Android Native**: Kotlin + Jetpack Compose + SQLite Outbox + WorkManager for one-handed roll call, offline points/recitation queues, automatic reconnect sync, 10-minute pre-class reminders, and tablet adaptation.
- **iOS Native**: Swift 6 + SwiftUI + SwiftData following Apple HIG, with Keychain token persistence, 401 auto-refresh, background sync, and iPhone/iPad split layouts.
- **Bilingual & Themes**: Shared Design Tokens ([DESIGN.md](docs/ui/DESIGN.md)) with native platform localization (`简体中文 / English`) and real-time Light/Dark mode.

### AI Exam Grading & 80/20 Anti-Hallucination Loop

- **Unified Image Compression**: EXIF orientation fix, proportional downscaling (long edge ≤ 2048px), and stepped JPEG compression keeping uploads sharp and strictly under 2MB across all clients.
- **Instant Quality Check**: `/quality-check` (~22ms) flags blur, exposure issues, low resolution, and quadrant shadow imbalance before upload.
- **Batch Capture & Student Matching**: Multi-photo burst queueing with automatic filename and OCR header matching; unmatched sheets can be bound and retried from any client.
- **Standalone OCR Microservice**: RapidOCR (PP-OCRv5 ONNX) with 2× super-resolution, shadow removal + CLAHE contrast enhancement, and per-question cropping.
- **Dual-Channel Verification**: Strictly isolates system prompts, untrusted OCR transcripts, and image blocks (no Base64 in chat history), paired with SymPy symbolic equivalence checks to downgrade conflicting answers and block false greens.
- **80/20 Triage & Wrong-Question Bank**: High-confidence green papers support one-click class batch adoption; yellow/red papers collapse high-confidence items and surface doubtful question crops; mistakes flow into a class wrong-question bank for practice generation.

### Offline Sync, Multi-Provider Streaming & Security

- **Offline Outbox Engine**: Mobile attendance, points, and recitations persist locally and sync automatically on reconnect with `operation_id` idempotency, `base_version` optimistic locking, and a Web conflict workbench.
- **Native Multi-Provider SSE**: Unified adapters for Anthropic Claude, Qwen, Google Gemini, DeepSeek, OpenAI, local Ollama, and Dify — all supporting native upstream SSE streaming and one-click apply to homework or comments.
- **Self-Hosted Speech Recognition**: Standalone faster-whisper ASR microservice with 60s safety cap and zero OS vendor lock-in.
- **Privacy & Encryption**: ECDH P-256 + AES-256-GCM transport encryption with configurable path whitelist; AES-256-GCM field-level encryption for AI keys, guardian contacts, teacher notes, and leave reasons; student identity hidden from external LLMs by default.

---

## Feature Overview

<table>
  <thead>
    <tr>
      <th width="18%" align="left">Module</th>
      <th width="62%" align="left">Core Features</th>
      <th width="20%" align="left">Platforms</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Teacher Dashboard</td>
      <td>Today's overview, class switcher, analytics KPIs, quick actions, notifications, global AI drawer</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>Classes &amp; Students</td>
      <td>Multi-class management, 360° student profile, guardian quick dial, weekly timetable &amp; reminders, seat-map patrol, passcode-protected report cards &amp; SVG export, roster import/export</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>Attendance &amp; Leaves</td>
      <td>High-density roll call (present/late/leave/absent/early leave), offline sync, leave approvals &amp; returns, attendance export</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>Points &amp; Recitations</td>
      <td>Deterministic points ledger + offline queue, quick award panel, recitation/dictation check-ins, configurable holistic evaluation</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>Teaching &amp; Grades</td>
      <td>Exams, score entry &amp; import/export, average/pass/excellent trend charts, wrong-question bank &amp; practice generation, homework reminders, parent logs</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>AI Copilot &amp; Grading</td>
      <td>SSE streaming lesson prep, voice input, photo Q&amp;A, multi-provider config, single &amp; batch exam grading, quality check, batch adoption &amp; review</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>Security &amp; Governance</td>
      <td>QR login, device session revocation, Workspace + Class fail-closed RBAC, Argon2id + JWT rotation, AES-256-GCM transport &amp; field encryption, rate limits, audit logs</td>
      <td>All / Backend</td>
    </tr>
  </tbody>
</table>

---

## Screenshots

> All screenshots are compressed WebP assets under [`pic/function_pic/`](pic/function_pic/). Note: All data shown (student names, contacts, grades, attendance, and chats) are synthetic test data, not real records.

### Web Teacher Workbench (Light & Dark Themes)

<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/12-dashboard-dark.webp" alt="Web Teacher Dashboard (Dark)" /><br />
      <sub>Teacher Dashboard (Dark) · Real-time Light / Dark theme toggle</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/09-ai-chat.webp" alt="Web AI Teaching Copilot" /><br />
      <sub>AI Teaching Copilot · Streaming prep, voice/image input &amp; history</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/10-ai-grading.webp" alt="Web AI Exam Grading Studio" /><br />
      <sub>AI Grading Studio · 80/20 confidence triage &amp; batch adoption</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/07-grades-wrongbook.webp" alt="Web Grades & Analytics" /><br />
      <sub>Grades &amp; Analytics · ECharts distribution &amp; wrong-question bank</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/03-classes-students.webp" alt="Web Student 360° Growth Profile" /><br />
      <sub>Student 360° Profile · Score trends, attendance &amp; guardians</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/04-schedule-seats.webp" alt="Web Weekly Timetable & Seating" /><br />
      <sub>Weekly Timetable &amp; Seating Chart</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>More Web Screenshots (QR Login / Attendance / Points / Teaching Resources / Sync &amp; Audit)</summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/01-login-qr.webp" alt="Web Login & QR Sign-In" /><br />
      <sub>Account &amp; Mobile QR Quick Sign-In</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/05-attendance-leave.webp" alt="Web Attendance & Leave Management" /><br />
      <sub>Roll Call &amp; Leave Approvals</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/06-points-evaluation.webp" alt="Web Points Ledger & Leaderboard" /><br />
      <sub>Points Ledger &amp; Class Leaderboard</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/08-teaching-resources.webp" alt="Web Teaching Resources Manager" /><br />
      <sub>Homework, Recitations, Parent Comms &amp; Resources</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/11-sync-audit.webp" alt="Web Sync Conflicts & Audit Trail" /><br />
      <sub>Sync Conflict Workbench &amp; Full Audit Trail</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/02-dashboard.webp" alt="Web Teacher Dashboard (Light)" /><br />
      <sub>Teacher Dashboard (Light) · Daily tasks &amp; class overview</sub>
    </td>
  </tr>
</table>
</details>

<br />

### Android Native (Kotlin + Jetpack Compose)

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/01-dashboard.webp" width="200" alt="Android Dashboard" /><br />
      <sub>Dashboard</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/02-attendance.webp" width="200" alt="Android Quick Roll Call" /><br />
      <sub>Quick Roll Call</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/05-ai-chat.webp" width="200" alt="Android AI Copilot" /><br />
      <sub>AI Copilot</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/06-ai-grading.webp" width="200" alt="Android AI Grading" /><br />
      <sub>AI Grading</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>More Android Screenshots (Points / Timetable / Student 360° Profile)</summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/03-points-recitation.webp" width="200" alt="Android Points" /><br />
      <sub>Points &amp; Quick Award</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/04-schedule-seats.webp" width="200" alt="Android Timetable" /><br />
      <sub>Timetable &amp; Reminders</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/07-student-profile.webp" width="200" alt="Android Student Profile" /><br />
      <sub>Student 360° Profile</sub>
    </td>
  </tr>
</table>
</details>

<br />

### iOS Native (Swift 6 + SwiftUI)

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/01-dashboard.webp" width="200" alt="iOS Dashboard" /><br />
      <sub>Dashboard</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/02-attendance.webp" width="200" alt="iOS Quick Roll Call" /><br />
      <sub>Quick Roll Call</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/05-ai-chat.webp" width="200" alt="iOS AI Copilot" /><br />
      <sub>AI Copilot</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/06-ai-grading.webp" width="200" alt="iOS AI Grading" /><br />
      <sub>AI Grading</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>More iOS Screenshots (Points / Timetable / Student 360° Profile)</summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/03-points-recitation.webp" width="200" alt="iOS Points" /><br />
      <sub>Points &amp; Quick Award</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/04-schedule-seats.webp" width="200" alt="iOS Timetable" /><br />
      <sub>Timetable &amp; Reminders</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/07-student-profile.webp" width="200" alt="iOS Student Profile" /><br />
      <sub>Student 360° Profile</sub>
    </td>
  </tr>
</table>
</details>

---

## How It Works

```mermaid
flowchart TD
    subgraph T1["1. Offline Classroom Sync"]
        A1["Roll Call / Leaves<br/>Points / Recitations"] --> A2["SQLite / SwiftData<br/>Outbox Queue"]
        A2 --> A3["Auto Sync on Reconnect<br/>Idempotent + Conflicts"]
    end

    subgraph T2["2. AI Exam Grading"]
        B1["Single / Batch Capture<br/>22ms Quality Check"] --> B2["PP-OCRv5 Enhance<br/>Match + Question Crops"]
        B2 --> B3["Multimodal Grading<br/>SymPy Math Verify"]
        B3 --> B4["80/20 Confidence Triage<br/>Batch Adopt + Wrong Book"]
    end

    subgraph T3["3. Prep & Parent Loop"]
        C1["Multi-LLM Native SSE<br/>+ Whisper Voice"] --> C2["Streaming Lesson Prep<br/>Comments &amp; Drafts"]
        C2 --> C3["One-Click Homework<br/>Passcode Report Cards"]
    end

    A3 --> CORE["PostgreSQL Core<br/>Fail-Closed RBAC + Audit<br/>Student 360° Profiles"]
    B4 --> CORE
    C3 --> CORE
```

---

## Architecture

```text
TeacherCopilot-AI/
├── apps/
│   ├── web/               # Vue 3 + TypeScript + Element Plus + ECharts
│   ├── android/           # Kotlin + Jetpack Compose + WorkManager (API 26-35)
│   └── ios/               # Swift 6 + SwiftUI + SwiftData (iOS 17+, iPhone/iPad)
├── server/                # FastAPI + SQLAlchemy 2 + PostgreSQL + Redis + Celery + SymPy
├── services/
│   ├── ocr/               # RapidOCR (PP-OCRv5 ONNX) + OpenCV enhancement & cropping
│   └── asr/               # faster-whisper self-hosted ASR (OpenAI-compatible)
├── packages/
│   ├── api-contracts/     # OpenAPI 3.1 contract (125 paths)
│   ├── shared-schemas/    # Shared error codes & enums
│   ├── sync-protocol/     # Offline sync protocol definitions
│   └── design-assets/     # Shared motion & brand assets
├── deploy/                # Docker Compose (9 services) & Nginx config
├── scripts/               # OpenAPI export, static audit, i18n, backup/restore, TLS certs
├── docs/                  # Architecture, ERD, sync protocol, privacy notice & Windows guide
└── run.py                 # Cross-platform local one-click launcher
```

---

## Quick Start

### 1. Docker Compose (Recommended)

```bash
# Step 1: Copy env template and start all 9 containers (api auto-runs DB migrations)
cp .env.example .env
# For production, set APP_ENV=production and replace all CHANGE_ME secrets in .env
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build

# Step 2: Initialize the admin account on first deploy (required when self-registration is off)
docker compose --env-file .env -f deploy/docker-compose.yml exec -T api \
  python -m app.cli create-admin \
  --username admin \
  --email admin@teachercopilot.local \
  --display-name "System Admin" \
  --password "AdminPass2026"
```

Once running (local/demo default `admin` / `AdminPass2026`; use a strong password in production):

- Web Workbench: `http://localhost:8080`
- Health Check: `http://localhost:8080/api/v1/health/ready`
- OpenAPI Docs: `http://localhost:8080/api/v1/docs`

### 2. Local One-Click Dev Launcher (Windows / macOS / Linux)

```bash
python run.py
```

Starts FastAPI (`:8000`), Vite (`:5173`), local OCR (`:8090`), and ASR (`:8867`), printing your LAN IP for direct mobile testing (`--no-ocr` / `--no-asr` available).

For Windows setup scripts, firewall rules, Android APK builds, and DB backup/restore CLI, see [Windows Setup & Operations Guide](docs/deployment/windows-guide.md).

<details>
<summary>Automated Tests & Quality Gates</summary>

```bash
# Backend lint, static audit & unit tests
.venv/bin/ruff check server services scripts run.py
python3 scripts/static_audit.py --strict
cd server && ../.venv/bin/pytest -q

# i18n & contract consistency
python3 scripts/check_i18n.py
python3 scripts/verify_contracts_and_tokens.py

# Web typecheck, unit tests & build
cd apps/web && npm run typecheck && npm run test:unit && npm run build

# Android build & unit tests
cd apps/android && gradle :sync:test :app:testDebugUnitTest :app:assembleDebug

# iOS lint & Swift Package tests (macOS + Xcode)
cd apps/ios
plutil -lint TeacherCopilot/Resources/*.lproj/Localizable.strings
xcodegen generate && swift test
```

</details>

---

## Documentation

| Category | Documents |
|---|---|
| Architecture | [System Architecture](docs/architecture/system-architecture.md) · [Module Design](docs/architecture/module-design.md) · [Mobile Compatibility Audit](docs/architecture/mobile-compatibility-audit.md) · [Roadmap](docs/TODO-ROADMAP.md) |
| Data & Sync | [Database ERD](docs/database/erd.md) · [Data Dictionary](docs/database/data-dictionary.md) · [Offline Sync Protocol](docs/sync/sync-protocol.md) |
| Deployment | [Deployment Guide](docs/deployment/deployment-guide.md) · [Windows Setup & Ops Guide](docs/deployment/windows-guide.md) |
| API & Security | [API Contract](docs/api/api-contract.md) · [AI Agent Architecture](docs/ai/agent-architecture.md) · [Security & Privacy Design](docs/security/security-design.md) · [Privacy Notice](docs/security/privacy-notice.md) |
| UI / UX | [DESIGN.md](docs/ui/DESIGN.md) · [UI/UX/UE Audit Report](docs/ui/ui-ux-ue-audit-report.md) · [Skills Registry](docs/ui/skills-registry.md) |

---

## License

Released under the [MIT License](LICENSE) for open-source learning and engineering exchange.
