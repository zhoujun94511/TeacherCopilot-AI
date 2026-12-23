package com.teachercopilot.app

import androidx.compose.animation.core.animateIntAsState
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
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DirectionsRun
import androidx.compose.material.icons.rounded.DoneAll
import androidx.compose.material.icons.rounded.EventNote
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.CoreBusinessRules
import com.teachercopilot.sync.RollCallEntry
import java.time.LocalDate

internal fun isLeaveCoveringDate(leave: LeaveSummary, date: LocalDate = LocalDate.now()): Boolean {
    if (!leave.status.equals("approved", ignoreCase = true)) return false
    val startStr = leave.startAt.trim().take(10)
    val endStr = leave.endAt.trim().take(10)
    if (startStr.length < 10 || endStr.length < 10) return false
    val start = runCatching { LocalDate.parse(startStr) }.getOrNull() ?: return false
    val end = runCatching { LocalDate.parse(endStr) }.getOrNull() ?: return false
    return !date.isBefore(start) && !date.isAfter(end)
}

@Immutable
private data class RollCallChipSpec(
    val status: AttendanceStatus,
    val shortLabel: String,
    val fullLabel: String,
    val icon: ImageVector,
    val accent: Color,
    val softBg: Color,
)

@Composable
fun AttendanceRollCallScreen(
    classes: List<CachedClass>,
    activeClassId: String?,
    onSelectClass: (String) -> Unit,
    roster: List<CachedStudent>,
    approvedLeaveStudentIds: Set<String> = emptySet(),
    draftStatuses: Map<String, AttendanceStatus> = emptyMap(),
    draftRemarks: Map<String, String> = emptyMap(),
    hydrationRevision: Int = 0,
    onDraftChanged: (String, AttendanceStatus) -> Unit = { _, _ -> },
    onDraftResetAll: () -> Unit = {},
    submitting: Boolean = false,
    periodLabel: String = "",
    onPeriodLabelChange: (String) -> Unit = {},
    onOpenHistory: (() -> Unit)? = null,
    onOpenStudentProfile: (String) -> Unit = {},
    onSubmitOffline: (List<RollCallEntry>) -> Unit,
    modifier: Modifier = Modifier,
) {
    val entries = remember { mutableStateListOf<RollCallEntry>() }
    var searchQuery by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    var showConfirmAllPresent by remember { mutableStateOf(false) }
    val semantic = TeacherTheme.semantic
    val appLocale = LocalAppLocale.current
    val colorScheme = MaterialTheme.colorScheme

    val activeRoster = remember(roster) { roster.filter { it.status == "active" } }

    LaunchedEffect(activeClassId, periodLabel, activeRoster, approvedLeaveStudentIds, hydrationRevision) {
        entries.clear()
        activeRoster.forEach { s ->
            val defaultStatus = if (s.id in approvedLeaveStudentIds) AttendanceStatus.LEAVE else AttendanceStatus.PRESENT
            entries.add(
                RollCallEntry(
                    studentId = s.id,
                    studentName = s.name,
                    status = draftStatuses[s.id] ?: defaultStatus,
                    remark = draftRemarks[s.id],
                ),
            )
        }
    }

    val studentNoMap = remember(activeRoster) { activeRoster.associate { it.id to it.studentNo } }
    val statusChipSpecs = remember(appLocale, semantic) {
        listOf(
            RollCallChipSpec(
                status = AttendanceStatus.PRESENT,
                shortLabel = AppI18n.s(R.string.rollcall_p),
                fullLabel = AppI18n.s(R.string.rollcall_present),
                icon = Icons.Rounded.CheckCircle,
                accent = semantic.success,
                softBg = semantic.successContainer,
            ),
            RollCallChipSpec(
                status = AttendanceStatus.LATE,
                shortLabel = AppI18n.s(R.string.rollcall_l),
                fullLabel = AppI18n.s(R.string.rollcall_late),
                icon = Icons.Rounded.Schedule,
                accent = semantic.warning,
                softBg = semantic.warningContainer,
            ),
            RollCallChipSpec(
                status = AttendanceStatus.LEAVE,
                shortLabel = AppI18n.s(R.string.rollcall_v),
                fullLabel = AppI18n.s(R.string.rollcall_leave),
                icon = Icons.Rounded.EventNote,
                accent = semantic.info,
                softBg = semantic.infoContainer,
            ),
            RollCallChipSpec(
                status = AttendanceStatus.EARLY_LEAVE,
                shortLabel = AppI18n.s(R.string.rollcall_e),
                fullLabel = AppI18n.s(R.string.rollcall_early_leave),
                icon = Icons.Rounded.DirectionsRun,
                accent = semantic.purple,
                softBg = semantic.purpleContainer,
            ),
            RollCallChipSpec(
                status = AttendanceStatus.ABSENT,
                shortLabel = AppI18n.s(R.string.rollcall_a),
                fullLabel = AppI18n.s(R.string.rollcall_absent),
                icon = Icons.Rounded.Cancel,
                accent = semantic.danger,
                softBg = semantic.dangerContainer,
            ),
        )
    }
    val specByStatus = remember(statusChipSpecs) { statusChipSpecs.associateBy { it.status } }
    val avatarPairs = remember(colorScheme, semantic) {
        listOf(
            colorScheme.primaryContainer to colorScheme.onPrimaryContainer,
            semantic.infoContainer to semantic.info,
            semantic.successContainer to semantic.success,
            semantic.purpleContainer to semantic.purple,
        )
    }

    val summary by remember {
        androidx.compose.runtime.derivedStateOf { CoreBusinessRules.summarizeRollCall(entries) }
    }
    val entryIndexMap by remember {
        androidx.compose.runtime.derivedStateOf {
            entries.withIndex().associate { (idx, entry) -> entry.studentId to idx }
        }
    }
    val filteredEntries by remember {
        androidx.compose.runtime.derivedStateOf {
            val q = searchQuery.trim().lowercase()
            if (q.isEmpty()) entries.toList()
            else entries.filter { e ->
                e.studentName.lowercase().contains(q) ||
                    (studentNoMap[e.studentId]?.lowercase()?.contains(q) == true)
            }
        }
    }

    val resettableExceptionCount = entries.count {
        it.status == AttendanceStatus.LATE ||
            it.status == AttendanceStatus.ABSENT ||
            it.status == AttendanceStatus.EARLY_LEAVE
    }

    fun applyAllPresent() {
        for (i in entries.indices) {
            if (entries[i].status != AttendanceStatus.LEAVE && entries[i].studentId !in approvedLeaveStudentIds) {
                entries[i] = entries[i].copy(status = AttendanceStatus.PRESENT)
            }
        }
        onDraftResetAll()
    }

    Column(modifier = modifier.fillMaxSize()) {
        Surface(color = colorScheme.surface) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                val defaultQuickLabel = AppI18n.s(R.string.main_mobile_quick_roll_call)
                val effectivePeriod = periodLabel.ifBlank { defaultQuickLabel }
                val periodPresets = remember(appLocale, periodLabel) {
                    val base = listOf(defaultQuickLabel) + (1..8).map { AppI18n.s(R.string.schedule_period_fmt, it) }
                    if (periodLabel.isNotBlank() && periodLabel !in base) listOf(periodLabel) + base else base
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(
                        modifier = Modifier.weight(1f).horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        periodPresets.forEach { label ->
                            FilterChip(
                                selected = effectivePeriod == label,
                                onClick = { onPeriodLabelChange(label) },
                                label = { Text(label, fontSize = 12.sp, maxLines = 1, softWrap = false) },
                            )
                        }
                    }
                    if (onOpenHistory != null) {
                        TextButton(
                            onClick = onOpenHistory,
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Icon(Icons.Rounded.History, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(AppI18n.s(R.string.attendance_history_btn), fontSize = 12.sp, maxLines = 1, softWrap = false)
                        }
                    }
                }

                TextField(
                    value = searchQuery,
                    onValueChange = { searchQuery = it },
                    placeholder = { Text(AppI18n.s(R.string.rollcall_search_name_or_id), fontSize = 14.sp) },
                    leadingIcon = {
                        Icon(
                            Icons.Rounded.Search,
                            contentDescription = null,
                            tint = colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(20.dp),
                        )
                    },
                    trailingIcon = {
                        if (searchQuery.isNotEmpty()) {
                            IconButton(onClick = { searchQuery = "" }) {
                                Icon(Icons.Rounded.Close, contentDescription = AppI18n.s(R.string.rollcall_clear), modifier = Modifier.size(18.dp))
                            }
                        }
                    },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = TextFieldDefaults.colors(
                        focusedContainerColor = colorScheme.surfaceVariant,
                        unfocusedContainerColor = colorScheme.surfaceVariant,
                        focusedIndicatorColor = Color.Transparent,
                        unfocusedIndicatorColor = Color.Transparent,
                    ),
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(min = 48.dp),
                )

                val totalCnt = entries.size.coerceAtLeast(1).toFloat()
                val pCnt = summary[AttendanceStatus.PRESENT] ?: 0
                val lCnt = summary[AttendanceStatus.LATE] ?: 0
                val lvCnt = summary[AttendanceStatus.LEAVE] ?: 0
                val eCnt = summary[AttendanceStatus.EARLY_LEAVE] ?: 0
                val aCnt = summary[AttendanceStatus.ABSENT] ?: 0
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(semantic.cardTonalBg)
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (entries.isNotEmpty()) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(7.dp)
                                .clip(RoundedCornerShape(50))
                                .background(colorScheme.outline.copy(alpha = 0.2f)),
                            horizontalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            if (pCnt > 0) Box(Modifier.weight(pCnt / totalCnt).fillMaxSize().background(semantic.success))
                            if (lCnt > 0) Box(Modifier.weight(lCnt / totalCnt).fillMaxSize().background(semantic.warning))
                            if (lvCnt > 0) Box(Modifier.weight(lvCnt / totalCnt).fillMaxSize().background(semantic.info))
                            if (eCnt > 0) Box(Modifier.weight(eCnt / totalCnt).fillMaxSize().background(semantic.purple))
                            if (aCnt > 0) Box(Modifier.weight(aCnt / totalCnt).fillMaxSize().background(semantic.danger))
                        }
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Row(
                            modifier = Modifier
                                .weight(1f)
                                .horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            CompactStat(AppI18n.s(R.string.rollcall_present), pCnt, semantic.success)
                            CompactStat(AppI18n.s(R.string.rollcall_late), lCnt, semantic.warning)
                            CompactStat(AppI18n.s(R.string.rollcall_absent), aCnt, semantic.danger)
                            CompactStat(AppI18n.s(R.string.rollcall_leave), lvCnt, semantic.info)
                            CompactStat(AppI18n.s(R.string.rollcall_early_leave), eCnt, semantic.purple)
                        }
                        TextButton(
                            onClick = {
                                if (resettableExceptionCount > 0) {
                                    showConfirmAllPresent = true
                                } else {
                                    applyAllPresent()
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Icon(Icons.Rounded.DoneAll, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(AppI18n.s(R.string.rollcall_all), fontSize = 13.sp, maxLines = 1, softWrap = false)
                        }
                    }
                }
            }
        }

        HorizontalDivider(color = colorScheme.outlineVariant)

        if (entries.isEmpty()) {
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(32.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    AppI18n.s(R.string.rollcall_no_students_in_this),
                    style = MaterialTheme.typography.bodyMedium,
                    color = colorScheme.onSurfaceVariant,
                )
            }
        } else {
            // A-UX-1: Clean 2-row classroom ergonomics student cards with >= 48dp touch chips
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .background(colorScheme.background),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                itemsIndexed(filteredEntries, key = { _, it -> it.studentId }) { _, item ->
                    val realIdx = entryIndexMap[item.studentId] ?: -1
                    val (avatarBg, avatarFg) = avatarPairs[kotlin.math.abs(item.studentName.hashCode()) % avatarPairs.size]
                    val studentNo = studentNoMap[item.studentId].orEmpty()
                    val currentSpec = specByStatus[item.status] ?: statusChipSpecs.first()

                    Surface(
                        color = colorScheme.surface,
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(0.5.dp, colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            // Row 1: Avatar + full Student Name + Student No + current status badge
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(10.dp))
                                    .clickable { onOpenStudentProfile(item.studentId) }
                                    .padding(vertical = 2.dp),
                            ) {
                                Box(
                                    contentAlignment = Alignment.Center,
                                    modifier = Modifier
                                        .size(38.dp)
                                        .clip(CircleShape)
                                        .background(avatarBg),
                                ) {
                                    Text(
                                        text = item.studentName.take(1),
                                        color = avatarFg,
                                        fontWeight = FontWeight.Bold,
                                        fontSize = 15.sp,
                                    )
                                }
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = item.studentName,
                                        style = MaterialTheme.typography.bodyLarge,
                                        fontWeight = FontWeight.SemiBold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    if (studentNo.isNotBlank()) {
                                        Text(
                                            text = studentNo,
                                            style = MaterialTheme.typography.labelSmall.merge(
                                                TextStyle(fontFeatureSettings = "tnum"),
                                            ),
                                            color = colorScheme.onSurfaceVariant,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                }
                                Surface(
                                    color = currentSpec.softBg,
                                    shape = RoundedCornerShape(50),
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                                    ) {
                                        Icon(
                                            imageVector = currentSpec.icon,
                                            contentDescription = null,
                                            tint = currentSpec.accent,
                                            modifier = Modifier.size(14.dp),
                                        )
                                        Text(
                                            text = currentSpec.fullLabel,
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.SemiBold,
                                            color = currentSpec.accent,
                                            maxLines = 1,
                                            softWrap = false,
                                        )
                                    }
                                }
                            }

                            // Row 2: 5 equal-width >= 48dp semantic chips with Role.RadioButton semantics
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                statusChipSpecs.forEach { spec ->
                                    val st = spec.status
                                    val selected = item.status == st
                                    val bgColor = if (selected) spec.softBg else colorScheme.surfaceVariant.copy(alpha = 0.7f)
                                    val fgColor = if (selected) spec.accent else colorScheme.onSurfaceVariant
                                    val border = if (selected) BorderStroke(1.25.dp, spec.accent.copy(alpha = 0.75f)) else null
                                    Surface(
                                        color = bgColor,
                                        shape = RoundedCornerShape(10.dp),
                                        border = border,
                                        modifier = Modifier
                                            .weight(1f)
                                            .heightIn(min = 48.dp)
                                            .clip(RoundedCornerShape(10.dp))
                                            .selectable(
                                                selected = selected,
                                                role = Role.RadioButton,
                                                onClick = {
                                                    if (realIdx >= 0) {
                                                        entries[realIdx] = item.copy(status = st)
                                                        onDraftChanged(item.studentId, st)
                                                    }
                                                },
                                            )
                                            .semantics {
                                                contentDescription = AppI18n.s(
                                                    R.string.rollcall_mark_as,
                                                    item.studentName,
                                                    spec.fullLabel,
                                                )
                                            },
                                    ) {
                                        Column(
                                            horizontalAlignment = Alignment.CenterHorizontally,
                                            verticalArrangement = Arrangement.Center,
                                            modifier = Modifier.padding(horizontal = 2.dp, vertical = 6.dp),
                                        ) {
                                            Icon(
                                                imageVector = spec.icon,
                                                contentDescription = null,
                                                tint = fgColor,
                                                modifier = Modifier.size(16.dp),
                                            )
                                            Spacer(Modifier.height(2.dp))
                                            Text(
                                                text = spec.shortLabel,
                                                fontSize = 12.sp,
                                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                                color = fgColor,
                                                maxLines = 1,
                                                softWrap = false,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Surface(
                color = colorScheme.surface,
                shadowElevation = 4.dp,
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = AppI18n.s(R.string.rollcall_checked, entries.size),
                            style = MaterialTheme.typography.titleSmall,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = AppI18n.s(
                                R.string.rollcall_present_other,
                                summary[AttendanceStatus.PRESENT] ?: 0,
                                (entries.size - (summary[AttendanceStatus.PRESENT] ?: 0)),
                            ),
                            style = MaterialTheme.typography.labelSmall,
                            color = colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Button(
                        enabled = !submitting,
                        onClick = { onSubmitOffline(entries.toList()) },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Icon(Icons.Rounded.Check, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text(
                            if (submitting) AppI18n.s(R.string.rollcall_submitting) else AppI18n.s(R.string.rollcall_submit),
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false,
                        )
                    }
                }
            }
        }
    }

    if (showConfirmAllPresent) {
        AlertDialog(
            onDismissRequest = { showConfirmAllPresent = false },
            title = { Text(AppI18n.s(R.string.rollcall_all_confirm_title)) },
            text = { Text(AppI18n.s(R.string.rollcall_all_confirm_body, resettableExceptionCount)) },
            confirmButton = {
                Button(
                    onClick = {
                        showConfirmAllPresent = false
                        applyAllPresent()
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(onClick = { showConfirmAllPresent = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}

@Composable
private fun CompactStat(label: String, count: Int, color: Color) {
    val animatedCount by animateIntAsState(targetValue = count, label = "statCount")
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            "$animatedCount",
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            color = color,
            style = TextStyle(fontFeatureSettings = "tnum"),
        )
    }
}
