import Foundation
#if canImport(SwiftUI)
import SwiftUI
#endif

public enum TCSyncState: String, CaseIterable, Sendable, Codable {
    case synced
    case offline
    case pending
    case syncing
    case failed
    case conflict

    public func displayLabel(count: Int = 0, isEnglish: Bool = false) -> String {
        switch self {
        case .synced:
            return isEnglish ? "Synced" : "已同步"
        case .offline:
            return isEnglish ? "Offline · Saved locally" : "离线模式 · 操作将本地保存"
        case .pending:
            return isEnglish ? "Pending (\(count))" : "待同步 (\(count) 条)"
        case .syncing:
            return isEnglish ? "Syncing (\(count))" : "正在同步 (\(count) 条)"
        case .failed:
            return isEnglish ? "Sync failed (\(count))" : "同步失败 (\(count) 条)"
        case .conflict:
            return isEnglish ? "\(count) conflict(s) to resolve" : "存在 \(count) 项冲突待处理"
        }
    }

    public func accessibilityHintText(isEnglish: Bool = false) -> String {
        switch self {
        case .synced: return isEnglish ? "Data is synced with server" : "当前数据已与服务端同步"
        case .offline: return isEnglish ? "Offline; attendance actions are saved locally" : "无网络连接，考勤操作将安全保存在本地"
        case .pending: return isEnglish ? "Tap to upload pending local changes" : "点击立即上传本地待同步数据"
        case .syncing: return isEnglish ? "Syncing data with server" : "正在与服务端同步数据"
        case .failed: return isEnglish ? "Tap to retry failed sync tasks" : "点击重试失败的同步任务"
        case .conflict: return isEnglish ? "Tap to review and resolve sync conflicts" : "点击进入冲突处理页面进行人工确认"
        }
    }

    public var accessibilityHintText: String {
        accessibilityHintText(isEnglish: false)
    }
}

public enum TCDesignTokens {
    // Canonical cross-platform contract tokens synced with docs/ui/design-system.md
    public static let brandPrimaryLightHex = "#165DFF"
    public static let brandPrimaryDarkHex = "#4C8DFF"
    public static let brandCyanLightHex = "#009CEB"
    public static let brandAILightHex = "#D97706"
    public static let brandAIDarkHex = "#FBBF24"

    // Stitch iOS Academic Handbook Cobalt tokens
    public static let stitchPrimaryLightHex = "#0037B0"
    public static let stitchPrimaryContainerHex = "#1D4ED8"
    public static let stitchPrimaryDarkHex = "#B7C4FF"
    public static let stitchSuccessLightHex = "#146C2E"
    public static let stitchWarningLightHex = "#8C5000"
    public static let stitchDangerLightHex = "#BA1A1A"

    public static let space1: Double = 4
    public static let space2: Double = 8
    public static let space3: Double = 12
    public static let space4: Double = 16
    public static let space6: Double = 24

    public static let radiusSm: Double = 6
    public static let radiusMd: Double = 12
    public static let radiusLg: Double = 16
}
