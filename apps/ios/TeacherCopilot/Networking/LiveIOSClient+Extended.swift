#if canImport(SwiftUI)
import Foundation
import TeacherCopilotCore

struct IOSPointRule: Identifiable, Sendable, Equatable {
    let id: String
    let classId: String?
    let name: String
    let category: String
    let defaultDelta: Int
}

struct IOSPointRecordItem: Identifiable, Sendable {
    let id: String
    let studentId: String
    let studentName: String
    let delta: Int
    let reason: String
    let isVoided: Bool
    let voidReason: String
    let recordedAt: String
}

struct IOSPointsLeaderboardItem: Identifiable, Sendable {
    var id: String { studentId }
    let studentId: String
    let studentName: String
    let studentNo: String
    let totalPoints: Int
}

struct IOSEvaluationDimension: Identifiable, Sendable {
    let id: String
    let name: String
    let weight: Double
}

struct IOSEvaluationRecord: Identifiable, Sendable {
    let id: String
    let studentId: String
    let studentName: String
    let studentNo: String
    let termLabel: String
    let dimensionScores: [String: Double]
    let totalScore: Double
    let finalGrade: String
    let teacherComment: String
    let status: String
}

extension LiveIOSClient {
    static func fetchWorkspaces(session: LiveSessionInfo) async throws -> [IOSWorkspaceOption] {
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/workspaces") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return parseWorkspaceOptions(items)
    }

    static func createLeave(
        session: LiveSessionInfo,
        classId: String,
        studentId: String,
        leaveType: String,
        startAt: Date,
        endAt: Date,
        reason: String
    ) async throws {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/leaves") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "student_id": studentId,
            "leave_type": leaveType,
            "start_at": TCCachedDateFormatters.isoString(from: startAt),
            "end_at": TCCachedDateFormatters.isoString(from: endAt),
            "reason": reason.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
        _ = try await authorizedData(for: req, session: session)
    }

    static func fetchPointRules(session: LiveSessionInfo) async throws -> [IOSPointRule] {
        guard let url = URL(string: "\(session.serverURL)/point-rules") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String, let name = o["name"] as? String else { return nil }
            let cid = (o["class_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return IOSPointRule(
                id: id,
                classId: cid,
                name: name,
                category: o["category"] as? String ?? "general",
                defaultDelta: o["default_delta"] as? Int ?? 1
            )
        }
    }

    static func fetchPointRecords(session: LiveSessionInfo, classId: String) async throws -> [IOSPointRecordItem] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/points") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String else { return nil }
            return IOSPointRecordItem(
                id: id,
                studentId: o["student_id"] as? String ?? "",
                studentName: o["student_name"] as? String ?? L10n("feature.student"),
                delta: o["delta"] as? Int ?? 0,
                reason: o["reason"] as? String ?? "",
                isVoided: o["is_voided"] as? Bool ?? false,
                voidReason: o["void_reason"] as? String ?? "",
                recordedAt: o["recorded_at"] as? String ?? ""
            )
        }
    }

    static func voidPointRecord(session: LiveSessionInfo, recordId: String, voidReason: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/points/\(recordId)/void") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let trimmed = voidReason.trimmingCharacters(in: .whitespacesAndNewlines)
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "void_reason": trimmed.isEmpty ? L10n("points.void.default.reason") : trimmed
        ])
        _ = try await authorizedData(for: req, session: session)
    }

    static func fetchPointsLeaderboard(session: LiveSessionInfo, classId: String) async throws -> [IOSPointsLeaderboardItem] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/points/leaderboard") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let sid = o["student_id"] as? String else { return nil }
            return IOSPointsLeaderboardItem(
                studentId: sid,
                studentName: o["student_name"] as? String ?? L10n("feature.student"),
                studentNo: o["student_no"] as? String ?? "",
                totalPoints: o["total_points"] as? Int ?? 0
            )
        }
    }

    static func fetchEvaluationDimensions(session: LiveSessionInfo) async throws -> [IOSEvaluationDimension] {
        guard let url = URL(string: "\(session.serverURL)/evaluation-dimensions") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String, let name = o["name"] as? String else { return nil }
            return IOSEvaluationDimension(
                id: id,
                name: name,
                weight: (o["weight"] as? NSNumber)?.doubleValue ?? 1.0
            )
        }
    }

    static func fetchEvaluations(session: LiveSessionInfo, classId: String) async throws -> [IOSEvaluationRecord] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/evaluations") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let items = ((root["data"] as? [String: Any])?["items"] as? [[String: Any]]) ?? []
        return items.compactMap { o in
            guard let id = o["id"] as? String, let sid = o["student_id"] as? String else { return nil }
            let rawScores = o["dimension_scores"] as? [String: Any] ?? [:]
            var scores: [String: Double] = [:]
            for (k, v) in rawScores {
                if let n = v as? NSNumber {
                    scores[k] = n.doubleValue
                }
            }
            return IOSEvaluationRecord(
                id: id,
                studentId: sid,
                studentName: o["student_name"] as? String ?? L10n("feature.student"),
                studentNo: o["student_no"] as? String ?? "",
                termLabel: o["term_label"] as? String ?? "",
                dimensionScores: scores,
                totalScore: (o["total_score"] as? NSNumber)?.doubleValue ?? 0,
                finalGrade: o["final_grade"] as? String ?? "",
                teacherComment: o["teacher_comment"] as? String ?? "",
                status: o["status"] as? String ?? "draft"
            )
        }
    }

    static func upsertEvaluation(
        session: LiveSessionInfo,
        classId: String,
        studentId: String,
        termLabel: String,
        dimensionScores: [String: Double],
        teacherComment: String,
        status: String
    ) async throws {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/evaluations") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [
            "student_id": studentId,
            "term_label": termLabel,
            "dimension_scores": dimensionScores,
            "status": status,
        ]
        let trimmedComment = teacherComment.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedComment.isEmpty {
            body["teacher_comment"] = trimmedComment
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        _ = try await authorizedData(for: req, session: session)
    }

    static func deleteGuardian(session: LiveSessionInfo, guardianId: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/guardians/\(guardianId)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "DELETE"
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        _ = try await authorizedData(for: req, session: session)
    }

    static func fetchPrivateFileData(session: LiveSessionInfo, fileId: String) async throws -> Data {
        guard let url = URL(string: "\(session.serverURL)/files/\(fileId)/content") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.setValue("*/*", forHTTPHeaderField: "Accept")
        let (data, _) = try await authorizedData(for: req, session: session, urlSession: uploadSession)
        return data
    }
}

enum AppEnvironmentConfig {
    static func normalizeServerURL(_ raw: String, defaultPort: Int = 8080) -> String {
        var cleaned = raw
            .replacingOccurrences(of: "。", with: ".")
            .replacingOccurrences(of: "：", with: ":")
            .components(separatedBy: .whitespacesAndNewlines)
            .joined()
        while cleaned.hasSuffix("/") { cleaned.removeLast() }
        guard !cleaned.isEmpty else { return "" }
        let lower = cleaned.lowercased()
        if !lower.hasPrefix("http://") && !lower.hasPrefix("https://") {
            cleaned = "http://\(cleaned)"
        }
        if let schemeRange = cleaned.range(of: "://") {
            let scheme = String(cleaned[..<schemeRange.lowerBound])
            let remainder = String(cleaned[schemeRange.upperBound...])
            let parts = remainder.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false)
            let hostPort = String(parts[0])
            let pathPart = parts.count > 1 ? "/\(parts[1])" : ""
            let isBareIPv4 = hostPort.range(of: #"^\d{1,3}(\.\d{1,3}){3}$"#, options: .regularExpression) != nil
            let isBareLocalHost = hostPort.lowercased() == "localhost" ||
                (hostPort.lowercased().hasSuffix(".local") && !hostPort.contains(":"))
            if scheme.lowercased() == "http" && (isBareIPv4 || isBareLocalHost) {
                cleaned = "\(scheme)://\(hostPort):\(defaultPort)\(pathPart)"
            }
        }
        if !cleaned.lowercased().hasSuffix("/api/v1") {
            cleaned += "/api/v1"
        }
        return cleaned
    }

    static func displayServerInput(_ raw: String, defaultPort: Int = 8080) -> String {
        let normalized = normalizeServerURL(raw, defaultPort: defaultPort)
        guard !normalized.isEmpty else { return "" }
        guard normalized.lowercased().hasPrefix("http://") else { return normalized }
        var stripped = String(normalized.dropFirst(7))
        if stripped.lowercased().hasSuffix("/api/v1") {
            stripped = String(stripped.dropLast(7))
        }
        guard !stripped.contains("/") else { return normalized }
        let defaultSuffix = ":\(defaultPort)"
        if stripped.hasSuffix(defaultSuffix) {
            let host = String(stripped.dropLast(defaultSuffix.count))
            let isBareHost = host.range(of: #"^\d{1,3}(\.\d{1,3}){3}$"#, options: .regularExpression) != nil ||
                host.lowercased() == "localhost" ||
                host.lowercased().hasSuffix(".local")
            if isBareHost { return host }
        }
        return stripped
    }

    static var bundledBaseURL: String {
        let raw = (Bundle.main.object(forInfoDictionaryKey: "TC_API_BASE_URL") as? String) ?? ""
        return normalizeServerURL(raw)
    }

    static var allowServerOverride: Bool {
        if bundledBaseURL.isEmpty { return true }
        let raw = (Bundle.main.object(forInfoDictionaryKey: "TC_ALLOW_SERVER_URL_OVERRIDE") as? String)?.uppercased()
        return raw == "YES" || raw == "TRUE" || raw == "1"
    }

    static func resolvedServerURL() -> String {
        if !allowServerOverride && !bundledBaseURL.isEmpty {
            return bundledBaseURL
        }
        let saved = normalizeServerURL(UserDefaults.standard.string(forKey: "tc_server_url") ?? "")
        return saved.isEmpty ? bundledBaseURL : saved
    }
}
#endif
