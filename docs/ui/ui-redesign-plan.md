# TeacherCopilot-AI 三端产品级 UI/UX 重构方案与执行清单

> **制定依据**：Google Labs `taste-design`（`.agents/skills/taste-design/SKILL.md`）、`docs/ui/DESIGN.md`、`.agents/skills/frontend-design/SKILL.md`、`.agents/skills/teacher-copilot-design-system/SKILL.md`、`.agents/skills/swiftui-native-design/SKILL.md`、`.agents/skills/adaptive/SKILL.md`。  
> **视觉方向**：**Editorial Classroom Studio（教案工作室）** — 中性 Zinc/Slate 基底 + 单一低饱和 Cobalt Ink 主色（`#2558D9` / 暗 `#5B8AF5`），禁用霓虹渐变与彩虹图标堆砌，全端引入弹簧微动效与触感反馈。

## 1. 统一设计语言（Design Tokens & 跨端约束）
- **色彩（同步 `docs/ui/DESIGN.md`）**：浅色画布 `#F6F7F9` / 卡片 `#FFFFFF` / 辅底 `#ECEFF4` / 细分割线 `#E4E7EC`；深色画布 `#111318`（非纯黑）/ 卡片 `#1A1E26` / 分割线 `#272D3B`；唯一品牌主色 `#2558D9`（暗 `#5B8AF5`）。
- **数字排版**：所有 KPI、学号、考勤统计与分数使用等宽数字（Web `tabular-nums`、Android `tnum`、iOS `.monospacedDigit()` + `.contentTransition(.numericText())`）。
- **动效与触感**：Compose `AnimatedContent` + `spring` 按压缩放（`0.95–0.96`）+ `animateColorAsState` / `animateIntAsState`；SwiftUI `TactileScaleButtonStyle` + `.spring(response: 0.3, dampingFraction: 0.78)` + 轻触觉反馈。

## 2. 分批执行 Todo List

### UI-Batch 1：Web 端全面重构（Vue 3 + TypeScript + Element Plus — 已完成 ✅）
- [x] **UI-1**：升级 `tokens.css`、品牌命名（`TeacherCopilot` / `智能教师工作台`）、下拉选择与分页公共组件（`SubjectSelect`、`GradeLevelSelect`、`TablePagination`）。
- [x] **UI-2**：升级可折叠 `AppSidebar.vue`（236px ↔ 72px）、全宽自适应主内容区、全局右上角 `AppToastStack` 浮动通知栈、`useViewport` 大中小屏响应式与 `httpClient` 单飞 401 自动续期。
- [x] **UI-3 & UI-4**：重做 `LoginView.vue`、`DashboardView.vue`、`ClassesStudentsView.vue`（清除开发腔废话文案）。
- [x] **UI-1 验收**：Docker `web` 上线 + Vitest 7/7 + Playwright E2E 1/1 + 1680px / 1024px / 390px 实测截图复审通过。

### UI-Batch 2：Android 原生 Material 3 + Stitch `taste-design` 重构（Samsung `SM_G9860` 真机实测 — 已完成 ✅）
- [x] **UI-5**：引入 `material-icons-extended` 矢量图标、落地 `docs/ui/DESIGN.md` 中性色板与单主色、移除 Web 风格副标题与全宽警告条，改为顶栏轻量同步胶囊。
- [x] **UI-6**：重做原生移动端 5 大页面（深炭黑焦点卡 + 4×2 单色金刚区 + 细分割线今日教务流；高密度单行点名列表 `到/迟/假/缺` + 弹簧按压动效 + 底部固定提交栏；原生聊天式 AI 助理 + 底部输入栏 + Photo Picker 缩略图；原生分组设置与自动/浅色/深色主题切换）。
- [x] **UI-2 验收**：安装至 Android 真机实测并抓取工作台、点名、AI 助理、我的 4 页实机截图及无障碍树复审通过。

### UI-Batch 3：iOS 原生 SwiftUI + HIG + Stitch `taste-design` 重构（`iPhone 15 Pro Max` 真机 + `iPad mini` Simulator 已完成 ✅）
- [x] **UI-7**：重做原生移动端 5 大页面（深炭黑焦点卡 + 4×2 单色金刚区 + 单行高密度点名 + 触觉反馈与弹簧动画 + 原生聊天式 AI 助理 + PhotosPicker 缩略图 + 明暗主题切换）。
- [x] **UI-8**：落地 iPad `NavigationSplitView` 双栏自适应（`horizontalSizeClass == .regular`）。
- [x] **UI-3 验收**：`swift test` 10/10 通过；真机签名编译并安装启动至 `iPhone 15 Pro Max`，`iPad mini (A17 Pro)` Simulator 双栏布局编译启动复审通过。
