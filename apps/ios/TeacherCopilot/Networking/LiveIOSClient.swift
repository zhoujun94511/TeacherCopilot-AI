#if canImport(SwiftUI)
import os
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

enum LiveIOSClient {
    static func makeRequest(_ url: URL) -> URLRequest {
        var req = URLRequest(url: url)
        let isEN = UserDefaults.standard.string(forKey: "tc_ios_locale") == "en"
        req.setValue(isEN ? "en-US" : "zh-CN", forHTTPHeaderField: "Accept-Language")
        return req
    }
    static let authExpiredNotification = Notification.Name("tc.ios.authExpired")

    static func authorizedData(
        for originalRequest: URLRequest,
        session: LiveSessionInfo,
        urlSession: URLSession = LiveIOSClient.apiSession
    ) async throws -> (Data, URLResponse) {
        let reqEpoch = currentAuthEpoch()
        let kc = TCKeychainSessionStore()
        var effectiveReq = originalRequest
        let usedAccessToken: String
        if let latestAccess = kc.getAccessToken(), !latestAccess.isEmpty,
           effectiveReq.value(forHTTPHeaderField: "Authorization") != nil {
            effectiveReq.setValue("Bearer \(latestAccess)", forHTTPHeaderField: "Authorization")
            usedAccessToken = latestAccess
        } else {
            usedAccessToken = session.accessToken
        }
        let (data, resp) = try await AesTransportCrypto.shared.send(effectiveReq, urlSession: urlSession)
        var finalData = data
        var finalResp = resp
        if let http = resp as? HTTPURLResponse, http.statusCode == 401 {
            guard reqEpoch == currentAuthEpoch() else {
                throw CancellationError()
            }
            let refreshed: LiveSessionInfo
            do {
                refreshed = try await refreshSession(
                    session: session,
                    failedAccessToken: usedAccessToken,
                    reqEpoch: reqEpoch
                )
            } catch let err as URLError where err.code == .userAuthenticationRequired {
                guard reqEpoch == currentAuthEpoch() else {
                    throw CancellationError()
                }
                await postAuthExpiredIfCurrent(reqEpoch: reqEpoch)
                throw err
            }
            guard reqEpoch == currentAuthEpoch() else {
                throw CancellationError()
            }
            if let origWs = effectiveReq.value(forHTTPHeaderField: "X-Workspace-Id"),
               !origWs.isEmpty,
               let liveWs = TCKeychainSessionStore().getWorkspaceId(),
               !liveWs.isEmpty,
               liveWs != origWs {
                throw CancellationError()
            }
            var retried = effectiveReq
            retried.setValue("Bearer \(refreshed.accessToken)", forHTTPHeaderField: "Authorization")
            if effectiveReq.value(forHTTPHeaderField: "X-Workspace-Id") == nil {
                retried.setValue(refreshed.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
            }
            (finalData, finalResp) = try await AesTransportCrypto.shared.send(retried, urlSession: urlSession)
            if let retryHttp = finalResp as? HTTPURLResponse, retryHttp.statusCode == 401 {
                guard reqEpoch == currentAuthEpoch() else {
                    throw CancellationError()
                }
                await postAuthExpiredIfCurrent(reqEpoch: reqEpoch)
                throw URLError(.userAuthenticationRequired)
            }
        }
        if let http = finalResp as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            let root = (try? JSONSerialization.jsonObject(with: finalData) as? [String: Any]) ?? [:]
            let msg = (root["message"] as? String)
                ?? (root["detail"] as? String)
                ?? "HTTP \(http.statusCode)"
            throw NSError(domain: "TeacherCopilotAPI", code: http.statusCode, userInfo: [NSLocalizedDescriptionKey: msg])
        }
        return (finalData, finalResp)
    }

    static func login(serverURL: String, username: String, password: String) async throws -> LiveSessionInfo {
        // Advance auth epoch synchronously before any await so delayed prior logout cleanup
        // cannot reset the refresh coordinator or wipe newly negotiated AES keys.
        beginSessionEpoch()
        let base = serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/login") else {
            throw URLError(.badURL)
        }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        #if canImport(UIKit)
        let devId = await UIDevice.current.identifierForVendor?.uuidString ?? "ios-device"
        let devName = await UIDevice.current.name
        #else
        let devId = "ios-device"
        let devName = "iOS-Device"
        #endif
        let payload: [String: Any] = [
            "username_or_email": username,
            "password": password,
            "device_identifier": devId,
            "platform": "ios",
            "device_name": devName,
        ]
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)
        let (data, resp) = try await AesTransportCrypto.shared.send(req, urlSession: apiSession)
        guard let http = resp as? HTTPURLResponse else {
            throw URLError(.badServerResponse)
        }
        guard (200...299).contains(http.statusCode) else {
            let errRoot = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            let msg = (errRoot["message"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                ?? (errRoot["detail"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                ?? ""
            if !msg.isEmpty {
                throw NSError(domain: "TeacherCopilotAPI", code: http.statusCode, userInfo: [NSLocalizedDescriptionKey: msg])
            }
            throw URLError(.userAuthenticationRequired)
        }
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let token = (d["access_token"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let refresh = (d["refresh_token"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let rawWorkspaces = d["workspaces"] as? [[String: Any]] ?? []
        let parsedWorkspaces = parseWorkspaceOptions(rawWorkspaces)
        let wsId = parsedWorkspaces.first?.id ?? ""
        guard !token.isEmpty, !wsId.isEmpty else {
            throw URLError(.badServerResponse)
        }
        let user = d["user"] as? [String: Any] ?? [:]
        let displayName = user["display_name"] as? String ?? username
        let deviceId = d["device_id"] as? String ?? "ios-device"
        return LiveSessionInfo(
            serverURL: base,
            accessToken: token,
            refreshToken: refresh,
            workspaceId: wsId,
            displayName: displayName,
            deviceId: deviceId,
            workspaces: parsedWorkspaces
        )
    }

    static func parseWorkspaceOptions(_ raw: [[String: Any]]) -> [IOSWorkspaceOption] {
        raw.compactMap { w in
            guard let id = (w["id"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !id.isEmpty else { return nil }
            let name = (w["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            let role = (w["role"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "teacher"
            return IOSWorkspaceOption(id: id, name: name.isEmpty ? id : name, role: role)
        }
    }

    static func awardPoints(
        session: LiveSessionInfo,
        classId: String,
        studentId: String,
        delta: Int,
        reason: String,
        ruleId: String? = nil
    ) async throws {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/points") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [
            "student_id": studentId,
            "delta": delta,
            "reason": reason,
        ]
        if let ruleId, !ruleId.isEmpty {
            body["rule_id"] = ruleId
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (_, resp) = try await authorizedData(for: req, session: session)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
    }

    static func fetchLeaves(session: LiveSessionInfo, classId: String) async throws -> [LeaveRowItem] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/leaves") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { obj in
            guard let id = obj["id"] as? String else { return nil }
            return LeaveRowItem(
                id: id,
                studentId: obj["student_id"] as? String ?? "",
                studentName: obj["student_name"] as? String ?? L10n("feature.student"),
                leaveType: obj["leave_type"] as? String ?? "sick",
                startAt: obj["start_at"] as? String ?? "",
                endAt: obj["end_at"] as? String ?? "",
                reason: obj["reason"] as? String ?? "",
                status: obj["status"] as? String ?? "pending"
            )
        }
    }

    static func postLeaveAction(session: LiveSessionInfo, leaveId: String, action: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/leaves/\(leaveId)/\(action)") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        let (_, resp) = try await authorizedData(for: req, session: session)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
    }

    static func fetchExams(session: LiveSessionInfo, classId: String) async throws -> [ExamSummaryItem] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/exams") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { obj in
            guard let id = obj["id"] as? String, let title = obj["title"] as? String else { return nil }
            let full = (obj["full_score"] as? NSNumber)?.doubleValue ?? 100.0
            let pass = (obj["pass_score"] as? NSNumber)?.doubleValue ?? (full * 0.6)
            return ExamSummaryItem(
                id: id,
                title: title,
                subject: obj["subject"] as? String ?? "",
                fullScore: full,
                passScore: pass
            )
        }
    }

    static func uploadExamPhoto(session: LiveSessionInfo, imageData: Data, filename: String = "exam.jpg") async throws -> String {
        guard let url = URL(string: "\(session.serverURL)/files/upload") else { throw URLError(.badURL) }
        var uploadData = imageData
        #if canImport(UIKit)
        if uploadData.count >= TCImageCompressor.maxModelImageBytes {
            if let compressed = await TCImageCompressor.compressUnder2MBAsync(uploadData) {
                uploadData = compressed.result.data
            }
        }
        #endif
        guard uploadData.count < TCImageCompressor.maxModelImageBytes else {
            throw NSError(
                domain: "TeacherCopilotUpload",
                code: 413,
                userInfo: [NSLocalizedDescriptionKey: L10n("img.compress.too_large")]
            )
        }
        let boundary = "----TCiOSBoundary\(UUID().uuidString)"
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        body.append("--\(boundary)\r\n".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"file\"; filename=\"\(filename)\"\r\n".data(using: .utf8)!)
        body.append("Content-Type: image/jpeg\r\n\r\n".data(using: .utf8)!)
        body.append(uploadData)
        body.append("\r\n--\(boundary)--\r\n".data(using: .utf8)!)
        req.httpBody = body
        let (data, resp) = try await authorizedData(for: req, session: session, urlSession: uploadSession)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        return (root["data"] as? [String: Any])?["id"] as? String ?? ""
    }

    static func createGradingTask(session: LiveSessionInfo, classId: String, examId: String, studentId: String, fileId: String, filename: String, answerKey: String = "") async throws {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var inputPayload: [String: Any] = ["file_id": fileId]
        let trimmedKey = answerKey.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedKey.isEmpty {
            inputPayload["answer_key"] = trimmedKey
        }
        req.httpBody = try JSONSerialization.data(withJSONObject: [
            "class_id": classId,
            "task_type": "exam_grading",
            "source_type": "exam",
            "source_id": examId,
            "student_id": studentId,
            "image_filenames": [filename],
            "input_payload": inputPayload,
        ])
        let (_, resp) = try await authorizedData(for: req, session: session)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
    }

    static func fetchAiTasks(session: LiveSessionInfo) async throws -> [AiGradingTaskRow] {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks?limit=200") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { obj in
            guard let id = obj["id"] as? String else { return nil }
            let cid = (obj["class_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let sid = (obj["student_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let rawName = (obj["student_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let sourceType = obj["source_type"] as? String ?? ""
            let hwTitle = (obj["homework_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let exTitle = (obj["exam_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            let resolvedTitle = sourceType == "homework"
                ? (hwTitle ?? exTitle ?? L10n("net.exam.grading"))
                : (exTitle ?? hwTitle ?? L10n("net.exam.grading"))
            let status = obj["status"] as? String ?? "queued"
            let lowCnt = obj["low_confidence_count"] as? Int ?? 0
            let hasQW = obj["has_quality_warning"] as? Bool ?? false
            let defaultTier: String = {
                if status == "completed" || status == "adopted" { return "completed" }
                if status == "failed" || status == "cancelled" { return "red" }
                if status != "review_required" && status != "pending_review" { return "processing" }
                if sid == nil { return "yellow" }
                if lowCnt == 0 && !hasQW { return "green" }
                return lowCnt <= 2 ? "yellow" : "red"
            }()
            return AiGradingTaskRow(
                id: id,
                classId: cid,
                examTitle: resolvedTitle,
                studentId: sid,
                studentName: rawName ?? (sid == nil ? L10n("tasks.unassigned") : L10n("feature.student")),
                status: status,
                triageTier: (obj["triage_tier"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? defaultTier,
                hasQualityWarning: hasQW,
                totalScore: (obj["total_score"] as? NSNumber)?.doubleValue,
                fullScore: (obj["full_score"] as? NSNumber)?.doubleValue,
                lowConfidenceCount: lowCnt,
                errorMessage: (obj["error_message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            )
        }
    }

    static func assignTaskStudent(session: LiveSessionInfo, taskId: String, studentId: String) async throws -> (studentId: String, studentName: String) {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/\(taskId)/assign-student") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "PATCH"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["student_id": studentId])
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        return (
            studentId: d["student_id"] as? String ?? studentId,
            studentName: d["student_name"] as? String ?? ""
        )
    }

    static func retryAiTask(session: LiveSessionInfo, taskId: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/\(taskId)/retry") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

    static func adoptGradingTask(session: LiveSessionInfo, taskId: String) async throws {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/\(taskId)/adopt") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{}".utf8)
        let (_, resp) = try await authorizedData(for: req, session: session)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
    }

    static func batchAdoptGreenTasks(session: LiveSessionInfo) async throws -> Int {
        guard let url = URL(string: "\(session.serverURL)/ai/tasks/batch-adopt") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.httpBody = Data("{\"only_green\":true}".utf8)
        let (data, resp) = try await authorizedData(for: req, session: session)
        guard let http = resp as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.cannotLoadFromNetwork)
        }
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        return (root["data"] as? [String: Any])?["adopted_count"] as? Int ?? 0
    }

    private static let authEpochLock = OSAllocatedUnfairLock<UInt64>(initialState: 0)

    static func currentAuthEpoch() -> UInt64 {
        authEpochLock.withLock { $0 }
    }

    static func beginSessionEpoch() {
        authEpochLock.withLock { $0 &+= 1 }
    }

    @discardableResult
    static func beginLogoutSync() -> UInt64 {
        let logoutEpoch = authEpochLock.withLock { epoch -> UInt64 in
            epoch &+= 1
            return epoch
        }
        Task(priority: .userInitiated) {
            await refreshCoordinator.reset(
                ifEpochMatches: logoutEpoch,
                currentEpoch: { LiveIOSClient.currentAuthEpoch() }
            )
        }
        return logoutEpoch
    }

    static func postAuthExpiredIfCurrent(reqEpoch: UInt64) async {
        guard reqEpoch == currentAuthEpoch() else { return }
        await MainActor.run {
            guard reqEpoch == currentAuthEpoch() else { return }
            NotificationCenter.default.post(name: authExpiredNotification, object: nil)
        }
    }

    private static let refreshCoordinator = TCAuthRefreshCoordinator()

    private static func refreshSession(
        session: LiveSessionInfo,
        failedAccessToken: String?,
        reqEpoch: UInt64
    ) async throws -> LiveSessionInfo {
        let fallback = TCRefreshSessionSnapshot(
            accessToken: session.accessToken,
            refreshToken: session.refreshToken,
            workspaceId: session.workspaceId,
            deviceId: session.deviceId,
            displayName: session.displayName
        )
        let serverURL = session.serverURL
        let defaultDisplayName = session.displayName
        let snapshot = try await refreshCoordinator.refresh(
            reqEpoch: reqEpoch,
            currentEpoch: { LiveIOSClient.currentAuthEpoch() },
            failedAccessToken: failedAccessToken,
            readCurrentSession: {
                let kc = TCKeychainSessionStore()
                let access = kc.getAccessToken() ?? session.accessToken
                let refresh = kc.getRefreshToken().flatMap { $0.isEmpty ? nil : $0 } ?? session.refreshToken
                let wsId = kc.getWorkspaceId() ?? session.workspaceId
                let devId = kc.getDeviceId() ?? session.deviceId
                return TCRefreshSessionSnapshot(
                    accessToken: access,
                    refreshToken: refresh,
                    workspaceId: wsId,
                    deviceId: devId,
                    displayName: defaultDisplayName
                )
            },
            saveRefreshedSession: { refreshed in
                let kc = TCKeychainSessionStore()
                let preservedWs = kc.getWorkspaceId().flatMap { $0.isEmpty ? nil : $0 } ?? refreshed.workspaceId
                kc.saveSession(
                    accessToken: refreshed.accessToken,
                    refreshToken: refreshed.refreshToken,
                    workspaceId: preservedWs,
                    deviceId: refreshed.deviceId
                )
            },
            performRefresh: { latest in
                let latestSession = LiveSessionInfo(
                    serverURL: serverURL,
                    accessToken: latest.accessToken,
                    refreshToken: latest.refreshToken,
                    workspaceId: latest.workspaceId,
                    displayName: latest.displayName.isEmpty ? defaultDisplayName : latest.displayName,
                    deviceId: latest.deviceId
                )
                let refreshed = try await LiveIOSClient.performRefresh(session: latestSession)
                return TCRefreshSessionSnapshot(
                    accessToken: refreshed.accessToken,
                    refreshToken: refreshed.refreshToken,
                    workspaceId: refreshed.workspaceId,
                    deviceId: refreshed.deviceId,
                    displayName: refreshed.displayName
                )
            },
            fallbackSession: fallback
        )
        return LiveSessionInfo(
            serverURL: session.serverURL,
            accessToken: snapshot.accessToken,
            refreshToken: snapshot.refreshToken,
            workspaceId: snapshot.workspaceId,
            displayName: snapshot.displayName.isEmpty ? session.displayName : snapshot.displayName,
            deviceId: snapshot.deviceId
        )
    }

    static func refresh(session: LiveSessionInfo, reqEpoch: UInt64 = currentAuthEpoch()) async throws -> LiveSessionInfo {
        try await refreshSession(session: session, failedAccessToken: session.accessToken, reqEpoch: reqEpoch)
    }

    private static func performRefresh(session: LiveSessionInfo) async throws -> LiveSessionInfo {
        guard !session.refreshToken.isEmpty,
              let url = URL(string: "\(session.serverURL)/auth/refresh") else {
            throw URLError(.userAuthenticationRequired)
        }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["refresh_token": session.refreshToken])
        let (data, resp) = try await AesTransportCrypto.shared.send(req, urlSession: apiSession)
        guard let http = resp as? HTTPURLResponse else {
            throw URLError(.badServerResponse)
        }
        if http.statusCode == 401 || http.statusCode == 403 {
            throw URLError(.userAuthenticationRequired)
        }
        guard (200...299).contains(http.statusCode) else {
            let errRoot = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
            let msg = (errRoot["message"] as? String)
                ?? (errRoot["detail"] as? String)
                ?? "HTTP \(http.statusCode)"
            throw NSError(domain: "TeacherCopilotAPI", code: http.statusCode, userInfo: [NSLocalizedDescriptionKey: msg])
        }
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let d = root["data"] as? [String: Any] ?? [:]
        let token = (d["access_token"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard !token.isEmpty else {
            throw URLError(.badServerResponse)
        }
        let refresh = (d["refresh_token"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? session.refreshToken
        let rawWorkspaces = d["workspaces"] as? [[String: Any]] ?? []
        let parsedWorkspaces = parseWorkspaceOptions(rawWorkspaces)
        let wsId: String = {
            if parsedWorkspaces.contains(where: { $0.id == session.workspaceId }) {
                return session.workspaceId
            }
            return parsedWorkspaces.first?.id ?? session.workspaceId
        }()
        let user = d["user"] as? [String: Any] ?? [:]
        let displayName = user["display_name"] as? String ?? session.displayName
        return LiveSessionInfo(
            serverURL: session.serverURL,
            accessToken: token,
            refreshToken: refresh,
            workspaceId: wsId,
            displayName: displayName,
            deviceId: session.deviceId,
            workspaces: parsedWorkspaces.isEmpty ? session.workspaces : parsedWorkspaces
        )
    }

    static func fetchClasses(session: LiveSessionInfo) async throws -> [(id: String, name: String, grade: String)] {
        guard let url = URL(string: "\(session.serverURL)/classes") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { obj in
            guard let id = obj["id"] as? String, let name = obj["name"] as? String else { return nil }
            return (id, name, obj["grade_level"] as? String ?? "")
        }
    }

    static func fetchStudents(session: LiveSessionInfo, classId: String) async throws -> [(id: String, no: String, name: String, status: String)] {
        guard let url = URL(string: "\(session.serverURL)/classes/\(classId)/students") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let items = (root["data"] as? [String: Any])?["items"] as? [[String: Any]] ?? []
        return items.compactMap { obj in
            guard let id = obj["id"] as? String, let name = obj["name"] as? String else { return nil }
            let status = (obj["status"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "active"
            return (id, obj["student_no"] as? String ?? "", name, status)
        }
    }

    static func transcribeAudio(session: LiveSessionInfo, audioData: Data, filename: String) async throws -> String {
        guard let url = URL(string: "\(session.serverURL)/ai/asr/transcribe") else { throw URLError(.badURL) }
        let boundary = "----TeacherCopilotIOSAsr\(Int(Date().timeIntervalSince1970))"
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.timeoutInterval = 45
        let isEN = UserDefaults.standard.string(forKey: "tc_ios_locale") == "en"
        req.setValue(isEN ? "en-US" : "zh-CN", forHTTPHeaderField: "Accept-Language")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        let mimeType = filename.lowercased().hasSuffix(".wav") ? "audio/wav" : "audio/mp4"
        var body = Data()
        let langField = isEN ? "en" : "zh"
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\n\(langField)\r\n".utf8))
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(filename)\"\r\nContent-Type: \(mimeType)\r\n\r\n".utf8))
        body.append(audioData)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        req.httpBody = body
        let (data, resp) = try await authorizedData(for: req, session: session, urlSession: uploadSession)
        let root = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        if let http = resp as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            let msg = (root["message"] as? String)
                ?? (root["detail"] as? String)
                ?? "HTTP \(http.statusCode)"
            throw NSError(domain: "TeacherCopilotASR", code: http.statusCode, userInfo: [NSLocalizedDescriptionKey: msg])
        }
        return ((root["data"] as? [String: Any])?["text"] as? String) ?? ""
    }

    static func pushOutbox(session: LiveSessionInfo, bodyData: Data) async throws -> (synced: [String], conflicts: [String], rejected: [String], rejectedReasons: [String: String]) {
        guard let url = URL(string: "\(session.serverURL)/sync/push") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        req.setValue("1.0", forHTTPHeaderField: "X-Sync-Protocol-Version")
        req.httpBody = bodyData
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        let results = (root["data"] as? [String: Any])?["results"] as? [[String: Any]] ?? []
        var synced: [String] = []
        var conflicts: [String] = []
        var rejected: [String] = []
        var rejectedReasons: [String: String] = [:]
        for r in results {
            let st = r["status"] as? String ?? ""
            guard let opId = r["operation_id"] as? String else { continue }
            if st == "applied" || st == "duplicate" {
                synced.append(opId)
            } else if st == "conflict" {
                conflicts.append(opId)
            } else if st == "rejected" {
                rejected.append(opId)
                let errObj = r["error"] as? [String: Any]
                let msg = (errObj?["message"] as? String)
                    ?? (r["message"] as? String)
                    ?? (r["reason"] as? String)
                if let msg, !msg.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    rejectedReasons[opId] = msg.trimmingCharacters(in: .whitespacesAndNewlines)
                }
            }
        }
        return (synced, conflicts, rejected, rejectedReasons)
    }

    static func logout(session: LiveSessionInfo, logoutEpoch: UInt64? = nil) async throws {
        let targetEpoch = logoutEpoch ?? currentAuthEpoch()
        await refreshCoordinator.reset(
            ifEpochMatches: targetEpoch,
            currentEpoch: { LiveIOSClient.currentAuthEpoch() }
        )
        let capturedAesGen = await AesTransportCrypto.shared.currentGlobalGeneration()
        defer {
            Task {
                await AesTransportCrypto.shared.invalidateAllIf(expectedGeneration: capturedAesGen) {
                    LiveIOSClient.currentAuthEpoch() == targetEpoch
                }
            }
        }
        guard let url = URL(string: "\(session.serverURL)/auth/logout") else { return }
        let access = session.accessToken
        let refresh = session.refreshToken
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(access)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        var body: [String: Any] = [:]
        if !refresh.isEmpty { body["refresh_token"] = refresh }
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        _ = try? await AesTransportCrypto.shared.send(req, urlSession: apiSession)
    }

    static func fetchSyncOpenConflicts(session: LiveSessionInfo) async throws -> Int {
        guard let url = URL(string: "\(session.serverURL)/sync/status") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
        let (data, _) = try await authorizedData(for: req, session: session)
        let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
        return ((root["data"] as? [String: Any])?["open_conflicts"] as? Int) ?? 0
    }

    struct QrScanInfoDTO: Sendable {
        let ticket: String
        let webDeviceName: String
        let webIp: String
        let accountName: String
        let accountUsername: String
    }

    static func isValidQrTicket(_ ticket: String) -> Bool {
        ticket.range(of: #"^[A-Za-z0-9_-]{8,128}$"#, options: .regularExpression) != nil
    }

    static func scanQrLogin(session: LiveSessionInfo, ticket: String) async throws -> QrScanInfoDTO {
        guard isValidQrTicket(ticket) else { throw URLError(.badURL) }
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/qr-login/\(ticket)/scan") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.httpBody = Data("{}".utf8)
        let (data, _) = try await authorizedData(for: req, session: session)
        let json = (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
        let payload = json["data"] as? [String: Any] ?? [:]
        return QrScanInfoDTO(
            ticket: payload["ticket"] as? String ?? ticket,
            webDeviceName: payload["web_device_name"] as? String ?? L10n("net.web.browser"),
            webIp: payload["web_ip"] as? String ?? "",
            accountName: payload["account_name"] as? String ?? session.displayName,
            accountUsername: payload["account_username"] as? String ?? ""
        )
    }

    static func confirmQrLogin(session: LiveSessionInfo, ticket: String) async throws {
        guard isValidQrTicket(ticket) else { throw URLError(.badURL) }
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/qr-login/\(ticket)/confirm") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

    static func cancelQrLogin(session: LiveSessionInfo, ticket: String, timeoutInterval: TimeInterval = 5) async throws {
        guard isValidQrTicket(ticket) else { throw URLError(.badURL) }
        let base = session.serverURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let url = URL(string: "\(base)/auth/qr-login/\(ticket)/cancel") else { throw URLError(.badURL) }
        var req = makeRequest(url)
        req.httpMethod = "POST"
        req.timeoutInterval = timeoutInterval
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
        req.httpBody = Data("{}".utf8)
        _ = try await authorizedData(for: req, session: session)
    }

}
#endif
