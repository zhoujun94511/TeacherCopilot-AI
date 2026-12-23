package com.teachercopilot.core.designsystem

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.teachercopilot.sync.SyncState

@Composable
fun SyncStatusBanner(
    state: SyncState,
    count: Int = 0,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    isEnglish: Boolean = false,
) {
    val semantic = TeacherTheme.semantic
    val label = state.displayLabel(count, isEnglish = isEnglish)
    val (bg, accent, actionText) = when (state) {
        SyncState.SYNCED -> Triple(semantic.successContainer, semantic.success, if (isEnglish) "Up to date" else "已最新")
        SyncState.OFFLINE -> Triple(semantic.warningContainer, semantic.warning, if (isEnglish) "Saved locally" else "离线保存")
        SyncState.PENDING -> Triple(semantic.warningContainer, semantic.warning, if (isEnglish) "Sync Now" else "立即同步")
        SyncState.SYNCING -> Triple(semantic.infoContainer, semantic.info, if (isEnglish) "Syncing" else "同步中")
        SyncState.FAILED -> Triple(semantic.dangerContainer, semantic.danger, if (isEnglish) "Sync Now" else "立即同步")
        SyncState.CONFLICT -> Triple(semantic.dangerContainer, semantic.danger, if (isEnglish) "Resolve" else "去处理")
    }

    Surface(
        color = bg,
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, accent.copy(alpha = 0.25f)),
        modifier = modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .semantics {
                contentDescription = if (isEnglish) "Sync status: $label, $actionText" else "同步状态：$label，$actionText"
            }
            .clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.weight(1f),
            ) {
                Box(
                    modifier = Modifier
                        .size(9.dp)
                        .clip(CircleShape)
                        .background(accent),
                )
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Text(
                text = actionText,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.SemiBold,
                color = accent,
                maxLines = 1,
                softWrap = false,
            )
        }
    }
}
