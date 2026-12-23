# Android & iOS 双端兼容性审计与加固清单

## 一、Android 端兼容性适配（API 26–35 / Android 8.0 – Android 15）

| 审计维度 | 风险点 | 本轮落地修复 |
|---|---|---|
| **应用图标（Android 8+ 圆形/圆角/水滴异形裁切）** | 原未配置 `ic_launcher` 与 Adaptive Icon，在三星/小米/华为桌面易变形或显示默认机器人 | 新增 `mipmap-{mdpi,hdpi,xhdpi,xxhdpi,xxxhdpi}` + `mipmap-anydpi-v26/ic_launcher.xml`（24% 安全区前景 + `#FFFFFF` 背景） |
| **Android 15 强制 Edge-to-Edge 与键盘顶起** | 状态栏/手势导航条遮挡、AI 对话框软键盘遮挡输入框 | `enableEdgeToEdge()` + `android:windowSoftInputMode="adjustResize"` + `Scaffold` 系统栏 Insets |
| **Android 14/15 预测性返回手势** | 缺少声明导致系统返回预览失效 | `AndroidManifest.xml` 启用 `android:enableOnBackInvokedCallback="true"` |
| **Android 13+ 细粒度媒体与通知权限** | Android 13 起 `READ_EXTERNAL_STORAGE` 废弃且通知须运行时权限 | 新增 `POST_NOTIFICATIONS`、`READ_MEDIA_IMAGES`，并为旧版 `READ_EXTERNAL_STORAGE` 限定 `maxSdkVersion="32"`；`camera` 硬件标记 `required="false"` 兼容无相机平板 |
| **折叠屏 / 平板横竖屏切换状态保留** | 折叠展开或旋转重建 Activity 导致考勤未提交勾选丢失 | `android:resizeableActivity="true"` + `android:configChanges="orientation|screenSize|screenLayout|smallestScreenSize|keyboardHidden"` + 自适应 `NavigationRail` |
| **网络安全配置与 Release R8 混淆** | 粗粒度 `usesCleartextTraffic` 不利于生产收口；Release 缺 ProGuard 规则 | 切换 `android:networkSecurityConfig="@xml/network_security_config"` + 新增 `proguard-rules.pro` 与 `release` 混淆配置 |
| **国际化（简中 / 英语）** | 仅硬编码中文 | 新增 `res/values/strings.xml` + `res/values-en/strings.xml` + `AppI18n.kt` 运行时切换 |

## 二、iOS / iPadOS 端兼容性适配（iOS 17.0 – iOS 26 / iPhone & iPad）

| 审计维度 | 风险点 | 本轮落地修复 |
|---|---|---|
| **AppIcon 与 App Store 审核规范** | 原无 `Assets.xcassets/AppIcon`，真机桌面白格 | 新增 `Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png`（不透明白底无 Alpha 透明像素），并在 `project.yml` 绑定 `ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon` |
| **iOS 隐私权限说明（防上架拒审/运行时闪退）** | 调用相机/相册/局域网后端时缺少 `UsageDescription` 会直接触发系统 Crash | `Info.plist` 补齐 `NSCameraUsageDescription`、`NSPhotoLibraryUsageDescription`、`NSLocalNetworkUsageDescription` 与 `NSAllowsLocalNetworking: true` |
| **iPad 多任务（Split View / Slide Over）与旋转** | 未声明 `UIRequiresFullScreen: false` 时 iPad 分屏受限 | `project.yml` 显式配置 `UIRequiresFullScreen: false` + 全方向支持 + `NavigationSplitView` 自适应 |
| **Swift 6 严格并发安全（Strict Concurrency）** | `PhotosPicker` 闭包捕获 `@MainActor` 状态 `selectedImageData` 产生并发告警 | 提前提取值类型 `let hasSelectedPhoto = selectedImageData != nil`，消除 Swift 6 并发告警 |
| **国际化（简中 / 英语）** | 仅硬编码中文 | 新增 `zh-Hans.lproj/Localizable.strings` + `en.lproj/Localizable.strings` + `CFBundleLocalizations` + `LocalePickerRow` 联动 `.environment(\.locale, ...)` |
