# TeacherCopilot-AI Skills 注册表与版本追踪

> **核查日期**：2026-12-24  
> **核查范围**：`.agents/skills/` 开发辅助 Skills、根目录 `skills/` 教学业务 Skills、第三方来源与许可证。  
> **边界**：开发辅助 Skills 只放 `.agents/skills/`，教学业务 Skills 只放 `skills/`，二者不混用。项目规则入口见根目录 `AGENTS.md` 与 `.agents/rules/`。

---

## 1. 目录约定

- 开发辅助 Skills：`.agents/skills/<skill-name>/SKILL.md`，需含 YAML frontmatter 的 `name` 与 `description`。
- 教学业务 Skills：`skills/<skill-name>/SKILL.md`，供后端 AI 编排调用。
- 第三方来源与许可证摘要：`.agents/skills/THIRD_PARTY.md`。

---

## 2. 外部开发辅助 Skills

| Skill 名称 | 适用平台 | 原始仓库 | 锁定 Commit | License | 落地状态 |
|---|---|---|---|---|---|
| `vue-best-practices` | Web (Vue 3) | https://github.com/vuejs-ai/skills | `198f0cd8f7f9c0a3d9b566ccc16de6677519ee78` | MIT（已保留 `LICENSE`） | 已安装，24 文件 |
| `frontend-design` | Web 视觉设计 | https://github.com/anthropics/skills | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Apache-2.0（已保留 `LICENSE.txt`） | 已安装，2 文件 |
| `design-accessibility` | Web 无障碍 | https://github.com/j4flmao/agent-skills | `bee4cfce58544ee4cb602cd12a4be61ee8956886` | MIT（已保留 `LICENSE`） | 已安装，8 文件 |
| `adaptive` | Android Compose | https://github.com/android/skills | `be1f7881aa19e20341208930ef7527eaca102d83` | Apache-2.0 | 已安装，18 文件 |
| `edge-to-edge` | Android System UI | https://github.com/android/skills | `be1f7881aa19e20341208930ef7527eaca102d83` | Apache-2.0 | 已安装，1 文件 |
| `testing-setup` | Android Testing | https://github.com/android/skills | `be1f7881aa19e20341208930ef7527eaca102d83` | Apache-2.0 | 已安装，5 文件 |
| `swiftui-modern` | iOS SwiftUI | https://github.com/Anoop-design/apple-dev-skills | `a1d09445d8c8d55ef5973531058b1a11eac32841` | MIT（已保留 `LICENSE`） | 已安装，8 文件 |
| `swiftui-native-design` | iOS 原生视觉 | https://github.com/Anoop-design/apple-dev-skills | `a1d09445d8c8d55ef5973531058b1a11eac32841` | MIT（已保留 `LICENSE`） | 已安装，6 文件 |
| `ios-adaptive-layout` | iOS 自适应布局 | https://github.com/Anoop-design/apple-dev-skills | `a1d09445d8c8d55ef5973531058b1a11eac32841` | MIT（已保留 `LICENSE`） | 已安装，4 文件 |
| `taste-design` | 三端语义设计系统 | https://github.com/google-labs-code/stitch-skills | `953d8f86cb1d19517afc93350e376b56778ee73e` | Apache-2.0（已保留 `LICENSE`） | 已安装，3 文件 |
| `jetpack-compose-performance` | Android 性能 | https://github.com/android/skills | `be1f7881aa19e20341208930ef7527eaca102d83` | Apache-2.0 | 未安装，按需引入 |
| `mobile-android-design` | Android 社区补充 | https://github.com/wshobson/agents | `ec7a90c03fcb6a453bf79e14de611b23d04c1c53` | MIT | 未安装 |

`adaptive`、`edge-to-edge`、`testing-setup` 的许可证文本以 `.agents/skills/THIRD_PARTY.md` 中的 Apache-2.0 链接为准。

---

## 3. 项目自建开发 Skills

| Skill 名称 | 职责 |
|---|---|
| `teacher-copilot-design-system` | 品牌色、语义色、明暗 Token 与 Web / Android / iOS 映射 |
| `teacher-copilot-component-guidelines` | 班级/学生选择器、考勤、请假、积分、AI 任务与同步冲突组件语义 |
| `teacher-copilot-ui-audit` | 基于实测证据的 UI/UX 审计流程 |

---

## 4. 教学业务 Skills（`skills/`）

与 `skills/README.md` 一致，当前共 16 个：

`exam-grading`、`parent-message`、`student-profile`、`student-analysis`、`attendance-summary`、`grade-analysis`、`homework-analysis`、`lesson-planning`、`exam-generator`、`semester-comments`、`weekly-report`、`class-meeting`、`teaching-summary`、`leave-summary`、`points-analysis`、`evaluation-summary`。

---

## 5. 官方规范（非 Skill）

- Material Design 3：https://m3.material.io/
- Jetpack Compose 与 Android Accessibility：https://developer.android.com/develop/ui/compose
- Apple HIG 与 SwiftUI Accessibility：https://developer.apple.com/design/human-interface-guidelines/
- WCAG 2.2 与 WAI-ARIA APG：https://www.w3.org/TR/WCAG22/

---

## 6. 更新规则

- 更新外部 Skill 前对比上游 Commit 与 LICENSE，不覆盖项目自建 Skill。
- 回滚时按本表 Commit SHA 恢复对应目录。
