# TeacherCopilot-AI UI/UX Audit 核验清单

> **用途**：供项目自建 Skill `teacher-copilot-ui-audit` 与每阶段验收使用。所有结论必须基于**可验证证据**（真实运行截图、测试输出、DOM/Semantics 树检查），严禁凭主观审美或静态代码臆测打勾。

---

## 1. 通用业务体验核验（三端共用）

- [ ] **关键路径成本**：班主任完成一次日常考勤点名 ≤ 3 步（进班 → 标异常 → 提交）；快速记积分 ≤ 2 步。
- [ ] **状态完备性**：Loading / Empty / Error / Success / Disabled / Permission Denied 六大基础状态均已实现且文案为教师白话。
- [ ] **危险操作防呆**：删除班级、删除学生、批量覆盖成绩、放弃未同步离线数据均有明确二次确认。
- [ ] **防重复提交**：所有写操作提交按钮在请求中呈现 loading/disabled 状态。
- [ ] **明暗主题一致性**：Light 与 Dark 模式下文字可读、分割线清晰、状态色无刺眼或融底问题（正文对比度 ≥ 4.5:1）。
- [ ] **跨端业务语义一致**：同一学生在 Web / Android / iOS 展示的考勤状态、总积分、成绩字段含义与状态色完全一致。

---

## 2. 离线考勤与同步体验专项核验（Android / iOS）

- [ ] **显性状态表达**：已同步 / 离线 / 待同步(N) / 正在同步 / 同步失败 / 存在冲突均有清晰中文横幅或状态胶囊，而非单个无解释小图标。
- [ ] **断网可操作**：开启飞行模式后可顺畅浏览已缓存班级与学生名单并完成整班考勤提交。
- [ ] **崩溃/重启恢复**：离线提交后强杀 App 重新打开，考勤数据与待同步数量完整保留。
- [ ] **冲突人工裁决**：双设备修改同一记录触发冲突时，清晰并排展示「本地版本 vs 服务端版本」，提供明确解决选项且不静默覆盖。

---

## 3. 分平台原生与无障碍核验

### 3.1 Web（依据 WCAG 2.2 + WAI-ARIA APG）
- [ ] 语义化 HTML 标签（`nav`, `main`, `header`, `button`, `table`），无仅用 `div` 绑定点击事件冒充按钮。
- [ ] 全键盘可达（Tab 顺序合理、焦点可见、Dialog/Drawer 具备焦点陷阱与 Esc 关闭）。
- [ ] 表单输入均有显式 `<label>` 与 `aria-describedby` 错误提示关联。
- [ ] 桌面（1440px / 1280px）与移动端（390px）均无横向溢出与按钮遮挡。

### 3.2 Android（依据 Material 3 + Android Accessibility）
- [ ] 正确启用 Edge-to-Edge，状态栏与底部导航栏 Insets 无内容被遮挡。
- [ ] 所有可点击控件热区 ≥ 48dp × 48dp。
- [ ] 图标按钮与自定义组件配置 `Modifier.semantics { contentDescription = ... }`，TalkBack 朗读顺序清晰。
- [ ] 手机竖屏 / 平板横屏 / 折叠屏窗口切换布局正常，不丢失当前表单状态。

### 3.3 iOS（依据 Apple HIG + SwiftUI Accessibility）
- [ ] 使用原生 `NavigationStack` / `NavigationSplitView` / `TabView` / `.sheet`，手势返回与安全区无异常。
- [ ] 支持系统 Dynamic Type（放大至 Accessibility Large 时文本不截断、按钮不重叠）。
- [ ] 关键交互元素配置 `.accessibilityLabel` / `.accessibilityHint`，VoiceOver 焦点链路完整。
- [ ] 相机、相册、通知权限被拒绝时提供清晰的「前往系统设置」引导。

---

## 4. 审计记录模板（每阶段汇报附带）

| 问题 ID | 平台 | 严重级别 (P0/P1/P2) | 复现步骤 | 证据（截图/测试日志） | 责任模块 | 修复状态与复验结果 |
|---|---|---|---|---|---|---|
| `AUD-P1-01` | Web | P2 | `vite build` 主包 `index-*.js` 体积 1,132 kB（Element Plus 全量导入） | `apps/web` `vite.config.ts` 已拆分为 `vue-vendor` / `element-plus` / `echarts` 独立缓存块 | `apps/web` | 已优化（业务入口主包显著瘦身，按路由懒加载） |
| `AUD-P1-02` | Web | 已实测通过 | 真实 Chrome 浏览器对 `http://localhost:8080`（7 服务 Docker 栈）执行登录→工作台→明暗切换→AI 3 Tab（6 大厂商卡片）→班级与课表座位巡检 | 29/29 HTTP 请求返回 200，0 控制台错误；录屏留存 | `apps/web` | 已通过真实浏览器视觉与交互巡检 |
| `AUD-B5-01` | Web | P2 | 深色模式下工作台 `SimpleBarChart` 标题文字默认深灰对比度偏低 | Chrome 深色模式实测截图定位 | `apps/web/src/components/charts/SimpleBarChart.vue` | 已修复（接入 `useThemeStore().mode`，深色模式标题 `#F1F5F9`、坐标轴 `#94A3B8`） |
| `AUD-P1-03` | Android | 已实测通过（真机） | Android USB 真机实测：初版默认 ActionBar 遮挡 `SyncStatusBanner` 上边缘（`y=73..231` vs `203..338`）；改用 `NoActionBar` + Material 3 `TopAppBar` + 接入 `AttendanceRollCallScreen` 后重装复验 | 真机 `screencap` 截图 + `uiautomator dump` 节点树验证（`desc='同步状态：已同步'`、`desc='林小明 标记为 出勤'` 等 ≥48dp 热区全部生效） | `apps/android` | 已在 Android 真机修复并复验通过 |
| `AUD-P1-04` | iOS | 已实测通过（iPhone 真机 + Simulator） | 使用本地开发者签名 + 通配符描述文件完成真机签名构建并安装启动到 `iPhone 15 Pro Max` 真机（`iPad mini` 当前处于锁屏状态，解锁后可直接安装）；同时在 iOS 26.5 Simulator (`iPhone 17`) 完成浅色、深色 + `accessibility-medium` Dynamic Type 抓图校验 | `xcodebuild` (`Debug-iphoneos`) + `xcrun devicectl device install/launch` (`iPhone 15 Pro Max`) 真机启动通过；Simulator 亮/暗/Dynamic Type 截图留存；`swift test` (10/10) 通过 | `apps/ios` | 已完成 iPhone 真机安装启动与 Simulator 视觉/Dynamic Type 验收 |
| `AUD-UI-05` | Web | 已实测通过 | 依据 `docs/ui/DESIGN.md` 完成可折叠侧栏（236px↔72px）、全宽自适应内容区、全局右上角 `AppToastStack`、大中小屏组件化响应式与 `httpClient` 单飞 401 自动续期 | Vitest 7/7 + Playwright E2E 1/1 + 1680px/1024px/390px 实机截图复核通过 | `apps/web` | 已修复并上线本地 Docker（`http://localhost:8080`） |
| `AUD-UI-06` | Android / iOS | 已实测通过 | 接入 Google Stitch `taste-design` 技能并落地 `docs/ui/DESIGN.md`：重构双端为深炭黑焦点卡 + 4×2 单色金刚区 + 单行高密度点名（`到/迟/假/缺`）+ 原生聊天式 AI（接入真实 `/ai/conversations` 与 `/chat` 接口）+ 401 自动续期与弹簧触感微动效 | Android Gradle `:sync:test` + `:app:assembleDebug` + Samsung `SM_G9860` 真机在线实测截图；iOS `swift test` 10/10 + `iPad mini (A17 Pro)` Simulator 编译启动通过（物理 `iPad (2)` 待信任配对） | `apps/android`、`apps/ios` | 已完成双端重构与实测验收 |
