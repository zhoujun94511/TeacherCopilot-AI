package com.teachercopilot.sync

enum class AttendanceStatus(val wireValue: String, val labelZh: String, val labelEn: String) {
    PRESENT("present", "出勤", "Present"),
    ABSENT("absent", "缺勤", "Absent"),
    LATE("late", "迟到", "Late"),
    LEAVE("leave", "请假", "Leave"),
    EARLY_LEAVE("early_leave", "早退", "Early Leave");

    fun displayLabel(isEnglish: Boolean = false): String = if (isEnglish) labelEn else labelZh

    companion object {
        fun fromWire(value: String): AttendanceStatus =
            entries.firstOrNull { it.wireValue == value } ?: PRESENT
    }
}

data class RollCallEntry(
    val studentId: String,
    val studentName: String,
    val status: AttendanceStatus = AttendanceStatus.PRESENT,
    val leaveRequestId: String? = null,
    val remark: String? = null,
)

data class PointLedgerEntry(
    val id: String,
    val studentId: String,
    val delta: Int,
    val reason: String,
    val isVoided: Boolean = false,
)

object CoreBusinessRules {
    /**
     * Deterministic total points computed strictly from non-voided ledger entries,
     * matching backend `/classes/{id}/points/leaderboard`.
     */
    fun computeStudentPoints(entries: List<PointLedgerEntry>, studentId: String): Int =
        entries.filter { it.studentId == studentId && !it.isVoided }.sumOf { it.delta }

    fun summarizeRollCall(entries: List<RollCallEntry>): Map<AttendanceStatus, Int> =
        AttendanceStatus.entries.associateWith { st -> entries.count { it.status == st } }
}
