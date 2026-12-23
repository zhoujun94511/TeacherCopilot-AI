#if canImport(SwiftUI)
import Foundation
import TeacherCopilotCore

extension LiveIOSClient {
    struct NotificationDTO: Identifiable, Sendable {
        let id: String
        let category: String
        let title: String
        let body: String
        let isRead: Bool
        let createdAt: String
    }

    static func listNotifications(session: LiveSessionInfo) async throws -> [NotificationDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/notifications") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return NotificationDTO(
                id: id,
                category: o["category"] as? String ?? "system",
                title: o["title"] as? String ?? "",
                body: o["body"] as? String ?? "",
                isRead: o["is_read"] as? Bool ?? false,
                createdAt: o["created_at"] as? String ?? ""
            )
        }
    }

    static func markNotificationRead(session: LiveSessionInfo, id: String) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/notifications/\(id)/read") else { return }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

    static func markAllNotificationsRead(session: LiveSessionInfo) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/notifications/read-all") else { return }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

    struct ClassScheduleItemDTO: Identifiable, Sendable {
        let id: String
        let weekDay: Int
        let period: Int
        let subject: String
        let teacherName: String
        let room: String
    }

    static func listClassSchedules(session: LiveSessionInfo, classId: String) async throws -> [ClassScheduleItemDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/schedules") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return ClassScheduleItemDTO(
                id: id,
                weekDay: o["week_day"] as? Int ?? 1,
                period: o["period"] as? Int ?? 1,
                subject: o["subject"] as? String ?? "",
                teacherName: o["teacher_name"] as? String ?? "",
                room: o["room"] as? String ?? ""
            )
        }
    }

    struct ExamStudentScoreDTO: Identifiable, Sendable {
        var id: String { studentId }
        let studentId: String
        let studentName: String
        let studentNo: String
        let score: Double
        let comment: String
    }

    struct ExamSummaryDTO: Sendable {
        let examId: String
        let title: String
        let fullScore: Double
        let passScore: Double?
        let count: Int
        let average: Double
        let highest: Double
        let lowest: Double
        let passRate: Double
        let excellentRate: Double
        let items: [ExamStudentScoreDTO]
    }

    static func fetchExamSummary(session: LiveSessionInfo, examId: String) async throws -> ExamSummaryDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/exams/\(examId)/summary") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let payload = root["data"] as? [String: Any] ?? [:]
        let exam = payload["exam"] as? [String: Any] ?? [:]
        let stats = payload["stats"] as? [String: Any] ?? [:]
        let rawItems = payload["items"] as? [[String: Any]] ?? []
        let items: [ExamStudentScoreDTO] = rawItems.compactMap { o in
            guard let sid = o["student_id"] as? String else { return nil }
            return ExamStudentScoreDTO(
                studentId: sid,
                studentName: o["student_name"] as? String ?? "",
                studentNo: o["student_no"] as? String ?? "",
                score: (o["score"] as? NSNumber)?.doubleValue ?? 0.0,
                comment: o["comment"] as? String ?? ""
            )
        }
        return ExamSummaryDTO(
            examId: exam["id"] as? String ?? examId,
            title: exam["title"] as? String ?? "",
            fullScore: (exam["full_score"] as? NSNumber)?.doubleValue ?? 100.0,
            passScore: (exam["pass_score"] as? NSNumber)?.doubleValue,
            count: stats["count"] as? Int ?? 0,
            average: (stats["average"] as? NSNumber)?.doubleValue ?? 0.0,
            highest: (stats["highest"] as? NSNumber)?.doubleValue ?? 0.0,
            lowest: (stats["lowest"] as? NSNumber)?.doubleValue ?? 0.0,
            passRate: (stats["pass_rate"] as? NSNumber)?.doubleValue ?? 0.0,
            excellentRate: (stats["excellent_rate"] as? NSNumber)?.doubleValue ?? 0.0,
            items: items
        )
    }

    struct AiConversationSummaryDTO: Identifiable, Sendable {
        let id: String
        let title: String
        let skillName: String
        let updatedAt: String
    }

    static func listAiConversations(session: LiveSessionInfo) async throws -> [AiConversationSummaryDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/conversations") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return AiConversationSummaryDTO(
                id: id,
                title: o["title"] as? String ?? "",
                skillName: o["skill_name"] as? String ?? "",
                updatedAt: (o["updated_at"] as? String) ?? (o["created_at"] as? String) ?? ""
            )
        }
    }

    static func listAiConversationMessages(session: LiveSessionInfo, conversationId: String) async throws -> [(isUser: Bool, text: String)] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/conversations/\(conversationId)/messages") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.map { o in
            ((o["role"] as? String) == "user", o["content"] as? String ?? "")
        }
    }

    static func streamAiChat(
        session: LiveSessionInfo,
        conversationId: String?,
        prompt: String,
        imageFileId: String? = nil,
        classId: String? = nil,
        studentId: String? = nil,
        skillName: String = "lesson-planning",
        hasRetried: Bool = false,
        reqEpoch: UInt64? = nil,
        onConversationCreated: (@Sendable (String) -> Void)? = nil,
        onDelta: @escaping @MainActor (String) -> Void
    ) async throws -> (conversationId: String, reply: String, repetitionHalted: Bool) {
        let activeEpoch = reqEpoch ?? currentAuthEpoch()
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        var convId = conversationId ?? ""
        if convId.isEmpty {
            guard let createUrl = URL(string: "\(base)/ai/conversations") else { throw URLError(.badURL) }
            var createReq = makeRequest(createUrl)
            createReq.httpMethod = "POST"
            createReq.setValue("application/json", forHTTPHeaderField: "Content-Type")
            createReq.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
            createReq.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
            var createBody: [String: Any] = [
                "skill_name": skillName,
                "title": String((prompt.isEmpty ? L10n("net.ai.chat.default") : prompt).prefix(24))
            ]
            if let cid = classId, !cid.isEmpty { createBody["class_id"] = cid }
            createReq.httpBody = try JSONSerialization.data(withJSONObject: createBody)
            let (cData, _) = try await authorizedData(for: createReq, session: session)
            let cRoot = try JSONSerialization.jsonObject(with: cData) as? [String: Any] ?? [:]
            convId = ((cRoot["data"] as? [String: Any])?["id"] as? String) ?? ""
            if convId.isEmpty { throw URLError(.badServerResponse) }
            onConversationCreated?(convId)
        }

        guard activeEpoch == currentAuthEpoch() else {
            throw CancellationError()
        }
        guard let streamUrl = URL(string: "\(base)/ai/conversations/\(convId)/chat/stream") else {
            throw URLError(.badURL)
        }
        let kc = TCKeychainSessionStore()
        let latestAccess = kc.getAccessToken().flatMap { $0.isEmpty ? nil : $0 } ?? session.accessToken
        var req = makeRequest(streamUrl)
        req.httpMethod = "POST"
        req.timeoutInterval = 60
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("text/event-stream", forHTTPHeaderField: "Accept")
        req.setValue("Bearer \(latestAccess)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = ["prompt": prompt, "skill_name": skillName]
        if let fid = imageFileId, !fid.isEmpty { body["image_file_id"] = fid }
        if let cid = classId, !cid.isEmpty { body["class_id"] = cid }
        if let sid = studentId, !sid.isEmpty { body["student_id"] = sid }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)

        let (bytes, resp) = try await streamSession.bytes(for: req)
        if let http = resp as? HTTPURLResponse, http.statusCode == 401 {
            guard activeEpoch == currentAuthEpoch() else {
                throw CancellationError()
            }
            if !hasRetried {
                let latestSession = LiveSessionInfo(
                    serverURL: session.serverURL,
                    accessToken: latestAccess,
                    refreshToken: kc.getRefreshToken().flatMap { $0.isEmpty ? nil : $0 } ?? session.refreshToken,
                    workspaceId: session.workspaceId,
                    displayName: session.displayName,
                    deviceId: session.deviceId
                )
                let refreshed: LiveSessionInfo
                do {
                    refreshed = try await refresh(session: latestSession, reqEpoch: activeEpoch)
                } catch let err as URLError where err.code == .userAuthenticationRequired {
                    guard activeEpoch == currentAuthEpoch() else {
                        throw CancellationError()
                    }
                    await postAuthExpiredIfCurrent(reqEpoch: activeEpoch)
                    throw err
                }
                guard activeEpoch == currentAuthEpoch() else {
                    throw CancellationError()
                }
                return try await streamAiChat(
                    session: refreshed,
                    conversationId: convId,
                    prompt: prompt,
                    imageFileId: imageFileId,
                    classId: classId,
                    studentId: studentId,
                    skillName: skillName,
                    hasRetried: true,
                    reqEpoch: activeEpoch,
                    onConversationCreated: onConversationCreated,
                    onDelta: onDelta
                )
            } else {
                await postAuthExpiredIfCurrent(reqEpoch: activeEpoch)
                throw URLError(.userAuthenticationRequired)
            }
        }
        guard let http = resp as? HTTPURLResponse else {
            throw URLError(.badServerResponse)
        }
        guard (200...299).contains(http.statusCode) else {
            var errData = Data()
            for try await byte in bytes {
                errData.append(byte)
                if errData.count >= 16_384 { break }
            }
            let errRoot = (try? JSONSerialization.jsonObject(with: errData) as? [String: Any]) ?? [:]
            let serverMsg = (errRoot["message"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                ?? (errRoot["detail"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                ?? ""
            let msg = serverMsg.isEmpty ? "HTTP \(http.statusCode)" : serverMsg
            throw NSError(domain: "TeacherCopilotAPI", code: http.statusCode, userInfo: [NSLocalizedDescriptionKey: msg])
        }
        var accumulated = ""
        var repetitionHalted = false
        var sseParser = TCSseLineParser()
        let clock = ContinuousClock()
        var lastEmit: ContinuousClock.Instant? = nil
        var hasPendingDelta = false
        let throttleInterval: Duration = .milliseconds(45)
        sseLoop: for try await line in bytes.lines {
            switch sseParser.processLine(line) {
            case .ignore:
                continue
            case .done(let halted):
                repetitionHalted = halted
                break sseLoop
            case .error(let errMsg):
                throw NSError(domain: "TeacherCopilotAI", code: 500, userInfo: [NSLocalizedDescriptionKey: errMsg])
            case .delta(let chunk):
                accumulated += chunk
                hasPendingDelta = true
                let now = clock.now
                let shouldEmit = lastEmit.map { $0.duration(to: now) >= throttleInterval } ?? true
                if shouldEmit {
                    lastEmit = now
                    hasPendingDelta = false
                    let snap = accumulated
                    await MainActor.run { onDelta(snap) }
                }
            }
        }
        if hasPendingDelta && !Task.isCancelled {
            let finalSnap = accumulated
            await MainActor.run { onDelta(finalSnap) }
        }
        return (convId, accumulated, repetitionHalted)
    }

    static func applyAiHomework(session: LiveSessionInfo, conversationId: String, classId: String, content: String) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/conversations/\(conversationId)/apply-action") else { throw URLError(.badURL) }
        let clampedContent = String(content.prefix(8000))
        let firstLine = clampedContent.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: CharacterSet(charactersIn: "# ")) }
            .first(where: { !$0.isEmpty }) ?? ""
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "action_type": "create_homework",
            "class_id": classId,
            "title": String(firstLine.prefix(60)),
            "content": clampedContent
        ])
        _ = try await authorizedData(for: req, session: session)
    }

    struct SeatSlotDTO: Identifiable, Sendable {
        var id: String { "\(row)_\(col)" }
        let row: Int
        let col: Int
        let seatIndex: Int
        let studentId: String?
        let studentName: String?
    }

    struct ClassSeatsDTO: Sendable {
        let columns: Int
        let seats: [SeatSlotDTO]
    }

    static func fetchClassSeats(session: LiveSessionInfo, classId: String) async throws -> ClassSeatsDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/seats") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let payload = root["data"] as? [String: Any] ?? [:]
        let cols = max(3, min(10, payload["seat_columns"] as? Int ?? 6))
        let arr = payload["seats"] as? [[String: Any]] ?? []
        let slots = arr.enumerated().map { idx, o in
            let sid = (o["student_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let sname = (o["student_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let parsedRow = o["row"] as? Int
            let parsedCol = o["col"] as? Int
            let fallbackIdx = o["seat_index"] as? Int ?? idx
            let row = max(0, parsedRow ?? (fallbackIdx / cols))
            let col = max(0, min(cols - 1, parsedCol ?? (fallbackIdx % cols)))
            let computedIndex = row * cols + col
            return SeatSlotDTO(row: row, col: col, seatIndex: computedIndex, studentId: sid, studentName: sname)
        }
        return ClassSeatsDTO(columns: cols, seats: slots)
    }

    struct WrongQuestionSummaryDTO: Identifiable, Sendable {
        var id: String { "\(examId ?? examTitle)-\(questionNo)" }
        let examId: String?
        let examTitle: String
        let subject: String
        let questionNo: String
        let wrongCount: Int
        let scoreRate: Double
        let standardAnswer: String
        let reason: String
    }

    static func listWrongQuestions(session: LiveSessionInfo, classId: String, examId: String? = nil) async throws -> [WrongQuestionSummaryDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let qs = (examId?.isEmpty == false) ? "?exam_id=\(examId!)" : ""
        guard let url = URL(string: "\(base)/classes/\(classId)/wrong-questions\(qs)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let arr = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return arr.map { o in
            let reasons = o["sample_reasons"] as? [String] ?? []
            let eid = (o["exam_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return WrongQuestionSummaryDTO(
                examId: eid,
                examTitle: o["exam_title"] as? String ?? "",
                subject: o["subject"] as? String ?? "",
                questionNo: o["question_no"] as? String ?? "?",
                wrongCount: o["wrong_count"] as? Int ?? 0,
                scoreRate: (o["score_rate"] as? NSNumber)?.doubleValue ?? 0.0,
                standardAnswer: o["standard_answer"] as? String ?? "",
                reason: reasons.first ?? ""
            )
        }
    }

    static func generateWrongQuestionPractice(session: LiveSessionInfo, classId: String, examId: String? = nil) async throws -> Int {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/wrong-questions/generate-practice") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [:]
        if let eid = examId, !eid.isEmpty { body["exam_id"] = eid }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        return ((root["data"] as? [String: Any])?["question_count"] as? Int) ?? 0
    }

    struct GradingQualityCheckDTO: Sendable {
        let status: String
        let recommendation: String
        let warnings: [String]
    }

    static func checkGradingPhotoQuality(
        session: LiveSessionInfo,
        fileId: String
    ) async throws -> GradingQualityCheckDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/grading/quality-check") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["file_id": fileId])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let quality = d["quality"] as? [String: Any]
        var warnings: [String] = []
        for src in [quality?["warnings"] as? [String], d["warnings"] as? [String]] {
            for item in src ?? [] {
                let t = item.trimmingCharacters(in: .whitespacesAndNewlines)
                if !t.isEmpty && !warnings.contains(t) {
                    warnings.append(t)
                }
            }
        }
        let status = (d["status"] as? String)?
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
        let recommendation = (d["recommendation"] as? String)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return GradingQualityCheckDTO(
            status: (status?.isEmpty == false) ? status! : "ok",
            recommendation: recommendation,
            warnings: warnings
        )
    }

    struct BatchGradingResultDTO: Sendable {
        let createdCount: Int
        let matchedCount: Int
        let unmatchedCount: Int
    }

    static func batchCreateGradingTasks(
        session: LiveSessionInfo,
        classId: String,
        examId: String,
        fileIds: [String],
        answerKey: String = ""
    ) async throws -> BatchGradingResultDTO {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/ai/tasks/batch-create") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var payload: [String: Any] = [
            "class_id": classId,
            "exam_id": examId,
            "file_ids": fileIds
        ]
        let trimmedKey = answerKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedKey.isEmpty {
            payload["answer_key"] = trimmedKey
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        return BatchGradingResultDTO(
            createdCount: d["created_count"] as? Int ?? 0,
            matchedCount: d["matched_count"] as? Int ?? 0,
            unmatchedCount: d["unmatched_count"] as? Int ?? 0
        )
    }

    struct RecitationTaskDTO: Identifiable, Sendable {
        let id: String
        let title: String
        let subject: String
    }

    struct RecitationRecordDTO: Sendable {
        let id: String
        let studentId: String
        let status: String
        let remark: String
        let version: Int
    }

    static func listRecitations(session: LiveSessionInfo, classId: String) async throws -> [RecitationTaskDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/recitations") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let arr = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return arr.map { o in
            RecitationTaskDTO(
                id: o["id"] as? String ?? "",
                title: o["title"] as? String ?? "",
                subject: o["subject"] as? String ?? ""
            )
        }
    }

    static func createRecitation(session: LiveSessionInfo, classId: String, title: String, subject: String) async throws -> String {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/classes/\(classId)/recitations") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["title": title, "subject": subject])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        return ((root["data"] as? [String: Any])?["id"] as? String) ?? ""
    }

    static func listRecitationRecords(session: LiveSessionInfo, taskId: String) async throws -> [RecitationRecordDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/recitations/\(taskId)/records") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let arr = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return arr.map { o in
            RecitationRecordDTO(
                id: o["id"] as? String ?? "",
                studentId: o["student_id"] as? String ?? "",
                status: o["status"] as? String ?? "pending",
                remark: (o["remark"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "",
                version: o["version"] as? Int ?? 1
            )
        }
    }

    @discardableResult
    static func upsertRecitationRecord(
        session: LiveSessionInfo,
        taskId: String,
        studentId: String,
        status: String,
        remark: String? = nil
    ) async throws -> (id: String, version: Int?) {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/recitations/\(taskId)/record") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = ["student_id": studentId, "status": status]
        if let remark {
            body["remark"] = remark
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let recId = d["id"] as? String ?? ""
        let ver = (d["entity_version"] as? Int) ?? (d["version"] as? Int)
        return (recId, ver)
    }

    struct DeviceItemDTO: Identifiable, Sendable {
        let id: String
        let platform: String
        let deviceName: String
        let isRevoked: Bool
        let lastSeenAt: String
    }

    static func changePassword(session: LiveSessionInfo, oldPassword: String, newPassword: String) async throws -> LiveSessionInfo {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/password") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "PUT"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "old_password": oldPassword,
            "new_password": newPassword
        ])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let kc = TCKeychainSessionStore()
        let newAccess = (d["access_token"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? (kc.getAccessToken() ?? session.accessToken)
        let newRefresh = (d["refresh_token"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? (kc.getRefreshToken() ?? session.refreshToken)
        let wsId = kc.getWorkspaceId() ?? session.workspaceId
        let devId = kc.getDeviceId() ?? session.deviceId
        kc.saveSession(
            accessToken: newAccess,
            refreshToken: newRefresh,
            workspaceId: wsId,
            deviceId: devId
        )
        return LiveSessionInfo(
            serverURL: session.serverURL,
            accessToken: newAccess,
            refreshToken: newRefresh,
            workspaceId: wsId,
            displayName: session.displayName,
            deviceId: devId,
            workspaces: session.workspaces
        )
    }

    static func listDevices(session: LiveSessionInfo) async throws -> [DeviceItemDTO] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/devices") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let arr = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return arr.map { o in
            let fallbackId = o["device_identifier"] as? String ?? ""
            let name = (o["device_name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? fallbackId
            return DeviceItemDTO(
                id: o["id"] as? String ?? "",
                platform: o["platform"] as? String ?? "",
                deviceName: name,
                isRevoked: o["is_revoked"] as? Bool ?? false,
                lastSeenAt: o["last_seen_at"] as? String ?? ""
            )
        }
    }

    static func revokeDevice(session: LiveSessionInfo, deviceId: String) async throws {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/devices/\(deviceId)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "DELETE"
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        _ = try await authorizedData(for: req, session: session)
    }

    static func createStudentReportCardShare(
        session: LiveSessionInfo,
        studentId: String,
        expiresInHours: Int = 72
    ) async throws -> String {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/students/\(studentId)/report-card/share") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["expires_in_hours": expiresInHours])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let sharePath = ((root["data"] as? [String: Any])?["share_path"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !sharePath.isEmpty else {
            throw NSError(domain: "TeacherCopilotAPI", code: 500, userInfo: [NSLocalizedDescriptionKey: L10n("net.share.link.unavailable")])
        }
        let origin = base.hasSuffix("/api/v1") ? String(base.dropLast("/api/v1".count)) : base
        return sharePath.hasPrefix("http") ? sharePath : "\(origin)\(sharePath)"
    }
}
#endif
