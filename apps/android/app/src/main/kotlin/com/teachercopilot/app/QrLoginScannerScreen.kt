package com.teachercopilot.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.util.Size
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.windowInsetsPadding
import com.teachercopilot.core.designsystem.tcStableNavigationBarsWindowInsets
import com.teachercopilot.core.designsystem.tcStableStatusBarsWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Computer
import androidx.compose.material.icons.rounded.FlashlightOff
import androidx.compose.material.icons.rounded.FlashlightOn
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.GlobalHistogramBinarizer
import com.google.zxing.common.HybridBinarizer
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

internal fun parseQrLoginTicket(raw: String): String? {
    val trimmed = raw.trim()
    if (trimmed.isEmpty()) return null
    if (trimmed.startsWith("teachercopilot://qr-login", ignoreCase = true)) {
        val uri = runCatching { Uri.parse(trimmed) }.getOrNull()
        val t = uri?.getQueryParameter("ticket")?.trim()
        if (!t.isNullOrBlank()) return t
    }
    return null
}

/**
 * Prevents live camera preview frames from spamming POST /scan for the exact same expired/used QR ticket,
 * while allowing an immediate scan as soon as the teacher points at a different (refreshed) QR code.
 */
internal class QrFailedTicketCooldown(
    private val cooldownMs: Long = 3_500L,
) {
    private val lock = Any()
    private var lastFailedTicket: String? = null
    private var lastFailedAtMs: Long = 0L

    fun isCoolingDown(ticket: String, nowMs: Long = System.currentTimeMillis()): Boolean = synchronized(lock) {
        val last = lastFailedTicket ?: return false
        last == ticket && (nowMs - lastFailedAtMs) in 0 until cooldownMs
    }

    fun recordFailure(ticket: String, nowMs: Long = System.currentTimeMillis()) = synchronized(lock) {
        lastFailedTicket = ticket
        lastFailedAtMs = nowMs
    }

    fun clear() = synchronized(lock) {
        lastFailedTicket = null
        lastFailedAtMs = 0L
    }
}

internal fun decodeDownsampledBitmapFromUri(context: Context, uri: Uri, maxDim: Int = 2048): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
    val rawMax = maxOf(bounds.outWidth, bounds.outHeight)
    var sampleSize = 1
    while (rawMax > 0 && rawMax / sampleSize > maxDim) sampleSize *= 2
    val opts = BitmapFactory.Options().apply {
        inSampleSize = sampleSize
        inPreferredConfig = Bitmap.Config.ARGB_8888
    }
    val decoded = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
        ?: return null
    val orientation = runCatching {
        context.contentResolver.openInputStream(uri)?.use { stream ->
            ExifInterface(stream).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }
    }.getOrNull() ?: ExifInterface.ORIENTATION_NORMAL
    val degrees = when (orientation) {
        ExifInterface.ORIENTATION_ROTATE_90 -> 90f
        ExifInterface.ORIENTATION_ROTATE_180 -> 180f
        ExifInterface.ORIENTATION_ROTATE_270 -> 270f
        else -> 0f
    }
    if (degrees == 0f) return decoded
    val matrix = Matrix().apply { postRotate(degrees) }
    val rotated = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true)
    if (rotated !== decoded) {
        decoded.recycle()
    }
    return rotated
}

private fun decodeQrFromPhotoUri(context: Context, uri: Uri): String? {
    val bmp = decodeDownsampledBitmapFromUri(context, uri, maxDim = 1600) ?: return null
    return try {
        val w = bmp.width
        val h = bmp.height
        val pixels = IntArray(w * h)
        bmp.getPixels(pixels, 0, w, 0, 0, w, h)
        val source = RGBLuminanceSource(w, h, pixels)
        val reader = MultiFormatReader().apply {
            setHints(
                mapOf(
                    DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
                    DecodeHintType.TRY_HARDER to true,
                ),
            )
        }
        runCatching { reader.decodeWithState(BinaryBitmap(HybridBinarizer(source))).text }.getOrNull()
            ?: runCatching {
                reader.reset()
                reader.decodeWithState(BinaryBitmap(GlobalHistogramBinarizer(source))).text
            }.getOrNull()
    } finally {
        bmp.recycle()
    }
}

@Composable
internal fun TeacherAppState.QrLoginScannerScreen() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED,
        )
    }
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasCameraPermission = granted
    }
    LaunchedEffect(Unit) {
        if (!hasCameraPermission) {
            permissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    var torchEnabled by remember { mutableStateOf(false) }
    var boundCamera by remember { mutableStateOf<androidx.camera.core.Camera?>(null) }
    var boundProvider by remember { mutableStateOf<ProcessCameraProvider?>(null) }
    var scanningBusy by remember { mutableStateOf(false) }
    var scannedInfo by remember { mutableStateOf<LiveBackendClient.QrScanInfoDto?>(null) }
    var confirming by remember { mutableStateOf(false) }
    var cancelling by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    val scanLock = remember { AtomicBoolean(false) }
    val failedCooldown = remember { QrFailedTicketCooldown() }

    fun cancelScannedAndExit(ticket: String) {
        if (confirming || cancelling) return
        cancelling = true
        scope.launch {
            try {
                suspendRunCatching {
                    withAutoRefresh { s -> withCancellableIo { api.cancelQrLogin(s, ticket) } }
                }
                navigateBackIfCurrent(AppRoutes.QR_LOGIN)
            } finally {
                cancelling = false
            }
        }
    }

    BackHandler(enabled = confirming || cancelling) {}
    BackHandler(enabled = scannedInfo != null && !confirming && !cancelling) {
        val info = scannedInfo ?: return@BackHandler
        cancelScannedAndExit(info.ticket)
    }

    /** Caller MUST have already acquired [scanLock] via atomic compareAndSet(false, true). */
    fun submitLockedTicket(ticket: String) {
        scanningBusy = true
        errorMessage = null
        scope.launch {
            try {
                val info = withAutoRefresh { s ->
                    withCancellableIo { api.scanQrLogin(s, ticket) }
                }
                failedCooldown.clear()
                scannedInfo = info
            } catch (ce: CancellationException) {
                scanLock.set(false)
                throw ce
            } catch (e: Exception) {
                failedCooldown.recordFailure(ticket)
                errorMessage = toTeacherErrorMessage(context, e, R.string.qr_login_scan_failed)
                scanLock.set(false)
            } finally {
                scanningBusy = false
            }
        }
    }

    fun handleQrRaw(rawText: String, fromAlbum: Boolean = false) {
        val ticket = parseQrLoginTicket(rawText)
        if (ticket == null) {
            if (fromAlbum) errorMessage = AppI18n.s(R.string.qr_login_no_qr_in_photo)
            return
        }
        if (!scanLock.compareAndSet(false, true)) return
        submitLockedTicket(ticket)
    }

    val albumPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scanningBusy = true
        errorMessage = null
        scope.launch {
            val decoded = try {
                withContext(Dispatchers.IO) {
                    runCatching { decodeQrFromPhotoUri(context, uri) }.getOrNull()
                }
            } finally {
                scanningBusy = false
            }
            if (decoded.isNullOrBlank()) {
                errorMessage = AppI18n.s(R.string.qr_login_no_qr_in_photo)
            } else {
                handleQrRaw(decoded, fromAlbum = true)
            }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black),
    ) {
        val currentScannedInfo = scannedInfo
        if (currentScannedInfo != null) {
            val info = currentScannedInfo
            Surface(
                modifier = Modifier.fillMaxSize(),
                color = MaterialTheme.colorScheme.background,
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .windowInsetsPadding(tcStableStatusBarsWindowInsets())
                        .windowInsetsPadding(tcStableNavigationBarsWindowInsets())
                        .padding(horizontal = 24.dp, vertical = 16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        IconButton(
                            enabled = !confirming && !cancelling,
                            onClick = { cancelScannedAndExit(info.ticket) },
                        ) {
                            Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = AppI18n.s(R.string.qr_login_back))
                        }
                        Text(
                            text = AppI18n.s(R.string.qr_login_confirm_title),
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }

                    Spacer(Modifier.weight(1f))

                    Surface(
                        color = MaterialTheme.colorScheme.primaryContainer,
                        shape = CircleShape,
                        modifier = Modifier.size(84.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                imageVector = Icons.Rounded.Computer,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.size(42.dp),
                            )
                        }
                    }

                    Spacer(Modifier.height(20.dp))
                    Text(
                        text = AppI18n.s(R.string.qr_login_confirm_heading),
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = AppI18n.s(R.string.qr_login_confirm_account, info.accountName),
                        style = MaterialTheme.typography.bodyLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = AppI18n.s(R.string.qr_login_confirm_device, info.webDeviceName),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )

                    Spacer(Modifier.weight(1f))

                    errorMessage?.let { err ->
                        Surface(
                            color = MaterialTheme.colorScheme.errorContainer,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                        ) {
                            Text(
                                text = err,
                                color = MaterialTheme.colorScheme.onErrorContainer,
                                style = MaterialTheme.typography.bodySmall,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp),
                            )
                        }
                    }

                    Button(
                        onClick = {
                            if (confirming || cancelling) return@Button
                            confirming = true
                            errorMessage = null
                            scope.launch {
                                try {
                                    withAutoRefresh { s -> withCancellableIo { api.confirmQrLogin(s, info.ticket) } }
                                    navigateBackIfCurrent(AppRoutes.QR_LOGIN)
                                    scope.launch { snackbarHostState.showSnackbar(AppI18n.s(R.string.qr_login_confirmed_toast)) }
                                } catch (ce: CancellationException) {
                                    confirming = false
                                    throw ce
                                } catch (e: Exception) {
                                    errorMessage = toTeacherErrorMessage(context, e, R.string.qr_login_scan_failed)
                                    confirming = false
                                }
                            }
                        },
                        enabled = !confirming && !cancelling,
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                        shape = RoundedCornerShape(12.dp),
                    ) {
                        if (confirming) {
                            CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                        } else {
                            Text(AppI18n.s(R.string.qr_login_confirm_btn), fontWeight = FontWeight.SemiBold)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    OutlinedButton(
                        onClick = { cancelScannedAndExit(info.ticket) },
                        enabled = !confirming && !cancelling,
                        modifier = Modifier.fillMaxWidth().height(46.dp),
                        shape = RoundedCornerShape(12.dp),
                    ) {
                        Text(AppI18n.s(R.string.qr_login_cancel))
                    }
                    Spacer(Modifier.height(16.dp))
                }
            }
        } else if (hasCameraPermission) {
            val analyzerExecutor = remember { Executors.newSingleThreadExecutor() }
            val reader = remember {
                MultiFormatReader().apply {
                    setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE)))
                }
            }
            val disposed = remember { AtomicBoolean(false) }
            DisposableEffect(Unit) {
                onDispose {
                    disposed.set(true)
                    runCatching { boundCamera?.cameraControl?.enableTorch(false) }
                    runCatching { boundProvider?.unbindAll() }
                    boundCamera = null
                    boundProvider = null
                    analyzerExecutor.shutdown()
                }
            }

            var reusableYBuffer = remember { ByteArray(0) }

            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { ctx ->
                    val previewView = PreviewView(ctx)
                    val providerFuture = ProcessCameraProvider.getInstance(ctx)
                    providerFuture.addListener({
                        if (disposed.get() || analyzerExecutor.isShutdown) return@addListener
                        runCatching {
                            val provider = providerFuture.get()
                            boundProvider = provider
                            val preview = Preview.Builder().build().also {
                                it.surfaceProvider = previewView.surfaceProvider
                            }
                            @Suppress("DEPRECATION")
                            val analysis = ImageAnalysis.Builder()
                                .setTargetResolution(Size(1280, 720))
                                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                                .build()
                            analysis.setAnalyzer(analyzerExecutor) { imageProxy ->
                                try {
                                    if (!scanLock.get()) {
                                        runCatching {
                                            val plane = imageProxy.planes[0]
                                            val buf = plane.buffer
                                            val needed = buf.remaining()
                                            if (reusableYBuffer.size < needed) {
                                                reusableYBuffer = ByteArray(needed)
                                            }
                                            buf.get(reusableYBuffer, 0, needed)
                                            val source = PlanarYUVLuminanceSource(
                                                reusableYBuffer,
                                                plane.rowStride,
                                                imageProxy.height,
                                                0,
                                                0,
                                                imageProxy.width,
                                                imageProxy.height,
                                                false,
                                            )
                                            val bitmap = BinaryBitmap(HybridBinarizer(source))
                                            val result = try {
                                                reader.decodeWithState(bitmap)
                                            } finally {
                                                reader.reset()
                                            }
                                            val raw = result?.text
                                            if (!raw.isNullOrBlank()) {
                                                val ticket = parseQrLoginTicket(raw)
                                                if (ticket != null && !failedCooldown.isCoolingDown(ticket) && scanLock.compareAndSet(false, true)) {
                                                    scope.launch(Dispatchers.Main) { submitLockedTicket(ticket) }
                                                }
                                            }
                                        }.onFailure {
                                            runCatching { reader.reset() }
                                        }
                                    }
                                } finally {
                                    imageProxy.close()
                                }
                            }
                            provider.unbindAll()
                            boundCamera = provider.bindToLifecycle(
                                lifecycleOwner,
                                CameraSelector.DEFAULT_BACK_CAMERA,
                                preview,
                                analysis,
                            )
                        }
                    }, ContextCompat.getMainExecutor(ctx))
                    previewView
                },
            )

            // Viewfinder reticle
            Canvas(modifier = Modifier.fillMaxSize()) {
                val boxSize = size.minDimension * 0.64f
                val left = (size.width - boxSize) / 2f
                val top = (size.height - boxSize) / 2f
                drawRoundRect(
                    color = Color.White,
                    topLeft = Offset(left, top),
                    size = androidx.compose.ui.geometry.Size(boxSize, boxSize),
                    cornerRadius = CornerRadius(24f, 24f),
                    style = Stroke(width = 4f),
                )
            }

            // Top bar overlay
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .windowInsetsPadding(tcStableStatusBarsWindowInsets())
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                IconButton(
                    onClick = { navigateBack() },
                    modifier = Modifier.background(Color.Black.copy(alpha = 0.45f), CircleShape),
                ) {
                    Icon(
                        Icons.AutoMirrored.Rounded.ArrowBack,
                        contentDescription = AppI18n.s(R.string.qr_login_back),
                        tint = Color.White,
                    )
                }
                Text(
                    text = AppI18n.s(R.string.qr_login_title),
                    color = Color.White,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.size(48.dp))
            }

            // Bottom hint + Torch & Album quick controls
            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .windowInsetsPadding(tcStableNavigationBarsWindowInsets())
                    .padding(horizontal = 24.dp, vertical = 28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                if (scanningBusy) {
                    CircularProgressIndicator(color = Color.White, modifier = Modifier.size(28.dp), strokeWidth = 2.5.dp)
                }
                errorMessage?.let { err ->
                    Surface(
                        color = Color(0xCCDC2626),
                        shape = RoundedCornerShape(10.dp),
                    ) {
                        Text(
                            text = err,
                            color = Color.White,
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                        )
                    }
                }
                Surface(
                    color = Color.Black.copy(alpha = 0.6f),
                    shape = RoundedCornerShape(20.dp),
                ) {
                    Text(
                        text = AppI18n.s(R.string.qr_login_scan_hint),
                        color = Color.White,
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 28.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .clickable {
                                torchEnabled = !torchEnabled
                                boundCamera?.cameraControl?.enableTorch(torchEnabled)
                            }
                            .padding(8.dp),
                    ) {
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .size(52.dp)
                                .background(
                                    if (torchEnabled) Color.White else Color.Black.copy(alpha = 0.55f),
                                    CircleShape,
                                ),
                        ) {
                            Icon(
                                if (torchEnabled) Icons.Rounded.FlashlightOn else Icons.Rounded.FlashlightOff,
                                contentDescription = AppI18n.s(R.string.qr_login_torch),
                                tint = if (torchEnabled) Color.Black else Color.White,
                            )
                        }
                        Text(
                            text = AppI18n.s(R.string.qr_login_torch),
                            color = Color.White,
                            style = MaterialTheme.typography.labelMedium,
                        )
                    }

                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .clickable {
                                albumPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                            }
                            .padding(8.dp),
                    ) {
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .size(52.dp)
                                .background(Color.Black.copy(alpha = 0.55f), CircleShape),
                        ) {
                            Icon(
                                Icons.Rounded.PhotoLibrary,
                                contentDescription = AppI18n.s(R.string.qr_login_album),
                                tint = Color.White,
                            )
                        }
                        Text(
                            text = AppI18n.s(R.string.qr_login_album),
                            color = Color.White,
                            style = MaterialTheme.typography.labelMedium,
                        )
                    }
                }
            }
        } else {
            // Permission denied state (still allows picking QR from album!)
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .background(MaterialTheme.colorScheme.background)
                    .windowInsetsPadding(tcStableStatusBarsWindowInsets())
                    .padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Icon(Icons.Rounded.QrCodeScanner, contentDescription = null, modifier = Modifier.size(52.dp), tint = MaterialTheme.colorScheme.primary)
                Spacer(Modifier.height(14.dp))
                Text(AppI18n.s(R.string.qr_login_camera_permission), textAlign = TextAlign.Center)
                errorMessage?.let { err ->
                    Spacer(Modifier.height(10.dp))
                    Text(err, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
                }
                Spacer(Modifier.height(16.dp))
                Button(onClick = { permissionLauncher.launch(Manifest.permission.CAMERA) }) {
                    Text(AppI18n.s(R.string.qr_login_grant_camera))
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = { openAppSystemSettings(context) }) {
                    Text(AppI18n.s(R.string.action_open_settings))
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(
                    onClick = {
                        albumPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    },
                ) {
                    Text(AppI18n.s(R.string.qr_login_album))
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = { navigateBack() }) {
                    Text(AppI18n.s(R.string.qr_login_back))
                }
            }
        }
    }
}
