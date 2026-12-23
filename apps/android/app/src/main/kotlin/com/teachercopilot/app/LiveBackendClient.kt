package com.teachercopilot.app

import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.InterruptedIOException
import java.net.HttpURLConnection
import java.net.URL

data class AuthSession(
    val serverUrl: String,
    val accessToken: String,
    val refreshToken: String = "",
    val workspaceId: String,
    val displayName: String,
    val deviceId: String,
    val workspaces: List<WorkspaceOption> = emptyList(),
)

data class LeaveSummary(
    val id: String,
    val studentName: String,
    val leaveType: String,
    val reason: String,
    val status: String,
    val studentId: String = "",
    val startAt: String = "",
    val endAt: String = "",
)

data class ExamSummary(
    val id: String,
    val title: String,
    val subject: String,
    val fullScore: Double = 100.0,
    val passScore: Double? = null,
)

data class AiGradingTaskSummary(
    val id: String,
    val examTitle: String,
    val studentName: String,
    val status: String,
    val totalScore: Double?,
    val fullScore: Double?,
    val lowConfidenceCount: Int,
    val classId: String? = null,
    val studentId: String? = null,
    val triageTier: String = "yellow",
    val hasQualityWarning: Boolean = false,
    val errorMessage: String? = null,
    val overallComment: String = "",
)

data class TodayScheduleSlot(
    val id: String,
    val classId: String,
    val className: String,
    val period: Int,
    val subject: String,
    val room: String,
)

data class DashboardOverviewDto(
    val pendingLeaves: Int,
    val pendingAiReviews: Int,
    val todaySchedules: List<TodayScheduleSlot>,
    val recentPendingLeaves: List<LeaveSummary>,
)

data class GuardianContact(
    val id: String = "",
    val name: String,
    val relation: String,
    val phone: String,
    val wechat: String = "",
    val isPrimary: Boolean = false,
)

data class ScoreTrendPoint(
    val examTitle: String,
    val score: Double?,
    val fullScore: Double,
)

data class StudentProfileDto(
    val studentId: String,
    val name: String,
    val studentNo: String,
    val pointsTotal: Int,
    val guardians: List<GuardianContact>,
    val scoreTrends: List<ScoreTrendPoint>,
    val attendanceSummary: AttendanceSummaryDto = AttendanceSummaryDto(),
    val leaves: List<LeaveSummary> = emptyList(),
    val pointRecords: List<StudentPointRecordDto> = emptyList(),
    val communications: List<StudentCommunicationDto> = emptyList(),
)

data class HomeworkItemDto(
    val id: String,
    val title: String,
    val subject: String,
    val status: String,
    val content: String = "",
    val dueAt: String? = null,
)

data class SyncConflictDto(
    val id: String,
    val entityType: String,
    val conflictType: String,
    val serverVersion: Int,
    val localSummary: String,
    val serverSummary: String,
    val entityId: String = "",
    val operationId: String = "",
    val sessionId: String = "",
    val taskId: String = "",
    val studentId: String = "",
)

data class GradingQuestionDto(
    val questionNo: String,
    val score: Double,
    val maxScore: Double,
    val studentAnswer: String,
    val referenceAnswer: String,
    val reason: String,
    val confidence: Double,
    val question: String = "",
    val result: String = "",
    val mathVerifyJson: String? = null,
    val cropDataUrl: String = "",
)

class HttpStatusException(val statusCode: Int, message: String) : IllegalStateException(message)

class LiveBackendClient {
    fun login(
        serverUrl: String,
        username: String,
        password: String,
        deviceIdentifier: String? = null,
    ): AuthSession {
        val cleanBase = serverUrl.trimEnd('/')
        val model = android.os.Build.MODEL?.takeIf { it.isNotBlank() } ?: "Device"
        val resolvedIdent = deviceIdentifier?.takeIf { it.isNotBlank() } ?: "android-${java.util.UUID.randomUUID()}"
        val body = JSONObject().apply {
            put("username_or_email", username.trim())
            put("password", password)
            put("device_identifier", resolvedIdent)
            put("platform", "android")
            put("device_name", "Android-$model")
        }
        val resp = requestJson("POST", "$cleanBase/auth/login", null, null, body.toString())
        return parseAuthSession(cleanBase, resp, username, preferredWorkspaceId = null)
    }

    fun refreshSession(session: AuthSession): AuthSession {
        if (session.refreshToken.isBlank()) {
            throw HttpStatusException(401, AppI18n.s(R.string.net_missing_refresh_token))
        }
        val body = JSONObject().apply {
            put("refresh_token", session.refreshToken)
        }
        val resp = requestJson("POST", "${session.serverUrl}/auth/refresh", null, null, body.toString())
        return parseAuthSession(session.serverUrl, resp, session.displayName, preferredWorkspaceId = session.workspaceId)
    }

    internal fun parseAuthSession(
        baseUrl: String,
        resp: JSONObject,
        fallbackName: String,
        preferredWorkspaceId: String? = null,
    ): AuthSession {
        val data = resp.getJSONObject("data")
        val workspaces = parseWorkspacesArray(data.optJSONArray("workspaces"))
        val wsId = when {
            !preferredWorkspaceId.isNullOrBlank() && workspaces.any { it.id == preferredWorkspaceId } -> preferredWorkspaceId
            workspaces.isNotEmpty() -> workspaces.first().id
            else -> ""
        }
        val user = data.getJSONObject("user")
        return AuthSession(
            serverUrl = baseUrl,
            accessToken = data.getString("access_token"),
            refreshToken = data.safeStr("refresh_token", ""),
            workspaceId = wsId,
            displayName = user.safeStr("display_name", fallbackName),
            deviceId = data.safeStr("device_id", "android-device"),
            workspaces = workspaces,
        )
    }

    fun listClasses(session: AuthSession): List<CachedClass> {
        val resp = requestJson("GET", "${session.serverUrl}/classes", session.accessToken, session.workspaceId, null)
        val items = resp.getJSONObject("data").getJSONArray("items")
        val result = mutableListOf<CachedClass>()
        for (i in 0 until items.length()) {
            val obj = items.getJSONObject(i)
            val stuCount = if (obj.has("student_count") && !obj.isNull("student_count")) {
                obj.optInt("student_count", -1).takeIf { it >= 0 }
            } else {
                null
            }
            result.add(
                CachedClass(
                    id = obj.getString("id"),
                    name = obj.getString("name"),
                    gradeLevel = obj.safeStr("grade_level", ""),
                    studentCount = stuCount,
                ),
            )
        }
        return result
    }

    fun listStudents(session: AuthSession, classId: String): List<CachedStudent> {
        val resp = requestJson(
            "GET",
            "${session.serverUrl}/classes/$classId/students",
            session.accessToken,
            session.workspaceId,
            null,
        )
        val items = resp.getJSONObject("data").getJSONArray("items")
        val result = mutableListOf<CachedStudent>()
        for (i in 0 until items.length()) {
            val obj = items.getJSONObject(i)
            result.add(
                CachedStudent(
                    id = obj.getString("id"),
                    classId = classId,
                    studentNo = obj.safeStr("student_no", ""),
                    name = obj.getString("name"),
                    status = obj.safeStr("status", "active").ifBlank { "active" },
                ),
            )
        }
        return result
    }

    data class SyncPushOutcome(
        val syncedIds: List<String>,
        val conflictIds: List<String>,
        val rejectedIds: List<String>,
        val rejectedErrors: Map<String, String> = emptyMap(),
    )

    fun pushOutbox(
        session: AuthSession,
        ops: List<PersistedOutboxOp>,
        onChunkResult: ((SyncPushOutcome) -> Unit)? = null,
    ): SyncPushOutcome {
        val syncedIds = mutableListOf<String>()
        val conflictIds = mutableListOf<String>()
        val rejectedIds = mutableListOf<String>()
        val rejectedErrors = mutableMapOf<String, String>()
        val ordered = ops.sortedBy { if (it.entityType == "attendance_session") 0 else 1 }
        // Backend enforces max_length=50 per /sync/push batch — chunk to prevent HTTP 422 deadlock
        ordered.chunked(50).forEach { chunk ->
            val arr = JSONArray()
            chunk.forEach { op ->
                val payloadObj = JSONObject(op.payloadJson)
                arr.put(
                    JSONObject().apply {
                        put("operation_id", op.operationId)
                        put("class_id", payloadObj.safeStr("class_id", ""))
                        put("entity_type", op.entityType)
                        put("entity_id", op.entityId)
                        put("operation_type", if (op.operationType == "upsert") "update" else op.operationType)
                        put("payload", payloadObj)
                        put("base_version", op.baseVersion)
                    },
                )
            }
            val body = JSONObject().apply {
                put("protocol_version", "1.0")
                put("operations", arr)
            }
            val resp = requestJson(
                "POST",
                "${session.serverUrl}/sync/push",
                session.accessToken,
                session.workspaceId,
                body.toString(),
                extraHeaders = mapOf("X-Sync-Protocol-Version" to "1.0"),
            )
            val chunkSynced = mutableListOf<String>()
            val chunkConflicts = mutableListOf<String>()
            val chunkRejected = mutableListOf<String>()
            val chunkRejectedErrors = mutableMapOf<String, String>()
            val results = resp.getJSONObject("data").getJSONArray("results")
            for (i in 0 until results.length()) {
                val r = results.getJSONObject(i)
                val opId = r.safeStr("operation_id")
                when (r.safeStr("status")) {
                    "applied", "duplicate" -> if (opId.isNotBlank()) chunkSynced.add(opId)
                    "conflict" -> if (opId.isNotBlank()) chunkConflicts.add(opId)
                    "rejected" -> if (opId.isNotBlank()) {
                        chunkRejected.add(opId)
                        chunkRejectedErrors[opId] = parseSyncRejectedMessage(r)
                    }
                }
            }
            syncedIds.addAll(chunkSynced)
            conflictIds.addAll(chunkConflicts)
            rejectedIds.addAll(chunkRejected)
            rejectedErrors.putAll(chunkRejectedErrors)
            onChunkResult?.invoke(SyncPushOutcome(chunkSynced, chunkConflicts, chunkRejected, chunkRejectedErrors))
        }
        return SyncPushOutcome(syncedIds, conflictIds, rejectedIds, rejectedErrors)
    }

    fun logout(session: AuthSession) {
        val body = JSONObject().apply {
            if (session.refreshToken.isNotBlank()) put("refresh_token", session.refreshToken)
        }
        requestJson("POST", "${session.serverUrl}/auth/logout", session.accessToken, session.workspaceId, body.toString())
    }

    fun fetchSyncOpenConflicts(session: AuthSession): Int {
        val resp = requestJson("GET", "${session.serverUrl}/sync/status", session.accessToken, session.workspaceId, null)
        return resp.getJSONObject("data").optInt("open_conflicts", 0)
    }

    fun pullSyncChanges(session: AuthSession, cursor: Long): PullSyncResult =
        pullSyncChangesPaged(session, cursor)

    fun awardPoints(
        session: AuthSession,
        classId: String,
        studentId: String,
        delta: Int,
        reason: String,
        ruleId: String? = null,
    ) {
        val body = JSONObject().apply {
            put("student_id", studentId)
            put("delta", delta)
            put("reason", reason)
            if (!ruleId.isNullOrBlank()) put("rule_id", ruleId)
        }
        requestJson(
            "POST",
            "${session.serverUrl}/classes/$classId/points",
            session.accessToken,
            session.workspaceId,
            body.toString(),
        )
    }

    fun listLeaves(session: AuthSession, classId: String): List<LeaveSummary> {
        val resp = requestJson(
            "GET",
            "${session.serverUrl}/classes/$classId/leaves",
            session.accessToken,
            session.workspaceId,
            null,
        )
        val items = resp.getJSONObject("data").getJSONArray("items")
        val out = mutableListOf<LeaveSummary>()
        for (i in 0 until items.length()) {
            val obj = items.getJSONObject(i)
            out.add(
                LeaveSummary(
                    id = obj.getString("id"),
                    studentName = obj.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
                    leaveType = obj.safeStr("leave_type", "sick"),
                    reason = obj.safeStr("reason", ""),
                    status = obj.safeStr("status", "pending"),
                    studentId = obj.safeStr("student_id", ""),
                    startAt = obj.safeStr("start_at", ""),
                    endAt = obj.safeStr("end_at", ""),
                ),
            )
        }
        return out
    }

    fun approveLeave(session: AuthSession, leaveId: String) {
        requestJson("POST", "${session.serverUrl}/leaves/$leaveId/approve", session.accessToken, session.workspaceId, "{}")
    }

    fun rejectLeave(session: AuthSession, leaveId: String, reason: String = "") {
        val body = JSONObject().apply { put("reason", reason) }
        requestJson("POST", "${session.serverUrl}/leaves/$leaveId/reject", session.accessToken, session.workspaceId, body.toString())
    }

    fun returnLeave(session: AuthSession, leaveId: String) {
        requestJson("POST", "${session.serverUrl}/leaves/$leaveId/return", session.accessToken, session.workspaceId, "{}")
    }

    fun fetchDashboardOverview(session: AuthSession, classId: String? = null): DashboardOverviewDto {
        val qs = if (!classId.isNullOrBlank()) "?class_id=$classId" else ""
        val resp = requestJson("GET", "${session.serverUrl}/dashboard/summary$qs", session.accessToken, session.workspaceId, null)
        val data = resp.getJSONObject("data")
        val schedArr = data.optJSONArray("today_schedules") ?: JSONArray()
        val schedules = buildList {
            for (i in 0 until schedArr.length()) {
                val o = schedArr.getJSONObject(i)
                add(
                    TodayScheduleSlot(
                        id = o.safeStr("id"),
                        classId = o.safeStr("class_id"),
                        className = o.safeStr("class_name"),
                        period = o.optInt("period", 1),
                        subject = o.safeStr("subject"),
                        room = o.safeStr("room", ""),
                    ),
                )
            }
        }
        val lvArr = data.optJSONArray("recent_pending_leaves") ?: JSONArray()
        val leaves = buildList {
            for (i in 0 until lvArr.length()) {
                val o = lvArr.getJSONObject(i)
                add(
                    LeaveSummary(
                        id = o.safeStr("id"),
                        studentName = o.safeStr("student_name", "").ifBlank { AppI18n.s(R.string.net_student) },
                        leaveType = o.safeStr("leave_type", "sick"),
                        reason = o.safeStr("reason", ""),
                        status = "pending",
                        studentId = o.safeStr("student_id", ""),
                        startAt = o.safeStr("start_at", ""),
                        endAt = o.safeStr("end_at", ""),
                    ),
                )
            }
        }
        return DashboardOverviewDto(
            pendingLeaves = data.optInt("pending_leaves", 0),
            pendingAiReviews = data.optInt("pending_ai_review_count", 0),
            todaySchedules = schedules,
            recentPendingLeaves = leaves,
        )
    }

    fun fetchStudentProfile(session: AuthSession, studentId: String): StudentProfileDto {
        val resp = requestJson("GET", "${session.serverUrl}/students/$studentId/profile", session.accessToken, session.workspaceId, null)
        return parseStudentProfileExtended(resp.getJSONObject("data"), studentId)
    }

    fun addGuardian(session: AuthSession, studentId: String, name: String, relation: String, phone: String) {
        val body = JSONObject().apply {
            put("name", name.trim())
            put("relation", relation.trim())
            if (phone.isNotBlank()) put("phone", phone.trim())
        }
        requestJson("POST", "${session.serverUrl}/students/$studentId/guardians", session.accessToken, session.workspaceId, body.toString())
    }

    fun listHomeworks(session: AuthSession, classId: String): List<HomeworkItemDto> {
        val resp = requestJson("GET", "${session.serverUrl}/classes/$classId/homeworks", session.accessToken, session.workspaceId, null)
        val items = resp.getJSONObject("data").optJSONArray("items") ?: JSONArray()
        return buildList {
            for (i in 0 until items.length()) {
                val o = items.getJSONObject(i)
                add(
                    HomeworkItemDto(
                        id = o.getString("id"),
                        title = o.safeStr("title"),
                        subject = o.safeStr("subject"),
                        status = o.safeStr("status"),
                        content = o.safeStr("content"),
                        dueAt = o.safeStr("due_at").takeIf { it.isNotBlank() },
                    ),
                )
            }
        }
    }

    fun remindHomework(session: AuthSession, homeworkId: String): Pair<Int, String> {
        val resp = requestJson("POST", "${session.serverUrl}/homeworks/$homeworkId/remind", session.accessToken, session.workspaceId, "{}")
        val d = resp.getJSONObject("data")
        return d.optInt("unsubmitted_count", 0) to d.safeStr("draft_notice", "")
    }

    fun listSyncConflicts(session: AuthSession): List<SyncConflictDto> {
        val resp = requestJson("GET", "${session.serverUrl}/sync/conflicts?status=open", session.accessToken, session.workspaceId, null)
        val items = resp.getJSONObject("data").optJSONArray("items") ?: JSONArray()
        return buildList {
            for (i in 0 until items.length()) {
                val o = items.getJSONObject(i)
                val localObj = o.optJSONObject("local_payload")
                val serverObj = o.optJSONObject("server_payload")
                add(
                    SyncConflictDto(
                        id = o.getString("id"),
                        entityType = o.safeStr("entity_type"),
                        conflictType = o.safeStr("conflict_type"),
                        serverVersion = o.optInt("server_version", 1),
                        localSummary = formatConflictPayload(localObj),
                        serverSummary = formatConflictPayload(serverObj),
                        entityId = o.safeStr("entity_id"),
                        operationId = o.safeStr("operation_id"),
                        sessionId = localObj?.safeStr("session_id").orEmpty().ifBlank { serverObj?.safeStr("session_id").orEmpty() },
                        taskId = localObj?.safeStr("task_id").orEmpty().ifBlank { serverObj?.safeStr("task_id").orEmpty() },
                        studentId = localObj?.safeStr("student_id").orEmpty().ifBlank { serverObj?.safeStr("student_id").orEmpty() },
                    ),
                )
            }
        }
    }

    fun resolveSyncConflict(session: AuthSession, conflictId: String, strategy: String) {
        val body = JSONObject().apply {
            put("conflict_id", conflictId)
            put("strategy", strategy)
            put("note", "Resolved on Android")
        }
        requestJson("POST", "${session.serverUrl}/sync/resolve-conflict", session.accessToken, session.workspaceId, body.toString())
    }

    fun listExams(session: AuthSession, classId: String): List<ExamSummary> {
        val resp = requestJson("GET", "${session.serverUrl}/classes/$classId/exams", session.accessToken, session.workspaceId, null)
        val items = resp.getJSONObject("data").getJSONArray("items")
        val out = mutableListOf<ExamSummary>()
        for (i in 0 until items.length()) {
            val obj = items.getJSONObject(i)
            out.add(
                ExamSummary(
                    id = obj.getString("id"),
                    title = obj.getString("title"),
                    subject = obj.safeStr("subject", ""),
                    fullScore = obj.optDouble("full_score", 100.0),
                    passScore = if (obj.has("pass_score") && !obj.isNull("pass_score")) obj.optDouble("pass_score") else null,
                ),
            )
        }
        return out
    }

    fun uploadExamPhoto(session: AuthSession, bytes: ByteArray, filename: String = "exam.jpg"): String {
        val safeBytes = TcImageCompressor.ensureBytesUnder2Mb(bytes)
        val boundary = "----TCBoundary${System.currentTimeMillis()}"
        val conn = (URL("${session.serverUrl}/files/upload").openConnection() as HttpURLConnection)
        return withTrackedConnection(conn) {
            conn.apply {
                requestMethod = "POST"
                connectTimeout = 10000
                readTimeout = 20000
                doOutput = true
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Accept-Language", AppI18n.activeLocale.code)
                setRequestProperty("Authorization", "Bearer ${session.accessToken}")
                setRequestProperty("X-Workspace-Id", session.workspaceId)
                setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            }
            conn.outputStream.use { os ->
                val header = "--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"$filename\"\r\nContent-Type: image/jpeg\r\n\r\n"
                os.write(header.toByteArray(Charsets.UTF_8))
                os.write(safeBytes)
                os.write("\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8))
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() } ?: "{}"
            if (code !in 200..299) {
                throw HttpStatusException(code, AppI18n.s(R.string.net_upload_failed_http, code))
            }
            JSONObject(text).getJSONObject("data").getString("id")
        }
    }

    fun createGradingTask(
        session: AuthSession,
        classId: String,
        examId: String,
        studentId: String,
        fileId: String,
        filename: String,
        answerKey: String = "",
    ): String {
        val body = JSONObject().apply {
            put("class_id", classId)
            put("task_type", "exam_grading")
            put("source_type", "exam")
            put("source_id", examId)
            put("student_id", studentId)
            put("image_filenames", JSONArray().put(filename))
            put(
                "input_payload",
                JSONObject().apply {
                    put("file_id", fileId)
                    if (answerKey.isNotBlank()) put("answer_key", answerKey.trim())
                },
            )
        }
        val resp = requestJson("POST", "${session.serverUrl}/ai/tasks", session.accessToken, session.workspaceId, body.toString())
        return resp.getJSONObject("data").getString("id")
    }

    fun transcribeAudio(session: AuthSession, audioBytes: ByteArray, filename: String): String {
        val boundary = "----TeacherCopilotAsr${System.currentTimeMillis()}"
        val conn = (URL("${session.serverUrl.trimEnd('/')}/ai/asr/transcribe").openConnection() as HttpURLConnection)
        return withTrackedConnection(conn) {
            conn.apply {
                requestMethod = "POST"
                connectTimeout = 10000
                readTimeout = 45000
                doOutput = true
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Accept-Language", AppI18n.activeLocale.code)
                setRequestProperty("Authorization", "Bearer ${session.accessToken}")
                setRequestProperty("X-Workspace-Id", session.workspaceId)
                setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                outputStream.use { out ->
                    val langCode = if (AppI18n.activeLocale == AppLocale.EN) "en" else "zh"
                    val head = buildString {
                        append("--$boundary\r\n")
                        append("Content-Disposition: form-data; name=\"language\"\r\n\r\n$langCode\r\n")
                        append("--$boundary\r\n")
                        append("Content-Disposition: form-data; name=\"file\"; filename=\"$filename\"\r\n")
                        append("Content-Type: audio/mp4\r\n\r\n")
                    }
                    out.write(head.toByteArray(Charsets.UTF_8))
                    out.write(audioBytes)
                    out.write("\r\n--$boundary--\r\n".toByteArray(Charsets.UTF_8))
                }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() } ?: "{}"
            if (code !in 200..299) {
                val serverMsg = runCatching { JSONObject(text).safeStr("message") }.getOrNull()
                throw HttpStatusException(code, serverMsg?.takeIf { it.isNotBlank() } ?: "HTTP $code")
            }
            JSONObject(text).optJSONObject("data")?.safeStr("text", "") ?: ""
        }
    }

    data class QrScanInfoDto(
        val ticket: String,
        val webDeviceName: String,
        val webIp: String,
        val accountName: String,
        val accountUsername: String,
    )

    data class NotificationDto(
        val id: String,
        val category: String,
        val title: String,
        val body: String,
        val isRead: Boolean,
        val createdAt: String,
    )

    data class ClassScheduleItemDto(
        val id: String,
        val weekDay: Int,
        val period: Int,
        val subject: String,
        val teacherName: String,
        val room: String,
    )

    data class ExamStudentScoreDto(
        val studentId: String,
        val studentName: String,
        val studentNo: String,
        val score: Double,
        val comment: String,
    )

    data class ExamSummaryDto(
        val examId: String,
        val title: String,
        val fullScore: Double,
        val count: Int,
        val average: Double,
        val highest: Double,
        val lowest: Double,
        val passRate: Double,
        val excellentRate: Double,
        val items: List<ExamStudentScoreDto>,
        val passScore: Double? = null,
    )

    data class AiConversationSummaryDto(
        val id: String,
        val title: String,
        val skillName: String,
        val updatedAt: String,
    )

    internal fun requestJson(
        method: String,
        urlStr: String,
        token: String?,
        workspaceId: String?,
        jsonBody: String?,
        extraHeaders: Map<String, String> = emptyMap(),
    ): JSONObject = executeRequestJson(method, urlStr, token, workspaceId, jsonBody, extraHeaders, allowCryptoRetry = true)

    private fun executeRequestJson(
        method: String,
        urlStr: String,
        token: String?,
        workspaceId: String?,
        jsonBody: String?,
        extraHeaders: Map<String, String>,
        allowCryptoRetry: Boolean,
    ): JSONObject {
        if (ActiveHttpConnectionRegistry.isCurrentThreadCancelled()) throw InterruptedIOException("Cancelled")
        val requestStartedAtMs = System.currentTimeMillis()
        val (baseUrl, canonicalPath) = AesTransportCrypto.parseBaseAndPath(urlStr)
        val prepared = AesTransportCrypto.prepareRequest(baseUrl, canonicalPath, method, jsonBody)
        if (ActiveHttpConnectionRegistry.isCurrentThreadCancelled()) throw InterruptedIOException("Cancelled")
        val conn = (URL(urlStr).openConnection() as HttpURLConnection)
        var shouldRetryWithFreshKey = false
        var shouldRetryEncryptionRequired = false
        val result = withTrackedConnection(conn) {
            conn.apply {
                requestMethod = method
                connectTimeout = 8000
                readTimeout = 20000
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Accept-Language", AppI18n.activeLocale.code)
                if (token != null) setRequestProperty("Authorization", "Bearer $token")
                if (!workspaceId.isNullOrBlank()) setRequestProperty("X-Workspace-Id", workspaceId)
                extraHeaders.forEach { (k, v) -> setRequestProperty(k, v) }
                prepared.headers.forEach { (k, v) -> setRequestProperty(k, v) }
                if (prepared.body != null) {
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json; charset=utf-8")
                    outputStream.use { it.write(prepared.body.toByteArray(Charsets.UTF_8)) }
                }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val rawText = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() } ?: "{}"
            val responseText = if (AesTransportCrypto.isEncryptedResponseHeader(conn.getHeaderField(AesTransportCrypto.HEADER_ENCRYPTED))) {
                val decryptKey = prepared.session?.aesKey ?: AesTransportCrypto.getCachedSession(baseUrl)?.aesKey
                if (decryptKey != null && decryptKey.size == 32) {
                    AesTransportCrypto.decryptJson(rawText, decryptKey)
                } else {
                    rawText
                }
            } else {
                rawText
            }
            val parsedJson = runCatching { JSONObject(responseText) }.getOrNull()
            val errorCode = parsedJson?.safeStr("code").orEmpty()
            if (allowCryptoRetry && (code == 428 || errorCode == AesTransportCrypto.CODE_KEY_EXPIRED)) {
                shouldRetryWithFreshKey = true
                null
            } else if (allowCryptoRetry && code == 400 && errorCode == AesTransportCrypto.CODE_ENCRYPTION_REQUIRED) {
                shouldRetryEncryptionRequired = true
                null
            } else {
                if (code !in 200..299) {
                    val serverMsg = parsedJson?.safeStr("message")
                    throw HttpStatusException(code, serverMsg?.takeIf { it.isNotBlank() } ?: "HTTP $code")
                }
                parsedJson ?: JSONObject(responseText)
            }
        }
        if (shouldRetryWithFreshKey || shouldRetryEncryptionRequired) {
            val failedKeyId = prepared.session?.keyId
            AesTransportCrypto.getOrEstablishSession(
                baseUrl = baseUrl,
                forceRefresh = true,
                failedKeyId = failedKeyId,
                requestStartedAtMs = requestStartedAtMs,
                clearCooldown = shouldRetryEncryptionRequired,
            )
            return executeRequestJson(method, urlStr, token, workspaceId, jsonBody, extraHeaders, allowCryptoRetry = false)
        }
        return result ?: JSONObject()
    }
}
