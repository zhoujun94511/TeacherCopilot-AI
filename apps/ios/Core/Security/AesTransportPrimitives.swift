import CryptoKit
import Foundation

/// Wire constants and default whitelist/encrypted path rules matching the TeacherCopilot backend protocol.
public enum AesTransportConstants {
    public static let algorithm = "AES-256-GCM"
    public static let protocolVersion = "aes-256-gcm-v1"
    public static let defaultHkdfInfo = "teachercopilot-aes-transport-v1"

    public static let headerEncrypted = "X-TC-Encrypted"
    public static let headerKeyId = "X-TC-Key-Id"
    public static let headerAcceptEncrypted = "X-TC-Accept-Encrypted"

    public static let handshakePath = "/api/v1/security/handshake"
    public static let keyExpiredCode = "AES_KEY_EXPIRED"
    public static let encryptionRequiredCode = "AES_ENCRYPTION_REQUIRED"

    public static let mandatoryEncryptedPaths: [String] = [
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/password",
        "/api/v1/auth/qr/confirm",
        "/api/v1/auth/qr-login/*/confirm",
    ]

    public static let alwaysWhitelistedPaths: [String] = [
        "/api/v1/security/handshake",
        "/api/v1/security/crypto-policy",
        "/security/handshake",
        "/api/v1/health",
        "/api/v1/health/*",
        "/health",
    ]

    public static let defaultWhitelistPaths: [String] = [
        "/api/v1/security/handshake",
        "/api/v1/health",
        "/api/v1/health/*",
        "/api/v1/files/upload",
        "/api/v1/files/*",
        "/api/v1/ai/asr/transcribe",
        "/api/v1/ai/conversations/*/chat/stream",
        "/api/v1/share/*",
        "/docs*",
        "/openapi.json",
        "/redoc*",
    ]

    public static let defaultEncryptedPaths: [String] = [
        "/api/v1/auth/*",
        "/api/v1/auth/qr-login/*",
        "/api/v1/sync/*",
        "/api/v1/classes/*",
        "/api/v1/students/*",
        "/api/v1/guardians/*",
        "/api/v1/exams/*",
        "/api/v1/leaves/*",
        "/api/v1/ai/tasks*",
        "/api/v1/ai/conversations*",
        "/api/v1/recitations/*",
        "/api/v1/notifications*",
        "/api/v1/dashboard/*",
        "/api/v1/homeworks*",
        "/api/v1/homework/*",
    ]
}

public enum AesTransportError: Error, Sendable, Equatable {
    case invalidServerPublicKey
    case invalidEnvelope
    case decryptionFailed
    case missingSessionKey
    case invalidHandshakeResponse
}

public struct AesTransportEnvelope: Codable, Sendable, Equatable {
    public let alg: String
    public let v: String
    public let iv: String
    public let ct: String

    public init(alg: String, v: String, iv: String, ct: String) {
        self.alg = alg
        self.v = v
        self.iv = iv
        self.ct = ct
    }
}

public struct AesTransportSession: Sendable {
    public let keyId: String
    public let symmetricKey: SymmetricKey?
    public let expiresAt: Date
    public let enabled: Bool
    public let enforceRequired: Bool
    public let whitelistPaths: [String]
    public let encryptedPaths: [String]

    public init(
        keyId: String,
        symmetricKey: SymmetricKey?,
        expiresAt: Date,
        enabled: Bool,
        enforceRequired: Bool = false,
        whitelistPaths: [String] = AesTransportConstants.defaultWhitelistPaths,
        encryptedPaths: [String] = AesTransportConstants.defaultEncryptedPaths
    ) {
        self.keyId = keyId
        self.symmetricKey = symmetricKey
        self.expiresAt = expiresAt
        self.enabled = enabled
        self.enforceRequired = enforceRequired
        self.whitelistPaths = whitelistPaths
        self.encryptedPaths = encryptedPaths
    }

    public func isValid(at now: Date = Date()) -> Bool {
        now < expiresAt
    }

    public static func disabled(ttlSeconds: TimeInterval = 60) -> AesTransportSession {
        AesTransportSession(
            keyId: "",
            symmetricKey: nil,
            expiresAt: Date().addingTimeInterval(ttlSeconds),
            enabled: false,
            enforceRequired: false,
            whitelistPaths: AesTransportConstants.defaultWhitelistPaths,
            encryptedPaths: []
        )
    }
}

/// Pure Swift 6 / CryptoKit primitives for TeacherCopilot AES-256-GCM transport security and fnmatch path matching.
public enum AesTransportPrimitives {
    /// Decodes standard or URL-safe Base64 (tolerating missing trailing `=` padding).
    public static func decodeBase64(_ raw: String) -> Data? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if let direct = Data(base64Encoded: trimmed, options: .ignoreUnknownCharacters) {
            return direct
        }
        var normalized = trimmed
            .replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
        let rem = normalized.count % 4
        if rem > 0 {
            normalized.append(String(repeating: "=", count: 4 - rem))
        }
        return Data(base64Encoded: normalized, options: .ignoreUnknownCharacters)
    }

    /// Generates an ephemeral P-256 keypair and returns `(privateKey, base64(65-byte uncompressed X9.63 public key))`.
    public static func generateClientKeyPair() -> (privateKey: P256.KeyAgreement.PrivateKey, publicKeyBase64: String) {
        let priv = P256.KeyAgreement.PrivateKey()
        let pubB64 = priv.publicKey.x963Representation.base64EncodedString()
        return (priv, pubB64)
    }

    /// Derives the 32-byte AES-256 session key via ECDH P-256 + RFC 5869 HKDF-SHA256.
    public static func deriveSessionKey(
        clientPrivateKey: P256.KeyAgreement.PrivateKey,
        serverPublicKeyBase64: String,
        hkdfSalt: String,
        hkdfInfo: String = AesTransportConstants.defaultHkdfInfo
    ) throws -> SymmetricKey {
        guard let serverPubData = decodeBase64(serverPublicKeyBase64),
              serverPubData.count == 65,
              serverPubData.first == 0x04 else {
            throw AesTransportError.invalidServerPublicKey
        }
        let serverPubKey: P256.KeyAgreement.PublicKey
        do {
            serverPubKey = try P256.KeyAgreement.PublicKey(x963Representation: serverPubData)
        } catch {
            throw AesTransportError.invalidServerPublicKey
        }
        let sharedSecret = try clientPrivateKey.sharedSecretFromKeyAgreement(with: serverPubKey)
        let saltData: Data
        if hkdfSalt.isEmpty {
            saltData = Data()
        } else if let decoded = decodeBase64(hkdfSalt) {
            saltData = decoded
        } else {
            saltData = Data(hkdfSalt.utf8)
        }
        let info = hkdfInfo.isEmpty ? AesTransportConstants.defaultHkdfInfo : hkdfInfo
        return sharedSecret.hkdfDerivedSymmetricKey(
            using: SHA256.self,
            salt: saltData,
            sharedInfo: Data(info.utf8),
            outputByteCount: 32
        )
    }

    /// Encrypts plaintext bytes into the wire JSON envelope `{"alg":"AES-256-GCM","v":"aes-256-gcm-v1","iv":"...","ct":"..."}`.
    public static func encrypt(_ plaintext: Data, using key: SymmetricKey) throws -> Data {
        let nonce = AES.GCM.Nonce()
        let sealed = try AES.GCM.seal(plaintext, using: key, nonce: nonce)
        var ctWithTag = Data(capacity: sealed.ciphertext.count + sealed.tag.count)
        ctWithTag.append(sealed.ciphertext)
        ctWithTag.append(sealed.tag)
        let envelope = AesTransportEnvelope(
            alg: AesTransportConstants.algorithm,
            v: AesTransportConstants.protocolVersion,
            iv: Data(nonce).base64EncodedString(),
            ct: ctWithTag.base64EncodedString()
        )
        return try JSONEncoder().encode(envelope)
    }

    /// Decrypts a wire JSON envelope back into plaintext bytes.
    public static func decrypt(_ envelopeData: Data, using key: SymmetricKey) throws -> Data {
        let envelope: AesTransportEnvelope
        do {
            envelope = try JSONDecoder().decode(AesTransportEnvelope.self, from: envelopeData)
        } catch {
            throw AesTransportError.invalidEnvelope
        }
        guard envelope.v == AesTransportConstants.protocolVersion,
              envelope.alg.uppercased() == AesTransportConstants.algorithm,
              let ivData = decodeBase64(envelope.iv),
              ivData.count == 12,
              let ctData = decodeBase64(envelope.ct),
              ctData.count >= 16 else {
            throw AesTransportError.invalidEnvelope
        }
        let rawCiphertext = ctData.dropLast(16)
        let tag = ctData.suffix(16)
        do {
            let nonce = try AES.GCM.Nonce(data: ivData)
            let box = try AES.GCM.SealedBox(nonce: nonce, ciphertext: rawCiphertext, tag: tag)
            return try AES.GCM.open(box, using: key)
        } catch {
            throw AesTransportError.decryptionFailed
        }
    }

    /// Strips query/fragment components and normalizes a path for glob matching.
    public static func cleanPath(_ rawPath: String) -> String {
        var path = rawPath
        if let qIdx = path.firstIndex(of: "?") {
            path = String(path[..<qIdx])
        }
        if let fIdx = path.firstIndex(of: "#") {
            path = String(path[..<fIdx])
        }
        if path.isEmpty {
            return "/"
        }
        if !path.hasPrefix("/") {
            path = "/\(path)"
        }
        if path.count > 1 && path.hasSuffix("/") {
            path.removeLast()
        }
        return path
    }

    /// Resolves server-provided path rules: `nil` (absent) falls back to `defaults`,
    /// whereas an explicit empty array `[]` is preserved without substituting defaults.
    public static func resolvePolicyPaths(_ raw: [String]?, fallback defaults: [String]) -> [String] {
        guard let raw else {
            return defaults
        }
        return raw
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }

    /// Normalizes a glob pattern without stripping `?` wildcard characters.
    /// Empty or whitespace-only patterns return `""` so callers filter them out instead of matching `"/"`.
    public static func normalizePattern(_ rawPattern: String) -> String {
        var pattern = rawPattern.trimmingCharacters(in: .whitespacesAndNewlines)
        if pattern.isEmpty {
            return ""
        }
        if !pattern.hasPrefix("/") && !pattern.hasPrefix("*") {
            pattern = "/\(pattern)"
        }
        if pattern.count > 1 && pattern.hasSuffix("/") {
            pattern.removeLast()
        }
        return pattern
    }

    /// Glob wildcard matcher matching Python `fnmatch.fnmatch` semantics (`*`, `?`, `[seq]`, `[!seq]`).
    public static func matchesPath(_ path: String, patterns: [String]) -> Bool {
        let candidate = cleanPath(path)
        for rawPattern in patterns {
            let pattern = normalizePattern(rawPattern)
            guard !pattern.isEmpty else { continue }
            if fnmatchSingle(candidate, pattern: pattern) {
                return true
            }
        }
        return false
    }

    private enum GlobToken {
        case anyStar
        case anySingle
        case literal(Character)
        case charClass(negated: Bool, ranges: [(Character, Character)], singles: [Character])

        func matches(_ ch: Character) -> Bool {
            switch self {
            case .anyStar:
                return true
            case .anySingle:
                return true
            case .literal(let expected):
                return ch == expected
            case .charClass(let negated, let ranges, let singles):
                var hit = singles.contains(ch)
                if !hit {
                    for (lo, hi) in ranges where ch >= lo && ch <= hi {
                        hit = true
                        break
                    }
                }
                return negated ? !hit : hit
            }
        }
    }

    private static func tokenizeGlob(_ pattern: String) -> [GlobToken] {
        let chars = Array(pattern)
        var tokens: [GlobToken] = []
        tokens.reserveCapacity(chars.count)
        var i = 0
        while i < chars.count {
            let c = chars[i]
            i += 1
            if c == "*" {
                if case .anyStar = tokens.last {
                    continue
                }
                tokens.append(.anyStar)
            } else if c == "?" {
                tokens.append(.anySingle)
            } else if c == "[" {
                var j = i
                var negated = false
                if j < chars.count && chars[j] == "!" {
                    negated = true
                    j += 1
                }
                let contentStart = j
                if j < chars.count && chars[j] == "]" {
                    j += 1
                }
                while j < chars.count && chars[j] != "]" {
                    j += 1
                }
                if j >= chars.count {
                    tokens.append(.literal("["))
                } else {
                    var ranges: [(Character, Character)] = []
                    var singles: [Character] = []
                    var k = contentStart
                    while k < j {
                        if k + 2 < j && chars[k + 1] == "-" {
                            let lo = chars[k]
                            let hi = chars[k + 2]
                            if lo <= hi {
                                ranges.append((lo, hi))
                            }
                            k += 3
                        } else {
                            singles.append(chars[k])
                            k += 1
                        }
                    }
                    tokens.append(.charClass(negated: negated, ranges: ranges, singles: singles))
                    i = j + 1
                }
            } else {
                tokens.append(.literal(c))
            }
        }
        return tokens
    }

    /// Pure-Swift fnmatch glob matcher without per-call NSRegularExpression compilation.
    private static func fnmatchSingle(_ text: String, pattern: String) -> Bool {
        if pattern == text { return true }
        let tokens = tokenizeGlob(pattern)
        let chars = Array(text)
        var ti = 0
        var pi = 0
        var starPi: Int? = nil
        var starMatchTi = 0

        while ti < chars.count {
            if pi < tokens.count {
                switch tokens[pi] {
                case .anyStar:
                    starPi = pi
                    pi += 1
                    starMatchTi = ti
                    continue
                case let token where token.matches(chars[ti]):
                    pi += 1
                    ti += 1
                    continue
                default:
                    break
                }
            }
            if let sPi = starPi {
                pi = sPi + 1
                starMatchTi += 1
                ti = starMatchTi
            } else {
                return false
            }
        }
        while pi < tokens.count {
            if case .anyStar = tokens[pi] {
                pi += 1
            } else {
                break
            }
        }
        return pi == tokens.count
    }

    /// Decides whether a request to `path` with `method` is eligible for AES-256-GCM transport encryption.
    public static func shouldEncrypt(path: String, method: String, session: AesTransportSession) -> Bool {
        guard session.enabled, session.symmetricKey != nil, !session.keyId.isEmpty else {
            return false
        }
        let upperMethod = method.uppercased()
        if upperMethod == "OPTIONS" || upperMethod == "HEAD" {
            return false
        }
        if matchesPath(path, patterns: AesTransportConstants.alwaysWhitelistedPaths) {
            return false
        }
        // Client-side mandatory sensitive-path floor unioned with server encryptedPaths.
        if matchesPath(path, patterns: AesTransportConstants.mandatoryEncryptedPaths) {
            return true
        }
        if matchesPath(path, patterns: session.whitelistPaths) {
            return false
        }
        return matchesPath(path, patterns: session.encryptedPaths)
    }

    public static func isEncryptedHeader(_ value: String?) -> Bool {
        guard let v = value?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() else {
            return false
        }
        return v == AesTransportConstants.protocolVersion
    }

    /// Strictly decodes an encrypted HTTP response body; never silently falls back to raw ciphertext.
    public static func decodeResponseIfEncrypted(
        _ data: Data,
        encryptedHeader: String?,
        session: AesTransportSession
    ) throws -> Data {
        guard isEncryptedHeader(encryptedHeader), !data.isEmpty else {
            return data
        }
        guard let key = session.symmetricKey else {
            throw AesTransportError.missingSessionKey
        }
        return try decrypt(data, using: key)
    }

    public static func isKeyExpiredResponse(statusCode: Int, bodyData: Data) -> Bool {
        if statusCode == 428 {
            return true
        }
        return extractErrorCode(from: bodyData) == AesTransportConstants.keyExpiredCode
    }

    public static func isEncryptionRequiredResponse(statusCode: Int, bodyData: Data) -> Bool {
        guard statusCode == 400 else { return false }
        return extractErrorCode(from: bodyData) == AesTransportConstants.encryptionRequiredCode
    }

    private static func extractErrorCode(from bodyData: Data) -> String {
        guard !bodyData.isEmpty,
              let root = try? JSONSerialization.jsonObject(with: bodyData) as? [String: Any] else {
            return ""
        }
        return (root["code"] as? String)
            ?? ((root["detail"] as? [String: Any])?["code"] as? String)
            ?? ""
    }

    /// Resolves the canonical `/api/v1` API base URL from any endpoint URL.
    public static func normalizeApiBaseURL(from url: URL) -> String {
        guard var comps = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return url.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        }
        let path = comps.path
        if let range = path.range(of: "/api/v1", options: [.caseInsensitive]) {
            comps.path = String(path[..<range.upperBound])
        } else {
            comps.path = "/api/v1"
        }
        comps.query = nil
        comps.fragment = nil
        return (comps.string ?? url.absoluteString).trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    }
}

/// Shared byte-size formatting utility used by image compression UI & tests.
public enum TCByteFormatter {
    public static func formatBytes(_ bytes: Int) -> String {
        let clamped = max(0, bytes)
        if clamped < 1024 {
            return "\(clamped) B"
        }
        let kb = Double(clamped) / 1024.0
        if clamped < 1024 * 1024 {
            return String(format: "%.0f KB", kb)
        }
        let mb = Double(clamped) / (1024.0 * 1024.0)
        return String(format: "%.2f MB", mb)
    }
}
