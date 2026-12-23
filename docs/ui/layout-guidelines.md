# 三端布局规范、原生交互边界与页面设计流程

> **核心边界**：统一 Design System 与业务 UX 语义，但**绝不要求像素级一致**，更**严禁将 Web 页面缩小塞进移动端**。Web、Android、iOS 必须分别遵循自身平台的导航与人体工学规范。

---

## 1. Web 端布局与导航规范 (`apps/web`)

- **桌面端（≥ 1024px）**：左侧可折叠侧边栏（228px / 64px 图标态）+ 顶栏（面包屑/页面标题 + Workspace 切换 + 班级切换器 + 快捷全局搜索 + 通知铃铛 + 明暗主题切换 + 教师头像）+ 主内容区（最大内容密度优化，支持宽表格横向滚动固定列）。
- **导航分组（教师/班主任双视角）**：
  1. 工作台（Dashboard）
  2. 班级与学生（班级管理、学生档案、座位表、课程表）
  3. 考勤与常规（考勤点名、请假销假、积分管理、综合评价、家校沟通）
  4. 教学与成绩（作业管理、试卷与考试、成绩分析、背书任务、教学资源）
  5. AI 助理（AI 对话与工具箱、AI 试卷批改、AI 任务中心）
  6. 系统设置（Workspace 与成员、AI 模型供应商、审计日志、个人设置）
- **移动/窄屏浏览器（< 768px）**：侧边栏自动转为抽屉（Drawer），表格降级为紧凑卡片列表，操作按钮收拢至底部操作条。

---

## 2. Android 原生布局与交互规范 (`apps/android`)

- **规范依据**：Material Design 3 + Jetpack Compose Adaptive + Edge-to-Edge（启用 `enableEdgeToEdge()`，正确消费 `WindowInsets`）。
- **窗口尺寸自适应（`WindowSizeClass`）**：
  - **Compact（手机竖屏）**：底部 `NavigationBar`（5 入口：工作台 / 班级 / AI 助理 / 任务 / 我的），高频点名/加分主按钮置于拇指舒适区（底部 FAB 或 BottomSheet）。
  - **Medium（平板竖屏 / 折叠屏展开）**：自动切换为左侧 `NavigationRail`。
  - **Expanded（平板横屏）**：左侧 `PermanentNavigationDrawer` + 列表-详情双栏（`ListDetailPaneScaffold`），例如左侧班级学生名单、右侧学生档案/考勤详情。
- **单手高频考勤优化**：全员默认「出勤」，大触控热区（≥ 48dp），单次点击快速切换「缺勤/迟到/请假/早退」，底部固定提交栏与离线状态横幅。

---

## 3. iOS 原生布局与交互规范 (`apps/ios`)

- **规范依据**：Apple Human Interface Guidelines (HIG) + SwiftUI 原生组件（`TabView`, `NavigationStack`, `NavigationSplitView`, `.sheet`, `.confirmationDialog`, `.searchable`）。
- **iPhone / iPad 自适应**：
  - **iPhone（Compact horizontalSizeClass）**：底部标准 `TabView`（5 入口：工作台 / 班级 / AI 助理 / 任务 / 我的），严格使用系统导航栏与返回手势。
  - **iPad（Regular horizontalSizeClass）**：采用 `NavigationSplitView`（侧边栏 + 内容列表 + 详情区），支持分屏多任务与键盘快捷键。
- **系统能力原生接入**：相机（`AVFoundation`）、照片选择（`PhotosUI` `PhotosPicker`）、文件选择（`fileImporter`）、Dynamic Type 动态字体缩放、Safe Area 安全区与系统深色模式自动适配。

---

## 4. 每个业务模块的 6 步强制 UI 设计流程

开发任何业务页面前，必须按顺序完成以下 6 步，禁止跳过信息架构直接写页面：

1. **业务场景分析**：明确角色权限、操作频率、前后置条件、正常/异常/断网流程及 Web 与移动端环境差异。
2. **页面信息架构（IA）**：明确导航层级、入口与返回路径、信息分组优先级、主/次/低频操作分级。
3. **布局设计**：明确栅格、内容宽度、留白密度、表格/卡片/表单结构及手机/平板/折叠屏/桌面响应规则。
4. **组件设计**：优先复用 Design System 与现有公共组件；新增公共组件前须说明跨页复用必要性并定义清晰的 Props/Events/State。
5. **交互实现**：完整覆盖 Loading / Empty / Error / Success / Disabled / Permission Denied / Offline / Syncing / Conflict / 危险操作确认 / 防重复提交。
6. **视觉与体验验收**：
   - Web：真实浏览器渲染 + 截图检查（Light/Dark、桌面/移动宽度）+ 无障碍检查；
   - Android：Compose Preview / 模拟器检查 + TalkBack / Semantics 检查；
   - iOS：SwiftUI Preview / Simulator 检查 + VoiceOver / Dynamic Type 检查；
   - 依据 [ui-ux-audit-checklist.md](./ui-ux-audit-checklist.md) 输出审计结论；当前环境缺失模拟器/真机时如实标记「未验证」，严禁伪称通过。
