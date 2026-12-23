package com.teachercopilot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Assignment
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.Assessment
import androidx.compose.material.icons.rounded.BarChart
import androidx.compose.material.icons.rounded.CalendarMonth
import androidx.compose.material.icons.rounded.EventBusy
import androidx.compose.material.icons.rounded.EventSeat
import androidx.compose.material.icons.rounded.HowToReg
import androidx.compose.material.icons.rounded.MenuBook
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.Quiz
import androidx.compose.material.icons.rounded.Scoreboard
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcSectionHeader
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

/**
 * Enterprise Workplace Dashboard (Feishu / DingTalk / WeCom workbench layout):
 * - 4dp grid, restrained 10dp corners, 0.5dp hairlines, high information density
 * - Row 1: Compact 3-column KPI strip (Students | Pending Leaves | AI Reviews)
 * - Row 2: Classic 4-column Workplace App Grid (Roll Call / Points / Homework / Profiles)
 * - Row 3: Feishu Calendar-style Today's Schedule list with 3dp accent bars
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.DashboardTabContent() {
    val semantic = TeacherTheme.semantic
    val activeStudents = remember(students) { activeStudentsOf(students) }
    var refreshing by remember { mutableStateOf(false) }
    var showStudentPicker by remember { mutableStateOf(false) }
    var studentSearch by remember { mutableStateOf("") }

    val pendingLeaveCount = dashboardOverview?.pendingLeaves ?: leavesList.count { it.status == "pending" }
    val pendingAiCount = dashboardOverview?.pendingAiReviews
        ?: gradingTasks.count {
            (it.status == "review_required" || it.status == "pending_review") &&
                (activeClassId.isNullOrBlank() || it.classId == activeClassId)
        }
    val schedSlots = dashboardOverview?.todaySchedules.orEmpty()

    data class WorkbenchApp(
        val label: String,
        val icon: ImageVector,
        val tint: Color,
        val bg: Color,
        val badgeCount: Int = 0,
        val onClick: () -> Unit,
    )
    val workbenchApps = listOf(
        WorkbenchApp(
            AppI18n.s(R.string.action_roll_call),
            Icons.Rounded.HowToReg,
            MaterialTheme.colorScheme.primary,
            MaterialTheme.colorScheme.primaryContainer,
        ) {
            selectedTab = 1
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_points),
            Icons.Rounded.Scoreboard,
            semantic.warning,
            semantic.warningContainer,
        ) {
            selectedPointStudentId = activeStudents.firstOrNull()?.id
            navigateTo(AppRoutes.POINTS)
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_homework),
            Icons.AutoMirrored.Rounded.Assignment,
            semantic.success,
            semantic.successContainer,
        ) {
            navigateTo(AppRoutes.HOMEWORK)
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_profiles),
            Icons.Rounded.Person,
            semantic.purple,
            semantic.purpleContainer,
        ) {
            if (activeStudents.isNotEmpty()) {
                studentSearch = ""
                showStudentPicker = true
            } else {
                scope.launch {
                    snackbarHostState.showSnackbar(AppI18n.s(R.string.dash_no_students_loaded_refresh))
                }
            }
        },
        WorkbenchApp(
            AppI18n.s(R.string.seat_map_title),
            Icons.Rounded.EventSeat,
            semantic.info,
            semantic.infoContainer,
        ) {
            navigateTo(AppRoutes.SEAT_MAP)
        },
        WorkbenchApp(
            AppI18n.s(R.string.recitation_title),
            Icons.Rounded.MenuBook,
            semantic.success,
            semantic.successContainer,
        ) {
            navigateTo(AppRoutes.RECITATIONS)
        },
        WorkbenchApp(
            AppI18n.s(R.string.wq_title),
            Icons.Rounded.Quiz,
            semantic.danger,
            semantic.dangerContainer,
        ) {
            navigateTo(AppRoutes.WRONG_QUESTIONS)
        },
        WorkbenchApp(
            AppI18n.s(R.string.eval_title),
            Icons.Rounded.Assessment,
            semantic.purple,
            semantic.purpleContainer,
        ) {
            navigateTo(AppRoutes.EVALUATIONS)
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_schedule),
            Icons.Rounded.CalendarMonth,
            semantic.info,
            semantic.infoContainer,
        ) {
            navigateTo(AppRoutes.SCHEDULES)
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_grades),
            Icons.Rounded.BarChart,
            semantic.success,
            semantic.successContainer,
        ) {
            navigateTo(AppRoutes.GRADES)
        },
        WorkbenchApp(
            label = AppI18n.s(R.string.dash_notices),
            icon = Icons.Rounded.Notifications,
            tint = semantic.warning,
            bg = semantic.warningContainer,
            badgeCount = unreadNotificationCount,
        ) {
            navigateTo(AppRoutes.NOTIFICATIONS)
        },
        WorkbenchApp(
            AppI18n.s(R.string.dash_leaves_short),
            Icons.Rounded.EventBusy,
            semantic.danger,
            semantic.dangerContainer,
        ) {
            navigateTo(AppRoutes.LEAVES)
        },
    )

    PullToRefreshBox(
        isRefreshing = refreshing,
        onRefresh = {
            if (refreshing) return@PullToRefreshBox
            refreshing = true
            scope.launch {
                try {
                    val cidBefore = activeClassId
                    coroutineScope {
                        val serverDef = async { refreshFromServer() }
                        val overviewDef = if (cidBefore != null) {
                            async {
                                suspendRunCatching {
                                    withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, cidBefore) } }
                                }.getOrNull()
                            }
                        } else null
                        val noticesDef = async {
                            suspendRunCatching {
                                withAutoRefresh { s -> withCancellableIo { api.listNotifications(s) } }
                            }.getOrNull()
                        }
                        serverDef.await()
                        val overview = overviewDef?.await()
                        if (overview != null && activeClassId == cidBefore) {
                            dashboardOverview = overview
                        } else if (cidBefore == null && activeClassId != null) {
                            val resolvedCid = activeClassId
                            suspendRunCatching {
                                withAutoRefresh { s -> withCancellableIo { api.fetchDashboardOverview(s, resolvedCid) } }
                            }.onSuccess { if (activeClassId == resolvedCid) dashboardOverview = it }
                        }
                        noticesDef.await()?.let { notices ->
                            unreadNotificationCount = notices.count { !it.isRead }
                        }
                    }
                } catch (ce: CancellationException) {
                    throw ce
                } finally {
                    refreshing = false
                }
            }
        },
        modifier = Modifier.fillMaxSize(),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            // 1. Compact Date + 3-Column Workplace KPI Strip (Feishu / DingTalk style)
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(10.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.fillMaxWidth()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = todayShort,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            text = AppI18n.s(R.string.dash_classes_pending_summary, classes.size, pendingOps.size),
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier
                                .weight(1f)
                                .clickable { selectedTab = 1 },
                        ) {
                            Text(
                                text = "${activeStudents.size}",
                                fontSize = 20.sp,
                                fontWeight = FontWeight.Bold,
                                fontFamily = FontFamily.Monospace,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = AppI18n.s(R.string.dash_kpi_students),
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                            )
                        }
                        VerticalDivider(
                            modifier = Modifier.height(28.dp),
                            thickness = 0.5.dp,
                            color = MaterialTheme.colorScheme.outlineVariant,
                        )
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier
                                .weight(1f)
                                .clickable { navigateTo(AppRoutes.LEAVES) },
                        ) {
                            Text(
                                text = "$pendingLeaveCount",
                                fontSize = 20.sp,
                                fontWeight = FontWeight.Bold,
                                fontFamily = FontFamily.Monospace,
                                color = if (pendingLeaveCount > 0) semantic.warning else MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = AppI18n.s(R.string.dash_pending_leaves),
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                            )
                        }
                        VerticalDivider(
                            modifier = Modifier.height(28.dp),
                            thickness = 0.5.dp,
                            color = MaterialTheme.colorScheme.outlineVariant,
                        )
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier
                                .weight(1f)
                                .clickable { selectedTab = 3 },
                        ) {
                            Text(
                                text = "$pendingAiCount",
                                fontSize = 20.sp,
                                fontWeight = FontWeight.Bold,
                                fontFamily = FontFamily.Monospace,
                                color = if (pendingAiCount > 0) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                            )
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = AppI18n.s(R.string.dash_ai_review),
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                            )
                        }
                    }
                }
            }

            // 2. Classic 3x4 Enterprise Workbench App Grid (directly exposing Seat Map, Recitations, Wrong Questions, Evaluations)
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(10.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 8.dp, vertical = 12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    workbenchApps.chunked(4).forEach { rowApps ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceEvenly,
                        ) {
                            rowApps.forEach { app ->
                                Column(
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                    verticalArrangement = Arrangement.spacedBy(6.dp),
                                    modifier = Modifier
                                        .weight(1f)
                                        .heightIn(min = 64.dp)
                                        .clip(RoundedCornerShape(8.dp))
                                        .clickable(onClick = app.onClick)
                                        .padding(vertical = 4.dp, horizontal = 2.dp),
                                ) {
                                    Box(contentAlignment = Alignment.Center) {
                                        Box(
                                            contentAlignment = Alignment.Center,
                                            modifier = Modifier
                                                .size(40.dp)
                                                .clip(RoundedCornerShape(10.dp))
                                                .background(app.bg),
                                        ) {
                                            Icon(
                                                imageVector = app.icon,
                                                contentDescription = null,
                                                tint = app.tint,
                                                modifier = Modifier.size(21.dp),
                                            )
                                        }
                                        if (app.badgeCount > 0) {
                                            Box(
                                                contentAlignment = Alignment.Center,
                                                modifier = Modifier
                                                    .align(Alignment.TopEnd)
                                                    .clip(RoundedCornerShape(50))
                                                    .background(MaterialTheme.colorScheme.error)
                                                    .padding(horizontal = 5.dp, vertical = 1.dp),
                                            ) {
                                                Text(
                                                    text = if (app.badgeCount > 99) "99+" else "${app.badgeCount}",
                                                    fontSize = 9.sp,
                                                    fontWeight = FontWeight.Bold,
                                                    color = MaterialTheme.colorScheme.onError,
                                                )
                                            }
                                        }
                                    }
                                    Text(
                                        text = app.label,
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.Medium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // 3. Feishu Calendar-Style Compact Today's Schedule
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(10.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.fillMaxWidth()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 11.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = AppI18n.s(R.string.dash_today_s_schedule),
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            text = AppI18n.s(R.string.dash_lessons, schedSlots.size),
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    HorizontalDivider(thickness = 0.5.dp, color = MaterialTheme.colorScheme.outlineVariant)
                    if (schedSlots.isEmpty()) {
                        TcEmptyState(
                            icon = Icons.Rounded.CalendarMonth,
                            title = AppI18n.s(R.string.dash_no_lessons_scheduled_today),
                        )
                    } else {
                        schedSlots.forEachIndexed { idx, slot ->
                            if (idx > 0) {
                                HorizontalDivider(
                                    modifier = Modifier.padding(start = 14.dp),
                                    thickness = 0.5.dp,
                                    color = MaterialTheme.colorScheme.outlineVariant,
                                )
                            }
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable {
                                        if (slot.classId.isNotBlank() && slot.classId != activeClassId) {
                                            scope.launch { loadStudentsForClass(slot.classId) }
                                        }
                                        val periodFmt = AppI18n.s(R.string.schedule_period_fmt, slot.period)
                                        rollCallPeriodLabel = if (slot.subject.isNotBlank()) "$periodFmt · ${slot.subject}" else periodFmt
                                        selectedTab = 1
                                    }
                                    .padding(horizontal = 14.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .width(3.dp)
                                        .height(28.dp)
                                        .clip(RoundedCornerShape(2.dp))
                                        .background(MaterialTheme.colorScheme.primary),
                                )
                                Text(
                                    text = slot.period.toString().padStart(2, '0'),
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    fontFamily = FontFamily.Monospace,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.width(24.dp),
                                )
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(1.dp),
                                ) {
                                    Text(
                                        text = slot.subject,
                                        fontSize = 14.sp,
                                        fontWeight = FontWeight.Medium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Text(
                                        text = slot.className.ifBlank { activeClassName },
                                        fontSize = 12.sp,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                Text(
                                    text = AppI18n.s(R.string.dash_roll),
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Medium,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                                Icon(
                                    Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f),
                                    modifier = Modifier.size(16.dp),
                                )
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(6.dp))
        }
    }

    if (showStudentPicker) {
        val filtered = remember(activeStudents, studentSearch) {
            filterStudentsByQuery(activeStudents, studentSearch)
        }
        ModalBottomSheet(onDismissRequest = { showStudentPicker = false }) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    AppI18n.s(R.string.dash_pick_student),
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                OutlinedTextField(
                    value = studentSearch,
                    onValueChange = { studentSearch = it },
                    placeholder = { Text(AppI18n.s(R.string.rollcall_search_name_or_id)) },
                    leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null) },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                LazyColumn(
                    modifier = Modifier.height(320.dp).fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    items(filtered, key = { it.id }) { stu ->
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    showStudentPicker = false
                                    navigateTo(AppRoutes.studentProfile(stu.id))
                                },
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Column {
                                    Text(stu.name, fontWeight = FontWeight.Medium)
                                    if (stu.studentNo.isNotBlank()) {
                                        Text(
                                            stu.studentNo,
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                                Icon(
                                    Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }
}
