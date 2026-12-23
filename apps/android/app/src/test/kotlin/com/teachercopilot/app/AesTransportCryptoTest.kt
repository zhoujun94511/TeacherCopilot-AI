package com.teachercopilot.app

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec

class AesTransportCryptoTest {

    @Test
    fun ecdhP256UncompressedKeyAndHkdfAndAesGcmRoundtrip() {
        val kpg = KeyPairGenerator.getInstance("EC")
        kpg.initialize(ECGenParameterSpec("secp256r1"))
        val clientKp = kpg.generateKeyPair()
        val serverKp = kpg.generateKeyPair()

        val clientPub = clientKp.public as ECPublicKey
        val serverPub = serverKp.public as ECPublicKey

        val clientRaw65 = AesTransportCrypto.encodeUncompressedP256PublicKey(clientPub)
        val serverRaw65 = AesTransportCrypto.encodeUncompressedP256PublicKey(serverPub)
        assertEquals(65, clientRaw65.size)
        assertEquals(0x04.toByte(), clientRaw65[0])
        assertEquals(65, serverRaw65.size)
        assertEquals(0x04.toByte(), serverRaw65[0])

        val decodedServerPub = AesTransportCrypto.decodeUncompressedP256PublicKey(serverRaw65, clientPub.params)
        val decodedClientPub = AesTransportCrypto.decodeUncompressedP256PublicKey(clientRaw65, serverPub.params)

        val clientZ = AesTransportCrypto.computeEcdhSharedSecret(clientKp.private, decodedServerPub)
        val serverZ = AesTransportCrypto.computeEcdhSharedSecret(serverKp.private, decodedClientPub)
        assertEquals(32, clientZ.size)
        assertArrayEquals(clientZ, serverZ)

        val salt = ByteArray(32) { (it + 1).toByte() }
        val clientAesKey = AesTransportCrypto.deriveAesKeyHkdfSha256(clientZ, salt, AesTransportCrypto.DEFAULT_HKDF_INFO)
        val serverAesKey = AesTransportCrypto.deriveAesKeyHkdfSha256(serverZ, salt, AesTransportCrypto.DEFAULT_HKDF_INFO)
        assertEquals(32, clientAesKey.size)
        assertArrayEquals(clientAesKey, serverAesKey)

        val plaintext = """{"student":"张三","score":98.5,"notes":"AES-256-GCM"}"""
        val (iv, ctWithTag) = AesTransportCrypto.encryptGcmRaw(plaintext.toByteArray(Charsets.UTF_8), clientAesKey)
        assertEquals(12, iv.size)
        assertTrue(ctWithTag.size > plaintext.toByteArray(Charsets.UTF_8).size)

        val decrypted = AesTransportCrypto.decryptGcmRaw(iv, ctWithTag, serverAesKey)
        assertEquals(plaintext, String(decrypted, Charsets.UTF_8))
    }

    @Test
    fun bigIntToUnsigned32HandlesSignByteAndShortCoordinates() {
        val withSignBit = BigInteger(1, ByteArray(32) { 0xFF.toByte() })
        val out1 = AesTransportCrypto.bigIntToUnsigned32(withSignBit)
        assertEquals(32, out1.size)
        assertEquals(0xFF.toByte(), out1[0])

        val small = BigInteger.valueOf(0x1234)
        val out2 = AesTransportCrypto.bigIntToUnsigned32(small)
        assertEquals(32, out2.size)
        assertEquals(0x00.toByte(), out2[0])
        assertEquals(0x12.toByte(), out2[30])
        assertEquals(0x34.toByte(), out2[31])
    }

    @Test
    fun whitelistAndEncryptedPathMatchingRespectsPrecedence() {
        val session = AesTransportCrypto.AesSession(
            keyId = "k-123",
            aesKey = ByteArray(32) { 7 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
            whitelistPaths = listOf(
                "/api/v1/security/handshake",
                "/api/v1/files/upload",
                "/api/v1/ai/conversations/*/chat/stream",
            ),
            encryptedPaths = listOf(
                "/api/v1/auth/*",
                "/api/v1/ai/*",
                "/api/v1/sync/*",
            ),
        )

        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/login", "POST", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/ai/tasks/abc/review", "PUT", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/ai/tasks/abc/assign-student", "PATCH", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/auth/devices", "GET", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/security/handshake", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/files/upload", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/ai/conversations/c1/chat/stream", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/unknown/path", "POST", session))
    }

    @Test
    fun parseBaseAndPathAndFormatImageSizeWorkAsExpected() {
        val (base1, path1) = AesTransportCrypto.parseBaseAndPath("http://192.168.1.5:8080/api/v1/auth/login?foo=1")
        assertEquals("http://192.168.1.5:8080/api/v1", base1)
        assertEquals("/api/v1/auth/login", path1)

        val (base2, path2) = AesTransportCrypto.parseBaseAndPath("https://school.edu/copilot/api/v1/sync/push")
        assertEquals("https://school.edu/copilot/api/v1", base2)
        assertEquals("/api/v1/sync/push", path2)

        assertEquals("1.42 MB", TcImageCompressor.formatImageSize((1.42 * 1024 * 1024).toInt()))
        assertEquals("640 KB", TcImageCompressor.formatImageSize(640 * 1024))
        assertEquals("512 B", TcImageCompressor.formatImageSize(512))
    }

    @Test
    fun mandatorySensitivePathFloorEnforcedEvenWhenServerOmitsAuthPassword() {
        assertEquals(
            listOf(
                "/api/v1/auth/login",
                "/api/v1/auth/register",
                "/api/v1/auth/refresh",
                "/api/v1/auth/password",
                "/api/v1/auth/qr/confirm",
                "/api/v1/auth/qr-login/*/confirm",
            ),
            AesTransportCrypto.MANDATORY_ENCRYPTED_PATHS,
        )
        val session = AesTransportCrypto.AesSession(
            keyId = "k-floor",
            aesKey = ByteArray(32) { 3 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
            whitelistPaths = listOf("/api/v1/security/handshake", "/api/v1/auth/password", "", "   "),
            encryptedPaths = listOf("/api/v1/sync/*", "", "   "),
        )

        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/password", "PUT", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/qr/confirm", "POST", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/login", "POST", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/register", "POST", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/refresh", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/auth/password", "GET", session))
        // Empty/blank patterns in whitelist or encrypted lists must never match "/" or arbitrary paths.
        assertFalse(AesTransportCrypto.matchesGlob("/", ""))
        assertFalse(AesTransportCrypto.matchesGlob("/", "   "))
        assertFalse(AesTransportCrypto.matchesPath("/", listOf("", "   ", "?q=1")))
        assertFalse(AesTransportCrypto.shouldEncrypt("/", "POST", session))

        val disabled = session.copy(enabled = false)
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/auth/password", "PUT", disabled))
    }

    @Test
    fun explicitEmptyEncryptedPathsIsRespectedWhileMandatoryPathsRemainEncrypted() {
        val emptyArr = StubJsonArray(emptyList())
        val policyJson = StubJsonObject(
            mapOf(
                "whitelist_paths" to StubJsonArray(listOf("/api/v1/health", "", "   ")),
                "encrypted_paths" to emptyArr,
            ),
        )
        val (whitelist, encrypted) = AesTransportCrypto.resolvePolicyLists(policyJson)
        assertTrue(whitelist.contains("/api/v1/health"))
        assertTrue(whitelist.contains(AesTransportCrypto.HANDSHAKE_PATH))
        assertTrue(whitelist.none { it.isBlank() })
        assertTrue(encrypted.isEmpty())

        val session = AesTransportCrypto.AesSession(
            keyId = "k-empty-enc",
            aesKey = ByteArray(32) { 5 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
            whitelistPaths = whitelist,
            encryptedPaths = encrypted,
        )
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/login", "POST", session))
        assertTrue(AesTransportCrypto.shouldEncrypt("/api/v1/auth/qr/confirm", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/sync/push", "POST", session))
        assertFalse(AesTransportCrypto.shouldEncrypt("/api/v1/classes/c1/roll-call", "POST", session))
    }

    @Test
    fun invalidateIfKeyMatchesPreservesNewlyRotatedKey() {
        val baseUrl = "http://10.0.2.2:8000/api/v1"
        AesTransportCrypto.clearAll()
        val rotated = AesTransportCrypto.AesSession(
            keyId = "k_new_002",
            aesKey = ByteArray(32) { 9 },
            expiresAtMs = System.currentTimeMillis() + 60_000L,
            enabled = true,
        )
        AesTransportCrypto.putSessionForTest(baseUrl, rotated)

        // Stale 428 from old key must NOT evict the rotated session.
        AesTransportCrypto.invalidateIfKeyMatches(baseUrl, "k_old_001")
        assertNotNull(AesTransportCrypto.getCachedSession(baseUrl))
        assertEquals("k_new_002", AesTransportCrypto.getCachedSession(baseUrl)?.keyId)

        // Matching keyId MUST evict the session.
        AesTransportCrypto.invalidateIfKeyMatches(baseUrl, "k_new_002")
        assertNull(AesTransportCrypto.getCachedSession(baseUrl))
    }

    @Test
    fun emptyKeyIdConcurrentRefreshCoalescesAndNeverEvictsNewSession() {
        val baseUrl = "http://10.0.2.2:8000/api/v1"
        AesTransportCrypto.clearAll()
        val handshakeCount = java.util.concurrent.atomic.AtomicInteger(0)
        val requestStartMs = System.currentTimeMillis()
        try {
            AesTransportCrypto.handshakeOverrideForTest = {
                val n = handshakeCount.incrementAndGet()
                Thread.sleep(30)
                val created = maxOf(System.currentTimeMillis(), requestStartMs + 10L)
                AesTransportCrypto.AesSession(
                    keyId = "k_coalesced_$n",
                    aesKey = ByteArray(32) { 4 },
                    expiresAtMs = created + 60_000L,
                    enabled = true,
                    createdAtMs = created,
                )
            }
            val threads = List(6) {
                val holder = arrayOfNulls<AesTransportCrypto.AesSession>(1)
                val t = Thread {
                    holder[0] = AesTransportCrypto.getOrEstablishSession(
                        baseUrl = baseUrl,
                        forceRefresh = true,
                        failedKeyId = null,
                        requestStartedAtMs = requestStartMs,
                        clearCooldown = true,
                    )
                }
                t to holder
            }
            threads.forEach { it.first.start() }
            threads.forEach { it.first.join(5000) }

            assertEquals("Concurrent empty-keyId 400 recoveries must coalesce into 1 handshake", 1, handshakeCount.get())
            threads.forEach { (_, holder) ->
                assertEquals("k_coalesced_1", holder[0]?.keyId)
            }
            // Empty/null failedKeyId passed to invalidateIfKeyMatches must NEVER evict a valid active session.
            AesTransportCrypto.invalidateIfKeyMatches(baseUrl, null)
            assertEquals("k_coalesced_1", AesTransportCrypto.getCachedSession(baseUrl)?.keyId)
        } finally {
            AesTransportCrypto.handshakeOverrideForTest = null
            AesTransportCrypto.clearAll()
        }
    }

    @Test
    fun emptyKeyIdRefreshReplacesDisabledSession() {
        val baseUrl = "http://10.0.2.2:8000/api/v1"
        AesTransportCrypto.clearAll()
        val t0 = System.currentTimeMillis() - 100L
        AesTransportCrypto.putSessionForTest(
            baseUrl,
            AesTransportCrypto.AesSession(
                keyId = "",
                aesKey = ByteArray(0),
                expiresAtMs = t0 + 60_000L,
                enabled = false,
                createdAtMs = t0,
            ),
        )
        val handshakeCount = java.util.concurrent.atomic.AtomicInteger(0)
        try {
            AesTransportCrypto.handshakeOverrideForTest = {
                handshakeCount.incrementAndGet()
                val now = System.currentTimeMillis()
                AesTransportCrypto.AesSession(
                    keyId = "k_enabled_after_400",
                    aesKey = ByteArray(32) { 6 },
                    expiresAtMs = now + 60_000L,
                    enabled = true,
                    createdAtMs = now + 10L,
                )
            }
            val refreshed = AesTransportCrypto.getOrEstablishSession(
                baseUrl = baseUrl,
                forceRefresh = true,
                failedKeyId = null,
                requestStartedAtMs = System.currentTimeMillis(),
                clearCooldown = true,
            )
            assertEquals(1, handshakeCount.get())
            assertEquals("k_enabled_after_400", refreshed?.keyId)
            assertTrue(refreshed?.enabled == true)
        } finally {
            AesTransportCrypto.handshakeOverrideForTest = null
            AesTransportCrypto.clearAll()
        }
    }

    @Test
    fun matchesGlobNormalizesTrailingSlashesAndCachesPatterns() {
        assertTrue(AesTransportCrypto.matchesGlob("/api/v1/auth/password/", "/api/v1/auth/password"))
        assertTrue(AesTransportCrypto.matchesGlob("/api/v1/auth/password", "/api/v1/auth/password/"))
        assertTrue(AesTransportCrypto.matchesGlob("/api/v1/guardians/g-123/", "/api/v1/guardians/*"))
        assertTrue(AesTransportCrypto.matchesGlob("/api/v1/ai/providers/", "/api/v1/ai/providers"))
        assertFalse(AesTransportCrypto.matchesGlob("/api/v1/files/upload/", "/api/v1/sync/*"))
    }

    private class StubJsonArray(private val items: List<Any?>) : org.json.JSONArray() {
        override fun length(): Int = items.size
        override fun isNull(index: Int): Boolean = index !in items.indices || items[index] == null
        override fun optString(index: Int, fallback: String): String =
            (items.getOrNull(index) as? String) ?: fallback
    }

    private class StubJsonObject(private val values: Map<String, Any?>) : JSONObject() {
        override fun has(name: String?): Boolean = name != null && values.containsKey(name)
        override fun isNull(name: String?): Boolean = name == null || !values.containsKey(name) || values[name] == null
        override fun optString(name: String?, fallback: String): String =
            (values[name] as? String) ?: fallback
        override fun optJSONObject(name: String?): JSONObject? = values[name] as? JSONObject
        override fun optJSONArray(name: String?): org.json.JSONArray? = values[name] as? org.json.JSONArray
    }

    @Test
    fun parseSyncRejectedMessageReadsNestedErrorBeforeFlatFallbacks() {
        val nestedMsg = StubJsonObject(
            mapOf(
                "operation_id" to "op1",
                "status" to "rejected",
                "error" to StubJsonObject(
                    mapOf(
                        "code" to "ERR_FORBIDDEN",
                        "message" to "Not allowed to modify locked session",
                    ),
                ),
                "message" to "Should not win over nested error.message",
            ),
        )
        assertEquals("Not allowed to modify locked session", parseSyncRejectedMessage(nestedMsg))

        val nestedCodeOnly = StubJsonObject(
            mapOf(
                "operation_id" to "op2",
                "status" to "rejected",
                "error" to StubJsonObject(mapOf("code" to "ERR_INVALID_PAYLOAD")),
            ),
        )
        assertEquals("ERR_INVALID_PAYLOAD", parseSyncRejectedMessage(nestedCodeOnly))

        val flatFallback = StubJsonObject(
            mapOf(
                "operation_id" to "op3",
                "status" to "rejected",
                "error_message" to "Legacy flat error",
            ),
        )
        assertEquals("Legacy flat error", parseSyncRejectedMessage(flatFallback))
    }

    @Test
    fun genuineSocketTimeoutStillTriggersFailureCooldown() {
        val baseUrl = "http://127.0.0.1:18081/api/v1"
        AesTransportCrypto.clearAll()
        try {
            AesTransportCrypto.handshakeOverrideForTest = {
                throw java.net.SocketTimeoutException("connect timed out")
            }
            val session = AesTransportCrypto.getOrEstablishSession(baseUrl)
            assertNull(session)
            assertTrue(
                "Genuine non-cancelled SocketTimeoutException should trigger cooldown",
                AesTransportCrypto.isInFailureCooldownForTest(baseUrl),
            )
        } finally {
            AesTransportCrypto.handshakeOverrideForTest = null
            AesTransportCrypto.clearAll()
        }
    }
}
