package com.teachercopilot.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

class ApiClientContractTest {
    @Test
    fun buildAuthorizedRequestFailsClosedWithoutWorkspace() {
        val store = InMemorySecureSessionStore()
        store.saveSession("jwt-123", "ref-123", "", "dev-android-1")
        val builder = TeacherCopilotApiRequestBuilder("https://api.example.com/api/v1", store)

        assertThrows(FailClosedSessionException::class.java) {
            builder.buildAuthorizedRequest("/classes", requireWorkspace = true)
        }
    }

    @Test
    fun buildSyncRequestIncludesBearerWorkspaceDeviceAndProtocolVersion() {
        val store = InMemorySecureSessionStore()
        store.saveSession("jwt-abc", "ref-abc", "ws-001", "dev-android-1")
        val builder = TeacherCopilotApiRequestBuilder("https://api.example.com/api/v1", store)

        val req = builder.buildAuthorizedRequest("/sync/push", method = "POST", isSyncRequest = true)
        assertEquals("https://api.example.com/api/v1/sync/push", req.url)
        assertEquals("Bearer jwt-abc", req.headers["Authorization"])
        assertEquals("ws-001", req.headers["X-Workspace-Id"])
        assertEquals("dev-android-1", req.headers["X-Device-Id"])
        assertEquals("1.0", req.headers["X-Sync-Protocol-Version"])

        store.clear()
        assertNull(store.getAccessToken())
    }
}
