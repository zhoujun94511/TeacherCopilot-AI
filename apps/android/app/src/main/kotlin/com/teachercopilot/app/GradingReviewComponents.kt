package com.teachercopilot.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Remove
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.round

internal fun clampGradingScore(raw: Double, maxScore: Double): Double {
    val safeMax = maxScore.coerceAtLeast(0.0)
    val clamped = raw.coerceIn(0.0, safeMax)
    return round(clamped * 100.0) / 100.0
}

internal fun sanitizeDecimalScoreInput(raw: String): String {
    var seenDot = false
    return buildString(raw.length) {
        for (ch in raw) {
            if (ch.isDigit()) {
                append(ch)
            } else if (ch == '.' && !seenDot) {
                seenDot = true
                append(ch)
            }
        }
    }
}

internal fun parseMathVerifyConflict(mathVerifyJson: String?): String? {
    if (mathVerifyJson.isNullOrBlank()) return null
    val trimmed = mathVerifyJson.trim()
    val obj = try {
        JSONObject(trimmed).takeIf { it.length() > 0 }
    } catch (_: Throwable) {
        null
    }
    if (obj != null) {
        val status = obj.safeStr("status").lowercase()
        val hasConflictFlag = obj.optBoolean("conflict", false) ||
            obj.optBoolean("has_conflict", false) ||
            (obj.has("matched") && !obj.isNull("matched") && !obj.optBoolean("matched", true)) ||
            (obj.has("is_match") && !obj.isNull("is_match") && !obj.optBoolean("is_match", true)) ||
            (obj.has("verified") && !obj.isNull("verified") && !obj.optBoolean("verified", true)) ||
            status in setOf("conflict", "mismatch", "failed", "warning", "discrepancy")
        if (!hasConflictFlag) return null
        val detail = obj.safeStr("reason").ifBlank {
            obj.safeStr("note").ifBlank {
                obj.safeStr("message").ifBlank {
                    obj.safeStr("warning")
                }
            }
        }
        return detail.ifBlank { status.ifBlank { "conflict" } }
    }
    val statusVal = Regex("\"status\"\\s*:\\s*\"([^\"]+)\"").find(trimmed)?.groupValues?.getOrNull(1)?.lowercase().orEmpty()
    val hasConflictFlag = Regex("\"(conflict|has_conflict)\"\\s*:\\s*true\\b").containsMatchIn(trimmed) ||
        Regex("\"(matched|is_match|verified)\"\\s*:\\s*false\\b").containsMatchIn(trimmed) ||
        statusVal in setOf("conflict", "mismatch", "failed", "warning", "discrepancy")
    if (!hasConflictFlag) return null
    val detail = listOf("reason", "note", "message", "warning").firstNotNullOfOrNull { key ->
        Regex("\"$key\"\\s*:\\s*\"([^\"]+)\"").find(trimmed)?.groupValues?.getOrNull(1)?.takeIf { it.isNotBlank() }
    }
    return detail ?: statusVal.ifBlank { "conflict" }
}

internal fun decodeBase64DataUrlBitmap(dataUrl: String, maxDimension: Int = 960): Bitmap? {
    if (dataUrl.isBlank()) return null
    return runCatching {
        val base64Part = dataUrl.substringAfter("base64,", missingDelimiterValue = dataUrl).trim()
        if (base64Part.isEmpty()) return null
        val bytes = Base64.decode(base64Part, Base64.DEFAULT)
        if (bytes.isEmpty()) return null
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        var sample = 1
        while (bounds.outWidth / sample > maxDimension || bounds.outHeight / sample > maxDimension) {
            sample *= 2
        }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
    }.getOrNull()
}

@Composable
internal fun ExamPhotoZoomDialog(
    bitmap: Bitmap,
    title: String,
    onDismiss: () -> Unit,
) {
    var scale by remember(bitmap) { mutableFloatStateOf(1f) }
    var offset by remember(bitmap) { mutableStateOf(Offset.Zero) }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(
            usePlatformDefaultWidth = false,
            decorFitsSystemWindows = false,
        ),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black.copy(alpha = 0.94f))
                .safeDrawingPadding(),
        ) {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = title,
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(bitmap) {
                        detectTransformGestures { _, pan, zoom, _ ->
                            val nextScale = (scale * zoom).coerceIn(1f, 4.5f)
                            scale = nextScale
                            offset = if (nextScale <= 1.01f) {
                                Offset.Zero
                            } else {
                                Offset(
                                    x = (offset.x + pan.x).coerceIn(-1200f, 1200f),
                                    y = (offset.y + pan.y).coerceIn(-1600f, 1600f),
                                )
                            }
                        }
                    }
                    .pointerInput(bitmap) {
                        detectTapGestures(
                            onDoubleTap = {
                                if (scale > 1.2f) {
                                    scale = 1f
                                    offset = Offset.Zero
                                } else {
                                    scale = 2.4f
                                }
                            },
                        )
                    }
                    .graphicsLayer(
                        scaleX = scale,
                        scaleY = scale,
                        translationX = offset.x,
                        translationY = offset.y,
                    ),
            )
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.TopCenter)
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = title,
                    color = Color.White,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    FilledTonalButton(
                        onClick = {
                            if (scale > 1.2f) {
                                scale = 1f
                                offset = Offset.Zero
                            } else {
                                scale = 2.2f
                            }
                        },
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                    ) {
                        Text(if (scale > 1.2f) "1x" else "2x", fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                    }
                    IconButton(
                        onClick = onDismiss,
                        modifier = Modifier
                            .size(48.dp)
                            .clip(CircleShape)
                            .background(Color.White.copy(alpha = 0.18f)),
                    ) {
                        Icon(
                            Icons.Rounded.Close,
                            contentDescription = AppI18n.s(R.string.grading_photo_close),
                            tint = Color.White,
                        )
                    }
                }
            }
        }
    }
}

@Composable
internal fun GradingQuestionCard(
    question: GradingQuestionDto,
    readOnly: Boolean,
    enabled: Boolean,
    onScoreChange: (Double) -> Unit,
    onPreviewBitmap: (Bitmap, String) -> Unit,
) {
    val semantic = TeacherTheme.semantic
    val lowConf = question.confidence < 0.6
    val mathConflict = remember(question.mathVerifyJson) { parseMathVerifyConflict(question.mathVerifyJson) }
    val decodedCrop by produceState<Pair<Bitmap, ImageBitmap>?>(initialValue = null, question.cropDataUrl) {
        if (question.cropDataUrl.isBlank()) {
            value = null
            return@produceState
        }
        value = withContext(Dispatchers.Default) {
            decodeBase64DataUrlBitmap(question.cropDataUrl)?.let { bmp -> bmp to bmp.asImageBitmap() }
        }
    }
    var scoreInputText by remember(question.questionNo) { mutableStateOf(formatScore(question.score)) }
    var isFocused by remember(question.questionNo) { mutableStateOf(false) }

    LaunchedEffect(question.score) {
        val trimmed = scoreInputText.trim()
        val parsed = trimmed.toDoubleOrNull()
        val shouldSync = !isFocused ||
            (!trimmed.endsWith(".") && (parsed == null || abs(parsed - question.score) > 0.001))
        if (shouldSync) {
            scoreInputText = formatScore(question.score)
        }
    }

    val halfScore = remember(question.maxScore) {
        clampGradingScore(round(question.maxScore / 2.0 * 2.0) / 2.0, question.maxScore)
    }
    val quickPills = remember(question.maxScore, halfScore) {
        listOf(
            0.0 to "0",
            halfScore to "${AppI18n.s(R.string.grading_score_half)} ${formatScore(halfScore)}",
            question.maxScore to "${AppI18n.s(R.string.grading_score_full)} ${formatScore(question.maxScore)}",
        ).distinctBy { it.first }
    }

    Surface(
        shape = RoundedCornerShape(14.dp),
        color = semantic.cardTonalBg,
        border = when {
            mathConflict != null -> BorderStroke(1.dp, semantic.danger.copy(alpha = 0.55f))
            lowConf -> BorderStroke(1.dp, semantic.warning.copy(alpha = 0.55f))
            else -> null
        },
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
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
                    Text(AppI18n.s(R.string.feature_q, question.questionNo), fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    if (lowConf) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(50))
                                .background(semantic.warningContainer)
                                .padding(horizontal = 6.dp, vertical = 2.dp),
                        ) {
                            Text(AppI18n.s(R.string.feature_check), fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = semantic.warning)
                        }
                    }
                    if (mathConflict != null) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(50))
                                .background(semantic.dangerContainer)
                                .padding(horizontal = 6.dp, vertical = 2.dp),
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(3.dp),
                            ) {
                                Icon(Icons.Rounded.WarningAmber, contentDescription = null, tint = semantic.danger, modifier = Modifier.size(11.dp))
                                Text(
                                    AppI18n.s(R.string.grading_math_verify_conflict),
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = semantic.danger,
                                )
                            }
                        }
                    }
                }
                Text(
                    "${formatScore(question.score)}/${formatScore(question.maxScore)}",
                    fontWeight = FontWeight.Bold,
                    fontFamily = FontFamily.Monospace,
                    color = MaterialTheme.colorScheme.primary,
                )
            }

            if (mathConflict != null && mathConflict != "conflict") {
                Text(
                    text = AppI18n.s(R.string.grading_math_verify_conflict_detail, mathConflict),
                    fontSize = 12.sp,
                    color = semantic.danger,
                )
            }

            decodedCrop?.let { (cropBitmap, cropImageBitmap) ->
                val cropTitle = "${AppI18n.s(R.string.feature_q, question.questionNo)} · ${AppI18n.s(R.string.grading_question_crop)}"
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(110.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.surface)
                        .clickable { onPreviewBitmap(cropBitmap, cropTitle) },
                ) {
                    Image(
                        bitmap = cropImageBitmap,
                        contentDescription = cropTitle,
                        contentScale = ContentScale.Fit,
                        modifier = Modifier.fillMaxSize(),
                    )
                    Surface(
                        color = Color.Black.copy(alpha = 0.55f),
                        shape = RoundedCornerShape(6.dp),
                        modifier = Modifier.align(Alignment.BottomEnd).padding(6.dp),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(3.dp),
                        ) {
                            Icon(Icons.Rounded.ZoomIn, contentDescription = null, tint = Color.White, modifier = Modifier.size(12.dp))
                            Text(AppI18n.s(R.string.grading_photo_tap_zoom), fontSize = 10.sp, color = Color.White)
                        }
                    }
                }
            }

            if (question.studentAnswer.isNotBlank()) {
                Surface(
                    color = MaterialTheme.colorScheme.surface,
                    shape = RoundedCornerShape(8.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        AppI18n.s(R.string.feature_student, question.studentAnswer),
                        fontSize = 12.sp,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                    )
                }
            }
            if (question.referenceAnswer.isNotBlank()) {
                Text(
                    AppI18n.s(R.string.feature_reference, question.referenceAnswer),
                    fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (question.reason.isNotBlank()) {
                Text(
                    AppI18n.s(R.string.feature_ai_note, question.reason),
                    fontSize = 12.sp,
                    color = semantic.warning,
                )
            }

            if (!readOnly) {
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    quickPills.forEach { (v, label) ->
                        val sel = abs(question.score - v) < 0.01
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .background(if (sel) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface)
                                .clickable(enabled = enabled) {
                                    scoreInputText = formatScore(v)
                                    onScoreChange(v)
                                }
                                .padding(horizontal = 14.dp, vertical = 10.dp),
                        ) {
                            Text(
                                text = label,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                fontFamily = FontFamily.Monospace,
                                color = if (sel) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                            )
                        }
                    }
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilledTonalIconButton(
                        enabled = enabled && question.score > 0.0,
                        onClick = {
                            val next = clampGradingScore(question.score - 0.5, question.maxScore)
                            scoreInputText = formatScore(next)
                            onScoreChange(next)
                        },
                        modifier = Modifier.size(48.dp),
                    ) {
                        Icon(Icons.Rounded.Remove, contentDescription = "-0.5", modifier = Modifier.size(18.dp))
                    }
                    val parsedInput = scoreInputText.trim().toDoubleOrNull()
                    val isScoreError = scoreInputText.isBlank() || parsedInput == null || parsedInput > question.maxScore
                    OutlinedTextField(
                        value = scoreInputText,
                        onValueChange = { raw ->
                            val filtered = sanitizeDecimalScoreInput(raw)
                            val parsed = filtered.toDoubleOrNull()
                            if (parsed != null) {
                                val clamped = clampGradingScore(parsed, question.maxScore)
                                scoreInputText = if (parsed > question.maxScore) {
                                    formatScore(clamped)
                                } else {
                                    filtered
                                }
                                onScoreChange(clamped)
                            } else {
                                scoreInputText = filtered
                            }
                        },
                        enabled = enabled,
                        isError = isScoreError,
                        singleLine = true,
                        label = { Text(AppI18n.s(R.string.grading_score_input_label), fontSize = 11.sp) },
                        suffix = { Text("/${formatScore(question.maxScore)}", fontSize = 12.sp, fontFamily = FontFamily.Monospace) },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier
                            .weight(1f)
                            .onFocusChanged { focusState ->
                                val wasFocused = isFocused
                                isFocused = focusState.isFocused
                                if (wasFocused && !focusState.isFocused) {
                                    scoreInputText = formatScore(question.score)
                                }
                            },
                    )
                    FilledTonalIconButton(
                        enabled = enabled && question.score < question.maxScore,
                        onClick = {
                            val next = clampGradingScore(question.score + 0.5, question.maxScore)
                            scoreInputText = formatScore(next)
                            onScoreChange(next)
                        },
                        modifier = Modifier.size(48.dp),
                    ) {
                        Icon(Icons.Rounded.Add, contentDescription = "+0.5", modifier = Modifier.size(18.dp))
                    }
                }
            }
        }
    }
}
