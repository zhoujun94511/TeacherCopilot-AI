package com.teachercopilot.app

import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.InterruptedIOException
import java.math.BigInteger
import java.net.HttpURLConnection
import java.net.SocketTimeoutException
import java.net.URL
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import java.util.Base64
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * AES-256-GCM transport encryption with ECDH P-256 + RFC 5869 HKDF-SHA256 handshake
 * and dynamic API whitelist / encrypted-path policy synchronization.
 */
object AesTransportCrypto {
    private const val TAG = "AesTransportCrypto"

    const val ALGORITHM = "AES-256-GCM"
    const val PROTOCOL_VERSION = "aes-256-gcm-v1"
    const val HEADER_ENCRYPTED = "X-TC-Encrypted"
    const val HEADER_KEY_ID = "X-TC-Key-Id"
    const val HEADER_ACCEPT_ENCRYPTED = "X-TC-Accept-Encrypted"
    const val CODE_KEY_EXPIRED = "AES_KEY_EXPIRED"
    const val CODE_ENCRYPTION_REQUIRED = "AES_ENCRYPTION_REQUIRED"
    const val DEFAULT_HKDF_INFO = "teachercopilot-aes-transport-v1"
    const val HANDSHAKE_PATH = "/api/v1/security/handshake"

    private const val GCM_IV_BYTES = 12
    private const val GCM_TAG_BITS = 128
    private const val EXPIRY_SAFETY_MARGIN_MS = 30_000L
    private const val FAILURE_COOLDOWN_MS = 30_000L

    private val ENCRYPTABLE_METHODS = setOf("POST", "PUT", "PATCH")
    private val secureRandom = SecureRandom()

    val DEFAULT_WHITELIST_PATHS: List<String> = listOf(
        "/health",
        "/api/v1/health",
        HANDSHAKE_PATH,
        "/api/v1/files/upload",
        "/api/v1/ai/asr/transcribe",
        "/api/v1/ai/conversations/*/chat/stream",
        "/docs",
        "/openapi.json",
    )

    val MANDATORY_ENCRYPTED_PATHS: List<String> = listOf(
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/password",
        "/api/v1/auth/qr/confirm",
        "/api/v1/auth/qr-login/*/confirm",
    )

    val DEFAULT_ENCRYPTED_PATHS: List<String> = listOf(
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/password",
        "/api/v1/auth/logout",
        "/api/v1/auth/qr-login/*",
        "/api/v1/auth/qr-login/*/confirm",
        "/api/v1/auth/*",
        "/api/v1/sync/*",
        "/api/v1/ai/providers",
        "/api/v1/ai/providers/*",
        "/api/v1/ai/*",
        "/api/v1/classes/*",
        "/api/v1/students/*/guardians",
        "/api/v1/students/*",
        "/api/v1/guardians/*",
        "/api/v1/leaves/*",
        "/api/v1/homeworks/*",
        "/api/v1/recitations/*",
        "/api/v1/notifications/*",
    )

    data class AesSession(
        val keyId: String,
        val aesKey: ByteArray,
        val expiresAtMs: Long,
        val enabled: Boolean,
        val enforceRequired: Boolean = false,
        val whitelistPaths: List<String> = DEFAULT_WHITELIST_PATHS,
        val encryptedPaths: List<String> = DEFAULT_ENCRYPTED_PATHS,
        val createdAtMs: Long = System.currentTimeMillis(),
    ) {
        fun isValid(nowMs: Long = System.currentTimeMillis()): Boolean = nowMs < expiresAtMs
    }

    data class PreparedRequest(
        val body: String?,
        val headers: Map<String, String>,
        val encrypted: Boolean,
        val session: AesSession?,
    )

    private val sessionCache = ConcurrentHashMap<String, AesSession>()
    private val handshakeLocks = ConcurrentHashMap<String, Any>()
    private val failedCooldownUntil = ConcurrentHashMap<String, Long>()
    private val lastHandshakeFailedAt = ConcurrentHashMap<String, Long>()
    private val globRegexCache = ConcurrentHashMap<String, Regex>()

    @Volatile
    internal var handshakeOverrideForTest: ((String) -> AesSession)? = null

    fun invalidate(baseUrl: String) {
        val key = normalizeBaseKey(baseUrl)
        val lock = handshakeLocks.computeIfAbsent(key) { Any() }
        synchronized(lock) {
            sessionCache.remove(key)
            failedCooldownUntil.remove(key)
            lastHandshakeFailedAt.remove(key)
        }
    }

    fun invalidateIfKeyMatches(baseUrl: String, failedKeyId: String?) {
        val key = normalizeBaseKey(baseUrl)
        val lock = handshakeLocks.computeIfAbsent(key) { Any() }
        synchronized(lock) {
            failedCooldownUntil.remove(key)
            // Never evict a concurrently established valid session when failedKeyId is null/blank.
            if (failedKeyId.isNullOrBlank()) {
                val current = sessionCache[key] ?: return
                if (!current.enabled || !current.isValid()) {
                    sessionCache.remove(key, current)
                }
                return
            }
            val current = sessionCache[key] ?: return
            if (current.keyId == failedKeyId) {
                sessionCache.remove(key, current)
            }
        }
    }

    fun clearFailureCooldown(baseUrl: String) {
        val key = normalizeBaseKey(baseUrl)
        failedCooldownUntil.remove(key)
        lastHandshakeFailedAt.remove(key)
    }

    internal fun isInFailureCooldownForTest(baseUrl: String, nowMs: Long = System.currentTimeMillis()): Boolean {
        val key = normalizeBaseKey(baseUrl)
        return (failedCooldownUntil[key] ?: 0L) > nowMs
    }

    internal fun putSessionForTest(baseUrl: String, session: AesSession) {
        val key = normalizeBaseKey(baseUrl)
        sessionCache[key] = session
        failedCooldownUntil.remove(key)
        lastHandshakeFailedAt.remove(key)
    }

    fun clearAll() {
        sessionCache.clear()
        failedCooldownUntil.clear()
        lastHandshakeFailedAt.clear()
    }

    fun getCachedSession(baseUrl: String): AesSession? {
        val key = normalizeBaseKey(baseUrl)
        val cached = sessionCache[key] ?: return null
        return if (cached.isValid()) cached else null
    }

    /**
     * Resolves an active session for [baseUrl], performing an ECDH P-256 handshake if needed.
     * Falls back gracefully to null if the server does not support transport encryption.
     *
     * When [forceRefresh] is true (e.g. 428 AES_KEY_EXPIRED or 400 AES_ENCRYPTION_REQUIRED),
     * invalidation and single-flight coalescing are handled atomically inside the per-host lock
     * using [failedKeyId] and [requestStartedAtMs] so concurrent requests never evict a newly
     * established session or trigger N serial handshakes.
     */
    fun getOrEstablishSession(
        baseUrl: String,
        forceRefresh: Boolean = false,
        failedKeyId: String? = null,
        requestStartedAtMs: Long = 0L,
        clearCooldown: Boolean = false,
    ): AesSession? {
        val baseKey = normalizeBaseKey(baseUrl)
        if (!forceRefresh) {
            sessionCache[baseKey]?.takeIf { it.isValid() }?.let { return it }
            val cooldown = failedCooldownUntil[baseKey] ?: 0L
            if (System.currentTimeMillis() < cooldown) return null
        }

        val lock = handshakeLocks.computeIfAbsent(baseKey) { Any() }
        synchronized(lock) {
            val current = sessionCache[baseKey]
            if (!forceRefresh) {
                current?.takeIf { it.isValid() }?.let { return it }
                val cooldown = failedCooldownUntil[baseKey] ?: 0L
                if (System.currentTimeMillis() < cooldown) return null
            } else {
                if (current != null && current.isValid()) {
                    val rotatedByOther = !failedKeyId.isNullOrBlank() && current.keyId != failedKeyId
                    val establishedAfterRequest = failedKeyId.isNullOrBlank() &&
                        current.enabled &&
                        current.keyId.isNotBlank() &&
                        (requestStartedAtMs <= 0L || current.createdAtMs > requestStartedAtMs)
                    if (rotatedByOther || establishedAfterRequest) {
                        return current
                    }
                }
                val recentFailAt = lastHandshakeFailedAt[baseKey] ?: 0L
                if (requestStartedAtMs > 0L && recentFailAt > requestStartedAtMs) {
                    return null
                }
                if (clearCooldown) {
                    failedCooldownUntil.remove(baseKey)
                }
                if (current != null && (failedKeyId.isNullOrBlank() || current.keyId == failedKeyId || !current.isValid())) {
                    sessionCache.remove(baseKey, current)
                }
            }

            if (ActiveHttpConnectionRegistry.isCurrentThreadCancelled()) {
                throw InterruptedIOException("Transport handshake cancelled")
            }

            return try {
                val established = handshakeOverrideForTest?.invoke(baseKey) ?: performHandshake(baseKey)
                sessionCache[baseKey] = established
                failedCooldownUntil.remove(baseKey)
                lastHandshakeFailedAt.remove(baseKey)
                established
            } catch (e: Exception) {
                val isCancelled = Thread.currentThread().isInterrupted ||
                    ActiveHttpConnectionRegistry.isCurrentThreadCancelled() ||
                    (e is InterruptedIOException && e !is SocketTimeoutException)
                if (isCancelled) {
                    throw e
                }
                val failedNow = System.currentTimeMillis()
                lastHandshakeFailedAt[baseKey] = failedNow
                failedCooldownUntil[baseKey] = failedNow + FAILURE_COOLDOWN_MS
                logWarn("Transport handshake failed for $baseKey; falling back to plaintext: ${e.message}")
                null
            }
        }
    }

    /**
     * Prepares request payload and headers for [method] to [path] on [baseUrl].
     * Automatically skips whitelisted paths and non-mutating methods.
     */
    fun prepareRequest(
        baseUrl: String,
        path: String,
        method: String,
        plainBody: String?,
    ): PreparedRequest {
        val upperMethod = method.uppercase(Locale.US)
        val cleanPath = extractCanonicalPath(path)

        if (matchesGlob(cleanPath, HANDSHAKE_PATH)) {
            return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = null)
        }

        if (upperMethod == "GET" || (upperMethod == "DELETE" && plainBody == null)) {
            val session = getOrEstablishSession(baseUrl)
                ?: return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = null)
            if (!shouldRequestEncryptedResponse(cleanPath, upperMethod, session)) {
                return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = session)
            }
            val headers = mapOf(
                HEADER_KEY_ID to session.keyId,
                HEADER_ACCEPT_ENCRYPTED to PROTOCOL_VERSION,
            )
            return PreparedRequest(
                body = null,
                headers = headers,
                encrypted = false,
                session = session,
            )
        }

        if (plainBody == null || upperMethod !in ENCRYPTABLE_METHODS) {
            return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = getCachedSession(baseUrl))
        }

        val session = getOrEstablishSession(baseUrl)
            ?: return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = null)

        if (!shouldEncrypt(cleanPath, upperMethod, session)) {
            return PreparedRequest(plainBody, emptyMap(), encrypted = false, session = session)
        }

        val encryptedBody = encryptJson(plainBody, session.aesKey)
        val headers = mapOf(
            HEADER_ENCRYPTED to PROTOCOL_VERSION,
            HEADER_KEY_ID to session.keyId,
            HEADER_ACCEPT_ENCRYPTED to PROTOCOL_VERSION,
        )
        return PreparedRequest(
            body = encryptedBody,
            headers = headers,
            encrypted = true,
            session = session,
        )
    }

    fun shouldEncrypt(path: String, method: String, session: AesSession): Boolean {
        if (!session.enabled || session.aesKey.size != 32 || session.keyId.isBlank()) return false
        val upperMethod = method.uppercase(Locale.US)
        if (upperMethod !in ENCRYPTABLE_METHODS) return false

        val cleanPath = extractCanonicalPath(path)
        if (matchesGlob(cleanPath, HANDSHAKE_PATH)) return false
        if (matchesPath(cleanPath, MANDATORY_ENCRYPTED_PATHS)) return true
        if (matchesPath(cleanPath, session.whitelistPaths)) return false
        return matchesPath(cleanPath, session.encryptedPaths)
    }

    fun shouldRequestEncryptedResponse(path: String, method: String, session: AesSession): Boolean {
        if (!session.enabled || session.aesKey.size != 32 || session.keyId.isBlank()) return false
        val upperMethod = method.uppercase(Locale.US)
        if (upperMethod != "GET" && upperMethod != "DELETE") return false

        val cleanPath = extractCanonicalPath(path)
        if (matchesGlob(cleanPath, HANDSHAKE_PATH)) return false
        if (matchesPath(cleanPath, MANDATORY_ENCRYPTED_PATHS)) return true
        if (matchesPath(cleanPath, session.whitelistPaths)) return false
        return matchesPath(cleanPath, session.encryptedPaths)
    }

    fun matchesPath(path: String, patterns: List<String>): Boolean {
        val cleanPath = extractCanonicalPath(path)
        if (cleanPath.isBlank()) return false
        return patterns.any { it.isNotBlank() && matchesGlob(cleanPath, it) }
    }

    private fun normalizeGlobToken(raw: String): String {
        val trimmed = raw.substringBefore('?').trim()
        if (trimmed.isEmpty()) return ""
        return if (trimmed.length > 1) trimmed.trimEnd('/') else trimmed
    }

    internal fun matchesGlob(path: String, pattern: String): Boolean {
        val normPath = normalizeGlobToken(path)
        val normPattern = normalizeGlobToken(pattern)
        if (normPath.isEmpty() || normPattern.isEmpty()) return false
        if (normPattern == normPath) return true

        val compiled = globRegexCache.computeIfAbsent(normPattern) { pat ->
            val regexStr = buildString {
                append('^')
                for (ch in pat) {
                    when (ch) {
                        '*' -> append(".*")
                        '?' -> append('.')
                        '.', '(', ')', '+', '|', '^', '$', '@', '%', '[', ']', '{', '}', '\\' -> {
                            append('\\')
                            append(ch)
                        }
                        else -> append(ch)
                    }
                }
                append('$')
            }
            Regex(regexStr)
        }
        return compiled.matches(normPath)
    }

    internal fun encryptGcmRaw(plainBytes: ByteArray, key: ByteArray): Pair<ByteArray, ByteArray> {
        require(key.size == 32) { "AES-256 key must be 32 bytes, got ${key.size}" }
        val iv = ByteArray(GCM_IV_BYTES).also { secureRandom.nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(GCM_TAG_BITS, iv))
        val ctWithTag = cipher.doFinal(plainBytes)
        return iv to ctWithTag
    }

    internal fun decryptGcmRaw(iv: ByteArray, ctWithTag: ByteArray, key: ByteArray): ByteArray {
        require(key.size == 32) { "AES-256 key must be 32 bytes, got ${key.size}" }
        require(iv.size == GCM_IV_BYTES) { "Invalid GCM IV length: ${iv.size}" }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(GCM_TAG_BITS, iv))
        return cipher.doFinal(ctWithTag)
    }

    fun encryptJson(plainJson: String, key: ByteArray): String {
        val (iv, ctWithTag) = encryptGcmRaw(plainJson.toByteArray(Charsets.UTF_8), key)
        val encoder = Base64.getEncoder()
        return JSONObject().apply {
            put("alg", ALGORITHM)
            put("v", PROTOCOL_VERSION)
            put("iv", encoder.encodeToString(iv))
            put("ct", encoder.encodeToString(ctWithTag))
        }.toString()
    }

    fun decryptJson(envelopeJson: String, key: ByteArray): String {
        require(key.size == 32) { "AES-256 key must be 32 bytes, got ${key.size}" }
        val obj = JSONObject(envelopeJson)
        val version = obj.optString("v", PROTOCOL_VERSION)
        require(version.isBlank() || version == PROTOCOL_VERSION) {
            "Unsupported transport encryption version: $version"
        }
        val ivB64 = obj.getString("iv")
        val ctB64 = obj.getString("ct")

        val decoder = Base64.getDecoder()
        val iv = decoder.decode(ivB64)
        val ctWithTag = decoder.decode(ctB64)
        val plainBytes = decryptGcmRaw(iv, ctWithTag, key)
        return String(plainBytes, Charsets.UTF_8)
    }

    fun isEncryptedResponseHeader(headerValue: String?): Boolean =
        headerValue?.trim()?.equals(PROTOCOL_VERSION, ignoreCase = true) == true

    fun parseBaseAndPath(urlStr: String): Pair<String, String> {
        val url = URL(urlStr)
        val rawPath = url.path.orEmpty()
        val apiIdx = rawPath.indexOf("/api/v1")
        val authority = buildString {
            append(url.protocol)
            append("://")
            append(url.host)
            if (url.port != -1 && url.port != url.defaultPort) {
                append(':')
                append(url.port)
            }
        }
        return if (apiIdx >= 0) {
            val basePrefix = rawPath.substring(0, apiIdx) + "/api/v1"
            val canonicalPath = rawPath.substring(apiIdx)
            "$authority$basePrefix" to canonicalPath
        } else {
            "$authority/api/v1" to rawPath
        }
    }

    private fun performHandshake(baseKey: String): AesSession {
        val kpg = KeyPairGenerator.getInstance("EC")
        kpg.initialize(ECGenParameterSpec("secp256r1"))
        val clientKeyPair = kpg.generateKeyPair()
        val clientEcPub = clientKeyPair.public as ECPublicKey
        val clientPubBytes = encodeUncompressedP256PublicKey(clientEcPub)
        val clientPubB64 = Base64.getEncoder().encodeToString(clientPubBytes)

        val handshakeUrl = "${baseKey.trimEnd('/')}/security/handshake"
        val reqBody = JSONObject().apply {
            put("mode", "ecdh")
            put("client_pub_key", clientPubB64)
        }.toString()

        val conn = (URL(handshakeUrl).openConnection() as HttpURLConnection)
        val responseText = withTrackedConnection(conn) {
            conn.apply {
                requestMethod = "POST"
                connectTimeout = 6000
                readTimeout = 8000
                doOutput = true
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                outputStream.use { it.write(reqBody.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { BufferedReader(InputStreamReader(it, Charsets.UTF_8)).readText() } ?: "{}"
            if (code !in 200..299) {
                throw IllegalStateException("Handshake HTTP $code")
            }
            text
        }

        val root = JSONObject(responseText)
        val data = root.optJSONObject("data") ?: root
        val enabled = data.optBoolean("enabled", false)
        val enforceRequired = data.optBoolean("enforce_required", false)
        val expiresInSec = data.optLong("expires_in", 3600L).coerceAtLeast(60L)
        val (whitelist, encrypted) = resolvePolicyLists(data)

        val now = System.currentTimeMillis()
        val expiresAt = now + (expiresInSec * 1000L) - EXPIRY_SAFETY_MARGIN_MS
        if (!enabled) {
            return AesSession(
                keyId = "",
                aesKey = ByteArray(0),
                expiresAtMs = maxOf(now + 60_000L, expiresAt),
                enabled = false,
                enforceRequired = enforceRequired,
                whitelistPaths = whitelist,
                encryptedPaths = encrypted,
            )
        }

        val keyId = data.getString("key_id")
        val serverPubB64 = data.getString("server_pub_key")
        val hkdfSaltB64 = data.getString("hkdf_salt")
        val hkdfInfo = data.optString("hkdf_info", DEFAULT_HKDF_INFO).ifBlank { DEFAULT_HKDF_INFO }

        val decoder = Base64.getDecoder()
        val serverPubRaw = decoder.decode(serverPubB64)
        val serverPubKey = decodeUncompressedP256PublicKey(serverPubRaw, clientEcPub.params)
        val sharedSecretZ = computeEcdhSharedSecret(clientKeyPair.private, serverPubKey)
        val saltBytes = decoder.decode(hkdfSaltB64)
        val aesKey = deriveAesKeyHkdfSha256(sharedSecretZ, saltBytes, hkdfInfo)

        return AesSession(
            keyId = keyId,
            aesKey = aesKey,
            expiresAtMs = maxOf(now + 30_000L, expiresAt),
            enabled = true,
            enforceRequired = enforceRequired,
            whitelistPaths = whitelist,
            encryptedPaths = encrypted,
        )
    }

    internal fun computeEcdhSharedSecret(
        privateKey: java.security.PrivateKey,
        peerPublicKey: ECPublicKey,
    ): ByteArray {
        val agreement = KeyAgreement.getInstance("ECDH")
        agreement.init(privateKey)
        agreement.doPhase(peerPublicKey, true)
        val secret = agreement.generateSecret()
        return if (secret.size == 32) secret else bigIntToUnsigned32(BigInteger(1, secret))
    }

    internal fun encodeUncompressedP256PublicKey(pubKey: ECPublicKey): ByteArray {
        val point = pubKey.w
        val x = bigIntToUnsigned32(point.affineX)
        val y = bigIntToUnsigned32(point.affineY)
        return ByteArray(65).apply {
            this[0] = 0x04
            System.arraycopy(x, 0, this, 1, 32)
            System.arraycopy(y, 0, this, 33, 32)
        }
    }

    internal fun decodeUncompressedP256PublicKey(raw65: ByteArray, params: ECParameterSpec): ECPublicKey {
        require(raw65.size == 65 && raw65[0] == 0x04.toByte()) {
            "Expected 65-byte uncompressed P-256 public key (0x04 prefix), got ${raw65.size} bytes"
        }
        val x = BigInteger(1, raw65.copyOfRange(1, 33))
        val y = BigInteger(1, raw65.copyOfRange(33, 65))
        val keyFactory = KeyFactory.getInstance("EC")
        return keyFactory.generatePublic(ECPublicKeySpec(ECPoint(x, y), params)) as ECPublicKey
    }

    internal fun bigIntToUnsigned32(value: BigInteger): ByteArray {
        val raw = value.toByteArray()
        val out = ByteArray(32)
        when {
            raw.size == 32 -> System.arraycopy(raw, 0, out, 0, 32)
            raw.size == 33 && raw[0] == 0.toByte() -> System.arraycopy(raw, 1, out, 0, 32)
            raw.size < 32 -> System.arraycopy(raw, 0, out, 32 - raw.size, raw.size)
            else -> throw IllegalArgumentException("P-256 coordinate exceeds 32 bytes: ${raw.size}")
        }
        return out
    }

    internal fun deriveAesKeyHkdfSha256(
        sharedSecretZ: ByteArray,
        salt: ByteArray,
        info: String = DEFAULT_HKDF_INFO,
    ): ByteArray {
        val prk = hmacSha256(key = salt, message = sharedSecretZ)
        val infoBytes = info.toByteArray(Charsets.UTF_8)
        val expandMsg = ByteArray(infoBytes.size + 1)
        System.arraycopy(infoBytes, 0, expandMsg, 0, infoBytes.size)
        expandMsg[infoBytes.size] = 0x01
        return hmacSha256(key = prk, message = expandMsg)
    }

    private fun hmacSha256(key: ByteArray, message: ByteArray): ByteArray {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        return mac.doFinal(message)
    }

    internal fun resolvePolicyLists(data: JSONObject): Pair<List<String>, List<String>> {
        val whitelist = parseStringList(data.optJSONArray("whitelist_paths"))
            .ifEmpty { DEFAULT_WHITELIST_PATHS }
            .let { list -> if (list.any { matchesGlob(HANDSHAKE_PATH, it) }) list else list + HANDSHAKE_PATH }
        val encrypted = if (data.has("encrypted_paths") && !data.isNull("encrypted_paths")) {
            parseStringList(data.optJSONArray("encrypted_paths"))
        } else {
            DEFAULT_ENCRYPTED_PATHS
        }
        return whitelist to encrypted
    }

    private fun parseStringList(arr: JSONArray?): List<String> {
        if (arr == null) return emptyList()
        return buildList {
            for (i in 0 until arr.length()) {
                if (arr.isNull(i)) continue
                val item = arr.optString(i, "").trim()
                if (item.isNotEmpty()) add(item)
            }
        }
    }

    private fun normalizeBaseKey(baseUrl: String): String {
        val trimmed = baseUrl.trim().trimEnd('/')
        return if (trimmed.endsWith("/api/v1", ignoreCase = true)) trimmed else "$trimmed/api/v1"
    }

    private fun extractCanonicalPath(pathOrUrl: String): String {
        val raw = if (pathOrUrl.startsWith("http://", ignoreCase = true) ||
            pathOrUrl.startsWith("https://", ignoreCase = true)
        ) {
            runCatching { URL(pathOrUrl).path }.getOrDefault(pathOrUrl)
        } else {
            pathOrUrl
        }.substringBefore('?')
        val apiIdx = raw.indexOf("/api/v1")
        return if (apiIdx >= 0) raw.substring(apiIdx) else raw
    }

    private fun logWarn(msg: String) {
        runCatching { Log.w(TAG, msg) }
    }
}
