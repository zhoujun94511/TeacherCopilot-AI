---
name: teacher-copilot-component-guidelines
description: >-
  [项目自建] TeacherCopilot-AI 教师业务公共组件交互语义与跨端实现边界规范。
  当设计或修改班级/学生选择器、考勤状态、请假状态、积分流水、AI 任务或同步冲突组件时使用。
---

# TeacherCopilot-AI 业务组件规范（项目自建 Skill）

> **来源声明**：本 Skill 为 TeacherCopilot-AI 项目原创自建，非第三方外部 Skill。  
> **配套文档**：`docs/ui/design-system.md`、`docs/ui/layout-guidelines.md`。

## 适用场景与触发条件

- 新增或修改跨页面复用的教师业务组件。
- 评估 Web (Element Plus)、Android (Compose)、iOS (SwiftUI) 同一业务概念的接口语义是否一致。

## 核心业务组件跨端契约

| 组件概念 | 跨端统一语义与必备状态 | 平台原生边界 |
|---|---|---|
| **SyncStatusBanner（同步状态条）** | 必支持 6 态：`synced` / `offline` / `pending(count)` / `syncing(done, total)` / `failed(count, reason)` / `conflict(count)`；提供 `onRetry` / `onOpenConflicts` | Web：顶栏轻提示；Android/iOS：顶部显性横幅 + 一键同步/冲突入口 |
| **ClassSwitcher（班级切换器）** | 仅展示当前 Workspace 已授权班级；切换触发上下文刷新；无权或空班级显式空态 | Web：顶栏 Select；Android：ModalBottomSheet；iOS：Menu / Sheet |
| **AttendanceStatusChip（考勤状态）** | 固定 5 态：`present`/`absent`/`late`/`leave`/`early_leave`，带颜色 + 中文标签 + 语义图标 | Android ≥ 48dp 热区；iOS 支持 VoiceOver 朗读完整状态 |
| **AiTaskStatusCard（AI 任务卡）** | 7 态：`pending`/`queued`/`processing(progress)`/`review_required`/`completed`/`failed`/`cancelled`；明确标注「待教师确认」 | 禁止自动采纳，必须显式呈现「复核并采纳」主按钮 |
| **DangerConfirmDialog（危险确认）** | 删除班级/学生、放弃未同步离线数据时必填二次确认与影响范围说明 | Web：`ElMessageBox`；Android：`AlertDialog`；iOS：`.confirmationDialog` / `.alert` |

## 逐步执行流程

1. 先检索现有公共组件（Web `components/`、Android `core/designsystem/`、iOS `Core/DesignSystem/`），确认无重复再新建。
2. 明确组件的 Props / Events / State 或平台等价参数，确保必须覆盖 Loading / Empty / Error / Disabled / Permission Denied 状态。
3. 编写对应平台组件单元测试或 Preview（Web Vitest / Android Compose Test / iOS Preview & XCTest）。

## 禁止事项

- 禁止为单个页面无理由抽离复杂抽象组件。
- 禁止在公共组件内部直接发起网络请求或操作本地数据库（必须通过回调/State 注入）。
- 禁止强行把 Web 表格或自定义非原生控件搬到 Android/iOS。

## 完成标准

- 新增组件具备明确类型定义、状态覆盖、无障碍标注与可复用验证。
