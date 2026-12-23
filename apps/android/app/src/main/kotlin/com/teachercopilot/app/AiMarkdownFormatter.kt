package com.teachercopilot.app

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.sp

internal data class MarkdownSpanToken(
    val text: String,
    val bold: Boolean = false,
    val code: Boolean = false,
)

internal fun tokenizeInlineMarkdown(line: String): List<MarkdownSpanToken> {
    val out = mutableListOf<MarkdownSpanToken>()
    val buf = StringBuilder()
    var i = 0
    fun flushPlain() {
        if (buf.isNotEmpty()) {
            out.add(MarkdownSpanToken(buf.toString()))
            buf.clear()
        }
    }
    while (i < line.length) {
        if (i + 1 < line.length && line[i] == '*' && line[i + 1] == '*') {
            val end = line.indexOf("**", startIndex = i + 2)
            if (end > i + 2) {
                flushPlain()
                out.add(MarkdownSpanToken(line.substring(i + 2, end), bold = true))
                i = end + 2
                continue
            }
        }
        if (line[i] == '`') {
            val end = line.indexOf('`', startIndex = i + 1)
            if (end > i + 1) {
                flushPlain()
                out.add(MarkdownSpanToken(line.substring(i + 1, end), code = true))
                i = end + 1
                continue
            }
        }
        buf.append(line[i])
        i += 1
    }
    flushPlain()
    return out
}

internal fun formatAiMarkdown(
    raw: String,
    headingColor: Color,
    codeBgColor: Color,
): AnnotatedString = buildAnnotatedString {
    val lines = raw.replace("\r\n", "\n").split('\n')
    var inCodeFence = false
    lines.forEachIndexed { idx, originalLine ->
        val trimmed = originalLine.trimStart()
        if (trimmed.startsWith("```")) {
            inCodeFence = !inCodeFence
            if (idx < lines.lastIndex) append('\n')
            return@forEachIndexed
        }
        if (inCodeFence) {
            withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBgColor, fontSize = 13.sp)) {
                append(originalLine)
            }
            if (idx < lines.lastIndex) append('\n')
            return@forEachIndexed
        }

        val headingMatch = Regex("^(#{1,4})\\s+(.+)$").find(trimmed)
        if (headingMatch != null) {
            val level = headingMatch.groupValues[1].length
            val headingText = headingMatch.groupValues[2].trim()
            val headingSize = when (level) {
                1 -> 17.sp
                2 -> 16.sp
                else -> 15.sp
            }
            withStyle(SpanStyle(fontWeight = FontWeight.Bold, fontSize = headingSize, color = headingColor)) {
                tokenizeInlineMarkdown(headingText).forEach { tok ->
                    if (tok.code) {
                        withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBgColor)) {
                            append(tok.text)
                        }
                    } else {
                        append(tok.text)
                    }
                }
            }
        } else {
            val bulletMatch = Regex("^[-*]\\s+(.+)$").find(trimmed)
            val contentLine = if (bulletMatch != null) {
                val indentCount = originalLine.length - trimmed.length
                val prefix = if (indentCount >= 2) "    • " else "• "
                append(prefix)
                bulletMatch.groupValues[1]
            } else {
                originalLine
            }
            tokenizeInlineMarkdown(contentLine).forEach { tok ->
                when {
                    tok.bold -> withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(tok.text) }
                    tok.code -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBgColor)) { append(tok.text) }
                    else -> append(tok.text)
                }
            }
        }
        if (idx < lines.lastIndex) append('\n')
    }
}
