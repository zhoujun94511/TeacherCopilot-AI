import Foundation
import XCTest
@testable import TeacherCopilotCore

private struct StubTransport: TCSyncTransport {
    let handler: @Sendable ([TCOutboxOperation]) throws -> [TCSyncPushResult]
    func push(operations: [TCOutboxOperation]) throws -> [TCSyncPushResult] {
        try handler(operations)
    }
}

final class OfflineSyncEngineTests: XCTestCase {
    func testOfflineAttendancePushAndSyncToSynced() {
        let transport = StubTransport { ops in
            ops.map { TCSyncPushResult(operationId: $0.operationId, status: "applied", entityVersion: 1) }
        }
        let engine = TCOfflineSyncEngine(
            currentUserId: UUID(),
            currentWorkspaceId: UUID(),
            deviceId: UUID(),
            transport: transport
        )
        let studentId = UUID()
        engine.recordOfflineAttendance(
            classId: UUID(),
            sessionId: UUID(),
            record: TCRollCallRecord(studentId: studentId, studentName: "林小明", status: .late)
        )
        XCTAssertEqual(engine.pendingCount, 1)
        XCTAssertEqual(engine.computeUIState(), .pending)

        let next = engine.syncPending(nowEpochSec: 1000)
        XCTAssertEqual(next, .synced)
        XCTAssertEqual(engine.pendingCount, 0)
        XCTAssertEqual(engine.localRecord(for: studentId)?.status, .late)
    }

    func testVersionConflictPreservesLocalDataAndReportsConflict() {
        let transport = StubTransport { ops in
            ops.map {
                TCSyncPushResult(
                    operationId: $0.operationId,
                    status: "conflict",
                    conflictId: UUID(),
                    conflictType: "VERSION_CONFLICT"
                )
            }
        }
        let engine = TCOfflineSyncEngine(
            currentUserId: UUID(),
            currentWorkspaceId: UUID(),
            deviceId: UUID(),
            transport: transport
        )
        let studentId = UUID()
        engine.recordOfflineAttendance(
            classId: UUID(),
            sessionId: UUID(),
            record: TCRollCallRecord(studentId: studentId, studentName: "周小红", status: .present),
            baseVersion: 1
        )
        let state = engine.syncPending(nowEpochSec: 1000)
        XCTAssertEqual(state, .conflict)
        XCTAssertEqual(engine.openConflicts.count, 1)
        XCTAssertEqual(engine.conflictOutboxCount, 1)
        XCTAssertEqual(engine.localRecord(for: studentId)?.status, .present)

        let conflictId = engine.openConflicts[0].id
        let resolvedState = engine.resolveConflict(conflictId: conflictId)
        XCTAssertEqual(resolvedState, .synced)
        XCTAssertEqual(engine.openConflicts.count, 0)
        XCTAssertEqual(engine.conflictOutboxCount, 0)
    }

    func testExponentialBackoffFailsAfterFiveRetries() {
        enum NetErr: Error { case timeout }
        let transport = StubTransport { _ in throw NetErr.timeout }
        let engine = TCOfflineSyncEngine(
            currentUserId: UUID(),
            currentWorkspaceId: UUID(),
            deviceId: UUID(),
            transport: transport
        )
        engine.recordOfflineAttendance(
            classId: UUID(),
            sessionId: UUID(),
            record: TCRollCallRecord(studentId: UUID(), studentName: "张小刚", status: .absent)
        )
        var now: TimeInterval = 1000
        let delays: [TimeInterval] = [5, 15, 45, 120, 300]
        for i in 0..<4 {
            XCTAssertEqual(engine.syncPending(nowEpochSec: now), .pending)
            now += delays[i]
        }
        XCTAssertEqual(engine.syncPending(nowEpochSec: now), .failed)
    }

    /// IOS-P2-05: Concurrent recordOfflineAttendance, syncPending, and state reads on TCOfflineSyncEngine must be data-race-free.
    func testOfflineSyncEngineConcurrentAccessSafety() async {
        let transport = StubTransport { ops in
            ops.map { TCSyncPushResult(operationId: $0.operationId, status: "applied", entityVersion: 1) }
        }
        let engine = TCOfflineSyncEngine(
            currentUserId: UUID(),
            currentWorkspaceId: UUID(),
            deviceId: UUID(),
            transport: transport
        )
        let classId = UUID()
        let sessionId = UUID()
        await withTaskGroup(of: Void.self) { group in
            for i in 0..<30 {
                group.addTask {
                    let sid = UUID()
                    engine.recordOfflineAttendance(
                        classId: classId,
                        sessionId: sessionId,
                        record: TCRollCallRecord(studentId: sid, studentName: "Stu-\(i)", status: .present)
                    )
                    _ = engine.computeUIState()
                    _ = engine.pendingCount
                    _ = engine.localRecord(for: sid)
                }
            }
            for i in 0..<10 {
                group.addTask {
                    _ = engine.syncPending(nowEpochSec: 2000 + Double(i))
                }
            }
        }
        // Final drain after all concurrent writers complete
        let finalState = engine.syncPending(nowEpochSec: 3000)
        XCTAssertEqual(finalState, .synced)
        XCTAssertEqual(engine.pendingCount, 0)
    }
}
