package com.teachercopilot.sync

/**
 * Abstraction backed by Android Keystore (EncryptedSharedPreferences/Tink) on device
 * and in-memory store in JVM unit tests. Never stores tokens in plain SharedPreferences.
 */
interface SecureSessionStore {
    fun getAccessToken(): String?
    fun getRefreshToken(): String?
    fun getWorkspaceId(): String?
    fun getDeviceId(): String?
    fun saveSession(accessToken: String, refreshToken: String, workspaceId: String, deviceId: String)
    fun clear()
}

class InMemorySecureSessionStore : SecureSessionStore {
    private var access: String? = null
    private var refresh: String? = null
    private var workspace: String? = null
    private var device: String? = null

    override fun getAccessToken(): String? = access
    override fun getRefreshToken(): String? = refresh
    override fun getWorkspaceId(): String? = workspace
    override fun getDeviceId(): String? = device

    override fun saveSession(accessToken: String, refreshToken: String, workspaceId: String, deviceId: String) {
        access = accessToken
        refresh = refreshToken
        workspace = workspaceId
        device = deviceId
    }

    override fun clear() {
        access = null
        refresh = null
        workspace = null
        device = null
    }
}

class FailClosedSessionException(message: String) : IllegalStateException(message)

data class BuiltApiRequest(
    val url: String,
    val method: String,
    val headers: Map<String, String>,
)

class TeacherCopilotApiRequestBuilder(
    private val baseUrl: String,
    private val sessionStore: SecureSessionStore,
) {
    fun buildAuthorizedRequest(
        path: String,
        method: String = "GET",
        requireWorkspace: Boolean = true,
        isSyncRequest: Boolean = false,
    ): BuiltApiRequest {
        val token = sessionStore.getAccessToken()?.takeIf { it.isNotBlank() }
            ?: throw FailClosedSessionException("Missing access token")
        val headers = linkedMapOf(
            "Authorization" to "Bearer $token",
            "Accept" to "application/json",
        )
        if (requireWorkspace) {
            val ws = sessionStore.getWorkspaceId()?.takeIf { it.isNotBlank() }
                ?: throw FailClosedSessionException("Missing X-Workspace-Id (fail-closed)")
            headers["X-Workspace-Id"] = ws
        }
        sessionStore.getDeviceId()?.takeIf { it.isNotBlank() }?.let {
            headers["X-Device-Id"] = it
        }
        if (isSyncRequest) {
            headers["X-Sync-Protocol-Version"] = "1.0"
        }
        val cleanBase = baseUrl.trimEnd('/')
        val cleanPath = if (path.startsWith('/')) path else "/$path"
        return BuiltApiRequest(url = "$cleanBase$cleanPath", method = method, headers = headers)
    }
}
