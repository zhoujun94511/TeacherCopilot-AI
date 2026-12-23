package com.teachercopilot.app

import org.json.JSONArray
import org.json.JSONObject

data class AiSkillDto(
    val id: String,
    val name: String,
    val description: String = "",
    val category: String = "",
)

data class HomeworkSubmissionDto(
    val id: String,
    val studentId: String,
    val studentName: String,
    val studentNo: String,
    val status: String,
    val score: Double? = null,
    val feedback: String = "",
    val submittedAt: String = "",
)

data class HomeworkStatsDto(
    val total: Int,
    val completed: Int,
    val pending: Int,
    val completionRate: Double,
)

data class AttendanceSessionSummaryDto(
    val id: String,
    val classId: String,
    val sessionDate: String,
    val periodLabel: String,
    val status: String,
    val submittedAt: String = "",
    val note: String = "",
    val version: Int = 1,
)

data class AttendanceSessionRecordDto(
    val id: String,
    val studentId: String,
    val studentName: String,
    val studentNo: String,
    val status: String,
    val remark: String = "",
    val version: Int = 1,
)

data class AttendanceRecordUpsertInput(
    val studentId: String,
    val status: String,
    val remark: String? = null,
)

fun LiveBackendClient.listAiSkills(session: AuthSession): List<AiSkillDto> {
    val resp = requestJson(
        method = "GET",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/skills",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = null,
    )
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val id = o.safeStr("id").trim()
            if (id.isNotEmpty()) {
                add(
                    AiSkillDto(
                        id = id,
                        name = o.safeStr("name", id).ifBlank { id },
                        description = o.safeStr("description"),
                        category = o.safeStr("category"),
                    ),
                )
            }
        }
    }
}

fun LiveBackendClient.cancelGradingTask(session: AuthSession, taskId: String) {
    requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/tasks/$taskId/cancel",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = "{}",
    )
}

fun LiveBackendClient.applyAiStudentNote(
    session: AuthSession,
    conversationId: String,
    classId: String,
    studentId: String,
    content: String,
): String {
    val body = JSONObject().apply {
        put("action_type", "update_student_note")
        put("class_id", classId)
        put("student_id", studentId)
        put("content", content.take(8000))
    }
    val resp = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/conversations/$conversationId/apply-action",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    return resp.optJSONObject("data")?.safeStr("student_name").orEmpty()
}

fun LiveBackendClient.createHomework(
    session: AuthSession,
    classId: String,
    title: String,
    subject: String,
    content: String = "",
    dueAtIso: String? = null,
): String {
    val body = JSONObject().apply {
        put("title", title.trim())
        put("subject", subject.trim())
        if (content.isNotBlank()) put("content", content.trim())
        if (!dueAtIso.isNullOrBlank()) put("due_at", dueAtIso.trim())
    }
    val resp = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/classes/$classId/homeworks",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    return resp.optJSONObject("data")?.safeStr("id").orEmpty()
}

fun LiveBackendClient.listHomeworkSubmissions(
    session: AuthSession,
    homeworkId: String,
): List<HomeworkSubmissionDto> {
    val resp = requestJson(
        method = "GET",
        urlStr = "${session.serverUrl.trimEnd('/')}/homeworks/$homeworkId/submissions",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = null,
    )
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            add(
                HomeworkSubmissionDto(
                    id = o.safeStr("id"),
                    studentId = o.safeStr("student_id"),
                    studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
                    studentNo = o.safeStr("student_no"),
                    status = o.safeStr("status", "pending"),
                    score = if (o.has("score") && !o.isNull("score")) o.optDouble("score") else null,
                    feedback = o.safeStr("feedback"),
                    submittedAt = o.safeStr("submitted_at"),
                ),
            )
        }
    }
}

fun LiveBackendClient.upsertHomeworkSubmissions(
    session: AuthSession,
    homeworkId: String,
    items: List<Pair<String, String>>,
): Int {
    val arr = JSONArray()
    items.forEach { (studentId, status) ->
        arr.put(
            JSONObject().apply {
                put("student_id", studentId)
                put("status", status)
            },
        )
    }
    val body = JSONObject().apply { put("submissions", arr) }
    val resp = requestJson(
        method = "PUT",
        urlStr = "${session.serverUrl.trimEnd('/')}/homeworks/$homeworkId/submissions",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    return resp.optJSONObject("data")?.optInt("updated", items.size) ?: items.size
}

fun LiveBackendClient.getHomeworkStats(
    session: AuthSession,
    homeworkId: String,
): HomeworkStatsDto {
    val resp = requestJson(
        method = "GET",
        urlStr = "${session.serverUrl.trimEnd('/')}/homeworks/$homeworkId/stats",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = null,
    )
    val d = resp.optJSONObject("data") ?: JSONObject()
    return HomeworkStatsDto(
        total = d.optInt("total", 0),
        completed = d.optInt("completed", 0),
        pending = d.optInt("pending", 0),
        completionRate = d.optDouble("completion_rate", 0.0),
    )
}

fun LiveBackendClient.listAttendanceSessions(
    session: AuthSession,
    classId: String,
): List<AttendanceSessionSummaryDto> {
    val resp = requestJson(
        method = "GET",
        urlStr = "${session.serverUrl.trimEnd('/')}/classes/$classId/attendance/sessions",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = null,
    )
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            add(
                AttendanceSessionSummaryDto(
                    id = o.safeStr("id"),
                    classId = o.safeStr("class_id", classId),
                    sessionDate = o.safeStr("session_date"),
                    periodLabel = o.safeStr("period_label"),
                    status = o.safeStr("status", "submitted"),
                    submittedAt = o.safeStr("submitted_at"),
                    note = o.safeStr("note"),
                    version = o.optInt("version", 1),
                ),
            )
        }
    }
}

fun LiveBackendClient.listAttendanceSessionRecords(
    session: AuthSession,
    sessionId: String,
): List<AttendanceSessionRecordDto> {
    val resp = requestJson(
        method = "GET",
        urlStr = "${session.serverUrl.trimEnd('/')}/attendance/sessions/$sessionId/records",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = null,
    )
    val arr = resp.optJSONObject("data")?.optJSONArray("items") ?: JSONArray()
    return buildList {
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            add(
                AttendanceSessionRecordDto(
                    id = o.safeStr("id"),
                    studentId = o.safeStr("student_id"),
                    studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
                    studentNo = o.safeStr("student_no"),
                    status = o.safeStr("status", "present"),
                    remark = o.safeStr("remark"),
                    version = o.optInt("version", 1),
                ),
            )
        }
    }
}

fun LiveBackendClient.upsertAttendanceRecords(
    session: AuthSession,
    sessionId: String,
    records: List<AttendanceRecordUpsertInput>,
): Int {
    val arr = JSONArray()
    records.forEach { rec ->
        arr.put(
            JSONObject().apply {
                put("student_id", rec.studentId)
                put("status", rec.status)
                if (rec.remark != null) put("remark", rec.remark)
            },
        )
    }
    val body = JSONObject().apply { put("records", arr) }
    val resp = requestJson(
        method = "PUT",
        urlStr = "${session.serverUrl.trimEnd('/')}/attendance/sessions/$sessionId/records",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    return resp.optJSONObject("data")?.optInt("updated", records.size) ?: records.size
}

fun LiveBackendClient.submitAttendanceSession(
    session: AuthSession,
    sessionId: String,
): AttendanceSessionSummaryDto {
    val resp = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/attendance/sessions/$sessionId/submit",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = "{}",
    )
    val d = resp.optJSONObject("data") ?: JSONObject()
    return AttendanceSessionSummaryDto(
        id = d.safeStr("id", sessionId),
        classId = d.safeStr("class_id"),
        sessionDate = d.safeStr("session_date"),
        periodLabel = d.safeStr("period_label"),
        status = d.safeStr("status", "submitted"),
        submittedAt = d.safeStr("submitted_at"),
        note = d.safeStr("note"),
        version = d.optInt("version", 1),
    )
}

fun LiveBackendClient.createExam(
    session: AuthSession,
    classId: String,
    title: String,
    subject: String,
    fullScore: Double = 100.0,
    examDate: String,
): ExamSummary {
    val safeFull = fullScore.coerceIn(1.0, 9999.99)
    val passScore = kotlin.math.round(safeFull * 0.6 * 100.0) / 100.0
    val excScore = kotlin.math.round(safeFull * 0.85 * 100.0) / 100.0
    val body = JSONObject().apply {
        put("title", title.trim())
        put("subject", subject.trim())
        put("full_score", safeFull)
        put("pass_score", passScore)
        put("excellent_score", excScore)
        put("exam_date", examDate.trim())
    }
    val resp = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/classes/$classId/exams",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    val d = resp.optJSONObject("data") ?: JSONObject()
    return ExamSummary(
        id = d.safeStr("id"),
        title = d.safeStr("title", title.trim()),
        subject = d.safeStr("subject", subject.trim()),
        fullScore = d.optDouble("full_score", safeFull),
        passScore = if (d.has("pass_score") && !d.isNull("pass_score")) d.optDouble("pass_score") else passScore,
    )
}
