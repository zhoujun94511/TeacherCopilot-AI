package com.teachercopilot.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Keyboard
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme

@Composable
internal fun AiChatComposerBar(
    aiInput: String,
    hasAttachedPhoto: Boolean,
    voiceInputMode: Boolean,
    isFallbackRecording: Boolean,
    aiSending: Boolean,
    showToolsTray: Boolean,
    onInputChange: (String) -> Unit,
    onToggleVoiceMode: () -> Unit,
    onLaunchVoice: () -> Unit,
    onStopGenerating: () -> Unit,
    onSend: () -> Unit,
    onToggleToolsTray: () -> Unit,
    onCamera: () -> Unit,
    onPhotos: () -> Unit,
    onNewChat: () -> Unit,
) {
    val semantic = TeacherTheme.semantic
    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f))
    Surface(
        color = MaterialTheme.colorScheme.surface,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.Bottom,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                IconButton(
                    onClick = onToggleVoiceMode,
                    modifier = Modifier.size(48.dp),
                ) {
                    Icon(
                        imageVector = if (voiceInputMode) Icons.Rounded.Keyboard else Icons.Rounded.Mic,
                        contentDescription = if (voiceInputMode) {
                            AppI18n.s(R.string.ai_switch_to_keyboard)
                        } else {
                            AppI18n.s(R.string.ai_switch_to_voice)
                        },
                        tint = if (isFallbackRecording) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(24.dp),
                    )
                }

                if (voiceInputMode) {
                    Surface(
                        color = if (isFallbackRecording) semantic.dangerContainer else semantic.cardTonalBg,
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(
                            1.dp,
                            if (isFallbackRecording) semantic.danger.copy(alpha = 0.45f)
                            else MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f),
                        ),
                        modifier = Modifier
                            .weight(1f)
                            .heightIn(min = 48.dp)
                            .clickable(onClick = onLaunchVoice),
                    ) {
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp),
                        ) {
                            Text(
                                text = if (isFallbackRecording) {
                                    AppI18n.s(R.string.ai_recording_tap_to_finish)
                                } else {
                                    AppI18n.s(R.string.ai_tap_to_speak)
                                },
                                fontSize = 15.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = if (isFallbackRecording) semantic.danger else MaterialTheme.colorScheme.onSurface,
                            )
                        }
                    }
                } else {
                    TextField(
                        value = aiInput,
                        onValueChange = onInputChange,
                        placeholder = {
                            Text(
                                AppI18n.s(R.string.ai_message_ai_copilot),
                                fontSize = 15.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        },
                        minLines = 1,
                        maxLines = 5,
                        shape = RoundedCornerShape(12.dp),
                        colors = TextFieldDefaults.colors(
                            focusedContainerColor = semantic.cardTonalBg,
                            unfocusedContainerColor = semantic.cardTonalBg,
                            focusedIndicatorColor = Color.Transparent,
                            unfocusedIndicatorColor = Color.Transparent,
                        ),
                        modifier = Modifier
                            .weight(1f)
                            .heightIn(min = 48.dp),
                    )
                }

                if (aiSending) {
                    Button(
                        onClick = onStopGenerating,
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                        shape = RoundedCornerShape(10.dp),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 0.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Icon(Icons.Rounded.Stop, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(4.dp))
                        Text(
                            AppI18n.s(R.string.ai_stop),
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false,
                        )
                    }
                } else if (aiInput.isNotBlank() || hasAttachedPhoto) {
                    Button(
                        enabled = !aiSending,
                        onClick = onSend,
                        shape = RoundedCornerShape(10.dp),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 0.dp),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Text(
                            AppI18n.s(R.string.ai_send),
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false,
                        )
                    }
                } else {
                    IconButton(
                        onClick = onToggleToolsTray,
                        modifier = Modifier
                            .size(48.dp)
                            .clip(CircleShape)
                            .background(
                                if (showToolsTray) MaterialTheme.colorScheme.secondaryContainer
                                else Color.Transparent,
                            ),
                    ) {
                        Icon(
                            imageVector = if (showToolsTray) Icons.Rounded.Close else Icons.Rounded.Add,
                            contentDescription = AppI18n.s(R.string.ai_more_tools),
                            tint = if (showToolsTray) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(24.dp),
                        )
                    }
                }
            }

            AiChatToolsTray(
                visible = showToolsTray,
                cardTonalBg = semantic.cardTonalBg,
                onCamera = onCamera,
                onPhotos = onPhotos,
                onNewChat = onNewChat,
            )
        }
    }
}
