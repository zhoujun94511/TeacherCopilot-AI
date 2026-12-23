package com.teachercopilot.app

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Devices
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TcDetailTopBar
import com.teachercopilot.core.designsystem.TcErrorState
import com.teachercopilot.core.designsystem.TcSectionHeader
import com.teachercopilot.core.designsystem.TcSkeletonList
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicLong

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TeacherAppState.AccountSecurityScreen() {
    val secContext = LocalContext.current
    val stableDeviceIdent = remember(secContext) {
        val authPrefs = secContext.getSharedPreferences("tc_auth_prefs", android.content.Context.MODE_PRIVATE)
        DeviceIdentifierStore.getOrCreate(authPrefs)
    }
    var oldPwd by remember { mutableStateOf("") }
    var newPwd by remember { mutableStateOf("") }
    var confirmPwd by remember { mutableStateOf("") }
    var showOldPwd by remember { mutableStateOf(false) }
    var showNewPwd by remember { mutableStateOf(false) }
    var showConfirmPwd by remember { mutableStateOf(false) }
    var savingPwd by remember { mutableStateOf(false) }
    var devices by remember { mutableStateOf<List<DeviceItemDto>>(emptyList()) }
    var loadingDevices by remember { mutableStateOf(true) }
    var devicesError by remember { mutableStateOf<String?>(null) }
    var revokingDeviceId by remember { mutableStateOf<String?>(null) }
    var confirmRevokeDevice by remember { mutableStateOf<Pair<DeviceItemDto, Boolean>?>(null) }
    val devicesSeqRef = remember { AtomicLong(0L) }

    fun isCurrentDevice(dev: DeviceItemDto): Boolean {
        val sessDevId = currentSession?.deviceId.orEmpty()
        return (sessDevId.isNotBlank() && (dev.id == sessDevId || dev.deviceIdentifier == sessDevId)) ||
            (dev.platform.equals("android", ignoreCase = true) && dev.deviceIdentifier == stableDeviceIdent)
    }

    suspend fun loadDevices() {
        val seq = devicesSeqRef.incrementAndGet()
        loadingDevices = true
        devicesError = null
        try {
            val fetched = withAutoRefresh { s -> withCancellableIo { api.listDevices(s) } }
            if (seq == devicesSeqRef.get()) {
                devices = fetched
                devicesError = null
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            if (seq == devicesSeqRef.get()) {
                devicesError = toTeacherErrorMessage(secContext, e, R.string.err_load_list_failed)
            }
        } finally {
            if (seq == devicesSeqRef.get()) loadingDevices = false
        }
    }

    LaunchedEffect(Unit) { loadDevices() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) },
        topBar = {
            TcDetailTopBar(
                title = AppI18n.s(R.string.security_title),
                onBack = { navigateBack() },
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .consumeWindowInsets(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 14.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            TcSectionHeader(title = AppI18n.s(R.string.security_change_password))
            Surface(
                color = MaterialTheme.colorScheme.surface,
                shape = RoundedCornerShape(10.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = oldPwd,
                        onValueChange = { oldPwd = it },
                        enabled = !savingPwd,
                        label = { Text(AppI18n.s(R.string.security_old_pwd)) },
                        visualTransformation = if (showOldPwd) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { showOldPwd = !showOldPwd }) {
                                Icon(
                                    imageVector = if (showOldPwd) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                    contentDescription = AppI18n.s(if (showOldPwd) R.string.auth_hide_password else R.string.auth_show_password),
                                )
                            }
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = newPwd,
                        onValueChange = { newPwd = it },
                        enabled = !savingPwd,
                        label = { Text(AppI18n.s(R.string.security_new_pwd)) },
                        visualTransformation = if (showNewPwd) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { showNewPwd = !showNewPwd }) {
                                Icon(
                                    imageVector = if (showNewPwd) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                    contentDescription = AppI18n.s(if (showNewPwd) R.string.auth_hide_password else R.string.auth_show_password),
                                )
                            }
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = confirmPwd,
                        onValueChange = { confirmPwd = it },
                        enabled = !savingPwd,
                        label = { Text(AppI18n.s(R.string.security_confirm_pwd)) },
                        visualTransformation = if (showConfirmPwd) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { showConfirmPwd = !showConfirmPwd }) {
                                Icon(
                                    imageVector = if (showConfirmPwd) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                    contentDescription = AppI18n.s(if (showConfirmPwd) R.string.auth_hide_password else R.string.auth_show_password),
                                )
                            }
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Button(
                        enabled = !savingPwd && oldPwd.isNotBlank() && newPwd.length >= 8 && confirmPwd.isNotBlank(),
                        onClick = {
                            if (savingPwd) return@Button
                            val submittedOldPwd = oldPwd
                            val submittedNewPwd = newPwd
                            val submittedConfirmPwd = confirmPwd
                            if (submittedNewPwd != submittedConfirmPwd) {
                                scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.security_pwd_mismatch)) }
                                return@Button
                            }
                            savingPwd = true
                            scope.launch {
                                try {
                                    suspendRunCatching {
                                        updateSessionAfterPasswordChange { s ->
                                            withCancellableIo { api.changePassword(s, submittedOldPwd, submittedNewPwd) }
                                        }
                                        oldPwd = ""
                                        newPwd = ""
                                        confirmPwd = ""
                                        loadDevices()
                                    }.onSuccess {
                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.security_pwd_updated))
                                    }.onFailure { err ->
                                        snackbarHostState.showSnackbar(
                                            toTeacherErrorMessage(secContext, err, R.string.err_generic_retry),
                                        )
                                    }
                                } finally {
                                    savingPwd = false
                                }
                            }
                        },
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Icon(Icons.Rounded.Lock, contentDescription = null, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text(AppI18n.s(R.string.security_change_password))
                    }
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TcSectionHeader(title = AppI18n.s(R.string.security_devices_section), modifier = Modifier.weight(1f))
                IconButton(
                    enabled = !loadingDevices,
                    onClick = {
                        if (!loadingDevices) scope.launch { loadDevices() }
                    },
                ) {
                    Icon(
                        Icons.Rounded.Refresh,
                        contentDescription = AppI18n.s(R.string.action_refresh),
                        modifier = Modifier.size(20.dp),
                    )
                }
            }

            if (loadingDevices) {
                TcSkeletonList(count = 3)
            } else if (devicesError != null && devices.isEmpty()) {
                TcErrorState(
                    message = devicesError.orEmpty(),
                    retryLabel = AppI18n.s(R.string.action_retry),
                    onRetry = { scope.launch { loadDevices() } },
                )
            } else {
                Surface(
                    color = MaterialTheme.colorScheme.surface,
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        devices.forEachIndexed { idx, dev ->
                            val isCurrent = isCurrentDevice(dev)
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    modifier = Modifier.weight(1f),
                                ) {
                                    Icon(
                                        Icons.Rounded.Devices,
                                        contentDescription = null,
                                        tint = if (dev.isRevoked) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary,
                                    )
                                    Column {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                                        ) {
                                            Text(formatDeviceDisplayName(dev.platform, dev.deviceName), fontWeight = FontWeight.Medium)
                                            if (isCurrent) {
                                                Box(
                                                    modifier = Modifier
                                                        .clip(RoundedCornerShape(50))
                                                        .background(MaterialTheme.colorScheme.primaryContainer)
                                                        .padding(horizontal = 6.dp, vertical = 1.dp),
                                                ) {
                                                    Text(
                                                        AppI18n.s(R.string.security_current_device),
                                                        fontSize = 10.sp,
                                                        fontWeight = FontWeight.SemiBold,
                                                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                                                    )
                                                }
                                            }
                                        }
                                        Text(
                                            dev.lastSeenAt.take(16).replace("T", " "),
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                                if (dev.isRevoked) {
                                    Text(
                                        AppI18n.s(R.string.security_device_revoked),
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                } else {
                                    TextButton(
                                        enabled = revokingDeviceId == null,
                                        onClick = { confirmRevokeDevice = dev to isCurrent },
                                    ) {
                                        Text(AppI18n.s(R.string.security_revoke_btn), color = MaterialTheme.colorScheme.error)
                                    }
                                }
                            }
                            if (idx < devices.lastIndex) {
                                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f))
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }

    confirmRevokeDevice?.let { (dev, isCurrent) ->
        AlertDialog(
            onDismissRequest = { if (revokingDeviceId == null) confirmRevokeDevice = null },
            title = { Text(AppI18n.s(R.string.security_revoke_confirm_title)) },
            text = {
                Text(
                    if (isCurrent) AppI18n.s(R.string.security_revoke_current_warning)
                    else AppI18n.s(R.string.security_revoke_confirm_body, dev.deviceName),
                )
            },
            confirmButton = {
                TextButton(
                    enabled = revokingDeviceId == null,
                    onClick = {
                        if (revokingDeviceId != null) return@TextButton
                        revokingDeviceId = dev.id
                        confirmRevokeDevice = null
                        scope.launch {
                            try {
                                suspendRunCatching {
                                    withAutoRefresh { s ->
                                        withCancellableIo { api.revokeDevice(s, dev.id) }
                                    }
                                    if (isCurrent) {
                                        clearSession()
                                    } else {
                                        loadDevices()
                                    }
                                }.onSuccess {
                                    if (!isCurrent) {
                                        snackbarHostState.showSnackbar(AppI18n.s(R.string.security_revoke_success))
                                    }
                                }.onFailure { err ->
                                    snackbarHostState.showSnackbar(
                                        toTeacherErrorMessage(secContext, err, R.string.err_generic_retry),
                                    )
                                }
                            } finally {
                                revokingDeviceId = null
                            }
                        }
                    },
                ) {
                    Text(AppI18n.s(R.string.security_revoke_btn), color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmRevokeDevice = null }) {
                    Text(AppI18n.s(R.string.action_cancel))
                }
            },
        )
    }
}
