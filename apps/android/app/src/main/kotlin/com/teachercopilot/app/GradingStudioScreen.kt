package com.teachercopilot.app

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.GradingStudioDetailScreen() {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var showQcConfirmDialog by remember { mutableStateOf(false) }
    var showStudentPicker by remember { mutableStateOf(false) }
    var showCreateExamDialog by remember { mutableStateOf(false) }
    var creatingExam by remember { mutableStateOf(false) }
    var examsLoading by remember { mutableStateOf(false) }

    val batchPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.PickMultipleVisualMedia(20),
    ) { uris ->
        if (uris.isEmpty() || gradingUploading) return@rememberLauncherForActivityResult
        val cid = activeClassId ?: return@rememberLauncherForActivityResult
        val eid = selectedGradingExamId ?: return@rememberLauncherForActivityResult
        gradingUploading = true
        scope.launch {
            try {
                val uploadOutcome = uploadBatchBounded(items = uris, maxConcurrency = 3) { idx, uri ->
                    val bytes = withContext(Dispatchers.IO) {
                        TcImageCompressor.compressUriUnder2Mb(context, uri, includePreview = false)?.bytes
                    }
                    if (bytes != null && bytes.isNotEmpty()) {
                        val fname = "batch_exam_${System.currentTimeMillis()}_$idx.jpg"
                        withAutoRefresh { s -> withCancellableIo { api.uploadExamPhoto(s, bytes, fname) } }
                    } else {
                        null
                    }
                }
                val fileIds = uploadOutcome.fileIds
                val failedCount = uploadOutcome.failedCount
                if (fileIds.isNotEmpty()) {
                    val res = withAutoRefresh { s ->
                        withCancellableIo {
                            api.batchCreateGradingTasks(s, cid, eid, fileIds, answerKey = gradingAnswerKey)
                        }
                    }
                    gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                    navigateBackIfCurrent(AppRoutes.GRADING_STUDIO)
                    val msg = if (failedCount > 0) {
                        AppI18n.s(R.string.batch_grading_queued_partial, res.createdCount, res.matchedCount, res.unmatchedCount, failedCount)
                    } else {
                        AppI18n.s(R.string.batch_grading_queued, res.createdCount, res.matchedCount, res.unmatchedCount)
                    }
                    scope.launch { snackbarHostState.showSnackbar(msg) }
                } else if (failedCount > 0) {
                    snackbarHostState.showSnackbar(AppI18n.s(R.string.batch_grading_all_failed))
                }
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                snackbarHostState.showSnackbar(toTeacherErrorMessage(context, e, R.string.err_generic_retry))
            } finally {
                gradingUploading = false
            }
        }
    }

    LaunchedEffect(activeClassId) {
        val cid = activeClassId ?: return@LaunchedEffect
        examsLoading = true
        try {
            suspendRunCatching {
                val fetchedExams = withAutoRefresh { s -> withCancellableIo { api.listExams(s, cid) } }
                if (activeClassId != cid) return@suspendRunCatching
                examsList = fetchedExams
                examsLoadedClassId = cid
                if (examsList.none { it.id == selectedGradingExamId }) selectedGradingExamId = examsList.firstOrNull()?.id
            }
        } finally {
            examsLoading = false
        }
    }

    LaunchedEffect(activeStudents) {
        if (activeStudents.none { it.id == selectedGradingStudentId }) {
            selectedGradingStudentId = activeStudents.firstOrNull()?.id
        }
    }

    val gradingPreviewBmp = gradingSelectedImagePayload?.preview ?: gradingSelectedPhotoBitmap
    LaunchedEffect(gradingImageToken) {
        val token = gradingImageToken
        val payload = gradingSelectedImagePayload
        val bmp = payload?.preview ?: gradingSelectedPhotoBitmap ?: return@LaunchedEffect
        if (gradingPreUploadedImageToken == token && !gradingPreUploadedFileId.isNullOrBlank()) {
            return@LaunchedEffect
        }
        gradingQcChecking = true
        try {
            val bytes = withContext(Dispatchers.IO) {
                payload?.bytes ?: TcImageCompressor.compressBitmapUnder2Mb(bmp, includePreview = false).bytes
            }
            val fname = "android_exam_${System.currentTimeMillis()}.jpg"
            val fid = withAutoRefresh { s -> withCancellableIo { api.uploadExamPhoto(s, bytes, fname) } }
            if (gradingImageToken != token) return@LaunchedEffect
            gradingPreUploadedFileId = fid
            gradingPreUploadedFilename = fname
            gradingPreUploadedImageToken = token
            val qc = withAutoRefresh { s -> withCancellableIo { api.checkGradingPhotoQuality(s, fid) } }
            if (gradingImageToken == token) {
                gradingQcResult = qc
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (_: Exception) {
            // Non-blocking: submit path will upload fresh if pre-check failed
        } finally {
            if (gradingImageToken == token) gradingQcChecking = false
        }
    }

    fun executeSingleSubmit() {
        if (gradingUploading) return
        val cid = activeClassId ?: return
        val eid = selectedGradingExamId ?: return
        val sid = selectedGradingStudentId ?: return
        val token = gradingImageToken
        val payload = gradingSelectedImagePayload
        val bmp = payload?.preview ?: gradingSelectedPhotoBitmap ?: return
        val cachedFileId = if (gradingPreUploadedImageToken == token) gradingPreUploadedFileId else null
        val cachedFilename = if (gradingPreUploadedImageToken == token) gradingPreUploadedFilename else null
        gradingUploading = true
        scope.launch {
            try {
                val fname = cachedFilename ?: "android_exam_${System.currentTimeMillis()}.jpg"
                val fileId = cachedFileId ?: run {
                    val bytes = withContext(Dispatchers.IO) {
                        payload?.bytes ?: TcImageCompressor.compressBitmapUnder2Mb(bmp, includePreview = false).bytes
                    }
                    withAutoRefresh { s -> withCancellableIo { api.uploadExamPhoto(s, bytes, fname) } }
                }
                withAutoRefresh { s ->
                    withCancellableIo {
                        api.createGradingTask(s, cid, eid, sid, fileId, fname, answerKey = gradingAnswerKey)
                    }
                }
                gradingTasks = withAutoRefresh { s -> withCancellableIo { api.listAiTasks(s) } }
                clearGradingSelectedImage()
                navigateBackIfCurrent(AppRoutes.GRADING_STUDIO)
                scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.sheet_exam_uploaded_grading_queued)) }
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                snackbarHostState.showSnackbar(toTeacherErrorMessage(context, e, R.string.err_generic_retry))
            } finally {
                gradingUploading = false
            }
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.action_ai_grading),
                subtitle = activeClassName,
                onBack = { navigateBack() },
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    AppI18n.s(R.string.detail_select_exam),
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary,
                )
                if (activeClassId != null && examsList.isNotEmpty()) {
                    TextButton(
                        onClick = { showCreateExamDialog = true },
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Text(AppI18n.s(R.string.grading_create_exam_cta), fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            if (examsList.isEmpty() && !examsLoading) {
                // A-UX-4: Inline empty-exam card with "+ New Exam" CTA so teachers are never stuck
                Surface(
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    shape = RoundedCornerShape(14.dp),
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                        horizontalAlignment = Alignment.Start,
                    ) {
                        Text(
                            text = AppI18n.s(R.string.grading_no_exams_hint),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        FilledTonalButton(
                            enabled = activeClassId != null,
                            onClick = { showCreateExamDialog = true },
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Icon(Icons.Rounded.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp))
                            Text(AppI18n.s(R.string.grades_new_exam), fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            } else {
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    examsList.forEach { ex ->
                        val sel = selectedGradingExamId == ex.id
                        Surface(
                            color = if (sel) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .clickable { selectedGradingExamId = ex.id },
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                            ) {
                                Text(
                                    text = "${ex.title} (${ex.subject})",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = if (sel) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }

            Text(AppI18n.s(R.string.detail_select_student), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            StudentSelectorField(
                students = activeStudents,
                selectedStudentId = selectedGradingStudentId,
                onClick = { if (activeStudents.isNotEmpty()) showStudentPicker = true },
                enabled = activeStudents.isNotEmpty(),
            )

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                Button(
                    onClick = { launchCameraWithPermission(PhotoTarget.GRADING_STUDIO) },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) {
                    Icon(Icons.Rounded.CameraAlt, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(AppI18n.s(R.string.sheet_camera), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                OutlinedButton(
                    onClick = { launchPhotoPicker(PhotoTarget.GRADING_STUDIO, PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) {
                    Icon(Icons.Rounded.PhotoLibrary, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(AppI18n.s(R.string.sheet_gallery), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }

            OutlinedButton(
                enabled = !gradingUploading && selectedGradingExamId != null,
                onClick = { batchPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            ) {
                Icon(Icons.Rounded.PhotoLibrary, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text(AppI18n.s(R.string.batch_grading_pick), maxLines = 1, overflow = TextOverflow.Ellipsis)
            }

            OutlinedTextField(
                value = gradingAnswerKey,
                onValueChange = { gradingAnswerKey = it },
                label = { Text(AppI18n.s(R.string.grading_answer_key_label)) },
                placeholder = { Text(AppI18n.s(R.string.grading_answer_key_hint)) },
                minLines = 2,
                maxLines = 4,
                modifier = Modifier.fillMaxWidth(),
            )

            gradingPreviewBmp?.let { bmp ->
                val meta = gradingSelectedImagePayload
                TcCompressedImagePreviewCard(
                    bitmap = bmp,
                    originalBytes = meta?.originalBytes ?: 0,
                    compressedBytes = meta?.compressedBytes ?: 0,
                    width = meta?.width ?: bmp.width,
                    height = meta?.height ?: bmp.height,
                    onRemove = { clearGradingSelectedImage() },
                )
                if (gradingQcChecking) {
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                            Text(
                                text = AppI18n.s(R.string.grading_qc_checking),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                } else {
                    gradingQcResult?.let { qc ->
                        if (qc.warnings.isEmpty()) {
                            Surface(
                                color = semantic.successContainer,
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Row(
                                    modifier = Modifier.padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    Icon(
                                        Icons.Rounded.CheckCircle,
                                        contentDescription = null,
                                        tint = semantic.success,
                                        modifier = Modifier.size(18.dp),
                                    )
                                    Text(
                                        text = AppI18n.s(R.string.grading_qc_passed),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = semantic.success,
                                    )
                                }
                            }
                        } else {
                            Surface(
                                color = semantic.warningContainer,
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Column(
                                    modifier = Modifier.padding(12.dp),
                                    verticalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                    ) {
                                        Icon(
                                            Icons.Rounded.WarningAmber,
                                            contentDescription = null,
                                            tint = semantic.warning,
                                            modifier = Modifier.size(18.dp),
                                        )
                                        Text(
                                            text = AppI18n.s(R.string.grading_qc_warning_title),
                                            style = MaterialTheme.typography.labelLarge,
                                            color = semantic.warning,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                    }
                                    qc.warnings.forEach { w ->
                                        Text("• $w", style = MaterialTheme.typography.bodySmall)
                                    }
                                    TextButton(
                                        onClick = { launchCameraWithPermission(PhotoTarget.GRADING_STUDIO) },
                                        modifier = Modifier.heightIn(min = 48.dp),
                                    ) {
                                        Text(AppI18n.s(R.string.grading_qc_retake), fontWeight = FontWeight.SemiBold)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Button(
                enabled = !gradingUploading && !gradingQcChecking && gradingPreviewBmp != null && selectedGradingExamId != null && selectedGradingStudentId != null,
                onClick = {
                    if (gradingUploading) return@Button
                    if ((gradingQcResult?.warnings?.isNotEmpty()) == true) {
                        showQcConfirmDialog = true
                    } else {
                        executeSingleSubmit()
                    }
                },
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp),
            ) {
                Text(
                    if (gradingUploading) AppI18n.s(R.string.sheet_uploading) else AppI18n.s(R.string.sheet_upload_grade),
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }

    if (showQcConfirmDialog) {
        AlertDialog(
            onDismissRequest = { showQcConfirmDialog = false },
            title = { Text(AppI18n.s(R.string.grading_qc_confirm_title)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    gradingQcResult?.warnings?.forEach { w ->
                        Text("• $w", style = MaterialTheme.typography.bodySmall)
                    }
                }
            },
            confirmButton = {
                TextButton(
                    enabled = !gradingUploading,
                    onClick = {
                        if (gradingUploading) return@TextButton
                        showQcConfirmDialog = false
                        executeSingleSubmit()
                    },
                ) {
                    Text(AppI18n.s(R.string.grading_qc_submit_anyway))
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        showQcConfirmDialog = false
                        launchCameraWithPermission(PhotoTarget.GRADING_STUDIO)
                    },
                ) {
                    Text(AppI18n.s(R.string.grading_qc_retake), fontWeight = FontWeight.SemiBold)
                }
            },
        )
    }

    if (showCreateExamDialog) {
        val defaultSubject = remember(appLocale) {
            TeacherPreferences.getLastUsedSubject(context, AppI18n.s(R.string.recitation_default_subject))
        }
        QuickCreateExamDialog(
            defaultSubject = defaultSubject,
            creating = creatingExam,
            onDismiss = { showCreateExamDialog = false },
            onCreate = { title, subject, fullScore, examDate ->
                val cid = activeClassId ?: return@QuickCreateExamDialog
                if (creatingExam) return@QuickCreateExamDialog
                creatingExam = true
                scope.launch {
                    try {
                        suspendRunCatching {
                            val created = withAutoRefresh { s ->
                                withCancellableIo { api.createExam(s, cid, title, subject, fullScore, examDate) }
                            }
                            TeacherPreferences.saveLastUsedSubject(context, subject)
                            val refreshed = withAutoRefresh { s -> withCancellableIo { api.listExams(s, cid) } }
                            created to refreshed
                        }.onSuccess { (created, refreshed) ->
                            if (activeClassId == cid) {
                                examsList = refreshed
                                examsLoadedClassId = cid
                                selectedGradingExamId = created.id
                            }
                            showCreateExamDialog = false
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.grades_exam_created_toast))
                        }.onFailure { err ->
                            snackbarHostState.showSnackbar(toTeacherErrorMessage(context, err, R.string.err_generic_retry))
                        }
                    } finally {
                        creatingExam = false
                    }
                }
            },
        )
    }

    if (showStudentPicker) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = selectedGradingStudentId,
            onSelect = { stu -> selectedGradingStudentId = stu.id },
            onDismiss = { showStudentPicker = false },
        )
    }
}
