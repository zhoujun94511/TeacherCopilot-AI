import Foundation

public enum TCApiClientError: Error, Equatable, Sendable {
    case missingAccessToken
    case missingWorkspaceId
    case invalidURL
}

public final class TCApiClient: Sendable {
    private let baseURL: String
    private let sessionStore: TCSessionStore

    public init(baseURL: String, sessionStore: TCSessionStore) {
        self.baseURL = baseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        self.sessionStore = sessionStore
    }

    public func buildAuthorizedRequest(
        path: String,
        method: String = "GET",
        requireWorkspace: Bool = true,
        isSyncRequest: Bool = false
    ) throws -> URLRequest {
        guard let token = sessionStore.getAccessToken(), !token.isEmpty else {
            throw TCApiClientError.missingAccessToken
        }
        let cleanPath = path.hasPrefix("/") ? path : "/\(path)"
        guard let url = URL(string: "\(baseURL)\(cleanPath)") else {
            throw TCApiClientError.invalidURL
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let lang = UserDefaults.standard.string(forKey: "tc_ios_locale") == "en" ? "en-US" : "zh-CN"
        request.setValue(lang, forHTTPHeaderField: "Accept-Language")

        if requireWorkspace {
            guard let ws = sessionStore.getWorkspaceId(), !ws.isEmpty else {
                throw TCApiClientError.missingWorkspaceId
            }
            request.setValue(ws, forHTTPHeaderField: "X-Workspace-Id")
        }
        if let dev = sessionStore.getDeviceId(), !dev.isEmpty {
            request.setValue(dev, forHTTPHeaderField: "X-Device-Id")
        }
        if isSyncRequest {
            request.setValue("1.0", forHTTPHeaderField: "X-Sync-Protocol-Version")
        }
        return request
    }
}

public enum TCSseLineOutcome: Sendable, Equatable {
    case ignore
    case done(repetitionHalted: Bool)
    case delta(String)
    case error(String)
}

/// Stateful SSE line parser that tracks `event:` across frames, resets on blank lines,
/// and surfaces both `event: error` frames and inline `"error"` JSON payloads.
public struct TCSseLineParser: Sendable {
    public private(set) var currentEvent: String = ""

    public init() {}

    public mutating func processLine(_ line: String) -> TCSseLineOutcome {
        let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            currentEvent = ""
            return .ignore
        }
        if trimmed.hasPrefix(":") {
            return .ignore
        }
        if trimmed.hasPrefix("event:") {
            currentEvent = trimmed.dropFirst(6).trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return .ignore
        }
        guard trimmed.hasPrefix("data:") else {
            return .ignore
        }
        let raw = trimmed.dropFirst(5).trimmingCharacters(in: .whitespacesAndNewlines)
        if raw.isEmpty {
            return .ignore
        }
        if raw == "[DONE]" {
            currentEvent = ""
            return .done(repetitionHalted: false)
        }
        if let data = raw.data(using: .utf8),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            let errText = (obj["error"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
            let msgText = (obj["message"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
            if currentEvent == "error" || (errText?.isEmpty == false) {
                let reason = (errText?.isEmpty == false ? errText : nil)
                    ?? (msgText?.isEmpty == false ? msgText : nil)
                    ?? raw
                currentEvent = ""
                return .error(reason)
            }
            if currentEvent == "done" {
                let halted = (obj["repetition_halted"] as? Bool) ?? false
                currentEvent = ""
                return .done(repetitionHalted: halted)
            }
            if let d = obj["delta"] as? String {
                return .delta(d)
            }
            if let t = obj["text"] as? String {
                return .delta(t)
            }
            return .ignore
        }
        if currentEvent == "error" {
            currentEvent = ""
            return .error(raw)
        }
        if currentEvent == "done" {
            currentEvent = ""
            return .done(repetitionHalted: false)
        }
        return .delta(raw)
    }
}

public struct TCRefreshSessionSnapshot: Sendable, Equatable {
    public let accessToken: String
    public let refreshToken: String
    public let workspaceId: String
    public let deviceId: String
    public let displayName: String

    public init(
        accessToken: String,
        refreshToken: String,
        workspaceId: String,
        deviceId: String,
        displayName: String = ""
    ) {
        self.accessToken = accessToken
        self.refreshToken = refreshToken
        self.workspaceId = workspaceId
        self.deviceId = deviceId
        self.displayName = displayName
    }
}

/// Epoch-guarded single-flight token refresh coordinator preventing stale 401 responses
/// from evicting a newly signed-in user or mixing tokens/workspaceId across sessions.
public actor TCAuthRefreshCoordinator {
    private var inFlight: Task<TCRefreshSessionSnapshot, Error>? = nil
    private var inFlightEpoch: UInt64? = nil
    private var generation: UInt64 = 0

    public init() {}

    public func reset() {
        generation &+= 1
        inFlight?.cancel()
        inFlight = nil
        inFlightEpoch = nil
    }

    public func reset(
        ifEpochMatches expectedEpoch: UInt64,
        currentEpoch: @Sendable () -> UInt64
    ) {
        guard currentEpoch() == expectedEpoch else { return }
        reset()
    }

    private func persistIfValid(
        _ refreshed: TCRefreshSessionSnapshot,
        expectedGen: UInt64,
        reqEpoch: UInt64,
        currentEpoch: @Sendable () -> UInt64,
        saveRefreshedSession: @Sendable (TCRefreshSessionSnapshot) -> Void
    ) throws -> TCRefreshSessionSnapshot {
        guard expectedGen == generation,
              reqEpoch == currentEpoch(),
              !Task.isCancelled else {
            throw CancellationError()
        }
        saveRefreshedSession(refreshed)
        if inFlightEpoch == reqEpoch {
            inFlight = nil
            inFlightEpoch = nil
        }
        return refreshed
    }

    public func refresh(
        reqEpoch: UInt64,
        currentEpoch: @escaping @Sendable () -> UInt64,
        failedAccessToken: String?,
        readCurrentSession: @escaping @Sendable () -> TCRefreshSessionSnapshot?,
        saveRefreshedSession: @escaping @Sendable (TCRefreshSessionSnapshot) -> Void,
        performRefresh: @escaping @Sendable (TCRefreshSessionSnapshot) async throws -> TCRefreshSessionSnapshot,
        fallbackSession: TCRefreshSessionSnapshot
    ) async throws -> TCRefreshSessionSnapshot {
        guard reqEpoch == currentEpoch() else {
            throw CancellationError()
        }
        let capturedGen = generation
        if let failed = failedAccessToken,
           let stored = readCurrentSession(),
           !stored.accessToken.isEmpty,
           stored.accessToken != failed {
            guard capturedGen == generation, reqEpoch == currentEpoch() else {
                throw CancellationError()
            }
            return stored
        }
        if let existing = inFlight {
            guard inFlightEpoch == reqEpoch else {
                throw CancellationError()
            }
            do {
                let refreshed = try await existing.value
                guard capturedGen == generation,
                      reqEpoch == currentEpoch(),
                      !existing.isCancelled,
                      !Task.isCancelled else {
                    throw CancellationError()
                }
                return refreshed
            } catch {
                guard reqEpoch == currentEpoch() else {
                    throw CancellationError()
                }
                throw error
            }
        }
        let latest = readCurrentSession() ?? fallbackSession
        // Persist rotated tokens inside the single-flight task via actor isolation so
        // every follower is guaranteed to observe the persisted Keychain state upon wakeup,
        // and a cancelled leader view never drops a server-rotated refresh token.
        let task = Task<TCRefreshSessionSnapshot, Error> {
            let refreshed = try await performRefresh(latest)
            return try self.persistIfValid(
                refreshed,
                expectedGen: capturedGen,
                reqEpoch: reqEpoch,
                currentEpoch: currentEpoch,
                saveRefreshedSession: saveRefreshedSession
            )
        }
        inFlight = task
        inFlightEpoch = reqEpoch
        do {
            let refreshed = try await task.value
            if inFlight == task {
                inFlight = nil
                inFlightEpoch = nil
            }
            guard capturedGen == generation,
                  reqEpoch == currentEpoch(),
                  !task.isCancelled,
                  !Task.isCancelled else {
                throw CancellationError()
            }
            return refreshed
        } catch {
            if inFlight == task {
                inFlight = nil
                inFlightEpoch = nil
            }
            guard reqEpoch == currentEpoch() else {
                throw CancellationError()
            }
            throw error
        }
    }
}
