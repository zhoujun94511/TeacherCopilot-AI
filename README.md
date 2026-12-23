<div align="center">

<h1 align="center">
  <img src="pic/logo-192.png" width="80" height="80" alt="TeacherCopilot-AI logo" /><br />
  TeacherCopilot-AI
</h1>

**面向中小学教师、班主任与小型教师团队的开源 AI 智能教师工作台**

[![Web](https://img.shields.io/badge/Web-Vue%203%20%2B%20TypeScript-4FC08D.svg?logo=vuedotjs&logoColor=white)](apps/web)
[![Android](https://img.shields.io/badge/Android-Kotlin%20%2B%20Compose-3DDC84.svg?logo=android&logoColor=white)](apps/android)
[![iOS](https://img.shields.io/badge/iOS-Swift%206%20%2B%20SwiftUI-000000.svg?logo=apple&logoColor=white)](apps/ios)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20PostgreSQL-009688.svg?logo=fastapi&logoColor=white)](server)
[![OCR](https://img.shields.io/badge/OCR-RapidOCR%20PP--OCRv5-165DFF.svg)](services/ocr)
[![ASR](https://img.shields.io/badge/ASR-faster--whisper-7C3AED.svg)](services/asr)
[![Docker](https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED.svg?logo=docker&logoColor=white)](deploy/docker-compose.yml)
[![i18n](https://img.shields.io/badge/i18n-简中%20%7C%20English-F59E0B.svg)](#核心能力)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[简体中文](README.md) · [English](README_en.md)

[核心能力](#核心能力) · [功能一览](#功能一览) · [界面预览](#界面预览) · [工作方式](#工作方式) · [架构概览](#架构概览) · [快速开始](#快速开始) · [Windows 迁移与开发指南](#windows-开发环境迁移与运行指南) · [文档导航](#文档导航)

</div>

---

## 为什么做 TeacherCopilot-AI？

一线中小学教师和班主任每天要同时面对高频事务（考勤点名、请假销假、积分奖惩、背书打卡、家校沟通）与重度脑力工作（备课教案、试卷批改、错题整理、成绩统计、期末评语）。现有工具往往存在三个断层：

1. **桌面与手机割裂**：电脑端表格复杂，手机端只是网页缩放，在教室断网环境下连最基本的点名与记分都无法完成。
2. **AI 判题缺乏防误判护栏**：把整张试卷直接丢给大模型，既容易因光线阴影/潦草字迹产生算术幻觉，又缺乏分流机制，导致老师要么不敢信、要么还得逐题重审。
3. **数据孤岛与隐私风险**：学生档案、考勤、积分、成绩散落在微信群与 Excel 中，缺乏 Workspace 隔离、Fail-Closed 权限控制与审计追溯。

**TeacherCopilot-AI 作为开源学习与交流项目（MIT 协议）**，完整实践了「三端原生工程 + Outbox 离线同步引擎 + 独立 OCR / ASR 微服务 + SymPy 数学等价核验 + 80/20 置信度分流阅卷 + 多厂商大模型组件化接入」的全栈架构。

---

## 核心能力

### 1. 三端真正原生，一致的业务与数据契约
- **Web 端（Vue 3 + TypeScript + Element Plus + ECharts）**：面向复杂教务管理、Excel/CSV 批量导入导出、成绩分布图表、分屏 AI 阅卷复核与**手机扫码快捷登录**。
- **Android 原生（Kotlin + Jetpack Compose + SQLite Outbox + WorkManager）**：支持单手高频点名、积分/背书离线队列、断网重连自动同步、课前 10 分钟本地提醒、GPU 矢量轨道启动动效与自适应平板/折叠屏布局。
- **iOS 原生（Swift 6 + SwiftUI + SwiftData）**：遵循 Apple HIG、Keychain 凭据持久化与 401 自动续签、`NWPathMonitor` / `BGAppRefreshTask` 自动同步、课前本地提醒、iPhone / iPad 分栏自适应。
- **三端正式双语（i18n）与明暗主题**：统一 Design Tokens（[DESIGN.md](docs/ui/DESIGN.md)），采用各端官方资源规范（Web `vue-i18n` / Android `strings.xml` / iOS `.lproj/Localizable.strings`），支持 `简体中文 / English` 实时切换与深浅模式。

### 2. AI 试卷批改与 80/20 防误判闭环
- **等比例 `< 2MB` 高画质压缩组件（四端复用）**：Web（`ImageUploadCompressor.vue`）、Android（`ImageUploadCompressor.kt`）、iOS（`ImageUploadCompressor.swift`）与后端（[image_compressor.py](server/app/core/image_compressor.py)）统一采用 EXIF 纠偏 + 严格等比例缩放（长边 `≤ 2048px`）+ 阶梯画质压缩，保证清晰字迹同时严格控制在 `< 2MB`，并在上传组件中实时展示原体积 → 压缩后体积与 `≤ 2MB` 标识。
- **上传前毫秒级画质秒检（`/quality-check`，~22ms）**：实时检测清晰度、亮度、分辨率与 2×2 象限局部阴影明暗差，废片当场提示重拍。
- **批量连拍入队 + 自动匹配学生**：支持一次连拍/多选多份试卷批量上传，服务端按文件名与 Worker OCR 卷头信息自动匹配学生姓名/学号；未匹配试卷支持在 Web / Android / iOS 直接绑定学生并重试失败任务。
- **独立 OCR 微服务（`services/ocr/`，PP-OCRv5 ONNX）**：内置 EXIF 纠偏、低分辨自适应 2× 超分、形态学去阴影 + CLAHE 对比度增强双通道择优，以及按题号自动版面切图（`question_crops`）。
- **双通道交叉核验 + Base64 Prompt 隔离 + SymPy 符号等价校验**：通过 [prompt_isolation.py](server/app/ai/prompt_isolation.py) 强制隔离系统提示词、试卷元数据、不可信手写 OCR（`<untrusted_ocr_transcript>`）与多模态图片块，严禁 Base64 混入文本 JSON 或写入对话历史打爆 Tokens；并用 [math_verifier.py](server/app/ai/math_verifier.py) 对客观题、分数/小数、多项式、根式、三角函数做确定性数学校验，凡分歧强制降置信度阻断“假绿卷”。
- **80/20 智能分流阅卷 + 高频错题本**：高置信绿卷支持**整班一键批量采纳**写入正式成绩；黄/红卷打开复核抽屉**默认折叠高置信题**，仅置顶展示存疑题局部切图；批改结果自动沉淀为**班级高频错题本**并支持一键生成巩固练习作业。

### 3. 离线考勤/积分/背书与跨端增量同步引擎
- 移动端写入本地考勤、积分与背书打卡均支持 Outbox 离线暂存，断网不丢数据，联网自动推送。
- 支持 `operation_id` 幂等提交、`base_version` 乐观锁冲突检测（不静默覆盖）与 Web 冲突工作台人工裁决。

### 4. 多厂商 AI 模型、自托管语音识别（ASR）与 AES 传输安全
- 统一 Adapter 层支持 **Anthropic Claude / 通义千问 Qwen / Google Gemini / DeepSeek / OpenAI / 本地 Ollama / 任意 OpenAI 兼容接口**，支持 SSE 流式教学对话、一键将 AI 草稿转为班级作业/学生评语，供应商密钥采用 AES-256-GCM 加密落库（[crypto.py](server/app/core/crypto.py)）。
- 独立 **faster-whisper ASR 微服务（`services/asr/`）**：三端统一语音输入转文字（60 秒安全上限），免外部系统依赖，兼容 Android / iOS / Web。
- **敏感接口 AES-256-GCM 传输加解密与可配置白名单**：通过 [aes_transport.py](server/app/core/aes_transport.py) 提供 ECDH P-256 + HKDF-SHA256 会话握手（`/api/v1/security/handshake`），Web / Android / iOS 自动对登录、刷新、改密、供应商密钥、监护人信息等敏感写接口透明加解密；支持通过 `.env`（`AES_TRANSPORT_WHITELIST_PATHS` / `AES_TRANSPORT_ENCRYPTED_PATHS` / `AES_TRANSPORT_ENFORCE_REQUIRED`）及 Web 管理员设置页动态配置接口白名单（`/api/v1/security/aes-whitelist`）。

---

## 功能一览

| 模块 | 核心功能 | 覆盖端 |
|---|---|---|
| **教师工作台** | 今日概览、多班级切换、数据看板、快捷入口、通知中心、未读提醒与全局 AI 抽屉 | Web / Android / iOS |
| **班级与学生** | 多班级管理、学生 360° 档案、监护人信息与一键拨号、课表与课前 10 分钟提醒、座位图巡堂快速奖惩、成长报告卡口令分享与 SVG 导出、Excel/CSV 批量导入导出 | Web / Android / iOS |
| **考勤与请假** | 单行高频点名（出勤/迟到/请假/缺勤/早退）、离线考勤同步、请假审批与销假、考勤导出 | Web / Android / iOS |
| **积分与背书** | 积分流水账本（程序确定性汇总 + 离线队列）、统一快速奖惩面板、背书/默写打卡（含离线队列）、可配置综合素质评价 | Web / Android / iOS |
| **教学与成绩** | 考试管理、成绩录入与 Excel/CSV 导入导出、均分/及格率/优秀率趋势图表、高频错题本与一键生成巩固作业、作业催交与家校沟通 | Web / Android / iOS |
| **AI 助理与批改** | SSE 流式备课对话、语音转文字、历史会话、拍照问图、多厂商模型配置、试卷单拍/批量连拍批改、画质秒检、绿卷批量采纳与存疑题逐题复核 | Web / Android / iOS |
| **安全与治理** | Web 扫码快捷登录（支持相册选图）、设备会话管理与踢出、Workspace + Class 双层 Fail-Closed 隔离、Argon2id + JWT 轮换、**AES-256-GCM 敏感接口传输加解密与白名单配置**、AI 密钥加密落库、Android Keystore / iOS Keychain、Redis 登录限流、全量审计日志 | Web / Android / iOS / Backend |

---

## 界面预览

> 所有界面截图均已转换为轻量化 WebP 格式（存放于 [`pic/function_pic/`](pic/function_pic)）。**声明：当前展示的所有界面数据（含学生姓名、联系方式、成绩、考勤与对话等）均为测试数据，非真实数据。**

### Web 教师工作台（浅色 / 深色双主题）

<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/02-dashboard.webp" alt="Web 教师工作台（浅色）" /><br />
      <sub><b>教师工作台（浅色）</b> · 今日待办、班级切换与课表概览</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/12-dashboard-dark.webp" alt="Web 教师工作台（深色）" /><br />
      <sub><b>教师工作台（深色）</b> · 原生明暗双主题实时切换</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/09-ai-chat.webp" alt="Web AI 教学对话" /><br />
      <sub><b>AI 教学对话</b> · 流式备课、语音/传图与历史会话管理</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/10-ai-grading.webp" alt="Web AI 试卷批改工作台" /><br />
      <sub><b>AI 试卷批改工作台</b> · 80/20 置信度分流与批量直采</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/07-grades-wrongbook.webp" alt="Web 教学与成绩分析" /><br />
      <sub><b>教学与成绩分析</b> · ECharts 分数段分布与高频错题本</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/03-classes-students.webp" alt="Web 学生 360° 成长画像" /><br />
      <sub><b>班级与学生 360° 成长画像</b> · 成绩走势、考勤与监护人联动</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>展开查看更多 Web 端界面截图（登录扫码 / 课表 / 考勤 / 积分 / 教学资源 / 同步与审计日志）</b></summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/01-login-qr.webp" alt="Web 登录与扫码登录" /><br />
      <sub><b>登录与手机扫码快捷登录</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/04-schedule-seats.webp" alt="Web 周课程表与座位图" /><br />
      <sub><b>班级周课程表与座位表</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/05-attendance-leave.webp" alt="Web 考勤与请假管理" /><br />
      <sub><b>在线点名考勤与请假销假</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/06-points-evaluation.webp" alt="Web 积分流水与积分榜" /><br />
      <sub><b>积分流水账本与班级积分榜</b></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/08-teaching-resources.webp" alt="Web 教学资源预览与管理" /><br />
      <sub><b>作业、背书、家校沟通与教学资源管理</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/11-sync-audit.webp" alt="Web 同步冲突与操作审计日志" /><br />
      <sub><b>多端同步冲突裁决与全量操作审计日志</b></sub>
    </td>
  </tr>
</table>
</details>

### Android 原生端（Kotlin + Jetpack Compose）

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/01-dashboard.webp" width="200" alt="Android 首页工作台" /><br />
      <sub><b>首页工作台</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/02-attendance.webp" width="200" alt="Android 单手快速点名" /><br />
      <sub><b>单手快速点名</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/05-ai-chat.webp" width="200" alt="Android AI 教学助理" /><br />
      <sub><b>AI 教学助理</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/06-ai-grading.webp" width="200" alt="Android 试卷批改与复核" /><br />
      <sub><b>AI 批改与复核</b></sub>
    </td>
  </tr>
</table>

<details>
<summary><b>展开更多 Android 端界面（积分奖惩 / 班级课表 / 学生 360° 档案）</b></summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/03-points-recitation.webp" width="200" alt="Android 积分奖惩" /><br />
      <sub><b>积分奖惩与快捷记分</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/04-schedule-seats.webp" width="200" alt="Android 班级课表" /><br />
      <sub><b>班级课表与课前提醒</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/07-student-profile.webp" width="200" alt="Android 学生 360° 档案" /><br />
      <sub><b>学生 360° 成长档案</b></sub>
    </td>
  </tr>
</table>
</details>

### iOS 原生端（Swift 6 + SwiftUI）

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/01-dashboard.webp" width="200" alt="iOS 首页工作台" /><br />
      <sub><b>首页工作台</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/02-attendance.webp" width="200" alt="iOS 快速点名" /><br />
      <sub><b>单手快速点名</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/05-ai-chat.webp" width="200" alt="iOS AI 教学助理" /><br />
      <sub><b>AI 教学助理</b></sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/06-ai-grading.webp" width="200" alt="iOS 试卷批改与复核" /><br />
      <sub><b>AI 批改与复核</b></sub>
    </td>
  </tr>
</table>

<details>
<summary><b>展开更多 iOS 端界面（积分奖惩 / 班级课表 / 学生 360° 档案）</b></summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/03-points-recitation.webp" width="200" alt="iOS 积分奖惩" /><br />
      <sub><b>积分奖惩与快捷记分</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/04-schedule-seats.webp" width="200" alt="iOS 班级课表" /><br />
      <sub><b>班级课表与课前提醒</b></sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/07-student-profile.webp" width="200" alt="iOS 学生 360° 档案" /><br />
      <sub><b>学生 360° 成长档案</b></sub>
    </td>
  </tr>
</table>
</details>

---

## 工作方式

TeacherCopilot-AI 将教师日常工作拆解为 **三条协同闭环**，全部沉淀到统一的 Workspace 数据底座与学生 360° 成长画像中：

```mermaid
flowchart TD
    subgraph T1["① 日常教务与离线同步闭环（Android / iOS / Web）"]
        A1["手机离线点名 / 请假审批 / 积分 / 背书打卡"] --> A2["本地 SQLite / SwiftData<br/>写入 Outbox 队列"]
        A2 --> A3["联网自动推送 /sync/push<br/>幂等去重 + 乐观锁冲突裁决"]
    end

    subgraph T2["② AI 试卷批改与错题闭环"]
        B1["单拍/批量连拍 → 22ms 画质秒检"] --> B2["PP-OCRv5 超分去阴影<br/>+ 卷头匹配学生 + 按题切图"]
        B2 --> B3["多模态模型交叉判题<br/>+ SymPy 数学等价核验"]
        B3 --> B4["80/20 置信度分流<br/>绿卷批量直采 → 高频错题本与巩固作业"]
    end

    subgraph T3["③ 备课助手与家校协同闭环"]
        C1["多厂商 LLM + faster-whisper ASR<br/>Claude / Qwen / Gemini / DeepSeek / Ollama"] --> C2["SSE 流式教案 / 期末评语 / 沟通草稿"]
        C2 --> C3["一键落地作业/评语 · 成长报告卡口令分享"]
    end

    A3 --> CORE["PostgreSQL 统一业务底座（Fail-Closed 权限 + 全量审计日志）<br/>→ 学生 360° 成长画像 · 班级成绩趋势 · 家校沟通记录"]
    B4 --> CORE
    C3 --> CORE
```

---

## 架构概览

### Monorepo 目录结构

```text
TeacherCopilot-AI/
├── apps/
│   ├── web/                  # Vue 3 + TypeScript + Vite + Pinia + Element Plus + ECharts
│   ├── android/              # Kotlin + Jetpack Compose + Material 3 + WorkManager (API 26–35)
│   └── ios/                  # Swift 6 + SwiftUI + SwiftData + XcodeGen (iOS 17.0+, iPhone & iPad)
├── server/                   # FastAPI + SQLAlchemy 2.x + Alembic + PostgreSQL + Redis + Celery + MinIO + SymPy
├── services/
│   ├── ocr/                  # 独立 OCR 微服务（RapidOCR PP-OCRv5 ONNX + OpenCV 去阴影/超分/切图/画质秒检）
│   └── asr/                  # 独立自托管 ASR 语音微服务（faster-whisper int8，OpenAI 兼容接口）
├── packages/
│   ├── api-contracts/        # OpenAPI 3.1 契约 (openapi.json，125 个接口路径)
│   ├── shared-schemas/       # 三端共享错误码与业务枚举
│   ├── sync-protocol/        # 离线同步协议版本定义
│   └── design-assets/        # 三端共享设计动效资产
├── deploy/                   # Docker Compose（9 服务集群编排）与 Nginx 反向代理（已关闭 SSE 缓冲）
├── scripts/                  # 契约导出、i18n 门禁校验、仿真数据生成/还原、Golden 阅卷评测脚本
├── docs/                     # 架构、数据库 ERD、同步协议、TODO-ROADMAP 与 UI Design System 文档
├── run.py                    # 跨平台一键启动脚本（Windows / macOS / Linux）
├── .gitattributes            # 跨平台 LF 换行符统一约束
├── README.md                 # 简体中文说明
├── README_en.md              # English README
└── LICENSE                   # MIT 开源许可证
```

---

## 快速开始

### 1. 一键启动全栈服务（Docker Compose，推荐）

```bash
cp .env.example .env
# 按需修改 .env 中的数据库、Redis、MinIO 与 JWT 密钥
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
```

启动后将运行 **9 个服务容器**（`postgres`、`redis`、`minio`、`ocr`、`asr`、`api`、`worker`、`web`、`nginx`）：
- Web 管理台：`http://localhost:8080`
- 后端健康检查：`http://localhost:8080/api/v1/health/ready`
- OpenAPI 文档：`http://localhost:8080/api/v1/docs`

> **默认管理员账号（本地开发 / 演示环境）**
> - **用户名**：`admin`（或邮箱 `admin@teachercopilot.local`）
> - **默认密码**：`AdminPass2026`
> - **初始化方式**：使用 `python run.py` 一键启动或执行 `python scripts/seed_demo_data.py` 时会自动创建上述默认账号；Docker 首次部署可执行数据库迁移并创建管理员：
>   ```bash
>   docker compose --env-file .env -f deploy/docker-compose.yml run --rm api alembic upgrade head
>   docker compose --env-file .env -f deploy/docker-compose.yml run --rm api \
>     python -m app.cli create-admin --username admin --email admin@teachercopilot.local --display-name "系统管理员" --password "AdminPass2026"
>   ```
> - 生产环境请务必在「系统设置 → 修改密码」中更新默认密码。

### 2. 本地一键启动（Windows / macOS / Linux，支持局域网真机直连）

```bash
python run.py
```

默认自动启动 FastAPI 后端（`:8000`）、Vite 前端（`:5173`）、本地 PP-OCRv5（`:8090`）与 faster-whisper 语音识别（`:8867`），并在终端打印局域网 IP；Android / iOS 测试真机在登录页直接填写该局域网 IP 即可连接（可用 `--no-ocr` / `--no-asr` / `--mode prod` 按需裁剪）。

### 3. 自动化测试与质量门禁

```bash
# 后端代码检查与单元测试（133/133，含并发锁、限流、批量阅卷、成长报告卡、SymPy 核验、AES 白名单与 Base64 Prompt 隔离）
.venv/bin/ruff check server services run.py
cd server && ../.venv/bin/pytest -q

# 三端多语言一致性校验（0 issues）
python3 scripts/check_i18n.py

# Web 类型检查、单元测试（80/80，含纯 TS AES-GCM 互通、压缩组件与 i18n）与生产构建
cd apps/web && npx vue-tsc --noEmit && npx vitest run && npm run build

# Android 编译与离线同步/加密单测
cd apps/android && gradle :sync:test :app:testDebugUnitTest :app:assembleDebug

# iOS 工程生成、资源校验与 Swift Package 单测（共 31 个用例，需 macOS + Xcode）
cd apps/ios && plutil -lint TeacherCopilot/Resources/*.lproj/Localizable.strings && xcodegen generate && swift test
```

### 4. 端到端阅卷 Golden 评测

```bash
.venv/bin/python scripts/eval_grading_golden.py \
  --manifest path/to/golden_manifest.json \
  --ocr-url http://localhost:8866/ocr
```

---

## Windows 开发环境迁移与运行指南

本项目已完成 Windows 后端与前端的跨平台适配（包括 ASR 临时文件独占锁修复、`aiosqlite` 核心依赖、`run.py` 进程树清理、Celery `solo` 池自动切换与 `.gitattributes` LF 约束）。从 macOS 迁移到 Windows 时请按以下步骤操作：

### 1. 前置环境准备
- **Git for Windows**：仓库已配置 [.gitattributes](.gitattributes) 强制 `.env*` / `*.conf` / `*.py` / `*.yml` 使用 LF；拉取代码后无需手动转换行符。
- **Docker Desktop for Windows（推荐，启用 WSL2 后端）**：用于运行完整 9 服务后端集群。
- **Python 3.11 – 3.13** & **Node.js 20+**：用于本地开发调试、运行单测与 Web 前端开发。
- **Android Studio + JDK 17 + Android SDK（API 35）**：用于编译与真机调试 Android 客户端。
- **平台边界提示**：**iOS 端（`apps/ios`）编译与真机签名依赖 macOS + Xcode**，在 Windows 上可正常阅读/修改代码，但编译打包仍需 macOS 环境。

### 2. 初始化环境（PowerShell）

```powershell
# 1. 克隆仓库（如从 macOS 直接拷贝，请跳过 .venv / node_modules / build / DerivedData 等构建产物）
git clone <你的仓库地址> TeacherCopilot-AI
cd TeacherCopilot-AI

# 2. 初始化环境变量（.env 不会提交到 Git，从 macOS 迁移时可直接拷贝原 .env 或重新生成）
Copy-Item .env.example .env

# 3. 创建 Python 虚拟环境并安装后端依赖（已内置 aiosqlite 支持本地 SQLite 降级）
python -m venv .venv
.\.venv\Scripts\pip install -e "server[dev]"

# 可选：若要在 Windows 原生直跑本地 OCR / ASR（不走 Docker），安装对应依赖
.\.venv\Scripts\pip install -r services\ocr\requirements.txt
.\.venv\Scripts\pip install -r services\asr\requirements.txt

# 4. 安装 Web 前端依赖
npm --prefix apps\web install
```

### 3. 在 Windows 上启动后台服务

- **方式 0（最省心）：使用内置 Windows 一键脚本套件（`scripts\windows\`）**
  - 直接双击 [`scripts/windows/start.bat`](scripts/windows/start.bat) 打开交互菜单，或在 PowerShell 中直接执行：
    ```powershell
    # 1) Docker 全栈一键体检、生成 .env、启动 9 服务并初始化管理员
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1

    # 2) Docker 全栈启动并自动还原从 macOS 带来的最新 backups\db\*.dump 备份（含可选 MinIO 附件快照）
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -RestoreBackup

    # 3) 本地源码开发模式（无需 Docker，自动重建 Windows .venv / node_modules 并启动 run.py）
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -Mode local

    # 4) 放行 Windows 防火墙端口（供同局域网 Android / iOS 真机直连，自动请求管理员权限）
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\open_firewall.ps1

    # 5) 数据库维护（status / backup / restore / reset / clear）与一键停止全部服务
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\db_tool.ps1 -Action status
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\stop_all.ps1 -KillLocalDev

    # 6) Android 一键打包（Debug / Release APK 或 AAB，自动输出到 dist\android\ 并打印 SHA-256）
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 -BuildType debug -UseLanIp -Install
    powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 -BuildType release -Format apk
    ```

  > **macOS / Linux 一键打包脚本**：
  > - Android：`./scripts/build_android.sh debug --lan-ip --install` / `./scripts/build_android.sh release [--aab]`
  > - iOS（仅 macOS + Xcode）：`./scripts/build_ios.sh debug --install` / `./scripts/build_ios.sh release --export-method app-store`

- **方式 A：Docker Desktop 全栈集群（手动命令）**
  ```powershell
  docker compose --env-file .env -f deploy\docker-compose.yml up -d --build
  # 首次启动执行数据库迁移与初始化管理员
  docker compose --env-file .env -f deploy\docker-compose.yml run --rm api alembic upgrade head
  docker compose --env-file .env -f deploy\docker-compose.yml run --rm api python -m app.cli create-admin --username admin --email admin@teachercopilot.local --display-name "系统管理员" --password "AdminPass2026"
  # 校验就绪状态
  Invoke-RestMethod http://localhost:8080/api/v1/health/ready
  ```
- **方式 B：Windows 原生 Python 一键直跑（轻量开发）**
  ```powershell
  .\.venv\Scripts\python.exe run.py
  # 如暂不需要本地 OCR / ASR：.\.venv\Scripts\python.exe run.py --no-ocr --no-asr
  ```
  > 原生模式会自动将 Docker 内部主机名降级为本地 SQLite（`server/dev_teacher_copilot.db`）+ 本地存储 + FastAPI `BackgroundTasks`，按 `Ctrl+C` 会自动调用 `taskkill /F /T` 清理包括 Vite `node.exe` 在内的完整子进程树。

### 4. Windows 常用测试与局域网真机联调
```powershell
# 后端检查与单测（133/133）
.\.venv\Scripts\ruff.exe check server services run.py
Push-Location server; ..\.venv\Scripts\pytest.exe -q; Pop-Location

# Web 类型检查与单测（80/80）
npm --prefix apps\web run test:unit

# 多语言门禁校验
.\.venv\Scripts\python.exe scripts\check_i18n.py

# Android 编译与单测（确保 gradle 与 adb 已加入 PATH 且 adb devices 可见）
Push-Location apps\android; gradle :sync:test :app:testDebugUnitTest :app:assembleDebug; Pop-Location
```

- **局域网手机连 Windows 后端**：
  1. 运行 `.\scripts\windows\open_firewall.ps1`（或在 Windows Defender 防火墙放行入站 TCP `8080` / `8000`）；
  2. 执行 `ipconfig` 获取 Windows 局域网 IPv4（如 `192.168.1.100`）；
  3. Android / iOS 登录页服务器地址直接填 `192.168.1.100`（默认自动补全 `:8080/api/v1`；原生开发模式填 `192.168.1.100:8000`）。
- **一键数据库维护、备份与还原（macOS / Linux / Windows 通用，自动识别本地 SQLite 与 Docker PostgreSQL）**：
  ```bash
  # 查看当前数据库状态、Alembic 版本、核心表行数与历史备份
  python scripts/init_db.py status

  # 一键初始化迁移 + 幂等创建默认管理员（不覆盖已有数据）
  python scripts/init_db.py init

  # 一键热备当前数据库到 backups/db/
  python scripts/init_db.py backup --name before_upgrade

  # 一键还原最新备份（或传具体文件名/路径，省略参数进入交互编号选择）
  python scripts/init_db.py restore --latest

  # 清空业务数据（保留表结构 + VACUUM，清空前自动生成安全备份）
  python scripts/init_db.py clear --keep-admin   # 保留管理员账号、工作空间与 AI 模型密钥
  python scripts/init_db.py clear                # 清空全部表数据（保留表结构）

  # 一键彻底重置为干净初始库并重建默认管理员（可选 --seed 灌入演示数据）
  python scripts/init_db.py reset --seed

  # 收缩数据库体积并刷新统计信息 / 查看全部可还原备份
  python scripts/init_db.py vacuum
  python scripts/init_db.py list-backups
  ```
  > 可通过 `--target sqlite` 或 `--target docker` 显式指定目标引擎，加 `-y` 跳过二次确认；跨机迁移（macOS → Windows）直接执行 `backup` 后将 `backups/db/` 中的 `.dump` 或 `.db` 拷贝到目标机执行 `restore` 即可。

---

## 文档导航

| 类别 | 文档 |
|---|---|
| **系统与架构** | [系统架构](docs/architecture/system-architecture.md) · [模块设计](docs/architecture/module-design.md) · [双端兼容性审计](docs/architecture/mobile-compatibility-audit.md) · [开发路线图](docs/TODO-ROADMAP.md) |
| **数据库与同步** | [数据库 ERD](docs/database/erd.md) · [数据字典](docs/database/data-dictionary.md) · [离线同步协议](docs/sync/sync-protocol.md) |
| **API 与 AI** | [API 契约](docs/api/api-contract.md) · [AI Agent 架构](docs/ai/agent-architecture.md) · [安全与隐私设计](docs/security/security-design.md) |
| **UI / UX 规范** | [DESIGN.md](docs/ui/DESIGN.md) · [三端 UI/UX/UE 审计报告](docs/ui/ui-ux-ue-audit-report.md) |

---

## 开源声明与许可证

本项目定位为**开源学习与工程交流项目**，遵循 [MIT License](LICENSE) 开源发布。欢迎 Fork、提 Issue 与 PR 共同打磨中小学教师智能工作台工程实践。
