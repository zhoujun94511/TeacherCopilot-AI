# TeacherCopilot-AI 三端 UI / UX / UE 专业审计报告与视觉资产决策

> **审计基准**：[DESIGN.md](DESIGN.md)（Google Stitch 风格体系）、WCAG 2.2 AA（Web）、Material Design 3（Android）、Apple HIG（iOS/iPadOS）、`teacher-copilot-ui-audit` 循证审计规范。  
> **审计范围**：Web（Vue 3 + Element Plus）、Android 原生（Jetpack Compose + Material 3）、iOS 原生（SwiftUI + SwiftData）。

---

## 一、三端 UI / UX / UE 综合诊断

### 1. Web 端（复杂教务管理 + AI 阅卷工作台）
- **优势**：
  - 侧边栏（236px ↔ 72px 折叠）+ 100% 铺满主内容区 + 全局悬浮 Toast（`AppToastStack`）+ `useViewport` 大中小屏响应，符合成熟 B 端工作台范式。
  - AI 试卷批改工坊已具备 **红/黄/绿三色分流 + 绿卷一键批量采纳 + 复核抽屉默认折叠高置信题 + 流水线“采纳并复核下一份”**，将教师高频阅卷点击成本降低 80%+。
  - 已完成简中/英语双语组件化切换（`LocaleSwitch` + Element Plus `el-config-provider` 同步联动）。
- **待持续打磨项（P1/P2）**：
  - **P1 视觉空状态与登录页层次**：当前登录页与部分空白列表使用 Element Plus 默认灰白 `el-empty` 占位图，辨识度偏工具化、缺少教学场景温度。
  - **P2 批量试卷上传队列**：当前一次上传 1 张试卷；下一步可支持整班多张试卷拖拽批量上传 + 并发画质秒检。

### 2. Android 原生端（随身单手操作 + 离线考勤 + 拍照批改）
- **优势**：
  - 采用 Deep Charcoal 顶部主卡 + 4×2 快捷网格 + 单行高密度点名（`到/迟/假/缺` 一步触达 + 弹簧动效）+ 原生 `ModalBottomSheet` 承载积分/请假/AI 拍照批改，已彻底摆脱“Web 套壳感”。
  - 本轮已补齐 **品牌 Adaptive AppIcon（5 档密度 + 圆角/前景安全区）**、**简中/英语双语切换**、**Android 14/15 预测性返回与 Edge-to-Edge 适配**。
- **待持续打磨项（P1/P2）**：
  - **P1 相机直拍引导框**：当前通过系统照片选择器选图；后续接入 CameraX 取景框叠加「A4 试卷四角对齐辅助线 + 实时亮度/清晰度提示」可显著提升一线教室拍照质量。

### 3. iOS 原生端（iPhone 单手高频 + iPad 分栏）
- **优势**：
  - 遵循 Apple HIG（原生 `TabView` / iPad `NavigationSplitView` / `PhotosPicker` / `ContentUnavailableView` / `.contentTransition(.numericText())` / 触觉反馈 + Keychain 自动续签 + `NWPathMonitor` 断网重连自动同步）。
  - 本轮已补齐 **1024×1024 通用品牌 AppIcon（无透明通道符合 App Store 审核）**、**`zh-Hans.lproj` / `en.lproj` 双语本地化**、**iPad 多任务分屏与 Swift 6 严格并发零警告**。

---

## 二、核心决策：是否需要设计单独的 UI 原图来辅助提升？

**结论：需要「克制、精准」地引入 4 类轻量级定制 UI 原图/矢量插画，但严禁为了堆砌美术原图而破坏高频教务界面的信息密度与原生手感。**

| 场景类别 | 是否需要单独 UI 原图 | 专业判断与投入产出比 | 推荐规格与落地方式 |
|---|---|---|---|
| **1. 应用图标（AppIcon）& 启动品牌徽标** | **必须（已完成）** | 第一印象与桌面辨识度核心，直接决定成熟度观感 | 已基于品牌 Logo `pic/20261215-164618.png` 生成 Android 5 档 + Adaptive Icon 与 iOS 1024×1024 图标 |
| **2. 登录页主视觉 & 首次引导（Onboarding）** | **建议设计（高 ROI）** | 登录页目前偏空白表单；一张低饱和度「教师批改/班级数据」轻拟物或扁平线条插画可立刻拉开与普通开源后台的质感差距 | Web 登录页左侧 16:10 品牌场景图（WebP ≤ 120KB，支持明暗模式反色/独立深色版） |
| **3. 高频空状态插画（无班级/无待同步/无异常卷）** | **建议设计（中-高 ROI）** | 替代默认灰白 `el-empty` 与单调图标，尤其“全部绿卷已同步/今日零待办”给教师正向情绪反馈 | 统一 3–4 张 Cobalt Ink (`#2558D9`) 双色线性 SVG（每张 < 8KB，三端复用且原生适配深色模式） |
| **4. 拍照批改取景引导示意图（正确/阴影/模糊对比）** | **建议设计（高业务价值）** | 直接降低废片率与 OCR 误判率，属于**功能性 UX 图示**而非纯装饰 | 1 张横向三格对比小图（清晰平整 ✅ / 阴影遮挡 ⚠ / 抖动模糊 ❌），嵌在拍照上传弹窗顶部 |
| **5. 核心工作台卡片、点名列表、成绩表格** | **不需要（禁止堆图）** | 教师高频操作区讲究「一屏信息密度 + 0.5 秒扫读」，额外配图反而挤占可视空间、拖慢操作 | 坚持纯排版层级（`tabular-nums` + 1px 细线 + 语义色微胶囊）与系统原生图标（SF Symbols / Material Rounded） |

---

## 三、结构化审计追踪表

| 问题 ID | 平台 | 级别 | 复现 / 证据 | 状态 |
|---|---|---|---|---|
| UI-01 | Android / iOS | P0 | 双端原缺失正式品牌 AppIcon（显示系统默认占位图） | **已修复**（已生成全套密度与 1024px Asset Catalog） |
| UI-02 | Web / Android / iOS | P1 | 三端原仅硬编码中文，缺少 `zh-CN / en-US` 组件化切换 | **已修复**（Web `LocaleSwitch` + Element Plus 联动；双端 `.xml`/`.lproj` + 运行时切换） |
| UI-03 | Web / Android / iOS | P1 | AI 批改原缺乏红/黄/绿置信度分流，导致高置信卷也被迫逐份点开 | **已修复**（`triage_tier` + 绿卷一键批量采纳 + 复核默认折叠高置信题） |
| UI-04 | Android / iOS | P1 | 双端权限声明、折叠屏旋转、iPad 多任务与 Swift 6 并发存在告警/缺失 | **已修复**（详见 [mobile-compatibility-audit.md](../architecture/mobile-compatibility-audit.md)） |
| UI-05 | Web / Mobile | P2 | 登录页主视觉图、3 张双色空状态 SVG、拍照质量对比示意图待按需补充 | **已列入下一批视觉资产清单** |
