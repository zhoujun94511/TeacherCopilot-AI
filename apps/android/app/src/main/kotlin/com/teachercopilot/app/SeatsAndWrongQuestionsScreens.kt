package com.teachercopilot.app

import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.AutoFixHigh
import androidx.compose.material.icons.rounded.EventSeat
import androidx.compose.material.icons.rounded.MenuBook
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TeacherTheme
import com.teachercopilot.core.designsystem.tcStableTopBarWindowInsets
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.SeatMapPatrolScreen() {
    val context = LocalContext.current
    var remoteSeatsDto by remember(activeClassId) { mutableStateOf<ClassSeatsDto?>(null) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var pickedStudent by remember { mutableStateOf<Pair<String, String>?>(null) }
    var awardingPoints by remember { mutableStateOf(false) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadSeats() {
        val seq = loadSeqRef.incrementAndGet()
        val cid = activeClassId
        if (cid == null) {
            remoteSeatsDto = null
            loadError = null
            if (seq == loadSeqRef.get()) loading = false
            return
        }
        loading = true
        loadError = null
        try {
            val result = suspendRunCatching {
                withAutoRefresh { s -> withCancellableIo { api.fetchClassSeats(s, cid) } }
            }
            if (seq == loadSeqRef.get() && activeClassId == cid) {
                result.onSuccess { fetched ->
                    remoteSeatsDto = fetched
                    loadError = null
                }.onFailure { err ->
                    loadError = toTeacherErrorMessage(context, err, R.string.err_load_list_failed)
                }
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    // Decoupled from students so roster refreshes never re-trigger GET /classes/{id}/seats.
    LaunchedEffect(activeClassId) { reloadSeats() }

    val activeStudents = remember(students) { activeStudentsOf(students) }
    val hasRemoteSeats = remoteSeatsDto?.seats?.any { !it.studentId.isNullOrBlank() } == true
    val cols = if (hasRemoteSeats) (remoteSeatsDto?.columns ?: 6).coerceIn(3, 10) else 4
    val seats = remember(remoteSeatsDto, activeStudents) {
        val fetched = remoteSeatsDto
        if (fetched != null && fetched.seats.any { !it.studentId.isNullOrBlank() }) {
            fetched.seats
        } else {
            activeStudents.mapIndexed { idx, stu ->
                SeatSlotDto(row = idx / 4, col = idx % 4, studentId = stu.id, studentName = stu.name)
            }
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                windowInsets = tcStableTopBarWindowInsets(),
                title = {
                    Column {
                        Text(AppI18n.s(R.string.seat_map_title), fontWeight = FontWeight.SemiBold)
                        Text(activeClassName, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { navigateBack() }) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        if (loading) {
            Box(Modifier.fillMaxSize().padding(pad), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(strokeWidth = 2.5.dp)
            }
        } else if (loadError != null && seats.isEmpty()) {
            Box(Modifier.fillMaxSize().padding(pad), contentAlignment = Alignment.Center) {
                TcErrorState(
                    message = loadError.orEmpty(),
                    retryLabel = AppI18n.s(R.string.action_retry),
                    onRetry = { scope.launch { reloadSeats() } },
                )
            }
        } else if (seats.isEmpty()) {
            Box(Modifier.fillMaxSize().padding(pad), contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Rounded.EventSeat, contentDescription = null, modifier = Modifier.size(44.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(AppI18n.s(R.string.dash_no_students_loaded_refresh), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        } else {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(pad)
                    .verticalScroll(rememberScrollState())
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Surface(
                    color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f),
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        text = AppI18n.s(R.string.seat_map_podium),
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(vertical = 8.dp).fillMaxWidth(),
                        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    )
                }
                Text(
                    text = AppI18n.s(R.string.seat_map_tap_hint),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                val seatByPos = remember(seats) { seats.associateBy { it.row to it.col } }
                val maxRow = seats.maxOfOrNull { it.row } ?: 0
                val useHorizontalScroll = cols > 5
                val gridModifier = if (useHorizontalScroll) {
                    Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())
                } else {
                    Modifier.fillMaxWidth()
                }
                Column(
                    modifier = gridModifier,
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    for (r in 0..maxRow) {
                        Row(
                            modifier = if (useHorizontalScroll) Modifier else Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            for (c in 0 until cols) {
                                val slot = seatByPos[r to c]
                                val hasStu = !slot?.studentId.isNullOrBlank() && !slot?.studentName.isNullOrBlank()
                                val tileMod = (if (useHorizontalScroll) Modifier.width(76.dp) else Modifier.weight(1f))
                                    .height(64.dp)
                                    .clickable(enabled = hasStu) {
                                        val sId = slot?.studentId ?: return@clickable
                                        val sName = slot.studentName ?: return@clickable
                                        pickedStudent = sId to sName
                                    }
                                Surface(
                                    color = if (hasStu) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.35f),
                                    shape = RoundedCornerShape(10.dp),
                                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.7f)),
                                    modifier = tileMod,
                                ) {
                                    Column(
                                        modifier = Modifier.fillMaxSize().padding(6.dp),
                                        verticalArrangement = Arrangement.Center,
                                        horizontalAlignment = Alignment.CenterHorizontally,
                                    ) {
                                        Text(
                                            text = slot?.studentName ?: "-",
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = if (hasStu) FontWeight.SemiBold else FontWeight.Normal,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                        Text(
                                            text = "${r + 1}-${c + 1}",
                                            fontSize = 10.sp,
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

    pickedStudent?.let { (sid, sname) ->
        ModalBottomSheet(onDismissRequest = { pickedStudent = null }) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(sname, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                fun quickAward(delta: Int, reason: String) {
                    if (awardingPoints) return
                    val cid = activeClassId ?: return
                    awardingPoints = true
                    pickedStudent = null
                    scope.launch {
                        try {
                            suspendRunCatching {
                                withAutoRefresh { s -> withCancellableIo { api.awardPoints(s, cid, sid, delta, reason) } }
                            }.onSuccess {
                                snackbarHostState.showSnackbar(AppI18n.s(R.string.seat_map_awarded, sname, reason))
                            }.onFailure { err ->
                                if (isOfflineRetryableError(err)) {
                                    val saved = withContext(Dispatchers.IO) {
                                        runCatching {
                                            db.enqueueOutboxBatch(
                                                listOf(
                                                    PersistedOutboxOp(
                                                        operationId = UUID.randomUUID().toString(),
                                                        entityType = "point_record",
                                                        entityId = UUID.randomUUID().toString(),
                                                        operationType = "create",
                                                        payloadJson = JSONObject().apply {
                                                            put("class_id", cid)
                                                            put("student_id", sid)
                                                            put("delta", delta)
                                                            put("reason", reason)
                                                        }.toString(),
                                                        baseVersion = 0,
                                                        status = "pending",
                                                    ),
                                                ),
                                            )
                                            db.listPendingOutbox()
                                        }
                                    }
                                    saved.onSuccess { updated ->
                                        pendingOps = updated
                                        syncState = SyncState.PENDING
                                        OutboxSyncWorker.enqueueImmediate(context)
                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.offline_saved_outbox))
                                    }.onFailure { dbErr ->
                                        snackbarHostState.showSnackbar(
                                            toTeacherErrorMessage(context, dbErr, R.string.sheet_failed_to_record_points),
                                        )
                                    }
                                } else {
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(context, err, R.string.sheet_failed_to_record_points),
                                    )
                                }
                            }
                        } finally {
                            awardingPoints = false
                        }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    Button(enabled = !awardingPoints, onClick = { quickAward(1, AppI18n.s(R.string.seat_map_praise_1)) }, modifier = Modifier.weight(1f)) {
                        Text(AppI18n.s(R.string.seat_map_praise_1), maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                    }
                    Button(enabled = !awardingPoints, onClick = { quickAward(2, AppI18n.s(R.string.seat_map_praise_2)) }, modifier = Modifier.weight(1f)) {
                        Text(AppI18n.s(R.string.seat_map_praise_2), maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(enabled = !awardingPoints, onClick = { quickAward(-1, AppI18n.s(R.string.seat_map_remind_1)) }, modifier = Modifier.weight(1f)) {
                        Text(AppI18n.s(R.string.seat_map_remind_1), color = MaterialTheme.colorScheme.error, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                    }
                    OutlinedButton(
                        onClick = {
                            pickedStudent = null
                            navigateTo(AppRoutes.studentProfile(sid))
                        },
                        modifier = Modifier.weight(1f),
                    ) {
                        Text(AppI18n.s(R.string.seat_map_view_profile), maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                    }
                }
                Spacer(Modifier.height(14.dp))
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.WrongQuestionsDetailScreen() {
    val context = LocalContext.current
    val semantic = TeacherTheme.semantic
    var items by remember { mutableStateOf<List<WrongQuestionSummaryDto>>(emptyList()) }
    var selectedExamId by remember(activeClassId) { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var generating by remember { mutableStateOf(false) }
    val loadSeqRef = remember { AtomicLong(0L) }

    suspend fun reloadWrongQuestions() {
        val seq = loadSeqRef.incrementAndGet()
        val cid = activeClassId
        if (cid == null) {
            loadError = null
            if (seq == loadSeqRef.get()) loading = false
            return
        }
        loading = true
        loadError = null
        try {
            suspendRunCatching {
                withAutoRefresh { s -> withCancellableIo { api.listWrongQuestions(s, cid, selectedExamId) } }
            }.onSuccess {
                if (seq == loadSeqRef.get() && activeClassId == cid) {
                    items = it
                    loadError = null
                }
            }.onFailure { err ->
                if (seq == loadSeqRef.get() && activeClassId == cid) {
                    loadError = toTeacherErrorMessage(context, err, R.string.err_load_list_failed)
                }
            }
        } finally {
            if (seq == loadSeqRef.get()) loading = false
        }
    }

    // Reuse cached examsList if already loaded for the active class.
    LaunchedEffect(activeClassId) {
        val cid = activeClassId ?: return@LaunchedEffect
        if (examsLoadedClassId == cid && examsList.isNotEmpty()) return@LaunchedEffect
        suspendRunCatching {
            withAutoRefresh { s -> withCancellableIo { api.listExams(s, cid) } }
        }.onSuccess {
            if (activeClassId == cid) {
                examsList = it
                examsLoadedClassId = cid
            }
        }
    }

    LaunchedEffect(activeClassId, selectedExamId) { reloadWrongQuestions() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TopAppBar(
                windowInsets = tcStableTopBarWindowInsets(),
                title = {
                    Column {
                        Text(
                            AppI18n.s(R.string.wq_title),
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            activeClassName,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { navigateBack() }) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                    }
                },
                actions = {
                    if (items.isNotEmpty()) {
                        TextButton(
                            enabled = !generating,
                            onClick = {
                                val cid = activeClassId ?: return@TextButton
                                if (generating) return@TextButton
                                generating = true
                                val eid = selectedExamId
                                scope.launch {
                                    try {
                                        suspendRunCatching {
                                            withAutoRefresh { s -> withCancellableIo { api.generateWrongQuestionPractice(s, cid, eid) } }
                                        }.onSuccess { cnt ->
                                            snackbarHostState.showSnackbar(AppI18n.s(R.string.wq_practice_created, cnt))
                                        }.onFailure { err ->
                                            snackbarHostState.showSnackbar(
                                                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                                            )
                                        }
                                    } finally {
                                        generating = false
                                    }
                                }
                            },
                        ) {
                            Icon(Icons.Rounded.AutoFixHigh, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(
                                AppI18n.s(R.string.wq_generate_practice),
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                                softWrap = false,
                            )
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
            )
        },
    ) { pad ->
        Column(modifier = Modifier.fillMaxSize().padding(pad)) {
            if (examsList.isNotEmpty()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState())
                        .padding(horizontal = 14.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterChip(
                        selected = selectedExamId == null,
                        onClick = { selectedExamId = null },
                        label = { Text(AppI18n.s(R.string.wq_all_exams)) },
                    )
                    examsList.forEach { ex ->
                        FilterChip(
                            selected = selectedExamId == ex.id,
                            onClick = { selectedExamId = ex.id },
                            label = { Text(ex.title, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                        )
                    }
                }
            }
            if (loading) {
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(strokeWidth = 2.5.dp)
                }
            } else if (loadError != null && items.isEmpty()) {
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    TcErrorState(
                        message = loadError.orEmpty(),
                        retryLabel = AppI18n.s(R.string.action_retry),
                        onRetry = { scope.launch { reloadWrongQuestions() } },
                    )
                }
            } else if (items.isEmpty()) {
                Box(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 32.dp), contentAlignment = Alignment.Center) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Icon(Icons.Rounded.MenuBook, contentDescription = null, modifier = Modifier.size(44.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(
                            AppI18n.s(R.string.wq_empty),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
            } else {
                LazyColumn(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                items(items) { wq ->
                    Surface(
                        color = MaterialTheme.colorScheme.surface,
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(0.5.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    "Q${wq.questionNo} · ${wq.examTitle}",
                                    fontWeight = FontWeight.SemiBold,
                                    style = MaterialTheme.typography.bodyMedium,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    AppI18n.s(R.string.wq_missed_rate, wq.wrongCount, wq.scoreRate),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (wq.scoreRate < 60) semantic.danger else semantic.warning,
                                    maxLines = 1,
                                    softWrap = false,
                                )
                            }
                            if (wq.standardAnswer.isNotBlank()) {
                                Text(wq.standardAnswer, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                            }
                            if (wq.reason.isNotBlank()) {
                                Text(wq.reason, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
                }
            }
        }
    }
}
