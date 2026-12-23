package com.teachercopilot.sync

import org.junit.Assert.assertEquals
import org.junit.Test

class CoreBusinessDomainTest {
    @Test
    fun pointLedgerIgnoresVoidedEntries() {
        val ledger = listOf(
            PointLedgerEntry("1", "stu-1", +5, "积极发言", isVoided = false),
            PointLedgerEntry("2", "stu-1", +3, "误录", isVoided = true),
            PointLedgerEntry("3", "stu-1", -1, "未带课本", isVoided = false),
            PointLedgerEntry("4", "stu-2", +10, "竞赛获奖", isVoided = false),
        )
        assertEquals(4, CoreBusinessRules.computeStudentPoints(ledger, "stu-1"))
        assertEquals(10, CoreBusinessRules.computeStudentPoints(ledger, "stu-2"))
    }

    @Test
    fun rollCallSummaryCountsAllFiveStatuses() {
        val entries = listOf(
            RollCallEntry("s1", "林小明", AttendanceStatus.PRESENT),
            RollCallEntry("s2", "周小红", AttendanceStatus.LEAVE, leaveRequestId = "lv-1"),
            RollCallEntry("s3", "张小刚", AttendanceStatus.LATE),
        )
        val summary = CoreBusinessRules.summarizeRollCall(entries)
        assertEquals(1, summary[AttendanceStatus.PRESENT])
        assertEquals(1, summary[AttendanceStatus.LEAVE])
        assertEquals(1, summary[AttendanceStatus.LATE])
        assertEquals(0, summary[AttendanceStatus.ABSENT])
    }
}
