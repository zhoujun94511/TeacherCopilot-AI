package com.teachercopilot.app

import android.content.Context
import android.content.SharedPreferences
import android.provider.Settings
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.painterResource
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.tcStableSystemBarsWindowInsets
import java.util.UUID


enum class ThemePreference(val labelZh: String, val labelEn: String) {
    SYSTEM("自动", "Auto"),
    LIGHT("浅色", "Light"),
    DARK("深色", "Dark");

    fun labelFor(locale: AppLocale): String = if (locale == AppLocale.EN) labelEn else labelZh
}

internal data class NavTab(val label: String, val icon: ImageVector)
internal data class ChatBubble(
    val isUser: Boolean,
    val text: String,
    val isWelcome: Boolean = false,
    val id: String = UUID.randomUUID().toString(),
    val isError: Boolean = false,
)

internal fun normalizeServerUrl(raw: String, defaultPort: Int = 8080): String {
    var cleaned = raw
        .replace('。', '.')
        .replace('：', ':')
        .replace(Regex("\\s+"), "")
        .trimEnd('/')
    if (cleaned.isEmpty()) return ""
    val hasScheme = cleaned.startsWith("http://", ignoreCase = true) || cleaned.startsWith("https://", ignoreCase = true)
    if (!hasScheme) {
        cleaned = "http://$cleaned"
    }
    val scheme = cleaned.substringBefore("://")
    val afterScheme = cleaned.substringAfter("://")
    val hostPort = afterScheme.substringBefore("/")
    val pathPart = if ("/" in afterScheme) "/" + afterScheme.substringAfter("/") else ""
    // Bare IPv4 / localhost / .local hostname without explicit port -> append :8080 automatically
    val isBareIpv4 = hostPort.matches(Regex("^\\d{1,3}(\\.\\d{1,3}){3}$"))
    val isBareLocalHost = hostPort.equals("localhost", ignoreCase = true) ||
        (hostPort.endsWith(".local", ignoreCase = true) && !hostPort.contains(':'))
    if (scheme.equals("http", ignoreCase = true) && (isBareIpv4 || isBareLocalHost)) {
        cleaned = "$scheme://$hostPort:$defaultPort$pathPart"
    }
    if (!cleaned.endsWith("/api/v1", ignoreCase = true)) {
        cleaned = "$cleaned/api/v1"
    }
    return cleaned
}

internal fun formatServerUrlForDisplay(raw: String, defaultPort: Int = 8080): String {
    val normalized = normalizeServerUrl(raw, defaultPort)
    if (normalized.isEmpty()) return ""
    if (!normalized.startsWith("http://", ignoreCase = true)) return normalized
    val stripped = normalized
        .removePrefix("http://")
        .removePrefix("HTTP://")
        .let { if (it.endsWith("/api/v1", ignoreCase = true)) it.dropLast(7) else it }
    if (stripped.contains('/')) return normalized
    val defaultSuffix = ":$defaultPort"
    if (stripped.endsWith(defaultSuffix)) {
        val host = stripped.removeSuffix(defaultSuffix)
        val isBareHost = host.matches(Regex("^\\d{1,3}(\\.\\d{1,3}){3}$")) ||
            host.equals("localhost", ignoreCase = true) ||
            host.endsWith(".local", ignoreCase = true)
        if (isBareHost) return host
    }
    return stripped
}

internal fun resolveConfiguredServerUrl(prefs: SharedPreferences): String {
    if (!BuildConfig.ALLOW_SERVER_URL_OVERRIDE && BuildConfig.API_BASE_URL.isNotBlank()) {
        return normalizeServerUrl(BuildConfig.API_BASE_URL)
    }
    val raw = prefs.getString("server_url", BuildConfig.API_BASE_URL)?.takeIf { it.isNotBlank() }
        ?: BuildConfig.API_BASE_URL
    return normalizeServerUrl(raw)
}

@Composable
fun AndroidLoginScreen(
    onLogin: (String, String, String, (String) -> Unit) -> Unit,
) {
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("tc_auth_prefs", Context.MODE_PRIVATE) }
    val initialUrl = remember { resolveConfiguredServerUrl(prefs) }
    val allowUrlOverride = BuildConfig.ALLOW_SERVER_URL_OVERRIDE || BuildConfig.API_BASE_URL.isBlank()
    var serverUrl by remember { mutableStateOf(formatServerUrlForDisplay(initialUrl)) }
    var showServerSetting by remember { mutableStateOf(allowUrlOverride && initialUrl.isBlank()) }
    var username by remember { mutableStateOf(if (BuildConfig.DEBUG) "admin" else "") }
    var password by remember { mutableStateOf(if (BuildConfig.DEBUG) "AdminPass2026" else "") }
    var passwordVisible by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var submitting by remember { mutableStateOf(false) }

    val focusManager = LocalFocusManager.current
    val keyboardController = LocalSoftwareKeyboardController.current
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        contentWindowInsets = tcStableSystemBarsWindowInsets(),
    ) { innerPadding ->
        Box(
            contentAlignment = Alignment.TopCenter,
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding)
                .imePadding()
                .clickable(
                    interactionSource = remember { MutableInteractionSource() },
                    indication = null,
                ) {
                    focusManager.clearFocus()
                    keyboardController?.hide()
                }
                .verticalScroll(rememberScrollState()),
        ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .widthIn(max = 460.dp)
                .padding(horizontal = 24.dp, vertical = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(20.dp),
        ) {
            Spacer(Modifier.height(16.dp))
            // Stitch A00b HD Brand Logo Card (100% aligned with A00b Light/Dark originals & WatermarkCamera)
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(22.dp),
                shadowElevation = 4.dp,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.size(92.dp),
            ) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier.fillMaxSize().padding(8.dp),
                ) {
                    Image(
                        painter = painterResource(id = R.drawable.brand_logo),
                        contentDescription = "TeacherCopilot",
                        contentScale = ContentScale.Fit,
                        modifier = Modifier
                            .fillMaxSize()
                            .clip(RoundedCornerShape(14.dp)),
                    )
                }
            }
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text("TeacherCopilot", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Text(
                    AppI18n.s(R.string.app_subtitle),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            // Stitch A01 Paper-White Form Card
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(18.dp),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(20.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    OutlinedTextField(
                        value = username,
                        onValueChange = { username = it },
                        label = { Text(AppI18n.s(R.string.auth_username_or_email)) },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = password,
                        onValueChange = { password = it },
                        label = { Text(AppI18n.s(R.string.auth_password)) },
                        visualTransformation = if (passwordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { passwordVisible = !passwordVisible }) {
                                Icon(
                                    imageVector = if (passwordVisible) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                    contentDescription = if (passwordVisible) {
                                        AppI18n.s(R.string.auth_hide_password)
                                    } else {
                                        AppI18n.s(R.string.auth_show_password)
                                    },
                                )
                            }
                        },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )

                    if (allowUrlOverride) {
                        TextButton(onClick = { showServerSetting = !showServerSetting }) {
                            Text(if (showServerSetting) AppI18n.s(R.string.auth_hide_server) else AppI18n.s(R.string.auth_server_settings))
                            Icon(
                                if (showServerSetting) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                        if (showServerSetting) {
                            OutlinedTextField(
                                value = serverUrl,
                                onValueChange = { serverUrl = it },
                                label = { Text(AppI18n.s(R.string.auth_server_ip_url)) },
                                placeholder = { Text("192.168.1.10") },
                                supportingText = { Text(AppI18n.s(R.string.auth_server_ip_hint)) },
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                                shape = RoundedCornerShape(12.dp),
                                modifier = Modifier.fillMaxWidth(),
                                singleLine = true,
                            )
                        }
                    }

                    errorMsg?.let { msg ->
                        Text(msg, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                    }

                    Button(
                        enabled = !submitting,
                        onClick = {
                            val normalizedUrl = normalizeServerUrl(serverUrl)
                            if (normalizedUrl.isBlank()) {
                                errorMsg = AppI18n.s(R.string.auth_enter_server_ip_e)
                                showServerSetting = true
                                return@Button
                            }
                            serverUrl = formatServerUrlForDisplay(normalizedUrl)
                            submitting = true
                            errorMsg = null
                            onLogin(normalizedUrl, username, password) { err ->
                                submitting = false
                                errorMsg = err
                            }
                        },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = 50.dp),
                    ) {
                        Text(
                            if (submitting) AppI18n.s(R.string.auth_signing_in) else AppI18n.s(R.string.auth_sign_in),
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 16.sp,
                        )
                    }
                }
            }

            Text(
                AppI18n.s(R.string.auth_offline_roll_call_local),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        }
    }
}

@Composable
internal fun BrandLottieSplashScreen(
    appLocale: AppLocale,
    darkTheme: Boolean,
    onSkip: () -> Unit,
) {
    val context = LocalContext.current
    val reducedMotion = remember {
        runCatching {
            Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
        }.getOrDefault(false)
    }
    val cobalt = Color(0xFF1D4ED8)
    val indigo = Color(0xFF5856D6)
    val infiniteTransition = rememberInfiniteTransition(label = "splashOrbit")
    val pulseScale by infiniteTransition.animateFloat(
        initialValue = 0.92f,
        targetValue = 1.12f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1800, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "pulseScale",
    )
    val pulseAlpha by infiniteTransition.animateFloat(
        initialValue = 0.65f,
        targetValue = 0.15f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1800, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "pulseAlpha",
    )
    val outerAngle by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 2400, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "outerAngle",
    )
    val innerAngle by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = -360f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 3200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "innerAngle",
    )

    var dotPhase by remember { mutableIntStateOf(0) }
    var entranceVisible by remember { mutableStateOf(reducedMotion) }
    LaunchedEffect(reducedMotion) {
        if (!reducedMotion) {
            entranceVisible = true
            while (true) {
                kotlinx.coroutines.delay(380)
                dotPhase = (dotPhase + 1) % 3
            }
        }
    }
    val textAlpha by animateFloatAsState(
        targetValue = if (entranceVisible) 1f else 0f,
        animationSpec = tween(durationMillis = 420, easing = FastOutSlowInEasing),
        label = "splashTextAlpha",
    )
    val textOffsetY by animateFloatAsState(
        targetValue = if (entranceVisible) 0f else 8f,
        animationSpec = tween(durationMillis = 420, easing = FastOutSlowInEasing),
        label = "splashTextOffset",
    )

    Surface(
        color = MaterialTheme.colorScheme.background,
        modifier = Modifier
            .fillMaxSize()
            .clickable(
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
                onClick = onSkip,
            ),
    ) {
        Column(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // 1:1 aligned with iOS BrandLottieSplashView: 240dp GPU-accelerated orbital rings + 112dp BrandLogo card
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier.size(240.dp),
            ) {
                if (!reducedMotion) {
                    Canvas(modifier = Modifier.fillMaxSize()) {
                        val center = Offset(size.width / 2f, size.height / 2f)

                        // 1. Outer pulsing cobalt ring (196dp)
                        val pulseRadius = (196.dp.toPx() / 2f) * pulseScale
                        drawCircle(
                            color = cobalt.copy(alpha = 0.18f * pulseAlpha),
                            radius = pulseRadius,
                            center = center,
                            style = Stroke(width = 2.dp.toPx()),
                        )

                        // 2. Middle cobalt sweeping arc (172dp, 0.05..0.42 -> 133 deg)
                        val midDia = 172.dp.toPx()
                        drawArc(
                            color = cobalt,
                            startAngle = outerAngle + 18f,
                            sweepAngle = 133f,
                            useCenter = false,
                            topLeft = Offset(center.x - midDia / 2f, center.y - midDia / 2f),
                            size = Size(midDia, midDia),
                            style = Stroke(width = 3.5.dp.toPx(), cap = StrokeCap.Round),
                        )

                        // 3. Inner indigo counter-rotating arc (150dp, 0.55..0.86 -> 112 deg)
                        val innerDia = 150.dp.toPx()
                        drawArc(
                            color = indigo.copy(alpha = 0.75f),
                            startAngle = innerAngle + 198f,
                            sweepAngle = 112f,
                            useCenter = false,
                            topLeft = Offset(center.x - innerDia / 2f, center.y - innerDia / 2f),
                            size = Size(innerDia, innerDia),
                            style = Stroke(width = 2.5.dp.toPx(), cap = StrokeCap.Round),
                        )
                    }
                }
                Surface(
                    color = if (darkTheme) Color(0xFF1E1F26) else Color.White,
                    shape = RoundedCornerShape(24.dp),
                    shadowElevation = 6.dp,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                    modifier = Modifier.size(112.dp),
                ) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier.fillMaxSize().padding(10.dp),
                    ) {
                        Image(
                            painter = painterResource(id = R.drawable.brand_logo),
                            contentDescription = "TeacherCopilot",
                            contentScale = ContentScale.Fit,
                            modifier = Modifier
                                .fillMaxSize()
                                .clip(RoundedCornerShape(16.dp)),
                        )
                    }
                }
            }

            Spacer(Modifier.height(12.dp))

            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                modifier = Modifier
                    .padding(horizontal = 24.dp)
                    .graphicsLayer {
                        alpha = textAlpha
                        translationY = textOffsetY
                    },
            ) {
                Text(
                    "TeacherCopilot",
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    AppI18n.s(R.string.app_subtitle),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (!reducedMotion) {
                    Spacer(Modifier.height(14.dp))
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        repeat(3) { idx ->
                            val active = dotPhase == idx
                            val dotScale by animateFloatAsState(
                                targetValue = if (active) 1.2f else 0.85f,
                                animationSpec = tween(durationMillis = 350, easing = FastOutSlowInEasing),
                                label = "dotScale$idx",
                            )
                            val dotAlpha by animateFloatAsState(
                                targetValue = if (active) 1f else 0.28f,
                                animationSpec = tween(durationMillis = 350, easing = FastOutSlowInEasing),
                                label = "dotAlpha$idx",
                            )
                            Box(
                                modifier = Modifier
                                    .size(7.dp)
                                    .scale(dotScale)
                                    .clip(CircleShape)
                                    .background(cobalt.copy(alpha = dotAlpha)),
                            )
                        }
                    }
                }
            }
        }
    }
}
