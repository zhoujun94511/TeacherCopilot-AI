# TeacherCopilot-AI 规划与实现审核对齐 & 待办优化清单（Todo List）

> **最新核验日期**：2026-12-21  
> **当前实测基准**：105 条 OpenAPI 路径、41/41 后端 pytest、9/9 Web Vitest + `vue-tsc` 0 错误、0 处 i18n 缺口、0 个超 800 行源码文件、Android Samsung `SM_G9860` & iOS `iPhone 15 Pro Max` 双端真机安装运行通过。

---

## 一、三态总览：已实现 / 轻量替代说明 / 后续可选演进

### 1. 已实现并通过自动化测试（Done & Verified）

| 能力域 | 后端 (`server/` + `services/ocr/`) | Web (`apps/web/`) | Android / iOS (`apps/android/` · `apps/ios/`) |
|---|---|---|---|
| **工程基础设施、跨平台启动与开源文档** | FastAPI + SQLAlchemy 2.x + 8 个可逆 Alembic 迁移 + 79 条 OpenAPI 路径 + Mac/Linux/Windows 跨平台兼容（LAN CORS、Windows Celery `solo` 池、单端口 SPA 静态托管）+ 根目录 `run.py` 一键局域网启动脚本 | Vue 3 + TS 严格模式 + Vite 拆包（`0.0.0.0` 局域网代理）+ Element Plus + Light/Dark Tokens + 简中/英语 i18n + 品牌 Logo / Lottie 启动徽标 | 品牌 AppIcon（Adaptive / 1024px）、Lottie 启动欢迎动画、简中/英语双语切换、MIT 协议与双语 `README.md` / `README_en.md` |
| **认证、设备管理、Workspace 成员与 Fail-Closed 权限** | Argon2id、Access/Refresh 轮换与重放家族吊销、设备注销、改密失效他端、Workspace/Class Fail-Closed 隔离、**Workspace 成员邀请/角色变更/移除（防移除最后所有者）**、管理员 CLI | 登录页（含主视觉图）、Token 注入、登出清理、`SettingsView.vue`（改密、在线设备吊销、Workspace 新建切换、**成员与角色权限管理**） | Android `SharedPreferences` + Keystore 凭据抽象；iOS `TCKeychainSessionStore`（`Security.framework`）；三端统一 17 个错误码 |
| **核心教师业务（在线 + 导入导出闭环）** | 班级/学生/监护人/360°画像、课程表与座位表、5 态在线考勤 + 不可变修订事件流、请假审批与销假、积分流水与冲正排行、综合素质加权评价与背书、考试与确定性成绩统计、**原生 `.xlsx` Excel & CSV 双向导入导出** | 工作台（ECharts + 空状态双色插画）、班级与学生（`.xlsx` 导出 / `.xlsx+.csv` 导入 / 360° 画像抽屉）、周课表与座位交换、考勤请假、积分排行、综合素质评价、成绩录入与 ECharts 分析 | Android & iOS 完整业务 Tab、单手快速点名（≥48dp 热区）、学生检索、成绩/请假/积分快捷操作、平板/折叠屏 `NavigationRail` 与 iPad `NavigationSplitView` |
| **离线同步协议 v1.0 与系统后台调度** | `sync_operations` 幂等、`sync_changes` 单调游标、`sync_conflicts` 冲突表、Push/Pull/Status/Resolve-Conflict（冲突裁决留痕） | 6 态 `SyncStatusBadge`、`NotificationBell.vue` 站内通知中心、`SyncConflictsView.vue` 并排冲突裁决 | Android 本地 SQLite Outbox + 网络恢复监听 + **`WorkManager` (`OutboxSyncWorker`) 后台定时同步**；iOS `SwiftData` Outbox + **`BGTaskScheduler` (`BGAppRefreshTask`) 后台刷新同步** |
| **AI 多厂商接入、SSE 流式对话与 80/20 拍照批改** | **Anthropic / Qwen / Gemini / DeepSeek / OpenAI / Ollama / Dify** 独立协议适配器、SSE 流式对话 + 重复输出熔断、Celery 异步批改 Worker、**单轨 PP-OCRv5 微服务（2×超分 + 去阴影 + 质量预检 + 按题切图）**、**SymPy 数学公式交叉核验（防假绿卷）**、绿/黄/红分流与一键批量采纳 | 6 厂商预设卡片与配置弹窗、`AiChatPanel.vue`（16 Skills + SSE）、`GradingStudioPanel.vue`（拍照引导三格图 + 质量预检 + 绿卷一键批采）、`GradingReviewDrawer.vue`（按题切图 + 数学核验标签 + 连续复核流水线） | Android **相机直拍 (`TakePicture` + `FileProvider`) + `PickVisualMedia` 相册 + 系统语音输入 (`RecognizerIntent`)** + 拍照引导与一键采纳绿卷；iOS **相机直拍 (`CameraCaptureSheet`) + `PhotosPicker` + `SFSpeechRecognizer` 语音输入** + 一键采纳绿卷 |
| **私有文件与容器化部署** | `MinioObjectStore` + `LocalPrivateObjectStore`（防路径穿越）、Fail-Closed 私有文件下载流、站内通知与 APNs/FCM Token 注册 | 私有文件鉴权预览与上传 | 8 服务 Docker Compose 栈（`postgres / redis / minio / ocr / api / worker / web / nginx`）+ `scripts/backup.sh` & `restore.sh` 双备份恢复 |

---

### 2. 架构选型差异说明（透明记录）

| 项 | 原初构想 | 当前落地实现与依据 |
|---|---|---|
| **Android 本地持久化与 DI** | Room + Hilt + Retrofit | 当前以零额外编译注解依赖的 `LocalTeacherDatabase`（原生 `SQLiteOpenHelper`）+ `LiveBackendClient` + `OutboxSyncWorker`（`WorkManager`）实现全部离线持久化、强杀恢复、冲突保留与后台同步闭环；后续若模块继续膨胀可平滑迁移至 Room/Hilt。 |
| **iOS Lottie 动效** | `airbnb/lottie-spm` | 因外部 SPM 源在受限网络下易拉取卡死，iOS 端在打包 `splash_welcome.json` 的同时，以零依赖 120fps 原生 SwiftUI 4 层关键帧动画等比还原，保证离线秒编译。 |

---

## 二、分批执行记录（Batch 1 – Batch 12，全部完成 ✅）

### Batch 1（高优先级 · Web 核心闭环补全 — 已完成 ✅）
- [x] **T1. 系统设置与账号安全页 (`SettingsView.vue`)**：补齐 Web 端修改密码、在线设备列表与远程注销、Workspace 切换/新建。
- [x] **T2. 成绩录入表单 + ECharts 看板可视化**：在 `GradesView.vue` 增加全班成绩批量录入表格，在 `DashboardView.vue` 与 `GradesView.vue` 接入真实 ECharts。
- [x] **T3. 综合素质评价页 & 背书列表 API**：补齐 `evaluation`（可配置维度加权评价）与 `recitations` 接口并落地 `EvaluationView.vue`。
- [x] **T4. 课程表 & 座位表（后端 API + Web 交互）**：开放 `class_schedules` 与 `classes.seat_layout` API（迁移 `20261215_07`），落地 `ScheduleSeatsView.vue`。

### Batch 2（高优先级 · AI 真实交互与批改体验升级 — 已完成 ✅）
- [x] **T5. AI 教学对话与 16 Skills 快捷生成**：新增 `ai_conversations`/`ai_messages`（迁移 `20261215_08`）与多厂商 PII 脱敏调用，落地 `AiChatPanel.vue`。
- [x] **T6. AI 试卷批改逐题复核抽屉**：新增 `GET /api/v1/ai/tasks/{id}` 详情与日志接口，落地 `GradingReviewDrawer.vue`。

### Batch 3（中优先级 · 数据流转、导入导出与通知/冲突中心 — 已完成 ✅）
- [x] **T7. 批量导入导出 + 私有文件鉴权下载**：实现学生花名册/成绩单导入导出及 Fail-Closed 私有文件下载流（`GET /files/{id}/content`）。
- [x] **T8. Web 通知中心 & 同步冲突集中处理页**：落地顶栏 `NotificationBell.vue`、`GET /sync/conflicts` 及 `SyncConflictsView.vue`。

### Batch 4（中优先级 · Android & iOS 原生持久化与网络层落地 — 已完成 ✅）
- [x] **T9. Android 原生网络与点名交互**：落地凭据安全存储、Fail-Closed API 契约、单手点名 `AttendanceRollCallScreen.kt` 与 `ApiClientContractTest.kt`。
- [x] **T10. iOS 原生网络与安全存储**：落地 `TCKeychainSessionStore`、Fail-Closed `TCApiClient` 与 `ApiClientAndSecurityTests.swift`。

### Batch 5（环境实测与真机验证 — 已完成 ✅）
- [x] **T11-A. Docker 集群栈与 PG16 备份恢复演练**：拉起全部服务通过健康检查，完成 8 个 Alembic 迁移及 `backup.sh → restore.sh` 真实演练。
- [x] **T11-B. Web 真实浏览器视觉与交互巡检**：Chrome 实测主流程、明暗主题切换、AI 教学对话/批改/6 厂商配置，0 报错。
- [x] **T11-C. 移动端真机与模拟器实测**：Android 真机与 `iPhone 15 Pro Max` 真机安装启动与无障碍核验。

### Batch 6（高优先级 · 生产可靠性与学生全景闭环 — 已完成 ✅）
- [x] **T12. MinIO 私有桶真实读写与备份**：`server/app/storage/object_store.py` 接入 `/files/upload` 与 `/files/{id}/content`，`backup.sh` 增加 MinIO 归档校验。
- [x] **T13. Celery 异步 AI 批改任务 Worker 与重试/取消**：`server/app/workers/ai_tasks.py` 实现持久化异步批改、`retry` 与 `cancel`。
- [x] **T14. Nginx 动态 DNS 加固 & 学生 360° 全景画像**：`nginx.conf` 接入 `resolver 127.0.0.11`，落地 `GET /students/{id}/profile` 与 `StudentProfileDrawer.vue`。

### Batch 7（高优先级 · Android & iOS 真机直连本地后端与真实持久化 — 已完成 ✅）
- [x] **T15. Android 真机直连闭环**：SQLite 持久化 + 真实 HTTP + Outbox 强杀恢复并同步入 PG16。
- [x] **T16. iOS 真机直连闭环**：`SwiftData` + `URLSession` + `Keychain` + `POST /api/v1/sync/push` 真机签名运行通过。

### Batch 8（中优先级 · 流式体验、自动化回归与 OCR/Dify/大屏扩展 — 已完成 ✅）
- [x] **T17. AI 对话 SSE 流式输出 + 重复/超时熔断**：`RepetitionCircuitBreaker` + `/chat/stream`。
- [x] **T18. Playwright Web E2E 自动化回归套件**：`apps/web/tests/e2e/teacher-core-flow.spec.ts` 实测通过。
- [x] **T19. 单轨 PP-OCRv5 独立微服务 + SymPy 数学核验 + Dify Provider**：完成 30 份真实小初高试卷基准评测、80/20 绿卷一键批采与按题切图复核。
- [x] **T20. 三端双语 i18n、品牌视觉资产与大屏自适应**：中英双语、品牌 AppIcon、Lottie 启动页、Android `NavigationRail` / iOS `NavigationSplitView`。

### Batch 9（Web 工作空间成员权限与原生 `.xlsx` Excel 引擎 — 已完成 ✅）
- [x] **T21. Workspace 成员管理（后端 + Web）**：新增 `GET/POST/PATCH/DELETE /api/v1/workspaces/{id}/members`（Fail-Closed 权限、防降级/移除最后所有者、审计留痕），落地 `SettingsView.vue` 成员与角色权限管理卡片，补充 `test_workspace_members_and_excel.py`（32/32 pytest 通过）。
- [x] **T22. 原生 `.xlsx` Excel 双向导入导出**：新增 `server/app/core/spreadsheet.py`（冻结表头、自适应列宽、`.xlsx`/`.csv` 自动识别），升级学生花名册与考试成绩单导出/导入接口，更新 `ClassesStudentsView.vue` 与 `GradesView.vue`（`vue-tsc` 0 错误、8/8 Vitest 通过）。

### Batch 10（移动端原生相机直拍、语音输入与系统后台静默同步 — 已完成 ✅）
- [x] **T23. Android 相机直拍 + 语音输入 + WorkManager 后台同步**：新增 `OutboxSyncWorker.kt`（15 分钟周期 + 联网约束）、`FileProvider` + `TakePicture` 相机直拍、`RecognizerIntent` 语音输入，接入 AI 助理与拍照批改卡片，`:app:assembleDebug :sync:test` 0 警告通过。
- [x] **T24. iOS 相机直拍 + 语音输入 + BGTaskScheduler 后台同步**：新增 `NativeHardwareHelpers.swift`（`CameraCaptureSheet`、`SpeechDictationController`、`BackgroundOutboxSyncScheduler`）、更新 `project.yml` 权限与后台任务标识，`swift test` 10/10、`xcodebuild` 0 警告编译通过。

### Batch 11（Docker 容器同步与路线图基线刷新 — 已完成 ✅）
- [x] **T25. 本地 Docker 集群镜像同步**：重建 `api / worker / web / ocr` 以同步 PP-OCRv5 单轨、SymPy 数学核验、Workspace 成员管理与原生 `.xlsx` 引擎。
- [x] **T26. 全景刷新 `docs/TODO-ROADMAP.md`**：刷新三态总览与实测基线数据，消除历史状态滞后。

### Batch 12（Mac / Linux / Windows 三端服务端兼容审计与局域网一键启动 — 已完成 ✅）
- [x] **T27. Mac / Linux / Windows 跨平台服务端兼容加固**：
  - `server/app/core/config.py` + `server/app/main.py`：默认启用局域网私有网段 CORS 正则（`10.x / 172.16-31.x / 192.168.x / localhost / 127.0.0.1`），支持 `SERVE_WEB_DIST=true` 单端口 SPA 托管；自动定位仓库根目录 `.env`。
  - `server/app/workers/celery_app.py`：Windows 平台自动切换 `worker_pool="solo"`，避免 POSIX `os.fork()` 崩溃。
  - `apps/web/vite.config.ts`：默认监听 `0.0.0.0:5173`，代理目标默认 `127.0.0.1:8000`（支持 `VITE_API_PROXY_TARGET` 覆盖，避免 Windows IPv6 `localhost` 代理失败）。
- [x] **T28. 跨平台局域网一键启动脚本 `run.py`**：实现零三方依赖的根目录 [run.py](../run.py)（支持 `--mode dev / prod / docker`、`--with-ocr`、`--open`，自动检测局域网 IPv4、`.venv` 解释器、`npm.cmd`/`npm`、Windows UTF-8 控制台与 `asyncio` 事件循环，以及三端统一子进程优雅退出）。

### Batch 13（三端统一双轨语音识别 ASR 闭环 — 已完成 ✅）
- [x] **T29. 后端统一语音转写接口与开源 ASR 适配层**：新增 `server/app/ai/asr_adapter.py`（支持开源自托管 `SenseVoice-Small` / `faster-whisper` / OpenAI 兼容 HTTP 端点与本地 `faster-whisper`，含能力探测与未成年人 PII 脱敏），开放 `GET /api/v1/ai/asr/status` 与 `POST /api/v1/ai/asr/transcribe`，新增 `server/tests/test_asr_transcribe.py`（33/33 pytest 通过、严格 Ruff 0 错误）。
- [x] **T30. Web 端双轨语音输入组件**：新增 `apps/web/src/components/common/VoiceInputButton.vue`（优先浏览器原生 `SpeechRecognition` 实时转写，不可用时自动降级 `MediaRecorder` 录音并调用服务端 `/ai/asr/transcribe`），接入 `AiChatPanel.vue` 并新增 `tests/VoiceInputButton.spec.ts`（`vue-tsc` 0 错误、9/9 Vitest 通过）。
- [x] **T31. Android & iOS 原生语音双轨兜底**：Android 端新增 `RECORD_AUDIO` 权限、`LiveBackendClient.transcribeAudio` 与 `MediaRecorder`（`.m4a` AAC）服务端兜底（解决国产无语音服务 ROM 痛点，`:app:assembleDebug :sync:test` 0 警告通过）；iOS 端新增 `LiveIOSClient.transcribeAudio` 与 `AVAudioRecorder` 兜底（`swift test` 10/10、`xcodebuild` 0 警告通过）。
- [x] **T32. 同步刷新路线图基线**：更新 `docs/TODO-ROADMAP.md` 至 Batch 13（81 条 OpenAPI 路径）。

### Batch 14（扫码快捷登录、移动端高频闭环补齐与三端 AI 历史漫游 — 已完成 ✅）
- [x] **T33. Web 扫码快捷登录（全栈四端）**：后端 `qr_login.py`（Redis 状态机 + `poll_secret` 防劫持 + 一次性消费 + 审计日志）、Web `QrLoginPanel.vue`、Android `QrLoginScannerScreen.kt`（CameraX + ZXing + 相册识图）与 iOS `QrLoginScannerView.swift`（AVFoundation + `CIDetectorTypeQRCode` + 相册识图），入口收口至双端「我的」右上角。
- [x] **T34. 移动端「站内通知 + 课表 + 成绩速览」闭环**：Android `AcademicAndNoticeScreens.kt` 与 iOS `AcademicAndNoticeViews.swift` 1:1 对齐，工作台升级为 2×4 企业级应用宫格，支持站内通知单条/一键已读、周一至周日课表与考试成绩分布速览。
- [x] **T35. 三端 AI 历史会话跨端漫游与契约刷新**：Android / iOS AI 助理新增「历史会话」抽屉与「新对话」按钮，对接 `/ai/conversations` 与 Web 端实时互通；导出最新 97 条 OpenAPI 路径至 `packages/api-contracts/openapi.json`。

### Batch 15（AI 班级真实数据上下文注入、一键动作落库与移动端 SSE 流式对齐 — 已完成 ✅）
- [x] **T36. Backend 真实班级上下文注入与一键落库**：新增 `server/app/modules/ai/context_builder.py`（脱敏汇总当前班级人数、考勤异常、待批请假、最近考试均分/及格率、近期作业与指定学生档案），在 `/ai/conversations/{id}/chat` 与 `/chat/stream` 支持 `class_id` / `student_id` / `skill_name`；新增 `POST /api/v1/ai/conversations/{id}/apply-action`（一键存为班级作业或写入学生教师评语，带 Fail-Closed 写权限与审计日志）及 `server/tests/test_ai_context_grounding.py`（37/37 pytest 通过）。
- [x] **T37. Web / Android / iOS 三端流式对话、技能切换与一键存为作业**：Web `AiChatPanel.vue` 自动携带当前班级上下文并新增「存为班级作业」；Android `LiveBackendAcademicExt.kt` + `AiChatTabContent.kt` 与 iOS `LiveIOSClient+Academic.swift` + `AiAssistantView.swift` 升级真实 SSE 流式打字输出、4 技能胶囊切换、班级上下文联动与一键存为作业，四端 0 文件超 800 行。

### Batch 16（自动错题本 + 一键巩固练习 + 移动端巡堂互动座位表 — 已完成 ✅）
- [x] **T38. Backend 自动错题本聚合与一键生成巩固练习**：新增 `server/app/modules/grade/wrong_questions_router.py`（`GET /api/v1/classes/{id}/wrong-questions` 聚合高频错题、失分人次、平均得分率与参考答案；`POST /api/v1/classes/{id}/wrong-questions/generate-practice` 一键生成错题巩固作业并留痕审计），补充 `server/tests/test_wrong_questions.py`（38/38 pytest 通过）。
- [x] **T39. Web 高频错题本 + 双端巡堂互动座位表 & 错题本闭环**：Web `GradesView.vue` 新增「班级高频错题本」卡片与一键生成巩固作业；Android `SeatsAndWrongQuestionsScreens.kt` 与 iOS `SeatsAndWrongQuestionsViews.swift` 1:1 落地巡堂互动座位表（点座位快捷 +1/+2/-1 加减分或看 360° 画像）及班级高频错题本，导出最新 100 条 OpenAPI 路径。

### Batch 17（批量拍卷自动匹配学生 + 移动端背书打卡与账号安全闭环 — 已完成 ✅）
- [x] **T40. Backend 批量拍卷自动匹配学生**：新增 `server/app/modules/ai/batch_grading_router.py`（`POST /api/v1/ai/tasks/batch-create` 支持最多 30 份试卷一次入队，按文件名/OCR 卷头学号姓名自动匹配学生并返回 `matched_count`/`unmatched_count`；`PATCH /api/v1/ai/tasks/{id}/assign-student` 快捷绑定未匹配学生），补充 `server/tests/test_batch_grading.py`（39/39 pytest 通过、102 条 OpenAPI 路径）。
- [x] **T41. Web 多图批量上传 + 队列内联补绑学生**：`GradingStudioPanel.vue` 支持一次选择多份试卷图片批量上传入队，队列中未匹配学生行提供内联下拉框一键绑定学生。
- [x] **T42. Android & iOS 批量选图批改 + 背书打卡 + 账号安全与设备管理**：Android (`GradingDetailScreens.kt`、`RecitationAndSecurityScreens.kt`) 与 iOS (`DetailNavigationViews.swift`、`RecitationAndSecurityViews.swift`) 1:1 落地 20 张批量选图入队、课堂一键背书打卡（过关/重背/未背与新建任务）、修改密码与在线设备列表远程强制下线。

### Batch 18（家校成长报告卡分享 + 离线 Outbox 扩展积分/背书 + 课前本地提醒 — 已完成 ✅）
- [x] **T43. Backend 成长报告卡分享与 Sync Push 扩展**：新增 `server/app/modules/student/report_card_router.py`（`POST /students/{id}/report-card/share` 生成带有效期与可选口令的脱敏快照分享链接、`GET /public/report-cards/{token}` 免登录只读查看、`GET /students/{id}/report-card/svg` 导出报告卡矢量长图）；新增 `server/app/modules/sync/extended_ops.py`，将 `point_record` 与 `recitation_record` 纳入 `/sync/push` 幂等离线同步协议，补充 `server/tests/test_report_card_and_sync.py`（41/41 pytest 通过、105 条 OpenAPI 路径）。
- [x] **T44. Web 成长报告卡分享弹窗 & 家长免登录公开页**：`StudentProfileDrawer.vue` 新增「分享成长报告卡」（支持设置口令、有效期、寄语与下载 SVG 卡片）；新增免登录路由 `/share/report/:token`（`PublicReportCardView.vue`，支持口令解锁与打印/存 PDF）。
- [x] **T45. Android & iOS 报告卡分享 + 积分/背书离线 Outbox + 课前 10 分钟本地提醒**：双端学生档案顶栏支持一键生成并系统分享成长报告卡链接；巡堂加减分与背书打卡弱网自动写入本地 Outbox 联网补传；课表页新增「课前 10 分钟提醒」开关（Android `ClassReminderScheduler.kt` / WorkManager、iOS `ClassReminderScheduler.swift` / `UNUserNotificationCenter`）。
