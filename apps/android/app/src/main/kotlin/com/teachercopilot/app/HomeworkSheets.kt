package com.teachercopilot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DoneAll
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.RadioButtonUnchecked
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlin.math.roundToInt

@Composable
internal fun CreateHomeworkDialog(
    defaultSubject: String,
    creating: Boolean,
    onDismiss: () -> Unit,
    onCreate: (title: String, subject: String, content: String) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var subject by remember { mutableStateOf(defaultSubject) }
    var content by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = { if (!creating) onDismiss() },
        title = { Text(AppI18n.s(R.string.homework_create_title), fontWeight = FontWeight.SemiBold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.homework_title_label)) },
                    placeholder = { Text(AppI18n.s(R.string.homework_title_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = subject,
                    onValueChange = { subject = it },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.homework_subject_label)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = content,
                    onValueChange = { content = it },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.homework_content_label)) },
                    placeholder = { Text(AppI18n.s(R.string.homework_content_hint)) },
                    minLines = 2,
                    maxLines = 4,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            Button(
                enabled = !creating && title.trim().isNotEmpty() && subject.trim().isNotEmpty(),
                onClick = { onCreate(title.trim(), subject.trim(), content.trim()) },
            ) {
                Text(AppI18n.s(R.string.action_confirm))
            }
        },
        dismissButton = {
            TextButton(enabled = !creating, onClick = onDismiss) {
                Text(AppI18n.s(R.string.action_cancel))
            }
        },
    )
}

internal fun applyMarkAllSubmittedStatus(
    draftStatus: MutableMap<String, String>,
    students: List<HomeworkSubmissionDto>,
) {
    students.forEach {
        if ((draftStatus[it.studentId] ?: it.status) != "graded") {
            draftStatus[it.studentId] = "submitted"
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun HomeworkSubmissionsSheet(
    homework: HomeworkItemDto,
    submissions: List<HomeworkSubmissionDto>,
    activeStudents: List<CachedStudent>,
    loading: Boolean,
    loadError: String? = null,
    saving: Boolean,
    reminding: Boolean,
    onDismiss: () -> Unit,
    onRetry: () -> Unit = {},
    onSave: (List<Pair<String, String>>) -> Unit,
    onRemind: () -> Unit,
) {
    val semantic = TeacherTheme.semantic
    val mergedStudents = remember(submissions, activeStudents) {
        val byId = submissions.associateBy { it.studentId }
        val base = activeStudents.map { stu ->
            byId[stu.id] ?: HomeworkSubmissionDto(
                id = "",
                studentId = stu.id,
                studentName = stu.name,
                studentNo = stu.studentNo,
                status = "pending",
            )
        }
        val activeIds = activeStudents.map { it.id }.toSet()
        base + submissions.filter { it.studentId !in activeIds }
    }
    val draftStatus = remember(homework.id, mergedStudents) {
        mutableStateMapOf<String, String>().apply {
            mergedStudents.forEach { put(it.studentId, it.status) }
        }
    }
    var query by remember(homework.id) { mutableStateOf("") }
    var confirmDowngradeStudent by remember(homework.id) { mutableStateOf<HomeworkSubmissionDto?>(null) }
    val filtered = remember(mergedStudents, query) {
        val q = query.trim().lowercase()
        if (q.isEmpty()) mergedStudents
        else mergedStudents.filter {
            it.studentName.lowercase().contains(q) || it.studentNo.lowercase().contains(q)
        }
    }

    val total = mergedStudents.size
    val completed = mergedStudents.count {
        val st = draftStatus[it.studentId] ?: it.status
        st == "submitted" || st == "graded"
    }
    val ratePct = if (total > 0) ((completed * 100.0) / total).roundToInt() else 0

    ModalBottomSheet(onDismissRequest = { if (!saving) onDismiss() }) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 6.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = homework.title,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "${homework.subject} · ${AppI18n.s(R.string.homework_stats_badge, completed, total, ratePct)}",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                FilledTonalButton(
                    enabled = !loading && !saving && loadError == null && mergedStudents.isNotEmpty(),
                    onClick = {
                        applyMarkAllSubmittedStatus(draftStatus, mergedStudents)
                    },
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                    shape = RoundedCornerShape(10.dp),
                ) {
                    Icon(Icons.Rounded.DoneAll, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(4.dp))
                    Text(AppI18n.s(R.string.homework_mark_all_submitted), fontSize = 12.sp, maxLines = 1, softWrap = false)
                }
            }

            if (total > 0) {
                LinearProgressIndicator(
                    progress = { completed.toFloat() / total.coerceAtLeast(1) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(6.dp)
                        .clip(RoundedCornerShape(50)),
                )
            }

            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text(AppI18n.s(R.string.rollcall_search_name_or_id)) },
                leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null, modifier = Modifier.size(18.dp)) },
                trailingIcon = {
                    if (query.isNotEmpty()) {
                        IconButton(onClick = { query = "" }) {
                            Icon(Icons.Rounded.Close, contentDescription = AppI18n.s(R.string.rollcall_clear), modifier = Modifier.size(18.dp))
                        }
                    }
                },
                singleLine = true,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            )

            if (loading) {
                Box(Modifier.fillMaxWidth().height(200.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(strokeWidth = 2.dp, modifier = Modifier.size(24.dp))
                }
            } else if (loadError != null) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 24.dp, horizontal = 12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        text = loadError,
                        style = MaterialTheme.typography.bodyMedium,
                        color = semantic.danger,
                        textAlign = TextAlign.Center,
                    )
                    OutlinedButton(onClick = onRetry, shape = RoundedCornerShape(10.dp)) {
                        Text(AppI18n.s(R.string.action_retry))
                    }
                }
            } else if (filtered.isEmpty()) {
                Box(Modifier.fillMaxWidth().height(160.dp), contentAlignment = Alignment.Center) {
                    Text(AppI18n.s(R.string.student_picker_no_match), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().heightIn(max = 320.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    items(filtered, key = { it.studentId }) { item ->
                        val st = draftStatus[item.studentId] ?: item.status
                        val isSubmitted = st == "submitted" || st == "graded"
                        val nextStatus = if (isSubmitted) "missing" else "submitted"
                        val (statusLabel, statusColor, statusBg) = when (st) {
                            "graded" -> Triple(AppI18n.s(R.string.homework_status_graded), semantic.success, semantic.successContainer)
                            "submitted" -> Triple(AppI18n.s(R.string.homework_status_submitted), semantic.success, semantic.successContainer)
                            "missing" -> Triple(AppI18n.s(R.string.homework_status_missing), semantic.danger, semantic.dangerContainer)
                            else -> Triple(AppI18n.s(R.string.homework_status_pending), semantic.warning, semantic.warningContainer)
                        }
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 48.dp)
                                .clickable(enabled = !saving) {
                                    if (st == "graded") {
                                        confirmDowngradeStudent = item
                                    } else {
                                        draftStatus[item.studentId] = nextStatus
                                    }
                                },
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    modifier = Modifier.weight(1f),
                                ) {
                                    Icon(
                                        imageVector = if (isSubmitted) Icons.Rounded.CheckCircle else Icons.Rounded.RadioButtonUnchecked,
                                        contentDescription = null,
                                        tint = if (isSubmitted) semantic.success else MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.size(20.dp),
                                    )
                                    Column {
                                        Text(item.studentName, fontWeight = FontWeight.Medium)
                                        if (item.studentNo.isNotBlank()) {
                                            Text(
                                                item.studentNo,
                                                style = MaterialTheme.typography.labelSmall,
                                                fontFamily = FontFamily.Monospace,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                }
                                Box(
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(50))
                                        .background(statusBg)
                                        .padding(horizontal = 10.dp, vertical = 4.dp),
                                ) {
                                    Text(
                                        text = statusLabel,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        color = statusColor,
                                    )
                                }
                            }
                        }
                    }
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp, bottom = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedButton(
                    enabled = !saving && !reminding,
                    onClick = onRemind,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) {
                    Icon(Icons.Rounded.NotificationsActive, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(4.dp))
                    Text(AppI18n.s(R.string.feature_remind), maxLines = 1, softWrap = false)
                }
                Button(
                    enabled = !loading && !saving && loadError == null && mergedStudents.isNotEmpty(),
                    onClick = {
                        val payload = mergedStudents.map { stu ->
                            stu.studentId to (draftStatus[stu.studentId] ?: stu.status)
                        }
                        onSave(payload)
                    },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) {
                    if (saving) {
                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                        Spacer(Modifier.width(6.dp))
                    }
                    Text(AppI18n.s(R.string.homework_save_submissions), fontWeight = FontWeight.SemiBold, maxLines = 1, softWrap = false)
                }
            }
        }
    }

    confirmDowngradeStudent?.let { stu ->
        AlertDialog(
            onDismissRequest = { confirmDowngradeStudent = null },
            title = { Text(AppI18n.s(R.string.homework_graded_downgrade_title)) },
            text = { Text(AppI18n.s(R.string.homework_graded_downgrade_body, stu.studentName)) },
            confirmButton = {
                Button(
                    onClick = {
                        draftStatus[stu.studentId] = "missing"
                        confirmDowngradeStudent = null
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmDowngradeStudent = null }) {
                    Text(AppI18n.s(R.string.homework_graded_keep))
                }
            },
        )
    }
}
