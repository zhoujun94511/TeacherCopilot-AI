package com.teachercopilot.sync

import java.util.UUID

enum class OutboxStatus { PENDING, SYNCING, SYNCED, CONFLICT, FAILED }

data class OutboxOperation(
    val operationId: String = UUID.randomUUID().toString(),
    val userId: String,
    val workspaceId: String,
    val classId: String,
    val deviceId: String,
    val entityType: String,
    val entityId: String,
    val operationType: String,
    val baseVersion: Int,
    val payload: Map<String, String>,
    val priority: Int = 10,
    val status: OutboxStatus = OutboxStatus.PENDING,
    val retryCount: Int = 0,
    val nextRetryEpochSec: Long = 0L,
    val lastError: String? = null,
)

data class SyncPushResult(
    val operationId: String,
    val status: String, // applied | duplicate | conflict | rejected
    val entityVersion: Int? = null,
    val conflictId: String? = null,
    val conflictType: String? = null,
    val errorMessage: String? = null,
)

data class LocalConflict(
    val conflictId: String,
    val operationId: String,
    val entityId: String,
    val conflictType: String,
    val localPayload: Map<String, String>,
)

interface SyncTransport {
    fun push(operations: List<OutboxOperation>): List<SyncPushResult>
}

/**
 * Android Sync Engine implementing Sync Protocol v1.0:
 * - Atomic local attendance + outbox write
 * - Crash recovery (SYNCING -> PENDING)
 * - Priority ordering (attendance first)
 * - Idempotent duplicate handling & conflict preservation (never silently overwrites)
 * - Exponential backoff (5, 15, 45, 120, 300s; max 5 retries)
 * - Account switch isolation
 */
class OfflineAttendanceSyncEngine(
    private val currentUserId: String,
    private val currentWorkspaceId: String,
    private val deviceId: String,
    private val transport: SyncTransport,
) {
    private val lock = Any()
    private val localRecords = linkedMapOf<String, RollCallEntry>()
    private val outbox = mutableListOf<OutboxOperation>()
    private val conflicts = mutableListOf<LocalConflict>()
    private val backoffSeconds = listOf(5L, 15L, 45L, 120L, 300L)

    fun recordOfflineAttendance(
        classId: String,
        sessionId: String,
        entry: RollCallEntry,
        baseVersion: Int = 0,
    ): OutboxOperation = synchronized(lock) {
        // Atomic local write + outbox enqueue
        localRecords[entry.studentId] = entry
        val op = OutboxOperation(
            userId = currentUserId,
            workspaceId = currentWorkspaceId,
            classId = classId,
            deviceId = deviceId,
            entityType = "attendance_record",
            entityId = "${sessionId}:${entry.studentId}",
            operationType = if (baseVersion == 0) "create" else "update",
            baseVersion = baseVersion,
            payload = mapOf(
                "session_id" to sessionId,
                "student_id" to entry.studentId,
                "status" to entry.status.wireValue,
                "remark" to (entry.remark ?: ""),
            ),
            priority = 10,
        )
        outbox.add(op)
        op
    }

    fun recoverAfterCrash() {
        synchronized(lock) {
            for (i in outbox.indices) {
                if (outbox[i].status == OutboxStatus.SYNCING) {
                    outbox[i] = outbox[i].copy(status = OutboxStatus.PENDING)
                }
            }
        }
    }

    fun syncPending(nowEpochSec: Long): SyncState {
        val eligible: List<OutboxOperation>
        val eligibleIds: Set<String>
        synchronized(lock) {
            eligible = outbox
                .filter {
                    it.userId == currentUserId &&
                        it.workspaceId == currentWorkspaceId &&
                        it.status == OutboxStatus.PENDING &&
                        it.nextRetryEpochSec <= nowEpochSec
                }
                .sortedBy { it.priority }
                .take(50)

            if (eligible.isEmpty()) return computeUiStateLocked()

            eligibleIds = eligible.map { it.operationId }.toSet()
            for (i in outbox.indices) {
                if (outbox[i].operationId in eligibleIds) {
                    outbox[i] = outbox[i].copy(status = OutboxStatus.SYNCING)
                }
            }
        }

        val results = try {
            transport.push(eligible)
        } catch (ex: Exception) {
            synchronized(lock) {
                for (i in outbox.indices) {
                    val op = outbox[i]
                    if (op.operationId in eligibleIds) {
                        outbox[i] = applyRetryBackoff(op, nowEpochSec, ex.message ?: "network_error")
                    }
                }
                return computeUiStateLocked()
            }
        }

        val byId = results.associateBy { it.operationId }
        synchronized(lock) {
            for (i in outbox.indices) {
                val op = outbox[i]
                if (op.operationId !in eligibleIds) continue
                val res = byId[op.operationId]
                if (res == null) {
                    // Server response omitted this operationId: roll back from SYNCING to retryable backoff
                    outbox[i] = applyRetryBackoff(op, nowEpochSec, "missing_sync_result")
                    continue
                }
                when (res.status) {
                    "applied", "duplicate" -> outbox[i] = op.copy(status = OutboxStatus.SYNCED)
                    "conflict" -> {
                        outbox[i] = op.copy(status = OutboxStatus.CONFLICT, lastError = res.conflictType)
                        conflicts.add(
                            LocalConflict(
                                conflictId = res.conflictId ?: UUID.randomUUID().toString(),
                                operationId = op.operationId,
                                entityId = op.entityId,
                                conflictType = res.conflictType ?: "VERSION_CONFLICT",
                                localPayload = op.payload,
                            )
                        )
                    }
                    else -> outbox[i] = op.copy(status = OutboxStatus.FAILED, lastError = res.errorMessage)
                }
            }
            return computeUiStateLocked()
        }
    }

    private fun applyRetryBackoff(op: OutboxOperation, nowEpochSec: Long, error: String): OutboxOperation {
        val nextRetries = op.retryCount + 1
        val delay = backoffSeconds.getOrElse(nextRetries - 1) { backoffSeconds.last() }
        return op.copy(
            status = if (nextRetries >= 5) OutboxStatus.FAILED else OutboxStatus.PENDING,
            retryCount = nextRetries,
            nextRetryEpochSec = nowEpochSec + delay,
            lastError = error,
        )
    }

    private fun computeUiStateLocked(): SyncState = when {
        conflicts.isNotEmpty() -> SyncState.CONFLICT
        outbox.any { it.status == OutboxStatus.FAILED } -> SyncState.FAILED
        outbox.any { it.status == OutboxStatus.SYNCING } -> SyncState.SYNCING
        outbox.any { it.status == OutboxStatus.PENDING } -> SyncState.PENDING
        else -> SyncState.SYNCED
    }

    fun computeUiState(): SyncState = synchronized(lock) { computeUiStateLocked() }

    fun pendingCount(): Int = synchronized(lock) { outbox.count { it.status == OutboxStatus.PENDING } }
    fun conflictList(): List<LocalConflict> = synchronized(lock) { conflicts.toList() }
    fun localRecord(studentId: String): RollCallEntry? = synchronized(lock) { localRecords[studentId] }
}
