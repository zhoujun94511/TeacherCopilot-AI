package com.teachercopilot.app

import org.json.JSONObject
import java.io.IOException
import java.util.Locale
import kotlin.math.abs

internal fun localizedConflictType(type: String): String = when (type.uppercase(Locale.US)) {
    "SESSION_LOCKED" -> AppI18n.s(R.string.feature_session_locked)
    "ENTITY_DELETED" -> AppI18n.s(R.string.feature_entity_deleted)
    "VERSION_CONFLICT" -> AppI18n.s(R.string.feature_version_conflict)
    else -> type
}

internal fun localizedEntityType(type: String): String = when (type.lowercase(Locale.US)) {
    "attendance_session" -> AppI18n.s(R.string.feature_attendance_session)
    "attendance_record" -> AppI18n.s(R.string.feature_attendance_record)
    "student" -> AppI18n.s(R.string.net_student)
    "leave_request" -> AppI18n.s(R.string.feature_leave_request)
    "point_record" -> AppI18n.s(R.string.feature_points_entry)
    "homework" -> AppI18n.s(R.string.feature_homework)
    "ai_task" -> AppI18n.s(R.string.feature_ai_grading_task)
    "recitation_record" -> AppI18n.s(R.string.feature_recitation_record)
    else -> type
}

internal fun localizedOperationType(op: String): String = when (op.lowercase(Locale.US)) {
    "create" -> AppI18n.s(R.string.sync_op_create)
    "update", "upsert" -> AppI18n.s(R.string.sync_op_update)
    "submit" -> AppI18n.s(R.string.sync_op_submit)
    "delete" -> AppI18n.s(R.string.sync_op_delete)
    else -> op
}

internal fun localizedLeaveType(type: String): String = when (type.lowercase(Locale.US)) {
    "sick" -> AppI18n.s(R.string.leave_type_sick)
    "personal" -> AppI18n.s(R.string.leave_type_personal)
    "official" -> AppI18n.s(R.string.leave_type_official)
    else -> AppI18n.s(R.string.leave_type_other)
}

internal fun localizedStatusValue(raw: String): String = when (raw.lowercase(Locale.US)) {
    "present" -> AppI18n.s(R.string.rollcall_present)
    "late" -> AppI18n.s(R.string.rollcall_late)
    "absent" -> AppI18n.s(R.string.rollcall_absent)
    "leave" -> AppI18n.s(R.string.rollcall_leave)
    "early_leave" -> AppI18n.s(R.string.rollcall_early_leave)
    "passed" -> AppI18n.s(R.string.recitation_passed)
    "needs_retry" -> AppI18n.s(R.string.recitation_retry)
    "pending" -> AppI18n.s(R.string.sheet_pending_2)
    "approved" -> AppI18n.s(R.string.sheet_approved_2)
    "rejected" -> AppI18n.s(R.string.sheet_rejected)
    "returned" -> AppI18n.s(R.string.sheet_returned)
    else -> raw
}

internal fun formatConflictPayload(obj: JSONObject?): String {
    if (obj == null || obj.length() == 0) return AppI18n.s(R.string.sync_payload_empty)
    val parts = mutableListOf<String>()
    val status = obj.safeStr("status")
    if (status.isNotBlank()) parts.add("${AppI18n.s(R.string.sync_payload_status)}: ${localizedStatusValue(status)}")
    if (obj.has("delta") && !obj.isNull("delta")) {
        val d = obj.optInt("delta")
        parts.add("${AppI18n.s(R.string.sync_payload_delta)}: ${if (d > 0) "+$d" else "$d"}")
    }
    val reason = obj.safeStr("reason").ifBlank { obj.safeStr("remark") }
    if (reason.isNotBlank()) parts.add("${AppI18n.s(R.string.sync_payload_reason)}: $reason")
    val sessionDate = obj.safeStr("session_date")
    if (sessionDate.isNotBlank()) parts.add("${AppI18n.s(R.string.sync_payload_date)}: $sessionDate")
    val period = obj.safeStr("period_label")
    if (period.isNotBlank()) parts.add("${AppI18n.s(R.string.sync_payload_period)}: $period")
    if (parts.isNotEmpty()) return parts.joinToString(" · ")
    val fallback = mutableListOf<String>()
    val keys = obj.keys()
    while (keys.hasNext() && fallback.size < 3) {
        val k = keys.next()
        if (k.endsWith("_id") || k == "id") continue
        val v = obj.safeStr(k)
        if (v.isNotBlank()) fallback.add("$k: $v")
    }
    return fallback.joinToString(" · ").ifBlank { AppI18n.s(R.string.sync_payload_empty) }
}

internal fun formatScore(value: Double): String {
    return if (abs(value - value.toInt()) < 1e-6) {
        value.toInt().toString()
    } else {
        String.format(Locale.US, "%.1f", value)
    }
}

/**
 * Only transient network errors (IOException) and 5xx server failures should fall back to the
 * offline Outbox. Client errors (4xx: validation, 403 permission, 404 not found, 409 conflict)
 * must fail fast with a visible error message.
 */
internal fun isOfflineRetryableError(err: Throwable): Boolean = when (err) {
    is HttpStatusException -> err.statusCode >= 500
    is IOException -> true
    else -> err.cause?.let { isOfflineRetryableError(it) } ?: false
}
