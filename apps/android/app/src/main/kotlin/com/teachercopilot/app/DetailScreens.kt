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
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.EventBusy
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TcSkeletonList
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.util.concurrent.atomic.AtomicLong

/**
 * Full-screen Material 3 secondary detail screens (Leaves & Homework).
 * Points lives in PointsDetailScreen.kt; Evaluation in EvaluationDetailScreen.kt;
 * Profile & Sync Conflicts screens live in ProfileAndSyncDetailScreens.kt.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.LeavesDetailScreen() {
    val semantic = TeacherTheme.semantic
    val context = LocalContext.current
    var refreshing by remember { mutableStateOf(false) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var filter by remember { mutableStateOf("pending") }
    var busyLeaveIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    var rejectTarget by remember { mutableStateOf<LeaveSummary?>(null) }
    var rejectReason by remember { mutableStateOf("") }
    var showCreateDialog by remember { mutableStateOf(false) }
    var showCreateStudentPicker by remember { mutableStateOf(false) }
    var activeDatePickerTarget by remember { mutableStateOf<String?>(null) }
    var creatingLeave by remember { mutableStateOf(false) }
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var createStudentId by remember(activeStudents) { mutableStateOf(activeStudents.firstOrNull()?.id) }
    var createLeaveType by remember { mutableStateOf("sick") }
    val defaultDateStr = remember { LocalDate.now().toString() }
    var createStartDate by remember { mutableStateOf(defaultDateStr) }
    var createEndDate by remember { mutableStateOf(defaultDateStr) }
    var createReason by remember { mutableStateOf("") }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadLeaves() {
        val cid = activeClassId ?: return
        val seq = loadSeqRef.incrementAndGet()
        refreshing = true
        loadError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.listLeaves(s, cid) } }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                leavesList = fetched
                loadError = null
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                loadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) refreshing = false
        }
    }

    LaunchedEffect(activeClassId) { reloadLeaves() }

    val pendingCount = leavesList.count { it.status == "pending" }
    val approvedCount = leavesList.count { it.status == "approved" }
    val filteredLeaves = when (filter) {
        "pending" -> leavesList.filter { it.status == "pending" }
        "approved" -> leavesList.filter { it.status == "approved" }
        else -> leavesList
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.action_leaves),
                subtitle = activeClassName,
                onBack = { navigateBack() },
            )
        },
        floatingActionButton = {
            if (activeClassId != null && activeStudents.isNotEmpty()) {
                FloatingActionButton(
                    onClick = {
                        if (activeStudents.none { it.id == createStudentId }) {
                            createStudentId = activeStudents.firstOrNull()?.id
                        }
                        showCreateDialog = true
                    },
                ) {
                    Icon(Icons.Rounded.Add, contentDescription = AppI18n.s(R.string.leave_new_title))
                }
            }
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = { if (!refreshing) scope.launch { reloadLeaves() } },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 88.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item(key = "leave_filters") {
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        listOf(
                            "pending" to AppI18n.s(R.string.sheet_pending, pendingCount),
                            "approved" to AppI18n.s(R.string.sheet_approved, approvedCount),
                            "all" to AppI18n.s(R.string.sheet_all, leavesList.size),
                        ).forEach { (key, label) ->
                            FilterChip(
                                selected = filter == key,
                                onClick = { filter = key },
                                label = { Text(label) },
                            )
                        }
                    }
                }

                if (refreshing && leavesList.isEmpty()) {
                    item(key = "leaves_skeleton") {
                        TcSkeletonList(count = 4)
                    }
                } else if (loadError != null && leavesList.isEmpty()) {
                    item(key = "leaves_error") {
                        TcErrorState(
                            message = loadError.orEmpty(),
                            retryLabel = AppI18n.s(R.string.action_retry),
                            onRetry = { scope.launch { reloadLeaves() } },
                        )
                    }
                } else if (filteredLeaves.isEmpty()) {
                    item(key = "leaves_empty") {
                        TcEmptyState(
                            icon = Icons.Rounded.EventBusy,
                            title = AppI18n.s(R.string.sheet_no_leave_requests),
                        )
                    }
                } else {
                    items(filteredLeaves, key = { it.id }) { lv ->
                        val isBusy = lv.id in busyLeaveIds
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(16.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(
                                modifier = Modifier.padding(16.dp),
                                verticalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        modifier = Modifier.weight(1f),
                                    ) {
                                        Text(
                                            text = lv.studentName,
                                            style = MaterialTheme.typography.titleMedium,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                        Box(
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(50))
                                                .background(MaterialTheme.colorScheme.secondaryContainer)
                                                .padding(horizontal = 8.dp, vertical = 2.dp),
                                        ) {
                                            Text(
                                                text = localizedLeaveType(lv.leaveType),
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.Medium,
                                                color = MaterialTheme.colorScheme.onSecondaryContainer,
                                            )
                                        }
                                    }
                                    val statusColor = when (lv.status) {
                                        "approved" -> semantic.success
                                        "pending" -> semantic.warning
                                        "rejected" -> semantic.danger
                                        else -> MaterialTheme.colorScheme.onSurfaceVariant
                                    }
                                    val statusText = when (lv.status) {
                                        "pending" -> AppI18n.s(R.string.sheet_pending_2)
                                        "approved" -> AppI18n.s(R.string.sheet_approved_2)
                                        "rejected" -> AppI18n.s(R.string.sheet_rejected)
                                        "returned" -> AppI18n.s(R.string.sheet_returned)
                                        else -> lv.status
                                    }
                                    Text(
                                        text = statusText,
                                        style = MaterialTheme.typography.labelMedium,
                                        fontWeight = FontWeight.SemiBold,
                                        color = statusColor,
                                    )
                                }
                                val dateRangeText = formatLeaveDateRange(lv.startAt, lv.endAt)
                                if (dateRangeText.isNotBlank()) {
                                    Text(
                                        text = dateRangeText,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                                if (lv.reason.isNotBlank()) {
                                    Text(
                                        text = lv.reason,
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (lv.status == "pending") {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    ) {
                                        OutlinedButton(
                                            enabled = !isBusy,
                                            onClick = {
                                                rejectReason = ""
                                                rejectTarget = lv
                                            },
                                            shape = RoundedCornerShape(10.dp),
                                            modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                                        ) {
                                            Text(AppI18n.s(R.string.sheet_reject), maxLines = 1, softWrap = false)
                                        }
                                        Button(
                                            enabled = !isBusy,
                                            onClick = {
                                                if (lv.id in busyLeaveIds) return@Button
                                                busyLeaveIds = busyLeaveIds + lv.id
                                                scope.launch {
                                                    try {
                                                        suspendRunCatching {
                                                            withAutoRefresh { s -> withCancellableIo { api.approveLeave(s, lv.id) } }
                                                            reloadLeaves()
                                                            suspendRunCatching { withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, activeClassId) } } }
                                                                .onSuccess { dashboardOverview = it }
                                                        }.onSuccess {
                                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_approved_leave_for, lv.studentName))
                                                        }.onFailure { err ->
                                                            snackbarHostState.showSnackbar(
                                                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                                            )
                                                        }
                                                    } finally {
                                                        busyLeaveIds = busyLeaveIds - lv.id
                                                    }
                                                }
                                            },
                                            shape = RoundedCornerShape(10.dp),
                                            modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                                        ) {
                                            Text(AppI18n.s(R.string.sheet_approve), maxLines = 1, softWrap = false)
                                        }
                                    }
                                } else if (lv.status == "approved") {
                                    OutlinedButton(
                                        enabled = !isBusy,
                                        onClick = {
                                            if (lv.id in busyLeaveIds) return@OutlinedButton
                                            busyLeaveIds = busyLeaveIds + lv.id
                                            scope.launch {
                                                try {
                                                    suspendRunCatching {
                                                        withAutoRefresh { s -> withCancellableIo { api.returnLeave(s, lv.id) } }
                                                        reloadLeaves()
                                                    }.onSuccess {
                                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_returned_leave_for, lv.studentName))
                                                    }.onFailure { err ->
                                                        snackbarHostState.showSnackbar(
                                                            toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                                        )
                                                    }
                                                } finally {
                                                    busyLeaveIds = busyLeaveIds - lv.id
                                                }
                                            }
                                        },
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                    ) {
                                        Text(AppI18n.s(R.string.sheet_confirm_return), maxLines = 1, softWrap = false)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    rejectTarget?.let { target ->
        val dateText = formatLeaveDateRange(target.startAt, target.endAt).ifBlank { "-" }
        AlertDialog(
            onDismissRequest = { rejectTarget = null },
            title = { Text(AppI18n.s(R.string.leave_reject_title)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        text = AppI18n.s(
                            R.string.leave_reject_confirm_summary,
                            target.studentName,
                            localizedLeaveType(target.leaveType),
                            dateText,
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.Medium,
                    )
                    OutlinedTextField(
                        value = rejectReason,
                        onValueChange = { rejectReason = it },
                        placeholder = { Text(AppI18n.s(R.string.leave_reject_reason_hint)) },
                        minLines = 2,
                        maxLines = 4,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = target.id !in busyLeaveIds,
                    onClick = {
                        val reasonToSend = rejectReason.trim()
                        rejectTarget = null
                        if (target.id in busyLeaveIds) return@Button
                        busyLeaveIds = busyLeaveIds + target.id
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.rejectLeave(s, target.id, reasonToSend) }
                                    }
                                    reloadLeaves()
                                    suspendRunCatching { withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, activeClassId) } } }
                                        .onSuccess { dashboardOverview = it }
                                }.onSuccess {
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_rejected_leave_for, target.studentName))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                busyLeaveIds = busyLeaveIds - target.id
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.sheet_reject))
                }
            },
            dismissButton = {
                TextButton(onClick = { rejectTarget = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    if (showCreateDialog) {
        val parsedStart = runCatching { LocalDate.parse(createStartDate.trim()) }.getOrNull()
        val parsedEnd = runCatching { LocalDate.parse(createEndDate.trim()) }.getOrNull()
        val isDateOrderInvalid = parsedStart != null && parsedEnd != null && parsedEnd.isBefore(parsedStart)
        AlertDialog(
            onDismissRequest = { if (!creatingLeave) showCreateDialog = false },
            title = { Text(AppI18n.s(R.string.leave_new_title)) },
            text = {
                Column(
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(AppI18n.s(R.string.detail_select_student), style = MaterialTheme.typography.labelMedium)
                    StudentSelectorField(
                        students = activeStudents,
                        selectedStudentId = createStudentId,
                        onClick = { if (!creatingLeave && activeStudents.isNotEmpty()) showCreateStudentPicker = true },
                        enabled = !creatingLeave && activeStudents.isNotEmpty(),
                    )
                    Text(AppI18n.s(R.string.leave_type_label), style = MaterialTheme.typography.labelMedium)
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        listOf("sick", "personal", "official", "other").forEach { lt ->
                            FilterChip(
                                selected = createLeaveType == lt,
                                onClick = { createLeaveType = lt },
                                label = { Text(localizedLeaveType(lt)) },
                            )
                        }
                    }
                    DatePickerTriggerField(
                        label = AppI18n.s(R.string.leave_start_date),
                        dateValue = createStartDate,
                        onClick = { activeDatePickerTarget = "start" },
                    )
                    DatePickerTriggerField(
                        label = AppI18n.s(R.string.leave_end_date),
                        dateValue = createEndDate,
                        isError = isDateOrderInvalid,
                        onClick = { activeDatePickerTarget = "end" },
                    )
                    if (isDateOrderInvalid) {
                        Text(
                            text = AppI18n.s(R.string.leave_end_before_start),
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                    }
                    OutlinedTextField(
                        value = createReason,
                        onValueChange = { createReason = it },
                        label = { Text(AppI18n.s(R.string.leave_reason_label)) },
                        minLines = 2,
                        maxLines = 3,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = !creatingLeave && createStudentId != null && createReason.isNotBlank() && !isDateOrderInvalid,
                    onClick = {
                        if (creatingLeave) return@Button
                        val cid = activeClassId ?: return@Button
                        val sid = createStudentId ?: return@Button
                        val startD = runCatching { LocalDate.parse(createStartDate.trim()) }.getOrNull()
                        val endD = runCatching { LocalDate.parse(createEndDate.trim()) }.getOrNull()
                        if (startD == null || endD == null) {
                            scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.leave_date_invalid)) }
                            return@Button
                        }
                        if (endD.isBefore(startD)) {
                            scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.leave_end_before_start)) }
                            return@Button
                        }
                        creatingLeave = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo {
                                            api.createLeave(
                                                session = s,
                                                classId = cid,
                                                studentId = sid,
                                                leaveType = createLeaveType,
                                                startAtIso = "${startD}T08:00:00Z",
                                                endAtIso = "${endD}T18:00:00Z",
                                                reason = createReason.trim(),
                                            )
                                        }
                                    }
                                    reloadLeaves()
                                    suspendRunCatching { withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, activeClassId) } } }
                                        .onSuccess { dashboardOverview = it }
                                }.onSuccess {
                                    createReason = ""
                                    showCreateDialog = false
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.leave_created_toast))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                creatingLeave = false
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(enabled = !creatingLeave, onClick = { showCreateDialog = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    if (showCreateStudentPicker) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = createStudentId,
            onSelect = { stu -> createStudentId = stu.id },
            onDismiss = { showCreateStudentPicker = false },
        )
    }

    activeDatePickerTarget?.let { target ->
        TcDatePickerModal(
            initialDateIso = if (target == "start") createStartDate else createEndDate,
            onDateSelected = { pickedIso ->
                if (target == "start") {
                    createStartDate = pickedIso
                    val sD = runCatching { LocalDate.parse(pickedIso) }.getOrNull()
                    val eD = runCatching { LocalDate.parse(createEndDate) }.getOrNull()
                    if (sD != null && eD != null && eD.isBefore(sD)) {
                        createEndDate = pickedIso
                    }
                } else {
                    createEndDate = pickedIso
                }
            },
            onDismiss = { activeDatePickerTarget = null },
        )
    }
}

internal fun formatLeaveDateRange(startAt: String, endAt: String): String {
    val start = startAt.trim().take(10)
    val end = endAt.trim().take(10)
    return when {
        start.isBlank() && end.isBlank() -> ""
        start == end || end.isBlank() -> start
        start.isBlank() -> end
        else -> "$start ~ $end"
    }
}
