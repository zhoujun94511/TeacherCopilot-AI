package com.teachercopilot.app

import android.app.LocaleManager
import android.content.Context
import android.content.res.Configuration
import android.os.Build
import android.os.LocaleList
import androidx.annotation.StringRes
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.util.Locale

enum class AppLocale(val code: String, val label: String, val javaLocale: Locale) {
    ZH("zh-CN", "简中", Locale.SIMPLIFIED_CHINESE),
    EN("en", "EN", Locale.ENGLISH),
}

val LocalAppLocale = compositionLocalOf { AppLocale.ZH }

/**
 * Official Android Resources-backed localization bridge.
 * All UI strings live in res/values/strings.xml (default zh-CN) and res/values-en/strings.xml.
 */
object AppI18n {
    var activeLocale: AppLocale by mutableStateOf(AppLocale.ZH)
        private set

    @Volatile
    private var localizedContext: Context? = null

    fun setLocale(context: Context, locale: AppLocale, syncSystem: Boolean = false) {
        val appCtx = context.applicationContext
        val config = Configuration(appCtx.resources.configuration)
        config.setLocale(locale.javaLocale)
        localizedContext = appCtx.createConfigurationContext(config)
        activeLocale = locale
        if (syncSystem && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            runCatching {
                appCtx.getSystemService(LocaleManager::class.java)
                    ?.applicationLocales = LocaleList.forLanguageTags(locale.code)
            }
        }
    }

    fun resolveInitialLocale(context: Context): AppLocale {
        val appCtx = context.applicationContext
        val prefs = appCtx.getSharedPreferences("tc_ui_prefs", Context.MODE_PRIVATE)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val sysLocales = runCatching {
                appCtx.getSystemService(LocaleManager::class.java)?.applicationLocales
            }.getOrNull()
            if (sysLocales != null && !sysLocales.isEmpty) {
                val tag = sysLocales.get(0)?.language.orEmpty()
                val reconciled = if (tag.equals("en", ignoreCase = true)) AppLocale.EN else AppLocale.ZH
                if (prefs.getString("app_locale", null) != reconciled.name) {
                    prefs.edit().putString("app_locale", reconciled.name).apply()
                }
                return reconciled
            }
        }
        val saved = prefs.getString("app_locale", AppLocale.ZH.name)
        return AppLocale.entries.firstOrNull { it.name == saved } ?: AppLocale.ZH
    }

    fun ensureInitialized(context: Context) {
        if (localizedContext == null) {
            setLocale(context, resolveInitialLocale(context), syncSystem = false)
        }
    }

    fun s(@StringRes resId: Int, vararg args: Any): String {
        // Read activeLocale so Compose scopes calling AppI18n.s(...) recompose immediately on locale switch.
        @Suppress("UNUSED_VARIABLE")
        val observed = activeLocale
        val ctx = localizedContext ?: return ""
        return if (args.isEmpty()) {
            runCatching { ctx.getString(resId) }.getOrDefault("")
        } else {
            runCatching {
                ctx.getString(resId, *args)
            }.recoverCatching {
                ctx.getString(resId, *args.map { it.toString() }.toTypedArray())
            }.getOrElse {
                runCatching { ctx.getString(resId) }.getOrDefault("")
            }
        }
    }

    fun localizeDisplayName(raw: String): String {
        val trimmed = raw.trim()
        return if (trimmed == "\u7cfb\u7edf\u7ba1\u7406\u5458" || trimmed.equals("System Admin", ignoreCase = true)) {
            s(R.string.profile_system_admin)
        } else {
            raw
        }
    }
}
