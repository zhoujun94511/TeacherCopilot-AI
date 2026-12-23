package com.teachercopilot.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcSkeletonList
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.GradingReviewDetailScreen(taskId: String) {
    val context = LocalContext.current
    val existingFromList = gradingTasks.firstOrNull { it.id == taskId } ?: reviewingTask?.takeIf { it.id == taskId }
    var fetchedTask by remember(taskId) { mutableStateOf(existingFromList) }
    var taskRoster by remember(taskId) {
        mutableStateOf(
            if (existingFromList?.classId.isNullOrBlank() || existingFromList?.classId == activeClassId) {
                students
            } else {
                emptyList()
            },
        )
    }
    var loadError by remember(taskId) { mutableStateOf<String?>(null) }
    var assigningStudent by remember(taskId) { mutableStateOf(false) }
    var examFileId by remember(taskId) { mutableStateOf<String?>(null) }
    var examPhotoBitmap by remember(taskId) { mutableStateOf<Bitmap?>(null) }
    var examPhotoLoading by remember(taskId) { mutableStateOf(false) }
    var ocrWarnings by remember(taskId) { mutableStateOf<List<String>>(emptyList()) }
    var stageLogs by remember(taskId) { mutableStateOf<List<AiTaskStageLogDto>>(emptyList()) }
    val loadSeqRef = remember(taskId) { AtomicLong(0L) }
    val task = fetchedTask ?: existingFromList

    suspend fun loadTaskAndQuestions() {
        val seq = loadSeqRef.incrementAndGet()
        reviewQuestions = emptyList()
        reviewQuestionsLoading = true
        loadError = null
        try {
            val payload = withAutoRefresh { s ->
                withCancellableIo { api.fetchGradingTaskDetail(s, taskId, fetchedTask ?: existingFromList) }
            }
            if (seq != loadSeqRef.get()) return
            val detail = payload.task
            fetchedTask = detail
            reviewingTask = detail
            reviewQuestions = payload.questions
            examFileId = payload.fileId
            ocrWarnings = payload.ocrWarnings
            stageLogs = payload.logs
            val targetClassId = detail.classId
            if (!targetClassId.isNullOrBlank() && targetClassId != activeClassId) {
                taskRoster = emptyList()
                val crossClassStudents = try {
                    withAutoRefresh { s -> withCancellableIo { api.listStudents(s, targetClassId) } }
                } catch (ce: CancellationException) {
                    throw ce
                } catch (_: Exception) {
                    withContext(Dispatchers.IO) { runCatching { db.listStudents(targetClassId) }.getOrDefault(emptyList()) }
                }
                if (seq == loadSeqRef.get()) taskRoster = crossClassStudents
            } else {
                taskRoster = students
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get()) {
                loadError = toTeacherErrorMessage(context, e, R.string.grading_load_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) reviewQuestionsLoading = false
        }
    }

    LaunchedEffect(taskId) { loadTaskAndQuestions() }

    LaunchedEffect(examFileId) {
        val fid = examFileId ?: return@LaunchedEffect
        examPhotoLoading = true
        try {
            val cachedBytes = withContext(Dispatchers.IO) { GradingImageCache.get(context, fid) }
            val bytes = cachedBytes ?: withAutoRefresh { s ->
                withCancellableIo { api.downloadFileBytes(s, fid) }
            }.also { downloaded ->
                withContext(Dispatchers.IO) { GradingImageCache.put(context, fid, downloaded) }
            }
            val decoded = withContext(Dispatchers.IO) {
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                var sample = 1
                while (bounds.outWidth / sample > 1440 || bounds.outHeight / sample > 1440) {
                    sample *= 2
                }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
            }
            if (examFileId == fid) examPhotoBitmap = decoded
        } catch (ce: CancellationException) {
            throw ce
        } catch (_: Exception) {
            // Photo preview is optional; ignore transient download error
        } finally {
            if (examFileId == fid) examPhotoLoading = false
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = task?.examTitle?.takeIf { it.isNotBlank() } ?: AppI18n.s(R.string.dash_ai_review),
                subtitle = task?.studentName,
                onBack = { navigateBack() },
            )
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            if (task != null) {
                val isReadOnly = task.status == "completed" || task.status == "adopted"
                var adopting by remember(task.id) { mutableStateOf(false) }
                var savingDraft by remember(task.id) { mutableStateOf(false) }
                var retryingTask by remember(task.id) { mutableStateOf(false) }
                QuestionReviewSheetContent(
                    task = task,
                    initialQuestions = reviewQuestions,
                    loading = reviewQuestionsLoading,
                    submitting = adopting,
                    savingDraft = savingDraft,
                    retryingTask = retryingTask,
                    readOnly = isReadOnly,
                    students = activeStudentsOf(taskRoster),
                    assigningStudent = assigningStudent,
                    examPhotoBitmap = examPhotoBitmap,
                    examPhotoLoading = examPhotoLoading,
                    ocrWarnings = ocrWarnings,
                    stageLogs = stageLogs,
                    onAssignStudent = { stuId ->
                        if (assigningStudent || isReadOnly) return@QuestionReviewSheetContent
                        assigningStudent = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.assignTaskStudent(s, task.id, stuId) }
                                    }
                                }.onSuccess { (assignedId, assignedName) ->
                                    val resolvedName = assignedName.ifBlank {
                                        taskRoster.firstOrNull { it.id == assignedId }?.name ?: task.studentName
                                    }
                                    val updated = task.copy(studentId = assignedId, studentName = resolvedName)
                                    fetchedTask = updated
                                    reviewingTask = updated
                                    gradingTasks = gradingTasks.map { if (it.id == task.id) updated else it }
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.grading_student_assigned, resolvedName))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                assigningStudent = false
                            }
                        }
                    },
                    onSaveDraft = { edited, overallComment ->
                        if (savingDraft || adopting || isReadOnly) return@QuestionReviewSheetContent
                        savingDraft = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    val commentToSave = overallComment.trim()
                                    withAutoRefresh { s ->
                                        withCancellableIo {
                                            api.saveGradingReview(
                                                session = s,
                                                taskId = task.id,
                                                questions = edited,
                                                overallComment = commentToSave,
                                                fallbackTotalScore = task.totalScore,
                                            )
                                        }
                                    }
                                    val nextTotal = resolveGradingReviewTotalScore(edited, task.totalScore)
                                    val updated = task.copy(totalScore = nextTotal, overallComment = commentToSave)
                                    fetchedTask = updated
                                    reviewingTask = updated
                                    reviewQuestions = edited
                                    gradingTasks = gradingTasks.map { if (it.id == task.id) updated else it }
                                }.onSuccess {
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.grading_draft_saved))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                savingDraft = false
                            }
                        }
                    },
                    onRetryTask = {
                        if (retryingTask) return@QuestionReviewSheetContent
                        retryingTask = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s -> withCancellableIo { api.retryAiTask(s, task.id) } }
                                    gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                                }.onSuccess {
                                    navigateBackIfCurrent(AppRoutes.GRADING_REVIEW)
                                    scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.tasks_retry_queued)) }
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                retryingTask = false
                            }
                        }
                    },
                    onSaveAndAdopt = { edited, overallComment ->
                        if (adopting) return@QuestionReviewSheetContent
                        adopting = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    val commentToSave = overallComment.trim()
                                    if (edited.isNotEmpty() || commentToSave != task.overallComment.trim()) {
                                        withAutoRefresh { s ->
                                            withCancellableIo {
                                                api.saveGradingReview(
                                                    session = s,
                                                    taskId = task.id,
                                                    questions = edited,
                                                    overallComment = commentToSave,
                                                    fallbackTotalScore = task.totalScore,
                                                )
                                            }
                                        }
                                    }
                                    withAutoRefresh { s -> withCancellableIo { api.adoptGradingTask(s, task.id) } }
                                    gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                                    suspendRunCatching { withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, activeClassId) } } }
                                        .onSuccess { dashboardOverview = it }
                                }.onSuccess {
                                    navigateBackIfCurrent(AppRoutes.GRADING_REVIEW)
                                    scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_adopted_as_official_score)) }
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                adopting = false
                            }
                        }
                    },
                )
            } else if (loadError != null) {
                Column(
                    modifier = Modifier.fillMaxSize().padding(24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
                ) {
                    Text(loadError.orEmpty(), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                    OutlinedButton(
                        onClick = { scope.launch { loadTaskAndQuestions() } },
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Text(AppI18n.s(R.string.action_retry))
                    }
                }
            } else {
                TcSkeletonList(count = 4, modifier = Modifier.padding(16.dp))
            }
        }
    }
}
