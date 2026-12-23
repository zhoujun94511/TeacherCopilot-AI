package com.teachercopilot.app

import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.RollCallEntry
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

class V9RemediationTest {

    private fun makeSession(
        access: String = "acc-1",
        refresh: String = "ref-1",
        workspaceId: String = "ws-A",
        workspaces: List<WorkspaceOption> = listOf(
            WorkspaceOption("ws-A", "Campus A", "teacher"),
            WorkspaceOption("ws-B", "Campus B", "teacher"),
        ),
    ): AuthSession = AuthSession(
        serverUrl = "http://localhost:8000/api/v1",
        accessToken = access,
        refreshToken = refresh,
        workspaceId = workspaceId,
        displayName = "Teacher",
        deviceId = "dev-1",
        workspaces = workspaces,
    )

    @Test
    fun forcedWorkspaceFallbackDuringRefreshClearsWorkspaceStateAndAbortsOldRequest() = runBlocking {
        withTimeout(3_000L) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val currentSession = AtomicReference<AuthSession?>(makeSession(workspaceId = "ws-A"))
            val fallbackCleanupCalls = AtomicInteger(0)
            val fallbackTargetWs = AtomicReference<String?>(null)
            val cancelAuthScopeCalls = AtomicInteger(0)
            val resetAuthScopeCalls = AtomicInteger(0)
            val blockCalls = AtomicInteger(0)

            val coordinator = SessionAuthCoordinator(
                rootScope = rootScope,
                ioDispatcher = Dispatchers.Default,
                outboxMutex = outboxMutex,
                authMutex = authMutex,
                getSession = { currentSession.get() },
                setSession = { currentSession.set(it) },
                readPersistedTokens = {
                    val s = currentSession.get()
                    (s?.accessToken.orEmpty()) to (s?.refreshToken.orEmpty())
                },
                refreshRemoteSession = { s ->
                    // Server revoked ws-A membership and fell back to ws-B
                    s.copy(accessToken = "acc-2", refreshToken = "ref-2", workspaceId = "ws-B")
                },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = { cancelAuthScopeCalls.incrementAndGet() },
                onResetAuthScopeForLogin = { resetAuthScopeCalls.incrementAndGet() },
                onPerformCleanup = { _, _ -> },
                onWorkspaceFallbackCleanup = { newWs ->
                    fallbackCleanupCalls.incrementAndGet()
                    fallbackTargetWs.set(newWs)
                },
            )

            val epochBefore = coordinator.currentEpoch
            try {
                coordinator.withAutoRefresh {
                    blockCalls.incrementAndGet()
                    throw HttpStatusException(401, "Expired")
                }
                fail("Expected CancellationException so old workspace request never retries against new workspace")
            } catch (_: CancellationException) {
                // Expected
            }

            assertEquals("Old workspace block must NOT retry after fallback", 1, blockCalls.get())
            assertEquals(1, fallbackCleanupCalls.get())
            assertEquals("ws-B", fallbackTargetWs.get())
            assertEquals(1, cancelAuthScopeCalls.get())
            assertEquals(1, resetAuthScopeCalls.get())
            assertTrue(coordinator.currentEpoch > epochBefore)
            assertEquals("ws-B", currentSession.get()?.workspaceId)
            assertEquals("acc-2", currentSession.get()?.accessToken)

            // Verify external background fallback also clears workspace state and bumps epoch
            val externalCleared = AtomicInteger(0)
            val epochBeforeExternal = coordinator.currentEpoch
            val applied = coordinator.applyExternalWorkspaceFallback(
                nextSession = makeSession(access = "acc-3", refresh = "ref-3", workspaceId = "ws-C"),
                onClearWorkspaceCache = { externalCleared.incrementAndGet() },
            )
            assertTrue(applied)
            assertEquals(1, externalCleared.get())
            assertTrue(coordinator.currentEpoch > epochBeforeExternal)
            assertEquals("ws-C", currentSession.get()?.workspaceId)
            rootScope.cancel()
        }
    }

    @Test
    fun passwordChangeSerializedUnderAuthMutexPreventsConcurrent401FromSigningOut() = runBlocking {
        withTimeout(3_000L) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val currentSession = AtomicReference<AuthSession?>(makeSession(access = "acc-old", refresh = "ref-old"))
            val cleanupCalls = AtomicInteger(0)
            val refreshCalls = AtomicInteger(0)
            val pwdEntered = CompletableDeferred<Unit>()
            val releasePwd = CompletableDeferred<Unit>()

            val coordinator = SessionAuthCoordinator(
                rootScope = rootScope,
                ioDispatcher = Dispatchers.Default,
                outboxMutex = outboxMutex,
                authMutex = authMutex,
                getSession = { currentSession.get() },
                setSession = { currentSession.set(it) },
                readPersistedTokens = {
                    val s = currentSession.get()
                    (s?.accessToken.orEmpty()) to (s?.refreshToken.orEmpty())
                },
                refreshRemoteSession = {
                    refreshCalls.incrementAndGet()
                    throw HttpStatusException(401, "Old refresh token revoked by password change")
                },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> cleanupCalls.incrementAndGet() },
            )

            val pwdJob = launch(Dispatchers.Default) {
                coordinator.updateSessionAfterPasswordChange { s ->
                    pwdEntered.complete(Unit)
                    releasePwd.await()
                    s.copy(accessToken = "acc-new", refreshToken = "ref-new", workspaces = emptyList())
                }
            }
            pwdEntered.await()

            val stale401Job = launch(Dispatchers.Default) {
                try {
                    coordinator.withAutoRefresh {
                        throw HttpStatusException(401, "Stale request 401")
                    }
                    fail("Expected CancellationException from stale epoch")
                } catch (_: CancellationException) {
                    // Expected
                }
            }
            delay(30)
            releasePwd.complete(Unit)
            pwdJob.join()
            stale401Job.join()

            assertEquals("Stale 401 must not call refresh with revoked token", 0, refreshCalls.get())
            assertEquals("Password change session must not be wiped", 0, cleanupCalls.get())
            assertNotNull(currentSession.get())
            assertEquals("acc-new", currentSession.get()?.accessToken)
            assertEquals("ref-new", currentSession.get()?.refreshToken)
            assertEquals(2, currentSession.get()?.workspaces?.size)
            rootScope.cancel()
        }
    }

    @Test
    fun logoutClearsLocalSessionImmediatelyWithoutWaitingForHungRemoteRevoke() = runBlocking {
        withTimeout(2_000L) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val currentSession = AtomicReference<AuthSession?>(makeSession())
            val remoteRevokeStarted = CompletableDeferred<Unit>()
            val localCleanupCalls = AtomicInteger(0)

            val coordinator = SessionAuthCoordinator(
                rootScope = rootScope,
                ioDispatcher = Dispatchers.Default,
                outboxMutex = outboxMutex,
                authMutex = authMutex,
                getSession = { currentSession.get() },
                setSession = { currentSession.set(it) },
                readPersistedTokens = { "acc-1" to "ref-1" },
                refreshRemoteSession = { it },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> localCleanupCalls.incrementAndGet() },
                onRevokeRemoteSession = {
                    remoteRevokeStarted.complete(Unit)
                    delay(10_000L) // Simulate hung network
                },
            )

            val startMs = System.currentTimeMillis()
            coordinator.clearSessionInternal(revokeRemote = true)
            val elapsedMs = System.currentTimeMillis() - startMs

            assertNull("Local session must be cleared immediately", currentSession.get())
            assertEquals(1, localCleanupCalls.get())
            assertTrue("Logout should not block on hung remote call (elapsed=${elapsedMs}ms)", elapsedMs < 1_000L)
            remoteRevokeStarted.await()
            rootScope.cancel()
        }
    }

    @Test
    fun deterministicRollCallSessionIdDeduplicatesRepeatedSubmitsAndMatchesExistingSession() {
        val id1 = deterministicRollCallSessionId("ws-1", "cls-1", "2026-04-20", "Period 1")
        val id2 = deterministicRollCallSessionId("ws-1", "cls-1", "2026-04-20", "  Period 1  ")
        val idDifferentPeriod = deterministicRollCallSessionId("ws-1", "cls-1", "2026-04-20", "Period 2")
        val idDifferentDate = deterministicRollCallSessionId("ws-1", "cls-1", "2026-04-21", "Period 1")
        val idDifferentClass = deterministicRollCallSessionId("ws-1", "cls-2", "2026-04-20", "Period 1")
        val idDifferentWs = deterministicRollCallSessionId("ws-2", "cls-1", "2026-04-20", "Period 1")

        assertEquals(id1, id2)
        assertNotEquals(id1, idDifferentPeriod)
        assertNotEquals(id1, idDifferentDate)
        assertNotEquals(id1, idDifferentClass)
        assertNotEquals(id1, idDifferentWs)

        val rec1 = deterministicRollCallRecordEntityId(id1, "stu-1")
        val rec1Again = deterministicRollCallRecordEntityId(id2, "stu-1")
        val rec2 = deterministicRollCallRecordEntityId(id1, "stu-2")
        assertEquals(rec1, rec1Again)
        assertNotEquals(rec1, rec2)

        val sessions = listOf(
            AttendanceSessionSummaryDto("s-1", "cls-1", "2026-04-19", "Period 1", "submitted"),
            AttendanceSessionSummaryDto("s-2", "cls-1", "2026-04-20T00:00:00Z", "Period 1", "submitted"),
            AttendanceSessionSummaryDto("s-3", "cls-1", "2026-04-20", "Period 2", "locked"),
        )
        assertEquals("s-2", findMatchingAttendanceSession(sessions, "2026-04-20", "Period 1")?.id)
        assertEquals("s-3", findMatchingAttendanceSession(sessions, "2026-04-20", "Period 2")?.id)
        assertNull(findMatchingAttendanceSession(sessions, "2026-04-20", "Period 3"))

        val lateFields = buildRollCallRecordFields(
            sessionId = id1,
            classId = "cls-1",
            entry = RollCallEntry("stu-1", "Alice", AttendanceStatus.LATE, remark = "Bus delayed"),
            approvedLeaveStudentIds = setOf("stu-2"),
        )
        assertEquals(id1, lateFields["session_id"])
        assertEquals("late", lateFields["status"])
        assertEquals("Bus delayed", lateFields["remark"])
        assertNull(lateFields["override_leave"])

        val overrideFields = buildRollCallRecordFields(
            sessionId = id1,
            classId = "cls-1",
            entry = RollCallEntry("stu-2", "Bob", AttendanceStatus.PRESENT),
            approvedLeaveStudentIds = setOf("stu-2"),
        )
        assertEquals(id1, overrideFields["session_id"])
        assertEquals("present", overrideFields["status"])
        assertEquals(true, overrideFields["override_leave"])
        assertNull(overrideFields["remark"])
    }

    @Test
    fun qrFailedTicketCooldownBlocksOnlySameTicketUntilWindowExpires() {
        val cooldown = QrFailedTicketCooldown(cooldownMs = 3_500L)
        assertFalse(cooldown.isCoolingDown("ticket-A", nowMs = 1_000L))

        cooldown.recordFailure("ticket-A", nowMs = 1_000L)
        assertTrue(cooldown.isCoolingDown("ticket-A", nowMs = 1_500L))
        assertTrue(cooldown.isCoolingDown("ticket-A", nowMs = 4_499L))
        assertFalse("Different ticket must scan immediately", cooldown.isCoolingDown("ticket-B", nowMs = 1_500L))
        assertFalse("Same ticket allowed after cooldown expires", cooldown.isCoolingDown("ticket-A", nowMs = 4_500L))

        cooldown.recordFailure("ticket-B", nowMs = 5_000L)
        assertTrue(cooldown.isCoolingDown("ticket-B", nowMs = 6_000L))
        cooldown.clear()
        assertFalse(cooldown.isCoolingDown("ticket-B", nowMs = 6_000L))
    }

    private class MapJsonObject(private val values: Map<String, Any?>) : JSONObject() {
        override fun has(name: String?): Boolean = name != null && values.containsKey(name)
        override fun isNull(name: String?): Boolean = name == null || !values.containsKey(name) || values[name] == null
        override fun optString(name: String?, fallback: String): String =
            (values[name] as? String) ?: fallback
    }

    @Test
    fun resolveAiGradingTaskTitleHandlesHomeworkAndExamFallbacks() {
        val hwObj = MapJsonObject(
            mapOf(
                "source_type" to "homework",
                "homework_title" to "Unit 3 Algebra Homework",
                "exam_title" to "",
            ),
        )
        assertEquals("Unit 3 Algebra Homework", resolveAiGradingTaskTitle(hwObj, defaultTitle = "Exam Grading"))

        val hwFallbackObj = MapJsonObject(
            mapOf(
                "source_type" to "exam",
                "exam_title" to "",
                "homework_title" to "Weekly Practice Sheet",
            ),
        )
        assertEquals("Weekly Practice Sheet", resolveAiGradingTaskTitle(hwFallbackObj, defaultTitle = "Exam Grading"))

        val examObj = MapJsonObject(
            mapOf(
                "source_type" to "exam",
                "exam_title" to "Midterm Math",
                "homework_title" to "Ignored HW",
            ),
        )
        assertEquals("Midterm Math", resolveAiGradingTaskTitle(examObj, defaultTitle = "Exam Grading"))

        val emptyObj = MapJsonObject(emptyMap())
        assertEquals("Existing Title", resolveAiGradingTaskTitle(emptyObj, existingTitle = "Existing Title", defaultTitle = "Exam Grading"))
        assertEquals("Exam Grading", resolveAiGradingTaskTitle(emptyObj, existingTitle = null, defaultTitle = "Exam Grading"))
    }

    @Test
    fun deleteRequestsAttachAesResponseEncryptionHeadersWhenPathEncrypted() {
        val baseUrl = "http://10.0.2.2:8000/api/v1"
        AesTransportCrypto.clearAll()
        val session = AesTransportCrypto.AesSession(
            keyId = "k_del_enc_001",
            aesKey = ByteArray(32) { 21 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
            enforceRequired = true,
            whitelistPaths = AesTransportCrypto.DEFAULT_WHITELIST_PATHS,
            encryptedPaths = AesTransportCrypto.DEFAULT_ENCRYPTED_PATHS,
        )
        AesTransportCrypto.putSessionForTest(baseUrl, session)

        try {
            assertTrue(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/guardians/g-1", "DELETE", session))
            assertTrue(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/auth/devices/d-1", "DELETE", session))
            assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/health", "DELETE", session))
            assertFalse(AesTransportCrypto.shouldRequestEncryptedResponse("/api/v1/guardians/g-1", "DELETE", session.copy(enabled = false)))

            val preparedDelete = AesTransportCrypto.prepareRequest(baseUrl, "/api/v1/guardians/g-1", "DELETE", null)
            assertNull(preparedDelete.body)
            assertFalse(preparedDelete.encrypted)
            assertEquals("k_del_enc_001", preparedDelete.headers[AesTransportCrypto.HEADER_KEY_ID])
            assertEquals(AesTransportCrypto.PROTOCOL_VERSION, preparedDelete.headers[AesTransportCrypto.HEADER_ACCEPT_ENCRYPTED])
            assertEquals("k_del_enc_001", preparedDelete.session?.keyId)

            val whitelistedDelete = AesTransportCrypto.prepareRequest(baseUrl, "/api/v1/health", "DELETE", null)
            assertTrue(whitelistedDelete.headers.isEmpty())
        } finally {
            AesTransportCrypto.clearAll()
        }
    }

    @Test
    fun recitationOutboxCoalescingPreservesEarliestBaseVersionAndScopesByTuple() {
        val existingRows = listOf(
            PersistedOutboxOp(
                operationId = "op-r1",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"workspace_id":"ws-1","class_id":"cls-1","task_id":"task-1","student_id":"stu-1","status":"passed"}""",
                baseVersion = 2,
                status = "pending",
            ),
            PersistedOutboxOp(
                operationId = "op-r-other-stu",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"workspace_id":"ws-1","class_id":"cls-1","task_id":"task-1","student_id":"stu-2","status":"passed"}""",
                baseVersion = 1,
                status = "pending",
            ),
            PersistedOutboxOp(
                operationId = "op-r-other-ws",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"workspace_id":"ws-2","class_id":"cls-1","task_id":"task-1","student_id":"stu-1","status":"passed"}""",
                baseVersion = 5,
                status = "pending",
            ),
            PersistedOutboxOp(
                operationId = "op-r-conflict",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"workspace_id":"ws-1","class_id":"cls-1","task_id":"task-1","student_id":"stu-1","status":"needs_retry"}""",
                baseVersion = 0,
                status = "conflict",
            ),
        )

        val remarkEditOp = PersistedOutboxOp(
            operationId = "op-r2",
            entityType = "recitation_record",
            entityId = "task-1",
            operationType = "update",
            payloadJson = """{"workspace_id":"ws-1","class_id":"cls-1","task_id":"task-1","student_id":"stu-1","status":"needs_retry","remark":"Good effort"}""",
            baseVersion = 3, // Even if caller passed a newer version, earliest pending baseVersion (2) must win
            status = "pending",
        )
        val plan = coalescePendingRecitationOutbox(
            existingRows = existingRows,
            workspaceId = "ws-1",
            taskId = "task-1",
            studentId = "stu-1",
            newOp = remarkEditOp,
        )
        assertEquals(listOf("op-r1"), plan.deleteOperationIds)
        assertEquals("op-r2", plan.coalescedOp.operationId)
        assertEquals(2, plan.coalescedOp.baseVersion)
    }

    @Test
    fun partialPutSubmitFallbackAndHydratedBaseVersionsInRollCallOutboxOps() {
        val entries = listOf(
            RollCallEntry("stu-1", "Alice", AttendanceStatus.LATE, remark = "Traffic"),
            RollCallEntry("stu-2", "Bob", AttendanceStatus.PRESENT),
        )
        // Case 1: PUT succeeded, submit failed transiently -> enqueue ONLY attendance_session submit with real baseVersion
        val submitOnlyOps = buildRollCallOutboxOps(
            sessionId = "sess-existing",
            classId = "cls-1",
            sessionDate = "2026-04-20",
            periodLabel = "Period 1",
            entries = entries,
            approvedLeaveStudentIds = setOf("stu-2"),
            sessionBaseVersion = 4,
            recordBaseVersions = mapOf("stu-1" to 3, "stu-2" to 2),
            recordIds = mapOf("stu-1" to "rec-srv-1"),
            includeRecords = false,
        )
        assertEquals(1, submitOnlyOps.size)
        assertEquals("attendance_session", submitOnlyOps[0].entityType)
        assertEquals("submit", submitOnlyOps[0].operationType)
        assertEquals("sess-existing", submitOnlyOps[0].entityId)
        assertEquals(4, submitOnlyOps[0].baseVersion)

        // Case 2: Offline before PUT on hydrated session -> real session/record baseVersions and server recordIds
        val fullFallbackOps = buildRollCallOutboxOps(
            sessionId = "sess-existing",
            classId = "cls-1",
            sessionDate = "2026-04-20",
            periodLabel = "Period 1",
            entries = entries,
            approvedLeaveStudentIds = setOf("stu-2"),
            sessionBaseVersion = 4,
            recordBaseVersions = mapOf("stu-1" to 3),
            recordIds = mapOf("stu-1" to "rec-srv-1"),
            includeRecords = true,
        )
        assertEquals(3, fullFallbackOps.size)
        assertEquals(4, fullFallbackOps[0].baseVersion)
        assertEquals("rec-srv-1", fullFallbackOps[1].entityId)
        assertEquals(3, fullFallbackOps[1].baseVersion)
        assertEquals(deterministicRollCallRecordEntityId("sess-existing", "stu-2"), fullFallbackOps[2].entityId)
        assertEquals(0, fullFallbackOps[2].baseVersion)
    }

    @Test
    fun partialConflictPurgeMatchesOperationIdAndCompositeKeysWithoutDroppingSiblings() {
        val rows = listOf(
            PersistedOutboxOp(
                operationId = "op-att-1",
                entityType = "attendance_record",
                entityId = "det-att-1",
                operationType = "update",
                payloadJson = """{"session_id":"sess-1","student_id":"stu-1","status":"late"}""",
                baseVersion = 1,
                status = "conflict",
            ),
            PersistedOutboxOp(
                operationId = "op-att-2",
                entityType = "attendance_record",
                entityId = "det-att-2",
                operationType = "update",
                payloadJson = """{"session_id":"sess-1","student_id":"stu-2","status":"absent"}""",
                baseVersion = 1,
                status = "conflict",
            ),
            PersistedOutboxOp(
                operationId = "op-rec-1",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"task_id":"task-1","student_id":"stu-1","status":"passed"}""",
                baseVersion = 1,
                status = "conflict",
            ),
            PersistedOutboxOp(
                operationId = "op-rec-2",
                entityType = "recitation_record",
                entityId = "task-1",
                operationType = "update",
                payloadJson = """{"task_id":"task-1","student_id":"stu-2","status":"needs_retry"}""",
                baseVersion = 1,
                status = "conflict",
            ),
            PersistedOutboxOp(
                operationId = "op-by-opid",
                entityType = "attendance_session",
                entityId = "sess-local-diff",
                operationType = "submit",
                payloadJson = """{"class_id":"cls-1"}""",
                baseVersion = 1,
                status = "conflict",
            ),
        )
        val remainingConflicts = listOf(
            SyncConflictDto(
                id = "c-att-2",
                entityType = "attendance_record",
                conflictType = "VERSION_CONFLICT",
                serverVersion = 2,
                localSummary = "",
                serverSummary = "",
                entityId = "srv-att-2", // Differs from local det-att-2 -> matched via composite (sess-1, stu-2)
                sessionId = "sess-1",
                studentId = "stu-2",
            ),
            SyncConflictDto(
                id = "c-rec-2",
                entityType = "recitation_record",
                conflictType = "VERSION_CONFLICT",
                serverVersion = 2,
                localSummary = "",
                serverSummary = "",
                entityId = "task-1", // Shared parent id -> must NOT keep resolved sibling stu-1
                taskId = "task-1",
                studentId = "stu-2",
            ),
            SyncConflictDto(
                id = "c-opid",
                entityType = "attendance_session",
                conflictType = "VERSION_CONFLICT",
                serverVersion = 2,
                localSummary = "",
                serverSummary = "",
                entityId = "srv-sess-other",
                operationId = "op-by-opid",
            ),
        )
        val keepKeys = extractOpenConflictKeepKeys(remainingConflicts)
        val toPurge = selectConflictOutboxOperationIdsToPurge(
            rows = rows,
            keepingEntityIds = keepKeys.entityIds,
            keepingOperationIds = keepKeys.operationIds,
            keepingCompositeKeys = keepKeys.compositeKeys,
        )
        assertEquals(listOf("op-att-1", "op-rec-1"), toPurge)
    }

    @Test
    fun refreshedTokensEventCarriesUpdatedWorkspacesList() {
        val remaining = listOf(WorkspaceOption("ws-B", "Campus B", "teacher"))
        val ev = RefreshedTokensEvent(
            workspaceId = "ws-B",
            accessToken = "acc-2",
            refreshToken = "ref-2",
            sourceWorkspaceId = "ws-A",
            workspaces = remaining,
        )
        assertEquals(remaining, ev.workspaces)
        assertEquals("ws-A", ev.sourceWorkspaceId)
    }
}
