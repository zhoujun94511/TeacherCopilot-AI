package com.teachercopilot.app

import org.json.JSONArray
import org.json.JSONObject

data class AiTaskStageLogDto(
    val stage: String,
    val level: String,
    val message: String,
    val createdAt: String,
)

data class AiTaskDetailPayload(
    val task: AiGradingTaskSummary,
    val questions: List<GradingQuestionDto>,
    val fileId: String? = null,
    val ocrWarnings: List<String> = emptyList(),
    val logs: List<AiTaskStageLogDto> = emptyList(),
)

internal fun normalizeGradingConfidence(rawConf: Double): Double =
    if (rawConf >= 1.0) (rawConf / 100.0).coerceIn(0.0, 1.0) else rawConf.coerceIn(0.0, 1.0)

internal fun parseGradingQuestionsFromOutput(output: JSONObject?): List<GradingQuestionDto> {
    val arr = output?.optJSONArray("questions") ?: return emptyList()
    return buildList {
        for (i in 0 until arr.length()) {
            val q = arr.getJSONObject(i)
            val qNo = q.safeStr("no", "").ifBlank { q.safeStr("question_no", "${i + 1}") }
            val rawMax = if (q.has("full_score")) q.optDouble("full_score", 10.0) else q.optDouble("max_score", 10.0)
            val refAns = q.safeStr("standard_answer", "").ifBlank { q.safeStr("reference_answer", "") }
            val comment = q.safeStr("comment", "").ifBlank { q.safeStr("reason", "") }
            val normConf = if (q.has("confidence") && !q.isNull("confidence")) {
                normalizeGradingConfidence(q.optDouble("confidence", 100.0))
            } else {
                1.0
            }
            val mathVerifyRaw = if (q.has("math_verify") && !q.isNull("math_verify")) {
                q.opt("math_verify")?.toString()
            } else {
                null
            }
            add(
                GradingQuestionDto(
                    questionNo = qNo,
                    score = q.optDouble("score", 0.0),
                    maxScore = rawMax,
                    studentAnswer = q.safeStr("student_answer", ""),
                    referenceAnswer = refAns,
                    reason = comment,
                    confidence = normConf,
                    question = q.safeStr("question", ""),
                    result = q.safeStr("result", ""),
                    mathVerifyJson = mathVerifyRaw,
                    cropDataUrl = q.safeStr("crop_data_url", ""),
                ),
            )
        }
    }
}

internal fun resolveAiGradingTaskTitle(
    obj: JSONObject,
    existingTitle: String? = null,
    defaultTitle: String = AppI18n.s(R.string.net_exam_grading),
): String {
    val sourceType = obj.safeStr("source_type")
    val examTitle = obj.safeStr("exam_title")
    val homeworkTitle = obj.safeStr("homework_title")
    val primary = if (sourceType.equals("homework", ignoreCase = true)) {
        homeworkTitle.ifBlank { examTitle }
    } else {
        examTitle.ifBlank { homeworkTitle }
    }
    return primary.ifBlank { existingTitle?.takeIf { it.isNotBlank() } ?: defaultTitle }
}

fun LiveBackendClient.listAiTasks(session: AuthSession): List<AiGradingTaskSummary> {
    val resp = requestJson("GET", "${session.serverUrl}/ai/tasks", session.accessToken, session.workspaceId, null)
    val items = resp.getJSONObject("data").getJSONArray("items")
    val out = mutableListOf<AiGradingTaskSummary>()
    for (i in 0 until items.length()) {
        val obj = items.getJSONObject(i)
        val clsId = obj.safeStr("class_id").takeIf { it.isNotBlank() }
        val stuId = obj.safeStr("student_id").takeIf { it.isNotBlank() }
        val lowConf = obj.optInt("low_confidence_count", 0)
        val rawTier = obj.safeStr("triage_tier").takeIf { it.isNotBlank() }
            ?: if (stuId != null && lowConf == 0) "green" else "yellow"
        out.add(
            AiGradingTaskSummary(
                id = obj.getString("id"),
                examTitle = resolveAiGradingTaskTitle(obj),
                studentName = obj.safeStr("student_name", "").ifBlank {
                    if (stuId == null) AppI18n.s(R.string.grading_unassigned_student) else AppI18n.s(R.string.net_student)
                },
                status = obj.safeStr("status", "queued"),
                totalScore = if (obj.isNull("total_score")) null else obj.optDouble("total_score"),
                fullScore = if (obj.isNull("full_score")) null else obj.optDouble("full_score"),
                lowConfidenceCount = lowConf,
                classId = clsId,
                studentId = stuId,
                triageTier = rawTier,
                hasQualityWarning = obj.optBoolean("has_quality_warning", false),
                errorMessage = obj.safeStr("error_message").takeIf { it.isNotBlank() },
            ),
        )
    }
    return out
}

internal fun resolveGradingReviewTotalScore(
    questions: List<GradingQuestionDto>,
    fallbackTotalScore: Double? = null,
): Double = if (questions.isEmpty()) (fallbackTotalScore ?: 0.0) else questions.sumOf { it.score }

internal fun buildGradingReviewQuestionFields(q: GradingQuestionDto): Map<String, Any> = buildMap {
    put("no", q.questionNo)
    put("score", q.score)
    put("full_score", q.maxScore)
    put("student_answer", q.studentAnswer)
    put("standard_answer", q.referenceAnswer)
    put("comment", q.reason)
    put("confidence", kotlin.math.round(q.confidence * 100).toInt())
    if (q.question.isNotBlank()) put("question", q.question)
    if (q.result.isNotBlank()) put("result", q.result)
    if (!q.mathVerifyJson.isNullOrBlank()) {
        val mvObj = runCatching { JSONObject(q.mathVerifyJson) }.getOrNull()
        if (mvObj != null) put("math_verify", mvObj) else put("math_verify", q.mathVerifyJson)
    }
}

internal fun buildGradingReviewRequestBody(
    questions: List<GradingQuestionDto>,
    overallComment: String? = null,
    fallbackTotalScore: Double? = null,
): JSONObject {
    val qArr = JSONArray()
    questions.forEach { q ->
        val obj = JSONObject()
        buildGradingReviewQuestionFields(q).forEach { (k, v) -> obj.put(k, v) }
        qArr.put(obj)
    }
    val total = resolveGradingReviewTotalScore(questions, fallbackTotalScore)
    return JSONObject().apply {
        put("total_score", total)
        put("questions", qArr)
        if (overallComment != null) {
            put("overall_comment", overallComment)
        }
    }
}

fun LiveBackendClient.saveGradingReview(
    session: AuthSession,
    taskId: String,
    questions: List<GradingQuestionDto>,
    overallComment: String? = null,
    fallbackTotalScore: Double? = null,
) {
    val body = buildGradingReviewRequestBody(questions, overallComment, fallbackTotalScore)
    requestJson("PUT", "${session.serverUrl}/ai/tasks/$taskId/review", session.accessToken, session.workspaceId, body.toString())
}

fun LiveBackendClient.adoptGradingTask(session: AuthSession, taskId: String): Double {
    val resp = requestJson("POST", "${session.serverUrl}/ai/tasks/$taskId/adopt", session.accessToken, session.workspaceId, "{}")
    return resp.getJSONObject("data").optDouble("adopted_score", 0.0)
}

fun LiveBackendClient.batchAdoptGreenTasks(session: AuthSession): Int {
    val body = JSONObject().apply { put("only_green", true) }
    val resp = requestJson("POST", "${session.serverUrl}/ai/tasks/batch-adopt", session.accessToken, session.workspaceId, body.toString())
    return resp.getJSONObject("data").optInt("adopted_count", 0)
}

fun LiveBackendClient.fetchAiTaskDetail(
    session: AuthSession,
    taskId: String,
    existingTask: AiGradingTaskSummary? = null,
): Pair<AiGradingTaskSummary, List<GradingQuestionDto>> {
    val payload = fetchGradingTaskDetail(session, taskId, existingTask)
    return payload.task to payload.questions
}

fun LiveBackendClient.fetchGradingTaskDetail(
    session: AuthSession,
    taskId: String,
    existingTask: AiGradingTaskSummary? = null,
): AiTaskDetailPayload {
    val resp = requestJson("GET", "${session.serverUrl.trimEnd('/')}/ai/tasks/$taskId", session.accessToken, session.workspaceId, null)
    val data = resp.getJSONObject("data")
    val result = data.optJSONObject("result")
    val rawOutput = result?.optJSONObject("raw_ai_output")
    val output = result?.optJSONObject("teacher_edited_output") ?: rawOutput
    val questions = parseGradingQuestionsFromOutput(output)

    val parsedClassId = data.safeStr("class_id").takeIf { it.isNotBlank() } ?: existingTask?.classId
    val parsedStudentId = data.safeStr("student_id").takeIf { it.isNotBlank() } ?: existingTask?.studentId
    val parsedStudentName = data.safeStr("student_name").takeIf { it.isNotBlank() }
        ?: existingTask?.studentName?.takeIf { it.isNotBlank() }
        ?: if (parsedStudentId == null) AppI18n.s(R.string.grading_unassigned_student) else AppI18n.s(R.string.net_student)
    val totalScore = if (result != null && !result.isNull("total_score")) result.optDouble("total_score") else existingTask?.totalScore
    val fullScore = if (result != null && !result.isNull("full_score")) result.optDouble("full_score") else existingTask?.fullScore
    val lowConf = result?.optInt("low_confidence_count", existingTask?.lowConfidenceCount ?: 0)
        ?: existingTask?.lowConfidenceCount ?: 0
    val status = data.safeStr("status", existingTask?.status ?: "review_required")
    val triageTier = data.safeStr("triage_tier").takeIf { it.isNotBlank() }
        ?: existingTask?.triageTier
        ?: if (parsedStudentId == null || lowConf > 0) "yellow" else "green"
    val parsedOverallComment = output?.safeStr("overall_comment")?.takeIf { it.isNotBlank() }
        ?: result?.safeStr("overall_comment")?.takeIf { it.isNotBlank() }
        ?: data.safeStr("overall_comment").takeIf { it.isNotBlank() }
        ?: existingTask?.overallComment.orEmpty()
    val summary = AiGradingTaskSummary(
        id = data.safeStr("id", taskId),
        examTitle = resolveAiGradingTaskTitle(data, existingTask?.examTitle),
        studentName = parsedStudentName,
        status = status,
        totalScore = totalScore,
        fullScore = fullScore,
        lowConfidenceCount = lowConf,
        classId = parsedClassId,
        studentId = parsedStudentId,
        triageTier = triageTier,
        hasQualityWarning = data.optBoolean("has_quality_warning", existingTask?.hasQualityWarning ?: false),
        errorMessage = data.safeStr("error_message").takeIf { it.isNotBlank() } ?: existingTask?.errorMessage,
        overallComment = parsedOverallComment,
    )
    val fileId = data.safeStr("file_id").takeIf { it.isNotBlank() }
    val ocrWarnings = extractOcrWarnings(rawOutput?.optJSONObject("ocr"))
    val logsArr = data.optJSONArray("logs") ?: JSONArray()
    val logs = buildList {
        for (i in 0 until logsArr.length()) {
            val lg = logsArr.optJSONObject(i) ?: continue
            add(
                AiTaskStageLogDto(
                    stage = lg.safeStr("stage"),
                    level = lg.safeStr("level", "info"),
                    message = lg.safeStr("message"),
                    createdAt = lg.safeStr("created_at"),
                ),
            )
        }
    }
    return AiTaskDetailPayload(
        task = summary,
        questions = questions,
        fileId = fileId,
        ocrWarnings = ocrWarnings,
        logs = logs,
    )
}

private fun extractOcrWarnings(ocr: JSONObject?): List<String> {
    if (ocr == null) return emptyList()
    val out = mutableListOf<String>()
    fun collect(arr: JSONArray?) {
        if (arr == null) return
        for (i in 0 until arr.length()) {
            if (arr.isNull(i)) continue
            val item = arr.optString(i, "").trim()
            if (item.isNotEmpty() && item !in out) out.add(item)
        }
    }
    collect(ocr.optJSONObject("quality")?.optJSONArray("warnings"))
    collect(ocr.optJSONArray("warnings"))
    val ocrErr = ocr.safeStr("error").trim()
    if (ocrErr.isNotEmpty() && ocrErr !in out) out.add(ocrErr)
    return out
}

fun LiveBackendClient.assignTaskStudent(
    session: AuthSession,
    taskId: String,
    studentId: String,
): Pair<String, String> {
    val body = JSONObject().apply { put("student_id", studentId) }
    val resp = requestJson(
        method = "PATCH",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/tasks/$taskId/assign-student",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = body.toString(),
    )
    val data = resp.optJSONObject("data") ?: JSONObject()
    return data.safeStr("student_id", studentId) to data.safeStr("student_name")
}

fun LiveBackendClient.retryAiTask(session: AuthSession, taskId: String) {
    requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/tasks/$taskId/retry",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = "{}",
    )
}

fun LiveBackendClient.createAiConversation(
    session: AuthSession,
    prompt: String,
    classId: String? = null,
    skillName: String = "lesson-planning",
): String {
    val createBody = JSONObject().apply {
        put("skill_name", skillName)
        put("title", prompt.ifBlank { AppI18n.s(R.string.net_image_analysis) }.take(24))
        if (!classId.isNullOrBlank()) put("class_id", classId)
    }
    val created = requestJson(
        method = "POST",
        urlStr = "${session.serverUrl.trimEnd('/')}/ai/conversations",
        token = session.accessToken,
        workspaceId = session.workspaceId,
        jsonBody = createBody.toString(),
    )
    return created.getJSONObject("data").getString("id")
}

data class GradingQualityCheckDto(
    val status: String,
    val warnings: List<String>,
    val blurScore: Double? = null,
    val brightness: Double? = null,
)

fun LiveBackendClient.checkGradingPhotoQuality(session: AuthSession, fileId: String): GradingQualityCheckDto {
    val body = JSONObject().apply { put("file_id", fileId) }
    val resp = requestJson(
        "POST",
        "${session.serverUrl.trimEnd('/')}/ai/grading/quality-check",
        session.accessToken,
        session.workspaceId,
        body.toString(),
    )
    val data = resp.optJSONObject("data") ?: JSONObject()
    val quality = data.optJSONObject("quality")
    val out = mutableListOf<String>()
    fun collect(arr: JSONArray?) {
        if (arr == null) return
        for (i in 0 until arr.length()) {
            val s = arr.optString(i, "").trim()
            if (s.isNotEmpty() && s !in out) out.add(s)
        }
    }
    collect(quality?.optJSONArray("warnings"))
    collect(data.optJSONArray("warnings"))
    return GradingQualityCheckDto(
        status = data.safeStr("status", "ok"),
        warnings = out,
        blurScore = if (quality != null && !quality.isNull("blur_score")) quality.optDouble("blur_score") else null,
        brightness = if (quality != null && !quality.isNull("brightness")) quality.optDouble("brightness") else null,
    )
}
