#if canImport(SwiftUI)
import CryptoKit
import Foundation
import TeacherCopilotCore

/// Manages per-server ECDH P-256 handshakes, cached AES-256-GCM session keys, whitelist routing,
/// and transparent JSON request/response encryption with one-shot 428/AES_KEY_EXPIRED recovery.
actor AesTransportCrypto {
    static let shared = AesTransportCrypto()

    private var sessionsByBaseURL: [String: AesTransportSession] = [:]
    private var inFlightHandshakes: [String: Task<AesTransportSession, Error>] = [:]
    private var sessionGenerations: [String: UInt64] = [:]
    private var globalGeneration: UInt64 = 0

    private init() {}

    nonisolated func matchesPath(_ path: String, patterns: [String]) -> Bool {
        AesTransportPrimitives.matchesPath(path, patterns: patterns)
    }

    nonisolated func shouldEncrypt(path: String, method: String, session: AesTransportSession) -> Bool {
        AesTransportPrimitives.shouldEncrypt(path: path, method: method, session: session)
    }

    nonisolated func encrypt(_ plaintext: Data, using key: SymmetricKey) throws -> Data {
        try AesTransportPrimitives.encrypt(plaintext, using: key)
    }

    nonisolated func decrypt(_ envelopeData: Data, using key: SymmetricKey) throws -> Data {
        try AesTransportPrimitives.decrypt(envelopeData, using: key)
    }

    func currentGlobalGeneration() -> UInt64 {
        globalGeneration
    }

    func invalidate(baseURL: String, failedKeyId: String? = nil, forEncryptionRequired: Bool = false) {
        let key = Self.normalizeCacheKey(baseURL)
        if let current = sessionsByBaseURL[key] {
            if forEncryptionRequired, current.enabled, current.isValid(), !current.keyId.isEmpty {
                // Another concurrent request already established a valid encrypted session.
                return
            }
            if let failedKeyId,
               !failedKeyId.isEmpty,
               !current.keyId.isEmpty,
               current.keyId != failedKeyId {
                // Another concurrent request already rotated to a newer key.
                return
            }
            sessionGenerations[key, default: 0] &+= 1
            sessionsByBaseURL.removeValue(forKey: key)
        }
    }

    func invalidateAll() {
        globalGeneration &+= 1
        let allKeys = Set(sessionGenerations.keys)
            .union(sessionsByBaseURL.keys)
            .union(inFlightHandshakes.keys)
        for key in allKeys {
            sessionGenerations[key, default: 0] &+= 1
        }
        sessionsByBaseURL.removeAll()
        for (_, task) in inFlightHandshakes {
            task.cancel()
        }
        inFlightHandshakes.removeAll()
    }

    func invalidateAllIf(
        expectedGeneration: UInt64? = nil,
        shouldInvalidate: @Sendable () -> Bool
    ) {
        if let expectedGeneration, globalGeneration != expectedGeneration {
            return
        }
        guard shouldInvalidate() else { return }
        invalidateAll()
    }

    func invalidateAllIfGenerationMatches(_ expectedGeneration: UInt64) {
        invalidateAllIf(expectedGeneration: expectedGeneration) { true }
    }

    func ensureSession(
        for url: URL?,
        forceRefresh: Bool = false,
        urlSession: URLSession = LiveIOSClient.apiSession
    ) async throws -> AesTransportSession {
        guard let url else {
            return .disabled()
        }
        let baseURL = AesTransportPrimitives.normalizeApiBaseURL(from: url)
        return try await ensureSession(baseURL: baseURL, forceRefresh: forceRefresh, urlSession: urlSession)
    }

    func ensureSession(
        baseURL: String,
        forceRefresh: Bool = false,
        urlSession: URLSession = LiveIOSClient.apiSession
    ) async throws -> AesTransportSession {
        let normalizedBase = Self.normalizeCacheKey(baseURL)
        guard !normalizedBase.isEmpty else {
            return .disabled()
        }

        if !forceRefresh, let cached = sessionsByBaseURL[normalizedBase], cached.isValid() {
            return cached
        }

        let startGlobalGen = globalGeneration
        if !forceRefresh, let existing = inFlightHandshakes[normalizedBase] {
            do {
                let resolved = try await existing.value
                guard globalGeneration == startGlobalGen, !existing.isCancelled else {
                    throw CancellationError()
                }
                return resolved
            } catch is CancellationError {
                guard globalGeneration == startGlobalGen else {
                    throw CancellationError()
                }
                if let cached = sessionsByBaseURL[normalizedBase], cached.isValid() {
                    return cached
                }
                if let newer = inFlightHandshakes[normalizedBase], newer != existing {
                    let newerResolved = try await newer.value
                    guard globalGeneration == startGlobalGen, !newer.isCancelled else {
                        throw CancellationError()
                    }
                    return newerResolved
                }
                throw CancellationError()
            }
        }

        if forceRefresh {
            sessionGenerations[normalizedBase, default: 0] &+= 1
            inFlightHandshakes[normalizedBase]?.cancel()
            inFlightHandshakes.removeValue(forKey: normalizedBase)
        }

        let startGen = sessionGenerations[normalizedBase, default: 0]
        let task = Task<AesTransportSession, Error> {
            try await Self.performHandshake(baseURL: normalizedBase, urlSession: urlSession)
        }
        inFlightHandshakes[normalizedBase] = task
        do {
            let resolved = try await task.value
            let isCurrentTask = (inFlightHandshakes[normalizedBase] == task)
            if isCurrentTask {
                inFlightHandshakes.removeValue(forKey: normalizedBase)
            }
            if isCurrentTask
                && !task.isCancelled
                && globalGeneration == startGlobalGen
                && sessionGenerations[normalizedBase, default: 0] == startGen {
                sessionsByBaseURL[normalizedBase] = resolved
                return resolved
            }
            if globalGeneration != startGlobalGen {
                throw CancellationError()
            }
            if let cached = sessionsByBaseURL[normalizedBase], cached.isValid() {
                return cached
            }
            if let newer = inFlightHandshakes[normalizedBase], newer != task {
                let newerResolved = try await newer.value
                guard globalGeneration == startGlobalGen, !newer.isCancelled else {
                    throw CancellationError()
                }
                return newerResolved
            }
            if task.isCancelled {
                throw CancellationError()
            }
            return resolved
        } catch {
            if inFlightHandshakes[normalizedBase] == task {
                inFlightHandshakes.removeValue(forKey: normalizedBase)
            }
            if error is CancellationError, globalGeneration == startGlobalGen {
                if let cached = sessionsByBaseURL[normalizedBase], cached.isValid() {
                    return cached
                }
                if let newer = inFlightHandshakes[normalizedBase], newer != task {
                    let newerResolved = try await newer.value
                    guard globalGeneration == startGlobalGen, !newer.isCancelled else {
                        throw CancellationError()
                    }
                    return newerResolved
                }
            }
            throw error
        }
    }

    /// Prepares a wire URLRequest, encrypting JSON bodies for eligible non-whitelisted paths.
    nonisolated func prepareRequest(
        _ originalRequest: URLRequest,
        session: AesTransportSession
    ) throws -> (request: URLRequest, appliedSession: AesTransportSession?) {
        guard let url = originalRequest.url else {
            return (originalRequest, nil)
        }
        let method = (originalRequest.httpMethod ?? "GET").uppercased()
        guard shouldEncrypt(path: url.path, method: method, session: session),
              let symKey = session.symmetricKey else {
            return (originalRequest, nil)
        }

        let contentType = (originalRequest.value(forHTTPHeaderField: "Content-Type") ?? "").lowercased()
        let accept = (originalRequest.value(forHTTPHeaderField: "Accept") ?? "").lowercased()
        if contentType.hasPrefix("multipart/") || accept.contains("text/event-stream") {
            return (originalRequest, nil)
        }

        var wireRequest = originalRequest
        wireRequest.setValue(session.keyId, forHTTPHeaderField: AesTransportConstants.headerKeyId)
        wireRequest.setValue(AesTransportConstants.protocolVersion, forHTTPHeaderField: AesTransportConstants.headerAcceptEncrypted)

        if let body = originalRequest.httpBody, !body.isEmpty,
           (contentType.isEmpty || contentType.contains("application/json")) {
            let encryptedBody = try encrypt(body, using: symKey)
            wireRequest.httpBody = encryptedBody
            wireRequest.setValue("application/json", forHTTPHeaderField: "Content-Type")
            wireRequest.setValue(AesTransportConstants.protocolVersion, forHTTPHeaderField: AesTransportConstants.headerEncrypted)
        }
        return (wireRequest, session)
    }

    /// Sends a request with transparent AES-256-GCM encryption/decryption and automatic single retry on HTTP 428 / AES_KEY_EXPIRED.
    func send(
        _ plaintextRequest: URLRequest,
        urlSession: URLSession = LiveIOSClient.apiSession
    ) async throws -> (Data, URLResponse) {
        guard let url = plaintextRequest.url else {
            return try await urlSession.data(for: plaintextRequest)
        }

        // Fast-path: never handshake for always-whitelisted endpoints (handshake/health) or multipart/SSE.
        let contentType = (plaintextRequest.value(forHTTPHeaderField: "Content-Type") ?? "").lowercased()
        let accept = (plaintextRequest.value(forHTTPHeaderField: "Accept") ?? "").lowercased()
        if matchesPath(url.path, patterns: AesTransportConstants.alwaysWhitelistedPaths)
            || contentType.hasPrefix("multipart/")
            || accept.contains("text/event-stream") {
            return try await urlSession.data(for: plaintextRequest)
        }

        let baseURL = AesTransportPrimitives.normalizeApiBaseURL(from: url)
        let handshakeSession = LiveIOSClient.apiSession
        let session = try await ensureSession(baseURL: baseURL, forceRefresh: false, urlSession: handshakeSession)
        let (wireReq, appliedSession) = try prepareRequest(plaintextRequest, session: session)

        let (rawData, response) = try await urlSession.data(for: wireReq)
        let decodedData = try decodeResponseIfEncrypted(rawData, response: response, session: appliedSession ?? session)

        if let http = response as? HTTPURLResponse {
            let isKeyExpired = AesTransportPrimitives.isKeyExpiredResponse(statusCode: http.statusCode, bodyData: decodedData)
            let isEncryptionRequired = AesTransportPrimitives.isEncryptionRequiredResponse(statusCode: http.statusCode, bodyData: decodedData)
            if isKeyExpired || isEncryptionRequired {
                let candidateKeyId = appliedSession?.keyId ?? session.keyId
                invalidate(
                    baseURL: baseURL,
                    failedKeyId: candidateKeyId.isEmpty ? nil : candidateKeyId,
                    forEncryptionRequired: isEncryptionRequired
                )
                // Use forceRefresh: false so concurrent 428/400s coalesce onto one handshake or reuse an already-rotated key.
                let refreshedSession = try await ensureSession(baseURL: baseURL, forceRefresh: false, urlSession: handshakeSession)
                let (retriedReq, retriedApplied) = try prepareRequest(plaintextRequest, session: refreshedSession)
                let (retryRawData, retryResponse) = try await urlSession.data(for: retriedReq)
                let retryDecoded = try decodeResponseIfEncrypted(
                    retryRawData,
                    response: retryResponse,
                    session: retriedApplied ?? refreshedSession
                )
                return (retryDecoded, retryResponse)
            }
        }

        return (decodedData, response)
    }

    private nonisolated func decodeResponseIfEncrypted(
        _ data: Data,
        response: URLResponse,
        session: AesTransportSession
    ) throws -> Data {
        guard let http = response as? HTTPURLResponse else {
            return data
        }
        return try AesTransportPrimitives.decodeResponseIfEncrypted(
            data,
            encryptedHeader: http.value(forHTTPHeaderField: AesTransportConstants.headerEncrypted),
            session: session
        )
    }

    private static func normalizeCacheKey(_ raw: String) -> String {
        raw.trimmingCharacters(in: CharacterSet(charactersIn: "/ \n\t"))
    }

    private static func performHandshake(
        baseURL: String,
        urlSession: URLSession
    ) async throws -> AesTransportSession {
        guard let url = URL(string: "\(baseURL)/security/handshake") else {
            throw URLError(.badURL)
        }

        let (clientPrivateKey, clientPubB64) = AesTransportPrimitives.generateClientKeyPair()
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 12
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let payload: [String: Any] = [
            "mode": "ecdh",
            "client_pub_key": clientPubB64,
        ]
        req.httpBody = try JSONSerialization.data(withJSONObject: payload)

        let (data, response) = try await urlSession.data(for: req)
        guard let http = response as? HTTPURLResponse else {
            throw AesTransportError.invalidHandshakeResponse
        }
        if http.statusCode == 404 || http.statusCode == 405 || http.statusCode == 501 {
            // Legacy server without AES handshake support — explicitly allow fallback to plaintext.
            return .disabled(ttlSeconds: 300)
        }
        guard (200...299).contains(http.statusCode) else {
            throw NSError(
                domain: "TeacherCopilotAPI",
                code: http.statusCode,
                userInfo: [NSLocalizedDescriptionKey: "AES handshake failed (HTTP \(http.statusCode))"]
            )
        }

        guard let root = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw AesTransportError.invalidHandshakeResponse
        }
        let d = (root["data"] as? [String: Any]) ?? root
        guard let enabled = d["enabled"] as? Bool else {
            throw AesTransportError.invalidHandshakeResponse
        }
        let expiresIn = (d["expires_in"] as? NSNumber)?.doubleValue ?? 1800
        let enforceRequired = (d["enforce_required"] as? Bool) ?? false
        let whitelist = AesTransportPrimitives.resolvePolicyPaths(
            d["whitelist_paths"] as? [String],
            fallback: AesTransportConstants.defaultWhitelistPaths
        )
        let encrypted = AesTransportPrimitives.resolvePolicyPaths(
            d["encrypted_paths"] as? [String],
            fallback: AesTransportConstants.defaultEncryptedPaths
        )

        guard enabled else {
            return AesTransportSession(
                keyId: "",
                symmetricKey: nil,
                expiresAt: Date().addingTimeInterval(max(30, min(expiresIn, 300))),
                enabled: false,
                enforceRequired: enforceRequired,
                whitelistPaths: whitelist,
                encryptedPaths: encrypted
            )
        }

        let keyId = (d["key_id"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let serverPub = d["server_pub_key"] as? String ?? ""
        let hkdfSalt = d["hkdf_salt"] as? String ?? ""
        let hkdfInfo = (d["hkdf_info"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? AesTransportConstants.defaultHkdfInfo

        guard !keyId.isEmpty else {
            throw AesTransportError.invalidHandshakeResponse
        }
        guard !serverPub.isEmpty else {
            throw AesTransportError.invalidServerPublicKey
        }

        let symKey = try AesTransportPrimitives.deriveSessionKey(
            clientPrivateKey: clientPrivateKey,
            serverPublicKeyBase64: serverPub,
            hkdfSalt: hkdfSalt,
            hkdfInfo: hkdfInfo
        )
        // Renew proactively 30s before server key TTL expiry.
        let safeTTL = max(30, expiresIn - 30)
        return AesTransportSession(
            keyId: keyId,
            symmetricKey: symKey,
            expiresAt: Date().addingTimeInterval(safeTTL),
            enabled: true,
            enforceRequired: enforceRequired,
            whitelistPaths: whitelist,
            encryptedPaths: encrypted
        )
    }
}
#endif
