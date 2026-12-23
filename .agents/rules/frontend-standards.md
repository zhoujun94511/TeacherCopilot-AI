---
description: TeacherCopilot-AI Web 前端（Vue 3 + TypeScript + Element Plus）工程规范
---

# Frontend Standards (Web)

1. 必须使用 Vue 3 Composition API (`<script setup lang="ts">`) 与 TypeScript 严格模式（`strict: true`），禁止无理由使用 `any`。
2. 唯一大型 UI 组件库为 **Element Plus**，禁止混用 Naive UI / Ant Design Vue。
3. 主题与色彩必须消费 `apps/web/src/assets/styles/tokens.css` 中的 CSS Variables，禁止在业务页面硬编码散落色值；支持 Light / Dark 主题。
4. 页面 (`views/`) 仅负责组合组件与页面状态；API 统一封装在 `api/`；复杂逻辑抽入 `composables/` 或 `stores/`。
5. 列表、表单、弹窗必须覆盖 Loading / Empty / Error / Success / Disabled / Permission Denied 六类状态及危险操作二次确认。
6. 涉及 Web 页面或公共组件开发时，必须同时遵守 `.agents/skills/vue-best-practices/SKILL.md` 与 `.agents/skills/design-accessibility/SKILL.md`。
