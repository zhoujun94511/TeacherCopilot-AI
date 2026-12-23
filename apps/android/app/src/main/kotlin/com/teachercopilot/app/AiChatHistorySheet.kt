package com.teachercopilot.app

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForwardIos
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.Class
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.sp
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

@Composable
internal fun AiSkillChipsBar(
    skills: List<AiSkillDto>,
    selectedSkill: String,
    onSelect: (AiSkillDto) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        skills.forEach { sk ->
            FilterChip(
                selected = selectedSkill == sk.id,
                onClick = { onSelect(sk) },
                label = { Text(sk.name, style = MaterialTheme.typography.labelMedium) },
            )
        }
    }
}

@Composable
internal fun AiContextStrip(
    activeClassName: String,
    selectedStudentName: String?,
    hasActiveStudents: Boolean,
    onPickStudent: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 12.dp, vertical = 2.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Surface(
            color = MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.7f),
            shape = RoundedCornerShape(50),
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Icon(
                    Icons.Rounded.Class,
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.onSecondaryContainer,
                    modifier = Modifier.size(13.dp),
                )
                Text(
                    text = AppI18n.s(R.string.ai_context_class, activeClassName),
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                )
            }
        }
        if (hasActiveStudents) {
            val isPicked = !selectedStudentName.isNullOrBlank()
            Surface(
                color = if (isPicked) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
                shape = RoundedCornerShape(50),
                border = BorderStroke(
                    0.75.dp,
                    if (isPicked) MaterialTheme.colorScheme.primary.copy(alpha = 0.5f)
                    else MaterialTheme.colorScheme.outlineVariant,
                ),
                modifier = Modifier.clickable(onClick = onPickStudent),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        Icons.Rounded.Person,
                        contentDescription = null,
                        tint = if (isPicked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(13.dp),
                    )
                    Text(
                        text = if (isPicked) {
                            AppI18n.s(R.string.ai_context_student_selected, selectedStudentName.orEmpty())
                        } else {
                            AppI18n.s(R.string.ai_context_student_none)
                        },
                        fontSize = 11.sp,
                        fontWeight = if (isPicked) FontWeight.SemiBold else FontWeight.Normal,
                        color = if (isPicked) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
internal fun AiReplyActionRow(
    canApplyToClass: Boolean,
    hasActiveStudents: Boolean,
    savingHomework: Boolean,
    savingStudentNote: Boolean,
    onCopy: () -> Unit,
    onSaveHomework: () -> Unit,
    onApplyStudentNote: () -> Unit,
    onShare: () -> Unit,
) {
    HorizontalDivider(
        modifier = Modifier.padding(top = 8.dp, bottom = 6.dp),
        thickness = 0.5.dp,
        color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f),
    )
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(3.dp),
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .clickable(onClick = onCopy)
                .padding(horizontal = 6.dp, vertical = 4.dp),
        ) {
            Icon(
                Icons.Rounded.ContentCopy,
                contentDescription = AppI18n.s(R.string.action_copy),
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.size(13.dp),
            )
            Text(
                text = AppI18n.s(R.string.action_copy),
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (canApplyToClass) {
            Text(
                text = AppI18n.s(R.string.ai_save_as_homework),
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                color = if (savingHomework) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.secondary,
                modifier = Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .clickable(enabled = !savingHomework, onClick = onSaveHomework)
                    .padding(horizontal = 6.dp, vertical = 4.dp),
            )
            if (hasActiveStudents) {
                Text(
                    text = AppI18n.s(R.string.ai_apply_student_note),
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    color = if (savingStudentNote) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.tertiary,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable(enabled = !savingStudentNote, onClick = onApplyStudentNote)
                        .padding(horizontal = 6.dp, vertical = 4.dp),
                )
            }
        }
        Text(
            text = AppI18n.s(R.string.ai_export_share),
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
            color = MaterialTheme.colorScheme.primary,
            modifier = Modifier
                .clip(RoundedCornerShape(6.dp))
                .clickable(onClick = onShare)
                .padding(horizontal = 6.dp, vertical = 4.dp),
        )
    }
}

internal fun defaultAiSkills(): List<AiSkillDto> = listOf(
    AiSkillDto("lesson-planning", AppI18n.s(R.string.ai_skill_lesson)),
    AiSkillDto("grade-analysis", AppI18n.s(R.string.ai_skill_grade)),
    AiSkillDto("semester-comments", AppI18n.s(R.string.ai_skill_comment)),
    AiSkillDto("parent-message", AppI18n.s(R.string.ai_skill_parent)),
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AiChatHistorySheet(
    loading: Boolean,
    conversations: List<LiveBackendClient.AiConversationSummaryDto>,
    activeConversationId: String?,
    onDismiss: () -> Unit,
    onSelect: (LiveBackendClient.AiConversationSummaryDto) -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(AppI18n.s(R.string.ai_history_btn), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(10.dp))
            if (loading) {
                Box(Modifier.fillMaxWidth().padding(vertical = 24.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(strokeWidth = 2.dp, modifier = Modifier.size(24.dp))
                }
            } else if (conversations.isEmpty()) {
                Text(AppI18n.s(R.string.ai_history_empty), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(vertical = 20.dp))
            } else {
                LazyColumn(modifier = Modifier.height(320.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(conversations, key = { it.id }) { conv ->
                        Surface(
                            color = if (conv.id == activeConversationId) MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.5f) else MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.fillMaxWidth().clickable { onSelect(conv) },
                        ) {
                            Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp)) {
                                Text(conv.title.ifBlank { AppI18n.s(R.string.ai_untitled_chat) }, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, maxLines = 1)
                                Text(conv.updatedAt.take(16).replace("T", " "), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

internal fun aiRichStarters(activeClassName: String, selectedSkill: String = "lesson-planning"): List<Triple<String, String, String>> {
    val all = listOf(
        "lesson-planning" to Triple(AppI18n.s(R.string.ai_starter_lesson_title), AppI18n.s(R.string.ai_starter_lesson_preview), AppI18n.s(R.string.ai_starter_lesson_prompt, activeClassName)),
        "grade-analysis" to Triple(AppI18n.s(R.string.ai_starter_exam_title), AppI18n.s(R.string.ai_starter_exam_preview), AppI18n.s(R.string.ai_starter_exam_prompt, activeClassName)),
        "semester-comments" to Triple(AppI18n.s(R.string.ai_starter_comment_title), AppI18n.s(R.string.ai_starter_comment_preview), AppI18n.s(R.string.ai_starter_comment_prompt, activeClassName)),
        "parent-message" to Triple(AppI18n.s(R.string.ai_starter_notice_title), AppI18n.s(R.string.ai_starter_notice_preview), AppI18n.s(R.string.ai_starter_notice_prompt, activeClassName)),
        "homeroom" to Triple(AppI18n.s(R.string.ai_starter_homeroom_title), AppI18n.s(R.string.ai_starter_homeroom_preview), AppI18n.s(R.string.ai_starter_homeroom_prompt, activeClassName)),
    )
    val preferred = all.filter { it.first == selectedSkill }
    val rest = all.filter { it.first != selectedSkill }
    return (preferred + rest).map { it.second }
}

internal suspend fun shareAiMarkdown(context: android.content.Context, text: String) {
    val prepared = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        runCatching {
            val dir = java.io.File(context.cacheDir, "exports").apply { mkdirs() }
            // Prune older exports so cache doesn't grow unbounded
            dir.listFiles()
                ?.sortedByDescending { it.lastModified() }
                ?.drop(10)
                ?.forEach { runCatching { it.delete() } }
            val mdFile = java.io.File(dir, "teachercopilot_${System.currentTimeMillis()}.md")
            mdFile.writeText(text, Charsets.UTF_8)
            val uri = androidx.core.content.FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", mdFile)
            mdFile.name to uri
        }.getOrNull()
    } ?: return
    val (fileName, uri) = prepared
    runCatching {
        val shareIntent = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
            type = "text/markdown"
            putExtra(android.content.Intent.EXTRA_STREAM, uri)
            putExtra(android.content.Intent.EXTRA_TEXT, text)
            clipData = android.content.ClipData.newRawUri(fileName, uri)
            addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        val chooser = android.content.Intent.createChooser(shareIntent, AppI18n.s(R.string.ai_export_share))
        if (context !is android.app.Activity) {
            chooser.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(chooser)
    }
}

@Composable
internal fun AiChatToolsTray(
    visible: Boolean,
    cardTonalBg: Color,
    onCamera: () -> Unit,
    onPhotos: () -> Unit,
    onNewChat: () -> Unit,
) {
    AnimatedVisibility(
        visible = visible,
        enter = expandVertically(),
        exit = shrinkVertically(),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.4f))
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 18.dp),
                horizontalArrangement = Arrangement.SpaceEvenly,
            ) {
                listOf(
                    Triple(Icons.Rounded.CameraAlt, AppI18n.s(R.string.ai_camera), onCamera),
                    Triple(Icons.Rounded.PhotoLibrary, AppI18n.s(R.string.ai_photos), onPhotos),
                    Triple(Icons.Rounded.Refresh, AppI18n.s(R.string.ai_new_chat), onNewChat),
                ).forEach { (icon, label, action) ->
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        modifier = Modifier
                            .clip(RoundedCornerShape(14.dp))
                            .clickable { action() }
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Surface(
                            color = cardTonalBg,
                            shape = RoundedCornerShape(16.dp),
                            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
                            modifier = Modifier.size(56.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center, modifier = Modifier.fillMaxSize()) {
                                Icon(
                                    imageVector = icon,
                                    contentDescription = label,
                                    tint = MaterialTheme.colorScheme.onSurface,
                                    modifier = Modifier.size(26.dp),
                                )
                            }
                        }
                        Text(
                            text = label,
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                        )
                    }
                }
            }
        }
    }
}

@Composable
internal fun AiChatWelcomeStartersCard(
    starters: List<Triple<String, String, String>>,
    cardTonalBg: Color,
    onSelectPrompt: (String) -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        shape = RoundedCornerShape(18.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f)),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(32.dp)
                        .clip(CircleShape)
                        .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)),
                ) {
                    Icon(
                        Icons.Rounded.AutoAwesome,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(18.dp),
                    )
                }
                Text(
                    AppI18n.s(R.string.ai_hello_i_am_your),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
            }
            Text(
                AppI18n.s(R.string.ai_i_can_help_with),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                lineHeight = 19.sp,
            )
            starters.forEachIndexed { idx, (_, questionPreview, fullPrompt) ->
                val featured = idx == 0
                Surface(
                    color = if (featured) MaterialTheme.colorScheme.primary.copy(alpha = 0.08f) else cardTonalBg,
                    shape = RoundedCornerShape(12.dp),
                    border = if (featured) BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.45f)) else null,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { onSelectPrompt(fullPrompt) },
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = questionPreview,
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface,
                            modifier = Modifier.weight(1f).padding(end = 8.dp),
                        )
                        Icon(
                            Icons.AutoMirrored.Rounded.ArrowForwardIos,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(14.dp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
internal fun AiChatCompactStarterChips(
    starters: List<Triple<String, String, String>>,
    onSelectPrompt: (String) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        starters.forEach { (shortTitle, _, fullPrompt) ->
            Surface(
                color = MaterialTheme.colorScheme.secondaryContainer,
                shape = RoundedCornerShape(50),
                modifier = Modifier.clickable { onSelectPrompt(fullPrompt) },
            ) {
                Text(
                    shortTitle,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp),
                )
            }
        }
    }
}

@Composable
internal fun AiVoiceStatusBar(
    isFallbackRecording: Boolean,
    recordingSeconds: Int,
    dangerColor: Color,
    dangerContainer: Color,
    onCancel: () -> Unit,
    onDone: () -> Unit,
) {
    Surface(
        color = if (isFallbackRecording) dangerContainer else MaterialTheme.colorScheme.secondaryContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 4.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                modifier = Modifier
                    .size(9.dp)
                    .clip(CircleShape)
                    .background(if (isFallbackRecording) dangerColor else MaterialTheme.colorScheme.primary),
            )
            val mm = (recordingSeconds / 60).toString().padStart(2, '0')
            val ss = (recordingSeconds % 60).toString().padStart(2, '0')
            Text(
                text = if (isFallbackRecording) {
                    AppI18n.s(R.string.voice_recording_with_limit, mm, ss)
                } else {
                    AppI18n.s(R.string.ai_transcribing_voice)
                },
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                fontFamily = FontFamily.Monospace,
                color = if (isFallbackRecording) dangerColor else MaterialTheme.colorScheme.onSecondaryContainer,
                modifier = Modifier.weight(1f),
            )
            if (isFallbackRecording) {
                TextButton(onClick = onCancel) {
                    Text(AppI18n.s(R.string.ai_cancel), fontSize = 12.sp)
                }
                Button(
                    onClick = onDone,
                    shape = RoundedCornerShape(10.dp),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                ) {
                    Text(AppI18n.s(R.string.ai_done), fontSize = 12.sp, maxLines = 1, softWrap = false)
                }
            }
        }
    }
}
