package com.teachercopilot.app

import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.InterruptedIOException
import java.net.SocketException
import java.util.concurrent.atomic.AtomicInteger

class StormPerfRaceRemediationTest {

    @Test
    fun suspendRunCatchingRethrowsCancellationExceptionAndCatchesNormalErrors() = runBlocking {
        try {
            suspendRunCatching {
                throw CancellationException("coroutine cancelled")
            }
            fail("Expected suspendRunCatching to rethrow CancellationException")
        } catch (ce: CancellationException) {
            assertEquals("coroutine cancelled", ce.message)
        }

        val failed = suspendRunCatching {
            throw IllegalStateException("network boom")
        }
        assertTrue(failed.isFailure)
        assertEquals("network boom", failed.exceptionOrNull()?.message)

        val ok = suspendRunCatching { 42 }
        assertTrue(ok.isSuccess)
        assertEquals(42, ok.getOrNull())
    }

    @Test
    fun outboxBackoffPolicyComputesExponentialDelaysAndSkipsDeferredOrExhaustedOps() {
        val baseNow = 1_000_000L
        val expectedDelays = longArrayOf(5_000L, 15_000L, 45_000L, 120_000L, 300_000L)
        for (attempt in 0 until 5) {
            val (nextCount, nextAt, nextStatus) = OutboxBackoffPolicy.computeNextRetry(attempt, baseNow)
            assertEquals(attempt + 1, nextCount)
            assertEquals(baseNow + expectedDelays[attempt], nextAt)
            assertEquals(if (attempt == 4) "failed" else "pending", nextStatus)
        }

        val readyOp = PersistedOutboxOp(
            operationId = "op-ready",
            entityType = "attendance_record",
            entityId = "e1",
            operationType = "update",
            payloadJson = "{}",
            baseVersion = 0,
            status = "pending",
            retryCount = 1,
            nextRetryAt = baseNow,
        )
        val deferredOp = readyOp.copy(operationId = "op-deferred", nextRetryAt = baseNow + 15_000L)
        val exhaustedOp = readyOp.copy(operationId = "op-exhausted", status = "failed", retryCount = 5, nextRetryAt = 0L)
        val syncedOp = readyOp.copy(operationId = "op-synced", status = "synced", retryCount = 0, nextRetryAt = 0L)

        assertTrue(OutboxBackoffPolicy.isEligibleForSync(readyOp, baseNow))
        assertFalse(OutboxBackoffPolicy.isEligibleForSync(deferredOp, baseNow))
        assertTrue(OutboxBackoffPolicy.isEligibleForSync(deferredOp, baseNow + 15_000L))
        assertFalse(OutboxBackoffPolicy.isEligibleForSync(exhaustedOp, baseNow + 999_999L))
        assertFalse(OutboxBackoffPolicy.isEligibleForSync(syncedOp, baseNow))
    }

    @Test
    fun uploadBatchBoundedEnforcesMaxConcurrencyAndPreservesOrder() = runBlocking {
        val inFlight = AtomicInteger(0)
        val maxObserved = AtomicInteger(0)
        val items = (0 until 10).toList()

        val outcome = uploadBatchBounded(items = items, maxConcurrency = 3) { idx, item ->
            val current = inFlight.incrementAndGet()
            maxObserved.accumulateAndGet(current, ::maxOf)
            try {
                delay(20)
                if (item == 4) null else "file-$idx"
            } finally {
                inFlight.decrementAndGet()
            }
        }

        assertTrue("Max concurrency must not exceed 3, got ${maxObserved.get()}", maxObserved.get() <= 3)
        assertEquals(9, outcome.fileIds.size)
        assertEquals(1, outcome.failedCount)
        assertEquals(
            listOf("file-0", "file-1", "file-2", "file-3", "file-5", "file-6", "file-7", "file-8", "file-9"),
            outcome.fileIds,
        )
    }

    @Test
    fun outboxPendingUiQuerySeparatesFromEligibleSyncQueryAndNeverReportsSynced() {
        val now = 2_000_000L
        assertEquals("status IN ('pending','failed')", OutboxBackoffPolicy.PENDING_UI_WHERE)
        assertEquals(
            "status = 'pending' AND retry_count < ? AND next_retry_at <= ?",
            OutboxBackoffPolicy.ELIGIBLE_FOR_SYNC_WHERE,
        )

        val readyOp = PersistedOutboxOp("op-ready", "attendance_record", "e1", "update", "{}", 0, "pending", "", 1, now - 1_000L)
        val backoffOp = PersistedOutboxOp("op-backoff", "point_record", "e2", "create", "{}", 0, "pending", "timeout", 2, now + 45_000L)
        val exhaustedOp = PersistedOutboxOp("op-exhausted", "recitation_record", "e3", "update", "{}", 0, "failed", "500", 5, now - 5_000L)
        val syncedOp = PersistedOutboxOp("op-synced", "point_record", "e4", "create", "{}", 0, "synced", "", 0, 0L)
        val rejectedOp = PersistedOutboxOp("op-rejected", "point_record", "e5", "create", "{}", 0, "rejected", "403", 0, 0L)
        val conflictOp = PersistedOutboxOp("op-conflict", "attendance_record", "e6", "update", "{}", 0, "conflict", "", 0, 0L)
        val allRows = listOf(readyOp, backoffOp, exhaustedOp, syncedOp, rejectedOp, conflictOp)

        val uiPending = OutboxBackoffPolicy.filterPendingForUi(allRows)
        val syncEligible = OutboxBackoffPolicy.filterEligibleForSync(allRows, now)

        assertEquals(listOf("op-ready", "op-backoff", "op-exhausted"), uiPending.map { it.operationId })
        assertEquals(listOf("op-ready"), syncEligible.map { it.operationId })
        assertEquals(45_000L, OutboxBackoffPolicy.nextDeferredRetryDelayMs(uiPending, now))
        assertNull(OutboxBackoffPolicy.nextDeferredRetryDelayMs(listOf(exhaustedOp), now))

        // Backoff-only queue: eligible for sync is empty, but UI still sees pending -> SyncState.PENDING (never SYNCED)
        val backoffOnly = listOf(backoffOp)
        assertTrue(OutboxBackoffPolicy.filterEligibleForSync(backoffOnly, now).isEmpty())
        assertEquals(1, OutboxBackoffPolicy.filterPendingForUi(backoffOnly).size)
        assertFalse(OutboxBackoffPolicy.hasExhaustedFailed(backoffOnly))
        assertEquals(
            SyncState.PENDING,
            resolveRunSyncState(
                pullFailed = false,
                openConflicts = 0,
                pushConflictCount = 0,
                localConflictCount = 0,
                hasRejected = false,
                hasPending = backoffOnly.isNotEmpty(),
                hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(backoffOnly),
            ),
        )
        assertEquals(
            SyncState.PENDING,
            resolveOutboxEventSyncState(
                hasConflicts = false,
                hasRejected = false,
                hasPending = backoffOnly.isNotEmpty(),
                hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(backoffOnly),
            ),
        )

        // Exhausted 5-retry failed op: still visible in UI pendingOps, mapped to SyncState.FAILED (never SYNCED)
        val exhaustedOnly = listOf(exhaustedOp)
        assertTrue(OutboxBackoffPolicy.filterEligibleForSync(exhaustedOnly, now).isEmpty())
        assertEquals(1, OutboxBackoffPolicy.filterPendingForUi(exhaustedOnly).size)
        assertTrue(OutboxBackoffPolicy.hasExhaustedFailed(exhaustedOnly))
        assertEquals(
            SyncState.FAILED,
            resolveRunSyncState(
                pullFailed = false,
                openConflicts = 0,
                pushConflictCount = 0,
                localConflictCount = 0,
                hasRejected = false,
                hasPending = exhaustedOnly.isNotEmpty(),
                hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(exhaustedOnly),
            ),
        )
        assertEquals(
            SyncState.FAILED,
            resolveOutboxEventSyncState(
                hasConflicts = false,
                hasRejected = false,
                hasPending = exhaustedOnly.isNotEmpty(),
                hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(exhaustedOnly),
            ),
        )
        assertEquals(
            SyncState.CONFLICT,
            resolveOutboxEventSyncState(
                hasConflicts = true,
                hasRejected = false,
                hasPending = true,
                hasExhaustedFailed = true,
            ),
        )
    }

    @Test
    fun cancelledHandshakeDoesNotWriteCooldownOrFallBackToPlaintext() = runBlocking {
        val baseUrl = "http://127.0.0.1:18080/api/v1"
        AesTransportCrypto.clearAll()
        val handshakeEntered = CompletableDeferred<Unit>()
        val handshakeCalls = AtomicInteger(0)
        val observedCancelledAfterInterruptCleared = CompletableDeferred<Boolean>()
        val caughtInWorker = CompletableDeferred<Throwable?>()
        try {
            AesTransportCrypto.handshakeOverrideForTest = {
                val n = handshakeCalls.incrementAndGet()
                if (n == 1) {
                    handshakeEntered.complete(Unit)
                    try {
                        Thread.sleep(5_000L)
                    } catch (_: InterruptedException) {
                        // Simulate SocketException thrown after interrupt flag was cleared by disconnect()
                        observedCancelledAfterInterruptCleared.complete(ActiveHttpConnectionRegistry.isCurrentThreadCancelled())
                        throw SocketException("Socket closed")
                    }
                    throw IllegalStateException("Expected cancellation")
                } else {
                    AesTransportCrypto.AesSession(
                        keyId = "k_after_cancel",
                        aesKey = ByteArray(32) { 8 },
                        expiresAtMs = System.currentTimeMillis() + 60_000L,
                        enabled = true,
                    )
                }
            }

            val job = launch(Dispatchers.Default) {
                withCancellableIo {
                    try {
                        AesTransportCrypto.getOrEstablishSession(baseUrl)
                        caughtInWorker.complete(null)
                    } catch (t: Throwable) {
                        caughtInWorker.complete(t)
                        throw t
                    }
                }
            }

            handshakeEntered.await()
            job.cancelAndJoin()

            assertTrue(
                "ActiveHttpConnectionRegistry must report cancelled even when Thread.isInterrupted is cleared",
                observedCancelledAfterInterruptCleared.await(),
            )
            assertTrue(
                "Cancelled handshake must rethrow instead of falling back to null",
                caughtInWorker.await() is SocketException,
            )
            assertFalse(
                "Cancelled handshake must NOT set 30s failure cooldown",
                AesTransportCrypto.isInFailureCooldownForTest(baseUrl),
            )

            // Next request immediately succeeds with a fresh handshake (no 30s cooldown stall)
            val recovered = AesTransportCrypto.getOrEstablishSession(baseUrl)
            assertEquals("k_after_cancel", recovered?.keyId)
            assertEquals(2, handshakeCalls.get())

            // LiveBackendClient must refuse to open a second plaintext connection when thread is marked cancelled
            val cancelledFlag = java.util.concurrent.atomic.AtomicBoolean(true)
            val prev = ActiveHttpConnectionRegistry.attachSlot(
                java.util.concurrent.atomic.AtomicReference(null),
                cancelledFlag,
            )
            try {
                LiveBackendClient().requestJson("POST", "$baseUrl/classes", "tok", "ws1", "{}")
                fail("Expected InterruptedIOException when thread is already cancelled")
            } catch (ex: InterruptedIOException) {
                assertTrue(ex.message.orEmpty().contains("Cancelled"))
            } finally {
                ActiveHttpConnectionRegistry.restoreSlot(prev)
            }
        } finally {
            AesTransportCrypto.handshakeOverrideForTest = null
            AesTransportCrypto.clearAll()
        }
    }
}
