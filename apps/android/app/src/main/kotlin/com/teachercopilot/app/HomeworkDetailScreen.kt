package com.teachercopilot.app

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.teachercopilot.core.designsystem.TcDetailTopBar
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.HomeworkDetailScreen() {
    val context = LocalContext.current
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var refreshing by remember { mutableStateOf(false) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var remindingHwId by remember { mutableStateOf<String?>(null) }
    var draftNoticeDialogText by remember { mutableStateOf<String?>(null) }
    var statsMap by remember(activeClassId) { mutableStateOf<Map<String, HomeworkStatsDto>>(emptyMap()) }
    var showCreateHwDialog by remember { mutableStateOf(false) }
    var creatingHw by remember { mutableStateOf(false) }
    var activeCheckinHw by remember { mutableStateOf<HomeworkItemDto?>(null) }
    var checkinSubmissions by remember { mutableStateOf<List<HomeworkSubmissionDto>>(emptyList()) }
    var checkinLoading by remember { mutableStateOf(false) }
    var checkinLoadError by remember { mutableStateOf<String?>(null) }
    var checkinLoadSeq by remember { mutableIntStateOf(0) }
    var checkinSaving by remember { mutableStateOf(false) }
    val loadSeqRef = remember { AtomicLong(0L) }

    fun loadCheckinSubmissions(hw: HomeworkItemDto) {
        activeCheckinHw = hw
        checkinSubmissions = emptyList()
        checkinLoadError = null
        checkinLoading = true
        checkinLoadSeq += 1
        val seq = checkinLoadSeq
        scope.launch {
            try {
                suspendRunCatching {
                    withAutoRefresh { s -> withCancellableIo { api.listHomeworkSubmissions(s, hw.id) } }
                }.onSuccess { subs ->
                    if (seq == checkinLoadSeq && activeCheckinHw?.id == hw.id) {
                        checkinSubmissions = subs
                        checkinLoadError = null
                    }
                }.onFailure { err ->
                    if (seq == checkinLoadSeq && activeCheckinHw?.id == hw.id) {
                        checkinLoadError = toTeacherErrorMessage(context, err, R.string.homework_submissions_load_failed)
                    }
                }
            } finally {
                if (seq == checkinLoadSeq && activeCheckinHw?.id == hw.id) {
                    checkinLoading = false
                }
            }
        }
    }

    suspend fun reloadHomeworkStats(items: List<HomeworkItemDto>, cid: String, seq: Long) {
        val loaded = coroutineScope {
            items.take(20).map { hw ->
                async {
                    hw.id to suspendRunCatching {
                        withAutoRefresh { s -> withCancellableIo { api.getHomeworkStats(s, hw.id) } }
                    }.getOrNull()
                }
            }.awaitAll()
        }
        if (seq == loadSeqRef.get() && activeClassId == cid) {
            statsMap = loaded.mapNotNull { (id, st) -> st?.let { id to it } }.toMap()
        }
    }

    suspend fun reloadHomeworks() {
        val cid = activeClassId ?: return
        val seq = loadSeqRef.incrementAndGet()
        refreshing = true
        loadError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.listHomeworks(s, cid) } }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                homeworkList = fetched
                loadError = null
                reloadHomeworkStats(fetched, cid, seq)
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
    LaunchedEffect(activeClassId) { reloadHomeworks() }

    fun triggerRemind(hwId: String) {
        if (remindingHwId != null) return
        remindingHwId = hwId
        scope.launch {
            try {
                suspendRunCatching {
                    withAutoRefresh { s -> withCancellableIo { api.remindHomework(s, hwId) } }
                }.onSuccess { (cnt, draftNotice) ->
                    if (cnt > 0 && draftNotice.isNotBlank()) {
                        draftNoticeDialogText = draftNotice
                    }
                    snackbarHostState.showSnackbar(
                        if (cnt > 0) AppI18n.s(R.string.sheet_generated_reminder_for_student, cnt)
                        else AppI18n.s(R.string.sheet_all_students_submitted),
                    )
                }.onFailure { err ->
                    snackbarHostState.showSnackbar(
                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                    )
                }
            } finally {
                remindingHwId = null
            }
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.dash_homework),
                subtitle = activeClassName,
                onBack = { navigateBack() },
            )
        },
        floatingActionButton = {
            if (activeClassId != null) {
                FloatingActionButton(onClick = { showCreateHwDialog = true }) {
                    Icon(Icons.Rounded.Add, contentDescription = AppI18n.s(R.string.homework_create_title))
                }
            }
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = { if (!refreshing) scope.launch { reloadHomeworks() } },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            HomeworkReminderSheetContent(
                homeworks = homeworkList,
                statsByHomeworkId = statsMap,
                remindingHwId = remindingHwId,
                loadError = loadError,
                onRetry = { scope.launch { reloadHomeworks() } },
                onSelectHomework = { hw -> loadCheckinSubmissions(hw) },
                onRemind = ::triggerRemind,
            )
        }
    }

    if (showCreateHwDialog) {
        val defaultSubj = remember(appLocale) {
            TeacherPreferences.getLastUsedSubject(context, AppI18n.s(R.string.recitation_default_subject))
        }
        CreateHomeworkDialog(
            defaultSubject = defaultSubj,
            creating = creatingHw,
            onDismiss = { showCreateHwDialog = false },
            onCreate = { title, subject, content ->
                val cid = activeClassId ?: return@CreateHomeworkDialog
                if (creatingHw) return@CreateHomeworkDialog
                creatingHw = true
                scope.launch {
                    try {
                        suspendRunCatching {
                            withAutoRefresh { s ->
                                withCancellableIo { api.createHomework(s, cid, title, subject, content) }
                            }
                            TeacherPreferences.saveLastUsedSubject(context, subject)
                            reloadHomeworks()
                        }.onSuccess {
                            showCreateHwDialog = false
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.homework_created_toast))
                        }.onFailure { err ->
                            snackbarHostState.showSnackbar(
                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                            )
                        }
                    } finally {
                        creatingHw = false
                    }
                }
            },
        )
    }

    activeCheckinHw?.let { hw ->
        HomeworkSubmissionsSheet(
            homework = hw,
            submissions = checkinSubmissions,
            activeStudents = activeStudents,
            loading = checkinLoading,
            loadError = checkinLoadError,
            saving = checkinSaving,
            reminding = remindingHwId == hw.id,
            onDismiss = {
                checkinLoadSeq += 1
                activeCheckinHw = null
                checkinLoadError = null
                checkinLoading = false
            },
            onRetry = { loadCheckinSubmissions(hw) },
            onRemind = { triggerRemind(hw.id) },
            onSave = { updates ->
                if (checkinSaving || checkinLoading || checkinLoadError != null) return@HomeworkSubmissionsSheet
                checkinSaving = true
                scope.launch {
                    try {
                        suspendRunCatching {
                            val updated = withAutoRefresh { s ->
                                withCancellableIo { api.upsertHomeworkSubmissions(s, hw.id, updates) }
                            }
                            val freshStats = withAutoRefresh { s ->
                                withCancellableIo { api.getHomeworkStats(s, hw.id) }
                            }
                            updated to freshStats
                        }.onSuccess { (cnt, freshStats) ->
                            statsMap = statsMap + (hw.id to freshStats)
                            activeCheckinHw = null
                            snackbarHostState.showSnackbar(AppI18n.s(R.string.homework_submissions_saved, cnt))
                        }.onFailure { err ->
                            snackbarHostState.showSnackbar(
                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                            )
                        }
                    } finally {
                        checkinSaving = false
                    }
                }
            },
        )
    }

    draftNoticeDialogText?.let { notice ->
        AlertDialog(
            onDismissRequest = { draftNoticeDialogText = null },
            title = { Text(AppI18n.s(R.string.homework_draft_notice_title)) },
            text = {
                Text(
                    text = notice,
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        draftNoticeDialogText = null
                        val sendIntent = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_TEXT, notice)
                        }
                        val chooser = Intent.createChooser(sendIntent, AppI18n.s(R.string.action_share))
                        if (context !is android.app.Activity) {
                            chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        }
                        runCatching { context.startActivity(chooser) }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_share))
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                        cm?.setPrimaryClip(ClipData.newPlainText("homework_notice", notice))
                        draftNoticeDialogText = null
                        scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.action_copied)) }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_copy))
                }
            },
        )
    }
}
