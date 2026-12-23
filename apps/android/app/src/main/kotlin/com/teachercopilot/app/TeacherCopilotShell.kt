package com.teachercopilot.app

import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.selection.selectable
import com.teachercopilot.core.designsystem.tcStableNavigationBarsWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Assignment
import androidx.compose.material.icons.rounded.Assessment
import androidx.compose.material.icons.rounded.EventSeat
import androidx.compose.material.icons.rounded.MenuBook
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.teachercopilot.core.designsystem.SyncStatusBanner
import com.teachercopilot.core.designsystem.tcStableTopBarWindowInsets
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.time.LocalDate
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.TeacherCopilotShell(
    navTabs: List<NavTab>,
    themePref: ThemePreference,
    showInAppCamera: Boolean,
    onCloseInAppCamera: () -> Unit,
) {
    val semantic = TeacherTheme.semantic
    val context = LocalContext.current
    var classMenuOpen by remember { mutableStateOf(false) }
    var classToolsMenuOpen by remember { mutableStateOf(false) }
    var showAttendanceHistory by remember { mutableStateOf(false) }
    var historySessions by remember { mutableStateOf<List<AttendanceSessionSummaryDto>>(emptyList()) }
    var selectedHistorySession by remember { mutableStateOf<AttendanceSessionSummaryDto?>(null) }
    var historyRecords by remember { mutableStateOf<List<AttendanceSessionRecordDto>>(emptyList()) }
    var historyError by remember { mutableStateOf<String?>(null) }
    var loadingHistorySessions by remember { mutableStateOf(false) }
    var loadingHistoryRecords by remember { mutableStateOf(false) }
    val historyLoadSeqRef = remember { AtomicLong(0L) }

    LaunchedEffect(activeClassId) {
        historyLoadSeqRef.incrementAndGet()
        historySessions = emptyList()
        selectedHistorySession = null
        historyRecords = emptyList()
        historyError = null
        loadingHistorySessions = false
        loadingHistoryRecords = false
    }

    fun loadHistorySessions(cid: String) {
        val seq = historyLoadSeqRef.incrementAndGet()
        showAttendanceHistory = true
        historySessions = emptyList()
        selectedHistorySession = null
        historyRecords = emptyList()
        historyError = null
        loadingHistorySessions = true
        loadingHistoryRecords = false
        scope.launch {
            try {
                suspendRunCatching {
                    withAutoRefresh { s -> withCancellableIo { api.listAttendanceSessions(s, cid) } }
                }.onSuccess { list ->
                    if (seq == historyLoadSeqRef.get() && activeClassId == cid) {
                        historySessions = list
                        historyError = null
                    }
                }.onFailure { err ->
                    if (seq == historyLoadSeqRef.get() && activeClassId == cid) {
                        historyError = toTeacherErrorMessage(context, err, R.string.attendance_history_load_failed)
                    }
                }
            } finally {
                if (seq == historyLoadSeqRef.get() && activeClassId == cid) {
                    loadingHistorySessions = false
                }
            }
        }
    }

    fun loadHistoryRecords(sess: AttendanceSessionSummaryDto) {
        val cid = activeClassId ?: return
        val seq = historyLoadSeqRef.incrementAndGet()
        selectedHistorySession = sess
        historyRecords = emptyList()
        historyError = null
        loadingHistoryRecords = true
        scope.launch {
            try {
                suspendRunCatching {
                    withAutoRefresh { s -> withCancellableIo { api.listAttendanceSessionRecords(s, sess.id) } }
                }.onSuccess { recs ->
                    if (seq == historyLoadSeqRef.get() && activeClassId == cid && selectedHistorySession?.id == sess.id) {
                        historyRecords = recs
                        historyError = null
                    }
                }.onFailure { err ->
                    if (seq == historyLoadSeqRef.get() && activeClassId == cid && selectedHistorySession?.id == sess.id) {
                        historyError = toTeacherErrorMessage(context, err, R.string.attendance_history_load_failed)
                    }
                }
            } finally {
                if (seq == historyLoadSeqRef.get() && activeClassId == cid && selectedHistorySession?.id == sess.id) {
                    loadingHistoryRecords = false
                }
            }
        }
    }
    val navController = rememberNavController()
    navigateToFn = { route ->
        navController.navigate(route) {
            launchSingleTop = true
        }
    }
    navigateBackFn = { navController.popBackStack() }
    navigateBackIfCurrentFn = { expectedRoute ->
        val currentRoute = navController.currentBackStackEntry?.destination?.route
        if (currentRoute == expectedRoute) {
            navController.popBackStack()
        }
    }

    val bannerCount = when (syncState) {
        SyncState.CONFLICT -> syncConflicts.size.coerceAtLeast(1)
        else -> (pendingOps.size + rejectedOps.size)
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val isExpandedWidth = maxWidth >= 600.dp
        NavHost(
            navController = navController,
            startDestination = AppRoutes.MAIN,
            modifier = Modifier.fillMaxSize(),
        ) {
            composable(AppRoutes.MAIN) {
                Scaffold(
                    modifier = Modifier.fillMaxSize(),
                    containerColor = MaterialTheme.colorScheme.background,
                    snackbarHost = {
                        SnackbarHost(snackbarHostState) { data ->
                            Surface(
                                color = MaterialTheme.colorScheme.surface,
                                contentColor = MaterialTheme.colorScheme.onSurface,
                                shape = RoundedCornerShape(16.dp),
                                shadowElevation = 6.dp,
                                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                                ) {
                                    Icon(
                                        imageVector = Icons.Rounded.Info,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.size(18.dp),
                                    )
                                    Text(
                                        text = data.visuals.message,
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        modifier = Modifier.weight(1f, fill = false),
                                    )
                                    data.visuals.actionLabel?.let { actionLabel ->
                                        TextButton(
                                            onClick = { data.performAction() },
                                        ) {
                                            Text(
                                                text = actionLabel,
                                                fontWeight = FontWeight.SemiBold,
                                                color = MaterialTheme.colorScheme.primary,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    },
                    topBar = {
                        TopAppBar(
                            windowInsets = tcStableTopBarWindowInsets(),
                            title = {
                                if (selectedTab == 0 || selectedTab == 1) {
                                    Box {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(10.dp))
                                                .clickable(enabled = classes.isNotEmpty()) { classMenuOpen = true }
                                                .padding(vertical = 4.dp, horizontal = 2.dp),
                                        ) {
                                            Text(
                                                text = activeClassName,
                                                style = MaterialTheme.typography.titleLarge,
                                                fontWeight = FontWeight.Bold,
                                                maxLines = 1,
                                                overflow = TextOverflow.Ellipsis,
                                                modifier = Modifier.weight(1f, fill = false),
                                            )
                                            if (classes.isNotEmpty()) {
                                                Icon(
                                                    Icons.Rounded.KeyboardArrowDown,
                                                    contentDescription = AppI18n.s(R.string.main_switch_class),
                                                    modifier = Modifier.size(22.dp),
                                                )
                                            }
                                        }
                                        DropdownMenu(
                                            expanded = classMenuOpen,
                                            onDismissRequest = { classMenuOpen = false },
                                        ) {
                                            classes.forEach { cls ->
                                                DropdownMenuItem(
                                                    text = {
                                                        Text(
                                                            cls.name,
                                                            fontWeight = if (cls.id == activeClassId) FontWeight.Bold else FontWeight.Normal,
                                                        )
                                                    },
                                                    onClick = {
                                                        classMenuOpen = false
                                                        scope.launch { loadStudentsForClass(cls.id) }
                                                    },
                                                )
                                            }
                                        }
                                    }
                                } else {
                                    Text(
                                        text = if (selectedTab == 3) AppI18n.s(R.string.main_grading_tasks) else navTabs[selectedTab].label,
                                        style = MaterialTheme.typography.titleLarge,
                                        fontWeight = FontWeight.Bold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            },
                            actions = {
                                if (selectedTab == 1) {
                                    Box {
                                        IconButton(onClick = { classToolsMenuOpen = true }) {
                                            Icon(
                                                Icons.Rounded.MoreVert,
                                                contentDescription = AppI18n.s(R.string.top_bar_more_tools),
                                            )
                                        }
                                        DropdownMenu(
                                            expanded = classToolsMenuOpen,
                                            onDismissRequest = { classToolsMenuOpen = false },
                                        ) {
                                            DropdownMenuItem(
                                                leadingIcon = { Icon(Icons.Rounded.EventSeat, contentDescription = null) },
                                                text = { Text(AppI18n.s(R.string.seat_map_title)) },
                                                onClick = {
                                                    classToolsMenuOpen = false
                                                    navigateTo(AppRoutes.SEAT_MAP)
                                                },
                                            )
                                            DropdownMenuItem(
                                                leadingIcon = { Icon(Icons.Rounded.MenuBook, contentDescription = null) },
                                                text = { Text(AppI18n.s(R.string.recitation_title)) },
                                                onClick = {
                                                    classToolsMenuOpen = false
                                                    navigateTo(AppRoutes.RECITATIONS)
                                                },
                                            )
                                            DropdownMenuItem(
                                                leadingIcon = { Icon(Icons.Rounded.Assessment, contentDescription = null) },
                                                text = { Text(AppI18n.s(R.string.eval_title)) },
                                                onClick = {
                                                    classToolsMenuOpen = false
                                                    navigateTo(AppRoutes.EVALUATIONS)
                                                },
                                            )
                                        }
                                    }
                                }
                                if (selectedTab == 3) IconButton(onClick = { navigateTo(AppRoutes.HOMEWORK) }) {
                                    Icon(Icons.AutoMirrored.Rounded.Assignment, AppI18n.s(R.string.dash_homework))
                                }
                                if (selectedTab == 4) IconButton(onClick = { navigateTo(AppRoutes.QR_LOGIN) }) {
                                    Icon(Icons.Rounded.QrCodeScanner, AppI18n.s(R.string.qr_login_title))
                                }
                            },
                            colors = TopAppBarDefaults.topAppBarColors(
                                containerColor = MaterialTheme.colorScheme.surface,
                            ),
                        )
                    },
                    bottomBar = {
                        if (!isExpandedWidth) {
                            Surface(
                                color = MaterialTheme.colorScheme.surface,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Column {
                                    HorizontalDivider(
                                        thickness = 0.5.dp,
                                        color = MaterialTheme.colorScheme.outlineVariant,
                                    )
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .windowInsetsPadding(tcStableNavigationBarsWindowInsets())
                                            .heightIn(min = 56.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        navTabs.forEachIndexed { idx, tab ->
                                            val selected = selectedTab == idx
                                            val tint = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                                            Column(
                                                horizontalAlignment = Alignment.CenterHorizontally,
                                                verticalArrangement = Arrangement.Center,
                                                modifier = Modifier
                                                    .weight(1f)
                                                    .heightIn(min = 56.dp)
                                                    .selectable(
                                                        selected = selected,
                                                        role = Role.Tab,
                                                        interactionSource = remember { MutableInteractionSource() },
                                                        indication = null,
                                                        onClick = { selectedTab = idx },
                                                    )
                                                    .padding(vertical = 6.dp),
                                            ) {
                                                Icon(
                                                    imageVector = tab.icon,
                                                    contentDescription = null,
                                                    tint = tint,
                                                    modifier = Modifier.size(22.dp),
                                                )
                                                Text(
                                                    text = tab.label,
                                                    fontSize = 10.sp,
                                                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                                    color = tint,
                                                    maxLines = 1,
                                                    overflow = TextOverflow.Ellipsis,
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    },
                ) { innerPadding ->
                    Row(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(innerPadding)
                            .consumeWindowInsets(innerPadding),
                    ) {
                        if (isExpandedWidth) {
                            NavigationRail(containerColor = MaterialTheme.colorScheme.surface) {
                                navTabs.forEachIndexed { idx, tab ->
                                    NavigationRailItem(
                                        selected = selectedTab == idx,
                                        onClick = { selectedTab = idx },
                                        icon = { Icon(tab.icon, contentDescription = tab.label) },
                                        label = { Text(tab.label) },
                                    )
                                }
                            }
                        }

                        Column(modifier = Modifier.weight(1f).fillMaxSize()) {
                            if (syncState != SyncState.SYNCED) {
                                SyncStatusBanner(
                                    state = syncState,
                                    count = bannerCount,
                                    isEnglish = appLocale == AppLocale.EN,
                                    onClick = { navigateTo(AppRoutes.SYNC_CONFLICTS) },
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                )
                            }
                            AnimatedContent(
                                targetState = selectedTab,
                                transitionSpec = {
                                    (fadeIn(spring(stiffness = Spring.StiffnessMediumLow)) +
                                        slideInVertically(spring(dampingRatio = 0.85f, stiffness = Spring.StiffnessMediumLow)) { it / 28 })
                                        .togetherWith(fadeOut(spring(stiffness = Spring.StiffnessMedium)))
                                },
                                modifier = Modifier.weight(1f).fillMaxSize(),
                                label = "tabTransition",
                            ) { tabIdx ->
                            when (tabIdx) {
                                0 -> DashboardTabContent()

                                1 -> {
                                    val cidKey = activeClassId.orEmpty()
                                    val today = remember(todayShort) { todayRollCallIsoDate() }
                                    val effectivePeriod = effectiveRollCallPeriodLabel(rollCallPeriodLabel)
                                    val draftKey = rollCallPeriodDraftKey(cidKey, today, effectivePeriod)
                                    LaunchedEffect(cidKey, effectivePeriod) {
                                        if (cidKey.isNotBlank()) {
                                            hydrateRollCallForPeriod(cidKey, effectivePeriod, today)
                                        }
                                    }
                                    val classDraft = rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }
                                    val classRemarks = rollCallRemarks[draftKey].orEmpty()
                                    val activeStudents = remember(students) { students.filter { it.status == "active" } }
                                    val approvedLeaveStudentIds = remember(leavesList, activeStudents) {
                                        val todayDate = LocalDate.now()
                                        val activeLeaves = leavesList.filter { isLeaveCoveringDate(it, todayDate) }
                                        buildSet {
                                            activeLeaves.forEach { lv ->
                                                if (lv.studentId.isNotBlank()) {
                                                    add(lv.studentId)
                                                } else if (lv.studentName.isNotBlank()) {
                                                    activeStudents.filter { it.name == lv.studentName }.forEach { add(it.id) }
                                                }
                                            }
                                        }
                                    }
                                    AttendanceRollCallScreen(
                                        classes = classes,
                                        activeClassId = activeClassId,
                                        onSelectClass = { cid -> scope.launch { loadStudentsForClass(cid) } },
                                        roster = activeStudents,
                                        approvedLeaveStudentIds = approvedLeaveStudentIds,
                                        draftStatuses = classDraft.toMap(),
                                        draftRemarks = classRemarks,
                                        hydrationRevision = rollCallHydrationRevision,
                                        onDraftChanged = { sid, st ->
                                            rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }[sid] = st
                                            rollCallDirtyStudents.getOrPut(draftKey) { mutableSetOf() }.add(sid)
                                        },
                                        onDraftResetAll = {
                                            val curDraft = rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }
                                            val dirty = rollCallDirtyStudents.getOrPut(draftKey) { mutableSetOf() }
                                            activeStudents.forEach { s ->
                                                if (curDraft[s.id] != AttendanceStatus.LEAVE && s.id !in approvedLeaveStudentIds) {
                                                    curDraft[s.id] = AttendanceStatus.PRESENT
                                                    dirty.add(s.id)
                                                }
                                            }
                                        },
                                        submitting = isSubmittingRollCall,
                                        periodLabel = rollCallPeriodLabel,
                                        onPeriodLabelChange = { rollCallPeriodLabel = it },
                                        onOpenHistory = {
                                            val cid = activeClassId ?: return@AttendanceRollCallScreen
                                            loadHistorySessions(cid)
                                        },
                                        onOpenStudentProfile = { sid -> navigateTo(AppRoutes.studentProfile(sid)) },
                                        onSubmitOffline = { entries ->
                                            scope.launch {
                                                submitRollCallSmart(
                                                    context = context,
                                                    entries = entries,
                                                    approvedLeaveStudentIds = approvedLeaveStudentIds,
                                                )
                                            }
                                        },
                                    )
                                }

                                2 -> AiChatTabContent()
                                3 -> TasksTabContent()
                                else -> ProfileTabContent()
                            }
                        }
                        }
                    }
                }
            }
            composable(AppRoutes.LEAVES) { LeavesDetailScreen() }
            composable(AppRoutes.POINTS) { PointsDetailScreen() }
            composable(AppRoutes.HOMEWORK) { HomeworkDetailScreen() }
            composable(AppRoutes.SYNC_CONFLICTS) { SyncConflictsDetailScreen() }
            composable(AppRoutes.GRADING_STUDIO) { GradingStudioDetailScreen() }
            composable(AppRoutes.STUDENT_PROFILE) { backStackEntry ->
                val sid = backStackEntry.arguments?.getString("studentId") ?: students.firstOrNull()?.id.orEmpty()
                StudentProfileDetailScreen(studentId = sid)
            }
            composable(AppRoutes.GRADING_REVIEW) { backStackEntry ->
                val tid = backStackEntry.arguments?.getString("taskId").orEmpty()
                GradingReviewDetailScreen(taskId = tid)
            }
            composable(AppRoutes.QR_LOGIN) { QrLoginScannerScreen() }
            composable(AppRoutes.NOTIFICATIONS) { NotificationsDetailScreen() }
            composable(AppRoutes.SCHEDULES) { SchedulesDetailScreen() }
            composable(AppRoutes.GRADES) { GradesDetailScreen() }
            composable(AppRoutes.SEAT_MAP) { SeatMapPatrolScreen() }
            composable(AppRoutes.WRONG_QUESTIONS) { WrongQuestionsDetailScreen() }
            composable(AppRoutes.RECITATIONS) { RecitationCheckinScreen() }
            composable(AppRoutes.ACCOUNT_SECURITY) { AccountSecurityScreen() }
            composable(AppRoutes.EVALUATIONS) { EvaluationDetailScreen() }
        }

        if (showInAppCamera) {
            val activeExamTitle = examsList.firstOrNull { it.id == selectedGradingExamId }?.title
            val camLabel = if (!activeExamTitle.isNullOrBlank()) "$activeClassName · $activeExamTitle" else activeClassName
            val resolvedDark = when (themePref) {
                ThemePreference.SYSTEM -> isSystemInDarkTheme()
                ThemePreference.LIGHT -> false
                ThemePreference.DARK -> true
            }
            val canBurst = activePhotoTarget == PhotoTarget.GRADING_STUDIO && activeClassId != null && selectedGradingExamId != null
            ExamCameraScreen(
                contextLabel = camLabel,
                parentDarkTheme = resolvedDark,
                allowBurst = canBurst,
                onClose = onCloseInAppCamera,
                onPickGallery = {
                    launchPhotoPicker(activePhotoTarget, PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                },
                onCaptured = { payload ->
                    when (activePhotoTarget) {
                        PhotoTarget.AI_CHAT -> {
                            aiSelectedPhotoUri = null
                            setAiSelectedImage(payload)
                        }
                        PhotoTarget.GRADING_STUDIO -> {
                            gradingSelectedPhotoUri = null
                            setGradingSelectedImage(payload)
                        }
                    }
                },
                onBurstDone = if (canBurst) { files ->
                    val cid = activeClassId
                    val eid = selectedGradingExamId
                    if (cid == null || eid == null || files.isEmpty() || gradingUploading) {
                        CoroutineScope(Dispatchers.IO).launch {
                            files.forEach { runCatching { it.delete() } }
                        }
                        return@ExamCameraScreen
                    }
                    gradingUploading = true
                    scope.launch {
                        try {
                            val uploadOutcome = uploadBatchBounded(items = files, maxConcurrency = 3) { idx, file ->
                                val bytes = withContext(Dispatchers.IO) { runCatching { file.readBytes() }.getOrNull() }
                                if (bytes != null && bytes.isNotEmpty()) {
                                    val fname = "burst_exam_${System.currentTimeMillis()}_$idx.jpg"
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.uploadExamPhoto(s, bytes, fname) }
                                    }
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
                                val toastText = if (failedCount > 0) {
                                    AppI18n.s(R.string.batch_grading_queued_partial, res.createdCount, res.matchedCount, res.unmatchedCount, failedCount)
                                } else {
                                    AppI18n.s(R.string.batch_grading_queued, res.createdCount, res.matchedCount, res.unmatchedCount)
                                }
                                scope.launch { snackbarHostState.showSnackbar(toastText) }
                            } else if (failedCount > 0) {
                                scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.batch_grading_all_failed)) }
                            }
                        } catch (ce: CancellationException) {
                            throw ce
                        } catch (e: Exception) {
                            scope.launch {
                                snackbarHostState.showSnackbar(
                                    toTeacherErrorMessage(context, e, R.string.err_generic_retry),
                                )
                            }
                        } finally {
                            withContext(NonCancellable + Dispatchers.IO) {
                                files.forEach { runCatching { it.delete() } }
                            }
                            gradingUploading = false
                        }
                    }
                } else null,
            )
        }

        if (showAttendanceHistory) {
            AttendanceHistorySheet(
                sessions = historySessions,
                selectedSession = selectedHistorySession,
                records = historyRecords,
                loadingSessions = loadingHistorySessions,
                loadingRecords = loadingHistoryRecords,
                errorMessage = historyError,
                onRetry = {
                    val curSess = selectedHistorySession
                    if (curSess != null) {
                        loadHistoryRecords(curSess)
                    } else {
                        activeClassId?.let { loadHistorySessions(it) }
                    }
                },
                onSelectSession = { sess -> loadHistoryRecords(sess) },
                onBackToSessions = {
                    historyLoadSeqRef.incrementAndGet()
                    selectedHistorySession = null
                    historyRecords = emptyList()
                    historyError = null
                    loadingHistoryRecords = false
                },
                onDismiss = {
                    historyLoadSeqRef.incrementAndGet()
                    showAttendanceHistory = false
                    selectedHistorySession = null
                    historyError = null
                    loadingHistorySessions = false
                    loadingHistoryRecords = false
                },
            )
        }
    }
}

internal fun shouldOverrideApprovedLeave(
    status: AttendanceStatus,
    studentId: String,
    approvedLeaveStudentIdsToday: Set<String>,
): Boolean = status == AttendanceStatus.PRESENT && studentId in approvedLeaveStudentIdsToday
