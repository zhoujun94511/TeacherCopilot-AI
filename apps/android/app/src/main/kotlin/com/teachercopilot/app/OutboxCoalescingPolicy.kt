package com.teachercopilot.app

import org.json.JSONObject
import java.util.Locale

internal object OutboxBackoffPolicy {
    const val MAX_RETRIES: Int = 5
    const val ELIGIBLE_FOR_SYNC_WHERE: String = "status = 'pending' AND retry_count < ? AND next_retry_at <= ?"
    const val PENDING_UI_WHERE: String = "status IN ('pending','failed')"
    private val BACKOFF_DELAYS_MS = longArrayOf(5_000L, 15_000L, 45_000L, 120_000L, 300_000L)

    /** Returns Triple(nextRetryCount, nextRetryAtMs, nextStatus). */
    fun computeNextRetry(currentRetryCount: Int, nowMs: Long): Triple<Int, Long, String> {
        val nextCount = (currentRetryCount + 1).coerceAtLeast(1)
        val delayMs = BACKOFF_DELAYS_MS.getOrElse(nextCount - 1) { BACKOFF_DELAYS_MS.last() }
        val nextStatus = if (nextCount >= MAX_RETRIES) "failed" else "pending"
        return Triple(nextCount, nowMs + delayMs, nextStatus)
    }

    fun isEligibleForSync(op: PersistedOutboxOp, nowMs: Long): Boolean =
        op.status == "pending" &&
            op.retryCount < MAX_RETRIES &&
            op.nextRetryAt <= nowMs

    fun isPendingForUi(op: PersistedOutboxOp): Boolean =
        op.status == "pending" || op.status == "failed"

    fun isExhaustedFailed(op: PersistedOutboxOp): Boolean =
        op.status == "failed" || (op.status == "pending" && op.retryCount >= MAX_RETRIES)

    fun hasExhaustedFailed(ops: List<PersistedOutboxOp>): Boolean =
        ops.any { isExhaustedFailed(it) }

    fun filterPendingForUi(ops: List<PersistedOutboxOp>): List<PersistedOutboxOp> =
        ops.filter { isPendingForUi(it) }

    fun filterEligibleForSync(ops: List<PersistedOutboxOp>, nowMs: Long): List<PersistedOutboxOp> =
        ops.filter { isEligibleForSync(it, nowMs) }

    fun nextDeferredRetryDelayMs(ops: List<PersistedOutboxOp>, nowMs: Long): Long? {
        val nextAt = ops
            .asSequence()
            .filter { it.status == "pending" && it.retryCount < MAX_RETRIES && it.nextRetryAt > nowMs }
            .minOfOrNull { it.nextRetryAt }
            ?: return null
        return (nextAt - nowMs).coerceAtLeast(1_000L)
    }
}

internal data class RecitationOutboxCoalescePlan(
    val deleteOperationIds: List<String>,
    val coalescedOp: PersistedOutboxOp,
)

internal data class OpenConflictKeepKeys(
    val entityIds: Set<String> = emptySet(),
    val operationIds: Set<String> = emptySet(),
    val compositeKeys: Set<String> = emptySet(),
)

internal fun escapeJsonString(value: String): String = buildString(value.length + 4) {
    for (ch in value) {
        when (ch) {
            '\\' -> append("\\\\")
            '"' -> append("\\\"")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\t' -> append("\\t")
            else -> if (ch.code < 0x20) append(String.format(Locale.US, "\\u%04x", ch.code)) else append(ch)
        }
    }
}

internal fun encodeFlatJsonObject(fields: Map<String, Any>): String = buildString {
    append('{')
    var first = true
    fields.forEach { (k, v) ->
        if (!first) append(',')
        first = false
        append('"').append(escapeJsonString(k)).append("\":")
        when (v) {
            is Boolean, is Number -> append(v.toString())
            else -> append('"').append(escapeJsonString(v.toString())).append('"')
        }
    }
    append('}')
}

internal fun extractJsonStringField(json: String, key: String): String? {
    if (json.isBlank() || key.isBlank()) return null
    val parsed = runCatching {
        val obj = JSONObject(json)
        if (obj.has(key) && !obj.isNull(key)) {
            obj.optString(key, "").takeIf { it.isNotBlank() && it != "null" }
        } else {
            null
        }
    }
    if (parsed.isSuccess) return parsed.getOrNull()
    val escapedKey = Regex.escape(key)
    val match = Regex("\"$escapedKey\"\\s*:\\s*\"((?:\\\\.|[^\"\\\\])*)\"").find(json) ?: return null
    return match.groupValues[1]
        .replace("\\\"", "\"")
        .replace("\\\\", "\\")
        .takeIf { it.isNotBlank() && it != "null" }
}

/**
 * Coalesces repeated offline recitation updates/remarks for the same (workspaceId, taskId, studentId)
 * into a single pending outbox op while preserving the earliest pending baseVersion so reconnecting
 * never causes self-inflicted VERSION_CONFLICT.
 */
internal fun coalescePendingRecitationOutbox(
    existingRows: List<PersistedOutboxOp>,
    workspaceId: String,
    taskId: String,
    studentId: String,
    newOp: PersistedOutboxOp,
): RecitationOutboxCoalescePlan {
    val normWs = workspaceId.trim()
    val normTask = taskId.trim()
    val normStudent = studentId.trim()
    val matching = existingRows.filter { row ->
        if (row.entityType != "recitation_record") return@filter false
        if (row.status != "pending" && row.status != "failed") return@filter false
        val rowTask = extractJsonStringField(row.payloadJson, "task_id")
            ?: row.entityId.takeIf { it.isNotBlank() }
        val rowStudent = extractJsonStringField(row.payloadJson, "student_id")
        if (rowTask != normTask || rowStudent != normStudent) return@filter false
        val rowWs = extractJsonStringField(row.payloadJson, "workspace_id").orEmpty().trim()
        rowWs.isEmpty() || normWs.isEmpty() || rowWs == normWs
    }
    if (matching.isEmpty()) {
        return RecitationOutboxCoalescePlan(deleteOperationIds = emptyList(), coalescedOp = newOp)
    }
    val preservedBaseVersion = matching.first().baseVersion
    return RecitationOutboxCoalescePlan(
        deleteOperationIds = matching.map { it.operationId },
        coalescedOp = newOp.copy(baseVersion = preservedBaseVersion),
    )
}

internal fun compositeConflictKey(entityType: String, parentId: String, studentId: String): String? {
    val et = entityType.trim()
    val pid = parentId.trim()
    val sid = studentId.trim()
    if (et.isEmpty() || pid.isEmpty() || sid.isEmpty()) return null
    return "$et|$pid|$sid"
}

internal fun outboxRowCompositeConflictInfo(row: PersistedOutboxOp): Pair<String, String>? {
    val studentId = extractJsonStringField(row.payloadJson, "student_id") ?: return null
    val parentId = when (row.entityType) {
        "attendance_record" -> extractJsonStringField(row.payloadJson, "session_id")
        "recitation_record" -> extractJsonStringField(row.payloadJson, "task_id")
            ?: row.entityId.takeIf { it.isNotBlank() }
        else -> null
    } ?: return null
    val key = compositeConflictKey(row.entityType, parentId, studentId) ?: return null
    return parentId to key
}

internal fun extractOpenConflictKeepKeys(conflicts: List<SyncConflictDto>): OpenConflictKeepKeys {
    val entityIds = mutableSetOf<String>()
    val operationIds = mutableSetOf<String>()
    val compositeKeys = mutableSetOf<String>()
    conflicts.forEach { c ->
        c.entityId.trim().takeIf { it.isNotEmpty() }?.let { entityIds.add(it) }
        c.operationId.trim().takeIf { it.isNotEmpty() }?.let { operationIds.add(it) }
        when (c.entityType) {
            "attendance_record" -> compositeConflictKey(c.entityType, c.sessionId, c.studentId)?.let { compositeKeys.add(it) }
            "recitation_record" -> compositeConflictKey(c.entityType, c.taskId, c.studentId)?.let { compositeKeys.add(it) }
        }
    }
    return OpenConflictKeepKeys(
        entityIds = entityIds,
        operationIds = operationIds,
        compositeKeys = compositeKeys,
    )
}

internal fun selectConflictOutboxOperationIdsToPurge(
    rows: List<PersistedOutboxOp>,
    keepingEntityIds: Set<String>?,
    keepingOperationIds: Set<String> = emptySet(),
    keepingCompositeKeys: Set<String> = emptySet(),
): List<String> {
    val keptEntities = keepingEntityIds?.map { it.trim() }?.filter { it.isNotEmpty() }?.toSet().orEmpty()
    val keptOps = keepingOperationIds.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
    val keptComposites = keepingCompositeKeys.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
    val compositeTypesPresent = keptComposites.mapTo(mutableSetOf()) { it.substringBefore('|') }
    return rows.filter { row ->
        if (row.status != "conflict") return@filter false
        if (row.operationId in keptOps) return@filter false
        val compositeInfo = outboxRowCompositeConflictInfo(row)
        if (compositeInfo != null && compositeInfo.second in keptComposites) return@filter false
        val isSharedParentEntityId = compositeInfo != null &&
            row.entityId == compositeInfo.first &&
            row.entityType in compositeTypesPresent
        val entityMatches = row.entityId in keptEntities && !isSharedParentEntityId
        !entityMatches
    }.map { it.operationId }
}

internal fun resolveSyncRejectedMessage(
    nestedErrorMessage: String?,
    nestedErrorCode: String?,
    flatErrorMessage: String?,
    flatMessage: String?,
    flatErrorCode: String?,
): String =
    nestedErrorMessage?.trim()?.takeIf { it.isNotEmpty() }
        ?: nestedErrorCode?.trim()?.takeIf { it.isNotEmpty() }
        ?: flatErrorMessage?.trim()?.takeIf { it.isNotEmpty() }
        ?: flatMessage?.trim()?.takeIf { it.isNotEmpty() }
        ?: flatErrorCode?.trim()?.takeIf { it.isNotEmpty() }
        ?: ""

internal fun parseSyncRejectedMessage(r: JSONObject): String {
    val errObj = r.optJSONObject("error")
    return resolveSyncRejectedMessage(
        nestedErrorMessage = errObj?.safeStr("message"),
        nestedErrorCode = errObj?.safeStr("code"),
        flatErrorMessage = r.safeStr("error_message"),
        flatMessage = r.safeStr("message"),
        flatErrorCode = r.safeStr("error_code"),
    )
}
