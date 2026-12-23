# TeacherCopilot-AI 系统架构设计

> **阶段**：P0（现有工程分析与架构设计）  
> **日期**：2026-12-15  
> **品牌资产**：`pic/20261215-164618.png`（主视觉：蓝青渐变学士帽“T”字徽标 + 琥珀金流苏与 AI 星芒）

---

## 1. 工作区现状与本机工具链分析

### 1.1 当前工作区扫描结果

| 检查项 | 现状 |
|---|---|
| 工作区路径 | `<workspace-root>/TeacherCopilot-AI` |
| Git 状态 | **尚未初始化 Git 仓库**（无 `.git` 目录，无未提交代码冲突） |
| 已有文件 | 仅包含 `pic/20261215-164618.png`（品牌 Logo）、`.idea/`（IDE 配置）、`.venv/`（Python 3.13.5 空白虚拟环境，仅装有 `pip==26.0.1`） |
| 建设模式判定 | **全新绿地项目（Greenfield）**，直接按目标 Monorepo 架构一次性规范初始化，无需兼容历史遗留代码 |

### 1.2 本机开发工具链核查

| 工具链 | 状态 | 实测版本 / 路径 | P1 阶段前置说明 |
|---|---|---|---|
| Python | 可用 | `.venv` Python `3.13.5`（系统 `3.11.3`） | 后端统一使用 `.venv` (Python 3.13) + `pyproject.toml` |
| Node.js / npm | 可用 | Node `v26.13.0` + `npm` (`/opt/homebrew/bin/node`) | Web 端直接使用 `npm`（未安装 `pnpm`） |
| Xcode / Swift | 可用 | Apple Swift `6.3.2` (`xcodebuild` 可用，`arm64-apple-macosx26.0`) | 支持 iOS 原生编译与 Simulator 验证 |
| Android SDK / Gradle | **部分就绪（缺 JDK）** | `gradle` 与 `adb` 已装，但系统未配置 `JAVA_HOME` / JDK | P1 需确认或安装 JDK 17+（或指向 Android Studio 内置 JBR）方可本地编译 Android |
| Docker | **未安装/未在 PATH** | `docker: command not found` | P1 需安装 Docker Desktop / OrbStack / Colima 以验证 Docker Compose |
| GitHub CLI (`gh`) | 可用 | `/opt/homebrew/bin/gh` | 可用于仓库管理与外部 Skill 核查 |

---

## 2. 总体系统架构

TeacherCopilot-AI 采用 **「三端原生客户端 + 模块化单体后端 + 持久化异步 AI Worker + 离线同步引擎」** 架构。第一阶段严控基础设施复杂度，不引入微服务、Kubernetes 或服务网格。

```mermaid
flowchart TB
    subgraph Clients["三端客户端"]
        Web["Web 管理端\nVue 3 + TS + Vite + Pinia\nElement Plus + ECharts"]
        Android["Android 原生端\nKotlin + Jetpack Compose\nRoom + WorkManager + Hilt"]
        iOS["iOS 原生端\nSwift + SwiftUI\nSwiftData + BackgroundTasks"]
    end

    subgraph Edge["网关层"]
        Nginx["Nginx\nHTTPS / 反向代理 / 静态 Web 托管"]
    end

    subgraph Backend["模块化单体后端 (FastAPI)"]
        API["FastAPI REST API (/api/v1)\n统一鉴权 / Workspace&Class 权限 / OpenAPI"]
        Services["核心业务 Services\n班级/学生/考勤/请假/积分/成绩/作业/评价/沟通"]
        SyncSvc["Sync Service\nPush/Pull / 增量游标 / 幂等 / 冲突检测"]
        AISvc["AI Orchestrator\nAgents + Skills + Tools + Guardrails"]
    end

    subgraph Async["异步任务与 AI 能力层"]
        Redis[("Redis\nBroker / Cache / 限流 / 进度广播")]
        Celery["Celery Workers\nAI 批改 / OCR / 报表导出 / 通知"]
        LLM["LLM Provider Adapter\nOpenAI 兼容 / DeepSeek / Qwen / Ollama"]
        OCR["PaddleOCR Service\n版面与文字识别"]
        Dify["Dify (可选)\n外部 Workflow / 知识库"]
    end

    subgraph Storage["持久化存储层"]
        PG[("PostgreSQL 16\n唯一正式业务真相源")]
        MinIO[("MinIO 私有对象存储\n试卷图片 / 请假条 / 教学资源")]
    end

    Web -->|HTTPS JSON| Nginx
    Android -->|HTTPS JSON + Outbox Sync| Nginx
    iOS -->|HTTPS JSON + Outbox Sync| Nginx
    Nginx --> API
    API --> Services
    API --> SyncSvc
    API --> AISvc
    Services --> PG
    Services --> MinIO
    SyncSvc --> PG
    AISvc --> Services
    AISvc --> Redis
    Redis --> Celery
    Celery --> PG
    Celery --> MinIO
    Celery --> LLM
    Celery --> OCR
    Celery -.->|可选| Dify
```

---

## 3. 核心技术选型与版本依据

### 3.1 Web 前端 (`apps/web`)
- **框架**：Vue 3 (`<script setup>`) + TypeScript（`strict: true`）+ Vite + Vue Router + Pinia。
- **UI 组件库选定**：**Element Plus**（单一大型组件库，禁止混用 Naive UI）。
  - **选型依据**：中小学教师后台以高密度表格、复杂表单、抽屉/弹窗编辑、日期/上传控件为核心；Element Plus 中文生态成熟、表格/表单校验完备、支持 CSS Variables 深度定制明暗主题，且与团队设计系统 Token 映射成本低。
- **可视化与测试**：ECharts 5、Axios、Vitest、Playwright、ESLint + Prettier。

### 3.2 Android 原生 (`apps/android`)
- **语言与 UI**：Kotlin + Jetpack Compose + Material 3 + Navigation Compose。
- **架构与持久化**：MVVM + Clean Architecture (`UI → ViewModel → UseCase → Repository → DataSource`) + Hilt + Coroutines/Flow + **Room** + DataStore + Retrofit/OkHttp + Kotlinx Serialization + WorkManager + CameraX + Photo Picker + Android Keystore。
- **SDK 版本决策与依据**：
  - `minSdk = 26`（Android 8.0）：覆盖国内 98%+ 活跃教师设备，原生支持 `java.time`、自适应图标、通知渠道与现代 Android Keystore 加密能力，避免低版本兼容包负担。
  - `compileSdk = 35` / `targetSdk = 35`（Android 15）：满足 Google Play 与主流国内应用商店最新合规要求，完整支持强制 Edge-to-Edge 与大屏/折叠屏自适应 API。

### 3.3 iOS 原生 (`apps/ios`)
- **语言与 UI**：Swift 6 + SwiftUI + Swift Concurrency (`async/await`) + URLSession + Swift Package Manager + BackgroundTasks + AVFoundation + PhotosUI + Keychain。
- **本地数据库选定**：**SwiftData**（底层基于 Core Data 持久化存储）。
  - **选型依据**：结合 iOS 最低版本设定为 iOS 17.0，SwiftData 原生集成 SwiftUI `@Query`/宏模型、支持自定义 `ModelContext` 后台事务写入（满足考勤数据 + Outbox 同事务提交），大幅降低 Core Data 样板代码与线程安全出错率；对于复杂迁移通过 `VersionedSchema` + `SchemaMigrationPlan` 显式管理。
- **iOS 版本决策与依据**：
  - **Deployment Target = iOS 17.0**：完整支持 SwiftData、Observable 宏 (`@Observable`)、现代 `NavigationStack`、PhotosUI 与自适应布局，覆盖 iPhone XR/XS 及之后近 7 年主力机型，无需为 iOS 15/16 维护双套数据层。

### 3.4 后端 (`server`)
- **框架与库**：Python 3.13 + FastAPI + Pydantic v2 + SQLAlchemy 2.x（async + `asyncpg`）+ Alembic + PostgreSQL 16 + Redis 7 + Celery 5 + MinIO + PyJWT + `argon2-cffi` + pytest + httpx。

---

## 4. 三端契约与数据一致性机制

1. **单一真相源（Single Source of Truth）**：FastAPI 自动导出的 OpenAPI 3.1 Schema（提交至 `packages/api-contracts/openapi.json`）与同步协议定义（`packages/sync-protocol/`）。
2. **禁止手工复制维护三份接口**：
   - `packages/shared-schemas/` 存放跨端共享的枚举定义（角色、考勤状态、请假状态、AI 任务状态、同步操作状态、冲突类型、错误码 JSON）。
   - Web 端由 OpenAPI 生成 TypeScript 类型与 Axios Client（`openapi-typescript`）。
   - Android / iOS 端在 CI/脚本中通过 OpenAPI Schema 校验或生成 Kotlin (`@Serializable`) 与 Swift (`Codable`) DTO，并共用同一套契约测试固件（`tests/fixtures/`）。
3. **版本兼容策略**：
   - API 路径版本 `/api/v1`，非破坏性变更仅允许追加可选字段；客户端 JSON 解析必须开启「忽略未知字段」。
   - 同步协议独立声明 `protocol_version`（初始 `1.0`），服务端通过版本协商头 `X-Sync-Protocol-Version` 保证旧版移动端平滑降级或提示升级。

---

## 5. Monorepo 目录结构与 Antigravity 发现机制说明

目录结构严格采用总指令第五节规划，但针对 **Antigravity 项目级 Rules / Skills 发现机制** 做如下关键对齐（核自本机内置 `agy-customizations` 规范）：

- **关键发现**：Antigravity 自动发现项目级 Rules 和 Skills 的标准路径为仓库根目录的 **`.agents/`**（以及根目录 `GEMINI.md` / `AGENTS.md`），具体为 `.agents/rules/*.md` 与 `.agents/skills/<name>/SKILL.md`；而 `.antigravity/` 并非 Antigravity 默认自动扫描路径，且规则文件扩展名为 `.md`（非 `.mdc`）。
- **兼容落地策略**：
  - 将实际生效的规则与 Skills 存放在 **`.agents/rules/*.md`** 与 **`.agents/skills/<name>/SKILL.md`**（确保 Antigravity 100% 自动发现与渐进式加载）。
  - 若团队需要保留 `.antigravity/` 目录命名习惯，可在 P1 经用户确认后决定：**方案 A（推荐）** 以 `.agents/` 为唯一真相源，根目录 `AGENTS.md` 索引说明；或 **方案 B** 在 `.antigravity/` 存放并通过 `.agents/skills.json` 显式注册。

---

## 6. 第一版 MVP 范围与分阶段边界

| 阶段 | 核心目标 | 交付边界 |
|---|---|---|
| **P0（当前）** | 现状检查、全套架构/DB/API/同步/AI/安全/UI 规范 | 仅产设计文档与实施清单，**不写业务代码** |
| **P1** | Monorepo 骨架、FastAPI/PG/Redis/MinIO/Docker、认证与基础权限、OpenAPI 契约、Design Tokens、Rules & UI Skills 落地、三端导航骨架 | 三端独立构建通过，登录/刷新/退出/权限隔离闭环，基础 UI Audit |
| **P2（MVP 核心）** | 工作台、Workspace、班级、学生、课程、在线考勤、请假与销假、积分流水、基础成绩 | 三端核心高频业务闭环，数据强一致，权限隔离测试通过 |
| **P3（离线核心）** | Android Room + iOS SwiftData 本地库、Outbox、双端 Sync Engine、Push/Pull 增量游标、幂等与冲突人工处理 | 断网考勤→重启不丢→联网同步→双端冲突可识别可解决 |
| **P4（业务扩展）** | 作业、考试与试卷、成绩分析、综合素质评价、教学资源、背书任务、家校沟通、统计分析 | 完整覆盖教师业务面并补齐多班级/多教师协同 |
| **P5（AI 能力）** | LLM Provider Adapter、领域 Agents、16 个 Skills、Service Tools、Guardrails、AI 试卷批改（Celery 持久化异步 + 人工复核采纳） | 多模型可切、任务可恢复、严格权限与人工确认门 |
| **P6（移动增强）** | 拍照/选图、PaddleOCR、文档解析、语音输入、推送通知、平板/折叠屏/iPad 适配 | 原生能力与大屏体验完整验证 |
| **P7（发布加固）** | 全量安全审计、三端回归、备份与恢复演练、Docker 自托管生产发布 | 可直接给个人教师/小团队稳定自托管部署 |

---

## 7. P1 阶段详细实施清单（待用户确认 P0 后启动）

1. **仓库与工程初始化**：初始化 Git 仓库、`.gitignore`、`.env.example`、根目录 `README.md` 与 `Monorepo` 目录骨架。
2. **基础设施编排 (`deploy/`)**：编写 `docker-compose.yml`（PostgreSQL 16、Redis 7、MinIO、API、Worker、Web、Nginx）、健康检查与初始化脚本。
3. **后端底座 (`server/`)**：FastAPI 应用骨架、配置管理、SQLAlchemy 2.x 异步引擎、Alembic 初始迁移（`users`, `refresh_tokens`, `devices`, `workspaces`, `workspace_members`, `classes`, `class_members`, `audit_logs`）、Argon2id 密码哈希、JWT Access/Refresh 轮换与撤销、Fail-Closed 权限依赖、统一响应与错误码、健康检查与首个管理员初始化 CLI、pytest 集成测试。
4. **API 契约与共享 Schema (`packages/`)**：导出 `openapi.json`，建立 `shared-schemas`（错误码、枚举），配置 TS 类型生成与 Kotlin/Swift 契约校验脚本。
5. **Web 底座 (`apps/web/`)**：Vue 3 + TS + Vite + Pinia + Vue Router + Element Plus + Axios Client + Design Tokens（Light/Dark）+ 登录页 + 桌面/移动响应式工作台导航骨架 + Vitest/ESLint。
6. **Android 底座 (`apps/android/`)**：Gradle KTS 多模块骨架（`app`, `core:*`, `feature:auth`, `feature:dashboard`, `sync`）+ Compose Material 3 Design Tokens（Light/Dark）+ 5 Tab 底部导航骨架 + 登录页 + Keystore Token 存储 + JUnit 单元测试。
7. **iOS 底座 (`apps/ios/`)**：SwiftPM / Xcode 工程骨架（`TeacherCopilot`, `Core`, `Features`, `Sync`, `Tests`）+ SwiftUI Design Tokens（Light/Dark）+ 5 Tab 导航骨架 + 登录页 + Keychain Token 存储 + XCTest 单元测试。
8. **Antigravity Rules & UI Skills 落地**：创建项目 Rules（架构、前端、Android、iOS、UI/UX），按审查记录引入选定外部 UI Skills，编写 3 个项目自建 `teacher-copilot-*` Skills，执行首个三端 Token 映射检查与基础 UI/UX Audit。
