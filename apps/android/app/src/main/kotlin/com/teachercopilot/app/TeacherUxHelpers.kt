package com.teachercopilot.app

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import org.json.JSONObject
import java.util.Locale

private const val TEACHER_UX_PREFS = "tc_ui_prefs"
private const val KEY_LAST_USED_SUBJECT = "last_used_subject"

internal object TeacherPreferences {
    fun getLastUsedSubject(context: Context, fallback: String): String {
        val prefs = context.getSharedPreferences(TEACHER_UX_PREFS, Context.MODE_PRIVATE)
        return prefs.getString(KEY_LAST_USED_SUBJECT, null)?.trim()?.takeIf { it.isNotEmpty() } ?: fallback
    }

    fun saveLastUsedSubject(context: Context, subject: String) {
        val cleaned = subject.trim()
        if (cleaned.isEmpty()) return
        context.getSharedPreferences(TEACHER_UX_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_LAST_USED_SUBJECT, cleaned)
            .apply()
    }
}

internal fun openAppSystemSettings(context: Context) {
    val intent = Intent(
        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
        Uri.fromParts("package", context.packageName, null),
    ).apply {
        if (context !is Activity) {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }
    runCatching { context.startActivity(intent) }
}

internal fun localizedWorkspaceRole(role: String): String = when (role.trim().lowercase(Locale.US)) {
    "owner" -> AppI18n.s(R.string.role_owner)
    "admin" -> AppI18n.s(R.string.role_admin)
    "teacher", "member", "editor" -> AppI18n.s(R.string.role_teacher)
    "viewer", "readonly", "read_only" -> AppI18n.s(R.string.role_viewer)
    else -> role
}

internal fun localizedCommChannel(channel: String): String = when (channel.trim().lowercase(Locale.US)) {
    "wechat" -> AppI18n.s(R.string.comm_channel_wechat)
    "phone", "call" -> AppI18n.s(R.string.comm_channel_phone)
    "sms", "message" -> AppI18n.s(R.string.comm_channel_sms)
    "in_person", "in-person", "meeting", "face_to_face" -> AppI18n.s(R.string.comm_channel_in_person)
    "home_visit", "home-visit", "visit" -> AppI18n.s(R.string.comm_channel_home_visit)
    else -> channel
}

internal fun formatOutboxPayloadSummary(payloadJson: String): String {
    val obj = runCatching { JSONObject(payloadJson) }.getOrNull()
    val formatted = formatConflictPayload(obj)
    val emptyText = AppI18n.s(R.string.sync_payload_empty)
    return if (formatted == emptyText || formatted.isBlank()) {
        AppI18n.s(R.string.tasks_offline_summary_fallback)
    } else {
        formatted
    }
}

internal fun formatDeviceDisplayName(platform: String, deviceName: String): String {
    val normPlatform = platform.trim().lowercase(Locale.US)
    val platformLabel = when (normPlatform) {
        "android" -> AppI18n.s(R.string.device_platform_android)
        "ios" -> AppI18n.s(R.string.device_platform_ios)
        "web" -> AppI18n.s(R.string.device_platform_web)
        else -> platform.trim().replaceFirstChar { it.uppercaseChar() }
    }
    var cleanedName = deviceName.trim()
    val redundantPrefixes = listOf("android-", "android ", "ios-", "ios ", "web-", "web ")
    for (prefix in redundantPrefixes) {
        if (cleanedName.lowercase(Locale.US).startsWith(prefix)) {
            cleanedName = cleanedName.substring(prefix.length).trim()
            break
        }
    }
    return if (cleanedName.isBlank() || cleanedName.equals(normPlatform, ignoreCase = true)) {
        platformLabel
    } else {
        "$platformLabel · $cleanedName"
    }
}
