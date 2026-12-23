package com.teachercopilot.app

import androidx.compose.ui.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class FeatureAlignmentTest {

    @Test
    fun clampGradingScoreSupportsArbitraryDecimalsAndBounds() {
        assertEquals(6.0, clampGradingScore(6.0, 10.0), 1e-6)
        assertEquals(8.5, clampGradingScore(8.5, 10.0), 1e-6)
        assertEquals(9.0, clampGradingScore(9.0, 10.0), 1e-6)
        assertEquals(0.0, clampGradingScore(-2.5, 10.0), 1e-6)
        assertEquals(10.0, clampGradingScore(15.0, 10.0), 1e-6)
        assertEquals(7.25, clampGradingScore(7.254, 10.0), 1e-6)
    }

    @Test
    fun parseMathVerifyConflictDetectsConflictsAndIgnoresPassingChecks() {
        assertNull(parseMathVerifyConflict(null))
        assertNull(parseMathVerifyConflict(""))
        assertNull(parseMathVerifyConflict("""{"status":"ok","matched":true}"""))
        assertEquals(
            "expected x=4",
            parseMathVerifyConflict("""{"status":"conflict","matched":false,"reason":"expected x=4"}"""),
        )
        assertNotNull(parseMathVerifyConflict("""{"is_match":false}"""))
        assertNotNull(parseMathVerifyConflict("""{"verified":false,"note":"sign error"}"""))
    }

    @Test
    fun parseEvaluationScoreInputValidatesRangeWithoutSilentDefault() {
        assertEquals(0.0, parseEvaluationScoreInput("0")!!, 1e-6)
        assertEquals(92.5, parseEvaluationScoreInput(" 92.5 ")!!, 1e-6)
        assertEquals(100.0, parseEvaluationScoreInput("100")!!, 1e-6)
        assertNull(parseEvaluationScoreInput(""))
        assertNull(parseEvaluationScoreInput("abc"))
        assertNull(parseEvaluationScoreInput("-1"))
        assertNull(parseEvaluationScoreInput("100.5"))
    }

    @Test
    fun activeStudentsAndSearchFilterWorkConsistently() {
        val roster = listOf(
            CachedStudent("s1", "c1", "202601", "Alice Zhang", "active"),
            CachedStudent("s2", "c1", "202602", "Bob Li", "transferred"),
            CachedStudent("s3", "c1", "202603", "Charlie Wang", "active"),
        )
        val active = activeStudentsOf(roster)
        assertEquals(listOf("s1", "s3"), active.map { it.id })
        assertEquals(listOf("s1"), filterStudentsByQuery(active, "alice").map { it.id })
        assertEquals(listOf("s3"), filterStudentsByQuery(active, "202603").map { it.id })
        assertEquals(2, filterStudentsByQuery(active, "   ").size)
    }

    @Test
    fun aiMarkdownFormatterParsesHeadingsBoldBulletsAndCode() {
        val tokens = tokenizeInlineMarkdown("Hello **World** with `x=4` and **unclosed")
        assertEquals(5, tokens.size)
        assertTrue(tokens[1].bold)
        assertEquals("World", tokens[1].text)
        assertTrue(tokens[3].code)
        assertEquals("x=4", tokens[3].text)
        assertTrue(tokens[4].text.contains("**unclosed"))

        val formatted = formatAiMarkdown(
            raw = "### Lesson Plan\n- Step **One**\n* Check `formula`",
            headingColor = Color.Blue,
            codeBgColor = Color.LightGray,
        )
        val plain = formatted.text
        assertTrue(plain.contains("Lesson Plan"))
        assertFalse(plain.contains("###"))
        assertTrue(plain.contains("• Step One"))
        assertFalse(plain.contains("**"))
        assertTrue(plain.contains("• Check formula"))
        assertFalse(plain.contains("`"))
    }

    @Test
    fun sanitizeDecimalScoreInputAllowsAtMostOneDecimalPoint() {
        assertEquals("7.", sanitizeDecimalScoreInput("7."))
        assertEquals("7.52", sanitizeDecimalScoreInput("7.5.2"))
        assertEquals("10.25", sanitizeDecimalScoreInput("a10.2.5b"))
        assertEquals("", sanitizeDecimalScoreInput("abc"))
    }

    @Test
    fun markAllSubmittedPreservesAlreadyGradedStudents() {
        val students = listOf(
            HomeworkSubmissionDto("1", "s1", "Alice", "01", "pending"),
            HomeworkSubmissionDto("2", "s2", "Bob", "02", "graded"),
            HomeworkSubmissionDto("3", "s3", "Carol", "03", "missing"),
        )
        val draft = mutableMapOf("s1" to "pending", "s2" to "graded", "s3" to "missing")
        applyMarkAllSubmittedStatus(draft, students)
        assertEquals("submitted", draft["s1"])
        assertEquals("graded", draft["s2"])
        assertEquals("submitted", draft["s3"])
    }

    @Test
    fun isValidExamFullScoreEnforcesOneTo9999Point99() {
        assertFalse(isValidExamFullScore(null))
        assertFalse(isValidExamFullScore(0.0))
        assertFalse(isValidExamFullScore(0.5))
        assertFalse(isValidExamFullScore(0.99))
        assertTrue(isValidExamFullScore(1.0))
        assertTrue(isValidExamFullScore(100.0))
        assertTrue(isValidExamFullScore(9999.99))
        assertFalse(isValidExamFullScore(10000.0))
    }

    @Test
    fun gradingReviewRequestBodyStripsCropDataUrl() {
        val q = GradingQuestionDto(
            questionNo = "1",
            score = 8.5,
            maxScore = 10.0,
            studentAnswer = "x=4",
            referenceAnswer = "x=4",
            reason = "good",
            confidence = 0.95,
            cropDataUrl = "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
        )
        val fields = buildGradingReviewQuestionFields(q)
        assertFalse(fields.containsKey("crop_data_url"))
        assertEquals("1", fields["no"])
        assertEquals(8.5, fields["score"])
        assertEquals(10.0, fields["full_score"])
        assertEquals(95, fields["confidence"])
    }
}
