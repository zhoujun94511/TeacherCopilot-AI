package com.teachercopilot.app

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

/**
 * Shared workspace-scoped cleanup executed on explicit workspace switch AND on forced workspace fallback
 * detected during foreground or background token refresh.
 */
internal fun clearWorkspaceScopedState(
    context: Context,
    db: LocalTeacherDatabase,
    prefs: SharedPreferences,
    newWorkspaceId: String? = null,
    cancelWorkManager: Boolean = true,
) {
    runCatching { ClassReminderScheduler.cancelAll(context) }
    if (cancelWorkManager) {
        runCatching { OutboxSyncWorker.cancelAll(context) }
    }
    runCatching { db.clearWorkspaceCache() }
    runCatching { GradingImageCache.clearAll(context) }
    val editor = prefs.edit()
        .remove("tc_active_class_id")
        .remove("tc_ai_conv_id")
        .remove("sync_cursor")
    if (!newWorkspaceId.isNullOrBlank()) {
        editor.putString("workspace_id", newWorkspaceId)
    }
    editor.commit()
}

/**
 * Coordinates auth token refresh, session sign-out, password-change rotation, and login transitions
 * under one strict global lock order:
 *   SharedOutboxSyncLock.mutex -> SharedAuthRefreshLock.mutex
 *
 * Never acquires SharedOutboxSyncLock.mutex while holding SharedAuthRefreshLock.mutex, and never invokes
 * clearSessionInternal synchronously inside withAutoRefresh so callers holding SharedOutboxSyncLock.mutex
 * (such as runSyncNow) always unwind cleanly without deadlocking.
 */
internal class SessionAuthCoordinator(
    private val rootScope: CoroutineScope,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val outboxMutex: Mutex = SharedOutboxSyncLock.mutex,
    private val authMutex: Mutex = SharedAuthRefreshLock.mutex,
    private val getSession: () -> AuthSession?,
    private val setSession: (AuthSession?) -> Unit,
    private val readPersistedTokens: suspend () -> Pair<String, String>,
    private val refreshRemoteSession: suspend (AuthSession) -> AuthSession,
    private val persistSession: suspend (AuthSession) -> Unit,
    private val onEpochChanged: (Int) -> Unit = {},
    private val onCancelAuthScope: () -> Unit,
    private val onResetAuthScopeForLogin: () -> Unit,
    private val onPerformCleanup: suspend (oldSession: AuthSession?, revokeRemote: Boolean) -> Unit,
    private val onWorkspaceFallbackCleanup: suspend (newWorkspaceId: String) -> Unit = {},
    private val onRevokeRemoteSession: (suspend (AuthSession) -> Unit)? = null,
) {
    private val loginEpochRef = AtomicInteger(0)
    private val signingOutRef = AtomicBoolean(false)

    val currentEpoch: Int
        get() = loginEpochRef.get()

    suspend fun clearSessionInternal(
        revokeRemote: Boolean = false,
        expectedEpoch: Int? = null,
    ) {
        val nextEpoch = if (expectedEpoch != null) {
            val candidate = expectedEpoch + 1
            if (!loginEpochRef.compareAndSet(expectedEpoch, candidate)) {
                return
            }
            candidate
        } else {
            loginEpochRef.incrementAndGet()
        }
        val oldSession = getSession()
        onCancelAuthScope()

        withContext(NonCancellable) {
            var shouldFireRemoteRevoke = false
            outboxMutex.withLock {
                authMutex.withLock {
                    if (loginEpochRef.get() != nextEpoch) return@withLock
                    withContext(ioDispatcher) {
                        onPerformCleanup(oldSession, revokeRemote && onRevokeRemoteSession == null)
                    }
                    if (loginEpochRef.get() == nextEpoch) {
                        setSession(null)
                        shouldFireRemoteRevoke = revokeRemote && oldSession != null && onRevokeRemoteSession != null
                    }
                }
            }
            if (shouldFireRemoteRevoke && oldSession != null && onRevokeRemoteSession != null) {
                CoroutineScope(SupervisorJob() + ioDispatcher).launch {
                    runCatching {
                        withTimeoutOrNull(4_000L) {
                            onRevokeRemoteSession.invoke(oldSession)
                        }
                    }
                }
            }
        }
    }

    fun requestClearSession(
        revokeRemote: Boolean = false,
        expectedEpoch: Int? = null,
    ) {
        if (expectedEpoch != null && loginEpochRef.get() != expectedEpoch) return
        if (!signingOutRef.compareAndSet(false, true)) return
        rootScope.launch {
            try {
                clearSessionInternal(revokeRemote = revokeRemote, expectedEpoch = expectedEpoch)
            } finally {
                signingOutRef.set(false)
            }
        }
    }

    suspend fun commitLoginSession(newSession: AuthSession) {
        outboxMutex.withLock {
            authMutex.withLock {
                onResetAuthScopeForLogin()
                val nextEpoch = loginEpochRef.incrementAndGet()
                onEpochChanged(nextEpoch)
                persistSession(newSession)
            }
        }
    }

    suspend fun switchWorkspace(
        targetWorkspaceId: String,
        onBeforeCacheClear: suspend () -> Unit = {},
        onClearWorkspaceCache: suspend () -> Unit = {},
    ): Boolean {
        if (targetWorkspaceId.isBlank()) return false
        val startEpoch = loginEpochRef.get()
        val preflight = getSession()
        if (preflight != null && preflight.workspaceId != targetWorkspaceId) {
            onCancelAuthScope()
        }
        return withContext(NonCancellable) {
            outboxMutex.withLock {
                authMutex.withLock {
                    if (loginEpochRef.get() != startEpoch) return@withLock false
                    val current = getSession() ?: return@withLock false
                    if (current.workspaceId == targetWorkspaceId) return@withLock false
                    val nextEpoch = loginEpochRef.incrementAndGet()
                    onCancelAuthScope()
                    onBeforeCacheClear()
                    val (savedAccess, savedRefresh) = withContext(ioDispatcher) {
                        readPersistedTokens()
                    }
                    withContext(ioDispatcher) {
                        onClearWorkspaceCache()
                    }
                    val updated = current.copy(
                        accessToken = savedAccess.ifBlank { current.accessToken },
                        refreshToken = savedRefresh.ifBlank { current.refreshToken },
                        workspaceId = targetWorkspaceId,
                    )
                    onResetAuthScopeForLogin()
                    persistSession(updated)
                    onEpochChanged(nextEpoch)
                    true
                }
            }
        }
    }

    /**
     * Applies a forced workspace change detected outside the foreground request path
     * (for example, when [OutboxSyncWorker] refreshes tokens and the server falls back to another workspace).
     */
    suspend fun applyExternalWorkspaceFallback(
        nextSession: AuthSession,
        onClearWorkspaceCache: suspend () -> Unit = {},
    ): Boolean {
        if (nextSession.workspaceId.isBlank()) return false
        val startEpoch = loginEpochRef.get()
        val preflight = getSession()
        if (preflight != null && preflight.workspaceId != nextSession.workspaceId) {
            onCancelAuthScope()
        }
        return withContext(NonCancellable) {
            outboxMutex.withLock {
                authMutex.withLock {
                    if (loginEpochRef.get() != startEpoch) return@withLock false
                    val current = getSession() ?: return@withLock false
                    if (current.workspaceId == nextSession.workspaceId) {
                        persistSession(nextSession)
                        return@withLock false
                    }
                    val nextEpoch = loginEpochRef.incrementAndGet()
                    onCancelAuthScope()
                    withContext(ioDispatcher) {
                        onClearWorkspaceCache()
                    }
                    onResetAuthScopeForLogin()
                    persistSession(nextSession)
                    onEpochChanged(nextEpoch)
                    true
                }
            }
        }
    }

    /**
     * Serializes password-change token rotation under [authMutex] and advances [loginEpochRef] so any
     * concurrent 401 refresh carrying the old token / epoch is discarded and cannot sign the user out.
     */
    suspend fun updateSessionAfterPasswordChange(
        block: suspend (AuthSession) -> AuthSession,
    ): AuthSession {
        val startEpoch = loginEpochRef.get()
        val initial = getSession() ?: throw CancellationException("Signed out")
        return authMutex.withLock {
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated before password change")
            }
            val (savedAccess, savedRefresh) = withContext(ioDispatcher) {
                readPersistedTokens()
            }
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated during token read")
            }
            val base = getSession() ?: initial
            var effective = base.copy(
                accessToken = savedAccess.ifBlank { base.accessToken },
                refreshToken = savedRefresh.ifBlank { base.refreshToken },
            )
            val updated = try {
                withContext(ioDispatcher) { block(effective) }
            } catch (e: HttpStatusException) {
                if (e.statusCode == 401 && effective.refreshToken.isNotBlank()) {
                    val refreshed = withContext(ioDispatcher) { refreshRemoteSession(effective) }
                    if (getSession() == null || loginEpochRef.get() != startEpoch) {
                        throw CancellationException("Session invalidated during refresh")
                    }
                    if (refreshed.workspaceId.isNotBlank() &&
                        effective.workspaceId.isNotBlank() &&
                        refreshed.workspaceId != effective.workspaceId
                    ) {
                        commitForcedWorkspaceFallbackLocked(refreshed)
                        throw CancellationException("Workspace changed during token refresh")
                    }
                    persistSession(refreshed)
                    effective = refreshed
                    withContext(ioDispatcher) { block(effective) }
                } else {
                    throw e
                }
            }
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated during password change")
            }
            val fresh = updated.copy(
                workspaces = updated.workspaces.ifEmpty { effective.workspaces },
            )
            loginEpochRef.incrementAndGet()
            withContext(NonCancellable) {
                persistSession(fresh)
            }
            fresh
        }
    }

    private suspend fun commitForcedWorkspaceFallbackLocked(next: AuthSession) {
        withContext(NonCancellable) {
            val nextEpoch = loginEpochRef.incrementAndGet()
            onCancelAuthScope()
            withContext(ioDispatcher) {
                onWorkspaceFallbackCleanup(next.workspaceId)
            }
            onResetAuthScopeForLogin()
            persistSession(next)
            onEpochChanged(nextEpoch)
        }
    }

    suspend fun <T> withAutoRefresh(block: suspend (AuthSession) -> T): T {
        val startEpoch = loginEpochRef.get()
        val current = getSession() ?: throw CancellationException("Signed out")
        return try {
            val result = block(current)
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated during request")
            }
            result
        } catch (e: HttpStatusException) {
            if (e.statusCode != 401) throw e
            var shouldClearSession = false
            val refreshed = try {
                authMutex.withLock {
                    if (getSession() == null || loginEpochRef.get() != startEpoch) {
                        throw CancellationException("Session invalidated before refresh")
                    }
                    val (savedAccess, savedRefresh) = withContext(ioDispatcher) {
                        readPersistedTokens()
                    }
                    if (getSession() == null || loginEpochRef.get() != startEpoch) {
                        throw CancellationException("Session invalidated during token read")
                    }
                    val latestBase = getSession() ?: current
                    val latest = latestBase.copy(
                        accessToken = savedAccess.ifBlank { latestBase.accessToken },
                        refreshToken = savedRefresh.ifBlank { latestBase.refreshToken },
                    )
                    if (latest.accessToken != current.accessToken && latest.accessToken.isNotBlank()) {
                        setSession(latest)
                        latest
                    } else if (latest.refreshToken.isBlank()) {
                        shouldClearSession = true
                        throw e
                    } else {
                        try {
                            val next = withContext(ioDispatcher) { refreshRemoteSession(latest) }
                            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                                throw CancellationException("Session invalidated during refresh")
                            }
                            val workspaceChanged = next.workspaceId.isNotBlank() &&
                                latest.workspaceId.isNotBlank() &&
                                next.workspaceId != latest.workspaceId
                            if (workspaceChanged) {
                                commitForcedWorkspaceFallbackLocked(next)
                                throw CancellationException("Workspace changed during token refresh")
                            }
                            persistSession(next)
                            next
                        } catch (refreshErr: HttpStatusException) {
                            if (refreshErr.statusCode == 401 && loginEpochRef.get() == startEpoch) {
                                shouldClearSession = true
                            }
                            throw refreshErr
                        }
                    }
                }
            } catch (refreshFailure: HttpStatusException) {
                // Auth mutex is now released; schedule async clearSession on rootScope and rethrow immediately
                // so any caller holding SharedOutboxSyncLock.mutex unwinds and releases it without deadlocking.
                if (shouldClearSession && loginEpochRef.get() == startEpoch) {
                    requestClearSession(revokeRemote = false, expectedEpoch = startEpoch)
                }
                throw refreshFailure
            }
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated after refresh")
            }
            val retried = block(refreshed)
            if (getSession() == null || loginEpochRef.get() != startEpoch) {
                throw CancellationException("Session invalidated during retried request")
            }
            retried
        }
    }
}
