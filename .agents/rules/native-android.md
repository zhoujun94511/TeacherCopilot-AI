---
description: TeacherCopilot-AI Android 原生（Kotlin + Jetpack Compose + Room）工程规范
---

# Native Android Standards

1. 采用 Kotlin + Jetpack Compose + Material 3 + MVVM / Clean Architecture (`UI → ViewModel → UseCase → Repository → DataSource`)。
2. SDK 基准：`minSdk = 26`，`compileSdk = 35`，`targetSdk = 35`。
3. 启用 Edge-to-Edge 并正确消费 `WindowInsets`；根据 `WindowSizeClass` 自适应手机、平板与折叠屏（Compact 底部 5 Tab `NavigationBar`，Medium `NavigationRail`，Expanded 侧栏/双栏）。
4. 本地持久化使用 Room；离线考勤写业务表与写 `outbox_operations` 必须在同一 Room 事务中完成；后台同步使用 WorkManager（不假设强杀后准时运行）。
5. Token 与敏感密钥使用 Android Keystore 加密存储，禁止明文写入 SharedPreferences。
6. 禁止将 Web 页面的 HTML/ARIA 无障碍规则照搬到 Android；Android 无障碍必须使用 Compose `Modifier.semantics` 并以 TalkBack 标准验收。
