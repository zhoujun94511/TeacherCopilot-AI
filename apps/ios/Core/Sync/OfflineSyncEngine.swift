import Foundation
import os

public enum TCOutboxStatus: String, Codable, Sendable {
    case pending
    case syncing
    case synced
    case conflict
    case failed
}

public struct TCOutboxOperation: Codable, Identifiable, Sendable, Equatable {
    public let operationId: UUID
    public let userId: UUID
    public let workspaceId: UUID
    public let classId: UUID
    public let deviceId: UUID
    public let entityType: String
    public let entityId: UUID
    public let operationType: String
    public let baseVersion: Int
    public let payload: [String: String]
    public let priority: Int
    public var status: TCOutboxStatus
    public var retryCount: Int
    public var nextRetryEpochSec: TimeInterval
    public var lastError: String?

    public var id: UUID { operationId }

    public init(
        operationId: UUID = UUID(),
        userId: UUID,
        workspaceId: UUID,
        classId: UUID,
        deviceId: UUID,
        entityType: String,
        entityId: UUID,
        operationType: String,
        baseVersion: Int,
        payload: [String: String],
        priority: Int = 10,
        status: TCOutboxStatus = .pending,
        retryCount: Int = 0,
        nextRetryEpochSec: TimeInterval = 0,
        lastError: String? = nil
    ) {
        self.operationId = operationId
        self.userId = userId
        self.workspaceId = workspaceId
        self.classId = classId
        self.deviceId = deviceId
        self.entityType = entityType
        self.entityId = entityId
        self.operationType = operationType
        self.baseVersion = baseVersion
        self.payload = payload
        self.priority = priority
        self.status = status
        self.retryCount = retryCount
        self.nextRetryEpochSec = nextRetryEpochSec
        self.lastError = lastError
    }
}

public struct TCSyncPushResult: Sendable {
    public let operationId: UUID
    public let status: String // applied | duplicate | conflict | rejected
    public let entityVersion: Int?
    public let conflictId: UUID?
    public let conflictType: String?
    public let errorMessage: String?

    public init(
        operationId: UUID,
        status: String,
        entityVersion: Int? = nil,
        conflictId: UUID? = nil,
        conflictType: String? = nil,
        errorMessage: String? = nil
    ) {
        self.operationId = operationId
        self.status = status
        self.entityVersion = entityVersion
        self.conflictId = conflictId
        self.conflictType = conflictType
        self.errorMessage = errorMessage
    }
}

public struct TCLocalConflict: Identifiable, Sendable, Equatable {
    public let id: UUID
    public let operationId: UUID
    public let entityId: UUID
    public let conflictType: String
    public let localPayload: [String: String]
}

public protocol TCSyncTransport: Sendable {
    func push(operations: [TCOutboxOperation]) throws -> [TCSyncPushResult]
}

/// Independent iOS Sync Engine implementing Sync Protocol v1.0.
public final class TCOfflineSyncEngine: Sendable {
    private struct EngineState: Sendable {
        var localRecords: [UUID: TCRollCallRecord] = [:]
        var outbox: [TCOutboxOperation] = []
        var conflicts: [TCLocalConflict] = []
    }

    private let currentUserId: UUID
    private let currentWorkspaceId: UUID
    private let deviceId: UUID
    private let transport: TCSyncTransport
    private let backoffSeconds: [TimeInterval] = [5, 15, 45, 120, 300]
    private let stateLock = OSAllocatedUnfairLock<EngineState>(initialState: EngineState())

    public init(
        currentUserId: UUID,
        currentWorkspaceId: UUID,
        deviceId: UUID,
        transport: TCSyncTransport
    ) {
        self.currentUserId = currentUserId
        self.currentWorkspaceId = currentWorkspaceId
        self.deviceId = deviceId
        self.transport = transport
    }

    @discardableResult
    public func recordOfflineAttendance(
        classId: UUID,
        sessionId: UUID,
        record: TCRollCallRecord,
        baseVersion: Int = 0
    ) -> TCOutboxOperation {
        let op = TCOutboxOperation(
            userId: currentUserId,
            workspaceId: currentWorkspaceId,
            classId: classId,
            deviceId: deviceId,
            entityType: "attendance_record",
            entityId: record.id,
            operationType: baseVersion == 0 ? "create" : "update",
            baseVersion: baseVersion,
            payload: [
                "session_id": sessionId.uuidString,
                "student_id": record.studentId.uuidString,
                "status": record.status.rawValue,
                "remark": record.remark ?? ""
            ],
            priority: 10
        )
        stateLock.withLock { state in
            state.localRecords[record.studentId] = record
            state.outbox.append(op)
        }
        return op
    }

    public func recoverAfterCrash() {
        stateLock.withLock { state in
            for idx in state.outbox.indices where state.outbox[idx].status == .syncing {
                state.outbox[idx].status = .pending
            }
        }
    }

    public func syncPending(nowEpochSec: TimeInterval) -> TCSyncState {
        let (eligible, eligibleIds, earlyState) = stateLock.withLock { state -> ([TCOutboxOperation], Set<UUID>, TCSyncState?) in
            let batch = Array(
                state.outbox
                    .filter {
                        $0.userId == currentUserId &&
                        $0.workspaceId == currentWorkspaceId &&
                        $0.status == .pending &&
                        $0.nextRetryEpochSec <= nowEpochSec
                    }
                    .sorted { $0.priority < $1.priority }
                    .prefix(50)
            )
            if batch.isEmpty {
                return ([], [], Self.computeUIState(from: state))
            }
            let ids = Set(batch.map(\.operationId))
            for idx in state.outbox.indices where ids.contains(state.outbox[idx].operationId) {
                state.outbox[idx].status = .syncing
            }
            return (batch, ids, nil)
        }
        if let earlyState { return earlyState }

        let results: [TCSyncPushResult]
        do {
            results = try transport.push(operations: eligible)
        } catch {
            return stateLock.withLock { state in
                for idx in state.outbox.indices where eligibleIds.contains(state.outbox[idx].operationId) {
                    let nextRetries = state.outbox[idx].retryCount + 1
                    let delay = backoffSeconds[min(nextRetries - 1, backoffSeconds.count - 1)]
                    state.outbox[idx].retryCount = nextRetries
                    state.outbox[idx].nextRetryEpochSec = nowEpochSec + delay
                    state.outbox[idx].lastError = error.localizedDescription
                    state.outbox[idx].status = nextRetries >= 5 ? .failed : .pending
                }
                return Self.computeUIState(from: state)
            }
        }

        let byId = Dictionary(uniqueKeysWithValues: results.map { ($0.operationId, $0) })
        return stateLock.withLock { state in
            for idx in state.outbox.indices {
                let op = state.outbox[idx]
                guard let res = byId[op.operationId] else { continue }
                switch res.status {
                case "applied", "duplicate":
                    state.outbox[idx].status = .synced
                case "conflict":
                    state.outbox[idx].status = .conflict
                    state.outbox[idx].lastError = res.conflictType
                    state.conflicts.append(
                        TCLocalConflict(
                            id: res.conflictId ?? UUID(),
                            operationId: op.operationId,
                            entityId: op.entityId,
                            conflictType: res.conflictType ?? "VERSION_CONFLICT",
                            localPayload: op.payload
                        )
                    )
                default:
                    state.outbox[idx].status = .failed
                    state.outbox[idx].lastError = res.errorMessage
                }
            }
            return Self.computeUIState(from: state)
        }
    }

    @discardableResult
    public func resolveConflict(conflictId: UUID) -> TCSyncState {
        stateLock.withLock { state in
            guard let idx = state.conflicts.firstIndex(where: { $0.id == conflictId }) else {
                return Self.computeUIState(from: state)
            }
            let resolved = state.conflicts.remove(at: idx)
            state.outbox.removeAll { op in
                op.status == .conflict && (op.operationId == resolved.operationId || op.entityId == resolved.entityId)
            }
            return Self.computeUIState(from: state)
        }
    }

    public func computeUIState() -> TCSyncState {
        stateLock.withLock { Self.computeUIState(from: $0) }
    }

    private static func computeUIState(from state: EngineState) -> TCSyncState {
        if !state.conflicts.isEmpty { return .conflict }
        if state.outbox.contains(where: { $0.status == .failed }) { return .failed }
        if state.outbox.contains(where: { $0.status == .syncing }) { return .syncing }
        if state.outbox.contains(where: { $0.status == .pending }) { return .pending }
        return .synced
    }

    public var pendingCount: Int { stateLock.withLock { $0.outbox.filter { $0.status == .pending }.count } }
    public var conflictOutboxCount: Int { stateLock.withLock { $0.outbox.filter { $0.status == .conflict }.count } }
    public var openConflicts: [TCLocalConflict] { stateLock.withLock { $0.conflicts } }
    public func localRecord(for studentId: UUID) -> TCRollCallRecord? { stateLock.withLock { $0.localRecords[studentId] } }
}
