package com.teachercopilot.app

import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

data class WorkspaceOption(
    val id: String,
    val name: String,
    val role: String = "teacher",
)

data class SyncChangeItem(
    val cursor: Long,
    val entityType: String,
    val entityId: String,
    val changeType: String,
    val entityVersion: Int,
    val payloadJson: String,
    val updatedAtMs: Long,
)

data class PullSyncResult(
    val nextCursor: Long,
    val changes: List<SyncChangeItem>,
)

data class AttendanceSummaryDto(
    val present: Int = 0,
    val absent: Int = 0,
    val late: Int = 0,
    val leave: Int = 0,
    val earlyLeave: Int = 0,
)

data class StudentPointRecordDto(
    val id: String,
    val delta: Int,
    val reason: String,
    val isVoided: Boolean,
    val createdAt: String,
)

data class StudentCommunicationDto(
    val id: String,
    val channel: String,
    val content: String,
    val outcome: String,
    val communicatedAt: String,
)

data class PointRuleDto(
    val id: String?,
    val classId: String?,
    val name: String,
    val category: String,
    val defaultDelta: Int,
)

data class PointRecordDto(
    val id: String,
    val studentId: String,
    val studentName: String,
    val delta: Int,
    val reason: String,
    val isVoided: Boolean,
    val voidReason: String,
    val recordedAt: String,
)

data class PointLeaderboardItemDto(
    val studentId: String,
    val studentName: String,
    val studentNo: String,
    val totalPoints: Int,
)

data class EvaluationDimensionDto(
    val id: String,
    val name: String,
    val weight: Double,
)

data class EvaluationRecordDto(
    val id: String,
    val studentId: String,
    val studentName: String,
    val studentNo: String,
    val termLabel: String,
    val dimensionScores: Map<String, Double>,
    val totalScore: Double,
    val finalGrade: String,
    val teacherComment: String,
    val status: String,
)

/** Stable per-install Android device identifier persisted in SharedPreferences (X-P2-3). */
internal object DeviceIdentifierStore {
    private const val KEY_DEVICE_IDENTIFIER = "tc_stable_device_identifier"

    fun getOrCreate(prefs: SharedPreferences): String {
        val existing = prefs.getString(KEY_DEVICE_IDENTIFIER, null)?.trim()
        if (!existing.isNullOrBlank()) return existing
        val generated = "android-${UUID.randomUUID()}"
        prefs.edit().putString(KEY_DEVICE_IDENTIFIER, generated).apply()
        return generated
    }
}

internal fun parseWorkspacesArray(arr: JSONArray?): List<WorkspaceOption> {
    if (arr == null) return emptyList()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val id = o.safeStr("id")
            if (id.isNotBlank()) {
                add(
                    WorkspaceOption(
                        id = id,
                        name = o.safeStr("name", "").ifBlank { AppI18n.s(R.string.workspace_default_name) },
                        role = o.safeStr("role", "teacher"),
                    ),
                )
            }
        }
    }
}

internal fun parseStudentProfileExtended(data: JSONObject, fallbackStudentId: String): StudentProfileDto {
    val stu = data.optJSONObject("student") ?: JSONObject()
    val gArr = data.optJSONArray("guardians") ?: JSONArray()
    val guardians = buildList {
        for (i in 0 until gArr.length()) {
            val g = gArr.getJSONObject(i)
            add(
                GuardianContact(
                    id = g.safeStr("id"),
                    name = g.safeStr("name"),
                    relation = g.safeStr("relation"),
                    phone = g.safeStr("phone"),
                    wechat = g.safeStr("wechat"),
                    isPrimary = g.optBoolean("is_primary", false),
                ),
            )
        }
    }
    val tArr = data.optJSONArray("score_trends") ?: JSONArray()
    val trends = buildList {
        for (i in 0 until tArr.length()) {
            val t = tArr.getJSONObject(i)
            add(
                ScoreTrendPoint(
                    examTitle = t.safeStr("exam_title"),
                    score = if (t.isNull("score")) null else t.optDouble("score"),
                    fullScore = t.optDouble("full_score", 100.0),
                ),
            )
        }
    }
    val attObj = data.optJSONObject("attendance_summary") ?: JSONObject()
    val attendanceSummary = AttendanceSummaryDto(
        present = attObj.optInt("present", 0),
        absent = attObj.optInt("absent", 0),
        late = attObj.optInt("late", 0),
        leave = attObj.optInt("leave", 0),
        earlyLeave = attObj.optInt("early_leave", 0),
    )
    val lArr = data.optJSONArray("leaves") ?: JSONArray()
    val leaves = buildList {
        for (i in 0 until lArr.length()) {
            val lv = lArr.getJSONObject(i)
            add(
                LeaveSummary(
                    id = lv.safeStr("id"),
                    studentName = stu.safeStr("name", ""),
                    leaveType = lv.safeStr("leave_type", "sick"),
                    reason = lv.safeStr("reason", ""),
                    status = lv.safeStr("status", "pending"),
                    studentId = stu.safeStr("id", fallbackStudentId),
                    startAt = lv.safeStr("start_at", ""),
                    endAt = lv.safeStr("end_at", ""),
                ),
            )
        }
    }
    val pArr = data.optJSONArray("point_records") ?: JSONArray()
    val pointRecords = buildList {
        for (i in 0 until pArr.length()) {
            val p = pArr.getJSONObject(i)
            add(
                StudentPointRecordDto(
                    id = p.safeStr("id"),
                    delta = p.optInt("delta", 0),
                    reason = p.safeStr("reason", ""),
                    isVoided = p.optBoolean("is_voided", false),
                    createdAt = p.safeStr("created_at", ""),
                ),
            )
        }
    }
    val cArr = data.optJSONArray("communications") ?: JSONArray()
    val communications = buildList {
        for (i in 0 until cArr.length()) {
            val c = cArr.getJSONObject(i)
            add(
                StudentCommunicationDto(
                    id = c.safeStr("id"),
                    channel = c.safeStr("channel", ""),
                    content = c.safeStr("content", "").ifBlank { c.safeStr("summary", "") },
                    outcome = c.safeStr("outcome", "").ifBlank { c.safeStr("result", "") },
                    communicatedAt = c.safeStr("communicated_at", ""),
                ),
            )
        }
    }
    return StudentProfileDto(
        studentId = stu.safeStr("id", fallbackStudentId),
        name = stu.safeStr("name", ""),
        studentNo = stu.safeStr("student_no", ""),
        pointsTotal = data.optInt("points_total", 0),
        guardians = guardians,
        scoreTrends = trends,
        attendanceSummary = attendanceSummary,
        leaves = leaves,
        pointRecords = pointRecords,
        communications = communications,
    )
}

fun LiveBackendClient.pullSyncChangesPaged(session: AuthSession, initialCursor: Long): PullSyncResult {
    var cursor = initialCursor
    val allChanges = mutableListOf<SyncChangeItem>()
    val nowMs = System.currentTimeMillis()
    for (page in 0 until 20) {
        val resp = requestJson(
            method = "GET",
            urlStr = "${session.serverUrl.trimEnd('/')}/sync/pull?cursor=$cursor&limit=100",
            token = session.accessToken,
            workspaceId = session.workspaceId,
            jsonBody = null,
            extraHeaders = mapOf("X-Sync-Protocol-Version" to "1.0"),
        )
        val data = resp.optJSONObject("data") ?: break
        val arr = data.optJSONArray("changes") ?: JSONArray()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val entityType = o.safeStr("entity_type")
            val entityId = o.safeStr("entity_id")
            if (entityType.isBlank() || entityId.isBlank()) continue
            val payloadStr = o.optJSONObject("payload")?.toString() ?: "{}"
            allChanges.add(
                SyncChangeItem(
                    cursor = o.optLong("cursor", cursor),
                    entityType = entityType,
                    entityId = entityId,
                    changeType = o.safeStr("change_type", "upsert"),
                    entityVersion = o.optInt("entity_version", 1),
                    payloadJson = payloadStr,
                    updatedAtMs = nowMs + page * 1000L + i,
                ),
            )
        }
        val nextCursor = data.optLong("next_cursor", cursor)
        val hasMore = data.optBoolean("has_more", false)
        val advanced = nextCursor > cursor
        if (nextCursor >= cursor) cursor = nextCursor
        if (!hasMore || !advanced) break
    }
    return PullSyncResult(nextCursor = cursor, changes = allChanges)
}

fun LiveBackendClient.fetchWorkspaces(session: AuthSession): List<WorkspaceOption> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/workspaces", session.accessToken, null, null)
    return parseWorkspacesArray(resp.optJSONObject("data")?.optJSONArray("items"))
}

fun LiveBackendClient.createLeave(
    session: AuthSession,
    classId: String,
    studentId: String,
    leaveType: String,
    startAtIso: String,
    endAtIso: String,
    reason: String,
) {
    val body = JSONObject().apply {
        put("student_id", studentId)
        put("leave_type", leaveType)
        put("start_at", startAtIso)
        put("end_at", endAtIso)
        put("reason", reason.trim())
    }
    requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/classes/$classId/leaves",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
}

fun LiveBackendClient.fetchPointRules(session: AuthSession, classId: String? = null): List<PointRuleDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/point-rules", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val ruleClassId = o.safeStr("class_id").takeIf { it.isNotBlank() }
            if (classId != null && ruleClassId != null && ruleClassId != classId) continue
            add(
                PointRuleDto(
                    id = o.safeStr("id").takeIf { it.isNotBlank() },
                    classId = ruleClassId,
                    name = o.safeStr("name"),
                    category = o.safeStr("category", "general"),
                    defaultDelta = o.optInt("default_delta", 1),
                ),
            )
        }
    }
}

fun LiveBackendClient.fetchPointRecords(session: AuthSession, classId: String): List<PointRecordDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/points", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        PointRecordDto(
            id = o.safeStr("id"),
            studentId = o.safeStr("student_id"),
            studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
            delta = o.optInt("delta", 0),
            reason = o.safeStr("reason", ""),
            isVoided = o.optBoolean("is_voided", false),
            voidReason = o.safeStr("void_reason", ""),
            recordedAt = o.safeStr("recorded_at", ""),
        )
    }
}

fun LiveBackendClient.voidPointRecord(session: AuthSession, recordId: String, voidReason: String) {
    val body = JSONObject().apply {
        put("void_reason", voidReason.trim().ifBlank { AppI18n.s(R.string.points_void_default_reason) })
    }
    requestJson("POST", "${session.serverUrl.trimEnd('/')}/points/$recordId/void", session.accessToken, session.workspaceId, body.toString())
}

fun LiveBackendClient.fetchPointLeaderboard(session: AuthSession, classId: String): List<PointLeaderboardItemDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/points/leaderboard", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        PointLeaderboardItemDto(
            studentId = o.safeStr("student_id"),
            studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
            studentNo = o.safeStr("student_no", ""),
            totalPoints = o.optInt("total_points", 0),
        )
    }
}

fun LiveBackendClient.fetchEvaluationDimensions(session: AuthSession): List<EvaluationDimensionDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/evaluation-dimensions", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        EvaluationDimensionDto(
            id = o.safeStr("id"),
            name = o.safeStr("name"),
            weight = o.optDouble("weight", 1.0),
        )
    }
}

fun LiveBackendClient.listClassEvaluations(session: AuthSession, classId: String): List<EvaluationRecordDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/evaluations", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        val dimObj = o.optJSONObject("dimension_scores") ?: JSONObject()
        val dims = buildMap {
            val keys = dimObj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                put(k, dimObj.optDouble(k, 0.0))
            }
        }
        EvaluationRecordDto(
            id = o.safeStr("id"),
            studentId = o.safeStr("student_id"),
            studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
            studentNo = o.safeStr("student_no", ""),
            termLabel = o.safeStr("term_label", ""),
            dimensionScores = dims,
            totalScore = o.optDouble("total_score", 0.0),
            finalGrade = o.safeStr("final_grade", ""),
            teacherComment = o.safeStr("teacher_comment", ""),
            status = o.safeStr("status", "draft"),
        )
    }
}

fun LiveBackendClient.upsertClassEvaluation(
    session: AuthSession,
    classId: String,
    studentId: String,
    termLabel: String,
    dimensionScores: Map<String, Double>,
    teacherComment: String?,
    status: String,
) {
    val dimsJson = JSONObject()
    dimensionScores.forEach { (k, v) -> dimsJson.put(k, v) }
    val body = JSONObject().apply {
        put("student_id", studentId)
        put("term_label", termLabel)
        put("dimension_scores", dimsJson)
        if (!teacherComment.isNullOrBlank()) put("teacher_comment", teacherComment.trim())
        put("status", status)
    }
    requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/classes/$classId/evaluations",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
}

fun LiveBackendClient.deleteGuardian(session: AuthSession, guardianId: String) {
    requestJson("DELETE", "${session.serverUrl.trimEnd('/')}/guardians/$guardianId", session.accessToken, session.workspaceId, null)
}

fun LiveBackendClient.downloadFileBytes(
    session: AuthSession,
    fileId: String,
    maxBytes: Int = GradingImageCache.MAX_FILE_BYTES,
): ByteArray {
    val conn = (URL("${session.serverUrl.trimEnd('/')}/files/$fileId/content").openConnection() as HttpURLConnection)
    return withTrackedConnection(conn) {
        conn.apply {
            requestMethod = "GET"
            connectTimeout = 8000
            readTimeout = 20000
            setRequestProperty("Authorization", "Bearer ${session.accessToken}")
            if (session.workspaceId.isNotBlank()) setRequestProperty("X-Workspace-Id", session.workspaceId)
        }
        val code = conn.responseCode
        if (code !in 200..299) {
            throw HttpStatusException(code, "HTTP $code")
        }
        val contentLength = conn.contentLengthLong
        if (contentLength > maxBytes.toLong()) {
            throw IOException("File exceeds ${maxBytes / (1024 * 1024)}MB limit")
        }
        conn.inputStream.use { input ->
            val out = ByteArrayOutputStream()
            val buf = ByteArray(8192)
            var total = 0
            while (true) {
                val read = input.read(buf)
                if (read <= 0) break
                total += read
                if (total > maxBytes) {
                    throw IOException("File exceeds ${maxBytes / (1024 * 1024)}MB limit")
                }
                out.write(buf, 0, read)
            }
            out.toByteArray()
        }
    }
}
