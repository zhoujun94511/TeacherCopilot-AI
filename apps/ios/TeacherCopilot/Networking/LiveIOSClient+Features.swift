#if canImport(SwiftUI)
import Foundation
import TeacherCopilotCore

extension LiveIOSClient {
    struct AiSkillDTO: Identifiable, Sendable, Equatable {
        let id: String
        let name: String
        let description: String
        let category: String
    }

    static func listAiSkills(session: LiveSessionInfo) async throws -> [AiSkillDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/skills") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String, !id.isEmpty else { return nil }
            let name = (o["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? id
            return AiSkillDTO(
                id: id,
                name: name,
                description: o["description"] as? String ?? "",
                category: o["category"] as? String ?? ""
            )
        }
    }

    static func cancelGradingTask(session: LiveSessionInfo, taskId: String) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/tasks/\(taskId)/cancel") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

    static func applyAiStudentNote(
        session: LiveSessionInfo,
        conversationId: String,
        classId: String,
        studentId: String,
        content: String
    ) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/conversations/\(conversationId)/apply-action") else {
            throw URLError(.badURL)
        }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "action_type": "update_student_note",
            "class_id": classId,
            "student_id": studentId,
            "content": String(content.prefix(8000)),
        ])
        _ = try await authorizedData(for: req, session: session)
    }

    struct HomeworkSubmissionDTO: Identifiable, Sendable {
        var id: String { studentId }
        let studentId: String
        let studentName: String
        let studentNo: String
        let status: String
        let score: Double?
        let feedback: String
    }

    struct HomeworkStatsDTO: Sendable {
        let total: Int
        let completed: Int
        let pending: Int
        let completionRate: Double
    }

    static func createHomework(
        session: LiveSessionInfo,
        classId: String,
        title: String,
        subject: String,
        content: String?,
        dueAt: Date?
    ) async throws -> String {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/homeworks") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
            "subject": subject.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let content {
            let trimmed = content.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty { body["content"] = trimmed }
        }
        if let dueAt {
            body["due_at"] = TCCachedDateFormatters.isoString(from: dueAt)
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        return ((root["data"] as? [String: Any])?["id"] as? String) ?? ""
    }

    static func listHomeworkSubmissions(
        session: LiveSessionInfo,
        homeworkId: String
    ) async throws -> [HomeworkSubmissionDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/homeworks/\(homeworkId)/submissions") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let sid = o["student_id"] as? String, !sid.isEmpty else { return nil }
            return HomeworkSubmissionDTO(
                studentId: sid,
                studentName: o["student_name"] as? String ?? L10n("feature.student"),
                studentNo: o["student_no"] as? String ?? "",
                status: o["status"] as? String ?? "pending",
                score: (o["score"] as? NSNumber)?.doubleValue,
                feedback: o["feedback"] as? String ?? ""
            )
        }
    }

    static func upsertHomeworkSubmissions(
        session: LiveSessionInfo,
        homeworkId: String,
        submissions: [(studentId: String, status: String)]
    ) async throws {
        guard !submissions.isEmpty else { return }
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/homeworks/\(homeworkId)/submissions") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let arr: [[String: Any]] = submissions.map {
            ["student_id": $0.studentId, "status": $0.status]
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: ["submissions": arr])
        _ = try await authorizedData(for: req, session: session)
    }

    static func getHomeworkStats(
        session: LiveSessionInfo,
        homeworkId: String
    ) async throws -> HomeworkStatsDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/homeworks/\(homeworkId)/stats") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        return HomeworkStatsDTO(
            total: d["total"] as? Int ?? 0,
            completed: d["completed"] as? Int ?? 0,
            pending: d["pending"] as? Int ?? 0,
            completionRate: (d["completion_rate"] as? NSNumber)?.doubleValue ?? 0
        )
    }

    static func createExam(
        session: LiveSessionInfo,
        classId: String,
        title: String,
        subject: String,
        fullScore: Double,
        examDate: String
    ) async throws -> ExamSummaryItem {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/exams") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let safeFull = max(1, fullScore)
        let passScore = min(safeFull, (safeFull * 0.6).rounded())
        let excellentScore = min(safeFull, (safeFull * 0.85).rounded())
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
            "subject": subject.trimmingCharacters(in: .whitespacesAndNewlines),
            "full_score": safeFull,
            "pass_score": passScore,
            "excellent_score": excellentScore,
            "exam_date": examDate,
        ])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        return ExamSummaryItem(
            id: d["id"] as? String ?? UUID().uuidString.lowercased(),
            title: d["title"] as? String ?? title,
            subject: d["subject"] as? String ?? subject,
            fullScore: (d["full_score"] as? NSNumber)?.doubleValue ?? safeFull,
            passScore: (d["pass_score"] as? NSNumber)?.doubleValue ?? passScore
        )
    }

    struct AttendanceSessionDTO: Identifiable, Sendable {
        let id: String
        let classId: String
        let sessionDate: String
        let periodLabel: String
        let status: String
        let submittedAt: String?
        let note: String
        let version: Int
    }

    struct AttendanceRecordDTO: Identifiable, Sendable {
        var id: String { studentId }
        let recordId: String
        let studentId: String
        let studentName: String
        let studentNo: String
        let status: String
        let remark: String
        let version: Int
    }

    static func listAttendanceSessions(
        session: LiveSessionInfo,
        classId: String
    ) async throws -> [AttendanceSessionDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/attendance/sessions") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return AttendanceSessionDTO(
                id: id,
                classId: o["class_id"] as? String ?? classId,
                sessionDate: o["session_date"] as? String ?? "",
                periodLabel: o["period_label"] as? String ?? "",
                status: o["status"] as? String ?? "open",
                submittedAt: o["submitted_at"] as? String,
                note: o["note"] as? String ?? "",
                version: o["version"] as? Int ?? 1
            )
        }
    }

    static func listAttendanceRecords(
        session: LiveSessionInfo,
        sessionId: String
    ) async throws -> [AttendanceRecordDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/attendance/sessions/\(sessionId)/records") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let sid = o["student_id"] as? String else { return nil }
            return AttendanceRecordDTO(
                recordId: o["id"] as? String ?? "",
                studentId: sid,
                studentName: o["student_name"] as? String ?? L10n("feature.student"),
                studentNo: o["student_no"] as? String ?? "",
                status: o["status"] as? String ?? "present",
                remark: o["remark"] as? String ?? "",
                version: o["version"] as? Int ?? 1
            )
        }
    }

    static func upsertAttendanceRecords(
        session: LiveSessionInfo,
        sessionId: String,
        records: [(studentId: String, status: String, remark: String?)]
    ) async throws {
        guard !records.isEmpty else { return }
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/attendance/sessions/\(sessionId)/records") else { throw URLError(.badURL) }
        for start in stride(from: 0, to: records.count, by: 500) {
            let end = min(start + 500, records.count)
            let slice = records[start..<end].map { item -> [String: Any] in
                var dict: [String: Any] = [
                    "student_id": item.studentId,
                    "status": item.status,
                ]
                if let remark = item.remark, !remark.isEmpty {
                    dict["remark"] = remark
                }
                return dict
            }
            var req = makeRequest(url)
            req.httpMethod = "PUT"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
            req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
            req.httpBody = try JSONSerialization.data(withJSONObject: ["records": slice])
            _ = try await authorizedData(for: req, session: session)
        }
    }

    @discardableResult
    static func submitAttendanceSession(
        session: LiveSessionInfo,
        sessionId: String
    ) async throws -> AttendanceSessionDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/attendance/sessions/\(sessionId)/submit") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        return AttendanceSessionDTO(
            id: d["id"] as? String ?? sessionId,
            classId: d["class_id"] as? String ?? "",
            sessionDate: d["session_date"] as? String ?? "",
            periodLabel: d["period_label"] as? String ?? "",
            status: d["status"] as? String ?? "submitted",
            submittedAt: d["submitted_at"] as? String,
            note: d["note"] as? String ?? "",
            version: d["version"] as? Int ?? 1
        )
    }
}
#endif
