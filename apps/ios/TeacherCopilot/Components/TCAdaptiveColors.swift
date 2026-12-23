#if canImport(SwiftUI)
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

/// Adaptive Light/Dark semantic colors meeting WCAG 2.2 AA (>= 4.5:1) on both light cards and dark surfaces (#1C1C1E).
enum TCAdaptiveColors {
    static func adaptive(light: (CGFloat, CGFloat, CGFloat), dark: (CGFloat, CGFloat, CGFloat)) -> Color {
        #if canImport(UIKit)
        return Color(uiColor: UIColor { trait in
            let c = trait.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: c.0, green: c.1, blue: c.2, alpha: 1.0)
        })
        #else
        return Color(red: light.0, green: light.1, blue: light.2)
        #endif
    }

    /// Primary interactive text / icon tint (Light #1A53E0 6.1:1 on white; Dark #60A5FA 6.8:1 on #1C1C1E)
    static let brandText = adaptive(light: (0.102, 0.325, 0.878), dark: (0.376, 0.647, 0.980))

    /// Solid button background paired with white foreground text (~5.2:1 in both Light & Dark)
    static let brandFill = adaptive(light: (0.145, 0.388, 0.922), dark: (0.145, 0.388, 0.922))

    /// Success / Present / Positive Points text (Light #137333 5.9:1; Dark #4ADE80 10.3:1)
    static let emeraldText = adaptive(light: (0.075, 0.451, 0.200), dark: (0.290, 0.871, 0.502))

    /// Warning / Late / Pending text (Light #B45309 5.0:1; Dark #FBBF24 10.4:1)
    static let amberText = adaptive(light: (0.706, 0.325, 0.035), dark: (0.984, 0.749, 0.141))

    /// Info / Leave / Syncing text (Light #0369A1 5.9:1; Dark #38BDF8 8.9:1)
    static let skyText = adaptive(light: (0.012, 0.412, 0.631), dark: (0.220, 0.741, 0.973))

    /// Early Leave / Accent Purple text (Light #7E22CE 6.9:1; Dark #C084FC 6.9:1)
    static let purpleText = adaptive(light: (0.494, 0.133, 0.808), dark: (0.753, 0.518, 0.988))

    /// Danger / Absent / Negative Points text (Light #C81E1E 5.7:1; Dark #F87171 6.5:1)
    static let crimsonText = adaptive(light: (0.784, 0.118, 0.118), dark: (0.973, 0.443, 0.443))

    /// Notice / Coral accent (Light #C2410C 5.2:1; Dark #FB923C 7.5:1)
    static let coralText = adaptive(light: (0.761, 0.255, 0.047), dark: (0.984, 0.573, 0.235))

    /// Teal accent for tools (Light #0F766E 5.4:1; Dark #2DD4BF 9.6:1)
    static let tealText = adaptive(light: (0.059, 0.463, 0.431), dark: (0.176, 0.831, 0.749))
}

/// Shared keyboard dismissal helper for `.decimalPad` / `.phonePad` toolbars.
enum TCKeyboardDismiss {
    @MainActor
    static func dismiss() {
        #if canImport(UIKit)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }

    @MainActor
    static func openSystemSettings() {
        #if canImport(UIKit)
        if let url = URL(string: UIApplication.openSettingsURLString) {
            UIApplication.shared.open(url)
        }
        #endif
    }
}

/// Persists the teacher's last-used subject across Exam, Homework, and Recitation creation forms.
enum TCSubjectPreference {
    private static let key = "tc_ios_last_subject"

    static var lastUsed: String {
        let saved = UserDefaults.standard.string(forKey: key)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return saved.isEmpty ? L10n("recitation.default.subject") : saved
    }

    static func save(_ subject: String) {
        let trimmed = subject.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        UserDefaults.standard.set(trimmed, forKey: key)
    }
}

/// Plain teacher-friendly formatting for academic terms, workspace roles, parent communication channels, and offline queue items.
enum TCTeacherFormatting {
    static func formatTermLabel(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = trimmed.split(separator: "-")
        if parts.count == 2, let year = Int(parts[0]) {
            let season = parts[1].lowercased()
            if season == "fall" || season == "autumn" {
                return L10n("eval.term.fall.fmt", String(year))
            }
            if season == "spring" {
                return L10n("eval.term.spring.fmt", String(year))
            }
        }
        return trimmed
    }

    static func localizedWorkspaceRole(_ raw: String) -> String {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "owner": return L10n("role.owner")
        case "admin": return L10n("role.admin")
        case "teacher": return L10n("role.teacher")
        case "viewer", "readonly": return L10n("role.viewer")
        default: return raw
        }
    }

    static func localizedCommChannel(_ raw: String) -> String {
        switch raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "wechat": return L10n("comm.channel.wechat")
        case "phone", "call": return L10n("comm.channel.phone")
        case "sms", "message": return L10n("comm.channel.sms")
        case "in_person", "in-person", "face_to_face", "meeting": return L10n("comm.channel.in_person")
        case "home_visit", "home-visit": return L10n("comm.channel.home_visit")
        default: return raw.isEmpty ? L10n("profile.communications") : raw
        }
    }

    /// Formats an outbox operation's JSON payload into readable teacher summary text instead of raw UUID fragments.
    static func formatOutboxSummary(entityType: String, payloadJSON: String, createdAt: Date? = nil) -> String {
        guard let data = payloadJSON.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return fallbackTimeLabel(createdAt)
        }
        var parts: [String] = []
        switch entityType.lowercased() {
        case "attendance_session":
            if let date = obj["session_date"] as? String, !date.isEmpty { parts.append(date) }
            if let period = obj["period_label"] as? String, !period.isEmpty { parts.append(period) }
        case "attendance_record":
            if let rawStatus = obj["status"] as? String, let opt = AttendanceOption(rawValue: rawStatus) {
                parts.append(opt.fullLabel(isEN: AppLocalization.currentLocaleCode == "en"))
            }
            if let remark = obj["remark"] as? String, !remark.isEmpty {
                parts.append(remark)
            }
        case "point_record":
            if let delta = obj["delta"] as? Int {
                parts.append(delta > 0 ? "+\(delta)" : "\(delta)")
            }
            if let reason = obj["reason"] as? String, !reason.isEmpty {
                parts.append(reason)
            }
        case "recitation_record":
            if let status = obj["status"] as? String {
                switch status {
                case "passed": parts.append(L10n("recitation.passed"))
                case "needs_retry": parts.append(L10n("recitation.retry"))
                default: parts.append(L10n("recitation.pending"))
                }
            }
            if let remark = obj["remark"] as? String, !remark.isEmpty {
                parts.append(remark)
            }
        default:
            if let title = obj["title"] as? String, !title.isEmpty { parts.append(title) }
            if let reason = obj["reason"] as? String, !reason.isEmpty { parts.append(reason) }
        }
        if let createdAt {
            let timeStr = shortTimeFormatter.string(from: createdAt)
            if !timeStr.isEmpty { parts.append(timeStr) }
        }
        return parts.isEmpty ? fallbackTimeLabel(createdAt) : parts.joined(separator: " · ")
    }

    private static let shortTimeFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "MM-dd HH:mm"
        return f
    }()

    private static func fallbackTimeLabel(_ date: Date?) -> String {
        guard let date else { return L10n("tasks.pending") }
        return shortTimeFormatter.string(from: date)
    }
}

/// Explicit top banner displayed when sync state is `.offline`, `.failed`, or `.conflict`.
struct TCSyncStatusBannerView: View {
    let syncState: TCSyncState
    let pendingCount: Int
    let rejectedCount: Int
    let conflictCount: Int
    let isSyncing: Bool
    let onSyncNow: () -> Void
    let onOpenConflicts: () -> Void

    var body: some View {
        if syncState == .offline || syncState == .failed || syncState == .conflict {
            let isConflict = syncState == .conflict
            let isOffline = syncState == .offline
            let tint: Color = isOffline ? TCAdaptiveColors.amberText : TCAdaptiveColors.crimsonText
            let iconName = isConflict
                ? "exclamationmark.triangle.fill"
                : (isOffline ? "wifi.slash" : "icloud.slash.fill")
            let message: String = {
                if isConflict {
                    let count = max(1, conflictCount)
                    return L10n("sync.banner.conflict", count)
                }
                if isOffline {
                    return pendingCount > 0
                        ? L10n("sync.banner.offline.pending", pendingCount)
                        : L10n("sync.banner.offline")
                }
                let count = max(1, pendingCount + rejectedCount)
                return L10n("sync.banner.failed", count)
            }()

            HStack(spacing: 10) {
                Image(systemName: iconName)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(tint)
                Text(message)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.primary)
                    .lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)

                if isConflict {
                    Button {
                        onOpenConflicts()
                    } label: {
                        Text(L10n("sync.banner.resolve_conflict"))
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(tint.opacity(0.16), in: Capsule())
                            .foregroundStyle(tint)
                    }
                    .buttonStyle(.plain)
                    .frame(minHeight: 36)
                } else if !isOffline {
                    Button {
                        if rejectedCount > 0 && pendingCount == 0 {
                            onOpenConflicts()
                        } else {
                            onSyncNow()
                        }
                    } label: {
                        Text(rejectedCount > 0 && pendingCount == 0 ? L10n("sync.banner.view_details") : L10n("tasks.offline.sync.now"))
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(tint.opacity(0.16), in: Capsule())
                            .foregroundStyle(tint)
                    }
                    .buttonStyle(.plain)
                    .disabled(isSyncing)
                    .frame(minHeight: 36)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .background(tint.opacity(0.10))
            .overlay(Divider(), alignment: .bottom)
        }
    }
}

/// Reusable Error + Retry state card so network failures never masquerade as empty data.
struct TCErrorRetryCardView: View {
    let message: String
    let onRetry: () -> Void

    var body: some View {
        ContentUnavailableView {
            Label(L10n("common.load.failed.title"), systemImage: "wifi.exclamationmark")
        } description: {
            Text(message)
        } actions: {
            Button(L10n("app.retry"), action: onRetry)
                .buttonStyle(.borderedProminent)
        }
    }
}
#endif
