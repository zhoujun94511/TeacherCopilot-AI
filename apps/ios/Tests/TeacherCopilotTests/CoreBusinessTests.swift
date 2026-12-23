import Foundation
import XCTest
@testable import TeacherCopilotCore

final class CoreBusinessTests: XCTestCase {
    func testPointLedgerMatchesBackendDeterministicSum() {
        let stu1 = UUID()
        let stu2 = UUID()
        let ledger = [
            TCPointEntry(studentId: stu1, delta: 5, reason: "课堂积极发言", isVoided: false),
            TCPointEntry(studentId: stu1, delta: 3, reason: "误录冲正", isVoided: true),
            TCPointEntry(studentId: stu1, delta: -1, reason: "未交作业", isVoided: false),
            TCPointEntry(studentId: stu2, delta: 8, reason: "卫生优秀", isVoided: false)
        ]
        XCTAssertEqual(TCCoreBusinessRules.computeTotalPoints(entries: ledger, studentId: stu1), 4)
        XCTAssertEqual(TCCoreBusinessRules.computeTotalPoints(entries: ledger, studentId: stu2), 8)
    }

    func testAttendanceFiveStatusesAndSummary() {
        XCTAssertEqual(TCAttendanceStatus.allCases.count, 5)
        XCTAssertEqual(TCAttendanceStatus.earlyLeave.rawValue, "early_leave")

        let records = [
            TCRollCallRecord(studentId: UUID(), studentName: "林小明", status: .present),
            TCRollCallRecord(studentId: UUID(), studentName: "周小红", status: .leave, leaveRequestId: UUID()),
            TCRollCallRecord(studentId: UUID(), studentName: "张小刚", status: .late)
        ]
        let summary = TCCoreBusinessRules.summarizeRollCall(records)
        XCTAssertEqual(summary[.present], 1)
        XCTAssertEqual(summary[.leave], 1)
        XCTAssertEqual(summary[.late], 1)
        XCTAssertEqual(summary[.earlyLeave], 0)
        XCTAssertEqual(summary[.absent], 0)
        XCTAssertEqual(TCAttendanceStatus.earlyLeave.displayLabel(isEnglish: true), "Early Leave")
        XCTAssertEqual(TCAttendanceStatus.earlyLeave.displayLabel(isEnglish: false), "早退")
    }

    func testNormalizeConfidenceTreatsOneAsOnePercent() {
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(1.0), 0.01, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(100.0), 1.0, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(95.0), 0.95, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(0.85), 0.85, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(0.0), 0.0, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(-5.0), 0.0, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(150.0), 1.0, accuracy: 0.0001)
        XCTAssertEqual(TCGradingHelpers.normalizeConfidence(.nan), 1.0, accuracy: 0.0001)
    }
}
