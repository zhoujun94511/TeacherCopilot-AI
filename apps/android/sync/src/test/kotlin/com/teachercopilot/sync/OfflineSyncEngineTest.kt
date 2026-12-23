package com.teachercopilot.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test

class OfflineSyncEngineTest {
    @Test
    fun offlineAttendancePushAndDuplicateIdempotency() {
        var calls = 0
        val transport = object : SyncTransport {
            override fun push(operations: List<OutboxOperation>): List<SyncPushResult> {
                calls++
                return operations.map {
                    SyncPushResult(it.operationId, status = if (calls == 1) "applied" else "duplicate", entityVersion = 1)
                }
            }
        }
        val engine = OfflineAttendanceSyncEngine("u1", "ws1", "dev-android", transport)
        engine.recordOfflineAttendance("cls1", "sess1", RollCallEntry("stu1", "林小明", AttendanceStatus.LATE))
        assertEquals(1, engine.pendingCount())
        assertEquals(SyncState.PENDING, engine.computeUiState())
        assertNotNull(engine.localRecord("stu1"))

        val state = engine.syncPending(nowEpochSec = 1000L)
        assertEquals(SyncState.SYNCED, state)
        assertEquals(0, engine.pendingCount())
    }

    @Test
    fun conflictIsPreservedNeverSilentlyOverwritten() {
        val transport = object : SyncTransport {
            override fun push(operations: List<OutboxOperation>): List<SyncPushResult> =
                operations.map {
                    SyncPushResult(
                        operationId = it.operationId,
                        status = "conflict",
                        conflictId = "conf-1",
                        conflictType = "VERSION_CONFLICT",
                    )
                }
        }
        val engine = OfflineAttendanceSyncEngine("u1", "ws1", "dev-android", transport)
        engine.recordOfflineAttendance(
            "cls1",
            "sess1",
            RollCallEntry("stu1", "林小明", AttendanceStatus.PRESENT),
            baseVersion = 1,
        )
        val state = engine.syncPending(nowEpochSec = 1000L)
        assertEquals(SyncState.CONFLICT, state)
        assertEquals(1, engine.conflictList().size)
        assertEquals(AttendanceStatus.PRESENT, engine.localRecord("stu1")?.status)
    }

    @Test
    fun networkFailureTriggersExponentialBackoffAndFailsAfterFiveRetries() {
        val transport = object : SyncTransport {
            override fun push(operations: List<OutboxOperation>): List<SyncPushResult> {
                throw RuntimeException("timeout")
            }
        }
        val engine = OfflineAttendanceSyncEngine("u1", "ws1", "dev-android", transport)
        engine.recordOfflineAttendance("cls1", "sess1", RollCallEntry("stu1", "林小明", AttendanceStatus.ABSENT))

        var now = 1000L
        val delays = listOf(5L, 15L, 45L, 120L, 300L)
        for (i in 0 until 4) {
            assertEquals(SyncState.PENDING, engine.syncPending(now))
            now += delays[i]
        }
        assertEquals(SyncState.FAILED, engine.syncPending(now))
    }

    @Test
    fun missingResponseOperationIdRollsBackFromSyncingToPendingWithBackoff() {
        var pushCalls = 0
        val transport = object : SyncTransport {
            override fun push(operations: List<OutboxOperation>): List<SyncPushResult> {
                pushCalls++
                return if (pushCalls == 1) {
                    // Simulate server omitting second operationId from results
                    listOf(SyncPushResult(operations.first().operationId, status = "applied", entityVersion = 1))
                } else {
                    operations.map { SyncPushResult(it.operationId, status = "applied", entityVersion = 1) }
                }
            }
        }
        val engine = OfflineAttendanceSyncEngine("u1", "ws1", "dev-android", transport)
        engine.recordOfflineAttendance("cls1", "sess1", RollCallEntry("stu1", "张三", AttendanceStatus.PRESENT))
        engine.recordOfflineAttendance("cls1", "sess1", RollCallEntry("stu2", "李四", AttendanceStatus.LATE))

        // First push applies stu1 and omits stu2; stu2 must roll back from SYNCING to PENDING (never stuck in SYNCING)
        val afterFirst = engine.syncPending(nowEpochSec = 1000L)
        assertEquals(SyncState.PENDING, afterFirst)
        assertEquals(1, engine.pendingCount())
        assertEquals(1, pushCalls)

        // Immediately retrying before 5s backoff expires must NOT call transport
        assertEquals(SyncState.PENDING, engine.syncPending(nowEpochSec = 1003L))
        assertEquals(1, pushCalls)

        // After 5s backoff window passes, stu2 retries and syncs cleanly
        assertEquals(SyncState.SYNCED, engine.syncPending(nowEpochSec = 1005L))
        assertEquals(0, engine.pendingCount())
        assertEquals(2, pushCalls)
    }
}
