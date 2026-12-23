package com.teachercopilot.app

/**
 * Type-safe route definitions for Navigation Compose.
 * Replaces modal bottom-sheet stacking with genuine multi-screen navigation.
 */
internal object AppRoutes {
    const val MAIN = "main"
    const val LEAVES = "detail/leaves"
    const val POINTS = "detail/points"
    const val HOMEWORK = "detail/homework"
    const val SYNC_CONFLICTS = "detail/sync_conflicts"
    const val GRADING_STUDIO = "detail/grading_studio"
    const val STUDENT_PROFILE = "detail/student_profile/{studentId}"
    const val GRADING_REVIEW = "detail/grading_review/{taskId}"
    const val QR_LOGIN = "detail/qr_login"
    const val NOTIFICATIONS = "detail/notifications"
    const val SCHEDULES = "detail/schedules"
    const val GRADES = "detail/grades"
    const val SEAT_MAP = "detail/seat_map"
    const val WRONG_QUESTIONS = "detail/wrong_questions"
    const val RECITATIONS = "detail/recitations"
    const val ACCOUNT_SECURITY = "detail/account_security"
    const val EVALUATIONS = "detail/evaluations"

    fun studentProfile(studentId: String): String = "detail/student_profile/$studentId"
    fun gradingReview(taskId: String): String = "detail/grading_review/$taskId"
}
