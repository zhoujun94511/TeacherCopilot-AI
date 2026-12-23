import Foundation

public enum TCAttendanceStatus: String, CaseIterable, Codable, Sendable {
    case present
    case absent
    case late
    case leave
    case earlyLeave = "early_leave"

    public var labelZh: String {
        switch self {
        case .present: return "出勤"
        case .absent: return "缺勤"
        case .late: return "迟到"
        case .leave: return "请假"
        case .earlyLeave: return "早退"
        }
    }

    public var labelEn: String {
        switch self {
        case .present: return "Present"
        case .absent: return "Absent"
        case .late: return "Late"
        case .leave: return "Leave"
        case .earlyLeave: return "Early Leave"
        }
    }

    public func displayLabel(isEnglish: Bool = false) -> String {
        isEnglish ? labelEn : labelZh
    }
}

public struct TCRollCallRecord: Codable, Identifiable, Sendable, Equatable {
    public let id: UUID
    public let studentId: UUID
    public let studentName: String
    public var status: TCAttendanceStatus
    public var leaveRequestId: UUID?
    public var remark: String?

    public init(
        id: UUID = UUID(),
        studentId: UUID,
        studentName: String,
        status: TCAttendanceStatus = .present,
        leaveRequestId: UUID? = nil,
        remark: String? = nil
    ) {
        self.id = id
        self.studentId = studentId
        self.studentName = studentName
        self.status = status
        self.leaveRequestId = leaveRequestId
        self.remark = remark
    }
}

public struct TCPointEntry: Codable, Identifiable, Sendable, Equatable {
    public let id: UUID
    public let studentId: UUID
    public let delta: Int
    public let reason: String
    public let isVoided: Bool

    public init(id: UUID = UUID(), studentId: UUID, delta: Int, reason: String, isVoided: Bool = false) {
        self.id = id
        self.studentId = studentId
        self.delta = delta
        self.reason = reason
        self.isVoided = isVoided
    }
}

public enum TCCoreBusinessRules {
    public static func computeTotalPoints(entries: [TCPointEntry], studentId: UUID) -> Int {
        entries.filter { $0.studentId == studentId && !$0.isVoided }.reduce(0) { $0 + $1.delta }
    }

    public static func summarizeRollCall(_ records: [TCRollCallRecord]) -> [TCAttendanceStatus: Int] {
        var counts: [TCAttendanceStatus: Int] = [:]
        for status in TCAttendanceStatus.allCases {
            counts[status] = records.filter { $0.status == status }.count
        }
        return counts
    }
}

public enum TCGradingHelpers {
    /// Normalizes a grading confidence value into `[0.0, 1.0]`.
    /// Values `>= 1.0` are interpreted as percentages (`1 -> 0.01`, `100 -> 1.0`).
    public static func normalizeConfidence(_ rawConf: Double) -> Double {
        guard rawConf.isFinite else { return 1.0 }
        if rawConf >= 1.0 {
            return min(1.0, max(0.0, rawConf / 100.0))
        }
        return min(1.0, max(0.0, rawConf))
    }
}
