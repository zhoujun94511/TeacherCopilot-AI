package com.teachercopilot.app

import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.BufferedReader
import java.io.StringReader
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

class SessionAuthLockCoordinatorTest {

    private fun sampleSession(access: String = "acc-1", refresh: String = "ref-1"): AuthSession =
        AuthSession(
            serverUrl = "http://localhost:8000/api/v1",
            accessToken = access,
            refreshToken = refresh,
            workspaceId = "ws-1",
            displayName = "Teacher",
            deviceId = "dev-1",
        )

    @Test
    fun holdingOutboxLockDuring401RefreshFailureUnwindsAndClearsWithoutDeadlock() = runBlocking {
        withTimeout(3000) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val cleanupDone = CompletableDeferred<Unit>()
            val cleanupCount = AtomicInteger(0)
            val currentSession = AtomicReference<AuthSession?>(sampleSession())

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
                refreshRemoteSession = { throw HttpStatusException(401, "Refresh token revoked") },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ ->
                    cleanupCount.incrementAndGet()
                    cleanupDone.complete(Unit)
                },
            )

            // Reproduce the exact AND-P0-1 scenario: caller (e.g. runSyncNow) holds SharedOutboxSyncLock.mutex,
            // invokes withAutoRefresh, hits 401, refresh fails with 401, triggers async clearSession,
            // and must unwind and release outboxMutex cleanly without self-deadlocking.
            var caught401 = false
            outboxMutex.withLock {
                try {
                    coordinator.withAutoRefresh {
                        throw HttpStatusException(401, "Access token expired")
                    }
                } catch (e: HttpStatusException) {
                    caught401 = (e.statusCode == 401)
                }
            }

            assertTrue("Expected 401 to propagate so caller unwinds outbox lock", caught401)
            cleanupDone.await()
            // Wait until setSession(null) finishes after cleanup inside the same lock
            outboxMutex.withLock {
                authMutex.withLock {
                    assertNull("Session should be cleared after async clearSessionInternal completes", currentSession.get())
                }
            }
            assertEquals(1, cleanupCount.get())
            rootScope.cancel()
        }
    }

    @Test
    fun holdingOutboxLockWithBlankRefreshTokenClearsWithoutDeadlock() = runBlocking {
        withTimeout(3000) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val cleanupDone = CompletableDeferred<Unit>()
            val currentSession = AtomicReference<AuthSession?>(sampleSession(refresh = ""))

            val coordinator = SessionAuthCoordinator(
                rootScope = rootScope,
                ioDispatcher = Dispatchers.Default,
                outboxMutex = outboxMutex,
                authMutex = authMutex,
                getSession = { currentSession.get() },
                setSession = { currentSession.set(it) },
                readPersistedTokens = { (currentSession.get()?.accessToken.orEmpty()) to "" },
                refreshRemoteSession = { error("Should not call refresh when refreshToken is blank") },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> cleanupDone.complete(Unit) },
            )

            var caught401 = false
            outboxMutex.withLock {
                try {
                    coordinator.withAutoRefresh { throw HttpStatusException(401, "Expired") }
                } catch (e: HttpStatusException) {
                    caught401 = (e.statusCode == 401)
                }
            }

            assertTrue(caught401)
            cleanupDone.await()
            outboxMutex.withLock {
                authMutex.withLock {
                    assertNull(currentSession.get())
                }
            }
            rootScope.cancel()
        }
    }

    @Test
    fun staleExpectedEpochNeverClearsNewlyLoggedInSession() = runBlocking {
        withTimeout(3000) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val cleanupCalls = AtomicInteger(0)
            val currentSession = AtomicReference<AuthSession?>(sampleSession(access = "old-token"))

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
                refreshRemoteSession = { it },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> cleanupCalls.incrementAndGet() },
            )

            val staleEpoch = coordinator.currentEpoch
            coordinator.commitLoginSession(sampleSession(access = "new-session-token"))
            assertTrue(coordinator.currentEpoch > staleEpoch)

            // Stale 401 failure carrying staleEpoch must be a complete no-op.
            coordinator.clearSessionInternal(revokeRemote = false, expectedEpoch = staleEpoch)
            assertEquals(0, cleanupCalls.get())
            assertNotNull(currentSession.get())
            assertEquals("new-session-token", currentSession.get()?.accessToken)
            rootScope.cancel()
        }
    }

    @Test
    fun concurrentOutboxSyncLoginAndClearObeyStrictLockOrderWithZeroDeadlock() = runBlocking {
        withTimeout(3000) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val currentSession = AtomicReference<AuthSession?>(sampleSession())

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
                    delay(5)
                    s.copy(accessToken = "refreshed-${System.nanoTime()}")
                },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> delay(2) },
            )

            val jobs = List(12) { idx ->
                launch(Dispatchers.Default) {
                    when (idx % 3) {
                        0 -> outboxMutex.withLock {
                            runCatching {
                                coordinator.withAutoRefresh { throw HttpStatusException(401, "401") }
                            }
                        }
                        1 -> coordinator.clearSessionInternal(revokeRemote = false)
                        else -> coordinator.commitLoginSession(sampleSession(access = "login-$idx"))
                    }
                }
            }
            jobs.forEach { it.join() }
            rootScope.cancel()
        }
    }

    @Test
    fun gradingReviewTotalScorePreservesFallbackWhenQuestionsEmpty() {
        assertEquals(88.5, resolveGradingReviewTotalScore(emptyList(), fallbackTotalScore = 88.5), 0.0001)
        assertEquals(0.0, resolveGradingReviewTotalScore(emptyList(), fallbackTotalScore = null), 0.0001)
        val qs = listOf(
            GradingQuestionDto("1", 8.0, 10.0, "A", "A", "", 0.95),
            GradingQuestionDto("2", 14.5, 15.0, "B", "B", "", 0.9),
        )
        assertEquals(22.5, resolveGradingReviewTotalScore(qs, fallbackTotalScore = 88.5), 0.0001)
    }

    @Test
    fun outboxEventSyncStatePreservesConflictPrecedence() {
        assertEquals(
            SyncState.CONFLICT,
            resolveOutboxEventSyncState(hasConflicts = true, hasRejected = false, hasPending = false),
        )
        assertEquals(
            SyncState.CONFLICT,
            resolveOutboxEventSyncState(hasConflicts = true, hasRejected = true, hasPending = true),
        )
        assertEquals(
            SyncState.FAILED,
            resolveOutboxEventSyncState(hasConflicts = false, hasRejected = true, hasPending = false),
        )
        assertEquals(
            SyncState.PENDING,
            resolveOutboxEventSyncState(hasConflicts = false, hasRejected = false, hasPending = true),
        )
        assertEquals(
            SyncState.SYNCED,
            resolveOutboxEventSyncState(hasConflicts = false, hasRejected = false, hasPending = false),
        )
    }

    private class TestJsonObject(private val values: Map<String, Any?>) : JSONObject() {
        override fun has(name: String?): Boolean = name != null && values.containsKey(name)
        override fun isNull(name: String?): Boolean = name == null || !values.containsKey(name) || values[name] == null
        override fun optString(name: String?, fallback: String): String =
            (values[name] as? String) ?: fallback
        override fun optJSONObject(name: String?): JSONObject? = values[name] as? JSONObject
    }

    @Test
    fun sseErrorFrameThrowsInsteadOfSilentlyProducingEmptyBubble() {
        val ssePayload = """
            event: error
            data: {"code":"AI_UPSTREAM_TIMEOUT","message":"Upstream model timed out"}

        """.trimIndent()
        val chunks = mutableListOf<String>()
        try {
            consumeSseStream(BufferedReader(StringReader(ssePayload))) { chunks.add(it) }
            fail("Expected consumeSseStream to throw on event: error frame")
        } catch (ex: IllegalStateException) {
            assertTrue(chunks.isEmpty())
            assertTrue(ex.message.orEmpty().contains("Upstream model timed out"))
        }

        val errObj = TestJsonObject(
            mapOf("code" to "AI_UPSTREAM_TIMEOUT", "message" to "模型调用失败：timeout"),
        )
        assertEquals("模型调用失败：timeout", extractSseErrorMessage(errObj, "fallback"))

        val nestedErrObj = TestJsonObject(
            mapOf("error" to TestJsonObject(mapOf("message" to "Rate limit exceeded"))),
        )
        assertEquals("Rate limit exceeded", extractSseErrorMessage(nestedErrObj, "fallback"))
    }

    @Test
    fun inFlightWithAutoRefreshForWsACannotOverwriteWsBAfterSwitchWorkspace() = runBlocking {
        withTimeout(3000) {
            val outboxMutex = Mutex()
            val authMutex = Mutex()
            val rootScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
            val currentSession = AtomicReference<AuthSession?>(sampleSession(access = "acc-a1", refresh = "ref-a1").copy(workspaceId = "ws-A"))
            val refreshCalls = AtomicInteger(0)
            val cacheCleared = AtomicInteger(0)
            val enteredBlock = CompletableDeferred<Unit>()
            val allow401 = CompletableDeferred<Unit>()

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
                    refreshCalls.incrementAndGet()
                    s.copy(accessToken = "acc-stale-a", workspaceId = "ws-A")
                },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> },
            )

            // Phase 1: withAutoRefresh starts for ws-A, then switchWorkspace("ws-B") completes before 401 refresh acquires authMutex.
            val reqJob = launch(Dispatchers.Default) {
                try {
                    coordinator.withAutoRefresh {
                        enteredBlock.complete(Unit)
                        allow401.await()
                        throw HttpStatusException(401, "Expired ws-A token")
                    }
                    fail("Expected CancellationException after workspace switch")
                } catch (_: CancellationException) {
                    // Expected
                }
            }

            enteredBlock.await()
            val switched = coordinator.switchWorkspace(
                targetWorkspaceId = "ws-B",
                onClearWorkspaceCache = { cacheCleared.incrementAndGet() },
            )
            assertTrue(switched)
            assertEquals("ws-B", currentSession.get()?.workspaceId)
            assertEquals(1, cacheCleared.get())

            allow401.complete(Unit)
            reqJob.join()
            assertEquals("ws-B", currentSession.get()?.workspaceId)
            assertEquals("Stale ws-A refresh must not run after switchWorkspace", 0, refreshCalls.get())

            // Phase 2: withAutoRefresh is ALREADY inside refreshRemoteSession for ws-B when switchWorkspace("ws-C") runs.
            // switchWorkspace must wait on global lock order, preserve rotated tokens, and ws-B retry must NOT overwrite ws-C.
            val refreshStarted = CompletableDeferred<Unit>()
            val releaseRefresh = CompletableDeferred<Unit>()
            val retryInvocations = AtomicInteger(0)
            val coordinator2 = SessionAuthCoordinator(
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
                    refreshStarted.complete(Unit)
                    releaseRefresh.await()
                    s.copy(accessToken = "acc-rotated-2", refreshToken = "ref-rotated-2", workspaceId = "ws-B")
                },
                persistSession = { currentSession.set(it) },
                onCancelAuthScope = {},
                onResetAuthScopeForLogin = {},
                onPerformCleanup = { _, _ -> },
            )

            var firstCall = true
            val inFlightJob = launch(Dispatchers.Default) {
                runCatching {
                    coordinator2.withAutoRefresh {
                        if (firstCall) {
                            firstCall = false
                            throw HttpStatusException(401, "Expired")
                        }
                        retryInvocations.incrementAndGet()
                    }
                }
            }
            refreshStarted.await()
            val switchJob = launch(Dispatchers.Default) {
                coordinator2.switchWorkspace("ws-C")
            }
            delay(20)
            releaseRefresh.complete(Unit)
            switchJob.join()
            inFlightJob.join()

            assertEquals("ws-C", currentSession.get()?.workspaceId)
            assertEquals("acc-rotated-2", currentSession.get()?.accessToken)
            assertEquals("ref-rotated-2", currentSession.get()?.refreshToken)
            rootScope.cancel()
        }
    }
}
