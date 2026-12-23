package com.teachercopilot.app

import android.content.Context
import com.teachercopilot.sync.AttendanceStatus
import com.teachercopilot.sync.RollCallEntry
import com.teachercopilot.sync.SyncState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

internal fun rollCallPeriodDraftKey(
    classId: String,
    sessionDate: String,
    periodLabel: String,
): String = "$classId|$sessionDate|${periodLabel.trim()}"

internal fun deterministicRollCallSessionId(
    workspaceId: String,
    classId: String,
    sessionDate: String,
    periodLabel: String,
): String = UUID.nameUUIDFromBytes(
    "tc-att-$workspaceId-$classId-$sessionDate-${periodLabel.trim()}".toByteArray(Charsets.UTF_8),
).toString()

internal fun deterministicRollCallRecordEntityId(
    sessionId: String,
    studentId: String,
): String = UUID.nameUUIDFromBytes(
    "tc-att-rec-$sessionId-$studentId".toByteArray(Charsets.UTF_8),
).toString()

internal fun findMatchingAttendanceSession(
    sessions: List<AttendanceSessionSummaryDto>,
    sessionDate: String,
    periodLabel: String,
): AttendanceSessionSummaryDto? {
    val targetDate = sessionDate.trim().take(10)
    val targetPeriod = periodLabel.trim()
    return sessions.firstOrNull {
        it.sessionDate.trim().take(10) == targetDate &&
            it.periodLabel.trim() == targetPeriod
    }
}

internal fun buildRollCallRecordFields(
    sessionId: String,
    classId: String,
    entry: RollCallEntry,
    approvedLeaveStudentIds: Set<String>,
): Map<String, Any> = buildMap {
    put("session_id", sessionId)
    put("class_id", classId)
    put("student_id", entry.studentId)
    put("status", entry.status.wireValue)
    val remark = entry.remark
    if (!remark.isNullOrBlank()) {
        put("remark", remark)
    }
    if (shouldOverrideApprovedLeave(entry.status, entry.studentId, approvedLeaveStudentIds)) {
        put("override_leave", true)
    }
}

internal fun buildRollCallOutboxOps(
    sessionId: String,
    classId: String,
    sessionDate: String,
    periodLabel: String,
    entries: List<RollCallEntry>,
    approvedLeaveStudentIds: Set<String>,
    sessionBaseVersion: Int = 0,
    recordBaseVersions: Map<String, Int> = emptyMap(),
    recordIds: Map<String, String> = emptyMap(),
    includeRecords: Boolean = true,
): List<PersistedOutboxOp> {
    val sessionFields = linkedMapOf<String, Any>(
        "class_id" to classId,
        "session_date" to sessionDate,
        "period_label" to periodLabel,
    )
    val ops = mutableListOf(
        PersistedOutboxOp(
            operationId = UUID.randomUUID().toString(),
            entityType = "attendance_session",
            entityId = sessionId,
            operationType = "submit",
            payloadJson = encodeFlatJsonObject(sessionFields),
            baseVersion = sessionBaseVersion,
            status = "pending",
        ),
    )
    if (includeRecords) {
        entries.forEach { e ->
            val fields = buildRollCallRecordFields(sessionId, classId, e, approvedLeaveStudentIds)
            val entityId = recordIds[e.studentId]?.takeIf { it.isNotBlank() }
                ?: deterministicRollCallRecordEntityId(sessionId, e.studentId)
            ops.add(
                PersistedOutboxOp(
                    operationId = UUID.randomUUID().toString(),
                    entityType = "attendance_record",
                    entityId = entityId,
                    operationType = "update",
                    payloadJson = encodeFlatJsonObject(fields),
                    baseVersion = recordBaseVersions[e.studentId] ?: 0,
                    status = "pending",
                ),
            )
        }
    }
    return ops
}

internal fun todayRollCallIsoDate(): String =
    SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

internal fun effectiveRollCallPeriodLabel(rawPeriodLabel: String): String =
    rawPeriodLabel.ifBlank { AppI18n.s(R.string.main_mobile_quick_roll_call) }

internal suspend fun TeacherAppState.hydrateRollCallForPeriod(
    classId: String,
    periodLabel: String,
    today: String = todayRollCallIsoDate(),
) {
    if (classId.isBlank()) return
    val effectivePeriod = effectiveRollCallPeriodLabel(periodLabel)
    val draftKey = rollCallPeriodDraftKey(classId, today, effectivePeriod)
    val seq = rollCallHydrationSeqRef.incrementAndGet()
    try {
        val sessions = withAutoRefresh { s -> withCancellableIo { api.listAttendanceSessions(s, classId) } }
        if (seq != rollCallHydrationSeqRef.get() || activeClassId != classId) return
        val matched = findMatchingAttendanceSession(sessions, today, effectivePeriod)
        if (matched == null) {
            rollCallHydratedSessions.remove(draftKey)
            rollCallHydratedRecordVersions.remove(draftKey)
            rollCallHydratedRecordIds.remove(draftKey)
            rollCallRemarks.remove(draftKey)
            rollCallHydrationRevision += 1
            return
        }
        rollCallHydratedSessions[draftKey] = matched
        val records = withAutoRefresh { s -> withCancellableIo { api.listAttendanceSessionRecords(s, matched.id) } }
        if (seq != rollCallHydrationSeqRef.get() || activeClassId != classId) return
        val dirtySet = rollCallDirtyStudents[draftKey].orEmpty()
        val draftMap = rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }
        val remarkMap = rollCallRemarks.getOrPut(draftKey) { mutableMapOf() }
        val versionMap = rollCallHydratedRecordVersions.getOrPut(draftKey) { mutableMapOf() }
        val recordIdMap = rollCallHydratedRecordIds.getOrPut(draftKey) { mutableMapOf() }
        remarkMap.clear()
        versionMap.clear()
        recordIdMap.clear()
        records.forEach { rec ->
            versionMap[rec.studentId] = rec.version
            if (rec.id.isNotBlank()) {
                recordIdMap[rec.studentId] = rec.id
            }
            if (rec.studentId !in dirtySet) {
                draftMap[rec.studentId] = AttendanceStatus.fromWire(rec.status)
            }
            if (rec.remark.isNotBlank()) {
                remarkMap[rec.studentId] = rec.remark
            }
        }
        rollCallHydrationRevision += 1
    } catch (ce: CancellationException) {
        throw ce
    } catch (_: Exception) {
        // Offline or transient error: keep existing local drafts untouched
    }
}

internal suspend fun TeacherAppState.submitRollCallSmart(
    context: Context,
    entries: List<RollCallEntry>,
    approvedLeaveStudentIds: Set<String>,
) {
    if (isSubmittingRollCall) return
    val cid = activeClassId ?: classes.firstOrNull()?.id ?: return
    val validStudentIds = students.filter { it.classId == cid && it.status == "active" }.map { it.id }.toSet()
    val filtered = if (validStudentIds.isNotEmpty()) entries.filter { it.studentId in validStudentIds } else entries
    if (filtered.isEmpty()) return

    isSubmittingRollCall = true
    val today = todayRollCallIsoDate()
    val effectivePeriod = effectiveRollCallPeriodLabel(rollCallPeriodLabel)
    val draftKey = rollCallPeriodDraftKey(cid, today, effectivePeriod)
    val wsId = currentSession?.workspaceId.orEmpty()
    try {
        var existingSession = rollCallHydratedSessions[draftKey]
        if (existingSession == null) {
            existingSession = suspendRunCatching {
                val sessions = withAutoRefresh { s -> withCancellableIo { api.listAttendanceSessions(s, cid) } }
                findMatchingAttendanceSession(sessions, today, effectivePeriod)
            }.getOrNull()
            if (existingSession != null) {
                rollCallHydratedSessions[draftKey] = existingSession
            }
        }

        var putSucceeded = false
        if (existingSession != null) {
            if (existingSession.status.equals("locked", ignoreCase = true)) {
                snackbarHostState.showSnackbar(AppI18n.s(R.string.rollcall_session_locked))
                return
            }
            val remarkMap = rollCallRemarks[draftKey].orEmpty()
            val upsertInputs = filtered.map { e ->
                AttendanceRecordUpsertInput(
                    studentId = e.studentId,
                    status = e.status.wireValue,
                    remark = e.remark ?: remarkMap[e.studentId],
                )
            }
            val onlineResult = suspendRunCatching {
                withAutoRefresh { s ->
                    withCancellableIo {
                        if (!putSucceeded) {
                            api.upsertAttendanceRecords(s, existingSession.id, upsertInputs)
                            putSucceeded = true
                        }
                        api.submitAttendanceSession(s, existingSession.id)
                    }
                }
            }
            if (putSucceeded) {
                val versionMap = rollCallHydratedRecordVersions.getOrPut(draftKey) { mutableMapOf() }
                filtered.forEach { e ->
                    versionMap[e.studentId] = (versionMap[e.studentId] ?: 0) + 1
                }
            }
            if (onlineResult.isSuccess) {
                val updatedSession = onlineResult.getOrNull()
                rollCallHydratedSessions[draftKey] = updatedSession ?: existingSession.copy(
                    status = "submitted",
                    version = existingSession.version + 1,
                )
                val draftMap = rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }
                filtered.forEach { e -> draftMap[e.studentId] = e.status }
                rollCallDirtyStudents.remove(draftKey)
                rollCallHydrationRevision += 1
                snackbarHostState.showSnackbar(AppI18n.s(R.string.main_attendance_submitted_synced))
                return
            }
            val err = onlineResult.exceptionOrNull()
            if (err is HttpStatusException && err.statusCode == 409) {
                snackbarHostState.showSnackbar(
                    toTeacherErrorMessage(context, err, R.string.rollcall_session_locked),
                )
                return
            }
            if (err != null && !isOfflineRetryableError(err)) {
                snackbarHostState.showSnackbar(
                    toTeacherErrorMessage(context, err, R.string.err_generic_retry),
                )
                return
            }
            // Offline / network failure on existing session -> fall back to offline outbox reusing existingSession.id
        }

        val sessionId = existingSession?.id
            ?: deterministicRollCallSessionId(wsId, cid, today, effectivePeriod)
        val remarkMap = rollCallRemarks[draftKey].orEmpty()
        val entriesWithRemarks = filtered.map { e ->
            if (e.remark != null) e else e.copy(remark = remarkMap[e.studentId])
        }
        val sessionBaseVersion = existingSession?.version ?: 0
        val recordBaseVersions = if (existingSession != null) {
            rollCallHydratedRecordVersions[draftKey].orEmpty().toMap()
        } else {
            emptyMap()
        }
        val recordIds = if (existingSession != null) {
            rollCallHydratedRecordIds[draftKey].orEmpty().toMap()
        } else {
            emptyMap()
        }
        val ops = buildRollCallOutboxOps(
            sessionId = sessionId,
            classId = cid,
            sessionDate = today,
            periodLabel = effectivePeriod,
            entries = entriesWithRemarks,
            approvedLeaveStudentIds = approvedLeaveStudentIds,
            sessionBaseVersion = sessionBaseVersion,
            recordBaseVersions = recordBaseVersions,
            recordIds = recordIds,
            includeRecords = !putSucceeded,
        )
        val updatedPending = withContext(Dispatchers.IO) {
            runCatching {
                db.replacePendingRollCallOutbox(sessionId, ops)
                db.listPendingOutbox()
            }
        }.getOrElse { err ->
            snackbarHostState.showSnackbar(
                toTeacherErrorMessage(context, err, R.string.err_generic_retry),
            )
            return
        }
        pendingOps = updatedPending
        syncState = SyncState.PENDING
        runSyncNow()
        if (pendingOps.isNotEmpty()) {
            OutboxSyncWorker.enqueueImmediate(context)
        }
        val draftMap = rollCallDrafts.getOrPut(draftKey) { mutableMapOf() }
        filtered.forEach { e -> draftMap[e.studentId] = e.status }
        rollCallDirtyStudents.remove(draftKey)
        if (syncState == SyncState.SYNCED) {
            val syncedSessionVersion = (existingSession?.version ?: 0) + 1
            rollCallHydratedSessions[draftKey] = AttendanceSessionSummaryDto(
                id = sessionId,
                classId = cid,
                sessionDate = today,
                periodLabel = effectivePeriod,
                status = "submitted",
                version = syncedSessionVersion,
            )
            if (!putSucceeded) {
                val versionMap = rollCallHydratedRecordVersions.getOrPut(draftKey) { mutableMapOf() }
                val idMap = rollCallHydratedRecordIds.getOrPut(draftKey) { mutableMapOf() }
                filtered.forEach { e ->
                    versionMap[e.studentId] = (versionMap[e.studentId] ?: 0) + 1
                    if (idMap[e.studentId].isNullOrBlank()) {
                        idMap[e.studentId] = deterministicRollCallRecordEntityId(sessionId, e.studentId)
                    }
                }
            }
        }
        val msg = when (syncState) {
            SyncState.SYNCED -> AppI18n.s(R.string.main_attendance_submitted_synced)
            SyncState.CONFLICT -> AppI18n.s(R.string.sync_conflict_detected)
            SyncState.FAILED -> AppI18n.s(R.string.sync_failed_toast)
            else -> AppI18n.s(R.string.main_saved_offline_will_sync)
        }
        snackbarHostState.showSnackbar(msg)
    } finally {
        isSubmittingRollCall = false
    }
}
