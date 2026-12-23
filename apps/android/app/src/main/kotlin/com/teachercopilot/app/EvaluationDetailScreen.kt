package com.teachercopilot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Assessment
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcEmptyState
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TcSkeletonList
import com.teachercopilot.core.designsystem.TeacherTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.EvaluationDetailScreen() {
    val semantic = TeacherTheme.semantic
    val context = LocalContext.current
    val activeStudents = remember(students) { students.filter { it.status == "active" } }
    val year = remember { LocalDate.now().year }
    val canonicalTerms = remember(year, appLocale) {
        listOf(
            "$year-fall" to AppI18n.s(R.string.eval_term_fall, year),
            "$year-spring" to AppI18n.s(R.string.eval_term_spring, year),
            "${year - 1}-fall" to AppI18n.s(R.string.eval_term_fall, year - 1),
        )
    }
    var selectedTerm by remember {
        val month = LocalDate.now().monthValue
        mutableStateOf(if (month >= 8) "$year-fall" else "$year-spring")
    }
    var userPickedTerm by remember(activeClassId) { mutableStateOf(false) }
    var dimensions by remember { mutableStateOf<List<EvaluationDimensionDto>>(emptyList()) }
    var records by remember { mutableStateOf<List<EvaluationRecordDto>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var showEditDialog by remember { mutableStateOf(false) }
    var showStudentPicker by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    var editStudentId by remember { mutableStateOf<String?>(null) }
    var editStudentFallback by remember { mutableStateOf<CachedStudent?>(null) }
    val editDimInputs = remember { mutableStateMapOf<String, String>() }
    var editComment by remember { mutableStateOf("") }
    var editStatus by remember { mutableStateOf("draft") }

    val defaultDimName = AppI18n.s(R.string.eval_default_dim)
    val effectiveDimNames = remember(dimensions, defaultDimName) {
        if (dimensions.isNotEmpty()) dimensions.map { it.name } else listOf(defaultDimName)
    }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadEvaluations(includeDimensions: Boolean = true) {
        val seq = loadSeqRef.incrementAndGet()
        val cid = activeClassId
        if (cid == null) {
            records = emptyList()
            if (seq == loadSeqRef.get()) loading = false
            return
        }
        loading = true
        loadError = null
        try {
            val (dims, recs) = coroutineScope {
                val dimsDef = if (includeDimensions) {
                    async {
                        suspendRunCatching {
                            withAutoRefresh { s -> withCancellableIo { api.fetchEvaluationDimensions(s) } }
                        }.getOrNull()
                    }
                } else null
                val recsDef = async {
                    withAutoRefresh { s -> withCancellableIo { api.listClassEvaluations(s, cid) } }
                }
                dimsDef?.await() to recsDef.await()
            }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                if (dims != null) dimensions = dims
                records = recs
                loadError = null
                if (!userPickedTerm) {
                    selectedTerm = resolvePreferredEvaluationTerm(selectedTerm, recs)
                }
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                loadError = toTeacherErrorMessage(context, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    LaunchedEffect(activeClassId) { reloadEvaluations(includeDimensions = true) }

    fun populateEditorFields(studentId: String?, explicitExisting: EvaluationRecordDto? = null) {
        val resolvedId = studentId ?: activeStudents.firstOrNull()?.id
        val existing = explicitExisting
            ?: resolvedId?.let { sid -> records.firstOrNull { it.studentId == sid && it.termLabel == selectedTerm } }
        editStudentId = resolvedId
        editStudentFallback = if (resolvedId != null && existing != null && existing.studentName.isNotBlank()) {
            CachedStudent(
                id = resolvedId,
                classId = activeClassId.orEmpty(),
                studentNo = "",
                name = existing.studentName,
                status = "archived",
            )
        } else {
            null
        }
        editDimInputs.clear()
        effectiveDimNames.forEach { dName ->
            val existingScore = existing?.dimensionScores?.get(dName)
            editDimInputs[dName] = existingScore?.let { formatScore(it) } ?: "85"
        }
        editComment = existing?.teacherComment.orEmpty()
        editStatus = existing?.status?.takeIf { it == "published" || it == "draft" } ?: "draft"
    }

    fun openEditorFor(studentId: String?, existing: EvaluationRecordDto? = null) {
        populateEditorFields(studentId, existing)
        showEditDialog = true
    }

    val displayedTerms = remember(canonicalTerms, records) {
        mergeEvaluationTermOptions(canonicalTerms, records)
    }
    val termRecords = records.filter { it.termLabel == selectedTerm }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.eval_title),
                subtitle = activeClassName,
                onBack = { navigateBack() },
            )
        },
        floatingActionButton = {
            if (activeClassId != null && activeStudents.isNotEmpty()) {
                FloatingActionButton(onClick = { openEditorFor(activeStudents.firstOrNull()?.id, null) }) {
                    Icon(Icons.Rounded.Add, contentDescription = AppI18n.s(R.string.eval_add_btn))
                }
            }
        },
    ) { innerPadding ->
        PullToRefreshBox(
            isRefreshing = loading,
            onRefresh = { if (!loading) scope.launch { reloadEvaluations(includeDimensions = true) } },
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding),
        ) {
            Column(modifier = Modifier.fillMaxSize()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                displayedTerms.forEach { (code, label) ->
                    FilterChip(
                        selected = selectedTerm == code,
                        onClick = {
                            userPickedTerm = true
                            selectedTerm = code
                        },
                        label = { Text(label) },
                    )
                }
            }

            if (loading && records.isEmpty()) {
                TcSkeletonList(count = 4, modifier = Modifier.padding(16.dp))
            } else if (loadError != null && records.isEmpty()) {
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState()),
                    contentAlignment = Alignment.Center,
                ) {
                    TcErrorState(
                        message = loadError.orEmpty(),
                        retryLabel = AppI18n.s(R.string.action_retry),
                        onRetry = { scope.launch { reloadEvaluations(includeDimensions = true) } },
                    )
                }
            } else if (termRecords.isEmpty()) {
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState()),
                    contentAlignment = Alignment.Center,
                ) {
                    TcEmptyState(
                        icon = Icons.Rounded.Assessment,
                        title = AppI18n.s(R.string.eval_empty),
                        subtitle = activeClassName,
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 88.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(termRecords, key = { it.id }) { rec ->
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { openEditorFor(rec.studentId, rec) },
                        ) {
                            Column(
                                modifier = Modifier.padding(14.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Row(
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(rec.studentName, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleSmall)
                                        Box(
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(50))
                                                .background(
                                                    if (rec.status == "published") semantic.successContainer else semantic.warningContainer,
                                                )
                                                .padding(horizontal = 8.dp, vertical = 2.dp),
                                        ) {
                                            Text(
                                                text = if (rec.status == "published") {
                                                    AppI18n.s(R.string.eval_status_published)
                                                } else {
                                                    AppI18n.s(R.string.eval_status_draft)
                                                },
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.Medium,
                                                color = if (rec.status == "published") semantic.success else semantic.warning,
                                            )
                                        }
                                    }
                                    Text(
                                        text = "${rec.finalGrade} · ${formatScore(rec.totalScore)}",
                                        fontFamily = FontFamily.Monospace,
                                        fontWeight = FontWeight.Bold,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                                if (rec.teacherComment.isNotBlank()) {
                                    Text(
                                        text = rec.teacherComment,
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

    if (showEditDialog) {
        val invalidDims = effectiveDimNames.filter { dimName ->
            val parsed = parseEvaluationScoreInput(editDimInputs[dimName])
            parsed == null
        }
        AlertDialog(
            onDismissRequest = { if (!saving) showEditDialog = false },
            title = { Text(AppI18n.s(R.string.eval_edit_title)) },
            text = {
                Column(
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(AppI18n.s(R.string.detail_select_student), style = MaterialTheme.typography.labelMedium)
                    val selectorStudents = remember(students, editStudentFallback) {
                        val fb = editStudentFallback
                        if (fb != null && students.none { it.id == fb.id }) students + fb else students
                    }
                    StudentSelectorField(
                        students = selectorStudents,
                        selectedStudentId = editStudentId,
                        onClick = { if (!saving && activeStudents.isNotEmpty()) showStudentPicker = true },
                        enabled = !saving && activeStudents.isNotEmpty(),
                    )
                    effectiveDimNames.forEach { dimName ->
                        val rawVal = editDimInputs[dimName] ?: ""
                        val isScoreErr = parseEvaluationScoreInput(rawVal) == null
                        OutlinedTextField(
                            value = rawVal,
                            onValueChange = { editDimInputs[dimName] = sanitizeDecimalScoreInput(it) },
                            label = { Text("$dimName · ${AppI18n.s(R.string.eval_score_label)}") },
                            isError = isScoreErr,
                            supportingText = if (isScoreErr) {
                                { Text(AppI18n.s(R.string.eval_score_invalid)) }
                            } else null,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                    OutlinedTextField(
                        value = editComment,
                        onValueChange = { editComment = it },
                        label = { Text(AppI18n.s(R.string.eval_comment_label)) },
                        minLines = 2,
                        maxLines = 4,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilterChip(
                            selected = editStatus == "draft",
                            onClick = { editStatus = "draft" },
                            label = { Text(AppI18n.s(R.string.eval_status_draft)) },
                        )
                        FilterChip(
                            selected = editStatus == "published",
                            onClick = { editStatus = "published" },
                            label = { Text(AppI18n.s(R.string.eval_status_published)) },
                        )
                    }
                }
            },
            confirmButton = {
                Button(
                    enabled = !saving && editStudentId != null && invalidDims.isEmpty(),
                    onClick = {
                        if (saving || invalidDims.isNotEmpty()) return@Button
                        val cid = activeClassId ?: return@Button
                        val sid = editStudentId ?: return@Button
                        val parsedScores = buildMap {
                            effectiveDimNames.forEach { dimName ->
                                val num = parseEvaluationScoreInput(editDimInputs[dimName]) ?: return@Button
                                put(dimName, num)
                            }
                        }
                        saving = true
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo {
                                            api.upsertClassEvaluation(
                                                session = s,
                                                classId = cid,
                                                studentId = sid,
                                                termLabel = selectedTerm,
                                                dimensionScores = parsedScores,
                                                teacherComment = editComment.trim().takeIf { it.isNotEmpty() },
                                                status = editStatus,
                                            )
                                        }
                                    }
                                    reloadEvaluations(includeDimensions = false)
                                }.onSuccess {
                                    showEditDialog = false
                                    snackbarHostState.showSnackbar(AppI18n.s(R.string.eval_saved_toast))
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                saving = false
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.action_confirm))
                }
            },
            dismissButton = {
                TextButton(enabled = !saving, onClick = { showEditDialog = false }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }

    if (showStudentPicker) {
        SearchableStudentPickerDialog(
            students = activeStudents,
            selectedStudentId = editStudentId,
            onSelect = { stu -> populateEditorFields(stu.id) },
            onDismiss = { showStudentPicker = false },
        )
    }
}

internal fun parseEvaluationScoreInput(raw: String?): Double? {
    val parsed = raw?.trim()?.toDoubleOrNull() ?: return null
    return if (parsed in 0.0..100.0) parsed else null
}

internal fun mergeEvaluationTermOptions(
    canonicalTerms: List<Pair<String, String>>,
    records: List<EvaluationRecordDto>,
): List<Pair<String, String>> {
    val canonicalCodes = canonicalTerms.map { it.first }.toSet()
    val extraTerms = records
        .map { it.termLabel }
        .filter { it.isNotBlank() && it !in canonicalCodes }
        .distinct()
        .map { it to it }
    return extraTerms + canonicalTerms
}

internal fun resolvePreferredEvaluationTerm(
    currentTerm: String,
    records: List<EvaluationRecordDto>,
): String {
    if (records.isEmpty() || records.any { it.termLabel == currentTerm }) {
        return currentTerm
    }
    return records.firstOrNull { it.termLabel.isNotBlank() }?.termLabel ?: currentTerm
}
