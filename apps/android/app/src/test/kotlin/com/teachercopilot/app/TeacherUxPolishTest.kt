package com.teachercopilot.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TeacherUxPolishTest {

    @Test
    fun technicalRawMessagesAreFilteredWhileCuratedBusinessMessagesPassThrough() {
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("HTTP 422"))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("sync_error"))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("AES handshake failed (HTTP 502)"))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("java.net.SocketTimeoutException: timeout"))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("Unable to resolve host \"api.local\""))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage(null))
        assertTrue(TeacherErrorMapper.isTechnicalRawMessage("   "))

        assertFalse(TeacherErrorMapper.isTechnicalRawMessage("Username or password is incorrect"))
        assertFalse(TeacherErrorMapper.isTechnicalRawMessage("该学生本节已批准请假"))
        assertFalse(TeacherErrorMapper.isTechnicalRawMessage("当前考勤场次已锁定"))
    }

    @Test
    fun curated4xxBusinessMessagePassesThroughErrorMapper() {
        val err = HttpStatusException(422, "该学生已存在相同请假记录")
        assertEquals("该学生已存在相同请假记录", TeacherErrorMapper.toTeacherErrorMessage(null, err))
    }

    @Test
    fun deviceDisplayNameStripsRedundantPlatformPrefix() {
        assertEquals("Pixel 8", formatDeviceDisplayName("", "Android-Pixel 8").substringAfter("· ").trim())
        assertFalse(formatDeviceDisplayName("android", "Android-Xiaomi 14").contains("Android-"))
        assertFalse(formatDeviceDisplayName("ios", "iOS-iPhone 16").contains("iOS-"))
    }
}
