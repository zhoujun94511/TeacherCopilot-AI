#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

@Model
final class LocalClassEntity {
    @Attribute(.unique) var id: String
    var name: String
    var gradeLevel: String

    init(id: String, name: String, gradeLevel: String) {
        self.id = id
        self.name = name
        self.gradeLevel = gradeLevel
    }
}

@Model
final class LocalStudentEntity {
    @Attribute(.unique) var id: String
    var classId: String
    var studentNo: String
    var name: String
    var status: String = "active"

    init(id: String, classId: String, studentNo: String, name: String, status: String = "active") {
        self.id = id
        self.classId = classId
        self.studentNo = studentNo
        self.name = name
        self.status = status
    }
}

@Model
final class LocalSyncMirrorEntity {
    @Attribute(.unique) var key: String
    var entityType: String
    var entityId: String
    var payloadJSON: String
    var entityVersion: Int
    var updatedAt: Date

    init(
        key: String,
        entityType: String,
        entityId: String,
        payloadJSON: String,
        entityVersion: Int,
        updatedAt: Date = Date()
    ) {
        self.key = key
        self.entityType = entityType
        self.entityId = entityId
        self.payloadJSON = payloadJSON
        self.entityVersion = entityVersion
        self.updatedAt = updatedAt
    }
}

@Model
final class LocalOutboxEntity {
    @Attribute(.unique) var operationId: String
    var entityType: String
    var entityId: String
    var operationType: String
    var payloadJSON: String
    var baseVersion: Int
    var status: String
    var createdAt: Date
    var workspaceId: String = ""
    var retryCount: Int? = nil
    var nextRetryAt: Date? = nil
    var lastErrorMessage: String? = nil

    var effectiveRetryCount: Int { retryCount ?? 0 }

    static let backoffStepsSeconds: [TimeInterval] = [5, 15, 45, 120, 300]

    init(
        operationId: String,
        entityType: String,
        entityId: String,
        operationType: String,
        payloadJSON: String,
        baseVersion: Int = 0,
        status: String = "pending",
        workspaceId: String = "",
        retryCount: Int? = nil,
        nextRetryAt: Date? = nil,
        lastErrorMessage: String? = nil
    ) {
        self.operationId = operationId
        self.entityType = entityType
        self.entityId = entityId
        self.operationType = operationType
        self.payloadJSON = payloadJSON
        self.baseVersion = baseVersion
        self.status = status
        self.createdAt = Date()
        self.workspaceId = workspaceId
        self.retryCount = retryCount
        self.nextRetryAt = nextRetryAt
        self.lastErrorMessage = lastErrorMessage
    }

    func recordFailure(_ errorMessage: String, now: Date = Date()) {
        let nextCount = effectiveRetryCount + 1
        retryCount = nextCount
        let idx = min(max(0, nextCount - 1), Self.backoffStepsSeconds.count - 1)
        nextRetryAt = now.addingTimeInterval(Self.backoffStepsSeconds[idx])
        status = "failed"
        let trimmed = errorMessage.trimmingCharacters(in: .whitespacesAndNewlines)
        lastErrorMessage = trimmed.isEmpty ? nil : trimmed
    }

    func resetBackoffForManualRetry() {
        retryCount = 0
        nextRetryAt = nil
        if status == "failed" {
            status = "pending"
        }
    }

    func isEligibleForRetry(at now: Date = Date()) -> Bool {
        guard let next = nextRetryAt else { return true }
        return next <= now
    }
}

struct IOSWorkspaceOption: Identifiable, Codable, Sendable, Equatable, Hashable {
    let id: String
    let name: String
    let role: String
}

struct LiveSessionInfo: Codable, Sendable {
    let serverURL: String
    let accessToken: String
    let refreshToken: String
    let workspaceId: String
    let displayName: String
    let deviceId: String
    let workspaces: [IOSWorkspaceOption]

    init(
        serverURL: String,
        accessToken: String,
        refreshToken: String,
        workspaceId: String,
        displayName: String,
        deviceId: String,
        workspaces: [IOSWorkspaceOption] = []
    ) {
        self.serverURL = serverURL
        self.accessToken = accessToken
        self.refreshToken = refreshToken
        self.workspaceId = workspaceId
        self.displayName = displayName
        self.deviceId = deviceId
        self.workspaces = workspaces
    }
}

enum AppThemeOption: String, CaseIterable, Identifiable {
    case system
    case light
    case dark

    var id: String { rawValue }
    var label: String { label(isEN: false) }
    func label(isEN: Bool) -> String {
        switch self {
        case .system: return L10n("theme.system")
        case .light: return L10n("theme.light")
        case .dark: return L10n("theme.dark")
        }
    }
    var colorScheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }
}

enum AppSection: String, CaseIterable, Identifiable, Hashable {
    case dashboard
    case classroom
    case aiAssistant
    case tasks
    case profile

    var id: String { rawValue }
    var title: String { title(isEN: false) }
    func title(isEN: Bool) -> String {
        switch self {
        case .dashboard: return L10n("tab.home")
        case .classroom: return L10n("tab.classes")
        case .aiAssistant: return L10n("tab.ai")
        case .tasks: return L10n("tab.tasks")
        case .profile: return L10n("tab.profile")
        }
    }
    var systemImage: String {
        switch self {
        case .dashboard: return "square.grid.2x2.fill"
        case .classroom: return "person.3.fill"
        case .aiAssistant: return "sparkles"
        case .tasks: return "checklist"
        case .profile: return "person.crop.circle.fill"
        }
    }
}

enum AttendanceOption: String, CaseIterable, Identifiable {
    case present
    case late
    case leave
    case earlyLeave = "early_leave"
    case absent

    var id: String { rawValue }
    func shortLabel(isEN: Bool) -> String {
        switch self {
        case .present: return L10n("attendance.short.present")
        case .late: return L10n("attendance.short.late")
        case .leave: return L10n("attendance.short.leave")
        case .earlyLeave: return L10n("attendance.short.early_leave")
        case .absent: return L10n("attendance.short.absent")
        }
    }
    func fullLabel(isEN: Bool) -> String {
        switch self {
        case .present: return L10n("attendance.full.present")
        case .late: return L10n("attendance.full.late")
        case .leave: return L10n("attendance.full.leave")
        case .earlyLeave: return L10n("attendance.full.early_leave")
        case .absent: return L10n("attendance.full.absent")
        }
    }
    var systemImage: String {
        switch self {
        case .present: return "checkmark.circle.fill"
        case .late: return "clock.fill"
        case .leave: return "envelope.open.fill"
        case .earlyLeave: return "figure.walk"
        case .absent: return "xmark.circle.fill"
        }
    }
    var tint: Color {
        switch self {
        case .present: return TCAdaptiveColors.emeraldText
        case .late: return TCAdaptiveColors.amberText
        case .leave: return TCAdaptiveColors.skyText
        case .earlyLeave: return TCAdaptiveColors.purpleText
        case .absent: return TCAdaptiveColors.crimsonText
        }
    }
}

struct TactileScaleButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.96 : 1.0)
            .animation(.spring(response: 0.26, dampingFraction: 0.72), value: configuration.isPressed)
    }
}

struct ChatItem: Identifiable {
    let id = UUID()
    let isUser: Bool
    var text: String
    var isWelcome: Bool = false
    var repetitionHalted: Bool = false
}

struct LeaveRowItem: Identifiable, Sendable {
    let id: String
    let studentId: String
    let studentName: String
    let leaveType: String
    let startAt: String
    let endAt: String
    let reason: String
    let status: String

    init(
        id: String,
        studentId: String = "",
        studentName: String,
        leaveType: String,
        startAt: String = "",
        endAt: String = "",
        reason: String,
        status: String
    ) {
        self.id = id
        self.studentId = studentId
        self.studentName = studentName
        self.leaveType = leaveType
        self.startAt = startAt
        self.endAt = endAt
        self.reason = reason
        self.status = status
    }
}

struct ExamSummaryItem: Identifiable, Sendable {
    let id: String
    let title: String
    let subject: String
    let fullScore: Double
    let passScore: Double

    init(id: String, title: String, subject: String, fullScore: Double = 100, passScore: Double = 60) {
        self.id = id
        self.title = title
        self.subject = subject
        self.fullScore = fullScore
        self.passScore = passScore
    }
}

struct AiGradingTaskRow: Identifiable, Sendable {
    let id: String
    let classId: String?
    let examTitle: String
    let studentId: String?
    let studentName: String
    let status: String
    let triageTier: String
    let hasQualityWarning: Bool
    let totalScore: Double?
    let fullScore: Double?
    let lowConfidenceCount: Int
    let errorMessage: String?

    init(
        id: String,
        classId: String? = nil,
        examTitle: String,
        studentId: String?,
        studentName: String,
        status: String,
        triageTier: String,
        hasQualityWarning: Bool,
        totalScore: Double?,
        fullScore: Double?,
        lowConfidenceCount: Int,
        errorMessage: String?
    ) {
        self.id = id
        self.classId = classId
        self.examTitle = examTitle
        self.studentId = studentId
        self.studentName = studentName
        self.status = status
        self.triageTier = triageTier
        self.hasQualityWarning = hasQualityWarning
        self.totalScore = totalScore
        self.fullScore = fullScore
        self.lowConfidenceCount = lowConfidenceCount
        self.errorMessage = errorMessage
    }

    var isUnassigned: Bool {
        studentId == nil || studentId?.isEmpty == true
    }

    var isGreenReady: Bool {
        (status == "review_required" || status == "pending_review")
            && !isUnassigned
            && triageTier == "green"
    }
}

func formatGradingScore(_ value: Double) -> String {
    if abs(value.rounded() - value) < 0.001 {
        return String(format: "%.0f", value.rounded())
    }
    return String(format: "%.1f", value)
}

func localizedEntityType(_ raw: String) -> String {
    switch raw.lowercased() {
    case "attendance_session": return L10n("feature.attendance.session")
    case "attendance_record": return L10n("feature.attendance.record")
    case "student": return L10n("feature.student")
    case "leave_request": return L10n("feature.leave.request")
    case "point_record": return L10n("feature.points.entry")
    case "recitation_record": return L10n("feature.recitation.record")
    case "homework": return L10n("feature.homework")
    case "ai_task": return L10n("feature.ai.grading.task")
    default: return raw
    }
}

#endif
