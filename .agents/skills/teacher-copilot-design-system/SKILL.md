---
name: teacher-copilot-design-system
description: >-
  [项目自建] TeacherCopilot-AI 三端统一 Design System 与 Token 映射规范。
  当新建或修改颜色、字体、间距、圆角、明暗主题、同步状态色或核对 Web/Android/iOS Token 一致性时使用。
---

# TeacherCopilot-AI Design System（项目自建 Skill）

> **来源声明**：本 Skill 为 TeacherCopilot-AI 项目原创自建，非第三方外部 Skill。  
> **设计依据**：`docs/ui/design-system.md` 与品牌资产 `pic/20261215-164618.png`。

## 适用场景与触发条件

- 新增或调整 Web CSS Variables、Android Material 3 Theme、iOS SwiftUI Color/Typography。
- 新增业务状态色（考勤、请假、AI 置信度、离线同步六态）。
- 执行跨端 Design Token 映射核对或明暗主题回归检查。

## 所需项目上下文

1. `docs/ui/design-system.md`
2. Web：`apps/web/src/assets/styles/tokens.css`
3. Android：`apps/android/core/designsystem/src/main/kotlin/com/teachercopilot/core/designsystem/Theme.kt`
4. iOS：`apps/ios/Core/DesignSystem/TCDesignTokens.swift`

## 逐步执行流程

1. **核对语义 Token**：确认变更属于品牌色 (`brand.*`)、表面色 (`surface.*`)、文本色 (`text.*`) 还是语义色 (`semantic.*`)，禁止引入一次性页面私有色值。
2. **验证对比度**：Light 与 Dark 两套主题的正文文本对比度必须 ≥ 4.5:1，大号标题与关键状态图标 ≥ 3:1（WCAG 2.2 AA）。
3. **三端同步映射**：
   - Web 更新 `:root` 与 `html.dark` 中的 `--tc-*` 及 Element Plus `--el-color-*` 变量；
   - Android 更新 `TeacherCopilotLightColors` / `TeacherCopilotDarkColors` 与 `TeacherExtendedColors`；
   - iOS 更新 `TCColors`（含 Light/Dark 动态 `Color`）与 `TCSpacing` / `TCRadius`。
4. **同步状态六态校验**：确认 `synced`、`offline`、`pending`、`syncing`、`failed`、`conflict` 在三端的色彩与中文文案严格一致。
5. **更新文档与回归**：同步更新 `docs/ui/design-system.md` 并运行三端构建/预览检查。

## 禁止事项

- 禁止在业务组件中写死 `#165DFF` 等散落十六进制色值。
- 禁止仅更新 Web 端 Token 而遗漏 Android / iOS 映射。
- 禁止用无文字的小圆点替代离线/冲突等高风险状态提示。

## 真实业务示例

- **考勤状态映射**：`present` → `semantic.success`（出勤）、`late`/`early_leave` → `semantic.warning`（迟到/早退）、`absent` → `semantic.danger`（缺勤）、`leave` → `semantic.info`（请假）。
- **AI 批改置信度**：`< 60` 使用 `semantic.warning` 柔和底色高亮提示教师优先复核。

## 完成标准

- 三端 Token 文件中所有核心键名与色值与 `docs/ui/design-system.md` 100% 对齐。
- Light / Dark 主题切换无对比度回归，三端构建通过。
