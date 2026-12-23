#if canImport(SwiftUI)
import Foundation
import os

extension LiveIOSClient {
    /// Layered URLSession pools eliminating head-of-line blocking between fast API calls,
    /// large file/audio transfers, and long-lived SSE streams.
    static let apiSession: URLSession = {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 15
        cfg.timeoutIntervalForResource = 30
        cfg.httpMaximumConnectionsPerHost = 8
        cfg.urlCache = nil
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }()

    static let uploadSession: URLSession = {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 45
        cfg.timeoutIntervalForResource = 120
        cfg.httpMaximumConnectionsPerHost = 3
        cfg.urlCache = nil
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }()

    static let streamSession: URLSession = {
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 60
        cfg.timeoutIntervalForResource = 300
        cfg.httpMaximumConnectionsPerHost = 4
        cfg.urlCache = nil
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }()

    struct SyncPullChangeDTO: Sendable {
        let key: String
        let entityType: String
        let entityId: String
        let changeType: String
        let entityVersion: Int
        let payloadJSON: String
    }

    static func pullSyncChanges(session: LiveSessionInfo, cursor: Int) async throws -> (nextCursor: Int, changes: [SyncPullChangeDTO]) {
        var currentCursor = cursor
        var collectedChanges: [SyncPullChangeDTO] = []
        for _ in 0..<20 {
            try Task.checkCancellation()
            guard let url = URL(string: "\(session.serverURL)/sync/pull?cursor=\(currentCursor)&limit=100") else { throw URLError(.badURL) }
            var req = makeRequest(url)
            req.setValue("Bearer \(session.accessToken)", forHTTPHeaderField: "Authorization")
            req.setValue(session.workspaceId, forHTTPHeaderField: "X-Workspace-Id")
            req.setValue("1.0", forHTTPHeaderField: "X-Sync-Protocol-Version")
            let (data, _) = try await authorizedData(for: req, session: session)
            try Task.checkCancellation()
            let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] ?? [:]
            let d = root["data"] as? [String: Any] ?? [:]
            let rawChanges = d["changes"] as? [[String: Any]] ?? []
            for change in rawChanges {
                guard let entityType = change["entity_type"] as? String, !entityType.isEmpty,
                      let entityId = change["entity_id"] as? String, !entityId.isEmpty else { continue }
                let key = "\(entityType):\(entityId)"
                let changeType = (change["change_type"] as? String)?.lowercased() ?? "upsert"
                let version = (change["entity_version"] as? Int) ?? 1
                let payloadJSON: String
                if changeType == "delete" {
                    payloadJSON = "{}"
                } else {
                    let payloadObj: Any = {
                        if let raw = change["payload"], JSONSerialization.isValidJSONObject(raw) {
                            return raw
                        }
                        return [String: Any]()
                    }()
                    if let encoded = try? JSONSerialization.data(withJSONObject: payloadObj),
                       let str = String(data: encoded, encoding: .utf8) {
                        payloadJSON = str
                    } else {
                        payloadJSON = "{}"
                    }
                }
                collectedChanges.append(SyncPullChangeDTO(
                    key: key,
                    entityType: entityType,
                    entityId: entityId,
                    changeType: changeType,
                    entityVersion: version,
                    payloadJSON: payloadJSON
                ))
            }
            let nextCursor = (d["next_cursor"] as? Int) ?? currentCursor
            let hasMore = (d["has_more"] as? Bool) ?? false
            let progressed = nextCursor > currentCursor
            currentCursor = max(currentCursor, nextCursor)
            if !hasMore || !progressed {
                break
            }
        }
        return (currentCursor, collectedChanges)
    }
}

/// Thread-safe cached ISO8601 / DateFormatter helpers avoiding repeated main-thread allocations.
enum TCCachedDateFormatters {
    private final class Box: @unchecked Sendable {
        let isoWithFrac: ISO8601DateFormatter
        let isoStd: ISO8601DateFormatter
        let dateOnly: DateFormatter

        init() {
            let f1 = ISO8601DateFormatter()
            f1.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            self.isoWithFrac = f1

            let f2 = ISO8601DateFormatter()
            f2.formatOptions = [.withInternetDateTime]
            self.isoStd = f2

            let f3 = DateFormatter()
            f3.calendar = Calendar(identifier: .gregorian)
            f3.locale = Locale(identifier: "en_US_POSIX")
            f3.dateFormat = "yyyy-MM-dd"
            self.dateOnly = f3
        }
    }

    private static let lock = OSAllocatedUnfairLock<Box>(initialState: Box())

    static func isoString(from date: Date) -> String {
        lock.withLock { $0.isoStd.string(from: date) }
    }

    static func parseFlexibleDate(_ raw: String, isEnd: Bool, calendar: Calendar = .current) -> Date? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        return lock.withLock { box in
            if let d = box.isoWithFrac.date(from: trimmed) ?? box.isoStd.date(from: trimmed) {
                return d
            }
            if trimmed.count >= 10, let day = box.dateOnly.date(from: String(trimmed.prefix(10))) {
                return isEnd ? calendar.date(byAdding: DateComponents(day: 1, second: -1), to: day) : day
            }
            return nil
        }
    }
}
#endif
