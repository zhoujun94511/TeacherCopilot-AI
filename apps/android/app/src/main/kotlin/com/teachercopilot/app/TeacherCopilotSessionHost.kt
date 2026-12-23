package com.teachercopilot.app

import android.Manifest
import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Checklist
import androidx.compose.material.icons.rounded.Dashboard
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherCopilotSessionHost(
    activeSession: AuthSession,
    sessionKey: Triple<String, String, Int>,
    api: LiveBackendClient,
    db: LocalTeacherDatabase,
    prefs: SharedPreferences,
    authScope: CoroutineScope,
    rootScope: CoroutineScope,
    themePref: ThemePreference,
    onThemeChange: (ThemePreference) -> Unit,
    appLocale: AppLocale,
    onLocaleChange: (AppLocale) -> Unit,
    onPersistSession: suspend (AuthSession) -> Unit,
    onRequestClearSession: (Boolean) -> Unit,
    onSwitchWorkspace: (WorkspaceOption) -> Unit,
    onWithAutoRefresh: suspend (suspend (AuthSession) -> Any?) -> Any?,
    onUpdateSessionAfterPasswordChange: suspend (suspend (AuthSession) -> AuthSession) -> AuthSession,
) {
    val context = LocalContext.current
    val navTabs = remember(appLocale) {
        listOf(
            NavTab(AppI18n.s(R.string.tab_workbench), Icons.Rounded.Dashboard),
            NavTab(AppI18n.s(R.string.tab_classes), Icons.Rounded.Groups),
            NavTab(AppI18n.s(R.string.tab_ai), Icons.Rounded.AutoAwesome),
            NavTab(AppI18n.s(R.string.tab_tasks), Icons.Rounded.Checklist),
            NavTab(AppI18n.s(R.string.tab_profile), Icons.Rounded.Person),
        )
    }
    val snackbarHostState = remember(sessionKey) { SnackbarHostState() }
    val state = remember(sessionKey) {
        val preRestoredClassId = prefs.getString("tc_active_class_id", null)?.takeIf { it.isNotBlank() }
        TeacherAppState(
            api = api,
            db = db,
            scope = authScope,
            snackbarHostState = snackbarHostState,
            initialClasses = emptyList(),
            initialPendingOps = emptyList(),
            initialActiveClassId = preRestoredClassId,
        )
    }
    state.appLocale = appLocale
    state.themePref = themePref
    state.onThemeChangeFn = onThemeChange
    state.onLocaleChangeFn = onLocaleChange
    state.clearSessionFn = { revokeRemote ->
        state.cancelActiveAiStream(flushDraft = false)
        state.clearRollCallState()
        onRequestClearSession(revokeRemote)
    }
    state.switchWorkspaceFn = { target ->
        state.cancelActiveAiStream(flushDraft = false)
        state.clearRollCallState()
        onSwitchWorkspace(target)
    }
    state.withAutoRefreshFn = onWithAutoRefresh
    state.updateSessionAfterPasswordChangeFn = onUpdateSessionAfterPasswordChange

    with(state) {
        LaunchedEffect(sessionKey, activeSession.workspaces) {
            if (activeSession.workspaces.isNotEmpty()) {
                workspaces = activeSession.workspaces
                return@LaunchedEffect
            }
            try {
                val remoteWs = withAutoRefresh { s -> withCancellableIo { api.fetchWorkspaces(s) } }
                if (remoteWs.isNotEmpty()) workspaces = remoteWs
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                // Keep existing workspaces list on transient failure
            }
        }

        // Workspace-level notifications: decoupled from activeClassId so switching classes never re-fetches notifications.
        LaunchedEffect(sessionKey) {
            try {
                val notices = withAutoRefresh { s -> withCancellableIo { api.listNotifications(s) } }
                unreadNotificationCount = notices.count { !it.isRead }
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                // Keep existing unread count on transient failure
            }
        }

        LaunchedEffect(sessionKey, activeClassId) {
            val cid = activeClassId
            if (cid == null && classes.isEmpty()) return@LaunchedEffect
            try {
                val overview = withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, cid) } }
                if (activeClassId == cid) dashboardOverview = overview
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                // Keep existing dashboard overview on transient failure
            }
        }

        fun loadBitmapFromUri(uri: Uri?, target: PhotoTarget) {
            when (target) {
                PhotoTarget.AI_CHAT -> {
                    aiSelectedPhotoUri = uri
                    if (uri == null) setAiSelectedImage(null)
                }
                PhotoTarget.GRADING_STUDIO -> {
                    gradingSelectedPhotoUri = uri
                    if (uri == null) setGradingSelectedImage(null)
                }
            }
            if (uri != null) {
                scope.launch(Dispatchers.IO) {
                    val payload = runCatching { TcImageCompressor.compressUriUnder2Mb(context, uri) }.getOrNull()
                    withContext(Dispatchers.Main) {
                        val stillMatches = when (target) {
                            PhotoTarget.AI_CHAT -> aiSelectedPhotoUri == uri
                            PhotoTarget.GRADING_STUDIO -> gradingSelectedPhotoUri == uri
                        }
                        if (stillMatches) {
                            when (target) {
                                PhotoTarget.AI_CHAT -> setAiSelectedImage(payload)
                                PhotoTarget.GRADING_STUDIO -> setGradingSelectedImage(payload)
                            }
                        } else {
                            payload?.preview?.let { if (!it.isRecycled) it.recycle() }
                        }
                    }
                }
            }
        }

        val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
            loadBitmapFromUri(uri, activePhotoTarget)
        }

        var showInAppCamera by remember { mutableStateOf(false) }

        fun startCameraCapture() {
            showInAppCamera = true
        }

        val cameraPermissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) {
                startCameraCapture()
            } else {
                scope.launch {
                    val res = snackbarHostState.showSnackbar(
                        message = AppI18n.s(R.string.main_camera_permission_denied_you),
                        actionLabel = AppI18n.s(R.string.action_open_settings),
                        duration = SnackbarDuration.Long,
                    )
                    if (res == SnackbarResult.ActionPerformed) openAppSystemSettings(context)
                }
            }
        }

        fun launchCameraWithPermission(target: PhotoTarget) {
            activePhotoTarget = target
            val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
            if (granted) {
                startCameraCapture()
            } else {
                cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
            }
        }

        val voiceController = remember(sessionKey) { VoiceRecorderController(context.applicationContext, rootScope) }

        fun cancelFallbackAudioRecording() {
            isFallbackRecording = false
            voiceController.cancelAsync()
        }

        DisposableEffect(sessionKey) {
            onDispose {
                cancelFallbackAudioRecording()
                cancelActiveAiStream(flushDraft = false)
                clearRollCallState()
            }
        }

        fun stopAndUploadFallbackAudio() {
            isFallbackRecording = false
            isTranscribing = true
            scope.launch {
                val audioFile = voiceController.stopAndCaptureFile()
                if (audioFile == null) {
                    isTranscribing = false
                    return@launch
                }
                try {
                    val bytes = withContext(Dispatchers.IO) { audioFile.readBytes() }
                    val transcript = withAutoRefresh { s ->
                        withContext(Dispatchers.IO) { api.transcribeAudio(s, bytes, audioFile.name) }
                    }
                    isTranscribing = false
                    if (transcript.isNotBlank()) {
                        aiInput = if (aiInput.isBlank()) transcript else "$aiInput $transcript"
                        voiceInputMode = false
                    } else {
                        snackbarHostState.showSnackbar(AppI18n.s(R.string.main_no_speech_detected_please))
                    }
                } catch (ce: CancellationException) {
                    throw ce
                } catch (e: Exception) {
                    isTranscribing = false
                    snackbarHostState.showSnackbar(
                        AppI18n.s(R.string.main_transcription_failed) + toTeacherErrorMessage(context, e, R.string.main_check_asr_service),
                    )
                } finally {
                    isTranscribing = false
                    withContext(NonCancellable + Dispatchers.IO) { runCatching { audioFile.delete() } }
                }
            }
        }

        val maxVoiceSeconds = 60
        LaunchedEffect(isFallbackRecording) {
            if (isFallbackRecording) {
                recordingSeconds = 0
                while (isFallbackRecording) {
                    kotlinx.coroutines.delay(1000)
                    if (!isFallbackRecording) break
                    recordingSeconds += 1
                    if (recordingSeconds >= maxVoiceSeconds) {
                        stopAndUploadFallbackAudio()
                        scope.launch {
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.voice_max_duration_reached))
                        }
                        break
                    }
                }
            }
        }

        fun startFallbackAudioRecording() {
            scope.launch {
                val started = voiceController.start()
                if (started) {
                    isFallbackRecording = true
                } else {
                    snackbarHostState.showSnackbar(AppI18n.s(R.string.main_unable_to_start_microphone))
                }
            }
        }

        val audioPermissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) {
                startFallbackAudioRecording()
            } else {
                scope.launch {
                    val res = snackbarHostState.showSnackbar(
                        message = AppI18n.s(R.string.main_microphone_permission_denied),
                        actionLabel = AppI18n.s(R.string.action_open_settings),
                        duration = SnackbarDuration.Long,
                    )
                    if (res == SnackbarResult.ActionPerformed) openAppSystemSettings(context)
                }
            }
        }

        fun launchVoiceInput() {
            if (isTranscribing) return
            if (isFallbackRecording) {
                stopAndUploadFallbackAudio()
                return
            }
            val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) ==
                PackageManager.PERMISSION_GRANTED
            if (granted) {
                startFallbackAudioRecording()
            } else {
                audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
            }
        }

        val classLoadSeqRef = remember(sessionKey) { AtomicLong(0L) }
        val activeClassLoadJobRef = remember(sessionKey) { AtomicReference<Job?>(null) }

        suspend fun loadStudentsForClass(cid: String) {
            val seq = classLoadSeqRef.incrementAndGet()
            val myJob = currentCoroutineContext()[Job]
            activeClassLoadJobRef.getAndSet(myJob)?.takeIf { it !== myJob }?.cancel()
            if (activeClassId != cid) {
                clearClassScopedState()
            }
            activeClassId = cid
            leavesList = emptyList()
            prefs.edit().putString("tc_active_class_id", cid).apply()
            val cached = withContext(Dispatchers.IO) { runCatching { db.listStudents(cid) }.getOrDefault(emptyList()) }
            if (seq == classLoadSeqRef.get() && activeClassId == cid) {
                students = cached
            }
            try {
                val remoteStudents = withAutoRefresh { s -> withCancellableIo { api.listStudents(s, cid) } }
                withContext(Dispatchers.IO) { runCatching { db.replaceStudents(cid, remoteStudents) } }
                if (seq != classLoadSeqRef.get() || activeClassId != cid) return
                students = remoteStudents
                try {
                    val fetchedLeaves = withAutoRefresh { s -> withCancellableIo { api.listLeaves(s, cid) } }
                    if (seq == classLoadSeqRef.get() && activeClassId == cid) leavesList = fetchedLeaves
                } catch (ce: CancellationException) {
                    throw ce
                } catch (_: Exception) {
                    // Keep existing leavesList on transient error
                }
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                // Local cache already applied above
            }
        }

        val refreshSeqRef = remember(sessionKey) { AtomicLong(0L) }

        suspend fun refreshFromServerInternal(): Int? {
            val seq = refreshSeqRef.incrementAndGet()
            val classSeqAtStart = classLoadSeqRef.get()
            try {
                val remoteClasses = withAutoRefresh { s -> withCancellableIo { api.listClasses(s) } }
                if (seq != refreshSeqRef.get()) return null
                withContext(Dispatchers.IO) { runCatching { db.replaceClasses(remoteClasses) } }
                classes = remoteClasses
                val savedCid = prefs.getString("tc_active_class_id", null)
                val hadActive = (activeClassId ?: savedCid)?.takeIf { id -> remoteClasses.any { it.id == id } }
                val hasServerStudentCounts = remoteClasses.any { it.studentCount != null }
                val preferredNonEmptyId = if (hadActive == null && hasServerStudentCounts) {
                    remoteClasses.firstOrNull { (it.studentCount ?: 0) > 0 }?.id
                } else {
                    null
                }
                val initialId = hadActive ?: preferredNonEmptyId ?: remoteClasses.firstOrNull()?.id
                if (initialId != null && classLoadSeqRef.get() == classSeqAtStart) {
                    var resolvedId: String = initialId
                    var remoteStudents = withAutoRefresh { s -> withCancellableIo { api.listStudents(s, initialId) } }
                    // Only fall back to probing remaining classes if backend did not provide student_count
                    if (hadActive == null && !hasServerStudentCounts && remoteStudents.isEmpty() && remoteClasses.size > 1) {
                        for (candidate in remoteClasses.drop(1)) {
                            val list = try {
                                withAutoRefresh { s -> withCancellableIo { api.listStudents(s, candidate.id) } }
                            } catch (ce: CancellationException) {
                                throw ce
                            } catch (_: Exception) {
                                emptyList()
                            }
                            if (list.isNotEmpty()) {
                                resolvedId = candidate.id
                                remoteStudents = list
                                break
                            }
                        }
                    }
                    if (seq != refreshSeqRef.get()) return null
                    withContext(Dispatchers.IO) { runCatching { db.replaceStudents(resolvedId, remoteStudents) } }
                    if (classLoadSeqRef.get() == classSeqAtStart) {
                        if (activeClassId != resolvedId) {
                            clearClassScopedState()
                        }
                        activeClassId = resolvedId
                        prefs.edit().putString("tc_active_class_id", resolvedId).apply()
                        students = remoteStudents
                        try {
                            val fetchedLeaves = withAutoRefresh { s -> withCancellableIo { api.listLeaves(s, resolvedId) } }
                            if (activeClassId == resolvedId) leavesList = fetchedLeaves
                        } catch (ce: CancellationException) {
                            throw ce
                        } catch (_: Exception) {
                            // Keep existing leavesList on transient error
                        }
                    }
                } else if (initialId == null && classLoadSeqRef.get() == classSeqAtStart) {
                    clearClassScopedState()
                    activeClassId = null
                    students = emptyList()
                }
                val (curPending, curRejected, localConflictCount) = withContext(Dispatchers.IO) {
                    Triple(
                        runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()),
                        runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList()),
                        runCatching { db.countConflictOutbox() }.getOrDefault(0),
                    )
                }
                pendingOps = curPending
                rejectedOps = curRejected
                val openConflicts: Int? = try {
                    withAutoRefresh { s -> withCancellableIo { api.fetchSyncOpenConflicts(s) } }
                } catch (ce: CancellationException) {
                    throw ce
                } catch (_: Exception) {
                    null
                }
                if (openConflicts != null && openConflicts == 0) {
                    withContext(Dispatchers.IO) { runCatching { db.purgeResolvedConflictOutboxRows(emptySet()) } }
                }
                syncState = resolveRunSyncState(
                    pullFailed = false,
                    openConflicts = openConflicts,
                    pushConflictCount = 0,
                    localConflictCount = localConflictCount,
                    hasRejected = curRejected.isNotEmpty(),
                    hasPending = curPending.isNotEmpty(),
                    hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(curPending),
                )
                return openConflicts
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                if (seq != refreshSeqRef.get()) return null
                val (cachedClasses, localConflictCount) = withContext(Dispatchers.IO) {
                    runCatching { db.listClasses() }.getOrDefault(emptyList()) to
                        runCatching { db.countConflictOutbox() }.getOrDefault(0)
                }
                classes = cachedClasses
                val targetId = activeClassId ?: cachedClasses.firstOrNull()?.id
                if (targetId != null && classLoadSeqRef.get() == classSeqAtStart) {
                    activeClassId = targetId
                    students = withContext(Dispatchers.IO) { runCatching { db.listStudents(targetId) }.getOrDefault(emptyList()) }
                }
                syncState = if (localConflictCount > 0) SyncState.CONFLICT else SyncState.OFFLINE
                return null
            }
        }

        suspend fun refreshFromServer() {
            refreshFromServerInternal()
        }

        suspend fun runSyncNow(forceRefresh: Boolean = false) {
            SharedOutboxSyncLock.mutex.withLock {
                val (allPending, initialEligible) = withContext(Dispatchers.IO) {
                    runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()) to
                        runCatching { db.listEligibleOutboxForSync() }.getOrDefault(emptyList())
                }
                pendingOps = allPending
                isSyncing = true
                syncState = SyncState.SYNCING
                var lastAttemptedIds = initialEligible.map { it.operationId }
                try {
                    val outcome = if (initialEligible.isNotEmpty()) {
                        withAutoRefresh { s ->
                            withCancellableIo {
                                // Dynamically re-read eligible outbox on 401 retry so already-synced chunks are never re-pushed
                                val remaining = runCatching { db.listEligibleOutboxForSync() }.getOrDefault(emptyList())
                                lastAttemptedIds = remaining.map { it.operationId }
                                if (remaining.isEmpty()) {
                                    LiveBackendClient.SyncPushOutcome(emptyList(), emptyList(), emptyList())
                                } else {
                                    api.pushOutbox(s, remaining) { chunkOutcome ->
                                        runCatching { db.applyOutboxChunkOutcome(chunkOutcome) }
                                    }
                                }
                            }
                        }
                    } else {
                        LiveBackendClient.SyncPushOutcome(emptyList(), emptyList(), emptyList())
                    }
                    val cur = prefs.getLong("sync_cursor", 0L)
                    var pullFailed = false
                    val pullResult = try {
                        withAutoRefresh { s -> withCancellableIo { api.pullSyncChanges(s, cur) } }
                    } catch (ce: CancellationException) {
                        throw ce
                    } catch (_: Exception) {
                        pullFailed = true
                        PullSyncResult(cur, emptyList())
                    }
                    if (pullResult.nextCursor > cur) {
                        prefs.edit().putLong("sync_cursor", pullResult.nextCursor).apply()
                    }
                    var openConflicts: Int? = null
                    val didRefresh = forceRefresh || pullResult.changes.isNotEmpty() || (initialEligible.isEmpty() && !pullFailed)
                    if (didRefresh) {
                        openConflicts = refreshFromServerInternal()
                    }
                    val (nextPending, nextRejected, localConflictCount) = withContext(Dispatchers.IO) {
                        Triple(
                            runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()),
                            runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList()),
                            runCatching { db.countConflictOutbox() }.getOrDefault(0),
                        )
                    }
                    pendingOps = nextPending
                    rejectedOps = nextRejected
                    OutboxBackoffPolicy.nextDeferredRetryDelayMs(nextPending, System.currentTimeMillis())?.let { delayMs ->
                        OutboxSyncWorker.enqueueDelayed(context, delayMs)
                    }
                    if (!didRefresh) {
                        openConflicts = try {
                            withAutoRefresh { s -> withCancellableIo { api.fetchSyncOpenConflicts(s) } }
                        } catch (ce: CancellationException) {
                            throw ce
                        } catch (_: Exception) {
                            null
                        }
                        if (openConflicts != null && openConflicts == 0) {
                            withContext(Dispatchers.IO) { runCatching { db.purgeResolvedConflictOutboxRows(emptySet()) } }
                        }
                    }
                    syncState = resolveRunSyncState(
                        pullFailed = pullFailed,
                        openConflicts = openConflicts,
                        pushConflictCount = outcome.conflictIds.size,
                        localConflictCount = localConflictCount,
                        hasRejected = nextRejected.isNotEmpty() || outcome.rejectedIds.isNotEmpty(),
                        hasPending = nextPending.isNotEmpty(),
                        hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(nextPending),
                    )
                } catch (ce: CancellationException) {
                    throw ce
                } catch (err: Exception) {
                    if (lastAttemptedIds.isNotEmpty() && (err !is HttpStatusException || err.statusCode != 401)) {
                        val friendlyErr = toTeacherErrorMessage(context, err, R.string.err_sync_failed)
                        withContext(Dispatchers.IO) {
                            runCatching { db.recordOutboxPushFailure(lastAttemptedIds, friendlyErr) }
                        }
                    }
                    val (remPending, remRejected) = withContext(Dispatchers.IO) {
                        runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()) to
                            runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList())
                    }
                    pendingOps = remPending
                    rejectedOps = remRejected
                    OutboxBackoffPolicy.nextDeferredRetryDelayMs(remPending, System.currentTimeMillis())?.let { delayMs ->
                        OutboxSyncWorker.enqueueDelayed(context, delayMs)
                    }
                    syncState = SyncState.FAILED
                } finally {
                    isSyncing = false
                }
            }
        }

        // Sequential cold-start preload -> periodic schedule -> auto-push pending outbox / server refresh.
        LaunchedEffect(sessionKey) {
            val (cachedClasses, cachedPending, cachedRejected) = withContext(Dispatchers.IO) {
                Triple(
                    runCatching { db.listClasses() }.getOrDefault(emptyList()),
                    runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()),
                    runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList()),
                )
            }
            if (classes.isEmpty()) classes = cachedClasses
            if (pendingOps.isEmpty()) pendingOps = cachedPending
            rejectedOps = cachedRejected
            OutboxSyncWorker.schedulePeriodic(context)
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            val isOnline = runCatching { cm?.activeNetwork != null }.getOrDefault(true)
            if (cachedPending.isNotEmpty() && isOnline) {
                runSyncNow(forceRefresh = true)
                if (students.isEmpty()) {
                    val targetId = activeClassId ?: classes.firstOrNull()?.id
                    if (targetId != null) {
                        activeClassId = targetId
                        students = withContext(Dispatchers.IO) { runCatching { db.listStudents(targetId) }.getOrDefault(emptyList()) }
                    }
                }
            } else {
                refreshFromServerInternal()
            }
        }

        // Reload foreground Outbox state immediately whenever OutboxSyncWorker mutates SQLite in the background.
        LaunchedEffect(sessionKey) {
            OutboxSyncEvents.onOutboxUpdated.collect { event ->
                val (curPending, curRejected, localConflictCount) = withContext(Dispatchers.IO) {
                    Triple(
                        runCatching { db.listPendingOutbox() }.getOrDefault(emptyList()),
                        runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList()),
                        runCatching { db.countConflictOutbox() }.getOrDefault(0),
                    )
                }
                pendingOps = curPending
                rejectedOps = curRejected
                if (!isSyncing) {
                    val hasConflict = if (event.hasConflicts) {
                        true
                    } else if (syncState == SyncState.CONFLICT || localConflictCount > 0 || syncConflicts.isNotEmpty()) {
                        try {
                            val remoteOpen = withAutoRefresh { s -> withContext(Dispatchers.IO) { api.fetchSyncOpenConflicts(s) } }
                            if (remoteOpen == 0) {
                                withContext(Dispatchers.IO) { runCatching { db.purgeResolvedConflictOutboxRows(emptySet()) } }
                            }
                            remoteOpen > 0
                        } catch (ce: CancellationException) {
                            throw ce
                        } catch (_: Exception) {
                            syncState == SyncState.CONFLICT || localConflictCount > 0 || syncConflicts.isNotEmpty()
                        }
                    } else {
                        false
                    }
                    syncState = resolveOutboxEventSyncState(
                        hasConflicts = hasConflict,
                        hasRejected = curRejected.isNotEmpty(),
                        hasPending = curPending.isNotEmpty(),
                        hasExhaustedFailed = OutboxBackoffPolicy.hasExhaustedFailed(curPending),
                    )
                }
            }
        }

        // System-level default network listener: distinguishes real offline recovery from initial registration.
        DisposableEffect(context, sessionKey) {
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            val wasOffline = AtomicBoolean(runCatching { cm?.activeNetwork == null }.getOrDefault(false))
            val callback = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    if (!wasOffline.getAndSet(false)) return
                    scope.launch(Dispatchers.Main) {
                        runSyncNow()
                    }
                }

                override fun onLost(network: Network) {
                    val hasActiveNetwork = runCatching { cm?.activeNetwork != null }.getOrDefault(false)
                    if (!hasActiveNetwork) {
                        wasOffline.set(true)
                        scope.launch(Dispatchers.Main) {
                            syncState = SyncState.OFFLINE
                        }
                    }
                }
            }
            runCatching { cm?.registerDefaultNetworkCallback(callback) }
            onDispose {
                runCatching { cm?.unregisterNetworkCallback(callback) }
            }
        }

        val todayLabel = remember(appLocale) {
            if (appLocale == AppLocale.EN) {
                SimpleDateFormat("EEE, MMM d", Locale.US).format(Date())
            } else {
                SimpleDateFormat("M月d日 EEEE", Locale.CHINA).format(Date())
            }
        }
        currentSession = activeSession
        todayShort = todayLabel
        persistSessionFn = onPersistSession
        runSyncNowFn = { force -> runSyncNow(forceRefresh = force) }
        refreshFromServerFn = ::refreshFromServer
        loadStudentsForClassFn = ::loadStudentsForClass
        launchCameraFn = ::launchCameraWithPermission
        launchVoiceFn = ::launchVoiceInput
        cancelFallbackAudioFn = ::cancelFallbackAudioRecording
        stopAndUploadFallbackAudioFn = ::stopAndUploadFallbackAudio
        launchPhotoPickerFn = { target, req ->
            activePhotoTarget = target
            photoPicker.launch(req)
        }

        TeacherCopilotShell(
            navTabs = navTabs,
            themePref = themePref,
            showInAppCamera = showInAppCamera,
            onCloseInAppCamera = { showInAppCamera = false },
        )
    }
}

internal fun resolveOutboxEventSyncState(
    hasConflicts: Boolean,
    hasRejected: Boolean,
    hasPending: Boolean,
    hasExhaustedFailed: Boolean = false,
): SyncState = when {
    hasConflicts -> SyncState.CONFLICT
    hasRejected || hasExhaustedFailed -> SyncState.FAILED
    hasPending -> SyncState.PENDING
    else -> SyncState.SYNCED
}

internal fun resolveRunSyncState(
    pullFailed: Boolean,
    openConflicts: Int?,
    pushConflictCount: Int,
    localConflictCount: Int,
    hasRejected: Boolean,
    hasPending: Boolean,
    hasExhaustedFailed: Boolean = false,
): SyncState = when {
    (openConflicts != null && openConflicts > 0) ||
        pushConflictCount > 0 ||
        (openConflicts == null && localConflictCount > 0) -> SyncState.CONFLICT
    pullFailed && openConflicts == null -> SyncState.OFFLINE
    hasRejected || hasExhaustedFailed -> SyncState.FAILED
    hasPending -> SyncState.PENDING
    openConflicts == null -> SyncState.OFFLINE
    pullFailed -> SyncState.FAILED
    else -> SyncState.SYNCED
}
