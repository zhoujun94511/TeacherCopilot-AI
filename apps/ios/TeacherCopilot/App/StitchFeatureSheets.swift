#if canImport(SwiftUI)
import SwiftUI
import TeacherCopilotCore

struct IOSTodayScheduleSlot: Identifiable, Sendable {
    let id: String
    let classId: String
    let className: String
    let period: Int
    let subject: String
    let room: String
}

struct IOSDashboardOverview: Sendable {
    let pendingLeaves: Int
    let pendingAiReviews: Int
    let todaySchedules: [IOSTodayScheduleSlot]
}

struct IOSGuardianContact: Identifiable, Sendable {
    let id: String
    let name: String
    let relation: String
    let phone: String
    let wechat: String
    let isPrimary: Bool

    init(
        id: String = UUID().uuidString,
        name: String,
        relation: String,
        phone: String,
        wechat: String = "",
        isPrimary: Bool = false
    ) {
        self.id = id
        self.name = name
        self.relation = relation
        self.phone = phone
        self.wechat = wechat
        self.isPrimary = isPrimary
    }
}

struct IOSScoreTrendPoint: Identifiable, Sendable {
    let id = UUID()
    let examTitle: String
    let score: Double?
    let fullScore: Double
}

struct IOSAttendanceSummary: Sendable {
    let present: Int
    let absent: Int
    let late: Int
    let leave: Int
    let earlyLeave: Int

    static let empty = IOSAttendanceSummary(present: 0, absent: 0, late: 0, leave: 0, earlyLeave: 0)
    var total: Int { present + absent + late + leave + earlyLeave }
}

struct IOSStudentLeaveItem: Identifiable, Sendable {
    let id: String
    let leaveType: String
    let status: String
    let reason: String
    let startAt: String
    let endAt: String
}

struct IOSStudentPointItem: Identifiable, Sendable {
    let id: String
    let delta: Int
    let reason: String
    let isVoided: Bool
    let createdAt: String
}

struct IOSCommunicationItem: Identifiable, Sendable {
    let id: String
    let channel: String
    let content: String
    let outcome: String
    let communicatedAt: String
}

struct IOSStudentProfile: Sendable {
    let studentId: String
    let name: String
    let studentNo: String
    let pointsTotal: Int
    let guardians: [IOSGuardianContact]
    let scoreTrends: [IOSScoreTrendPoint]
    let attendanceSummary: IOSAttendanceSummary
    let leaves: [IOSStudentLeaveItem]
    let pointRecords: [IOSStudentPointItem]
    let communications: [IOSCommunicationItem]
}

struct IOSHomeworkItem: Identifiable, Sendable {
    let id: String
    let title: String
    let subject: String
    let status: String
    let content: String
    let dueAt: String?

    init(
        id: String,
        title: String,
        subject: String,
        status: String,
        content: String = "",
        dueAt: String? = nil
    ) {
        self.id = id
        self.title = title
        self.subject = subject
        self.status = status
        self.content = content
        self.dueAt = dueAt
    }
}

struct IOSHomeworkRemindResult: Identifiable, Sendable {
    let id = UUID()
    let unsubmittedCount: Int
    let unsubmittedStudents: [String]
    let draftNotice: String
}

struct IOSSyncConflictItem: Identifiable, Sendable {
    let id: String
    let entityId: String
    let entityType: String
    let conflictType: String
    let serverVersion: Int
    let localSummary: String
    let serverSummary: String
    let operationId: String
    let localSessionId: String
    let localStudentId: String
    let localTaskId: String

    init(
        id: String,
        entityId: String,
        entityType: String,
        conflictType: String,
        serverVersion: Int,
        localSummary: String,
        serverSummary: String,
        operationId: String = "",
        localSessionId: String = "",
        localStudentId: String = "",
        localTaskId: String = ""
    ) {
        self.id = id
        self.entityId = entityId
        self.entityType = entityType
        self.conflictType = conflictType
        self.serverVersion = serverVersion
        self.localSummary = localSummary
        self.serverSummary = serverSummary
        self.operationId = operationId
        self.localSessionId = localSessionId
        self.localStudentId = localStudentId
        self.localTaskId = localTaskId
    }
}

struct IOSGradingQuestion: Identifiable, Sendable {
    let id = UUID()
    let questionNo: String
    let question: String
    var score: Double
    let maxScore: Double
    let studentAnswer: String
    let referenceAnswer: String
    let result: String
    let reason: String
    let confidence: Double
    let mathVerify: String?
    let cropDataUrl: String?

    init(
        questionNo: String,
        question: String = "",
        score: Double,
        maxScore: Double,
        studentAnswer: String,
        referenceAnswer: String,
        result: String = "unknown",
        reason: String,
        confidence: Double,
        mathVerify: String? = nil,
        cropDataUrl: String? = nil
    ) {
        self.questionNo = questionNo
        self.question = question
        self.score = score
        self.maxScore = maxScore
        self.studentAnswer = studentAnswer
        self.referenceAnswer = referenceAnswer
        self.result = result
        self.reason = reason
        self.confidence = confidence
        self.mathVerify = mathVerify
        self.cropDataUrl = cropDataUrl
    }
}

struct IOSGradingTaskLog: Identifiable, Sendable {
    let id = UUID()
    let stage: String
    let level: String
    let message: String
    let createdAt: String
}

struct IOSGradingReviewDetail: Sendable {
    let classId: String?
    let fileId: String?
    let questions: [IOSGradingQuestion]
    let overallComment: String
    let studentId: String?
    let studentName: String?
    let ocrWarnings: [String]
    let logs: [IOSGradingTaskLog]
}

func localizedSyncFieldValue(_ value: String) -> String {
    switch value.lowercased() {
    case "present": return L10n("attendance.full.present")
    case "late": return L10n("attendance.full.late")
    case "leave": return L10n("attendance.full.leave")
    case "early_leave": return L10n("attendance.full.early_leave")
    case "absent": return L10n("attendance.full.absent")
    case "locked": return L10n("sync.status.locked")
    case "open": return L10n("sync.status.open")
    case "submitted": return L10n("sync.status.submitted")
    case "passed": return L10n("recitation.passed")
    case "needs_retry": return L10n("recitation.retry")
    case "pending": return L10n("recitation.pending")
    default: return value
    }
}

private func formatSyncPayloadSummary(_ raw: Any?) -> String {
    guard let raw, !(raw is NSNull) else { return "—" }
    if let str = raw as? String {
        let trimmed = str.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? "—" : trimmed
    }
    guard let dict = raw as? [String: Any], !dict.isEmpty else { return "—" }
    var parts: [String] = []
    if let st = dict["status"] as? String, !st.isEmpty {
        parts.append("\(L10n("sync.field.status")): \(localizedSyncFieldValue(st))")
    }
    if let period = dict["period_label"] as? String, !period.isEmpty {
        parts.append("\(L10n("sync.field.period")): \(period)")
    }
    if let dateStr = dict["session_date"] as? String, !dateStr.isEmpty {
        parts.append("\(L10n("sync.field.date")): \(dateStr)")
    }
    if let delta = dict["delta"] as? NSNumber {
        let val = delta.intValue
        parts.append("\(L10n("sync.field.delta")): \(val > 0 ? "+\(val)" : "\(val)")")
    }
    if let reason = dict["reason"] as? String, !reason.isEmpty {
        parts.append("\(L10n("sync.field.reason")): \(reason)")
    }
    if let note = (dict["note"] as? String) ?? (dict["remark"] as? String), !note.isEmpty {
        parts.append("\(L10n("sync.field.note")): \(note)")
    }
    if let deletedAt = dict["deleted_at"] as? String, !deletedAt.isEmpty {
        parts.append("\(L10n("sync.field.deleted")): \(String(deletedAt.prefix(16)).replacingOccurrences(of: "T", with: " "))")
    }
    if parts.isEmpty {
        let ignored: Set<String> = ["class_id", "session_id", "student_id", "task_id", "version"]
        for key in dict.keys.sorted() where !ignored.contains(key) {
            guard let val = dict[key], !(val is NSNull) else { continue }
            let valStr = String(describing: val).trimmingCharacters(in: .whitespacesAndNewlines)
            if !valStr.isEmpty {
                parts.append("\(key): \(valStr)")
            }
        }
    }
    if parts.isEmpty, let ver = dict["version"] as? NSNumber {
        parts.append("v\(ver.intValue)")
    }
    return parts.isEmpty ? "—" : parts.joined(separator: " · ")
}

extension LiveIOSClient {
    static func fetchDashboardOverview(session: LiveSessionInfo, classId: String? = nil) async throws -> IOSDashboardOverview {
        let qs = (classId?.isEmpty == false) ? "?class_id=\(classId!)" : ""
        guard let url = URL(string: "\(session.serverURL)/dashboard/summary\(qs)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let schedArr = d["today_schedules"] as? [[String: Any]] ?? []
        let schedules = schedArr.map { o in
            IOSTodayScheduleSlot(
                id: o["id"] as? String ?? UUID().uuidString,
                classId: o["class_id"] as? String ?? "",
                className: o["class_name"] as? String ?? "",
                period: o["period"] as? Int ?? 1,
                subject: o["subject"] as? String ?? "",
                room: o["room"] as? String ?? ""
            )
        }
        return IOSDashboardOverview(
            pendingLeaves: d["pending_leaves"] as? Int ?? 0,
            pendingAiReviews: d["pending_ai_review_count"] as? Int ?? 0,
            todaySchedules: schedules
        )
    }

    static func rejectLeave(session: LiveSessionInfo, leaveId: String, reason: String = "") async throws {
        guard let url = URL(string: "\(session.serverURL)/leaves/\(leaveId)/reject") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["reason": reason])
        _ = try await authorizedData(for: req, session: session)
    }

    static func addGuardian(
        session: LiveSessionInfo,
        studentId: String,
        name: String,
        relation: String,
        phone: String,
        wechat: String = "",
        isPrimary: Bool = false
    ) async throws {
        guard let url = URL(string: "\(session.serverURL)/students/\(studentId)/guardians") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [
            "name": name.trimmingCharacters(in: .whitespacesAndNewlines),
            "relation": relation.trimmingCharacters(in: .whitespacesAndNewlines),
            "is_primary": isPrimary,
        ]
        let trimmedPhone = phone.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedPhone.isEmpty { body["phone"] = trimmedPhone }
        let trimmedWechat = wechat.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedWechat.isEmpty { body["wechat"] = trimmedWechat }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        _ = try await authorizedData(for: req, session: session)
    }

    static func fetchStudentProfile(session: LiveSessionInfo, studentId: String) async throws -> IOSStudentProfile {
        guard let url = URL(string: "\(session.serverURL)/students/\(studentId)/profile") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let stu = d["student"] as? [String: Any] ?? [:]
        let gArr = d["guardians"] as? [[String: Any]] ?? []
        let guardians = gArr.map { g in
            IOSGuardianContact(
                id: g["id"] as? String ?? UUID().uuidString,
                name: g["name"] as? String ?? "",
                relation: g["relation"] as? String ?? "",
                phone: g["phone"] as? String ?? "",
                wechat: g["wechat"] as? String ?? "",
                isPrimary: g["is_primary"] as? Bool ?? false
            )
        }
        let tArr = d["score_trends"] as? [[String: Any]] ?? []
        let trends = tArr.map { t in
            IOSScoreTrendPoint(
                examTitle: t["exam_title"] as? String ?? "",
                score: (t["score"] as? NSNumber)?.doubleValue,
                fullScore: (t["full_score"] as? NSNumber)?.doubleValue ?? 100
            )
        }
        let attDict = d["attendance_summary"] as? [String: Any] ?? [:]
        let attSummary = IOSAttendanceSummary(
            present: attDict["present"] as? Int ?? 0,
            absent: attDict["absent"] as? Int ?? 0,
            late: attDict["late"] as? Int ?? 0,
            leave: attDict["leave"] as? Int ?? 0,
            earlyLeave: attDict["early_leave"] as? Int ?? 0
        )
        let leaveArr = d["leaves"] as? [[String: Any]] ?? []
        let leaves = leaveArr.compactMap { lv -> IOSStudentLeaveItem? in
            guard let id = lv["id"] as? String else { return nil }
            return IOSStudentLeaveItem(
                id: id,
                leaveType: lv["leave_type"] as? String ?? "sick",
                status: lv["status"] as? String ?? "pending",
                reason: lv["reason"] as? String ?? "",
                startAt: lv["start_at"] as? String ?? "",
                endAt: lv["end_at"] as? String ?? ""
            )
        }
        let pointArr = d["point_records"] as? [[String: Any]] ?? []
        let pointRecords = pointArr.compactMap { p -> IOSStudentPointItem? in
            guard let id = p["id"] as? String else { return nil }
            return IOSStudentPointItem(
                id: id,
                delta: p["delta"] as? Int ?? 0,
                reason: p["reason"] as? String ?? "",
                isVoided: p["is_voided"] as? Bool ?? false,
                createdAt: p["created_at"] as? String ?? ""
            )
        }
        let commArr = d["communications"] as? [[String: Any]] ?? []
        let communications = commArr.compactMap { c -> IOSCommunicationItem? in
            guard let id = c["id"] as? String else { return nil }
            return IOSCommunicationItem(
                id: id,
                channel: c["channel"] as? String ?? "",
                content: (c["content"] as? String) ?? (c["summary"] as? String) ?? "",
                outcome: (c["outcome"] as? String) ?? (c["result"] as? String) ?? "",
                communicatedAt: c["communicated_at"] as? String ?? ""
            )
        }
        return IOSStudentProfile(
            studentId: stu["id"] as? String ?? studentId,
            name: stu["name"] as? String ?? "",
            studentNo: stu["student_no"] as? String ?? "",
            pointsTotal: d["points_total"] as? Int ?? 0,
            guardians: guardians,
            scoreTrends: trends,
            attendanceSummary: attSummary,
            leaves: leaves,
            pointRecords: pointRecords,
            communications: communications
        )
    }

    static func fetchHomeworks(session: LiveSessionInfo, classId: String) async throws -> [IOSHomeworkItem] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/homeworks") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return IOSHomeworkItem(
                id: id,
                title: o["title"] as? String ?? "",
                subject: o["subject"] as? String ?? "",
                status: o["status"] as? String ?? "",
                content: o["content"] as? String ?? "",
                dueAt: o["due_at"] as? String
            )
        }
    }

    static func remindHomework(session: LiveSessionInfo, homeworkId: String) async throws -> IOSHomeworkRemindResult {
        guard let url = URL(string: "\(session.serverURL)/homeworks/\(homeworkId)/remind") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let unsubmittedArr = d["unsubmitted_students"] as? [[String: Any]] ?? []
        let names = unsubmittedArr.compactMap { ($0["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        return IOSHomeworkRemindResult(
            unsubmittedCount: d["unsubmitted_count"] as? Int ?? names.count,
            unsubmittedStudents: names,
            draftNotice: d["draft_notice"] as? String ?? ""
        )
    }

    static func fetchSyncConflicts(session: LiveSessionInfo) async throws -> [IOSSyncConflictItem] {
        guard let url = URL(string: "\(session.serverURL)/sync/conflicts?status=open") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            let localObj = o["local_payload"] as? [String: Any]
            return IOSSyncConflictItem(
                id: id,
                entityId: o["entity_id"] as? String ?? "",
                entityType: o["entity_type"] as? String ?? "",
                conflictType: o["conflict_type"] as? String ?? "",
                serverVersion: o["server_version"] as? Int ?? 1,
                localSummary: formatSyncPayloadSummary(o["local_payload"]),
                serverSummary: formatSyncPayloadSummary(o["server_payload"]),
                operationId: o["operation_id"] as? String ?? "",
                localSessionId: localObj?["session_id"] as? String ?? "",
                localStudentId: localObj?["student_id"] as? String ?? "",
                localTaskId: localObj?["task_id"] as? String ?? ""
            )
        }
    }

    static func resolveSyncConflict(session: LiveSessionInfo, conflictId: String, strategy: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/sync/resolve-conflict") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "conflict_id": conflictId,
            "strategy": strategy,
            "note": "Resolved on iOS",
        ])
        _ = try await authorizedData(for: req, session: session)
    }

    static func fetchGradingReviewDetail(session: LiveSessionInfo, taskId: String) async throws -> IOSGradingReviewDetail {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/\(taskId)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let res = d["result"] as? [String: Any] ?? [:]
        let editedOut = res["teacher_edited_output"] as? [String: Any]
        let rawOut = res["raw_ai_output"] as? [String: Any]
        let out = editedOut ?? rawOut ?? [:]
        let arr = out["questions"] as? [[String: Any]] ?? []
        let questions: [IOSGradingQuestion] = arr.enumerated().map { idx, q in
            let qNo = (q["no"] as? String)
                ?? (q["question_no"] as? String)
                ?? (q["no"].map { "\($0)" })
                ?? "\(idx + 1)"
            let rawConf = (q["confidence"] as? NSNumber)?.doubleValue ?? 100.0
            let normConf = TCGradingHelpers.normalizeConfidence(rawConf)
            return IOSGradingQuestion(
                questionNo: qNo,
                question: q["question"] as? String ?? "",
                score: (q["score"] as? NSNumber)?.doubleValue ?? 0,
                maxScore: (q["full_score"] as? NSNumber)?.doubleValue
                    ?? (q["max_score"] as? NSNumber)?.doubleValue
                    ?? 10,
                studentAnswer: q["student_answer"] as? String ?? "",
                referenceAnswer: (q["standard_answer"] as? String) ?? (q["reference_answer"] as? String) ?? "",
                result: (q["result"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "unknown",
                reason: (q["comment"] as? String) ?? (q["reason"] as? String) ?? "",
                confidence: normConf,
                mathVerify: (q["math_verify"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                cropDataUrl: (q["crop_data_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            )
        }
        let comment = (editedOut?["overall_comment"] as? String)
            ?? (res["overall_comment"] as? String)
            ?? (rawOut?["overall_comment"] as? String)
            ?? ""
        let cid = (d["class_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let fid = (d["file_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? (rawOut?["file_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let sid = (d["student_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let sname = (d["student_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let ocrDict = rawOut?["ocr"] as? [String: Any]
        let ocrQuality = ocrDict?["quality"] as? [String: Any]
        let rawWarnings = ocrQuality?["warnings"] as? [Any] ?? []
        let ocrWarnings = rawWarnings.map { String(describing: $0).trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        let rawLogs = d["logs"] as? [[String: Any]] ?? []
        let logs = rawLogs.map { lg in
            IOSGradingTaskLog(
                stage: lg["stage"] as? String ?? "",
                level: lg["level"] as? String ?? "info",
                message: lg["message"] as? String ?? "",
                createdAt: lg["created_at"] as? String ?? ""
            )
        }
        return IOSGradingReviewDetail(
            classId: cid,
            fileId: fid,
            questions: questions,
            overallComment: comment,
            studentId: sid,
            studentName: sname,
            ocrWarnings: ocrWarnings,
            logs: logs
        )
    }

    static func saveGradingReview(
        session: LiveSessionInfo,
        taskId: String,
        questions: [IOSGradingQuestion],
        overallComment: String,
        fallbackTotalScore: Double? = nil
    ) async throws {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/\(taskId)/review") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let total = questions.isEmpty ? (fallbackTotalScore ?? 0.0) : questions.reduce(0.0) { $0 + $1.score }
        let qPayload: [[String: Any]] = questions.map { q in
            var entry: [String: Any] = [
                "no": q.questionNo,
                "question": q.question,
                "score": q.score,
                "full_score": q.maxScore,
                "student_answer": q.studentAnswer,
                "standard_answer": q.referenceAnswer,
                "result": q.result,
                "comment": q.reason,
                "confidence": Int(round(q.confidence * 100)),
            ]
            if let mv = q.mathVerify, !mv.isEmpty {
                entry["math_verify"] = mv
            }
            return entry
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "total_score": total,
            "overall_comment": overallComment,
            "questions": qPayload,
        ])
        let (_, resp) = try await authorizedData(for: req, session: session)
        if let http = resp as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            throw URLError(http.statusCode == 401 ? .userAuthenticationRequired : .badServerResponse)
        }
    }
}
#endif
