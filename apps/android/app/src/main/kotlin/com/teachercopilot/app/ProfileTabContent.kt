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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Logout
import androidx.compose.material.icons.rounded.Assessment
import androidx.compose.material.icons.rounded.Business
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.DarkMode
import androidx.compose.material.icons.rounded.Dashboard
import androidx.compose.material.icons.rounded.EventBusy
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Language
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Storage
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.teachercopilot.core.designsystem.TcPreferenceItem
import com.teachercopilot.core.designsystem.TcSectionHeader
import com.teachercopilot.core.designsystem.TcSegmentedPreference
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Material 3 Settings & Profile screen:
 * Lightweight account header + clean PreferenceItem groups + zero heavy blue block / zero rainbow boxes.
 */
@Composable
internal fun TeacherAppState.ProfileTabContent() {
    var classMenuOpen by remember { mutableStateOf(false) }
    var showWorkspaceDialog by remember { mutableStateOf(false) }
    var showSignOutDialog by remember { mutableStateOf(false) }
    var pendingSwitchWorkspace by remember { mutableStateOf<WorkspaceOption?>(null) }
    var manualRefreshing by remember { mutableStateOf(false) }
    val teacherName = AppI18n.localizeDisplayName(currentSession?.displayName ?: AppI18n.s(R.string.main_teacher))
    val activeWorkspace = workspaces.firstOrNull { it.id == currentSession?.workspaceId }
    val activeWorkspaceName = activeWorkspace?.name ?: AppI18n.s(R.string.workspace_default_name)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. Compact Feishu/WeCom Account Header (10dp corners, rounded-square avatar)
        Surface(
            color = MaterialTheme.colorScheme.surface,
            shape = RoundedCornerShape(10.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(44.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.primary),
                ) {
                    Text(
                        text = teacherName.take(1),
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onPrimary,
                    )
                }
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = teacherName,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = AppI18n.s(R.string.profile_smart_teacher_workbench_classes, classes.size),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }

        // 2. Workspace & Notifications
        TcSectionHeader(title = AppI18n.s(R.string.profile_section_workspace))
        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerLow,
            shape = RoundedCornerShape(10.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column {
                TcPreferenceItem(
                    title = AppI18n.s(R.string.workspace_current),
                    icon = Icons.Rounded.Business,
                    trailingText = activeWorkspaceName,
                    showChevron = workspaces.size > 1,
                    onClick = if (workspaces.size > 1) {
                        { showWorkspaceDialog = true }
                    } else null,
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                Box {
                    TcPreferenceItem(
                        title = AppI18n.s(R.string.profile_switch_active_class),
                        icon = Icons.Rounded.Dashboard,
                        trailingText = classes.firstOrNull { it.id == activeClassId }?.name ?: AppI18n.s(R.string.profile_none),
                        showChevron = true,
                        onClick = { if (classes.isNotEmpty()) classMenuOpen = true },
                    )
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
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                val pendingLeavesBadge = dashboardOverview?.pendingLeaves ?: leavesList.count { it.status == "pending" }
                TcPreferenceItem(
                    title = AppI18n.s(R.string.profile_academic_leave_alerts),
                    icon = Icons.Rounded.EventBusy,
                    trailingText = if (pendingLeavesBadge > 0) {
                        AppI18n.s(R.string.profile_pending_count, pendingLeavesBadge)
                    } else {
                        AppI18n.s(R.string.profile_no_pending)
                    },
                    showChevron = true,
                    onClick = { navigateTo(AppRoutes.LEAVES) },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                TcPreferenceItem(
                    title = AppI18n.s(R.string.eval_title),
                    icon = Icons.Rounded.Assessment,
                    showChevron = true,
                    onClick = { navigateTo(AppRoutes.EVALUATIONS) },
                )
            }
        }

        // 3. Display & Language
        TcSectionHeader(title = AppI18n.s(R.string.profile_section_display))
        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerLow,
            shape = RoundedCornerShape(10.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column {
                TcSegmentedPreference(
                    title = AppI18n.s(R.string.setting_theme),
                    icon = Icons.Rounded.DarkMode,
                    options = ThemePreference.entries.map { it to it.labelFor(appLocale) },
                    selected = themePref,
                    onSelect = { onThemeChange(it) },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                TcSegmentedPreference(
                    title = AppI18n.s(R.string.setting_language),
                    icon = Icons.Rounded.Language,
                    options = AppLocale.entries.map { it to it.label },
                    selected = appLocale,
                    onSelect = { onLocaleChange(it) },
                )
            }
        }

        // 4. Data, Offline Cache & Devices
        TcSectionHeader(title = AppI18n.s(R.string.profile_section_data))
        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerLow,
            shape = RoundedCornerShape(10.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column {
                TcPreferenceItem(
                    title = AppI18n.s(R.string.profile_refresh_data),
                    subtitle = AppI18n.s(R.string.profile_offline_summary, classes.size, students.size, pendingOps.size),
                    icon = Icons.Rounded.Refresh,
                    trailingText = syncShortLabel,
                    showChevron = true,
                    onClick = {
                        if (manualRefreshing || isSyncing) return@TcPreferenceItem
                        manualRefreshing = true
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) {
                                    runCatching { db.resetOutboxBackoffForManualRetry() }
                                }
                                runSyncNow(forceRefresh = true)
                                snackbarHostState.showSnackbar(resolveManualSyncToastMessage(syncState))
                            } finally {
                                manualRefreshing = false
                            }
                        }
                    },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                val offlinePendingTotal = pendingOps.size + syncConflicts.size + rejectedOps.size
                TcPreferenceItem(
                    title = AppI18n.s(R.string.profile_offline_cache),
                    icon = Icons.Rounded.Storage,
                    trailingText = if (offlinePendingTotal > 0) {
                        AppI18n.s(R.string.profile_pending_count, offlinePendingTotal)
                    } else {
                        AppI18n.s(R.string.profile_no_pending)
                    },
                    showChevron = true,
                    onClick = { navigateTo(AppRoutes.SYNC_CONFLICTS) },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                TcPreferenceItem(
                    title = AppI18n.s(R.string.profile_qr_web_login),
                    icon = Icons.Rounded.QrCodeScanner,
                    showChevron = true,
                    onClick = { navigateTo(AppRoutes.QR_LOGIN) },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                TcPreferenceItem(
                    title = AppI18n.s(R.string.security_title),
                    icon = Icons.Rounded.Lock,
                    showChevron = true,
                    onClick = { navigateTo(AppRoutes.ACCOUNT_SECURITY) },
                )
                HorizontalDivider(
                    modifier = Modifier.padding(start = 54.dp),
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
                TcPreferenceItem(
                    title = AppI18n.s(R.string.profile_signed_in_device),
                    icon = Icons.Rounded.Info,
                    trailingText = "Android · v${BuildConfig.VERSION_NAME}",
                )
            }
        }

        // 5. Sign Out
        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerLow,
            shape = RoundedCornerShape(10.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            TcPreferenceItem(
                title = AppI18n.s(R.string.action_sign_out),
                icon = Icons.AutoMirrored.Rounded.Logout,
                destructive = true,
                onClick = {
                    showSignOutDialog = true
                },
            )
        }
        Spacer(Modifier.height(8.dp))
    }

    if (showWorkspaceDialog) {
        AlertDialog(
            onDismissRequest = { showWorkspaceDialog = false },
            title = { Text(AppI18n.s(R.string.workspace_switch_title)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    workspaces.forEach { ws ->
                        val isCurrent = ws.id == currentSession?.workspaceId
                        Surface(
                            color = if (isCurrent) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    showWorkspaceDialog = false
                                    if (!isCurrent) {
                                        if (pendingOps.isNotEmpty()) {
                                            pendingSwitchWorkspace = ws
                                        } else {
                                            switchWorkspace(ws)
                                        }
                                    }
                                },
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(Modifier.weight(1f)) {
                                    Text(
                                        ws.name,
                                        fontWeight = if (isCurrent) FontWeight.SemiBold else FontWeight.Normal,
                                        color = if (isCurrent) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface,
                                    )
                                    Text(
                                        localizedWorkspaceRole(ws.role),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (isCurrent) {
                                    Icon(
                                        Icons.Rounded.Check,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.size(18.dp),
                                    )
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showWorkspaceDialog = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    pendingSwitchWorkspace?.let { targetWs ->
        AlertDialog(
            onDismissRequest = { pendingSwitchWorkspace = null },
            title = { Text(AppI18n.s(R.string.workspace_switch_unsynced_title)) },
            text = {
                Text(AppI18n.s(R.string.workspace_switch_unsynced_body, pendingOps.size, targetWs.name))
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        pendingSwitchWorkspace = null
                        switchWorkspace(targetWs)
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm), color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingSwitchWorkspace = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    if (showSignOutDialog) {
        AlertDialog(
            onDismissRequest = { showSignOutDialog = false },
            title = { Text(AppI18n.s(R.string.profile_sign_out_title)) },
            text = {
                Text(
                    if (pendingOps.isNotEmpty()) {
                        AppI18n.s(R.string.profile_sign_out_unsynced_body, pendingOps.size)
                    } else {
                        AppI18n.s(R.string.profile_sign_out_body)
                    },
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showSignOutDialog = false
                        clearSession(revokeRemote = true)
                    },
                ) {
                    Text(AppI18n.s(R.string.action_sign_out), color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { showSignOutDialog = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}

internal fun resolveManualSyncToastMessage(state: SyncState): String = when (state) {
    SyncState.SYNCED -> AppI18n.s(R.string.profile_sync_done_toast)
    SyncState.OFFLINE -> AppI18n.s(R.string.profile_sync_offline_toast)
    SyncState.CONFLICT -> AppI18n.s(R.string.sync_conflict_detected)
    SyncState.FAILED -> AppI18n.s(R.string.sync_failed_toast)
    SyncState.PENDING, SyncState.SYNCING -> AppI18n.s(R.string.profile_sync_pending_toast)
}
