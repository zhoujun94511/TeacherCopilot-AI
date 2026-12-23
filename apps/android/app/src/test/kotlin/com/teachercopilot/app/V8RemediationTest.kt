package com.teachercopilot.app

import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.SyncState
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.BufferedReader
import java.io.StringReader
import java.time.LocalDate
import java.time.LocalTime
import java.util.concurrent.atomic.AtomicInteger

class V8RemediationTest {

    @Test
    fun getAesResponseEncryptionHeadersAndQrLoginPathPolicy() {
        assertTrue(AesTransportCrypto.DEFAULT_ENCRYPTED_PATHS.contains("/api/v1/auth/qr-login/*"))
        val baseUrl = "http://10.0.2.2:8000/api/v1"
        AesTransportCrypto.clearAll()
        val session = AesTransportCrypto.AesSession(
            keyId = "k_get_enc_001",
            aesKey = ByteArray(32) { 11 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
            whitelistPaths = AesTransportCrypto.DEFAULT_WHITELIST_PATHS,
            encryptedPaths = AesTransportCrypto.DEFAULT_ENCRYPTED_PATHS,
        )
        AesTransportCrypto.putSessionForTest(baseUrl, session)

        assertTrue(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/students/s1/guardians", "GET", session))
        assertTrue(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/ai/providers", "GET", session))
        assertTrue(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/auth/qr-login/t1", "GET", session))
        assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/health", "GET", session))
        assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/security/handshake", "GET", session))
        assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/students/s1/guardians", "POST", session))
        assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/students/s1/guardians", "GET", session.copy(enabled = false)))

        val preparedGet = AesTransportCrypto.prepareRequest(baseUrl, "/api/v1/students/s1/guardians", "GET", null)
        assertNull(preparedGet.body)
        assertFalse(preparedGet.encrypted)
        assertEquals("k_get_enc_001", preparedGet.headers[AesTransportCrypto.HEADER_KEY_ID])
        assertEquals(AesTransportCrypto.PROTOCOL_VERSION, preparedGet.headers[AesTransportCrypto.HEADER_ACCEPT_ENCRYPTED])
        assertEquals("k_get_enc_001", preparedGet.session?.keyId)

        val whitelistedGet = AesTransportCrypto.prepareRequest(baseUrl, "/api/v1/health", "GET", null)
        assertTrue(whitelistedGet.headers.isEmpty())
        AesTransportCrypto.clearAll()
    }

    @Test
    fun gradingConfidenceNormalizationMapsOnePercentToZeroPointZeroOne() {
        assertEquals(0.01, normalizeGradingConfidence(1.0), 1e-6)
        assertEquals(0.95, normalizeGradingConfidence(95.0), 1e-6)
        assertEquals(1.0, normalizeGradingConfidence(100.0), 1e-6)
        assertEquals(1.0, normalizeGradingConfidence(120.0), 1e-6)
        assertEquals(0.85, normalizeGradingConfidence(0.85), 1e-6)
        assertEquals(0.0, normalizeGradingConfidence(0.0), 1e-6)
        assertEquals(0.0, normalizeGradingConfidence(-5.0), 1e-6)
    }

    @Test
    fun purgeResolvedConflictOutboxRowsFiltersOnlyResolvedConflicts() {
        val (whereAll, argsAll) = buildPurgeConflictOutboxWhereClause(null)
        assertEquals("status = 'conflict'", whereAll)
        assertNull(argsAll)

        val (whereEmpty, argsEmpty) = buildPurgeConflictOutboxWhereClause(emptySet())
        assertEquals("status = 'conflict'", whereEmpty)
        assertNull(argsEmpty)

        val (whereKeep, argsKeep) = buildPurgeConflictOutboxWhereClause(setOf("ent-2", "ent-3"))
        assertEquals("status = 'conflict' AND entity_id NOT IN (?,?)", whereKeep)
        assertArrayEquals(arrayOf("ent-2", "ent-3"), argsKeep)

        val sampleRows = listOf(
            PersistedOutboxOp("op-1", "attendance_record", "ent-1", "update", "{}", 1, "conflict"),
            PersistedOutboxOp("op-2", "attendance_record", "ent-2", "update", "{}", 1, "conflict"),
            PersistedOutboxOp("op-3", "point_record", "ent-1", "create", "{}", 0, "pending"),
            PersistedOutboxOp("op-4", "point_record", "ent-4", "create", "{}", 0, "rejected"),
        )
        assertEquals(listOf("op-1"), selectConflictOutboxOperationIdsToPurge(sampleRows, setOf("ent-2")))
        assertEquals(listOf("op-1", "op-2"), selectConflictOutboxOperationIdsToPurge(sampleRows, emptySet()))
    }

    @Test
    fun sseEventDoneRepetitionHaltedTriggersCallbackWithoutEmittingJsonChunk() {
        val sseHalted = """
            event: delta
            data: Hello world

            event: done
            data: {"conversation_id":"c1","message_id":"m1","repetition_halted":true}

        """.trimIndent()
        val chunks = mutableListOf<String>()
        val haltedCount = AtomicInteger(0)
        consumeSseStream(
            reader = BufferedReader(StringReader(sseHalted)),
            onRepetitionHalted = { haltedCount.incrementAndGet() },
            onChunk = { chunks.add(it) },
        )
        assertEquals(listOf("Hello world"), chunks)
        assertEquals(1, haltedCount.get())

        val sseNormal = """
            event: done
            data: {"conversation_id":"c1","message_id":"m2","repetition_halted":false}

        """.trimIndent()
        val normalHaltedCount = AtomicInteger(0)
        val normalChunks = mutableListOf<String>()
        consumeSseStream(
            reader = BufferedReader(StringReader(sseNormal)),
            onRepetitionHalted = { normalHaltedCount.incrementAndGet() },
            onChunk = { normalChunks.add(it) },
        )
        assertTrue(normalChunks.isEmpty())
        assertEquals(0, normalHaltedCount.get())
    }

    @Test
    fun approvedLeaveDateCoverageAndTwelvePeriodScheduleReminders() {
        val today = LocalDate.of(2026, 4, 15)
        val activeApproved = LeaveSummary("l1", "Alice", "sick", "fever", "approved", "s1", "2026-04-14T08:00:00Z", "2026-04-16T18:00:00Z")
        val pendingLeave = activeApproved.copy(status = "pending")
        val expiredLeave = activeApproved.copy(startAt = "2026-04-10T08:00:00Z", endAt = "2026-04-12T18:00:00Z")
        assertTrue(isLeaveCoveringDate(activeApproved, today))
        assertFalse(isLeaveCoveringDate(pendingLeave, today))
        assertFalse(isLeaveCoveringDate(expiredLeave, today))

        val expectedReminders = mapOf(
            1 to LocalTime.of(7, 50),
            2 to LocalTime.of(8, 45),
            3 to LocalTime.of(9, 50),
            4 to LocalTime.of(10, 45),
            5 to LocalTime.of(13, 50),
            6 to LocalTime.of(14, 45),
            7 to LocalTime.of(15, 50),
            8 to LocalTime.of(16, 45),
            9 to LocalTime.of(18, 20),
            10 to LocalTime.of(19, 15),
            11 to LocalTime.of(20, 10),
            12 to LocalTime.of(21, 5),
        )
        expectedReminders.forEach { (period, expectedTime) ->
            assertEquals("Period $period reminder mismatch", expectedTime, ClassReminderScheduler.reminderTimeForPeriod(period))
        }
    }

    @Test
    fun runSyncStatePreservesOfflineAndLocalConflictsWhenServerUnreachable() {
        assertEquals(
            SyncState.OFFLINE,
            resolveRunSyncState(
                pullFailed = true,
                openConflicts = null,
                pushConflictCount = 0,
                localConflictCount = 0,
                hasRejected = false,
                hasPending = false,
            ),
        )
        assertEquals(
            SyncState.CONFLICT,
            resolveRunSyncState(
                pullFailed = true,
                openConflicts = null,
                pushConflictCount = 0,
                localConflictCount = 2,
                hasRejected = false,
                hasPending = false,
            ),
        )
        assertEquals(
            SyncState.CONFLICT,
            resolveRunSyncState(
                pullFailed = false,
                openConflicts = null,
                pushConflictCount = 0,
                localConflictCount = 1,
                hasRejected = false,
                hasPending = false,
            ),
        )
        assertEquals(
            SyncState.SYNCED,
            resolveRunSyncState(
                pullFailed = false,
                openConflicts = 0,
                pushConflictCount = 0,
                localConflictCount = 0,
                hasRejected = false,
                hasPending = false,
            ),
        )
    }

    @Test
    fun evaluationTermsAppendCustomServerLabelsAndRollCallOverridesApprovedLeave() {
        val canonical = listOf("2026-fall" to "2026 Fall", "2026-spring" to "2026 Spring")
        val records = listOf(
            EvaluationRecordDto("e1", "s1", "Alice", "001", "2026-spring", emptyMap(), 90.0, "A", "", "published"),
            EvaluationRecordDto("e2", "s2", "Bob", "002", "2025-2026-S1", emptyMap(), 85.0, "B", "", "draft"),
            EvaluationRecordDto("e3", "s3", "Cara", "003", "2025-2026-S1", emptyMap(), 88.0, "A", "", "published"),
            EvaluationRecordDto("e4", "s4", "Dan", "004", "", emptyMap(), 80.0, "B", "", "draft"),
        )
        val merged = mergeEvaluationTermOptions(canonical, records)
        assertEquals(
            listOf("2025-2026-S1" to "2025-2026-S1", "2026-fall" to "2026 Fall", "2026-spring" to "2026 Spring"),
            merged,
        )
        assertEquals("2026-spring", resolvePreferredEvaluationTerm("2026-fall", records))
        assertEquals("2026-spring", resolvePreferredEvaluationTerm("2026-spring", records))
        assertEquals("2026-fall", resolvePreferredEvaluationTerm("2026-fall", emptyList()))

        val approvedToday = setOf("stu-1", "stu-2")
        assertTrue(shouldOverrideApprovedLeave(AttendanceStatus.PRESENT, "stu-1", approvedToday))
        assertFalse(shouldOverrideApprovedLeave(AttendanceStatus.LEAVE, "stu-1", approvedToday))
        assertFalse(shouldOverrideApprovedLeave(AttendanceStatus.PRESENT, "stu-3", approvedToday))
    }
}
