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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.core.designsystem.tcStableTopBarWindowInsets
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.util.Locale
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.GradesDetailScreen() {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    var selectedExamId by remember(activeClassId) { mutableStateOf<String?>(null) }
    var summary by remember(activeClassId) { mutableStateOf<LiveBackendClient.ExamSummaryDto?>(null) }
    var examsLoading by remember { mutableStateOf(true) }
    var examsLoadError by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var summaryLoadError by remember { mutableStateOf<String?>(null) }
    var showCreateExamDialog by remember { mutableStateOf(false) }
    var creatingExam by remember { mutableStateOf(false) }
    val examsSeqRef = remember { AtomicLong(0L) }
    val summarySeqRef = remember { AtomicLong(0L) }

    suspend fun reloadExams(preferredExamId: String? = null) {
        val seq = examsSeqRef.incrementAndGet()
        val cid = activeClassId
        if (cid.isNullOrBlank()) {
            examsList = emptyList()
            examsLoadedClassId = null
            selectedExamId = null
            summary = null
            examsLoadError = null
            if (seq == examsSeqRef.get()) examsLoading = false
            return
        }
        examsLoading = true
        examsLoadError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.listExams(s, cid) } }
            if (seq == examsSeqRef.get() && activeClassId == cid) {
                examsList = fetched
                examsLoadedClassId = cid
                examsLoadError = null
                val targetId = preferredExamId?.takeIf { id -> fetched.any { it.id == id } }
                    ?: selectedExamId?.takeIf { id -> fetched.any { it.id == id } }
                    ?: fetched.firstOrNull()?.id
                selectedExamId = targetId
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (seq == examsSeqRef.get() && activeClassId == cid) {
                examsLoadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == examsSeqRef.get()) examsLoading = false
        }
    }

    suspend fun reloadSummary(eid: String?) {
        val seq = summarySeqRef.incrementAndGet()
        if (eid.isNullOrBlank()) {
            summary = null
            summaryLoadError = null
            if (seq == summarySeqRef.get()) loading = false
            return
        }
        loading = true
        summaryLoadError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.fetchExamSummary(s, eid) } }
            if (seq == summarySeqRef.get() && selectedExamId == eid) {
                summary = fetched
                summaryLoadError = null
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (seq == summarySeqRef.get() && selectedExamId == eid) {
                summary = null
                summaryLoadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == summarySeqRef.get()) loading = false
        }
    }

    LaunchedEffect(activeClassId) {
        summary = null
        selectedExamId = null
        reloadExams()
    }

    LaunchedEffect(selectedExamId) { reloadSummary(selectedExamId) }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                windowInsets = tcStableTopBarWindowInsets(),
                title = {
                    Column {
                        Text(AppI18n.s(R.string.grades_title), fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(activeClassName, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { navigateBack() }) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                    }
                },
                actions = {
                    TextButton(onClick = { navigateTo(AppRoutes.WRONG_QUESTIONS) }) {
                        Text(AppI18n.s(R.string.wq_title), style = MaterialTheme.typography.labelLarge, maxLines = 1, softWrap = false)
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
        floatingActionButton = {
            if (activeClassId != null) {
                FloatingActionButton(onClick = { showCreateExamDialog = true }) {
                    Icon(Icons.Rounded.Add, contentDescription = AppI18n.s(R.string.grades_new_exam))
                }
            }
        },
    ) { pad ->
        PullToRefreshBox(
            isRefreshing = examsLoading || loading,
            onRefresh = {
                if (!examsLoading && !loading) {
                    scope.launch {
                        reloadExams(selectedExamId)
                        reloadSummary(selectedExamId)
                    }
                }
            },
            modifier = Modifier.fillMaxSize().padding(pad),
        ) {
            if (examsLoading && examsList.isEmpty()) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(strokeWidth = 2.5.dp)
                }
            } else if (examsLoadError != null && examsList.isEmpty()) {
                Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                    TcErrorState(
                        message = examsLoadError.orEmpty(),
                        retryLabel = AppI18n.s(R.string.action_retry),
                        onRetry = { scope.launch { reloadExams() } },
                    )
                }
            } else if (examsList.isEmpty()) {
                Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp), contentAlignment = Alignment.Center) {
                    Text(AppI18n.s(R.string.grades_empty), color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                }
            } else {
                Column(modifier = Modifier.fillMaxSize()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(MaterialTheme.colorScheme.surface)
                            .horizontalScroll(rememberScrollState())
                            .padding(horizontal = 12.dp, vertical = 8.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        examsList.forEach { ex ->
                            FilterChip(
                                selected = selectedExamId == ex.id,
                                onClick = { selectedExamId = ex.id },
                                label = { Text(ex.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                            )
                        }
                    }
                    HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)

                    if (loading) {
                        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                            CircularProgressIndicator(strokeWidth = 2.5.dp)
                        }
                    } else if (summaryLoadError != null && summary == null) {
                        Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                            TcErrorState(
                                message = summaryLoadError.orEmpty(),
                                retryLabel = AppI18n.s(R.string.action_retry),
                                onRetry = { scope.launch { reloadSummary(selectedExamId) } },
                            )
                        }
                    } else {
                        val s = summary
                        if (s == null || s.items.isEmpty()) {
                            Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp), contentAlignment = Alignment.Center) {
                                Text(AppI18n.s(R.string.grades_no_scores), color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                            }
                        } else {
                            LazyColumn(
                                modifier = Modifier.fillMaxSize(),
                                contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 10.dp, bottom = 88.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                item {
                                    Surface(
                                        color = MaterialTheme.colorScheme.surface,
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier.fillMaxWidth(),
                                    ) {
                                        Row(
                                            modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp),
                                            horizontalArrangement = Arrangement.SpaceEvenly,
                                        ) {
                                            GradeStatCell(AppI18n.s(R.string.grades_avg), String.format(Locale.US, "%.1f", s.average))
                                            GradeStatCell(AppI18n.s(R.string.grades_high), String.format(Locale.US, "%.1f", s.highest))
                                            GradeStatCell(AppI18n.s(R.string.grades_pass_rate), "${s.passRate.toInt()}%")
                                            GradeStatCell(AppI18n.s(R.string.grades_exc_rate), "${s.excellentRate.toInt()}%")
                                        }
                                    }
                                }
                                items(s.items, key = { it.studentId }) { row ->
                                    Surface(
                                        color = MaterialTheme.colorScheme.surface,
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .clickable { navigateTo(AppRoutes.studentProfile(row.studentId)) },
                                    ) {
                                        Row(
                                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Column(modifier = Modifier.weight(1f)) {
                                                Text(row.studentName, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium)
                                                Text(row.studentNo, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                            }
                                            val effectivePassScore = s.passScore
                                                ?: examsList.firstOrNull { it.id == s.examId }?.passScore
                                                ?: (s.fullScore * 0.6)
                                            Text(
                                                text = String.format(Locale.US, "%.1f", row.score),
                                                fontSize = 18.sp,
                                                fontWeight = FontWeight.Bold,
                                                fontFamily = FontFamily.Monospace,
                                                color = if (row.score >= effectivePassScore) MaterialTheme.colorScheme.primary else semantic.danger,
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
                            reloadExams(preferredExamId = created.id)
                        }.onSuccess {
                            showCreateExamDialog = false
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.grades_exam_created_toast))
                        }.onFailure { err ->
                            snackbarHostState.showSnackbar(
                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                            )
                        }
                    } finally {
                        creatingExam = false
                    }
                }
            },
        )
    }
}

@Composable
private fun GradeStatCell(label: String, value: String) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = 18.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
        Spacer(Modifier.height(2.dp))
        Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
