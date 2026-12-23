package com.teachercopilot.app

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/**
 * Process-wide mutex shared between OutboxSyncWorker and foreground UI to prevent refresh-token replay.
 * Strict global lock acquisition order: SharedOutboxSyncLock.mutex -> SharedAuthRefreshLock.mutex.
 * Never acquire SharedOutboxSyncLock.mutex while holding SharedAuthRefreshLock.mutex.
 */
internal object SharedAuthRefreshLock {
    val mutex = Mutex()
}

/**
 * Process-wide mutex shared between OutboxSyncWorker and foreground UI to prevent concurrent Outbox push races.
 * Strict global lock acquisition order: SharedOutboxSyncLock.mutex -> SharedAuthRefreshLock.mutex.
 */
internal object SharedOutboxSyncLock {
    val mutex = Mutex()
}

internal data class OutboxSyncUpdateEvent(val hasConflicts: Boolean = false)

/** Process-wide event stream notifying foreground UI when OutboxSyncWorker mutates local Outbox rows. */
internal object OutboxSyncEvents {
    val onOutboxUpdated = MutableSharedFlow<OutboxSyncUpdateEvent>(extraBufferCapacity = 8)
}

internal data class RefreshedTokensEvent(
    val workspaceId: String,
    val accessToken: String,
    val refreshToken: String,
    val sourceWorkspaceId: String = workspaceId,
    val workspaces: List<WorkspaceOption> = emptyList(),
)

/** Process-wide event stream synchronizing background token refreshes into foreground memory session. */
internal object SessionTokenEvents {
    val onTokensRefreshed = MutableSharedFlow<RefreshedTokensEvent>(extraBufferCapacity = 4)
}

/**
 * System-managed WorkManager background worker that flushes pending offline Outbox operations
 * whenever network connectivity is available, even when the Activity is backgrounded.
 */
class OutboxSyncWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        AppI18n.ensureInitialized(applicationContext)
        val prefs = applicationContext.getSharedPreferences("tc_auth_prefs", Context.MODE_PRIVATE)
        val db = LocalTeacherDatabase.getInstance(applicationContext)
        SharedOutboxSyncLock.mutex.withLock {
            val token = SecureTokenStore.readAccessToken(prefs) ?: return@withLock Result.success()
            val workspaceId = prefs.getString("workspace_id", "") ?: ""
            if (workspaceId.isBlank()) return@withLock Result.success()

            val eligible = runCatching { db.listEligibleOutboxForSync() }.getOrDefault(emptyList())
            if (eligible.isEmpty()) {
                scheduleDeferredRetryIfNeeded(db)
                return@withLock Result.success()
            }

            val savedServerUrl = resolveConfiguredServerUrl(prefs)
            if (savedServerUrl.isBlank()) return@withLock Result.success()

            val session = AuthSession(
                serverUrl = savedServerUrl,
                accessToken = token,
                refreshToken = SecureTokenStore.readRefreshToken(prefs),
                workspaceId = workspaceId,
                displayName = prefs.getString("display_name", null) ?: AppI18n.s(R.string.main_teacher),
                deviceId = prefs.getString("device_id", "android-device") ?: "android-device",
            )
            var persistedAnyChunk = false
            var hadConflicts = false
            var attemptedIds = eligible.map { it.operationId }
            val onChunk: (LiveBackendClient.SyncPushOutcome) -> Unit = { chunkOutcome ->
                val chunkHasConflicts = chunkOutcome.conflictIds.isNotEmpty()
                if (chunkHasConflicts) hadConflicts = true
                runCatching {
                    db.applyOutboxChunkOutcome(chunkOutcome)
                    persistedAnyChunk = true
                }
            }
            try {
                val api = LiveBackendClient()
                try {
                    withCancellableIo { api.pushOutbox(session, eligible, onChunkResult = onChunk) }
                } catch (e: HttpStatusException) {
                    if (e.statusCode == 401 && session.refreshToken.isNotBlank()) {
                        val refreshed = SharedAuthRefreshLock.mutex.withLock {
                            val latestAccess = SecureTokenStore.readAccessToken(prefs).orEmpty()
                            val latestRefresh = SecureTokenStore.readRefreshToken(prefs)
                            val latestWs = prefs.getString("workspace_id", "").orEmpty()
                            if (latestAccess.isBlank() || latestWs.isBlank() || latestWs != session.workspaceId) {
                                throw HttpStatusException(401, AppI18n.s(R.string.net_missing_refresh_token))
                            }
                            if (latestAccess != session.accessToken) {
                                session.copy(
                                    accessToken = latestAccess,
                                    refreshToken = latestRefresh,
                                    workspaceId = latestWs,
                                )
                            } else {
                                val next = withCancellableIo {
                                    api.refreshSession(session.copy(refreshToken = latestRefresh.ifBlank { session.refreshToken }))
                                }
                                // Verify user did not sign out or switch workspace while refresh HTTP call was in flight
                                val postRefreshWs = prefs.getString("workspace_id", "").orEmpty()
                                if (SecureTokenStore.readAccessToken(prefs).isNullOrBlank() || postRefreshWs != session.workspaceId) {
                                    throw HttpStatusException(401, AppI18n.s(R.string.net_missing_refresh_token))
                                }
                                val preservedWs = if (next.workspaces.any { it.id == latestWs }) {
                                    latestWs
                                } else {
                                    next.workspaceId.ifBlank { latestWs }
                                }
                                val workspaceChanged = preservedWs.isNotBlank() && preservedWs != session.workspaceId
                                if (workspaceChanged) {
                                    clearWorkspaceScopedState(
                                        context = applicationContext,
                                        db = db,
                                        prefs = prefs,
                                        newWorkspaceId = preservedWs,
                                        cancelWorkManager = false,
                                    )
                                }
                                SecureTokenStore.writeTokens(prefs, next.accessToken, next.refreshToken)
                                if (preservedWs.isNotBlank() && !workspaceChanged) {
                                    prefs.edit()
                                        .putString("workspace_id", preservedWs)
                                        .commit()
                                }
                                SessionTokenEvents.onTokensRefreshed.tryEmit(
                                    RefreshedTokensEvent(
                                        workspaceId = preservedWs,
                                        accessToken = next.accessToken,
                                        refreshToken = next.refreshToken,
                                        sourceWorkspaceId = session.workspaceId,
                                        workspaces = next.workspaces,
                                    ),
                                )
                                next.copy(workspaceId = preservedWs)
                            }
                        }
                        if (refreshed.workspaceId != session.workspaceId) {
                            persistedAnyChunk = true
                            return@withLock Result.success()
                        }
                        val remaining = runCatching { db.listEligibleOutboxForSync() }.getOrDefault(eligible)
                        attemptedIds = remaining.map { it.operationId }
                        if (remaining.isNotEmpty()) {
                            withCancellableIo { api.pushOutbox(refreshed, remaining, onChunkResult = onChunk) }
                        }
                    } else {
                        throw e
                    }
                }
                scheduleDeferredRetryIfNeeded(db)
                Result.success()
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: HttpStatusException) {
                // Stop retrying immediately on 401 auth/refresh failure instead of looping with a revoked token.
                if (e.statusCode == 401) {
                    Result.failure()
                } else {
                    runCatching { db.recordOutboxPushFailure(attemptedIds, e.message ?: "HTTP ${e.statusCode}") }
                    persistedAnyChunk = true
                    scheduleDeferredRetryIfNeeded(db)
                    if (e.statusCode >= 500 && runAttemptCount < 4) Result.retry() else Result.failure()
                }
            } catch (ex: Exception) {
                runCatching { db.recordOutboxPushFailure(attemptedIds, ex.message ?: "network_error") }
                persistedAnyChunk = true
                scheduleDeferredRetryIfNeeded(db)
                if (runAttemptCount < 4) Result.retry() else Result.failure()
            } finally {
                if (persistedAnyChunk) {
                    OutboxSyncEvents.onOutboxUpdated.tryEmit(OutboxSyncUpdateEvent(hasConflicts = hadConflicts))
                }
            }
        }
    }

    private fun scheduleDeferredRetryIfNeeded(db: LocalTeacherDatabase) {
        val allPending = runCatching { db.listPendingOutbox() }.getOrDefault(emptyList())
        val delayMs = OutboxBackoffPolicy.nextDeferredRetryDelayMs(allPending, System.currentTimeMillis())
        if (delayMs != null) {
            enqueueDelayed(applicationContext, delayMs)
        }
    }

    companion object {
        private const val PERIODIC_WORK_NAME = "tc_periodic_outbox_sync"
        private const val IMMEDIATE_WORK_NAME = "tc_immediate_outbox_sync"
        private const val DELAYED_WORK_NAME = "tc_delayed_outbox_sync"

        private fun connectedConstraints(): Constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()

        fun schedulePeriodic(context: Context) {
            val request = PeriodicWorkRequestBuilder<OutboxSyncWorker>(15, TimeUnit.MINUTES)
                .setConstraints(connectedConstraints())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                PERIODIC_WORK_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                request,
            )
        }

        fun enqueueImmediate(context: Context) {
            val wm = WorkManager.getInstance(context)
            wm.cancelUniqueWork(DELAYED_WORK_NAME)
            val request = OneTimeWorkRequestBuilder<OutboxSyncWorker>()
                .setConstraints(connectedConstraints())
                .build()
            wm.enqueueUniqueWork(
                IMMEDIATE_WORK_NAME,
                ExistingWorkPolicy.REPLACE,
                request,
            )
        }

        fun enqueueDelayed(context: Context, delayMs: Long) {
            val clampedDelay = delayMs.coerceIn(1_000L, 15L * 60L * 1000L)
            val request = OneTimeWorkRequestBuilder<OutboxSyncWorker>()
                .setConstraints(connectedConstraints())
                .setInitialDelay(clampedDelay, TimeUnit.MILLISECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                DELAYED_WORK_NAME,
                ExistingWorkPolicy.REPLACE,
                request,
            )
        }

        fun cancelAll(context: Context) {
            val wm = WorkManager.getInstance(context)
            wm.cancelUniqueWork(PERIODIC_WORK_NAME)
            wm.cancelUniqueWork(IMMEDIATE_WORK_NAME)
            wm.cancelUniqueWork(DELAYED_WORK_NAME)
        }
    }
}
