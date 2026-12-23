package com.teachercopilot.app

import android.content.Context
import androidx.annotation.StringRes
import java.io.InterruptedIOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.util.Locale
import javax.net.ssl.SSLException

/**
 * Translates low-level network, HTTP, TLS, AES handshake, and sync exceptions into
 * warm, plain teacher-friendly messages (ZH / EN) without ever exposing raw technical jargon.
 */
object TeacherErrorMapper {
    private val TECHNICAL_PATTERNS = listOf(
        "http ",
        "http/",
        "sync_error",
        "aes ",
        "aes_",
        "handshake",
        "exception",
        "throwable",
        "socket",
        "timeout",
        "timed out",
        "failed to connect",
        "unable to resolve host",
        "econnrefused",
        "econnreset",
        "ehostunreach",
        "enetunreach",
        "enospc",
        "json",
        "org.json",
        "java.",
        "javax.",
        "kotlin.",
        "android.",
        "stacktrace",
        "nullpointer",
        "sql",
        "sqlite",
        "ssl",
        "tls",
        "x509",
        "eof",
        "broken pipe",
        "connection reset",
        "connection refused",
        "cleartext",
        "unknownhost",
        "err_",
        "traceback",
        "502 bad gateway",
        "503 service",
        "504 gateway",
        "500 internal",
        "422 unprocessable",
    )

    private fun resolveString(context: Context?, @StringRes resId: Int): String {
        val fromI18n = AppI18n.s(resId)
        if (fromI18n.isNotBlank()) return fromI18n
        return runCatching { context?.getString(resId) }.getOrNull().orEmpty()
    }

    internal fun isTechnicalRawMessage(raw: String?): Boolean {
        if (raw.isNullOrBlank()) return true
        val trimmed = raw.trim()
        if (trimmed.length > 140 || trimmed.contains('\n')) return true
        val lower = trimmed.lowercase(Locale.US)
        if (lower == "null" || lower == "error" || lower == "failed") return true
        if (TECHNICAL_PATTERNS.any { lower.contains(it) }) return true
        if (Regex("\\b[45]\\d{2}\\b").containsMatchIn(lower) && lower.contains("http")) return true
        return false
    }

    internal fun sanitizeStoredErrorMessage(
        raw: String?,
        context: Context? = null,
        @StringRes fallbackRes: Int = R.string.err_sync_failed,
    ): String {
        if (raw.isNullOrBlank()) return resolveString(context, fallbackRes)
        val lower = raw.trim().lowercase(Locale.US)
        return when {
            lower == "sync_error" -> resolveString(context, R.string.err_sync_failed)
            lower.contains("timeout") || lower.contains("timed out") -> resolveString(context, R.string.err_timeout)
            lower.contains("aes") || lower.contains("handshake") || lower.contains("ssl") ->
                resolveString(context, R.string.err_secure_connection)
            lower.contains("unknownhost") || lower.contains("failed to connect") || lower.contains("resolve host") ->
                resolveString(context, R.string.err_network_unreachable)
            !isTechnicalRawMessage(raw) -> raw.trim()
            else -> resolveString(context, fallbackRes)
        }
    }

    private fun unwrapRootNetworkCause(err: Throwable): Throwable {
        var cur: Throwable = err
        var depth = 0
        while (depth < 6) {
            if (cur is HttpStatusException ||
                cur is UnknownHostException ||
                cur is ConnectException ||
                cur is NoRouteToHostException ||
                cur is SocketTimeoutException ||
                cur is SSLException ||
                cur is SocketException
            ) {
                return cur
            }
            val next = cur.cause ?: break
            if (next === cur) break
            cur = next
            depth += 1
        }
        return err
    }

    fun toTeacherErrorMessage(
        context: Context?,
        err: Throwable?,
        @StringRes fallbackRes: Int = R.string.err_generic_retry,
    ): String {
        if (err == null) return resolveString(context, fallbackRes)
        val root = unwrapRootNetworkCause(err)
        val rawMsg = root.message?.trim().orEmpty().ifBlank { err.message?.trim().orEmpty() }
        val lower = rawMsg.lowercase(Locale.US)

        if (root is UnknownHostException || root is ConnectException || root is NoRouteToHostException || root is SocketException) {
            return resolveString(context, R.string.err_network_unreachable)
        }
        if (root is SocketTimeoutException || (root is InterruptedIOException && lower.contains("timeout"))) {
            return resolveString(context, R.string.err_timeout)
        }
        if (root is SSLException) {
            return resolveString(context, R.string.err_secure_connection)
        }
        if (lower.contains("aes handshake") || lower.contains("aes_key") || lower.contains("aes_encryption")) {
            return resolveString(context, R.string.err_secure_connection)
        }
        if (lower == "sync_error") {
            return resolveString(context, R.string.err_sync_failed)
        }
        if (root is HttpStatusException) {
            // Pass through curated, non-technical backend business messages on 4xx (except 401/413/429)
            if (root.statusCode in setOf(400, 403, 404, 409, 422) && !isTechnicalRawMessage(rawMsg)) {
                return rawMsg
            }
            return when (root.statusCode) {
                401 -> resolveString(context, R.string.err_session_expired)
                403 -> resolveString(context, R.string.err_permission_denied)
                404 -> resolveString(context, R.string.err_not_found)
                409 -> resolveString(context, R.string.err_conflict)
                413 -> resolveString(context, R.string.err_file_too_large)
                400, 422 -> resolveString(context, R.string.err_invalid_input)
                429 -> resolveString(context, R.string.err_too_many_requests)
                in 500..599 -> resolveString(context, R.string.err_server_busy)
                else -> resolveString(context, fallbackRes)
            }
        }
        if (lower.contains("unable to resolve host") || lower.contains("failed to connect") || lower.contains("network is unreachable")) {
            return resolveString(context, R.string.err_network_unreachable)
        }
        if (lower.contains("timeout") || lower.contains("timed out")) {
            return resolveString(context, R.string.err_timeout)
        }
        if (!isTechnicalRawMessage(rawMsg)) {
            return rawMsg
        }
        return resolveString(context, fallbackRes)
    }

    fun toTeacherErrorMessage(
        err: Throwable?,
        @StringRes fallbackRes: Int = R.string.err_generic_retry,
    ): String = toTeacherErrorMessage(context = null, err = err, fallbackRes = fallbackRes)
}

internal fun toTeacherErrorMessage(
    context: Context,
    err: Throwable?,
    @StringRes fallbackRes: Int = R.string.err_generic_retry,
): String = TeacherErrorMapper.toTeacherErrorMessage(context, err, fallbackRes)

internal fun toTeacherErrorMessage(
    err: Throwable?,
    @StringRes fallbackRes: Int = R.string.err_generic_retry,
): String = TeacherErrorMapper.toTeacherErrorMessage(null, err, fallbackRes)
