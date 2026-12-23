package com.teachercopilot.app

import android.content.Context
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import com.teachercopilot.core.designsystem.TeacherCopilotTheme
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext


class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        val splashScreen = installSplashScreen()
        super.onCreate(savedInstanceState)
        // Align with WatermarkCamera: remove system splash immediately on handoff without blurry cross-fade
        splashScreen.setOnExitAnimationListener { screen -> screen.remove() }
        enableEdgeToEdge()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }
        setContent {
            val prefs = remember { getSharedPreferences("tc_ui_prefs", Context.MODE_PRIVATE) }
            var themePref by remember {
                val saved = prefs.getString("theme_pref", ThemePreference.SYSTEM.name)
                mutableStateOf(
                    ThemePreference.entries.firstOrNull { it.name == saved } ?: ThemePreference.SYSTEM,
                )
            }
            var appLocale by remember {
                val initial = AppI18n.resolveInitialLocale(applicationContext)
                AppI18n.setLocale(applicationContext, initial, syncSystem = false)
                mutableStateOf(initial)
            }
            val darkTheme = when (themePref) {
                ThemePreference.SYSTEM -> isSystemInDarkTheme()
                ThemePreference.LIGHT -> false
                ThemePreference.DARK -> true
            }
            DisposableEffect(darkTheme) {
                enableEdgeToEdge(
                    statusBarStyle = if (darkTheme) {
                        SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                    } else {
                        SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT)
                    },
                    navigationBarStyle = if (darkTheme) {
                        SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                    } else {
                        SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT)
                    },
                )
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    window.isNavigationBarContrastEnforced = false
                }
                onDispose {}
            }
            CompositionLocalProvider(LocalAppLocale provides appLocale) {
                TeacherCopilotTheme(darkTheme = darkTheme) {
                    var showSplash by remember { mutableStateOf(true) }
                    LaunchedEffect(Unit) {
                        kotlinx.coroutines.delay(2000)
                        showSplash = false
                    }
                    if (showSplash) {
                        BrandLottieSplashScreen(
                            appLocale = appLocale,
                            darkTheme = darkTheme,
                            onSkip = { showSplash = false },
                        )
                    } else {
                        TeacherCopilotRoot(
                            themePref = themePref,
                            onThemeChange = { next ->
                                themePref = next
                                prefs.edit().putString("theme_pref", next.name).apply()
                            },
                            appLocale = appLocale,
                            onLocaleChange = { next ->
                                AppI18n.setLocale(applicationContext, next, syncSystem = true)
                                appLocale = next
                                prefs.edit().putString("app_locale", next.name).apply()
                            },
                        )
                    }
                }
            }
        }
    }
}


@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TeacherCopilotRoot(
    themePref: ThemePreference,
    onThemeChange: (ThemePreference) -> Unit,
    appLocale: AppLocale,
    onLocaleChange: (AppLocale) -> Unit,
) {
    val context = LocalContext.current
    val db = remember { LocalTeacherDatabase.getInstance(context.applicationContext) }
    val api = remember { LiveBackendClient() }
    val prefs = remember { context.getSharedPreferences("tc_auth_prefs", Context.MODE_PRIVATE) }
    val rootScope = rememberCoroutineScope()
    var loginEpoch by remember { mutableIntStateOf(0) }

    // Authenticated-session scope backed by a cancelable SupervisorJob recreated on login and cancelled on logout.
    var authJob by remember { mutableStateOf(SupervisorJob()) }
    var authScope by remember { mutableStateOf(CoroutineScope(Dispatchers.Main.immediate + authJob)) }
    DisposableEffect(Unit) {
        onDispose { authJob.cancel() }
    }

    var session by remember { mutableStateOf<AuthSession?>(null) }
    var sessionRestored by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        val restored = withContext(Dispatchers.IO) {
            SecureTokenStore.readAccessToken(prefs)?.let { tok ->
                AuthSession(
                    serverUrl = resolveConfiguredServerUrl(prefs),
                    accessToken = tok,
                    refreshToken = SecureTokenStore.readRefreshToken(prefs),
                    workspaceId = prefs.getString("workspace_id", "") ?: "",
                    displayName = prefs.getString("display_name", null) ?: AppI18n.s(R.string.main_teacher),
                    deviceId = prefs.getString("device_id", "android-device") ?: "android-device",
                )
            }
        }
        session = restored
        sessionRestored = true
    }

    suspend fun persistSession(s: AuthSession) {
        withContext(Dispatchers.IO) {
            SecureTokenStore.writeTokens(prefs, s.accessToken, s.refreshToken)
            prefs.edit()
                .putString("server_url", s.serverUrl)
                .putString("workspace_id", s.workspaceId)
                .putString("display_name", s.displayName)
                .putString("device_id", s.deviceId)
                .commit()
        }
        session = s
    }

    val authCoordinator = remember(rootScope, api, db, prefs) {
        SessionAuthCoordinator(
            rootScope = rootScope,
            getSession = { session },
            setSession = { session = it },
            readPersistedTokens = {
                SecureTokenStore.readAccessToken(prefs).orEmpty() to SecureTokenStore.readRefreshToken(prefs)
            },
            refreshRemoteSession = { latest -> withCancellableIo { api.refreshSession(latest) } },
            persistSession = ::persistSession,
            onEpochChanged = { next -> loginEpoch = next },
            onCancelAuthScope = { authJob.cancel() },
            onResetAuthScopeForLogin = {
                authJob.cancel()
                val freshJob = SupervisorJob()
                authJob = freshJob
                authScope = CoroutineScope(Dispatchers.Main.immediate + freshJob)
            },
            onPerformCleanup = { _, _ ->
                SecureTokenStore.clearTokens(prefs)
                prefs.edit()
                    .remove("workspace_id")
                    .remove("display_name")
                    .remove("tc_active_class_id")
                    .remove("tc_ai_conv_id")
                    .remove("sync_cursor")
                    .commit()
                runCatching { ClassReminderScheduler.cancelAll(context) }
                runCatching { OutboxSyncWorker.cancelAll(context) }
                runCatching { db.clearAllOnLogout() }
                runCatching { GradingImageCache.clearAll(context) }
                runCatching {
                    // L2: Clear exported AI chats, camera/burst captures, voice temp files under cacheDir on logout
                    listOf("exports", "ai_exports", "camera", "camera_burst", "voice", "uploads", "shared_pdfs").forEach { sub ->
                        java.io.File(context.cacheDir, sub).deleteRecursively()
                    }
                    context.cacheDir.listFiles()?.forEach { f ->
                        if (f.isFile && f.extension.lowercase() in setOf("md", "txt", "csv", "pdf", "jpg", "jpeg", "png", "webp")) {
                            f.delete()
                        }
                    }
                }
                AesTransportCrypto.clearAll()
            },
            onWorkspaceFallbackCleanup = { nextWsId ->
                clearWorkspaceScopedState(
                    context = context,
                    db = db,
                    prefs = prefs,
                    newWorkspaceId = nextWsId,
                )
            },
            onRevokeRemoteSession = { oldSession ->
                withCancellableIo { api.logout(oldSession) }
            },
        )
    }

    LaunchedEffect(authCoordinator) {
        SessionTokenEvents.onTokensRefreshed.collect { ev ->
            val cur = session ?: return@collect
            val nextWorkspaceId = ev.workspaceId.ifBlank { cur.workspaceId }
            val matchesActiveWorkspace = cur.workspaceId == ev.sourceWorkspaceId || cur.workspaceId == nextWorkspaceId
            val nextWorkspaces = ev.workspaces.ifEmpty { cur.workspaces }
            val changed = cur.accessToken != ev.accessToken ||
                (ev.refreshToken.isNotBlank() && cur.refreshToken != ev.refreshToken) ||
                cur.workspaceId != nextWorkspaceId ||
                cur.workspaces != nextWorkspaces
            if (matchesActiveWorkspace && ev.accessToken.isNotBlank() && changed) {
                val nextSession = cur.copy(
                    workspaceId = nextWorkspaceId,
                    accessToken = ev.accessToken,
                    refreshToken = ev.refreshToken.ifBlank { cur.refreshToken },
                    workspaces = nextWorkspaces,
                )
                if (nextWorkspaceId != cur.workspaceId) {
                    authCoordinator.applyExternalWorkspaceFallback(
                        nextSession = nextSession,
                        onClearWorkspaceCache = {
                            clearWorkspaceScopedState(
                                context = context,
                                db = db,
                                prefs = prefs,
                                newWorkspaceId = nextWorkspaceId,
                            )
                        },
                    )
                } else {
                    session = nextSession
                }
            }
        }
    }

    if (!sessionRestored) {
        Box(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background))
        return
    }

    if (session == null) {
        AndroidLoginScreen(
            onLogin = { serverUrl, user, pass, onError ->
                rootScope.launch {
                    try {
                        val deviceIdent = withContext(Dispatchers.IO) { DeviceIdentifierStore.getOrCreate(prefs) }
                        val s = withContext(Dispatchers.IO) { api.login(serverUrl, user, pass, deviceIdent) }
                        authCoordinator.commitLoginSession(s)
                    } catch (ce: CancellationException) {
                        throw ce
                    } catch (e: Exception) {
                        onError(toTeacherErrorMessage(context, e, R.string.main_sign_in_failed_check))
                    }
                }
            },
        )
        return
    }

    val activeSession = session ?: return
    val sessionKey = Triple(activeSession.workspaceId, activeSession.deviceId, loginEpoch)

    fun switchWorkspace(target: WorkspaceOption) {
        if (target.id.isBlank()) return
        rootScope.launch {
            authCoordinator.switchWorkspace(
                targetWorkspaceId = target.id,
                onClearWorkspaceCache = {
                    clearWorkspaceScopedState(
                        context = context,
                        db = db,
                        prefs = prefs,
                        newWorkspaceId = target.id,
                    )
                },
            )
        }
    }

    key(sessionKey) {
        TeacherCopilotSessionHost(
            activeSession = activeSession,
            sessionKey = sessionKey,
            api = api,
            db = db,
            prefs = prefs,
            authScope = authScope,
            rootScope = rootScope,
            themePref = themePref,
            onThemeChange = onThemeChange,
            appLocale = appLocale,
            onLocaleChange = onLocaleChange,
            onPersistSession = ::persistSession,
            onRequestClearSession = { revokeRemote -> authCoordinator.requestClearSession(revokeRemote = revokeRemote) },
            onSwitchWorkspace = ::switchWorkspace,
            onWithAutoRefresh = { block -> authCoordinator.withAutoRefresh { s -> block(s) } },
            onUpdateSessionAfterPasswordChange = { block -> authCoordinator.updateSessionAfterPasswordChange(block) },
        )
    }
}
