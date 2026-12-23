package com.teachercopilot.app

import android.content.Intent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.StudentProfileDetailScreen(studentId: String) {
    val ctx = LocalContext.current
    var showAddGuardian by remember { mutableStateOf(false) }
    var guardianName by remember { mutableStateOf("") }
    var guardianRelation by remember { mutableStateOf("") }
    var guardianPhone by remember { mutableStateOf("") }
    var savingGuardian by remember { mutableStateOf(false) }
    var quickAwarding by remember(studentId) { mutableStateOf(false) }
    var deleteGuardianTarget by remember { mutableStateOf<GuardianContact?>(null) }
    var deletingGuardian by remember { mutableStateOf(false) }
    var profileError by remember(studentId) { mutableStateOf<String?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadProfile(targetId: String = studentId) {
        val seq = loadSeqRef.incrementAndGet()
        profileLoading = true
        profileError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.fetchStudentProfile(s, targetId) } }
            if (seq == loadSeqRef.get() && targetId == studentId) {
                studentProfile = fetched
                profileError = null
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get() && targetId == studentId) {
                profileError = toTeacherErrorMessage(ctx, e, R.string.profile_load_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) {
                profileLoading = false
            }
        }
    }

    LaunchedEffect(studentId) {
        studentProfile = null
        reloadProfile(studentId)
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = studentProfile?.name?.takeIf { it.isNotBlank() } ?: AppI18n.s(R.string.dash_profiles),
                subtitle = activeClassName,
                onBack = { navigateBack() },
                actions = {
                    var sharingReport by remember(studentId) { mutableStateOf(false) }
                    IconButton(
                        enabled = !sharingReport,
                        onClick = {
                            if (sharingReport) return@IconButton
                            sharingReport = true
                            scope.launch {
                                try {
                                    suspendRunCatching {
                                        withAutoRefresh { s ->
                                            withCancellableIo { api.createStudentReportCardShare(s, studentId) }
                                        }
                                    }.onSuccess { url ->
                                        val stuName = studentProfile?.name ?: ""
                                        val sendIntent = Intent(Intent.ACTION_SEND).apply {
                                            type = "text/plain"
                                            putExtra(Intent.EXTRA_SUBJECT, AppI18n.s(R.string.report_card_share_subject, stuName))
                                            putExtra(Intent.EXTRA_TEXT, url)
                                        }
                                        val chooser = Intent.createChooser(sendIntent, AppI18n.s(R.string.report_card_share))
                                        if (ctx !is android.app.Activity) {
                                            chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                        }
                                        runCatching { ctx.startActivity(chooser) }
                                    }.onFailure { err ->
                                        snackbarHostState.showSnackbar(
                                            toTeacherErrorMessage(ctx, err, R.string.err_generic_retry),
                                        )
                                    }
                                } finally {
                                    sharingReport = false
                                }
                            }
                        },
                    ) {
                        Icon(Icons.Rounded.Share, contentDescription = AppI18n.s(R.string.report_card_share))
                    }
                    TextButton(onClick = { showAddGuardian = true }) {
                        Text(AppI18n.s(R.string.guardian_add), fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    }
                },
            )
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            StudentProfileSheetContent(
                profile = studentProfile,
                loading = profileLoading,
                error = profileError,
                quickAwarding = quickAwarding,
                onRetry = { scope.launch { reloadProfile(studentId) } },
                onQuickPoints = { sid ->
                    selectedPointStudentId = sid
                    navigateTo(AppRoutes.POINTS)
                },
                onInlineAwardPoints = { delta, reason ->
                    val cid = activeClassId ?: return@StudentProfileSheetContent
                    if (quickAwarding) return@StudentProfileSheetContent
                    quickAwarding = true
                    scope.launch {
                        try {
                            suspendRunCatching {
                                withAutoRefresh { s ->
                                    withCancellableIo { api.awardPoints(s, cid, studentId, delta, reason) }
                                }
                                reloadProfile(studentId)
                            }.onSuccess {
                                val sign = if (delta > 0) "+$delta" else "$delta"
                                snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_points_recorded, sign))
                            }.onFailure { err ->
                                if (isOfflineRetryableError(err)) {
                                    val saved = withContext(Dispatchers.IO) {
                                        runCatching {
                                            db.enqueueOutboxBatch(
                                                listOf(
                                                    PersistedOutboxOp(
                                                        operationId = UUID.randomUUID().toString(),
                                                        entityType = "point_record",
                                                        entityId = UUID.randomUUID().toString(),
                                                        operationType = "create",
                                                        payloadJson = JSONObject().apply {
                                                            put("class_id", cid)
                                                            put("student_id", studentId)
                                                            put("delta", delta)
                                                            put("reason", reason)
                                                        }.toString(),
                                                        baseVersion = 0,
                                                        status = "pending",
                                                    ),
                                                ),
                                            )
                                            db.listPendingOutbox()
                                        }
                                    }
                                    saved.onSuccess { updated ->
                                        pendingOps = updated
                                        syncState = SyncState.PENDING
                                        OutboxSyncWorker.enqueueImmediate(ctx)
                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.offline_saved_outbox))
                                    }.onFailure { dbErr ->
                                        snackbarHostState.showSnackbar(
                                            toTeacherErrorMessage(ctx, dbErr, R.string.sheet_failed_to_record_points),
                                        )
                                    }
                                } else {
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(ctx, err, R.string.sheet_failed_to_record_points),
                                    )
                                }
                            }
                        } finally {
                            quickAwarding = false
                        }
                    }
                },
                onDeleteGuardian = { g ->
                    if (g.id.isNotBlank()) deleteGuardianTarget = g
                },
            )
        }
    }

    deleteGuardianTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { if (!deletingGuardian) deleteGuardianTarget = null },
            title = { Text(AppI18n.s(R.string.guardian_delete_title)) },
            text = { Text(AppI18n.s(R.string.guardian_delete_body, target.name)) },
            confirmButton = {
                Button(
                    enabled = !deletingGuardian,
                    onClick = {
                        if (deletingGuardian) return@Button
                        deletingGuardian = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.deleteGuardian(s, target.id) }
                                    }
                                    reloadProfile(studentId)
                                }.onSuccess {
                                    deleteGuardianTarget = null
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.guardian_deleted_toast))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(ctx, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                deletingGuardian = false
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_delete))
                }
            },
            dismissButton = {
                TextButton(enabled = !deletingGuardian, onClick = { deleteGuardianTarget = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    if (showAddGuardian) {
        AlertDialog(
            onDismissRequest = { if (!savingGuardian) showAddGuardian = false },
            title = { Text(AppI18n.s(R.string.guardian_add)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = guardianName,
                        onValueChange = { guardianName = it },
                        label = { Text(AppI18n.s(R.string.guardian_name)) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = guardianRelation,
                        onValueChange = { guardianRelation = it },
                        label = { Text(AppI18n.s(R.string.guardian_relation)) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = guardianPhone,
                        onValueChange = { guardianPhone = it },
                        label = { Text(AppI18n.s(R.string.guardian_phone)) },
                        isError = guardianPhone.isBlank() && (guardianName.isNotBlank() || guardianRelation.isNotBlank()),
                        supportingText = if (guardianPhone.isBlank() && (guardianName.isNotBlank() || guardianRelation.isNotBlank())) {
                            { Text(AppI18n.s(R.string.guardian_phone_required)) }
                        } else null,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = !savingGuardian && guardianName.isNotBlank() && guardianRelation.isNotBlank() && guardianPhone.trim().isNotEmpty(),
                    onClick = {
                        if (savingGuardian) return@Button
                        savingGuardian = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo {
                                            api.addGuardian(s, studentId, guardianName.trim(), guardianRelation.trim(), guardianPhone.trim())
                                        }
                                    }
                                }.onSuccess {
                                    guardianName = ""
                                    guardianRelation = ""
                                    guardianPhone = ""
                                    showAddGuardian = false
                                    reloadProfile(studentId)
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.guardian_saved))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(ctx, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                savingGuardian = false
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.guardian_add))
                }
            },
            dismissButton = {
                TextButton(enabled = !savingGuardian, onClick = { showAddGuardian = false }) {
                    Text(AppI18n.s(R.string.ai_cancel))
                }
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.SyncConflictsDetailScreen() {
    val context = LocalContext.current
    var refreshing by remember { mutableStateOf(false) }
    var resolvingConflictId by remember { mutableStateOf<String?>(null) }
    var discardingIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    var confirmDiscardOp by remember { mutableStateOf<PersistedOutboxOp?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadConflicts() {
        val seq = loadSeqRef.incrementAndGet()
        refreshing = true
        try {
            val curRejected = withContext(Dispatchers.IO) {
                runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList())
            }
            if (seq == loadSeqRef.get()) rejectedOps = curRejected
            val fetched = try {
                withAutoRefresh { s -> withCancellableIo { api.listSyncConflicts(s) } }
            } catch (ce: CancellationException) {
                throw ce
            } catch (_: Exception) {
                null
            }
            if (seq == loadSeqRef.get() && fetched != null) syncConflicts = fetched
        } finally {
            if (seq == loadSeqRef.get()) refreshing = false
        }
    }

    fun triggerManualSyncAndReload(resetBackoff: Boolean = false) {
        if (isSyncing || refreshing) return
        refreshing = true
        scope.launch {
            try {
                if (resetBackoff) {
                    withContext(Dispatchers.IO) { runCatching { db.resetOutboxBackoffForManualRetry() } }
                }
                runSyncNow()
                reloadConflicts()
            } finally {
                refreshing = false
            }
        }
    }

    LaunchedEffect(Unit) { reloadConflicts() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.profile_offline_cache),
                subtitle = syncShortLabel,
                onBack = { navigateBack() },
                actions = {
                    IconButton(
                        enabled = !isSyncing && !refreshing,
                        onClick = { triggerManualSyncAndReload(resetBackoff = true) },
                    ) {
                        Icon(Icons.Rounded.Refresh, contentDescription = AppI18n.s(R.string.action_refresh))
                    }
                },
            )
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = { triggerManualSyncAndReload(resetBackoff = true) },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            SyncConflictsSheetContent(
                pendingCount = pendingOps.size,
                conflicts = syncConflicts,
                rejectedOps = rejectedOps,
                resolvingConflictId = resolvingConflictId,
                onRetrySync = { triggerManualSyncAndReload(resetBackoff = true) },
                onDiscardRejected = { opId ->
                    val found = rejectedOps.firstOrNull { it.operationId == opId }
                    if (found != null && opId !in discardingIds) {
                        confirmDiscardOp = found
                    }
                },
                onResolveConflict = { cid, strategy ->
                    if (resolvingConflictId != null) return@SyncConflictsSheetContent
                    resolvingConflictId = cid
                    scope.launch {
                        try {
                            suspendRunCatching {
                                withAutoRefresh { s -> withCancellableIo { api.resolveSyncConflict(s, cid, strategy) } }
                            }.onSuccess {
                                // Remove resolved conflict locally BEFORE reloadConflicts() and always purge its local outbox row
                                val localRemaining = syncConflicts.filterNot { it.id == cid }
                                syncConflicts = localRemaining
                                val beforeKeys = extractOpenConflictKeepKeys(localRemaining)
                                withContext(Dispatchers.IO) {
                                    runCatching {
                                        db.purgeResolvedConflictOutboxRows(
                                            keepingEntityIds = beforeKeys.entityIds,
                                            keepingOperationIds = beforeKeys.operationIds,
                                            keepingCompositeKeys = beforeKeys.compositeKeys,
                                        )
                                    }
                                }
                                suspendRunCatching { reloadConflicts() }.onSuccess {
                                    val authKeys = extractOpenConflictKeepKeys(syncConflicts)
                                    withContext(Dispatchers.IO) {
                                        runCatching {
                                            db.purgeResolvedConflictOutboxRows(
                                                keepingEntityIds = authKeys.entityIds,
                                                keepingOperationIds = authKeys.operationIds,
                                                keepingCompositeKeys = authKeys.compositeKeys,
                                            )
                                        }
                                    }
                                }
                                if (syncConflicts.isEmpty() && rejectedOps.isEmpty()) {
                                    syncState = when {
                                        OutboxBackoffPolicy.hasExhaustedFailed(pendingOps) -> SyncState.FAILED
                                        pendingOps.isNotEmpty() -> SyncState.PENDING
                                        else -> SyncState.SYNCED
                                    }
                                }
                                snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_conflict_resolved))
                            }.onFailure { err ->
                                snackbarHostState.showSnackbar(
                                    toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                )
                            }
                        } finally {
                            resolvingConflictId = null
                        }
                    }
                },
            )
        }
    }

    confirmDiscardOp?.let { targetOp ->
        val label = "${localizedEntityType(targetOp.entityType)} · ${localizedOperationType(targetOp.operationType)}"
        AlertDialog(
            onDismissRequest = { confirmDiscardOp = null },
            title = { Text(AppI18n.s(R.string.sync_discard_confirm_title)) },
            text = { Text(AppI18n.s(R.string.sync_discard_confirm_body, label)) },
            confirmButton = {
                Button(
                    enabled = targetOp.operationId !in discardingIds,
                    onClick = {
                        val opId = targetOp.operationId
                        confirmDiscardOp = null
                        if (opId in discardingIds) return@Button
                        discardingIds = discardingIds + opId
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { runCatching { db.deleteOutboxOp(opId) } }
                                val nextRejected = withContext(Dispatchers.IO) {
                                    runCatching { db.listRejectedOutbox() }.getOrDefault(emptyList())
                                }
                                rejectedOps = nextRejected
                                if (syncConflicts.isEmpty() && nextRejected.isEmpty()) {
                                    syncState = when {
                                        OutboxBackoffPolicy.hasExhaustedFailed(pendingOps) -> SyncState.FAILED
                                        pendingOps.isNotEmpty() -> SyncState.PENDING
                                        else -> SyncState.SYNCED
                                    }
                                }
                            } finally {
                                discardingIds = discardingIds - opId
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.sync_discard_op))
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmDiscardOp = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}
