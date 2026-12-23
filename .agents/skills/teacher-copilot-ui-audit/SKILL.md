---
name: teacher-copilot-ui-audit
description: >-
  [项目自建] TeacherCopilot-AI 循证式 UI/UX 质量审计流程。
  在每个阶段或业务模块交付前使用，依据实测截图、无障碍树、测试日志与离线同步体验核对清单产出客观审计报告。
---

# TeacherCopilot-AI UI/UX Audit（项目自建 Skill）

> **来源声明**：本 Skill 为 TeacherCopilot-AI 项目原创自建，非第三方外部 Skill。  
> **核验基线**：`docs/ui/ui-ux-audit-checklist.md`。

## 适用场景与触发条件

- 完成任何业务模块或阶段（P1–P7）UI 开发后交付验收前。
- 修改全局导航、主题 Token、离线同步交互或无障碍实现后。

## 逐步执行流程

1. **确定审计范围**：列出本次涉及的 Web / Android / iOS 页面与公共组件。
2. **执行跨端基础核验**：
   - 检查 Light / Dark 主题对比度与 Token 使用情况；
   - 核验 Loading / Empty / Error / Success / Disabled / Permission Denied / Offline / Conflict 状态；
   - 核验关键高频任务操作步数（点名 ≤ 3 步、记积分 ≤ 2 步）。
3. **执行分平台专项核验**：
   - **Web**：启动真实页面截图或测试，配合 `design-accessibility` 核对 WCAG 2.2（语义标签、键盘导航、表单 label、焦点管理）及桌面/移动宽度响应；
   - **Android**：检查 Edge-to-Edge Insets、≥ 48dp 触控热区、Compose `Modifier.semantics`（TalkBack）与 `WindowSizeClass` 自适应；
   - **iOS**：检查原生 `TabView`/`NavigationStack`、Dynamic Type 放大、`.accessibilityLabel`（VoiceOver）与权限拒绝引导。
4. **诚实记录证据与环境限制**：
   - 每条通过项必须附带命令输出、测试结果或截图路径；
   - 缺少浏览器/模拟器/真机的项目必须明确标注「受环境限制未验证」，**严禁伪称通过**。
5. **输出问题清单并阻断修复**：按 P0（阻断）/ P1（高优）/ P2（建议）分级，修复所有 P0 与 P1 问题后再提交阶段验收。

## 禁止事项

- 禁止仅凭阅读源码静态打勾宣称“视觉验收通过”。
- 禁止把 Web ARIA 规则套用到 Android/iOS。

## 输出格式

在阶段汇报中附带结构化审计表：`问题 ID | 平台 | 级别 | 复现/证据 | 状态（已修复/未验证）`。
