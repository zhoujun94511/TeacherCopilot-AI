package com.teachercopilot.app

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlin.math.roundToInt

/** A09: Homework & Recitation Reminder / Check-in List */
@Composable
fun HomeworkReminderSheetContent(
    homeworks: List<HomeworkItemDto>,
    statsByHomeworkId: Map<String, HomeworkStatsDto> = emptyMap(),
    remindingHwId: String? = null,
    loadError: String? = null,
    onRetry: () -> Unit = {},
    onSelectHomework: (HomeworkItemDto) -> Unit = {},
    onRemind: (String) -> Unit,
) {
    val semantic = TeacherTheme.semantic
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column {
                Text(AppI18n.s(R.string.feature_homework_check_in), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                if (homeworks.isNotEmpty()) {
                    Text(
                        AppI18n.s(R.string.homework_tap_checkin_hint),
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            Text(
                AppI18n.s(R.string.feature_item_s, homeworks.size),
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (loadError != null && homeworks.isEmpty()) {
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                contentAlignment = Alignment.Center,
            ) {
                TcErrorState(
                    message = loadError,
                    retryLabel = AppI18n.s(R.string.action_retry),
                    onRetry = onRetry,
                )
            }
        } else if (homeworks.isEmpty()) {
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    AppI18n.s(R.string.feature_no_homeworks_in_this),
                    fontSize = 13.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentPadding = PaddingValues(bottom = 80.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(homeworks, key = { it.id }) { hw ->
                    val stats = statsByHomeworkId[hw.id]
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = semantic.cardTonalBg,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onSelectHomework(hw) },
                    ) {
                        Column(
                            modifier = Modifier.fillMaxWidth().padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Row(
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Box(
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(50))
                                                .background(MaterialTheme.colorScheme.secondaryContainer)
                                                .padding(horizontal = 8.dp, vertical = 2.dp),
                                        ) {
                                            Text(
                                                hw.subject,
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.Medium,
                                                color = MaterialTheme.colorScheme.onSecondaryContainer,
                                            )
                                        }
                                        if (stats != null && stats.total > 0) {
                                            val pct = stats.completionRate.roundToInt()
                                            Box(
                                                modifier = Modifier
                                                    .clip(RoundedCornerShape(50))
                                                    .background(
                                                        if (pct >= 100) semantic.successContainer else MaterialTheme.colorScheme.primaryContainer,
                                                    )
                                                    .padding(horizontal = 8.dp, vertical = 2.dp),
                                            ) {
                                                Text(
                                                    text = AppI18n.s(R.string.homework_stats_badge, stats.completed, stats.total, pct),
                                                    fontSize = 11.sp,
                                                    fontWeight = FontWeight.SemiBold,
                                                    color = if (pct >= 100) semantic.success else MaterialTheme.colorScheme.primary,
                                                )
                                            }
                                        }
                                    }
                                    Text(hw.title, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                                }
                                Button(
                                    enabled = remindingHwId != hw.id,
                                    onClick = { onRemind(hw.id) },
                                    shape = RoundedCornerShape(10.dp),
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                                    modifier = Modifier.heightIn(min = 48.dp),
                                ) {
                                    Icon(Icons.Rounded.NotificationsActive, contentDescription = null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text(AppI18n.s(R.string.feature_remind), fontSize = 12.sp, maxLines = 1, softWrap = false)
                                }
                            }
                            if (stats != null && stats.total > 0) {
                                LinearProgressIndicator(
                                    progress = { stats.completed.toFloat() / stats.total.coerceAtLeast(1) },
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(5.dp)
                                        .clip(RoundedCornerShape(50)),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

/** A13: Question-by-Question AI Grading Review Sheet */
@Composable
fun QuestionReviewSheetContent(
    task: AiGradingTaskSummary,
    initialQuestions: List<GradingQuestionDto>,
    loading: Boolean = false,
    submitting: Boolean = false,
    savingDraft: Boolean = false,
    retryingTask: Boolean = false,
    readOnly: Boolean = false,
    students: List<CachedStudent> = emptyList(),
    assigningStudent: Boolean = false,
    examPhotoBitmap: Bitmap? = null,
    examPhotoLoading: Boolean = false,
    ocrWarnings: List<String> = emptyList(),
    stageLogs: List<AiTaskStageLogDto> = emptyList(),
    onAssignStudent: ((String) -> Unit)? = null,
    onSaveDraft: ((List<GradingQuestionDto>, String) -> Unit)? = null,
    onRetryTask: (() -> Unit)? = null,
    onSaveAndAdopt: (List<GradingQuestionDto>, String) -> Unit,
) {
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { activeStudentsOf(students) }
    val editable = remember(task.id, initialQuestions) {
        mutableStateListOf<GradingQuestionDto>().apply { addAll(initialQuestions) }
    }
    var overallComment by remember(task.id, task.overallComment) { mutableStateOf(task.overallComment) }
    var showStudentPicker by remember(task.id) { mutableStateOf(false) }
    var stageLogsExpanded by remember(task.id) { mutableStateOf(false) }
    var zoomPreview by remember(task.id) { mutableStateOf<Pair<Bitmap, String>?>(null) }

    val isFailed = task.status == "failed" || task.status == "cancelled"
    val isEditable = !readOnly && !isFailed
    val totalScore = if (editable.isEmpty()) (task.totalScore ?: 0.0) else editable.sumOf { it.score }
    val fullScore = editable.sumOf { it.maxScore }.takeIf { it > 0.0 } ?: (task.fullScore ?: 100.0)
    val busy = submitting || savingDraft || retryingTask

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // Header: Student/Exam + Status Badge + Reassign Student + Live Total Score Preview
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        task.studentName,
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    val (badgeText, badgeFg, badgeBg) = when {
                        readOnly -> Triple(AppI18n.s(R.string.grading_readonly_badge), semantic.success, semantic.successContainer)
                        isFailed -> Triple(
                            if (task.status == "cancelled") AppI18n.s(R.string.tasks_cancelled_status) else AppI18n.s(R.string.grading_failed_badge),
                            semantic.danger,
                            semantic.dangerContainer,
                        )
                        else -> Triple(AppI18n.s(R.string.feature_ai_draft), semantic.warning, semantic.warningContainer)
                    }
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(50))
                            .background(badgeBg)
                            .padding(horizontal = 8.dp, vertical = 2.dp),
                    ) {
                        Text(badgeText, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = badgeFg)
                    }
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        task.examTitle,
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    if (!readOnly && onAssignStudent != null && activeStudents.isNotEmpty() && task.studentId != null) {
                        Surface(
                            color = MaterialTheme.colorScheme.secondaryContainer,
                            shape = RoundedCornerShape(50),
                            modifier = Modifier.clickable(enabled = !assigningStudent && !busy) {
                                showStudentPicker = true
                            },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(3.dp),
                            ) {
                                Icon(
                                    Icons.Rounded.SwapHoriz,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSecondaryContainer,
                                    modifier = Modifier.size(13.dp),
                                )
                                Text(
                                    text = AppI18n.s(R.string.grading_change_student),
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Medium,
                                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                                )
                            }
                        }
                    }
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(AppI18n.s(R.string.feature_preview), fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(
                    "${formatScore(totalScore)} / ${formatScore(fullScore)}",
                    fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                    fontFamily = FontFamily.Monospace,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }

        if (!readOnly && task.studentId == null && onAssignStudent != null) {
            Surface(
                color = semantic.warningContainer,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        AppI18n.s(R.string.grading_assign_student_prompt),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = semantic.warning,
                        modifier = Modifier.weight(1f),
                    )
                    Button(
                        enabled = !assigningStudent && activeStudents.isNotEmpty(),
                        onClick = { showStudentPicker = true },
                        shape = RoundedCornerShape(10.dp),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                    ) {
                        Text(AppI18n.s(R.string.grading_assign_student_btn), fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }

        if (loading && editable.isEmpty() && examPhotoBitmap == null && ocrWarnings.isEmpty() && stageLogs.isEmpty()) {
            Box(modifier = Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                    Text(AppI18n.s(R.string.feature_loading_questions), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (isFailed && !task.errorMessage.isNullOrBlank()) {
                    item(key = "failed_error_banner") {
                        Surface(
                            color = semantic.dangerContainer,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Icon(Icons.Rounded.Warning, contentDescription = null, tint = semantic.danger, modifier = Modifier.size(18.dp))
                                Text(
                                    text = task.errorMessage.orEmpty(),
                                    fontSize = 12.sp,
                                    color = semantic.danger,
                                )
                            }
                        }
                    }
                }

                if (examPhotoBitmap != null || examPhotoLoading) {
                    item(key = "exam_photo_preview") {
                        Surface(
                            color = semantic.cardTonalBg,
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(
                                        AppI18n.s(R.string.grading_exam_photo),
                                        style = MaterialTheme.typography.labelLarge,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                    if (examPhotoBitmap != null) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                        ) {
                                            Icon(
                                                Icons.Rounded.ZoomIn,
                                                contentDescription = null,
                                                tint = MaterialTheme.colorScheme.primary,
                                                modifier = Modifier.size(14.dp),
                                            )
                                            Text(
                                                AppI18n.s(R.string.grading_photo_tap_zoom),
                                                fontSize = 11.sp,
                                                color = MaterialTheme.colorScheme.primary,
                                            )
                                        }
                                    }
                                }
                                if (examPhotoBitmap != null) {
                                    Image(
                                        bitmap = examPhotoBitmap.asImageBitmap(),
                                        contentDescription = AppI18n.s(R.string.grading_exam_photo),
                                        contentScale = ContentScale.Fit,
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .height(210.dp)
                                            .clip(RoundedCornerShape(10.dp))
                                            .background(MaterialTheme.colorScheme.surface)
                                            .clickable {
                                                zoomPreview = examPhotoBitmap to AppI18n.s(R.string.grading_exam_photo)
                                            },
                                    )
                                } else {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp),
                                        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                                        Text(
                                            AppI18n.s(R.string.grading_loading_photo),
                                            fontSize = 12.sp,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                if (ocrWarnings.isNotEmpty()) {
                    item(key = "ocr_warnings") {
                        Surface(
                            color = semantic.warningContainer,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Icon(Icons.Rounded.Warning, contentDescription = null, tint = semantic.warning, modifier = Modifier.size(16.dp))
                                    Text(
                                        AppI18n.s(R.string.grading_ocr_warnings),
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        color = semantic.warning,
                                    )
                                }
                                ocrWarnings.forEach { w ->
                                    Text("• $w", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurface)
                                }
                            }
                        }
                    }
                }

                if (editable.isEmpty()) {
                    item(key = "questions_empty_hint") {
                        Surface(
                            color = semantic.cardTonalBg,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                AppI18n.s(R.string.feature_no_question_breakdown_ready),
                                fontSize = 13.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(14.dp),
                            )
                        }
                    }
                } else {
                    itemsIndexed(editable, key = { idx, q -> "${q.questionNo}_$idx" }) { idx, q ->
                        GradingQuestionCard(
                            question = q,
                            readOnly = !isEditable,
                            enabled = !busy,
                            onScoreChange = { nextScore ->
                                editable[idx] = q.copy(score = nextScore)
                            },
                            onPreviewBitmap = { bmp, title ->
                                zoomPreview = bmp to title
                            },
                        )
                    }
                }

                item(key = "overall_comment") {
                    OutlinedTextField(
                        value = overallComment,
                        onValueChange = { if (isEditable) overallComment = it },
                        readOnly = !isEditable,
                        enabled = !busy,
                        label = { Text(AppI18n.s(R.string.grading_overall_comment)) },
                        placeholder = { Text(AppI18n.s(R.string.grading_overall_comment_hint)) },
                        minLines = 2,
                        maxLines = 4,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                    )
                }

                if (stageLogs.isNotEmpty()) {
                    item(key = "stage_logs") {
                        Surface(
                            color = semantic.cardTonalBg,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                        ) {
                            Column(modifier = Modifier.fillMaxWidth()) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .heightIn(min = 48.dp)
                                        .clickable { stageLogsExpanded = !stageLogsExpanded }
                                        .padding(horizontal = 12.dp, vertical = 10.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(
                                        text = if (stageLogsExpanded) {
                                            AppI18n.s(R.string.grading_stage_logs_collapse)
                                        } else {
                                            AppI18n.s(R.string.grading_stage_logs_expand, stageLogs.size)
                                        },
                                        style = MaterialTheme.typography.labelLarge,
                                        fontWeight = FontWeight.SemiBold,
                                        color = MaterialTheme.colorScheme.onSurface,
                                    )
                                    Icon(
                                        imageVector = if (stageLogsExpanded) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (stageLogsExpanded) {
                                    Column(
                                        Modifier.padding(start = 12.dp, end = 12.dp, bottom = 12.dp),
                                        verticalArrangement = Arrangement.spacedBy(6.dp),
                                    ) {
                                        stageLogs.forEach { lg ->
                                            Row(
                                                modifier = Modifier.fillMaxWidth(),
                                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            ) {
                                                Text(
                                                    text = lg.stage.uppercase(),
                                                    fontSize = 11.sp,
                                                    fontFamily = FontFamily.Monospace,
                                                    fontWeight = FontWeight.SemiBold,
                                                    color = if (lg.level.equals("warn", ignoreCase = true) || lg.level.equals("error", ignoreCase = true)) {
                                                        semantic.warning
                                                    } else {
                                                        MaterialTheme.colorScheme.primary
                                                    },
                                                )
                                                Text(
                                                    text = lg.message,
                                                    fontSize = 11.sp,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                    modifier = Modifier.weight(1f),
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

        if (isFailed && onRetryTask != null) {
            Button(
                onClick = onRetryTask,
                enabled = !loading && !busy,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp),
            ) {
                if (retryingTask) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                } else {
                    Icon(Icons.Rounded.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                }
                Spacer(Modifier.width(6.dp))
                Text(AppI18n.s(R.string.action_retry), fontWeight = FontWeight.SemiBold)
            }
        } else if (isEditable) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (onSaveDraft != null) {
                    OutlinedButton(
                        onClick = { onSaveDraft(editable.toList(), overallComment) },
                        enabled = !loading && !busy,
                        shape = RoundedCornerShape(12.dp),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                        modifier = Modifier.heightIn(min = 50.dp),
                    ) {
                        if (savingDraft) {
                            CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                        } else {
                            Icon(Icons.Rounded.Save, contentDescription = null, modifier = Modifier.size(17.dp))
                        }
                        Spacer(Modifier.width(4.dp))
                        Text(AppI18n.s(R.string.grading_save_draft), fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                Button(
                    onClick = { onSaveAndAdopt(editable.toList(), overallComment) },
                    enabled = !loading && !busy && task.studentId != null,
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primary),
                    modifier = Modifier.weight(1f).heightIn(min = 50.dp),
                ) {
                    if (submitting) {
                        CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                    } else {
                        Icon(Icons.Rounded.CheckCircle, contentDescription = null, modifier = Modifier.size(18.dp))
                    }
                    Spacer(Modifier.width(6.dp))
                    Text(
                        AppI18n.s(R.string.feature_adopt_score_short, formatScore(totalScore), formatScore(fullScore)),
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
        Spacer(Modifier.height(6.dp))
    }

    if (showStudentPicker && onAssignStudent != null) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = task.studentId,
            title = if (task.studentId == null) AppI18n.s(R.string.grading_assign_student_btn) else AppI18n.s(R.string.grading_change_student),
            onSelect = { stu -> onAssignStudent(stu.id) },
            onDismiss = { showStudentPicker = false },
        )
    }

    zoomPreview?.let { (bmp, title) ->
        ExamPhotoZoomDialog(
            bitmap = bmp,
            title = title,
            onDismiss = { zoomPreview = null },
        )
    }
}
