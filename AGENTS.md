# TeacherCopilot-AI Agent Workspace Instructions

本仓库采用 Antigravity 标准项目级发现目录 `.agents/`：
- 项目级规则：`.agents/rules/*.md`
  - `project-architecture.md`：Monorepo 边界、Fail-Closed 权限、契约单一真相源
  - `frontend-standards.md`：Vue 3 + TypeScript + Element Plus 工程规范
  - `native-android.md`：Kotlin + Jetpack Compose + Room 原生规范
  - `native-ios.md`：Swift 6 + SwiftUI + SwiftData 原生规范
  - `ui-ux-standards.md`：Design System、6 步页面设计流程与 UI/UX Audit 约束
- 项目级开发 Skills：`.agents/skills/<name>/SKILL.md`（与根目录 AI 教学业务 `skills/` 严格分离）
- 第三方开发 Skills 来源与许可证：`.agents/skills/THIRD_PARTY.md`

执行任何 UI 开发任务前，必须先读取对应平台规则与 Skill，完成 6 步设计流程并在交付前执行 UI/UX Audit。
所有端（Web / Android / iOS / Backend）单个源码文件严禁超过 1,000 行，超过 800 行须按业务域与职责进行模块化、组件化拆分。
