---
description: TeacherCopilot-AI iOS 原生（Swift 6 + SwiftUI + SwiftData）工程规范
---

# Native iOS Standards

1. 采用 Swift 6 + SwiftUI + `async/await` + MVVM (`View → ViewModel → UseCase → Repository → DataSource`)，最低系统版本 **iOS 17.0**。
2. 本地数据库采用 SwiftData（配 `VersionedSchema` 显式迁移）；离线写入业务记录与 Outbox 必须在同一 `ModelContext` 事务提交。
3. 严格遵循 Apple HIG：iPhone 使用标准 5 Tab `TabView` + `NavigationStack`，iPad 使用 `NavigationSplitView`；原生接入 `AVFoundation`、`PhotosUI`、Dynamic Type 与系统深色模式。
4. 认证凭据统一存入 Keychain（`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`），严禁写入 `UserDefaults`。
5. `BackgroundTasks` 仅作为机会性后台同步入口，必须配合启动恢复、回前台补偿、网络恢复监听与手动同步确保最终一致。
6. iOS 无障碍以 SwiftUI `.accessibilityLabel` / `.accessibilityHint`、Dynamic Type 与 VoiceOver 验收为准。
