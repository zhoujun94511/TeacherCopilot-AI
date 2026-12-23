package com.teachercopilot.app

import org.json.JSONArray
import org.json.JSONObject

internal fun JSONObject.safeStr(key: String, fallback: String = ""): String =
    if (isNull(key)) fallback else optString(key, fallback).takeUnless { it == "null" } ?: fallback

fun LiveBackendClient.scanQrLogin(session: AuthSession, ticket: String): LiveBackendClient.QrScanInfoDto {
    val encoded = java.net.URLEncoder.encode(ticket, "UTF-8")
    val resp = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/auth/qr-login/$encoded/scan",
        token = session.accessToken,
        workspaceId = null,
        jsonBody = "{}",
    )
    val data = resp.getJSONObject("data")
    return LiveBackendClient.QrScanInfoDto(
        ticket = data.safeStr("ticket", ticket),
        webDeviceName = data.safeStr("web_device_name", "Web Browser"),
        webIp = data.safeStr("web_ip"),
        accountName = data.safeStr("account_name", session.displayName),
        accountUsername = data.safeStr("account_username"),
    )
}

fun LiveBackendClient.confirmQrLogin(session: AuthSession, ticket: String) {
    val encoded = java.net.URLEncoder.encode(ticket, "UTF-8")
    requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/auth/qr-login/$encoded/confirm",
        token = session.accessToken,
        workspaceId = null,
        jsonBody = "{}",
    )
}

fun LiveBackendClient.cancelQrLogin(session: AuthSession, ticket: String) {
    val encoded = java.net.URLEncoder.encode(ticket, "UTF-8")
    requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/auth/qr-login/$encoded/cancel",
        token = session.accessToken,
        workspaceId = null,
        jsonBody = "{}",
    )
}

fun LiveBackendClient.listNotifications(session: AuthSession): List<LiveBackendClient.NotificationDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/notifications", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        LiveBackendClient.NotificationDto(
            id = o.safeStr("id"),
            category = o.safeStr("category", "system"),
            title = o.safeStr("title"),
            body = o.safeStr("body"),
            isRead = o.optBoolean("is_read", false),
            createdAt = o.safeStr("created_at"),
        )
    }
}

fun LiveBackendClient.markNotificationRead(session: AuthSession, id: String) {
    requestJson("POST", "${session.serverUrl.trimEnd('/')}/notifications/$id/read", session.accessToken, session.workspaceId, "{}")
}

fun LiveBackendClient.markAllNotificationsRead(session: AuthSession) {
    requestJson("POST", "${session.serverUrl.trimEnd('/')}/notifications/read-all", session.accessToken, session.workspaceId, "{}")
}

fun LiveBackendClient.listClassSchedules(session: AuthSession, classId: String): List<LiveBackendClient.ClassScheduleItemDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/schedules", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        LiveBackendClient.ClassScheduleItemDto(
            id = o.safeStr("id"),
            weekDay = o.optInt("week_day", 1),
            period = o.optInt("period", 1),
            subject = o.safeStr("subject"),
            teacherName = o.safeStr("teacher_name"),
            room = o.safeStr("room"),
        )
    }
}

fun LiveBackendClient.fetchExamSummary(session: AuthSession, examId: String): LiveBackendClient.ExamSummaryDto {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/exams/$examId/summary", session.accessToken, session.workspaceId, null)
    val data = resp.getJSONObject("data")
    val exam = data.optJSONObject("exam") ?: JSONObject()
    val stats = data.optJSONObject("stats") ?: JSONObject()
    val arr = data.optJSONArray("items") ?: JSONArray()
    val items = (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        LiveBackendClient.ExamStudentScoreDto(
            studentId = o.safeStr("student_id"),
            studentName = o.safeStr("student_name"),
            studentNo = o.safeStr("student_no"),
            score = o.optDouble("score", 0.0),
            comment = o.safeStr("comment"),
        )
    }
    return LiveBackendClient.ExamSummaryDto(
        examId = exam.safeStr("id", examId),
        title = exam.safeStr("title", ""),
        fullScore = exam.optDouble("full_score", 100.0),
        count = stats.optInt("count", 0),
        average = stats.optDouble("average", 0.0),
        highest = stats.optDouble("highest", 0.0),
        lowest = stats.optDouble("lowest", 0.0),
        passRate = stats.optDouble("pass_rate", 0.0),
        excellentRate = stats.optDouble("excellent_rate", 0.0),
        items = items,
        passScore = if (exam.has("pass_score") && !exam.isNull("pass_score")) exam.optDouble("pass_score") else null,
    )
}

fun LiveBackendClient.listAiConversations(session: AuthSession): List<LiveBackendClient.AiConversationSummaryDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/ai/conversations", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        LiveBackendClient.AiConversationSummaryDto(
            id = o.safeStr("id"),
            title = o.safeStr("title"),
            skillName = o.safeStr("skill_name"),
            updatedAt = o.safeStr("updated_at", o.safeStr("created_at")),
        )
    }
}

fun LiveBackendClient.listAiConversationMessages(session: AuthSession, conversationId: String): List<Pair<Boolean, String>> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/ai/conversations/$conversationId/messages", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        (o.safeStr("role") == "user") to o.safeStr("content")
    }
}

fun LiveBackendClient.streamAiChat(
    session: AuthSession,
    conversationId: String?,
    prompt: String,
    imageFileId: String? = null,
    classId: String? = null,
    studentId: String? = null,
    skillName: String = "lesson-planning",
    onConversationCreated: ((String) -> Unit)? = null,
    onConnectionOpened: ((java.net.HttpURLConnection) -> Unit)? = null,
    onRepetitionHalted: (() -> Unit)? = null,
    isCancelled: (() -> Boolean)? = null,
    onDelta: (String) -> Unit,
): Pair<String, String> {
    val base = session.serverUrl.trimEnd('/')
    val convId = if (!conversationId.isNullOrBlank()) {
        conversationId
    } else {
        createAiConversation(session, prompt, classId, skillName).also { createdId ->
            if (isCancelled?.invoke() == true || Thread.currentThread().isInterrupted || ActiveHttpConnectionRegistry.isCurrentThreadCancelled()) {
                throw kotlinx.coroutines.CancellationException("AI chat cancelled during conversation creation")
            }
            onConversationCreated?.invoke(createdId)
        }
    }
    if (isCancelled?.invoke() == true || Thread.currentThread().isInterrupted || ActiveHttpConnectionRegistry.isCurrentThreadCancelled()) {
        throw kotlinx.coroutines.CancellationException("AI chat cancelled before stream")
    }
    val body = JSONObject().apply {
        put("prompt", prompt)
        if (!imageFileId.isNullOrBlank()) put("image_file_id", imageFileId)
        if (!classId.isNullOrBlank()) put("class_id", classId)
        if (!studentId.isNullOrBlank()) put("student_id", studentId)
        put("skill_name", skillName)
    }
    val conn = (java.net.URL("$base/ai/conversations/$convId/chat/stream").openConnection() as java.net.HttpURLConnection)
    onConnectionOpened?.invoke(conn)
    return try {
        conn.apply {
            requestMethod = "POST"
            connectTimeout = 10000
            readTimeout = 60000
            doOutput = true
            setRequestProperty("Accept", "text/event-stream")
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
            setRequestProperty("Accept-Language", AppI18n.activeLocale.code)
            setRequestProperty("Authorization", "Bearer ${session.accessToken}")
            if (session.workspaceId.isNotBlank()) setRequestProperty("X-Workspace-Id", session.workspaceId)
            outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        val code = conn.responseCode
        if (code !in 200..299) {
            val errText = conn.errorStream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: "{}"
            val msg = runCatching { JSONObject(errText).safeStr("message") }.getOrNull()
            throw HttpStatusException(code, msg?.takeIf { it.isNotBlank() } ?: "HTTP $code")
        }
        val sb = StringBuilder()
        conn.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
            consumeSseStream(
                reader = reader,
                onRepetitionHalted = onRepetitionHalted,
            ) { chunk ->
                sb.append(chunk)
                onDelta(sb.toString())
            }
        }
        convId to sb.toString()
    } finally {
        conn.disconnect()
    }
}

internal fun extractSseErrorMessage(obj: JSONObject, rawFallback: String): String {
    val nested = obj.optJSONObject("error")
    val nestedMsg = nested?.safeStr("message")?.takeIf { it.isNotBlank() }
        ?: nested?.safeStr("detail")?.takeIf { it.isNotBlank() }
        ?: nested?.safeStr("code")?.takeIf { it.isNotBlank() }
    val flatError = if (nested == null) obj.safeStr("error").takeIf { it.isNotBlank() } else null
    val msg = obj.safeStr("message").takeIf { it.isNotBlank() }
    val detail = obj.safeStr("detail").takeIf { it.isNotBlank() }
    return nestedMsg ?: flatError ?: msg ?: detail ?: rawFallback.ifBlank { "AI stream error" }
}

internal fun consumeSseStream(
    reader: java.io.BufferedReader,
    onRepetitionHalted: (() -> Unit)? = null,
    onChunk: (String) -> Unit,
) {
    var currentEvent = ""
    while (true) {
        val line = reader.readLine() ?: break
        if (line.isBlank()) {
            currentEvent = ""
            continue
        }
        if (line.startsWith("event:")) {
            currentEvent = line.removePrefix("event:").trim()
            continue
        }
        if (!line.startsWith("data:")) continue
        val raw = line.removePrefix("data:").trim()
        if (raw.isEmpty() || raw == "[DONE]") continue
        if (currentEvent.equals("error", ignoreCase = true)) {
            val errMsg = runCatching { extractSseErrorMessage(JSONObject(raw), raw) }.getOrDefault(raw)
            throw IllegalStateException(errMsg.ifBlank { "AI stream error" })
        }
        if (currentEvent.equals("done", ignoreCase = true)) {
            val halted = runCatching { JSONObject(raw).optBoolean("repetition_halted", false) }
                .getOrElse { Regex("\"repetition_halted\"\\s*:\\s*true\\b").containsMatchIn(raw) }
            if (halted) {
                onRepetitionHalted?.invoke()
            }
            continue
        }
        val chunk = if (raw.startsWith("{")) {
            val parsed = runCatching {
                val obj = JSONObject(raw)
                val errMsg = if (obj.has("error") && !obj.isNull("error")) {
                    extractSseErrorMessage(obj, raw)
                } else {
                    null
                }
                val text = when {
                    obj.has("delta") -> obj.safeStr("delta")
                    obj.has("text") -> obj.safeStr("text")
                    else -> ""
                }
                errMsg to text
            }.getOrNull()
            if (parsed != null) {
                val (errMsg, text) = parsed
                if (errMsg != null) throw IllegalStateException(errMsg)
                text
            } else {
                raw
            }
        } else {
            raw
        }
        if (chunk.isNotEmpty()) {
            onChunk(chunk)
        }
    }
}

fun LiveBackendClient.applyAiHomework(
    session: AuthSession,
    conversationId: String,
    classId: String,
    content: String,
) {
    val clamped = content.take(8000)
    val firstLine = clamped.lineSequence().map { it.trimStart('#', ' ').trim() }.firstOrNull { it.isNotEmpty() }.orEmpty()
    val body = JSONObject().apply {
        put("action_type", "create_homework")
        put("class_id", classId)
        put("title", firstLine.take(60))
        put("content", clamped)
    }
    requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/ai/conversations/$conversationId/apply-action",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
}

data class SeatSlotDto(
    val row: Int,
    val col: Int,
    val studentId: String?,
    val studentName: String?,
)

data class ClassSeatsDto(
    val columns: Int,
    val seats: List<SeatSlotDto>,
)

fun LiveBackendClient.fetchClassSeats(session: AuthSession, classId: String): ClassSeatsDto {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/seats", session.accessToken, session.workspaceId, null)
    val data = resp.optJSONObject("data") ?: JSONObject()
    val cols = data.optInt("seat_columns", 6).coerceIn(3, 10)
    val arr = data.optJSONArray("seats") ?: JSONArray()
    val slots = (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        val fallbackIdx = o.optInt("seat_index", i)
        val row = if (o.has("row")) o.optInt("row", fallbackIdx / cols) else fallbackIdx / cols
        val col = if (o.has("col")) o.optInt("col", fallbackIdx % cols) else fallbackIdx % cols
        SeatSlotDto(
            row = row.coerceAtLeast(0),
            col = col.coerceIn(0, cols - 1),
            studentId = o.safeStr("student_id").takeIf { it.isNotBlank() && it != "null" },
            studentName = o.safeStr("student_name").takeIf { it.isNotBlank() && it != "null" },
        )
    }
    return ClassSeatsDto(columns = cols, seats = slots)
}

data class WrongQuestionSummaryDto(
    val examTitle: String,
    val subject: String,
    val questionNo: String,
    val wrongCount: Int,
    val scoreRate: Double,
    val standardAnswer: String,
    val reason: String,
)

fun LiveBackendClient.listWrongQuestions(session: AuthSession, classId: String, examId: String? = null): List<WrongQuestionSummaryDto> {
    val qs = if (!examId.isNullOrBlank()) "?exam_id=$examId" else ""
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/wrong-questions$qs", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        val reasons = o.optJSONArray("sample_reasons")
        val firstReason = if (reasons != null && reasons.length() > 0) reasons.optString(0) else ""
        WrongQuestionSummaryDto(
            examTitle = o.safeStr("exam_title"),
            subject = o.safeStr("subject"),
            questionNo = o.safeStr("question_no"),
            wrongCount = o.optInt("wrong_count", 0),
            scoreRate = o.optDouble("score_rate", 0.0),
            standardAnswer = o.safeStr("standard_answer"),
            reason = firstReason,
        )
    }
}

fun LiveBackendClient.generateWrongQuestionPractice(session: AuthSession, classId: String, examId: String? = null): Int {
    val body = JSONObject().apply {
        if (!examId.isNullOrBlank()) put("exam_id", examId)
    }
    val resp = requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/classes/$classId/wrong-questions/generate-practice",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
    return resp.optJSONObject("data")?.optInt("question_count", 0) ?: 0
}

data class BatchGradingResultDto(
    val createdCount: Int,
    val matchedCount: Int,
    val unmatchedCount: Int,
)

fun LiveBackendClient.batchCreateGradingTasks(
    session: AuthSession,
    classId: String,
    examId: String,
    fileIds: List<String>,
    answerKey: String = "",
): BatchGradingResultDto {
    val body = JSONObject().apply {
        put("class_id", classId)
        put("exam_id", examId)
        put("file_ids", JSONArray(fileIds))
        if (answerKey.isNotBlank()) put("answer_key", answerKey.trim())
    }
    val resp = requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/ai/tasks/batch-create",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
    val d = resp.optJSONObject("data") ?: JSONObject()
    return BatchGradingResultDto(
        createdCount = d.optInt("created_count", 0),
        matchedCount = d.optInt("matched_count", 0),
        unmatchedCount = d.optInt("unmatched_count", 0),
    )
}

data class RecitationTaskDto(
    val id: String,
    val title: String,
    val subject: String,
    val content: String,
)

data class RecitationRecordDto(
    val studentId: String,
    val studentName: String,
    val status: String,
    val remark: String = "",
    val version: Int = 0,
)

fun LiveBackendClient.listRecitations(session: AuthSession, classId: String): List<RecitationTaskDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/classes/$classId/recitations", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        RecitationTaskDto(
            id = o.safeStr("id"),
            title = o.safeStr("title"),
            subject = o.safeStr("subject"),
            content = o.safeStr("content"),
        )
    }
}

fun LiveBackendClient.createRecitation(session: AuthSession, classId: String, title: String, subject: String): String {
    val body = JSONObject().apply {
        put("title", title)
        put("subject", subject)
    }
    val resp = requestJson("POST", "${session.serverUrl.trimEnd('/')}/classes/$classId/recitations", session.accessToken, session.workspaceId, body.toString())
    return resp.optJSONObject("data")?.safeStr("id").orEmpty()
}

fun LiveBackendClient.listRecitationRecords(session: AuthSession, taskId: String): List<RecitationRecordDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/recitations/$taskId/records", session.accessToken, session.workspaceId, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        RecitationRecordDto(
            studentId = o.safeStr("student_id"),
            studentName = o.safeStr("student_name"),
            status = o.safeStr("status", "pending"),
            remark = o.safeStr("remark", ""),
            version = o.optInt("version", 0),
        )
    }
}

fun LiveBackendClient.upsertRecitationRecord(
    session: AuthSession,
    taskId: String,
    studentId: String,
    status: String,
    remark: String? = null,
): Int? {
    val body = JSONObject().apply {
        put("student_id", studentId)
        put("status", status)
        if (remark != null) put("remark", remark)
    }
    val resp = requestJson("PUT", "${session.serverUrl.trimEnd('/')}/recitations/$taskId/record", session.accessToken, session.workspaceId, body.toString())
    return resp.optJSONObject("data")?.optInt("entity_version", -1)?.takeIf { it >= 0 }
}

data class DeviceItemDto(
    val id: String,
    val deviceIdentifier: String,
    val platform: String,
    val deviceName: String,
    val isRevoked: Boolean,
    val lastSeenAt: String,
)

fun LiveBackendClient.changePassword(session: AuthSession, oldPassword: String, newPassword: String): AuthSession {
    val body = JSONObject().apply {
        put("old_password", oldPassword)
        put("new_password", newPassword)
    }
    val resp = requestJson("PUT", "${session.serverUrl.trimEnd('/')}/auth/password", session.accessToken, null, body.toString())
    val d = resp.optJSONObject("data") ?: JSONObject()
    val newAccess = d.safeStr("access_token").takeIf { it.isNotBlank() } ?: session.accessToken
    val newRefresh = d.safeStr("refresh_token").takeIf { it.isNotBlank() } ?: session.refreshToken
    return session.copy(accessToken = newAccess, refreshToken = newRefresh)
}

fun LiveBackendClient.listDevices(session: AuthSession): List<DeviceItemDto> {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/auth/devices", session.accessToken, null, null)
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        DeviceItemDto(
            id = o.safeStr("id"),
            deviceIdentifier = o.safeStr("device_identifier"),
            platform = o.safeStr("platform"),
            deviceName = o.safeStr("device_name").ifBlank { o.safeStr("device_identifier") },
            isRevoked = o.optBoolean("is_revoked", false),
            lastSeenAt = o.safeStr("last_seen_at"),
        )
    }
}

fun LiveBackendClient.revokeDevice(session: AuthSession, deviceId: String) {
    requestJson("DELETE", "${session.serverUrl.trimEnd('/')}/auth/devices/$deviceId", session.accessToken, null, null)
}

fun LiveBackendClient.createStudentReportCardShare(
    session: AuthSession,
    studentId: String,
    expiresInHours: Int = 72,
): String {
    val body = JSONObject().apply { put("expires_in_hours", expiresInHours) }
    val resp = requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/students/$studentId/report-card/share",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
    val sharePath = resp.optJSONObject("data")?.safeStr("share_path").orEmpty()
    val origin = session.serverUrl.trimEnd('/').removeSuffix("/api/v1")
    return if (sharePath.startsWith("http")) sharePath else "$origin$sharePath"
}
