import CryptoKit
import Foundation
import XCTest
@testable import TeacherCopilotCore

final class AesTransportAndCompressorTests: XCTestCase {
    func testClientKeyPairProduces65ByteUncompressedX963Point() {
        let (priv, pubB64) = AesTransportPrimitives.generateClientKeyPair()
        let raw = Data(base64Encoded: pubB64)
        XCTAssertNotNil(raw)
        XCTAssertEqual(raw?.count, 65)
        XCTAssertEqual(raw?.first, 0x04)
        XCTAssertEqual(priv.publicKey.x963Representation, raw)
    }

    func testTwoPartyEcdhP256AndHkdfSha256DeriveIdenticalSymmetricKey() throws {
        // Simulate client & server keypairs performing ECDH + RFC 5869 HKDF-SHA256
        let (clientPriv, clientPubB64) = AesTransportPrimitives.generateClientKeyPair()
        let serverPriv = P256.KeyAgreement.PrivateKey()
        let serverPubB64 = serverPriv.publicKey.x963Representation.base64EncodedString()

        let saltBytes = Data((0..<16).map { UInt8($0 * 7) })
        let saltB64 = saltBytes.base64EncodedString()
        let info = AesTransportConstants.defaultHkdfInfo

        let clientDerived = try AesTransportPrimitives.deriveSessionKey(
            clientPrivateKey: clientPriv,
            serverPublicKeyBase64: serverPubB64,
            hkdfSalt: saltB64,
            hkdfInfo: info
        )
        let serverDerived = try AesTransportPrimitives.deriveSessionKey(
            clientPrivateKey: serverPriv,
            serverPublicKeyBase64: clientPubB64,
            hkdfSalt: saltB64,
            hkdfInfo: info
        )

        let clientBytes = clientDerived.withUnsafeBytes { Data($0) }
        let serverBytes = serverDerived.withUnsafeBytes { Data($0) }
        XCTAssertEqual(clientBytes.count, 32)
        XCTAssertEqual(clientBytes, serverBytes)
    }

    func testAes256GcmEnvelopeRoundTripAndWireFormat() throws {
        let key = SymmetricKey(size: .bits256)
        let plaintext = Data("{\"username_or_email\":\"teacher1\",\"password\":\"S3cret!\",\"note\":\"高三1班\"}".utf8)

        let wireData = try AesTransportPrimitives.encrypt(plaintext, using: key)
        let envelope = try JSONDecoder().decode(AesTransportEnvelope.self, from: wireData)

        XCTAssertEqual(envelope.alg, "AES-256-GCM")
        XCTAssertEqual(envelope.v, "aes-256-gcm-v1")

        let ivData = try XCTUnwrap(Data(base64Encoded: envelope.iv))
        let ctData = try XCTUnwrap(Data(base64Encoded: envelope.ct))
        XCTAssertEqual(ivData.count, 12)
        XCTAssertEqual(ctData.count, plaintext.count + 16)

        let decrypted = try AesTransportPrimitives.decrypt(wireData, using: key)
        XCTAssertEqual(decrypted, plaintext)
    }

    func testAes256GcmTamperedCiphertextFailsDecryption() throws {
        let key = SymmetricKey(size: .bits256)
        let wireData = try AesTransportPrimitives.encrypt(Data("{\"ok\":true}".utf8), using: key)
        var envelope = try JSONDecoder().decode(AesTransportEnvelope.self, from: wireData)
        var ctBytes = try XCTUnwrap(Data(base64Encoded: envelope.ct))
        ctBytes[0] ^= 0xFF
        envelope = AesTransportEnvelope(alg: envelope.alg, v: envelope.v, iv: envelope.iv, ct: ctBytes.base64EncodedString())
        let tampered = try JSONEncoder().encode(envelope)

        XCTAssertThrowsError(try AesTransportPrimitives.decrypt(tampered, using: key)) { err in
            XCTAssertEqual(err as? AesTransportError, .decryptionFailed)
        }
    }

    func testGlobWildcardMatcherMatchesFnmatchSemantics() {
        XCTAssertTrue(AesTransportPrimitives.matchesPath(
            "/api/v1/ai/conversations/conv-123/chat/stream",
            patterns: ["/api/v1/ai/conversations/*/chat/stream"]
        ))
        XCTAssertTrue(AesTransportPrimitives.matchesPath(
            "/api/v1/sync/pull?cursor=42&limit=100",
            patterns: ["/api/v1/sync/*"]
        ))
        XCTAssertTrue(AesTransportPrimitives.matchesPath(
            "/api/v1/auth/qr-login/tkt-9/confirm",
            patterns: ["/api/v1/auth/*"]
        ))
        XCTAssertTrue(AesTransportPrimitives.matchesPath(
            "/api/v1/classes/c1",
            patterns: ["/api/v1/classes/c?"]
        ))
        XCTAssertFalse(AesTransportPrimitives.matchesPath(
            "/api/v1/classes/c10",
            patterns: ["/api/v1/classes/c?"]
        ))
        XCTAssertFalse(AesTransportPrimitives.matchesPath(
            "/api/v1/files/upload",
            patterns: ["/api/v1/auth/*", "/api/v1/sync/*"]
        ))
    }

    func testWhitelistOverridesEncryptedPaths() {
        let session = AesTransportSession(
            keyId: "kid-1",
            symmetricKey: SymmetricKey(size: .bits256),
            expiresAt: Date().addingTimeInterval(600),
            enabled: true,
            whitelistPaths: [
                "/api/v1/security/handshake",
                "/api/v1/files/upload",
                "/api/v1/ai/conversations/*/chat/stream",
                "/api/v1/ai/asr/transcribe",
            ],
            encryptedPaths: [
                "/api/v1/auth/*",
                "/api/v1/ai/conversations*",
                "/api/v1/sync/*",
            ]
        )

        // Always whitelisted & explicit whitelist must NOT encrypt
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/security/handshake", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/files/upload", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/ai/conversations/abc/chat/stream", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/ai/asr/transcribe", method: "POST", session: session))

        // Non-whitelisted matching encryptedPaths MUST encrypt
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/login", method: "POST", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/ai/conversations", method: "POST", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/sync/push", method: "POST", session: session))

        // OPTIONS/HEAD never encrypt
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/login", method: "OPTIONS", session: session))

        // Disabled session never encrypts
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/login", method: "POST", session: .disabled()))
    }

    func testKeyExpiredDetectionAndBaseURLNormalization() throws {
        XCTAssertTrue(AesTransportPrimitives.isKeyExpiredResponse(statusCode: 428, bodyData: Data()))
        XCTAssertTrue(AesTransportPrimitives.isKeyExpiredResponse(
            statusCode: 400,
            bodyData: Data("{\"code\":\"AES_KEY_EXPIRED\",\"message\":\"expired\"}".utf8)
        ))
        XCTAssertFalse(AesTransportPrimitives.isKeyExpiredResponse(
            statusCode: 401,
            bodyData: Data("{\"code\":\"UNAUTHORIZED\"}".utf8)
        ))

        let loginURL = try XCTUnwrap(URL(string: "https://school.example.com:8443/api/v1/auth/login?foo=1"))
        XCTAssertEqual(AesTransportPrimitives.normalizeApiBaseURL(from: loginURL), "https://school.example.com:8443/api/v1")

        let rootURL = try XCTUnwrap(URL(string: "http://192.168.1.20:8080/health"))
        XCTAssertEqual(AesTransportPrimitives.normalizeApiBaseURL(from: rootURL), "http://192.168.1.20:8080/api/v1")
    }

    func testByteFormatterOutputsReadableUnits() {
        XCTAssertEqual(TCByteFormatter.formatBytes(512), "512 B")
        XCTAssertEqual(TCByteFormatter.formatBytes(640 * 1024), "640 KB")
        XCTAssertEqual(TCByteFormatter.formatBytes(Int(1.42 * 1024 * 1024)), "1.42 MB")
    }

    func testMandatorySensitivePathFloorEnforcedWhenSessionEnabled() {
        XCTAssertEqual(
            AesTransportConstants.mandatoryEncryptedPaths,
            [
                "/api/v1/auth/login",
                "/api/v1/auth/register",
                "/api/v1/auth/refresh",
                "/api/v1/auth/password",
                "/api/v1/auth/qr/confirm",
                "/api/v1/auth/qr-login/*/confirm",
            ]
        )

        let session = AesTransportSession(
            keyId: "kid-floor-1",
            symmetricKey: SymmetricKey(size: .bits256),
            expiresAt: Date().addingTimeInterval(600),
            enabled: true,
            whitelistPaths: ["/api/v1/auth/password", "/api/v1/auth/qr/confirm", "/api/v1/files/upload"],
            encryptedPaths: ["/api/v1/sync/*"]
        )

        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/login", method: "POST", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/register", method: "POST", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/refresh", method: "POST", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/password", method: "PUT", session: session))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/qr/confirm", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/logout", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/password", method: "OPTIONS", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/password", method: "HEAD", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/files/upload", method: "POST", session: session))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/password", method: "PUT", session: .disabled()))
    }

    func testNormalizePatternEmptyAndExplicitEmptyEncryptedPathsPolicy() {
        XCTAssertEqual(AesTransportPrimitives.normalizePattern(""), "")
        XCTAssertEqual(AesTransportPrimitives.normalizePattern("   \t\n "), "")
        XCTAssertEqual(AesTransportPrimitives.normalizePattern("/api/v1/sync/*/"), "/api/v1/sync/*")

        // Empty or whitespace patterns must never accidentally match "/"
        XCTAssertFalse(AesTransportPrimitives.matchesPath("/", patterns: [""]))
        XCTAssertFalse(AesTransportPrimitives.matchesPath("/", patterns: ["   ", "\n"]))
        XCTAssertFalse(AesTransportPrimitives.matchesPath("/api/v1/classes", patterns: ["", "   "]))

        // Distinguish absent (nil -> fallback to defaults) from explicit [] (keep empty)
        XCTAssertEqual(
            AesTransportPrimitives.resolvePolicyPaths(nil, fallback: AesTransportConstants.defaultEncryptedPaths),
            AesTransportConstants.defaultEncryptedPaths
        )
        let explicitEmpty = AesTransportPrimitives.resolvePolicyPaths([], fallback: AesTransportConstants.defaultEncryptedPaths)
        XCTAssertEqual(explicitEmpty, [])
        let whitespaceOnly = AesTransportPrimitives.resolvePolicyPaths(["", "  "], fallback: AesTransportConstants.defaultEncryptedPaths)
        XCTAssertEqual(whitespaceOnly, [])

        // With explicit empty encryptedPaths, non-mandatory routes stay plaintext while mandatory floor still encrypts
        let emptyPolicySession = AesTransportSession(
            keyId: "kid-empty-enc",
            symmetricKey: SymmetricKey(size: .bits256),
            expiresAt: Date().addingTimeInterval(600),
            enabled: true,
            whitelistPaths: [],
            encryptedPaths: explicitEmpty
        )
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/sync/push", method: "POST", session: emptyPolicySession))
        XCTAssertFalse(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/classes/c1", method: "GET", session: emptyPolicySession))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/login", method: "POST", session: emptyPolicySession))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(path: "/api/v1/auth/qr/confirm", method: "POST", session: emptyPolicySession))
    }

    func testPureSwiftGlobMatcherEdgeCases() {
        XCTAssertTrue(AesTransportPrimitives.matchesPath("/api/v1/classes/c5", patterns: ["/api/v1/classes/c[0-9]"]))
        XCTAssertFalse(AesTransportPrimitives.matchesPath("/api/v1/classes/ca", patterns: ["/api/v1/classes/c[0-9]"]))
        XCTAssertTrue(AesTransportPrimitives.matchesPath("/api/v1/classes/ca", patterns: ["/api/v1/classes/c[!0-9]"]))
        XCTAssertFalse(AesTransportPrimitives.matchesPath("/api/v1/classes/c5", patterns: ["/api/v1/classes/c[!0-9]"]))
        XCTAssertTrue(AesTransportPrimitives.matchesPath("/api/v1/a/b/c/", patterns: ["/api/v1/*/c"]))
        XCTAssertTrue(AesTransportPrimitives.matchesPath("/api/v1/test[1", patterns: ["/api/v1/test[1"]))
        XCTAssertTrue(AesTransportPrimitives.matchesPath("/api/v1/x]y", patterns: ["/api/v1/x[]a]y"]))
    }

    func testDecodeResponseIfEncryptedThrowsOnMissingKeyOrTamperedCiphertext() throws {
        let key = SymmetricKey(size: .bits256)
        let otherKey = SymmetricKey(size: .bits256)
        let plaintext = Data("{\"ok\":true,\"token\":\"abc\"}".utf8)
        let encrypted = try AesTransportPrimitives.encrypt(plaintext, using: key)

        let validSession = AesTransportSession(
            keyId: "kid-ok",
            symmetricKey: key,
            expiresAt: Date().addingTimeInterval(600),
            enabled: true
        )
        let decoded = try AesTransportPrimitives.decodeResponseIfEncrypted(
            encrypted,
            encryptedHeader: AesTransportConstants.protocolVersion,
            session: validSession
        )
        XCTAssertEqual(decoded, plaintext)

        // Missing session key must throw missingSessionKey rather than returning ciphertext.
        XCTAssertThrowsError(
            try AesTransportPrimitives.decodeResponseIfEncrypted(
                encrypted,
                encryptedHeader: AesTransportConstants.protocolVersion,
                session: .disabled()
            )
        ) { err in
            XCTAssertEqual(err as? AesTransportError, .missingSessionKey)
        }

        // Wrong key must throw decryptionFailed rather than returning ciphertext.
        let wrongKeySession = AesTransportSession(
            keyId: "kid-wrong",
            symmetricKey: otherKey,
            expiresAt: Date().addingTimeInterval(600),
            enabled: true
        )
        XCTAssertThrowsError(
            try AesTransportPrimitives.decodeResponseIfEncrypted(
                encrypted,
                encryptedHeader: AesTransportConstants.protocolVersion,
                session: wrongKeySession
            )
        ) { err in
            XCTAssertEqual(err as? AesTransportError, .decryptionFailed)
        }

        // Plaintext headerless response passes through untouched.
        let passthrough = try AesTransportPrimitives.decodeResponseIfEncrypted(
            plaintext,
            encryptedHeader: nil,
            session: .disabled()
        )
        XCTAssertEqual(passthrough, plaintext)

        // Encryption-required response detection.
        XCTAssertTrue(AesTransportPrimitives.isEncryptionRequiredResponse(
            statusCode: 400,
            bodyData: Data("{\"code\":\"AES_ENCRYPTION_REQUIRED\"}".utf8)
        ))
        XCTAssertTrue(AesTransportPrimitives.isEncryptionRequiredResponse(
            statusCode: 400,
            bodyData: Data("{\"detail\":{\"code\":\"AES_ENCRYPTION_REQUIRED\"}}".utf8)
        ))
        XCTAssertFalse(AesTransportPrimitives.isEncryptionRequiredResponse(
            statusCode: 401,
            bodyData: Data("{\"code\":\"AES_ENCRYPTION_REQUIRED\"}".utf8)
        ))
    }

    func testQrLoginAndGetRoutesEncryptAndDecryptResponsesCleanly() throws {
        XCTAssertTrue(AesTransportConstants.defaultEncryptedPaths.contains("/api/v1/auth/qr-login/*"))
        let key = SymmetricKey(size: .bits256)
        let session = AesTransportSession(
            keyId: "kid-qr-get",
            symmetricKey: key,
            expiresAt: Date().addingTimeInterval(600),
            enabled: true
        )
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(
            path: "/api/v1/auth/qr-login/tkt-abc123/status",
            method: "GET",
            session: session
        ))
        XCTAssertTrue(AesTransportPrimitives.shouldEncrypt(
            path: "/api/v1/classes/c1/students",
            method: "GET",
            session: session
        ))
        let getRespPlain = Data("{\"data\":{\"status\":\"confirmed\"}}".utf8)
        let getRespEnc = try AesTransportPrimitives.encrypt(getRespPlain, using: key)
        let decoded = try AesTransportPrimitives.decodeResponseIfEncrypted(
            getRespEnc,
            encryptedHeader: AesTransportConstants.protocolVersion,
            session: session
        )
        XCTAssertEqual(decoded, getRespPlain)
    }
}
