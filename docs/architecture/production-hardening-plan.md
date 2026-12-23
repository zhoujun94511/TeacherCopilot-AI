# TeacherCopilot-AI 成熟度对齐与生产加固 Todo List（已完成 ✅）

> **目标**：对照成熟移动端生产标准，补齐冷启动会话恢复、系统级断网恢复自动同步、Redis 登录限流、全站统一通知与 SSE 流式 AI、CI 门禁等生产级能力。

## Batch H1（P0 — 移动端原生体验与离线自愈 ✅）
- [x] **H1-1（iOS）**：`TeacherCopilotApp` 冷启动从 Keychain 自动恢复会话（杀进程重开免登录）+ `LiveIOSClient.refresh` 401 自动续期。
- [x] **H1-2（iOS）**：接入系统 `Network.NWPathMonitor`，断网恢复后自动触发 `pushPending()` 同步本地 Outbox。
- [x] **H1-3（Android）**：配置 `ACCESS_NETWORK_STATE` 并接入 `ConnectivityManager.NetworkCallback`，断网恢复自动触发 `runSyncNow()`。

## Batch H2（P1 — 后端生产韧性与安全 ✅）
- [x] **H2-1（Backend）**：新增 `server/app/core/rate_limit.py`（Redis 滑动窗口限流 + 无 Redis 内存降级），接入 `/auth/login` 与 `/auth/register`，补齐 `test_hardening.py` 429 拦截测试。
- [x] **H2-2（Backend）**：新增 `GET /api/v1/health/ready` 真实探针（校验 PostgreSQL `SELECT 1` 与 Redis `PING`）。

## Batch H3（P1 — Web 体验一致性与 SSE 流式 AI ✅）
- [x] **H3-1（Web）**：全站 12 个剩余视图/组件 `ElMessage` 100% 统一至全局 `useFeedbackStore()` + `AppToastStack`。
- [x] **H3-2（Web）**：`AiChatPanel.vue` 改接真实后端 `POST /api/v1/ai/conversations/{id}/chat/stream`（SSE 流式打字机渲染 + `AbortController`「停止生成」）。

## Batch H4（P0/P2 — 工程治理与交付 ✅）
- [x] **H4-1（CI/CD）**：新增 `.github/workflows/ci.yml`（Backend `pytest`、Web `lint + Vitest + build`、Android `:sync:test`、iOS `swift test` 4 端门禁）。
- [x] **H4-2（Deploy）**：在 `deploy/docker-compose.yml` 增加可选 `ocr` profile（`docker compose --profile ocr up -d` 按需拉起 PaddleOCR）。

## Batch H5（全平台与双真机回归验收 ✅）
- [x] **H5-1**：Backend `pytest` **25/25 通过** + Docker `api` & `web` 重建上线 + `/api/v1/health/ready` 实测就绪 + Web `lint` / Vitest 7/7 / Playwright E2E 1/1 通过。
- [x] **H5-2**：Android 安装启动至 Samsung `SM_G9860` 真机、iOS 签名安装启动至 `iPhone 15 Pro Max` 真机验证通过。
