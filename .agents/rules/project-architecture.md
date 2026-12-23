---
description: TeacherCopilot-AI Monorepo 架构、契约单一真相源与 Fail-Closed 权限总则
---

# Project Architecture Rules

1. **三端独立原生原则**：Web (`apps/web`)、Android (`apps/android`)、iOS (`apps/ios`) 与后端 (`server`) 必须独立构建，禁止使用 React Native / Expo / WebView 冒充原生端。
2. **契约单一真相源**：FastAPI 导出的 `packages/api-contracts/openapi.json` 与 `packages/shared-schemas/` 为三端唯一契约来源，禁止手工复制维护三套不一致的接口或枚举定义。
3. **Fail-Closed 多租户与班级隔离**：所有 Workspace 与班级接口必须从 JWT 上下文与服务端数据库成员关系校验权限；无效、缺失或无权的 `workspace_id` / `class_id` 一律返回 `403`/`404`，严禁回退默认班级。
4. **分层职责**：
   - Backend：`Router → Service → Repository → Model`，禁止在 Router 中堆砌业务逻辑，禁止 AI Agent/Tool 绕过 Service 直连数据库。
   - 移动端：`UI → ViewModel → UseCase → Repository → Local/Remote DataSource`，禁止 UI 层直接操作 Room/SwiftData 或发起网络请求。
5. **AI 人类确认边界**：所有正式统计指标由确定性程序计算；AI 生成的批改结果、评语、家长消息必须经教师人工确认后才能落入正式业务数据。
6. **Skills 隔离**：根目录 `skills/` 仅放 AI 教学业务 Skills；`.agents/skills/` 仅放工程开发辅助 Skills。
7. **单文件行数红线与模块化拆分**：单个源码文件（`.py` / `.ts` / `.vue` / `.kt` / `.swift`）**严禁超过 1,000 行**（超过 800 行即应评估拆分）。必须按业务域与职责进行组件化/模块化拆分（如 `Models/`、`Networking/`、`Features/<Domain>/`、后端子路由与 `schemas.py`），确保高内聚、低耦合与可长期维护性。
