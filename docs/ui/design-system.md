# TeacherCopilot-AI 统一 Design System 与三端 Token 规范

> **品牌视觉来源**：`pic/20261215-164618.png`（蓝青渐变学士帽“T”字徽标 + 暖琥珀金流苏与 AI 星芒）  
> **设计原则**：专业、克制、清晰、高对比度、教师操作效率优先。三端共享品牌与语义 Token，具体控件与交互遵循各平台原生规范（Web Element Plus / Android Material 3 / iOS Apple HIG）。

---

## 1. 品牌与语义色彩 Tokens（Light / Dark）

所有正文与标签配色均满足 **WCAG 2.2 AA** 对比度（正文 ≥ 4.5:1，大字/图标 ≥ 3:1）。

| Token 名称 | Light Theme | Dark Theme | 语义用途 |
|---|---|---|---|
| `color.brand.primary` | `#165DFF` | `#4C8DFF` | 主操作按钮、当前导航激活、核心强调（源于徽标学士帽蓝） |
| `color.brand.primary.hover` | `#0E47CC` | `#74A7FF` | 主按钮悬停/按压态 |
| `color.brand.cyan` | `#009CEB` | `#38BDF8` | 辅色渐变、图表辅助序列（源于徽标天青高光） |
| `color.brand.ai` | `#D97706` | `#FBBF24` | AI 助理入口、AI 生成徽标、星芒提示（源于徽标琥珀金） |
| `color.brand.ai.surface` | `#FEF3C7` | `#3B2806` | AI 草稿/建议卡片柔和底色 |
| `color.surface.bg` | `#F6F8FB` | `#0F141E` | 页面画布底色 |
| `color.surface.card` | `#FFFFFF` | `#171E2C` | 卡片、弹窗、表格底色 |
| `color.surface.subtle` | `#EEF2F7` | `#1F293B` | 次级容器、表头、分组底色 |
| `color.border.default` | `#DCE3EE` | `#2B374D` | 卡片描边、分割线 |
| `color.text.primary` | `#0F172A` | `#F1F5F9` | 主标题、核心数据 |
| `color.text.secondary` | `#475569` | `#94A3B8` | 辅助说明、次级字段 |
| `color.text.muted` | `#64748B` | `#64748B` | 占位符、禁用文案 |
| `color.semantic.success` | `#15803D` | `#4ADE80` | 正常出勤、已同步、批改采纳、加分 |
| `color.semantic.warning` | `#B45309` | `#FBBF24` | 迟到/早退、等待同步、低置信度(<60)复核、逾期请假 |
| `color.semantic.danger` | `#DC2626` | `#F87171` | 缺勤、同步失败、存在冲突、扣分、危险删除 |
| `color.semantic.info` | `#0369A1` | `#38BDF8` | 请假中、正在同步、系统通知 |

---

## 2. 排版、间距、圆角与阴影 Tokens

### 2.1 Typography
- **Web 字体栈**：`Inter, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", system-ui, sans-serif`；数据/成绩/学号统一使用等宽数字 `font-variant-numeric: tabular-nums`。
- **Android**：系统默认 `Roboto` / 中文系统字体（支持系统字号缩放 `sp`）。
- **iOS**：系统 `SF Pro` / `PingFang SC`（全面支持 Dynamic Type `TextStyle`）。
- **字阶规范**：`display` (28/36)、`title.lg` (22/30)、`title.md` (18/26)、`title.sm` (16/24)、`body.md` (14/22)、`body.sm` (13/20)、`caption` (12/16)。

### 2.2 Spacing（4pt 基准网格）
`space.1 = 4px/dp/pt`、`space.2 = 8`、`space.3 = 12`、`space.4 = 16`、`space.5 = 20`、`space.6 = 24`、`space.8 = 32`。

### 2.3 Radius & Elevation
- `radius.sm = 6`（标签/徽章）、`radius.md = 10`（输入框/按钮）、`radius.lg = 14`（卡片/抽屉）、`radius.full = 9999`（胶囊/头像）。
- `shadow.sm`（卡片轻浮起）、`shadow.md`（下拉菜单/浮层）、`shadow.lg`（对话框/抽屉）；Dark 模式下优先通过亮度层级与 `1px` 细边框区分层级而非重阴影。

---

## 3. 三端 Token 映射机制

| 平台 | 落地方式 | 路径约定 |
|---|---|---|
| **Web (Vue 3)** | CSS Custom Properties (`:root` / `html.dark`) + 覆盖 Element Plus `--el-color-*` 变量 | `apps/web/src/assets/styles/tokens.css` |
| **Android (Compose)** | `TeacherCopilotTheme` 封装 Material 3 `lightColorScheme` / `darkColorScheme` + 扩展 `LocalTeacherColors` | `apps/android/core/designsystem/` |
| **iOS (SwiftUI)** | Asset Catalog Color Set（Any / Dark）+ `TCColors` / `TCTypography` / `TCSpacing` Swift 扩展 | `apps/ios/Core/DesignSystem/` |

---

## 4. 8 类必选交互状态与 6 类同步状态跨端语义

每个业务页面与公共组件必须显式处理：
1. **Loading**（骨架屏或局部加载指示，防页面跳动）
2. **Empty**（明确图标 + 白话指引 + 首选创建按钮）
3. **Error**（清晰可读错误说明 + 一键重试 + request_id 可折叠查看）
4. **Success**（轻量 Toast/Snackbar 反馈，不阻断高频连续操作）
5. **Disabled**（明确不可操作视觉态与原因提示）
6. **Permission Denied**（无权访问时的明确占位说明，不崩溃、不静默跳走）
7. **Offline / Syncing / Failed / Conflict**（详见下表）
8. **Dangerous Confirmation**（删除班级/学生、批量覆盖、清空本地未同步数据时强制二次确认）

### 离线与同步状态强制显性规范（禁止仅用小图标表达）
| 状态 | 语义色 | 跨端统一中文文案 | 交互动作 |
|---|---|---|---|
| `synced` | `success` | 已同步（含最近同步时间） | 点击可触发手动刷新 |
| `offline` | `warning` | 离线模式 · 操作将本地保存 | 顶部持久提示条，允许继续点名 |
| `pending` | `warning` | 待同步（N 条） | 显示待上传数量，支持点击立即同步 |
| `syncing` | `info` | 正在同步（M/N） | 显示进度指示 |
| `failed` | `danger` | 同步失败（N 条） | 展示原因 + 「重试」按钮 |
| `conflict` | `danger` | 存在 N 项冲突待处理 | 醒目红/橙横幅，一键直达冲突裁决页 |
