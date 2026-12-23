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
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.Leaderboard
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TcSkeletonList
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.PointsDetailScreen() {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { students.filter { it.status == "active" } }
    val presetRules = remember(appLocale) {
        listOf(
            PointRuleDto(null, null, AppI18n.s(R.string.sheet_active_in_class), "general", 2),
            PointRuleDto(null, null, AppI18n.s(R.string.sheet_great_homework), "general", 2),
            PointRuleDto(null, null, AppI18n.s(R.string.sheet_helpful), "general", 1),
            PointRuleDto(null, null, AppI18n.s(R.string.sheet_reminder), "general", -1),
        )
    }

    var activeSection by remember { mutableStateOf("award") }
    var pointRules by remember { mutableStateOf<List<PointRuleDto>>(emptyList()) }
    var ledger by remember { mutableStateOf<List<PointRecordDto>>(emptyList()) }
    var leaderboard by remember { mutableStateOf<List<PointLeaderboardItemDto>>(emptyList()) }
    var loadingMeta by remember { mutableStateOf(false) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var showStudentPicker by remember { mutableStateOf(false) }
    var selectedRuleId by remember { mutableStateOf<String?>(null) }
    var customReason by remember { mutableStateOf(presetRules.first().name) }
    var submittingPoints by remember { mutableStateOf(false) }
    var voidTarget by remember { mutableStateOf<PointRecordDto?>(null) }
    var voidReason by remember { mutableStateOf("") }
    var voidingId by remember { mutableStateOf<String?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    val effectiveRules = if (pointRules.isNotEmpty()) pointRules else presetRules

    suspend fun reloadPointsData(includeRules: Boolean = true) {
        val cid = activeClassId ?: return
        val seq = loadSeqRef.incrementAndGet()
        loadingMeta = true
        loadError = null
        try {
            val (rulesRes, recsRes, boardRes) = coroutineScope {
                val rulesDef = if (includeRules) {
                    async {
                        suspendRunCatching {
                            withAutoRefresh { s -> withCancellableIo { api.fetchPointRules(s, cid) } }
                        }
                    }
                } else null
                val recsDef = async {
                    suspendRunCatching {
                        withAutoRefresh { s -> withCancellableIo { api.fetchPointRecords(s, cid) } }
                    }
                }
                val boardDef = async {
                    suspendRunCatching {
                        withAutoRefresh { s -> withCancellableIo { api.fetchPointLeaderboard(s, cid) } }
                    }
                }
                Triple(rulesDef?.await(), recsDef.await(), boardDef.await())
            }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                rulesRes?.getOrNull()?.let { rules ->
                    pointRules = rules
                    if (rules.isNotEmpty() && selectedRuleId == null) {
                        val first = rules.first()
                        selectedRuleId = first.id
                        selectedPointReasonIdx = 0
                        selectedPointDelta = first.defaultDelta
                        customReason = first.name
                    }
                }
                val recs = recsRes.getOrNull()
                val board = boardRes.getOrNull()
                if (recs != null) ledger = recs
                if (board != null) leaderboard = board
                val firstErr = recsRes.exceptionOrNull() ?: boardRes.exceptionOrNull()
                loadError = if (recs == null && board == null && firstErr != null) {
                    toTeacherErrorMessage(context, firstErr, R.string.err_load_list_failed)
                } else {
                    null
                }
            }
        } catch (ce: CancellationException) {
            throw ce
        } finally {
            if (seq == loadSeqRef.get()) loadingMeta = false
        }
    }

    LaunchedEffect(activeClassId) { reloadPointsData(includeRules = true) }
    LaunchedEffect(activeStudents) {
        if (activeStudents.none { it.id == selectedPointStudentId }) {
            selectedPointStudentId = activeStudents.firstOrNull()?.id
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.dash_points),
                subtitle = activeClassName,
                onBack = { navigateBack() },
            )
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = loadingMeta,
            onRefresh = { if (!loadingMeta) scope.launch { reloadPointsData(includeRules = true) } },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            Column(modifier = Modifier.fillMaxSize()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                listOf(
                    "award" to AppI18n.s(R.string.points_tab_award),
                    "ledger" to AppI18n.s(R.string.points_tab_ledger),
                    "leaderboard" to AppI18n.s(R.string.points_tab_leaderboard),
                ).forEach { (key, label) ->
                    FilterChip(
                        selected = activeSection == key,
                        onClick = { activeSection = key },
                        label = { Text(label) },
                    )
                }
            }

            when (activeSection) {
                "award" -> {
                    Column(
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxWidth()
                            .verticalScroll(rememberScrollState())
                            .padding(horizontal = 16.dp, vertical = 10.dp),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        Text(AppI18n.s(R.string.detail_select_student), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                        StudentSelectorField(
                            students = activeStudents,
                            selectedStudentId = selectedPointStudentId,
                            onClick = { if (activeStudents.isNotEmpty()) showStudentPicker = true },
                            enabled = activeStudents.isNotEmpty(),
                        )

                        // A-UX-7: Preset Reason placed ABOVE Delta so picking a reason pre-fills delta without silently overwriting later tweaks
                        Text(AppI18n.s(R.string.detail_reason), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            effectiveRules.forEachIndexed { idx, rule ->
                                val sel = if (rule.id != null) selectedRuleId == rule.id else (selectedRuleId == null && selectedPointReasonIdx == idx)
                                Surface(
                                    color = if (sel) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .heightIn(min = 48.dp)
                                        .clickable {
                                            selectedPointReasonIdx = idx
                                            selectedRuleId = rule.id
                                            selectedPointDelta = rule.defaultDelta
                                            customReason = rule.name
                                        },
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = rule.name,
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = if (sel) FontWeight.SemiBold else FontWeight.Normal,
                                            color = if (sel) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface,
                                        )
                                        Text(
                                            text = if (rule.defaultDelta > 0) "+${rule.defaultDelta}" else "${rule.defaultDelta}",
                                            style = MaterialTheme.typography.labelMedium,
                                            fontWeight = FontWeight.SemiBold,
                                            color = if (sel) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                            }
                        }

                        Text(AppI18n.s(R.string.detail_points_delta), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            listOf(1, 2, 5, -1, -2).forEach { delta ->
                                val sel = selectedPointDelta == delta
                                Surface(
                                    color = if (sel) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerLow,
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 48.dp)
                                        .clickable { selectedPointDelta = delta },
                                ) {
                                    Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(vertical = 12.dp)) {
                                        Text(
                                            text = if (delta > 0) "+$delta" else "$delta",
                                            fontWeight = FontWeight.SemiBold,
                                            color = if (sel) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                                        )
                                    }
                                }
                            }
                        }

                        OutlinedTextField(
                            value = customReason,
                            onValueChange = { customReason = it },
                            label = { Text(AppI18n.s(R.string.points_custom_reason_label)) },
                            placeholder = { Text(AppI18n.s(R.string.points_custom_reason_hint)) },
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        )

                        Button(
                            enabled = selectedPointStudentId != null && activeClassId != null && customReason.isNotBlank() && !submittingPoints,
                            onClick = {
                                val cid = activeClassId ?: return@Button
                                val sid = selectedPointStudentId ?: return@Button
                                val finalReason = customReason.trim()
                                if (submittingPoints || finalReason.isEmpty()) return@Button
                                submittingPoints = true
                                val deltaSnapshot = selectedPointDelta
                                val ruleIdSnapshot = selectedRuleId
                                scope.launch {
                                    try {
                                        suspendRunCatching {
                                            withAutoRefresh { s ->
                                                withCancellableIo {
                                                    api.awardPoints(s, cid, sid, deltaSnapshot, finalReason, ruleIdSnapshot)
                                                }
                                            }
                                            reloadPointsData(includeRules = false)
                                        }.onSuccess {
                                            val sign = if (deltaSnapshot > 0) "+$deltaSnapshot" else "$deltaSnapshot"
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
                                                                        put("student_id", sid)
                                                                        put("delta", deltaSnapshot)
                                                                        put("reason", finalReason)
                                                                        if (!ruleIdSnapshot.isNullOrBlank()) put("rule_id", ruleIdSnapshot)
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
                                                    OutboxSyncWorker.enqueueImmediate(context)
                                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.offline_saved_outbox))
                                                }.onFailure { dbErr ->
                                                    snackbarHostState.showSnackbar(
                                                        toTeacherErrorMessage(context, dbErr, R.string.sheet_failed_to_record_points),
                                                    )
                                                }
                                            } else {
                                                snackbarHostState.showSnackbar(
                                                    toTeacherErrorMessage(context, err, R.string.sheet_failed_to_record_points),
                                                )
                                            }
                                        }
                                    } finally {
                                        submittingPoints = false
                                    }
                                }
                            },
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp),
                        ) {
                            val sign = if (selectedPointDelta > 0) "+$selectedPointDelta" else "$selectedPointDelta"
                            Text(AppI18n.s(R.string.sheet_confirm, sign), fontWeight = FontWeight.SemiBold)
                        }
                    }
                }

                "ledger" -> {
                    if (loadingMeta && ledger.isEmpty()) {
                        TcSkeletonList(count = 5, modifier = Modifier.padding(16.dp))
                    } else if (loadError != null && ledger.isEmpty()) {
                        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                            TcErrorState(
                                message = loadError.orEmpty(),
                                retryLabel = AppI18n.s(R.string.action_retry),
                                onRetry = { scope.launch { reloadPointsData(includeRules = true) } },
                            )
                        }
                    } else if (ledger.isEmpty()) {
                        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                            TcEmptyState(icon = Icons.AutoMirrored.Rounded.ReceiptLong, title = AppI18n.s(R.string.points_ledger_empty))
                        }
                    } else {
                        LazyColumn(
                            modifier = Modifier.weight(1f).fillMaxWidth(),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            items(ledger, key = { it.id }) { rec ->
                                Surface(
                                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                            Row(
                                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                                verticalAlignment = Alignment.CenterVertically,
                                            ) {
                                                Text(
                                                    text = rec.studentName,
                                                    fontWeight = FontWeight.SemiBold,
                                                    textDecoration = if (rec.isVoided) TextDecoration.LineThrough else TextDecoration.None,
                                                )
                                                Text(
                                                    text = if (rec.delta > 0) "+${rec.delta}" else "${rec.delta}",
                                                    fontFamily = FontFamily.Monospace,
                                                    fontWeight = FontWeight.Bold,
                                                    color = when {
                                                        rec.isVoided -> MaterialTheme.colorScheme.onSurfaceVariant
                                                        rec.delta > 0 -> semantic.success
                                                        else -> semantic.danger
                                                    },
                                                )
                                                if (rec.isVoided) {
                                                    Text(
                                                        text = AppI18n.s(R.string.points_voided_tag),
                                                        fontSize = 11.sp,
                                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                    )
                                                }
                                            }
                                            Text(
                                                text = rec.reason,
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                            if (rec.recordedAt.isNotBlank()) {
                                                Text(
                                                    text = rec.recordedAt.take(16).replace("T", " "),
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                )
                                            }
                                        }
                                        if (!rec.isVoided) {
                                            OutlinedButton(
                                                enabled = voidingId == null,
                                                onClick = {
                                                    voidReason = AppI18n.s(R.string.points_void_default_reason)
                                                    voidTarget = rec
                                                },
                                                shape = RoundedCornerShape(8.dp),
                                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                            ) {
                                                Text(AppI18n.s(R.string.points_void_btn), fontSize = 12.sp)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                else -> {
                    if (loadingMeta && leaderboard.isEmpty()) {
                        TcSkeletonList(count = 5, modifier = Modifier.padding(16.dp))
                    } else if (loadError != null && leaderboard.isEmpty()) {
                        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                            TcErrorState(
                                message = loadError.orEmpty(),
                                retryLabel = AppI18n.s(R.string.action_retry),
                                onRetry = { scope.launch { reloadPointsData(includeRules = true) } },
                            )
                        }
                    } else if (leaderboard.isEmpty()) {
                        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                            TcEmptyState(icon = Icons.Rounded.Leaderboard, title = AppI18n.s(R.string.points_leaderboard_empty))
                        }
                    } else {
                        LazyColumn(
                            modifier = Modifier.weight(1f).fillMaxWidth(),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            itemsIndexed(leaderboard, key = { _, it -> it.studentId }) { idx, item ->
                                Surface(
                                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                                    shape = RoundedCornerShape(12.dp),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clickable { navigateTo(AppRoutes.studentProfile(item.studentId)) },
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                                    ) {
                                        Text(
                                            text = "#${idx + 1}",
                                            fontFamily = FontFamily.Monospace,
                                            fontWeight = FontWeight.Bold,
                                            color = if (idx < 3) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                        Column(Modifier.weight(1f)) {
                                            Text(item.studentName, fontWeight = FontWeight.Medium)
                                            if (item.studentNo.isNotBlank()) {
                                                Text(
                                                    item.studentNo,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                )
                                            }
                                        }
                                        Text(
                                            text = if (item.totalPoints > 0) "+${item.totalPoints}" else "${item.totalPoints}",
                                            fontSize = 17.sp,
                                            fontFamily = FontFamily.Monospace,
                                            fontWeight = FontWeight.Bold,
                                            color = if (item.totalPoints >= 0) semantic.success else semantic.danger,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
            }
        }
    }

    if (showStudentPicker) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = selectedPointStudentId,
            onSelect = { stu -> selectedPointStudentId = stu.id },
            onDismiss = { showStudentPicker = false },
        )
    }

    voidTarget?.let { target ->
        val signedDelta = if (target.delta > 0) "+${target.delta}" else "${target.delta}"
        AlertDialog(
            onDismissRequest = { if (voidingId == null) voidTarget = null },
            title = { Text(AppI18n.s(R.string.points_void_dialog_title)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        text = AppI18n.s(R.string.points_void_confirm_summary, target.studentName, signedDelta, target.reason),
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.Medium,
                    )
                    OutlinedTextField(
                        value = voidReason,
                        onValueChange = { voidReason = it },
                        placeholder = { Text(AppI18n.s(R.string.points_void_reason_hint)) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = voidingId == null && voidReason.isNotBlank(),
                    onClick = {
                        if (voidingId != null) return@Button
                        val reason = voidReason.trim()
                        voidTarget = null
                        voidingId = target.id
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.voidPointRecord(s, target.id, reason) }
                                    }
                                    reloadPointsData(includeRules = false)
                                }.onSuccess {
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.points_voided_toast))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                voidingId = null
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.points_void_btn))
                }
            },
            dismissButton = {
                TextButton(enabled = voidingId == null, onClick = { voidTarget = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}
