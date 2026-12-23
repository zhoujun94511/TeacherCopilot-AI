package com.teachercopilot.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.time.LocalDate

internal fun isValidExamFullScore(score: Double?): Boolean =
    score != null && score >= 1.0 && score <= 9999.99

@Composable
internal fun QuickCreateExamDialog(
    defaultSubject: String,
    creating: Boolean,
    onDismiss: () -> Unit,
    onCreate: (title: String, subject: String, fullScore: Double, examDate: String) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var subject by remember { mutableStateOf(defaultSubject) }
    var fullScoreText by remember { mutableStateOf("100") }
    var examDate by remember { mutableStateOf(LocalDate.now().toString()) }
    var showDatePicker by remember { mutableStateOf(false) }

    val parsedFullScore = fullScoreText.trim().toDoubleOrNull()
    val scoreValid = isValidExamFullScore(parsedFullScore)

    AlertDialog(
        onDismissRequest = { if (!creating) onDismiss() },
        title = { Text(AppI18n.s(R.string.grades_new_exam), fontWeight = FontWeight.SemiBold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.grades_exam_title_label)) },
                    placeholder = { Text(AppI18n.s(R.string.grades_exam_title_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = subject,
                    onValueChange = { subject = it },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.grades_exam_subject_label)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = fullScoreText,
                    onValueChange = { fullScoreText = sanitizeDecimalScoreInput(it) },
                    enabled = !creating,
                    label = { Text(AppI18n.s(R.string.grades_exam_full_score_label)) },
                    isError = !scoreValid,
                    supportingText = if (!scoreValid) {
                        { Text(AppI18n.s(R.string.grades_exam_score_invalid)) }
                    } else null,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                DatePickerTriggerField(
                    label = AppI18n.s(R.string.grades_exam_date_label),
                    dateValue = examDate,
                    onClick = { if (!creating) showDatePicker = true },
                )
            }
        },
        confirmButton = {
            Button(
                enabled = !creating && title.trim().isNotEmpty() && subject.trim().isNotEmpty() && scoreValid,
                onClick = {
                    val fs = parsedFullScore ?: return@Button
                    onCreate(title.trim(), subject.trim(), fs, examDate)
                },
            ) {
                Text(AppI18n.s(R.string.action_confirm))
            }
        },
        dismissButton = {
            TextButton(enabled = !creating, onClick = onDismiss) {
                Text(AppI18n.s(R.string.action_cancel))
            }
        },
    )

    if (showDatePicker) {
        TcDatePickerModal(
            initialDateIso = examDate,
            onDateSelected = { examDate = it },
            onDismiss = { showDatePicker = false },
        )
    }
}
