package com.teachercopilot.app

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.EditNote
import androidx.compose.material.icons.rounded.MenuBook
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TcSkeletonList
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.RecitationCheckinScreen() {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var searchQuery by remember { mutableStateOf("") }
    var tasks by remember { mutableStateOf<List<RecitationTaskDto>>(emptyList()) }
    var selectedTaskId by remember { mutableStateOf<String?>(null) }
    var recordMap by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var remarkMap by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var versionMap by remember { mutableStateOf<Map<String, Int>>(emptyMap()) }
    var editRemarkStudent by remember { mutableStateOf<CachedStudent?>(null) }
    var editRemarkText by remember { mutableStateOf("") }
    var savingRemark by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var showCreateDialog by remember { mutableStateOf(false) }
    var creatingTask by remember { mutableStateOf(false) }
    var newTitle by remember { mutableStateOf("") }
    val defaultSubj = remember(appLocale) {
        TeacherPreferences.getLastUsedSubject(context, AppI18n.s(R.string.recitation_default_subject))
    }
    var newSubject by remember(defaultSubj) { mutableStateOf(defaultSubj) }
    val filteredStudents = remember(activeStudents, searchQuery) {
        filterStudentsByQuery(activeStudents, searchQuery)
    }
    val studentSeqMap = remember { mutableMapOf<String, Long>() }
    var inflightStudentIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    var recordsLoadJob by remember { mutableStateOf<Job?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun loadRecords(tid: String) {
        suspendRunCatching {
            withAutoRefresh { s -> withCancellableIo { api.listRecitationRecords(s, tid) } }
        }.onSuccess { recs ->
            if (selectedTaskId == tid) {
                recordMap = recs.associate { it.studentId to it.status }
                remarkMap = recs.associate { it.studentId to it.remark }
                versionMap = recs.associate { it.studentId to it.version }
            }
        }
    }

    suspend fun reloadRecitations() {
        val seq = loadSeqRef.incrementAndGet()
        recordsLoadJob?.cancel()
        recordsLoadJob = null
        val cid = activeClassId
        if (cid == null) {
            tasks = emptyList()
            selectedTaskId = null
            recordMap = emptyMap()
            remarkMap = emptyMap()
            versionMap = emptyMap()
            if (seq == loadSeqRef.get()) loading = false
            return
        }
        loading = true
        loadError = null
        try {
            suspendRunCatching {
                withAutoRefresh { s -> withCancellableIo { api.listRecitations(s, cid) } }
            }.onSuccess { list ->
                if (seq != loadSeqRef.get() || activeClassId != cid) return@onSuccess
                tasks = list
                loadError = null
                val targetId = selectedTaskId?.takeIf { id -> list.any { it.id == id } } ?: list.firstOrNull()?.id
                selectedTaskId = targetId
                if (targetId != null) loadRecords(targetId) else {
                    recordMap = emptyMap()
                    remarkMap = emptyMap()
                    versionMap = emptyMap()
                }
            }.onFailure { err ->
                if (seq == loadSeqRef.get() && activeClassId == cid) {
                    loadError = toTeacherErrorMessage(context, err, R.string.err_load_list_failed)
                }
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    LaunchedEffect(activeClassId) { reloadRecitations() }

    val passedCount = activeStudents.count { recordMap[it.id] == "passed" }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.recitation_title),
                subtitle = if (selectedTaskId != null) {
                    AppI18n.s(R.string.recitation_progress, passedCount, activeStudents.size)
                } else activeClassName,
                onBack = { navigateBack() },
            )
        },
        floatingActionButton = {
            FloatingActionButton(
                onClick = {
                    newSubject = TeacherPreferences.getLastUsedSubject(context, AppI18n.s(R.string.recitation_default_subject))
                    showCreateDialog = true
                },
            ) {
                Icon(Icons.Rounded.Add, contentDescription = AppI18n.s(R.string.recitation_new))
            }
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = loading,
            onRefresh = { if (!loading) scope.launch { reloadRecitations() } },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 14.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (loading && tasks.isEmpty()) {
                TcSkeletonList(count = 5)
            } else if (loadError != null && tasks.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                    TcErrorState(
                        message = loadError.orEmpty(),
                        retryLabel = AppI18n.s(R.string.action_retry),
                        onRetry = { scope.launch { reloadRecitations() } },
                    )
                }
            } else if (tasks.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                    TcEmptyState(
                        icon = Icons.Rounded.MenuBook,
                        title = AppI18n.s(R.string.recitation_empty),
                        subtitle = activeClassName,
                    )
                }
            } else {
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    tasks.forEach { t ->
                        val sel = t.id == selectedTaskId
                        Surface(
                            color = if (sel) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.clickable {
                                if (selectedTaskId != t.id) {
                                    recordsLoadJob?.cancel()
                                    selectedTaskId = t.id
                                    recordMap = emptyMap()
                                    remarkMap = emptyMap()
                                    versionMap = emptyMap()
                                    recordsLoadJob = scope.launch { loadRecords(t.id) }
                                }
                            },
                        ) {
                            Text(
                                text = "${t.title} (${t.subject})",
                                style = MaterialTheme.typography.bodyMedium,
                                color = if (sel) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                            )
                        }
                    }
                }

                OutlinedTextField(
                    value = searchQuery,
                    onValueChange = { searchQuery = it },
                    placeholder = { Text(AppI18n.s(R.string.rollcall_search_name_or_id)) },
                    leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null, modifier = Modifier.size(18.dp)) },
                    trailingIcon = {
                        if (searchQuery.isNotEmpty()) {
                            IconButton(onClick = { searchQuery = "" }) {
                                Icon(Icons.Rounded.Close, contentDescription = AppI18n.s(R.string.rollcall_clear), modifier = Modifier.size(18.dp))
                            }
                        }
                    },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth(),
                )

                LazyColumn(
                    contentPadding = PaddingValues(bottom = 88.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    items(filteredStudents, key = { it.id }) { stu ->
                        val status = recordMap[stu.id] ?: "pending"
                        val nextStatus = when (status) {
                            "pending" -> "passed"
                            "passed" -> "needs_retry"
                            else -> "pending"
                        }
                        val (label, badgeColor) = when (status) {
                            "passed" -> AppI18n.s(R.string.recitation_passed) to semantic.success
                            "needs_retry" -> AppI18n.s(R.string.recitation_retry) to semantic.warning
                            else -> AppI18n.s(R.string.recitation_pending) to MaterialTheme.colorScheme.onSurfaceVariant
                        }
                        Surface(
                            color = MaterialTheme.colorScheme.surface,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable(enabled = stu.id !in inflightStudentIds) {
                                    val tid = selectedTaskId ?: return@clickable
                                    if (stu.id in inflightStudentIds) return@clickable
                                    val seq = (studentSeqMap[stu.id] ?: 0L) + 1L
                                    studentSeqMap[stu.id] = seq
                                    inflightStudentIds = inflightStudentIds + stu.id
                                    val prevStatus = status
                                    recordMap = recordMap + (stu.id to nextStatus)
                                    scope.launch {
                                        try {
                                            suspendRunCatching {
                                                withAutoRefresh { s ->
                                                    withCancellableIo {
                                                        api.upsertRecitationRecord(s, tid, stu.id, nextStatus)
                                                    }
                                                }
                                            }.onSuccess { newVersion ->
                                                if (selectedTaskId == tid && newVersion != null) {
                                                    versionMap = versionMap + (stu.id to newVersion)
                                                }
                                            }.onFailure { err ->
                                                val cid = activeClassId
                                                if (cid != null && isOfflineRetryableError(err)) {
                                                    val currentBaseVersion = versionMap[stu.id] ?: 0
                                                    val wsId = currentSession?.workspaceId.orEmpty()
                                                    val existingRemark = remarkMap[stu.id]
                                                    val offlineOp = PersistedOutboxOp(
                                                        operationId = UUID.randomUUID().toString(),
                                                        entityType = "recitation_record",
                                                        entityId = tid,
                                                        operationType = "update",
                                                        payloadJson = JSONObject().apply {
                                                            if (wsId.isNotBlank()) put("workspace_id", wsId)
                                                            put("class_id", cid)
                                                            put("task_id", tid)
                                                            put("student_id", stu.id)
                                                            put("status", nextStatus)
                                                            if (existingRemark != null) put("remark", existingRemark)
                                                        }.toString(),
                                                        baseVersion = currentBaseVersion,
                                                        status = "pending",
                                                    )
                                                    val saved = withContext(Dispatchers.IO) {
                                                        runCatching {
                                                            db.replacePendingRecitationOutbox(wsId, tid, stu.id, offlineOp)
                                                            db.listPendingOutbox()
                                                        }
                                                    }
                                                    saved.onSuccess { updated ->
                                                        pendingOps = updated
                                                        syncState = SyncState.PENDING
                                                        OutboxSyncWorker.enqueueImmediate(context)
                                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.offline_saved_outbox))
                                                    }.onFailure { dbErr ->
                                                        if (selectedTaskId == tid && studentSeqMap[stu.id] == seq) {
                                                            recordMap = recordMap + (stu.id to prevStatus)
                                                        }
                                                        snackbarHostState.showSnackbar(
                                                            toTeacherErrorMessage(context, dbErr, R.string.err_generic_retry),
                                                        )
                                                    }
                                                } else {
                                                    if (selectedTaskId == tid && studentSeqMap[stu.id] == seq) {
                                                        recordMap = recordMap + (stu.id to prevStatus)
                                                    }
                                                    snackbarHostState.showSnackbar(
                                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                                    )
                                                }
                                            }
                                        } finally {
                                            inflightStudentIds = inflightStudentIds - stu.id
                                        }
                                    }
                                },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(stu.name, fontWeight = FontWeight.Medium)
                                    if (stu.studentNo.isNotBlank()) {
                                        Text(
                                            stu.studentNo,
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                    val stuRemark = remarkMap[stu.id].orEmpty()
                                    if (stuRemark.isNotBlank()) {
                                        Text(
                                            stuRemark,
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.primary,
                                        )
                                    }
                                }
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                    IconButton(
                                        onClick = {
                                            editRemarkText = remarkMap[stu.id].orEmpty()
                                            editRemarkStudent = stu
                                        },
                                        modifier = Modifier.size(48.dp),
                                    ) {
                                        Icon(
                                            Icons.Rounded.EditNote,
                                            contentDescription = AppI18n.s(R.string.recitation_remark_title),
                                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                            modifier = Modifier.size(20.dp),
                                        )
                                    }
                                    if (status == "passed") {
                                        Icon(Icons.Rounded.CheckCircle, contentDescription = null, tint = badgeColor, modifier = Modifier.size(18.dp))
                                    }
                                    Text(label, color = badgeColor, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.labelLarge)
                                }
                            }
                        }
                    }
                }
            }
        }
        }
    }

    if (showCreateDialog) {
        AlertDialog(
            onDismissRequest = { if (!creatingTask) showCreateDialog = false },
            title = { Text(AppI18n.s(R.string.recitation_new)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = newTitle,
                        onValueChange = { newTitle = it },
                        placeholder = { Text(AppI18n.s(R.string.recitation_task_title_hint)) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = newSubject,
                        onValueChange = { newSubject = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    enabled = !creatingTask && newTitle.trim().isNotEmpty(),
                    onClick = {
                        val cid = activeClassId ?: return@TextButton
                        if (creatingTask) return@TextButton
                        val t = newTitle.trim()
                        val sub = newSubject.trim().ifBlank { defaultSubj }
                        creatingTask = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    val id = withAutoRefresh { s ->
                                        withCancellableIo { api.createRecitation(s, cid, t, sub) }
                                    }
                                    TeacherPreferences.saveLastUsedSubject(context, sub)
                                    val list = withAutoRefresh { s ->
                                        withCancellableIo { api.listRecitations(s, cid) }
                                    }
                                    id to list
                                }.onSuccess { (id, list) ->
                                    if (activeClassId == cid) {
                                        tasks = list
                                        selectedTaskId = id.ifBlank { list.firstOrNull()?.id }
                                        recordMap = emptyMap()
                                        remarkMap = emptyMap()
                                        versionMap = emptyMap()
                                    }
                                    newTitle = ""
                                    showCreateDialog = false
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                creatingTask = false
                            }
                        }
                    },
                ) { Text(AppI18n.s(R.string.action_confirm)) }
            },
            dismissButton = {
                TextButton(enabled = !creatingTask, onClick = { showCreateDialog = false }) { Text(AppI18n.s(R.string.action_cancel)) }
            },
        )
    }

    editRemarkStudent?.let { stu ->
        AlertDialog(
            onDismissRequest = { if (!savingRemark) editRemarkStudent = null },
            title = { Text("${stu.name} · ${AppI18n.s(R.string.recitation_remark_title)}") },
            text = {
                OutlinedTextField(
                    value = editRemarkText,
                    onValueChange = { editRemarkText = it },
                    placeholder = { Text(AppI18n.s(R.string.recitation_remark_hint)) },
                    minLines = 2,
                    maxLines = 4,
                    modifier = Modifier.fillMaxWidth(),
                )
            },
            confirmButton = {
                TextButton(
                    enabled = !savingRemark && stu.id !in inflightStudentIds,
                    onClick = {
                        if (savingRemark || stu.id in inflightStudentIds) return@TextButton
                        val tid = selectedTaskId ?: return@TextButton
                        val curStatus = recordMap[stu.id] ?: "pending"
                        val trimmedRemark = editRemarkText.trim()
                        savingRemark = true
                        inflightStudentIds = inflightStudentIds + stu.id
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo {
                                            api.upsertRecitationRecord(s, tid, stu.id, curStatus, trimmedRemark)
                                        }
                                    }
                                }.onSuccess { newVersion ->
                                    if (selectedTaskId == tid) {
                                        remarkMap = remarkMap + (stu.id to trimmedRemark)
                                        if (newVersion != null) {
                                            versionMap = versionMap + (stu.id to newVersion)
                                        }
                                    }
                                    editRemarkStudent = null
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.recitation_remark_saved))
                                }.onFailure { err ->
                                    val cid = activeClassId
                                    if (cid != null && isOfflineRetryableError(err)) {
                                        val currentBaseVersion = versionMap[stu.id] ?: 0
                                        val wsId = currentSession?.workspaceId.orEmpty()
                                        val offlineOp = PersistedOutboxOp(
                                            operationId = UUID.randomUUID().toString(),
                                            entityType = "recitation_record",
                                            entityId = tid,
                                            operationType = "update",
                                            payloadJson = JSONObject().apply {
                                                if (wsId.isNotBlank()) put("workspace_id", wsId)
                                                put("class_id", cid)
                                                put("task_id", tid)
                                                put("student_id", stu.id)
                                                put("status", curStatus)
                                                put("remark", trimmedRemark)
                                            }.toString(),
                                            baseVersion = currentBaseVersion,
                                            status = "pending",
                                        )
                                        val saved = withContext(Dispatchers.IO) {
                                            runCatching {
                                                db.replacePendingRecitationOutbox(wsId, tid, stu.id, offlineOp)
                                                db.listPendingOutbox()
                                            }
                                        }
                                        saved.onSuccess { updated ->
                                            if (selectedTaskId == tid) {
                                                remarkMap = remarkMap + (stu.id to trimmedRemark)
                                            }
                                            pendingOps = updated
                                            syncState = SyncState.PENDING
                                            OutboxSyncWorker.enqueueImmediate(context)
                                            editRemarkStudent = null
                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.offline_saved_outbox))
                                        }.onFailure { dbErr ->
                                            snackbarHostState.showSnackbar(
                                                toTeacherErrorMessage(context, dbErr, R.string.err_generic_retry),
                                            )
                                        }
                                    } else {
                                        snackbarHostState.showSnackbar(
                                            toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                        )
                                    }
                                }
                            } finally {
                                inflightStudentIds = inflightStudentIds - stu.id
                                savingRemark = false
                            }
                        }
                    },
                ) { Text(AppI18n.s(R.string.action_confirm)) }
            },
            dismissButton = {
                TextButton(enabled = !savingRemark, onClick = { editRemarkStudent = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}
