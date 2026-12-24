<div align="center">

<h1 align="center">
  <img src="pic/logo-192.png" width="76" height="76" alt="TeacherCopilot-AI logo" /><br />
  TeacherCopilot-AI
</h1>

<p>面向中小学教师、班主任与小型教师团队的开源 AI 智能教师工作台</p>

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" /></a>
  <a href="apps/web"><img src="https://img.shields.io/badge/Platforms-Web%20%7C%20Android%20%7C%20iOS-165DFF.svg" alt="Platforms" /></a>
  <a href="server"><img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20PostgreSQL-009688.svg" alt="Backend" /></a>
  <a href="deploy/docker-compose.yml"><img src="https://img.shields.io/badge/Deploy-Docker%20Compose-2496ED.svg" alt="Docker Compose" /></a>
  <a href="README_en.md"><img src="https://img.shields.io/badge/i18n-简中%20%7C%20English-F59E0B.svg" alt="i18n" /></a>
</p>

<p>
  <a href="README.md">简体中文</a> ·
  <a href="README_en.md">English</a>
</p>

<p>
  <a href="#核心能力">核心能力</a> ·
  <a href="#功能一览">功能一览</a> ·
  <a href="#界面预览">界面预览</a> ·
  <a href="#工作方式">工作方式</a> ·
  <a href="#架构概览">架构概览</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#文档导航">文档导航</a>
</p>

<br />

<img src="pic/function_pic/web/02-dashboard.webp" width="92%" alt="TeacherCopilot-AI Web 教师工作台预览" />

<sub>Web 教师工作台（浅色主题）· 展示数据均为测试数据，非真实数据</sub>

</div>

---

## 为什么做 TeacherCopilot-AI？

一线中小学教师和班主任每天要同时处理高频事务（考勤点名、请假销假、积分奖惩、背书打卡、家校沟通）与重度脑力工作（备课教案、试卷批改、错题整理、成绩统计、期末评语）。现有工具普遍存在三个断层：

- **桌面与手机割裂**：电脑端表格复杂，手机端只是网页缩放，在教室断网环境下无法完成最基本的点名与记分。
- **AI 阅卷缺乏护栏**：直接把整张试卷丢给大模型容易因阴影或字迹产生算术幻觉，缺乏分流复核机制，老师既不敢全信、又不得不逐题重审。
- **数据孤岛与隐私风险**：学生档案、考勤、积分和成绩散落在聊天群与表格中，缺少工作空间隔离、权限控制与审计追溯。

TeacherCopilot-AI 作为开源学习与工程交流项目（MIT 协议），提供了一套「三端原生应用 + 离线同步引擎 + 自托管 OCR/ASR + SymPy 数学核验 + 80/20 置信度分流阅卷 + 多厂商大模型接入」的完整实践。

---

## 核心能力

### 三端原生与一致契约

- **Web 端**：基于 Vue 3 + TypeScript + Element Plus + ECharts，面向教务管理、Excel/CSV 批量导入导出、成绩趋势图表、分屏 AI 阅卷与手机扫码快捷登录。
- **Android 原生**：基于 Kotlin + Jetpack Compose + SQLite Outbox + WorkManager，支持单手高频点名、离线积分/背书队列、断网自动同步、课前 10 分钟提醒与平板自适应。
- **iOS 原生**：基于 Swift 6 + SwiftUI + SwiftData，遵循 Apple HIG，支持 Keychain 凭据持久化、401 自动续签、后台自动同步与 iPhone/iPad 分栏自适应。
- **双语与主题**：统一 Design Tokens（[DESIGN.md](docs/ui/DESIGN.md)），采用各端官方资源规范，支持简体中文 / English 实时切换与浅色 / 深色双主题。

### AI 试卷批改与 80/20 防误判闭环

- **四端等比例压缩**：上传前统一完成 EXIF 纠偏、等比例缩放（长边 ≤ 2048px）与阶梯压缩，保证字迹清晰且严格控制在 2MB 以内。
- **上传前画质秒检**：`/quality-check` 在约 22ms 内检测清晰度、亮度、分辨率与局部阴影明暗差，废片当场提示重拍。
- **批量连拍与自动匹配**：支持连拍多份试卷入队，服务端按文件名与 OCR 卷头自动匹配学生；未匹配卷可在三端直接绑定并重试。
- **独立 OCR 微服务**：内置 RapidOCR（PP-OCRv5 ONNX），支持低分辨 2× 超分、去阴影与 CLAHE 增强双通道择优，以及按题号自动局部切图。
- **双通道交叉核验**：强制隔离系统提示词、不可信手写 OCR 与图片块（严禁 Base64 混入对话历史），并用 SymPy 对客观题、分数、多项式、根式与三角函数做符号等价校验，分歧自动降置信度阻断假绿卷。
- **80/20 分流与错题本**：高置信绿卷支持整班一键批量采纳；黄/红卷复核时默认折叠高置信题、仅置顶存疑题切图；批改结果自动沉淀为高频错题本并可一键生成巩固作业。

### 离线同步、多厂商模型与传输安全

- **离线 Outbox 引擎**：移动端考勤、积分、背书打卡均支持离线暂存与断网重连自动推送，提供 `operation_id` 幂等去重、`base_version` 乐观锁冲突检测与 Web 冲突裁决台。
- **多厂商原生流式接入**：统一适配 Anthropic Claude、通义千问 Qwen、Google Gemini、DeepSeek、OpenAI、本地 Ollama 与 Dify，全厂商支持原生 SSE 流式教学对话与一键落地作业/评语。
- **自托管语音识别**：独立 faster-whisper ASR 微服务，三端统一语音转文字（60 秒安全上限），无系统语音引擎绑定。
- **隐私与加密防护**：支持 ECDH P-256 + AES-256-GCM 敏感接口传输加密与白名单配置；AI 密钥及监护人联系方式、教师备注、请假事由等高敏字段采用 AES-256-GCM 落库加密；默认不向外部大模型发送学生姓名/学号。

---

## 功能一览

<table>
  <thead>
    <tr>
      <th width="16%" align="left">模块</th>
      <th width="64%" align="left">核心功能</th>
      <th width="20%" align="left">覆盖端</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>教师工作台</td>
      <td>今日概览、多班级切换、数据看板、快捷入口、通知中心与全局 AI 抽屉</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>班级与学生</td>
      <td>多班级管理、学生 360° 档案、监护人一键拨号、周课表与课前提醒、座位图巡堂、成长报告卡口令分享与 SVG 导出、花名册导入导出</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>考勤与请假</td>
      <td>单行高频点名（出勤/迟到/请假/缺勤/早退）、离线考勤同步、请假审批与销假、考勤报表导出</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>积分与背书</td>
      <td>积分流水账本（确定性汇总 + 离线队列）、快捷奖惩面板、背书/默写打卡、可配置综合素质评价</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>教学与成绩</td>
      <td>考试管理、成绩录入与导入导出、均分/及格率/优秀率趋势图表、高频错题本与一键生成巩固作业、作业催交与家校沟通</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>AI 助理与批改</td>
      <td>SSE 流式备课对话、语音转文字、拍照问图、多厂商模型配置、单拍/连拍批改、画质秒检、绿卷批量采纳与存疑题复核</td>
      <td>Web / Android / iOS</td>
    </tr>
    <tr>
      <td>安全与治理</td>
      <td>Web 扫码登录、设备会话管理、Workspace + Class 双层隔离、Argon2id + JWT 轮换、AES-256-GCM 传输与字段加密、限流与全量审计日志</td>
      <td>全端 / Backend</td>
    </tr>
  </tbody>
</table>

---

## 界面预览

> 所有截图已压缩为轻量化 WebP 格式（存放于 [`pic/function_pic/`](pic/function_pic/)）。声明：当前展示的所有界面数据（含学生姓名、联系方式、成绩、考勤与对话等）均为测试数据，非真实数据。

### Web 教师工作台（浅色 / 深色双主题）

<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/12-dashboard-dark.webp" alt="Web 教师工作台（深色）" /><br />
      <sub>教师工作台（深色）· 明暗双主题实时切换</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/09-ai-chat.webp" alt="Web AI 教学对话" /><br />
      <sub>AI 教学对话 · 流式备课、语音/传图与历史会话</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/10-ai-grading.webp" alt="Web AI 试卷批改工作台" /><br />
      <sub>AI 试卷批改工作台 · 80/20 置信度分流与批量直采</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/07-grades-wrongbook.webp" alt="Web 教学与成绩分析" /><br />
      <sub>教学与成绩分析 · ECharts 分数段分布与高频错题本</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/03-classes-students.webp" alt="Web 学生 360° 成长画像" /><br />
      <sub>班级与学生 360° 画像 · 成绩走势、考勤与监护人联动</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/04-schedule-seats.webp" alt="Web 周课程表与座位图" /><br />
      <sub>班级周课程表与座位表</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>展开查看更多 Web 端截图（登录扫码 / 考勤 / 积分 / 教学资源 / 同步与审计日志）</summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/01-login-qr.webp" alt="Web 登录与扫码登录" /><br />
      <sub>登录与手机扫码快捷登录</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/05-attendance-leave.webp" alt="Web 考勤与请假管理" /><br />
      <sub>在线点名考勤与请假销假</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/06-points-evaluation.webp" alt="Web 积分流水与积分榜" /><br />
      <sub>积分流水账本与班级积分榜</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/08-teaching-resources.webp" alt="Web 教学资源预览与管理" /><br />
      <sub>作业、背书、家校沟通与教学资源管理</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/11-sync-audit.webp" alt="Web 同步冲突与操作审计日志" /><br />
      <sub>多端同步冲突裁决与全量操作审计日志</sub>
    </td>
    <td width="50%" align="center">
      <img src="pic/function_pic/web/02-dashboard.webp" alt="Web 教师工作台（浅色）" /><br />
      <sub>教师工作台（浅色）· 今日待办与班级概览</sub>
    </td>
  </tr>
</table>
</details>

<br />

### Android 原生端（Kotlin + Jetpack Compose）

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/01-dashboard.webp" width="200" alt="Android 首页工作台" /><br />
      <sub>首页工作台</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/02-attendance.webp" width="200" alt="Android 单手快速点名" /><br />
      <sub>单手快速点名</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/05-ai-chat.webp" width="200" alt="Android AI 教学助理" /><br />
      <sub>AI 教学助理</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/android/06-ai-grading.webp" width="200" alt="Android 试卷批改与复核" /><br />
      <sub>AI 批改与复核</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>展开更多 Android 端界面（积分奖惩 / 班级课表 / 学生 360° 档案）</summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/03-points-recitation.webp" width="200" alt="Android 积分奖惩" /><br />
      <sub>积分奖惩与快捷记分</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/04-schedule-seats.webp" width="200" alt="Android 班级课表" /><br />
      <sub>班级课表与课前提醒</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/android/07-student-profile.webp" width="200" alt="Android 学生 360° 档案" /><br />
      <sub>学生 360° 成长档案</sub>
    </td>
  </tr>
</table>
</details>

<br />

### iOS 原生端（Swift 6 + SwiftUI）

<table>
  <tr>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/01-dashboard.webp" width="200" alt="iOS 首页工作台" /><br />
      <sub>首页工作台</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/02-attendance.webp" width="200" alt="iOS 快速点名" /><br />
      <sub>单手快速点名</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/05-ai-chat.webp" width="200" alt="iOS AI 教学助理" /><br />
      <sub>AI 教学助理</sub>
    </td>
    <td align="center" width="25%">
      <img src="pic/function_pic/ios/06-ai-grading.webp" width="200" alt="iOS 试卷批改与复核" /><br />
      <sub>AI 批改与复核</sub>
    </td>
  </tr>
</table>

<br />

<details>
<summary>展开更多 iOS 端界面（积分奖惩 / 班级课表 / 学生 360° 档案）</summary>
<br />
<table>
  <tr>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/03-points-recitation.webp" width="200" alt="iOS 积分奖惩" /><br />
      <sub>积分奖惩与快捷记分</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/04-schedule-seats.webp" width="200" alt="iOS 班级课表" /><br />
      <sub>班级课表与课前提醒</sub>
    </td>
    <td align="center" width="33%">
      <img src="pic/function_pic/ios/07-student-profile.webp" width="200" alt="iOS 学生 360° 档案" /><br />
      <sub>学生 360° 成长档案</sub>
    </td>
  </tr>
</table>
</details>

---

## 工作方式

TeacherCopilot-AI 将教师日常工作拆解为三条协同闭环，最终统一沉淀至 Workspace 数据底座与学生 360° 成长画像：

<p align="center">
  <img src="pic/function_pic/structure/workflow-zh.webp" width="96%" alt="TeacherCopilot-AI 教学业务流程图" />
</p>

---

## 架构概览

### 服务拓扑与技术栈

生产部署通过 Docker Compose 编排 9 个服务，全部运行于内部隔离网络 `internal`，对外仅暴露 Nginx 单一入口（默认 `:8080`）：

<table>
  <thead>
    <tr>
      <th width="16%" align="left">服务 / 端</th>
      <th width="34%" align="left">核心技术栈</th>
      <th width="50%" align="left">职责说明</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>客户端（三端）</td>
      <td>Vue 3 + TS / Kotlin Compose / SwiftUI</td>
      <td>Web 教务工作台 + Android / iOS 原生离线应用，共享 OpenAPI 契约与 Design Tokens</td>
    </tr>
    <tr>
      <td><code>nginx</code></td>
      <td>Nginx 1.27 Alpine</td>
      <td>统一反向代理（<code>:8080</code>）、CSP/安全响应头、关闭 SSE 缓冲、可选 HTTPS/HSTS</td>
    </tr>
    <tr>
      <td><code>api</code></td>
      <td>FastAPI + SQLAlchemy 2 + SymPy</td>
      <td>核心业务 API（125 路径）、Fail-Closed 权限、AES 传输/字段加密、原生 SSE 流式代理</td>
    </tr>
    <tr>
      <td><code>worker</code></td>
      <td>Celery 5 + Beat（<code>prefetch=1</code>）</td>
      <td>异步 AI 试卷批改、OCR+LLM+SymPy 交叉核验、定时巡检与过期数据清理</td>
    </tr>
    <tr>
      <td><code>ocr</code></td>
      <td>RapidOCR (PP-OCRv5 ONNX) + OpenCV</td>
      <td>22ms 画质秒检、2× 超分、去阴影双通道择优与按题切图；启动预热 + 持久化模型卷</td>
    </tr>
    <tr>
      <td><code>asr</code></td>
      <td>faster-whisper (int8, PyAV)</td>
      <td>自托管语音转文字微服务（OpenAI 兼容接口）；启动预热 + 停机释放 + 可选空闲回收</td>
    </tr>
    <tr>
      <td><code>postgres</code></td>
      <td>PostgreSQL 16（本地可降级 SQLite）</td>
      <td>核心业务主库与全量审计日志，Alembic 严格管理表结构迁移</td>
    </tr>
    <tr>
      <td><code>redis</code></td>
      <td>Redis 7 (AOF)</td>
      <td>Celery Broker、分布式限流、扫码登录、AES 会话密钥与报告卡短链缓存</td>
    </tr>
    <tr>
      <td><code>minio</code></td>
      <td>MinIO（本地可降级目录存储）</td>
      <td>私有对象存储，托管试卷原图、题干切图与教学附件，所有下载逐次鉴权</td>
    </tr>
  </tbody>
</table>

### 关键工程约束

- **契约单一真相源**：后端自动导出 OpenAPI 3.1（`packages/api-contracts/openapi.json`，125 条路径），与错误码枚举、同步协议版本和三端 Design Tokens 一起纳入自动化门禁校验。
- **纵深隔离与加密**：所有业务接口执行 `Workspace + Class` 双层 Fail-Closed 鉴权；敏感接口支持 ECDH + AES-256-GCM 传输加密，监护人联系方式、教师备注、请假事由与 AI 密钥落库加密。
- **异步与模型韧性**：移动端离线 Outbox 队列配合乐观锁冲突裁决；OCR / ASR 独立进程部署，支持启动预热、推理并发限流、优雅停机资源回收与离线镜像预打包（`PRELOAD_MODELS=1`）。

### Monorepo 目录结构

```text
TeacherCopilot-AI/
├── apps/
│   ├── web/               # Vue 3 + TypeScript + Element Plus + ECharts
│   ├── android/           # Kotlin + Jetpack Compose + WorkManager (API 26-35)
│   └── ios/               # Swift 6 + SwiftUI + SwiftData (iOS 17+, iPhone/iPad)
├── server/                # FastAPI 后端主服务
│   ├── alembic/           # 数据库迁移脚本（PostgreSQL / SQLite 兼容）
│   ├── app/
│   │   ├── ai/            # 多厂商原生 SSE 适配器、Prompt 隔离、SymPy 核验、OCR/ASR 客户端
│   │   ├── core/          # 配置校验、AES 传输与落库加密、限流、i18n、图像压缩
│   │   ├── models/        # SQLAlchemy 2 ORM 模型（含 EncryptedText 字段加密）
│   │   ├── modules/       # 13 个业务域路由（auth/student/attendance/grade/ai/sync 等）
│   │   ├── storage/       # MinIO / 本地私有对象存储抽象
│   │   └── workers/       # Celery 异步批改任务与定时维护巡检
│   └── tests/             # 139 项后端自动化测试（并发、同步、安全、阅卷、i18n）
├── services/
│   ├── ocr/               # RapidOCR (PP-OCRv5 ONNX) + OpenCV 图像增强与切图微服务
│   └── asr/               # faster-whisper 自托管语音识别微服务
├── skills/                # 教学业务 AI 技能提示词模板（教案/批改/评语/家校沟通）
├── packages/
│   ├── api-contracts/     # OpenAPI 3.1 契约 (125 个接口路径)
│   ├── shared-schemas/    # 三端共享错误码与业务枚举
│   ├── sync-protocol/     # 离线同步协议定义
│   └── design-assets/     # 三端共享动效与品牌资产
├── deploy/                # Docker Compose (9 服务编排) 与 Nginx 配置
├── scripts/               # 契约导出、静态走查、i18n 门禁、加密备份恢复与 TLS 证书脚本
├── docs/                  # 架构、ERD、同步协议、隐私告知与 Windows 指南
└── run.py                 # 跨平台一键本地启动脚本
```

---

## 快速开始

### 1. Docker Compose 一键部署（推荐）

```bash
# 第一步：复制配置并拉起 9 个服务容器（api 启动时会自动执行数据库迁移）
cp .env.example .env
# 生产环境请修改 .env 中 APP_ENV=production 及所有 CHANGE_ME 密钥
docker compose --env-file .env -f deploy/docker-compose.yml up -d --build

# 第二步：首次部署初始化管理员账号（默认关闭自助注册，此步必执行）
docker compose --env-file .env -f deploy/docker-compose.yml exec -T api \
  python -m app.cli create-admin \
  --username admin \
  --email admin@teachercopilot.local \
  --display-name "系统管理员" \
  --password "AdminPass2026"
```

启动后即可访问（本地/演示默认管理员 `admin` / `AdminPass2026`，生产环境请更换强密码并在首次登录后修改）：

- Web 管理台：`http://localhost:8080`
- 健康检查：`http://localhost:8080/api/v1/health/ready`
- OpenAPI 文档：`http://localhost:8080/api/v1/docs`

### 2. 本地一键开发启动（Windows / macOS / Linux）

```bash
python run.py
```

自动启动 FastAPI（`:8000`）、Vite（`:5173`）、本地 OCR（`:8090`）与 ASR（`:8867`），并在终端打印局域网 IP 供手机真机直连（支持 `--no-ocr` / `--no-asr` 按需裁剪）。

Windows 环境初始化、一键脚本、防火墙放行、Android 打包与数据库维护请查阅 [Windows 开发环境迁移与运维指南](docs/deployment/windows-guide.md)。

<details>
<summary>展开查看自动化测试与质量门禁命令</summary>

```bash
# 后端规范、静态审计与单元测试
.venv/bin/ruff check server services scripts run.py
python3 scripts/static_audit.py --strict
cd server && ../.venv/bin/pytest -q

# 多语言与契约一致性校验
python3 scripts/check_i18n.py
python3 scripts/verify_contracts_and_tokens.py

# Web 类型检查、单元测试与生产构建
cd apps/web && npm run typecheck && npm run test:unit && npm run build

# Android 编译与单测
cd apps/android && gradle :sync:test :app:testDebugUnitTest :app:assembleDebug

# iOS 工程校验与单测（需 macOS + Xcode）
cd apps/ios
plutil -lint TeacherCopilot/Resources/*.lproj/Localizable.strings
xcodegen generate && swift test
```

</details>

---

## 文档导航

| 类别 | 文档 |
|---|---|
| 系统与架构 | [系统架构](docs/architecture/system-architecture.md) · [模块设计](docs/architecture/module-design.md) · [双端兼容性审计](docs/architecture/mobile-compatibility-audit.md) · [开发路线图](docs/TODO-ROADMAP.md) |
| 数据库与同步 | [数据库 ERD](docs/database/erd.md) · [数据字典](docs/database/data-dictionary.md) · [离线同步协议](docs/sync/sync-protocol.md) |
| 部署与运维 | [部署指南](docs/deployment/deployment-guide.md) · [Windows 迁移与运维指南](docs/deployment/windows-guide.md) |
| API 与安全 | [API 契约](docs/api/api-contract.md) · [AI Agent 架构](docs/ai/agent-architecture.md) · [安全与隐私设计](docs/security/security-design.md) · [隐私告知](docs/security/privacy-notice.md) |
| UI / UX 规范 | [DESIGN.md](docs/ui/DESIGN.md) · [三端 UI/UX/UE 审计报告](docs/ui/ui-ux-ue-audit-report.md) · [Skills 注册表](docs/ui/skills-registry.md) |

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源发布，定位为开源学习与工程交流项目。欢迎 Fork、提 Issue 与 PR。
