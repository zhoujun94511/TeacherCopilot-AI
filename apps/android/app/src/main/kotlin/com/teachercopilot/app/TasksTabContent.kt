package com.teachercopilot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Sync
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicLong

/**
 * Production Material 3 Grading & Tasks screen (unified list grammar):
 * - Single ExtendedFAB for Scan Paper (zero competing blue buttons on list rows)
 * - Grouped crisp white list container with whole-row tap -> full-screen GradingReviewDetailScreen
 * - Restrained tonal batch-adopt bar (no screaming mint-green + bright-blue banner)
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.TasksTabContent() {
    val semantic = TeacherTheme.semantic
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var taskFilter by remember { mutableStateOf("review") }
    var refreshing by remember { mutableStateOf(false) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var adoptingAll by remember { mutableStateOf(false) }
    var showBatchAdoptConfirm by remember { mutableStateOf(false) }
    var confirmCancelTask by remember { mutableStateOf<AiGradingTaskSummary?>(null) }
    var retryingTaskId by remember { mutableStateOf<String?>(null) }
    var cancellingTaskId by remember { mutableStateOf<String?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadTasks() {
        val seq = loadSeqRef.incrementAndGet()
        refreshing = true
        loadError = null
        try {
            gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
            if (seq == loadSeqRef.get()) loadError = null
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get()) {
                loadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) refreshing = false
        }
    }

    // Use Unit so exiting AnimatedContent transition never triggers a reverse GET /ai/tasks on tab leave.
    LaunchedEffect(Unit) { reloadTasks() }

    val hasInFlightTasks = gradingTasks.any { it.status == "queued" || it.status == "processing" || it.status == "running" }
    LaunchedEffect(lifecycleOwner, selectedTab, hasInFlightTasks) {
        if (selectedTab != 3 || !hasInFlightTasks) return@LaunchedEffect
        val backoffStepsMs = longArrayOf(4_000L, 8_000L, 16_000L, 30_000L)
        val maxPollAttempts = 90
        lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            var errorStreak = 0
            var attempts = 0
            while (attempts < maxPollAttempts) {
                val delayMs = backoffStepsMs[errorStreak.coerceAtMost(backoffStepsMs.lastIndex)]
                kotlinx.coroutines.delay(delayMs)
                attempts += 1
                try {
                    val refreshed = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                    errorStreak = 0
                    gradingTasks = refreshed
                    if (refreshed.none { it.status == "queued" || it.status == "processing" || it.status == "running" }) {
                        break
                    }
                } catch (ce: CancellationException) {
                    throw ce
                } catch (_: Exception) {
                    errorStreak = (errorStreak + 1).coerceAtMost(backoffStepsMs.lastIndex)
                }
            }
        }
    }

    val reviewTasks = gradingTasks.filter { it.status == "review_required" || it.status == "pending_review" }
    val activeTasks = gradingTasks.filter { it.status == "queued" || it.status == "running" || it.status == "processing" }
    val failedTasks = gradingTasks.filter { it.status == "failed" || it.status == "cancelled" }
    val doneTasks = gradingTasks.filter { it.status == "completed" || it.status == "adopted" }
    val greenCount = reviewTasks.count { it.triageTier == "green" }
    val displayedTasks = when (taskFilter) {
        "review" -> reviewTasks
        "active" -> activeTasks
        "failed" -> failedTasks
        "done" -> doneTasks
        else -> emptyList()
    }

    Box(modifier = Modifier.fillMaxSize()) {
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = {
                if (!refreshing) scope.launch { reloadTasks() }
            },
            modifier = Modifier.fillMaxSize(),
        ) {
            Column(modifier = Modifier.fillMaxSize()) {
                // 1. Feishu/DingTalk Clean Underline Tab Bar (pure white, 2dp active underline)
                Surface(
                    color = MaterialTheme.colorScheme.surface,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .horizontalScroll(rememberScrollState())
                                .padding(horizontal = 8.dp),
                        ) {
                            val filterItems = listOf(
                                "review" to AppI18n.s(R.string.tasks_review, reviewTasks.size),
                                "active" to AppI18n.s(R.string.tasks_running, activeTasks.size),
                                "failed" to AppI18n.s(R.string.tasks_failed, failedTasks.size),
                                "done" to AppI18n.s(R.string.tasks_done, doneTasks.size),
                                "offline" to AppI18n.s(R.string.tasks_offline, pendingOps.size),
                            )
                            filterItems.forEach { (key, label) ->
                                val selected = taskFilter == key
                                Column(
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                    verticalArrangement = Arrangement.Bottom,
                                    modifier = Modifier
                                        .heightIn(min = 48.dp)
                                        .clickable { taskFilter = key }
                                        .padding(start = 10.dp, end = 10.dp, top = 10.dp),
                                ) {
                                    Text(
                                        text = label,
                                        fontSize = 13.sp,
                                        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                        color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        softWrap = false,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Spacer(Modifier.height(8.dp))
                                    Box(
                                        modifier = Modifier
                                            .width(28.dp)
                                            .height(2.dp)
                                            .clip(RoundedCornerShape(1.dp))
                                            .background(if (selected) MaterialTheme.colorScheme.primary else androidx.compose.ui.graphics.Color.Transparent),
                                    )
                                }
                            }
                        }
                        HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)
                    }
                }

                LazyColumn(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 10.dp, bottom = 84.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {

                // 2. Restrained Tonal Batch Adopt Bar (when green-tier papers exist)
                if (taskFilter == "review" && greenCount > 0) {
                    item {
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    modifier = Modifier.weight(1f),
                                ) {
                                    Icon(
                                        Icons.Rounded.CheckCircle,
                                        contentDescription = null,
                                        tint = semantic.success,
                                        modifier = Modifier.size(20.dp),
                                    )
                                    Text(
                                        text = AppI18n.s(R.string.tasks_high_confidence_papers, greenCount),
                                        style = MaterialTheme.typography.bodyMedium,
                                        fontWeight = FontWeight.Medium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                    )
                                }
                                FilledTonalButton(
                                    enabled = !adoptingAll,
                                    onClick = { showBatchAdoptConfirm = true },
                                    shape = RoundedCornerShape(10.dp),
                                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 6.dp),
                                    modifier = Modifier.heightIn(min = 48.dp),
                                ) {
                                    Text(AppI18n.s(R.string.tasks_adopt_all), maxLines = 1, softWrap = false)
                                }
                            }
                        }
                    }
                }

                // 3. Content Area: Virtualized Offline Queue OR Virtualized Grading Task List
                if (taskFilter == "offline") {
                    if (pendingOps.isEmpty()) {
                        item(key = "offline_empty") {
                            TcEmptyState(
                                icon = Icons.Rounded.Sync,
                                title = AppI18n.s(R.string.tasks_all_records_synced),
                            )
                        }
                    } else {
                        itemsIndexed(pendingOps, key = { _, op -> op.operationId }) { idx, op ->
                            val itemShape = when {
                                pendingOps.size == 1 -> RoundedCornerShape(10.dp)
                                idx == 0 -> RoundedCornerShape(topStart = 10.dp, topEnd = 10.dp)
                                idx == pendingOps.lastIndex -> RoundedCornerShape(bottomStart = 10.dp, bottomEnd = 10.dp)
                                else -> RoundedCornerShape(0.dp)
                            }
                            Surface(
                                color = MaterialTheme.colorScheme.surfaceContainerLow,
                                shape = itemShape,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Column {
                                    val isExhausted = OutboxBackoffPolicy.isExhaustedFailed(op)
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .clickable(enabled = !isSyncing) {
                                                if (!isSyncing) {
                                                    scope.launch {
                                                        withContext(Dispatchers.IO) {
                                                            runCatching { db.resetOutboxBackoffForManualRetry() }
                                                        }
                                                        runSyncNow()
                                                    }
                                                }
                                            }
                                            .padding(horizontal = 16.dp, vertical = 14.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                                    ) {
                                        Icon(
                                            Icons.Rounded.Sync,
                                            contentDescription = null,
                                            tint = if (isExhausted) semantic.danger else semantic.warning,
                                            modifier = Modifier.size(20.dp),
                                        )
                                        Column(Modifier.weight(1f)) {
                                            Text(
                                                text = "${localizedEntityType(op.entityType)} · ${localizedOperationType(op.operationType)}",
                                                style = MaterialTheme.typography.bodyMedium,
                                                fontWeight = FontWeight.Medium,
                                            )
                                            Text(
                                                text = formatOutboxPayloadSummary(op.payloadJson),
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                maxLines = 2,
                                                overflow = TextOverflow.Ellipsis,
                                            )
                                            if (op.errorMessage.isNotBlank()) {
                                                Text(
                                                    text = AppI18n.s(
                                                        R.string.tasks_offline_error_fmt,
                                                        TeacherErrorMapper.sanitizeStoredErrorMessage(op.errorMessage, context),
                                                    ),
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = semantic.danger,
                                                    maxLines = 2,
                                                    overflow = TextOverflow.Ellipsis,
                                                )
                                            }
                                        }
                                        Text(
                                            text = if (isExhausted) AppI18n.s(R.string.sync_failed) else AppI18n.s(R.string.sync_pending),
                                            style = MaterialTheme.typography.labelMedium,
                                            color = if (isExhausted) semantic.danger else semantic.warning,
                                        )
                                    }
                                    if (idx < pendingOps.lastIndex) {
                                        HorizontalDivider(
                                            modifier = Modifier.padding(start = 56.dp),
                                            color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                                        )
                                    }
                                }
                            }
                        }
                    }
                } else if (loadError != null && gradingTasks.isEmpty()) {
                    item(key = "tasks_error") {
                        TcErrorState(
                            message = loadError.orEmpty(),
                            retryLabel = AppI18n.s(R.string.action_retry),
                            onRetry = { scope.launch { reloadTasks() } },
                        )
                    }
                } else if (displayedTasks.isEmpty()) {
                    item(key = "tasks_empty") {
                        TcEmptyState(
                            icon = Icons.Rounded.CameraAlt,
                            title = AppI18n.s(R.string.tasks_no_grading_tasks_here),
                        )
                    }
                } else {
                    itemsIndexed(displayedTasks, key = { _, t -> t.id }) { idx, t ->
                        val itemShape = when {
                            displayedTasks.size == 1 -> RoundedCornerShape(10.dp)
                            idx == 0 -> RoundedCornerShape(topStart = 10.dp, topEnd = 10.dp)
                            idx == displayedTasks.lastIndex -> RoundedCornerShape(bottomStart = 10.dp, bottomEnd = 10.dp)
                            else -> RoundedCornerShape(0.dp)
                        }
                        val needsReview = t.status == "review_required" || t.status == "pending_review"
                        val isInFlight = t.status == "queued" || t.status == "running" || t.status == "processing"
                        val isFailed = t.status == "failed" || t.status == "cancelled"
                        val isDone = t.status == "completed" || t.status == "adopted"
                        val canOpenDetail = needsReview || isFailed || isDone
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = itemShape,
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clickable(enabled = canOpenDetail) {
                                            if (canOpenDetail) {
                                                reviewingTask = t
                                                navigateTo(AppRoutes.gradingReview(t.id))
                                            }
                                        }
                                        .padding(horizontal = 16.dp, vertical = 14.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                                ) {
                                    Box(
                                        contentAlignment = Alignment.Center,
                                        modifier = Modifier
                                            .size(38.dp)
                                            .clip(CircleShape)
                                            .background(MaterialTheme.colorScheme.surfaceContainerHighest),
                                    ) {
                                        Text(
                                            text = t.studentName.take(1).ifBlank { AppI18n.s(R.string.tasks_p) },
                                            style = MaterialTheme.typography.titleSmall,
                                            fontWeight = FontWeight.SemiBold,
                                            color = MaterialTheme.colorScheme.onSurface,
                                        )
                                    }
                                    Column(
                                        modifier = Modifier.weight(1f),
                                        verticalArrangement = Arrangement.spacedBy(3.dp),
                                    ) {
                                        Text(
                                            text = "${t.examTitle} · ${t.studentName}",
                                            style = MaterialTheme.typography.bodyLarge,
                                            fontWeight = FontWeight.Medium,
                                            color = MaterialTheme.colorScheme.onSurface,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                        Row(
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            if (t.totalScore != null) {
                                                Text(
                                                    text = "${formatScore(t.totalScore)}/${formatScore(t.fullScore ?: 100.0)}",
                                                    fontSize = 13.sp,
                                                    fontWeight = FontWeight.SemiBold,
                                                    fontFamily = FontFamily.Monospace,
                                                    color = if (needsReview) MaterialTheme.colorScheme.primary else semantic.success,
                                                )
                                            }
                                            when {
                                                isFailed -> {
                                                    Text(
                                                        text = t.errorMessage?.takeIf { it.isNotBlank() }
                                                            ?: if (t.status == "cancelled") AppI18n.s(R.string.tasks_cancelled_status) else AppI18n.s(R.string.tasks_failed_status),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = semantic.danger,
                                                        maxLines = 1,
                                                        overflow = TextOverflow.Ellipsis,
                                                    )
                                                }
                                                needsReview && t.studentId == null -> {
                                                    Text(
                                                        text = AppI18n.s(R.string.grading_unassigned_student),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = semantic.warning,
                                                        fontWeight = FontWeight.Medium,
                                                    )
                                                }
                                                needsReview && t.lowConfidenceCount > 0 -> {
                                                    Text(
                                                        text = AppI18n.s(R.string.tasks_flagged, t.lowConfidenceCount),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = semantic.warning,
                                                        fontWeight = FontWeight.Medium,
                                                    )
                                                }
                                                needsReview && t.triageTier == "green" -> {
                                                    Text(
                                                        text = AppI18n.s(R.string.tasks_high_conf),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = semantic.success,
                                                        fontWeight = FontWeight.Medium,
                                                    )
                                                }
                                                needsReview -> {
                                                    Text(
                                                        text = AppI18n.s(R.string.tasks_review_2),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = semantic.warning,
                                                        fontWeight = FontWeight.Medium,
                                                    )
                                                }
                                                else -> {
                                                    Text(
                                                        text = if (t.status == "completed" || t.status == "adopted") AppI18n.s(R.string.tasks_adopted) else AppI18n.s(R.string.tasks_running_2),
                                                        style = MaterialTheme.typography.labelSmall,
                                                        color = if (t.status == "completed" || t.status == "adopted") semantic.success else MaterialTheme.colorScheme.onSurfaceVariant,
                                                    )
                                                }
                                            }
                                        }
                                    }
                                    if (isInFlight) {
                                        FilledTonalButton(
                                            enabled = cancellingTaskId != t.id,
                                            onClick = { confirmCancelTask = t },
                                            shape = RoundedCornerShape(10.dp),
                                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(AppI18n.s(R.string.tasks_cancel_btn), fontSize = 12.sp, maxLines = 1, softWrap = false)
                                        }
                                    } else if (isFailed) {
                                        FilledTonalButton(
                                            enabled = retryingTaskId != t.id,
                                            onClick = {
                                                if (retryingTaskId != null) return@FilledTonalButton
                                                retryingTaskId = t.id
                                                scope.launch {
                                                    try {
                                                        suspendRunCatching {
                                                            withAutoRefresh { s -> withCancellableIo { api.retryAiTask(s, t.id) } }
                                                            gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                                                        }.onSuccess {
                                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.tasks_retry_queued))
                                                        }.onFailure { err ->
                                                            snackbarHostState.showSnackbar(
                                                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                                            )
                                                        }
                                                    } finally {
                                                        retryingTaskId = null
                                                    }
                                                }
                                            },
                                            shape = RoundedCornerShape(10.dp),
                                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(AppI18n.s(R.string.action_retry), fontSize = 12.sp, maxLines = 1, softWrap = false)
                                        }
                                    } else if (canOpenDetail) {
                                        Icon(
                                            imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                                            contentDescription = null,
                                            tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                                            modifier = Modifier.size(20.dp),
                                        )
                                    }
                                }
                                if (idx < displayedTasks.lastIndex) {
                                    HorizontalDivider(
                                        modifier = Modifier.padding(start = 66.dp),
                                        color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                                    )
                                }
                            }
                        }
                    }
                }
            }
            }
        }

        // Single Material 3 Extended FAB for Scan Paper (replaces cluttered header button)
        ExtendedFloatingActionButton(
            onClick = { navigateTo(AppRoutes.GRADING_STUDIO) },
            icon = { Icon(Icons.Rounded.CameraAlt, contentDescription = null) },
            text = { Text(AppI18n.s(R.string.tasks_scan)) },
            shape = RoundedCornerShape(10.dp),
            containerColor = MaterialTheme.colorScheme.primary,
            contentColor = MaterialTheme.colorScheme.onPrimary,
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .padding(16.dp),
        )
    }

    if (showBatchAdoptConfirm) {
        AlertDialog(
            onDismissRequest = { if (!adoptingAll) showBatchAdoptConfirm = false },
            title = { Text(AppI18n.s(R.string.tasks_batch_adopt_confirm_title)) },
            text = { Text(AppI18n.s(R.string.tasks_batch_adopt_confirm_body, greenCount)) },
            confirmButton = {
                Button(
                    enabled = !adoptingAll,
                    onClick = {
                        showBatchAdoptConfirm = false
                        if (adoptingAll) return@Button
                        adoptingAll = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    val adopted = withAutoRefresh { s -> withCancellableIo { api.batchAdoptGreenTasks(s) } }
                                    gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                                    adopted
                                }.onSuccess { cnt ->
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.tasks_batch_adopted_papers, cnt))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                adoptingAll = false
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(enabled = !adoptingAll, onClick = { showBatchAdoptConfirm = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    confirmCancelTask?.let { target ->
        val taskLabel = "${target.examTitle} · ${target.studentName}"
        AlertDialog(
            onDismissRequest = { if (cancellingTaskId == null) confirmCancelTask = null },
            title = { Text(AppI18n.s(R.string.tasks_cancel_confirm_title)) },
            text = { Text(AppI18n.s(R.string.tasks_cancel_confirm_body, taskLabel)) },
            confirmButton = {
                Button(
                    enabled = cancellingTaskId == null,
                    onClick = {
                        confirmCancelTask = null
                        if (cancellingTaskId != null) return@Button
                        cancellingTaskId = target.id
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s -> withCancellableIo { api.cancelGradingTask(s, target.id) } }
                                    gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                                }.onSuccess {
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.tasks_cancelled_toast))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                cancellingTaskId = null
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(enabled = cancellingTaskId == null, onClick = { confirmCancelTask = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}
