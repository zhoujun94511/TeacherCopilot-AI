package com.teachercopilot.app

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.CloudDone
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material.icons.rounded.Sync
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme

/** A04: Student 360° Growth Profile Sheet */
@Composable
fun StudentProfileSheetContent(
    profile: StudentProfileDto?,
    loading: Boolean,
    error: String? = null,
    quickAwarding: Boolean = false,
    onRetry: () -> Unit = {},
    onQuickPoints: (String) -> Unit,
    onInlineAwardPoints: ((Int, String) -> Unit)? = null,
    onDeleteGuardian: ((GuardianContact) -> Unit)? = null,
) {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (loading && profile == null) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(vertical = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                Text(
                    text = AppI18n.s(R.string.feature_loading_student_profile),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            return
        }
        if (profile == null) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(vertical = 28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(
                    text = error?.takeIf { it.isNotBlank() } ?: AppI18n.s(R.string.profile_load_failed),
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedButton(onClick = onRetry, shape = RoundedCornerShape(10.dp)) {
                    Text(AppI18n.s(R.string.action_retry))
                }
            }
            return
        }

        // Stitch A04 Header: Tonal Initial Avatar + Name/ID + Quick Points CTA + 1-tap Contact Parent & Inline Quick Points
        val primaryGuardianWithPhone = remember(profile.guardians) {
            profile.guardians.firstOrNull { it.isPrimary && it.phone.isNotBlank() }
                ?: profile.guardians.firstOrNull { it.phone.isNotBlank() }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(MaterialTheme.colorScheme.secondaryContainer),
            ) {
                Text(
                    text = profile.name.take(1),
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    profile.name,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    "${AppI18n.s(R.string.feature_id)} ${profile.studentNo}",
                    fontSize = 12.sp,
                    fontFamily = FontFamily.Monospace,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (primaryGuardianWithPhone != null) {
                FilledTonalButton(
                    onClick = {
                        val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:${primaryGuardianWithPhone.phone}"))
                        if (context !is android.app.Activity) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        runCatching { context.startActivity(intent) }
                    },
                    shape = RoundedCornerShape(10.dp),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    modifier = Modifier.heightIn(min = 48.dp),
                ) {
                    Icon(Icons.Rounded.Call, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(4.dp))
                    Text(AppI18n.s(R.string.profile_contact_parent), maxLines = 1, softWrap = false)
                }
            }
        }

        // A-UX-7: Inline 1-tap +1 / +2 / -1 quick-point pills + More Points button
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (onInlineAwardPoints != null) {
                val praiseReason = AppI18n.s(R.string.profile_quick_award_reason_praise)
                val remindReason = AppI18n.s(R.string.profile_quick_award_reason_remind)
                listOf(
                    Triple(1, "+1", praiseReason),
                    Triple(2, "+2", praiseReason),
                    Triple(-1, "-1", remindReason),
                ).forEach { (delta, label, reason) ->
                    val isPos = delta > 0
                    Surface(
                        color = if (isPos) semantic.successContainer else semantic.dangerContainer,
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier
                            .weight(1f)
                            .heightIn(min = 48.dp)
                            .clip(RoundedCornerShape(10.dp))
                            .clickable(enabled = !quickAwarding) { onInlineAwardPoints(delta, reason) },
                    ) {
                        Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(vertical = 10.dp)) {
                            Text(
                                text = label,
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold,
                                color = if (isPos) semantic.success else semantic.danger,
                            )
                        }
                    }
                }
            }
            Button(
                onClick = { onQuickPoints(profile.studentId) },
                shape = RoundedCornerShape(10.dp),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Icon(Icons.Rounded.Star, contentDescription = null, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text(AppI18n.s(R.string.feature_points), maxLines = 1, softWrap = false)
            }
        }

        // Stitch A04 3-Column KPI Strip (backend orders scoreTrends ascending: oldest -> newest)
        val latestTrend = profile.scoreTrends.lastOrNull()
        val latestScore = latestTrend?.score
        val latestFull = latestTrend?.fullScore ?: 100.0
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Surface(
                color = semantic.cardTonalBg,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f),
            ) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(AppI18n.s(R.string.feature_latest_score), fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        text = if (latestScore != null) "${formatScore(latestScore)}/${formatScore(latestFull)}" else "—",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
            }
            Surface(
                color = semantic.cardTonalBg,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f),
            ) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(AppI18n.s(R.string.feature_points_2), fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        text = if (profile.pointsTotal >= 0) "+${profile.pointsTotal}" else "${profile.pointsTotal}",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                        color = if (profile.pointsTotal >= 0) semantic.success else semantic.danger,
                    )
                }
            }
            Surface(
                color = semantic.cardTonalBg,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f),
            ) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(AppI18n.s(R.string.feature_guardians), fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        text = "${profile.guardians.size}",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                }
            }
        }

        // Stitch A04 Score Trend Card
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(AppI18n.s(R.string.feature_score_trend), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                if (profile.scoreTrends.isEmpty()) {
                    Text(
                        AppI18n.s(R.string.feature_no_exam_scores_yet),
                        fontSize = 13.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    profile.scoreTrends.takeLast(5).reversed().forEach { pt ->
                        val ratio = if (pt.score != null && pt.fullScore > 0) (pt.score / pt.fullScore).toFloat().coerceIn(0f, 1f) else 0f
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(pt.examTitle, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                                Text(
                                    text = if (pt.score != null) "${formatScore(pt.score)}/${formatScore(pt.fullScore)}" else AppI18n.s(R.string.feature_absent),
                                    fontWeight = FontWeight.Bold,
                                    fontFamily = FontFamily.Monospace,
                                    fontSize = 13.sp,
                                    color = if (pt.score != null) semantic.success else semantic.danger,
                                )
                            }
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(5.dp)
                                    .clip(RoundedCornerShape(50))
                                    .background(MaterialTheme.colorScheme.surfaceVariant),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth(ratio)
                                        .height(5.dp)
                                        .clip(RoundedCornerShape(50))
                                        .background(MaterialTheme.colorScheme.primary),
                                )
                            }
                        }
                    }
                }
            }
        }

        // Stitch A04 Guardians Contact Card
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(AppI18n.s(R.string.feature_guardians_2), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                if (profile.guardians.isEmpty()) {
                    Text(
                        AppI18n.s(R.string.feature_no_guardian_phone_recorded),
                        fontSize = 13.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    profile.guardians.forEach { g ->
                        Surface(
                            color = MaterialTheme.colorScheme.surface,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                                        ) {
                                            Text(
                                                "${g.name} · ${g.relation}",
                                                fontWeight = FontWeight.Medium,
                                                fontSize = 14.sp,
                                                maxLines = 1,
                                                overflow = TextOverflow.Ellipsis,
                                                modifier = Modifier.weight(1f, fill = false),
                                            )
                                            if (g.isPrimary) {
                                                Box(
                                                    modifier = Modifier
                                                        .clip(RoundedCornerShape(50))
                                                        .background(MaterialTheme.colorScheme.primaryContainer)
                                                        .padding(horizontal = 6.dp, vertical = 1.dp),
                                                ) {
                                                    Text(
                                                        AppI18n.s(R.string.guardian_primary_badge),
                                                        fontSize = 10.sp,
                                                        fontWeight = FontWeight.SemiBold,
                                                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                                                    )
                                                }
                                            }
                                        }
                                        if (g.phone.isNotBlank()) {
                                            Text(
                                                g.phone,
                                                fontSize = 12.sp,
                                                fontFamily = FontFamily.Monospace,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                        if (g.wechat.isNotBlank()) {
                                            Text(
                                                AppI18n.s(R.string.guardian_wechat_fmt, g.wechat),
                                                fontSize = 12.sp,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                    }
                                    if (g.id.isNotBlank() && onDeleteGuardian != null) {
                                        IconButton(
                                            onClick = { onDeleteGuardian(g) },
                                            modifier = Modifier.size(48.dp),
                                        ) {
                                            Icon(
                                                Icons.Rounded.DeleteOutline,
                                                contentDescription = AppI18n.s(R.string.action_delete),
                                                tint = MaterialTheme.colorScheme.error,
                                                modifier = Modifier.size(20.dp),
                                            )
                                        }
                                    }
                                }
                                if (g.phone.isNotBlank()) {
                                    OutlinedButton(
                                        onClick = {
                                            val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:${g.phone}"))
                                            if (context !is android.app.Activity) {
                                                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                            }
                                            runCatching { context.startActivity(intent) }
                                        },
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                    ) {
                                        Icon(Icons.Rounded.Call, contentDescription = null, modifier = Modifier.size(16.dp))
                                        Spacer(Modifier.width(6.dp))
                                        Text("${AppI18n.s(R.string.feature_call)} · ${g.phone}", maxLines = 1, overflow = TextOverflow.Ellipsis)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Attendance Summary Card
        val att = profile.attendanceSummary
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(AppI18n.s(R.string.profile_attendance_summary), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text("${AppI18n.s(R.string.rollcall_present)} ${att.present}", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = semantic.success)
                    Text("${AppI18n.s(R.string.rollcall_late)} ${att.late}", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = semantic.warning)
                    Text("${AppI18n.s(R.string.rollcall_leave)} ${att.leave}", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = semantic.info)
                    Text("${AppI18n.s(R.string.rollcall_early_leave)} ${att.earlyLeave}", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = semantic.purple)
                    Text("${AppI18n.s(R.string.rollcall_absent)} ${att.absent}", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = semantic.danger)
                }
            }
        }

        // Recent Leaves Card
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(AppI18n.s(R.string.profile_recent_leaves), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                if (profile.leaves.isEmpty()) {
                    Text(AppI18n.s(R.string.profile_no_records), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    profile.leaves.take(5).forEach { lv ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    "${localizedLeaveType(lv.leaveType)} · ${formatLeaveDateRange(lv.startAt, lv.endAt)}",
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.Medium,
                                )
                                if (lv.reason.isNotBlank()) {
                                    Text(lv.reason, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                }
                            }
                            Text(localizedStatusValue(lv.status), fontSize = 12.sp, color = MaterialTheme.colorScheme.primary)
                        }
                    }
                }
            }
        }

        // Recent Point Records Card
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(AppI18n.s(R.string.profile_recent_points), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                if (profile.pointRecords.isEmpty()) {
                    Text(AppI18n.s(R.string.profile_no_records), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    profile.pointRecords.take(6).forEach { pr ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(pr.reason, fontSize = 13.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(
                                text = if (pr.delta > 0) "+${pr.delta}" else "${pr.delta}",
                                fontSize = 13.sp,
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold,
                                color = if (pr.isVoided) MaterialTheme.colorScheme.onSurfaceVariant else if (pr.delta > 0) semantic.success else semantic.danger,
                            )
                        }
                    }
                }
            }
        }

        // Parent Communications Card
        Surface(
            color = semantic.cardTonalBg,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(AppI18n.s(R.string.profile_communications), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                if (profile.communications.isEmpty()) {
                    Text(AppI18n.s(R.string.profile_no_records), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                } else {
                    profile.communications.take(5).forEach { comm ->
                        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(
                                "${localizedCommChannel(comm.channel)} · ${comm.communicatedAt.take(10)}",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            if (comm.content.isNotBlank()) {
                                Text(comm.content, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurface)
                            }
                            if (comm.outcome.isNotBlank()) {
                                Text(comm.outcome, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(16.dp))
    }
}

/** A06: Offline Queue & Conflict Resolution Sheet (single LazyColumn so PullToRefreshBox always scrolls) */
@Composable
fun SyncConflictsSheetContent(
    pendingCount: Int,
    conflicts: List<SyncConflictDto>,
    rejectedOps: List<PersistedOutboxOp> = emptyList(),
    resolvingConflictId: String? = null,
    onRetrySync: () -> Unit,
    onResolveConflict: (String, String) -> Unit,
    onDiscardRejected: (String) -> Unit = {},
) {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    val hasIssues = pendingCount > 0 || conflicts.isNotEmpty() || rejectedOps.isNotEmpty()
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Text(
                AppI18n.s(R.string.feature_sync_queue_conflicts),
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.Bold,
            )
        }
        item {
            Surface(
                color = if (hasIssues) semantic.warningContainer else semantic.successContainer,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(14.dp),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = if (hasIssues) Icons.Rounded.CloudOff else Icons.Rounded.CloudDone,
                        contentDescription = null,
                        tint = if (hasIssues) semantic.warning else semantic.success,
                        modifier = Modifier.size(24.dp),
                    )
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(
                            text = when {
                                pendingCount > 0 -> AppI18n.s(R.string.feature_saved_locally_pending, pendingCount)
                                conflicts.isNotEmpty() -> AppI18n.s(R.string.feature_conflict_s_need_review, conflicts.size)
                                rejectedOps.isNotEmpty() -> AppI18n.s(R.string.sync_rejected_section)
                                else -> AppI18n.s(R.string.feature_all_records_synced_with)
                            },
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 14.sp,
                            color = if (hasIssues) semantic.warning else semantic.success,
                        )
                        Text(
                            text = AppI18n.s(R.string.feature_will_sync_automatically_when),
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Button(
                        onClick = onRetrySync,
                        shape = RoundedCornerShape(10.dp),
                    ) {
                        Icon(Icons.Rounded.Sync, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text(AppI18n.s(R.string.feature_sync), maxLines = 1, softWrap = false)
                    }
                }
            }
        }
        if (rejectedOps.isNotEmpty()) {
            item {
                Text(
                    AppI18n.s(R.string.sync_rejected_section),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = semantic.danger,
                )
            }
            items(rejectedOps, key = { "rej_${it.operationId}" }) { op ->
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = semantic.cardTonalBg,
                    border = BorderStroke(1.dp, semantic.danger.copy(alpha = 0.45f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                "${localizedEntityType(op.entityType)} · ${localizedOperationType(op.operationType)}",
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp,
                            )
                            Text(
                                TeacherErrorMapper.sanitizeStoredErrorMessage(op.errorMessage, context, R.string.sheet_rejected),
                                fontSize = 12.sp,
                                color = semantic.danger,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        OutlinedButton(
                            onClick = { onDiscardRejected(op.operationId) },
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Text(AppI18n.s(R.string.sync_discard_op), fontSize = 12.sp, maxLines = 1, softWrap = false)
                        }
                    }
                }
            }
        }
        items(conflicts, key = { it.id }) { c ->
            val resolving = resolvingConflictId == c.id
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = semantic.cardTonalBg,
                border = BorderStroke(1.dp, semantic.warning.copy(alpha = 0.45f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Rounded.Warning, contentDescription = null, tint = semantic.warning, modifier = Modifier.size(16.dp))
                            Text(
                                "${localizedEntityType(c.entityType)} · ${localizedConflictType(c.conflictType)}",
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Text(
                            "v${c.serverVersion}",
                            fontSize = 12.sp,
                            fontFamily = FontFamily.Monospace,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Surface(
                            color = MaterialTheme.colorScheme.surface,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(AppI18n.s(R.string.feature_local_version), fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
                                Text(c.localSummary, fontSize = 12.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
                            }
                        }
                        Surface(
                            color = MaterialTheme.colorScheme.surface,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(AppI18n.s(R.string.feature_server_version), fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Text(c.serverSummary, fontSize = 12.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(
                            enabled = !resolving,
                            onClick = { onResolveConflict(c.id, "keep_server") },
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text(AppI18n.s(R.string.feature_keep_server), fontSize = 12.sp, maxLines = 1, softWrap = false)
                        }
                        Button(
                            enabled = !resolving,
                            onClick = { onResolveConflict(c.id, "apply_client_as_new_revision") },
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text(AppI18n.s(R.string.feature_keep_local), fontSize = 12.sp, maxLines = 1, softWrap = false)
                        }
                    }
                }
            }
        }
        item { Spacer(Modifier.height(16.dp)) }
    }
}
