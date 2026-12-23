package com.teachercopilot.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.DoneAll
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.NotificationsNone
import androidx.compose.material.icons.rounded.NotificationsOff
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.tcStableTopBarWindowInsets
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.util.Locale
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.NotificationsDetailScreen() {
    val context = LocalContext.current
    var items by remember { mutableStateOf<List<LiveBackendClient.NotificationDto>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var markingAllRead by remember { mutableStateOf(false) }
    var markingIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reload() {
        val seq = loadSeqRef.incrementAndGet()
        loading = true
        loadError = null
        try {
            val loaded = withAutoRefresh { s -> withCancellableIo { api.listNotifications(s) } }
            if (seq == loadSeqRef.get()) {
                items = loaded
                unreadNotificationCount = loaded.count { !it.isRead }
                loadError = null
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get()) {
                loadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    LaunchedEffect(Unit) { reload() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                windowInsets = tcStableTopBarWindowInsets(),
                title = {
                    Text(
                        AppI18n.s(R.string.notice_center_title),
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                navigationIcon = {
                    IconButton(onClick = { navigateBack() }) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                    }
                },
                actions = {
                    if (items.any { !it.isRead }) {
                        TextButton(
                            enabled = !markingAllRead,
                            onClick = {
                                if (markingAllRead) return@TextButton
                                val unreadIds = items.filter { !it.isRead }.map { it.id }.toSet()
                                if (unreadIds.isEmpty()) return@TextButton
                                markingAllRead = true
                                items = items.map { if (it.id in unreadIds) it.copy(isRead = true) else it }
                                unreadNotificationCount = items.count { !it.isRead }
                                scope.launch {
                                    try {
                                        suspendRunCatching {
                                            withAutoRefresh { s -> withCancellableIo { api.markAllNotificationsRead(s) } }
                                        }.onSuccess {
                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.notice_all_read_done))
                                        }.onFailure { err ->
                                            val rolledBack = items.map { if (it.id in unreadIds) it.copy(isRead = false) else it }
                                            items = rolledBack
                                            unreadNotificationCount = rolledBack.count { !it.isRead }
                                            snackbarHostState.showSnackbar(
                                                toTeacherErrorMessage(context, err, R.string.notice_mark_read_failed),
                                            )
                                        }
                                    } finally {
                                        markingAllRead = false
                                    }
                                }
                            },
                        ) {
                            Icon(Icons.Rounded.DoneAll, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(AppI18n.s(R.string.notice_mark_all_read))
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        PullToRefreshBox(
            isRefreshing = loading,
            onRefresh = { if (!loading) scope.launch { reload() } },
            modifier = Modifier.fillMaxSize().padding(pad),
        ) {
            if (loading && items.isEmpty()) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(strokeWidth = 2.5.dp)
                }
            } else if (loadError != null && items.isEmpty()) {
                Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                    TcErrorState(
                        message = loadError.orEmpty(),
                        retryLabel = AppI18n.s(R.string.action_retry),
                        onRetry = { scope.launch { reload() } },
                    )
                }
            } else if (items.isEmpty()) {
                Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Rounded.NotificationsNone, contentDescription = null, modifier = Modifier.size(44.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(AppI18n.s(R.string.notice_empty), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(items, key = { it.id }) { n ->
                        Surface(
                            color = MaterialTheme.colorScheme.surface,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    if (!n.isRead && n.id !in markingIds) {
                                        markingIds = markingIds + n.id
                                        val updated = items.map { if (it.id == n.id) it.copy(isRead = true) else it }
                                        items = updated
                                        unreadNotificationCount = updated.count { !it.isRead }
                                        scope.launch {
                                            try {
                                                suspendRunCatching {
                                                    withAutoRefresh { s -> withCancellableIo { api.markNotificationRead(s, n.id) } }
                                                }.onFailure { err ->
                                                    val rolledBack = items.map { if (it.id == n.id) it.copy(isRead = false) else it }
                                                    items = rolledBack
                                                    unreadNotificationCount = rolledBack.count { !it.isRead }
                                                    snackbarHostState.showSnackbar(
                                                        toTeacherErrorMessage(context, err, R.string.notice_mark_read_failed),
                                                    )
                                                }
                                            } finally {
                                                markingIds = markingIds - n.id
                                            }
                                        }
                                    }
                                    when (n.category.lowercase(Locale.US)) {
                                        "ai", "ai_task", "grading", "ai_grading" -> {
                                            selectedTab = 3
                                            navigateBack()
                                        }
                                        "homework" -> navigateTo(AppRoutes.HOMEWORK)
                                        "leave", "leaves" -> navigateTo(AppRoutes.LEAVES)
                                        "sync", "sync_conflict" -> navigateTo(AppRoutes.SYNC_CONFLICTS)
                                        "points" -> navigateTo(AppRoutes.POINTS)
                                        "grade", "exam" -> navigateTo(AppRoutes.GRADES)
                                        "schedule" -> navigateTo(AppRoutes.SCHEDULES)
                                        "recitation" -> navigateTo(AppRoutes.RECITATIONS)
                                    }
                                },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.Top,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .padding(top = 6.dp)
                                        .size(8.dp)
                                        .background(
                                            if (n.isRead) Color.Transparent else MaterialTheme.colorScheme.primary,
                                            CircleShape,
                                        ),
                                )
                                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = n.title,
                                            style = MaterialTheme.typography.titleSmall,
                                            fontWeight = if (n.isRead) FontWeight.Normal else FontWeight.SemiBold,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f),
                                        )
                                        Text(
                                            text = n.createdAt.take(16).replace("T", " "),
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                    if (n.body.isNotBlank()) {
                                        Text(
                                            text = n.body,
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.SchedulesDetailScreen() {
    val context = LocalContext.current
    val currentClassId = activeClassId.orEmpty()
    var remindersOn by remember(currentClassId) {
        mutableStateOf(ClassReminderScheduler.isEnabled(context, currentClassId))
    }
    val todayDow = remember { LocalDate.now().dayOfWeek.value }
    var selectedDay by remember { mutableIntStateOf(todayDow) }
    var allSchedules by remember { mutableStateOf<List<LiveBackendClient.ClassScheduleItemDto>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    val loadSeqRef = remember { AtomicLong(0L) }

    fun enableRemindersNow() {
        val cid = activeClassId.orEmpty()
        val cnt = ClassReminderScheduler.scheduleForWeek(context, cid, allSchedules)
        remindersOn = cnt > 0
        scope.launch {
            snackbarHostState.showSnackbar(
                if (cnt > 0) AppI18n.s(R.string.reminder_enabled_toast, cnt) else AppI18n.s(R.string.schedule_empty_day),
            )
        }
    }

    val notifPermLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) {
            enableRemindersNow()
        } else {
            scope.launch {
                val res = snackbarHostState.showSnackbar(
                    message = AppI18n.s(R.string.notif_permission_denied),
                    actionLabel = AppI18n.s(R.string.action_open_settings),
                    duration = SnackbarDuration.Long,
                )
                if (res == SnackbarResult.ActionPerformed) openAppSystemSettings(context)
            }
        }
    }

    suspend fun reloadSchedules() {
        val seq = loadSeqRef.incrementAndGet()
        val cid = activeClassId
        if (cid.isNullOrBlank()) {
            allSchedules = emptyList()
            loadError = null
            if (seq == loadSeqRef.get()) loading = false
            return
        }
        loading = true
        loadError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.listClassSchedules(s, cid) } }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                allSchedules = fetched
                loadError = null
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                loadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    LaunchedEffect(activeClassId) { reloadSchedules() }

    val dayLabels = listOf(
        1 to AppI18n.s(R.string.schedule_day_mon),
        2 to AppI18n.s(R.string.schedule_day_tue),
        3 to AppI18n.s(R.string.schedule_day_wed),
        4 to AppI18n.s(R.string.schedule_day_thu),
        5 to AppI18n.s(R.string.schedule_day_fri),
        6 to AppI18n.s(R.string.schedule_day_sat),
        7 to AppI18n.s(R.string.schedule_day_sun),
    )
    val dayItems = allSchedules.filter { it.weekDay == selectedDay }.sortedBy { it.period }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                windowInsets = tcStableTopBarWindowInsets(),
                title = {
                    Column {
                        Text(AppI18n.s(R.string.schedule_title), fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(activeClassName, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { navigateBack() }) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                    }
                },
                actions = {
                    IconButton(onClick = {
                        if (remindersOn) {
                            ClassReminderScheduler.cancelForClass(context, activeClassId.orEmpty())
                            remindersOn = false
                            scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.reminder_disabled_toast)) }
                        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                        ) {
                            notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                        } else {
                            enableRemindersNow()
                        }
                    }) {
                        Icon(
                            if (remindersOn) Icons.Rounded.NotificationsActive else Icons.Rounded.NotificationsOff,
                            contentDescription = AppI18n.s(R.string.reminder_channel_name),
                        )
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        PullToRefreshBox(
            isRefreshing = loading,
            onRefresh = { if (!loading) scope.launch { reloadSchedules() } },
            modifier = Modifier.fillMaxSize().padding(pad),
        ) {
            Column(modifier = Modifier.fillMaxSize()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(MaterialTheme.colorScheme.surface)
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    dayLabels.forEach { (dow, label) ->
                        FilterChip(
                            selected = selectedDay == dow,
                            onClick = { selectedDay = dow },
                            label = { Text(label) },
                        )
                    }
                }
                HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)

                if (loading && allSchedules.isEmpty()) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(strokeWidth = 2.5.dp)
                    }
                } else if (loadError != null && allSchedules.isEmpty()) {
                    Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), contentAlignment = Alignment.Center) {
                        TcErrorState(
                            message = loadError.orEmpty(),
                            retryLabel = AppI18n.s(R.string.action_retry),
                            onRetry = { scope.launch { reloadSchedules() } },
                        )
                    }
                } else if (dayItems.isEmpty()) {
                    Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp), contentAlignment = Alignment.Center) {
                        Text(AppI18n.s(R.string.schedule_empty_day), color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
                    }
                } else {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        items(dayItems, key = { it.id }) { item ->
                            Surface(
                                color = MaterialTheme.colorScheme.surface,
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .width(3.dp)
                                            .height(32.dp)
                                            .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(2.dp)),
                                    )
                                    Surface(
                                        color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.6f),
                                        shape = RoundedCornerShape(6.dp),
                                    ) {
                                        Text(
                                            text = AppI18n.s(R.string.schedule_period_fmt, item.period),
                                            style = MaterialTheme.typography.labelMedium,
                                            color = MaterialTheme.colorScheme.primary,
                                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                        )
                                    }
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(item.subject, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                        val meta = listOf(item.teacherName, item.room).filter { it.isNotBlank() }.joinToString(" · ")
                                        if (meta.isNotBlank()) {
                                            Text(meta, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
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
}
