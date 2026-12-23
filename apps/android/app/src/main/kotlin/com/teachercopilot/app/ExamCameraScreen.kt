package com.teachercopilot.app

import android.os.Build
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.displayCutoutPadding
import androidx.compose.ui.platform.LocalView
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.windowInsetsPadding
import com.teachercopilot.core.designsystem.tcStableNavigationBarsWindowInsets
import com.teachercopilot.core.designsystem.tcStableStatusBarsWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesomeMotion
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.FlashAuto
import androidx.compose.material.icons.rounded.FlashOff
import androidx.compose.material.icons.rounded.FlashOn
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.File
import java.io.IOException

private const val MAX_BURST_PHOTOS = 60

/**
 * Stitch A10 Full-Screen In-App Exam Camera Viewfinder (CameraX).
 * - Dark edge-to-edge #0C0E14 surface with proper status/navigation bar insets (zero white top/bottom bars)
 * - Explicit top-left Close/Back button + class/exam pill + Flash mode toggle
 * - Live CameraX PreviewView with cobalt #B3C5FF paper alignment guide frame
 * - Bottom shutter bar: Gallery picker + 72dp double-ring shutter + Burst toggle
 */
@Composable
fun ExamCameraScreen(
    contextLabel: String,
    parentDarkTheme: Boolean = false,
    allowBurst: Boolean = true,
    onClose: () -> Unit,
    onPickGallery: () -> Unit,
    onCaptured: (TcImageCompressor.CompressedImagePayload) -> Unit,
    onBurstDone: ((List<File>) -> Unit)? = null,
) {
    val context = LocalContext.current
    val view = LocalView.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val appLocale = LocalAppLocale.current

    // Official AndroidX Edge-to-Edge (API 26 ~ API 35+): transparent system bars with light icons on dark viewfinder, zero deprecated statusBarColor/navigationBarColor
    DisposableEffect(view, parentDarkTheme) {
        val activity = context as? ComponentActivity
        activity?.enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            activity?.window?.isNavigationBarContrastEnforced = false
        }

        onDispose {
            activity?.enableEdgeToEdge(
                statusBarStyle = if (parentDarkTheme) {
                    SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                } else {
                    SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT)
                },
                navigationBarStyle = if (parentDarkTheme) {
                    SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
                } else {
                    SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT)
                },
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                activity?.window?.isNavigationBarContrastEnforced = false
            }
        }
    }

    var flashMode by remember { mutableIntStateOf(ImageCapture.FLASH_MODE_AUTO) }
    var burstMode by remember { mutableStateOf(false) }
    val burstFiles = remember { mutableStateListOf<File>() }
    var burstHandedOff by remember { mutableStateOf(false) }
    var showDiscardBurstDialog by remember { mutableStateOf(false) }
    var pendingPickGalleryAfterDiscard by remember { mutableStateOf(false) }
    var capturing by remember { mutableStateOf(false) }
    var cameraError by remember { mutableStateOf<String?>(null) }
    val cameraScope = rememberCoroutineScope()

    fun cleanupBurstFiles() {
        val toDelete = burstFiles.toList()
        burstFiles.clear()
        if (toDelete.isEmpty()) return
        CoroutineScope(Dispatchers.IO).launch {
            toDelete.forEach { runCatching { it.delete() } }
        }
    }

    fun closeCamera() {
        if (!burstHandedOff) cleanupBurstFiles()
        onClose()
    }

    fun requestCloseCamera(openGalleryAfter: Boolean = false) {
        if (burstFiles.isNotEmpty() && !burstHandedOff) {
            pendingPickGalleryAfterDiscard = openGalleryAfter
            showDiscardBurstDialog = true
        } else {
            closeCamera()
            if (openGalleryAfter) onPickGallery()
        }
    }

    DisposableEffect(Unit) {
        onDispose {
            if (!burstHandedOff) cleanupBurstFiles()
        }
    }

    val imageCapture = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
            .setFlashMode(ImageCapture.FLASH_MODE_AUTO)
            .build()
    }
    val previewView = remember {
        PreviewView(context).apply {
            scaleType = PreviewView.ScaleType.FILL_CENTER
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        }
    }

    BackHandler(onBack = { requestCloseCamera(openGalleryAfter = false) })

    DisposableEffect(lifecycleOwner) {
        var disposed = false
        var boundProvider: ProcessCameraProvider? = null
        val future = ProcessCameraProvider.getInstance(context)
        val executor = ContextCompat.getMainExecutor(context)
        future.addListener({
            if (disposed) return@addListener
            runCatching {
                val provider = future.get()
                boundProvider = provider
                val preview = Preview.Builder().build().also {
                    it.surfaceProvider = previewView.surfaceProvider
                }
                provider.unbindAll()
                provider.bindToLifecycle(
                    lifecycleOwner,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    imageCapture,
                )
            }.onFailure { err ->
                cameraError = toTeacherErrorMessage(context, err, R.string.camera_camera_preview_unavailable)
            }
        }, executor)

        onDispose {
            disposed = true
            runCatching { boundProvider?.unbindAll() }
            boundProvider = null
        }
    }

    fun cycleFlash() {
        flashMode = when (flashMode) {
            ImageCapture.FLASH_MODE_AUTO -> ImageCapture.FLASH_MODE_ON
            ImageCapture.FLASH_MODE_ON -> ImageCapture.FLASH_MODE_OFF
            else -> ImageCapture.FLASH_MODE_AUTO
        }
        imageCapture.flashMode = flashMode
    }

    fun takePhoto() {
        if (capturing) return
        val useBurst = allowBurst && burstMode && onBurstDone != null
        val burstIndexSnapshot = burstFiles.size
        if (useBurst && burstIndexSnapshot >= MAX_BURST_PHOTOS) {
            cameraError = AppI18n.s(R.string.camera_burst_limit_reached, MAX_BURST_PHOTOS)
            return
        }
        capturing = true
        cameraScope.launch {
            val outFile = withContext(Dispatchers.IO) {
                val dir = File(context.cacheDir, "camera").apply { mkdirs() }
                File(dir, "exam_${System.currentTimeMillis()}.jpg")
            }
            if (!cameraScope.isActive) {
                withContext(NonCancellable + Dispatchers.IO) { runCatching { outFile.delete() } }
                return@launch
            }
            val outputOptions = ImageCapture.OutputFileOptions.Builder(outFile).build()
            imageCapture.takePicture(
                outputOptions,
                ContextCompat.getMainExecutor(context),
                object : ImageCapture.OnImageSavedCallback {
                    override fun onImageSaved(outputFileResults: ImageCapture.OutputFileResults) {
                        if (!cameraScope.isActive) {
                            CoroutineScope(Dispatchers.IO).launch { runCatching { outFile.delete() } }
                            return
                        }
                        cameraScope.launch {
                            if (useBurst) {
                                var createdDst: File? = null
                                var writeError: String? = null
                                val savedBurstFile = try {
                                    withContext(Dispatchers.IO) {
                                        val payload = TcImageCompressor.compressFileUnder2Mb(
                                            outFile,
                                            includePreview = false,
                                        ) ?: return@withContext null
                                        val burstDir = File(context.cacheDir, "camera_burst").apply { mkdirs() }
                                        val dst = File(burstDir, "burst_${System.currentTimeMillis()}_$burstIndexSnapshot.jpg")
                                        createdDst = dst
                                        dst.writeBytes(payload.bytes)
                                        dst
                                    }
                                } catch (ce: CancellationException) {
                                    withContext(NonCancellable + Dispatchers.IO) {
                                        runCatching { createdDst?.delete() }
                                    }
                                    throw ce
                                } catch (ioe: IOException) {
                                    withContext(NonCancellable + Dispatchers.IO) {
                                        runCatching { createdDst?.delete() }
                                    }
                                    writeError = toTeacherErrorMessage(context, ioe, R.string.camera_failed_to_read_captured)
                                    null
                                } finally {
                                    withContext(NonCancellable + Dispatchers.IO) {
                                        runCatching { outFile.delete() }
                                    }
                                }
                                capturing = false
                                if (savedBurstFile != null) {
                                    cameraError = null
                                    burstFiles.add(savedBurstFile)
                                } else {
                                    cameraError = writeError ?: AppI18n.s(R.string.camera_failed_to_read_captured)
                                }
                            } else {
                                var compressedPayload: TcImageCompressor.CompressedImagePayload? = null
                                var readError: String? = null
                                val payload = try {
                                    withContext(Dispatchers.IO) {
                                        TcImageCompressor.compressFileUnder2Mb(outFile).also { compressedPayload = it }
                                    }
                                } catch (ce: CancellationException) {
                                    withContext(NonCancellable) {
                                        compressedPayload?.preview?.let { if (!it.isRecycled) it.recycle() }
                                    }
                                    throw ce
                                } catch (ioe: IOException) {
                                    withContext(NonCancellable) {
                                        compressedPayload?.preview?.let { if (!it.isRecycled) it.recycle() }
                                    }
                                    readError = toTeacherErrorMessage(context, ioe, R.string.camera_failed_to_read_captured)
                                    null
                                } finally {
                                    withContext(NonCancellable + Dispatchers.IO) {
                                        runCatching { outFile.delete() }
                                    }
                                }
                                capturing = false
                                if (payload != null) {
                                    onCaptured(payload)
                                    closeCamera()
                                } else {
                                    cameraError = readError ?: AppI18n.s(R.string.camera_failed_to_read_captured)
                                }
                            }
                        }
                    }

                    override fun onError(exception: ImageCaptureException) {
                        capturing = false
                        cameraError = toTeacherErrorMessage(context, exception, R.string.camera_capture_failed)
                        CoroutineScope(Dispatchers.IO).launch { runCatching { outFile.delete() } }
                    }
                },
            )
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0C0E14)),
    ) {
        // Stitch A10 Top Camera Bar (48dp Close + Class/Exam Pill + 48dp Flash Toggle)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .windowInsetsPadding(tcStableStatusBarsWindowInsets())
                .displayCutoutPadding()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            IconButton(
                onClick = { requestCloseCamera(openGalleryAfter = false) },
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(Color(0xFF1E1F26)),
            ) {
                Icon(
                    Icons.Rounded.Close,
                    contentDescription = AppI18n.s(R.string.camera_close_camera),
                    tint = Color(0xFFE2E2EB),
                    modifier = Modifier.size(24.dp),
                )
            }

            Surface(
                color = Color(0xFF1E1F26),
                shape = RoundedCornerShape(50),
                modifier = Modifier.weight(1f, fill = false).padding(horizontal = 10.dp),
            ) {
                Text(
                    text = contextLabel,
                    color = Color(0xFFE2E2EB),
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp),
                )
            }

            IconButton(
                onClick = { cycleFlash() },
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(Color(0xFF1E1F26)),
            ) {
                Icon(
                    imageVector = when (flashMode) {
                        ImageCapture.FLASH_MODE_ON -> Icons.Rounded.FlashOn
                        ImageCapture.FLASH_MODE_OFF -> Icons.Rounded.FlashOff
                        else -> Icons.Rounded.FlashAuto
                    },
                    contentDescription = AppI18n.s(R.string.camera_flash),
                    tint = if (flashMode == ImageCapture.FLASH_MODE_ON) Color(0xFFFFB779) else Color(0xFFE2E2EB),
                    modifier = Modifier.size(22.dp),
                )
            }
        }

        // Stitch A10 Live Viewfinder with Cobalt Paper Alignment Frame
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 20.dp, vertical = 8.dp),
            contentAlignment = Alignment.Center,
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .clip(RoundedCornerShape(20.dp))
                    .border(BorderStroke(2.dp, Color(0xFFB3C5FF)), RoundedCornerShape(20.dp)),
            ) {
                AndroidView(
                    factory = { previewView },
                    modifier = Modifier.fillMaxSize(),
                )

                // Top guidance / burst counter chip
                Surface(
                    color = Color(0xCC111319),
                    shape = RoundedCornerShape(50),
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .padding(bottom = 14.dp, start = 16.dp, end = 16.dp),
                ) {
                    val currentCameraError = cameraError
                    val chipText = when {
                        currentCameraError != null -> currentCameraError
                        burstMode && burstFiles.isNotEmpty() -> AppI18n.s(R.string.camera_burst_count, burstFiles.size)
                        else -> AppI18n.s(R.string.camera_align_paper_corners_hold)
                    }
                    Text(
                        text = chipText,
                        color = if (cameraError != null) Color(0xFFFFB4AB) else Color(0xFFE2E2EB),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                    )
                }
            }
        }

        // Stitch A10 Bottom Camera Shutter Controls (3-column Row prevents 360dp / large-font collisions)
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .background(Color(0xFF111319))
                .windowInsetsPadding(tcStableNavigationBarsWindowInsets())
                .padding(horizontal = 16.dp, vertical = 18.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    modifier = Modifier.weight(1f),
                    contentAlignment = Alignment.CenterStart,
                ) {
                    Surface(
                        color = Color(0xFF1E1F26),
                        shape = RoundedCornerShape(50),
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .clip(RoundedCornerShape(50))
                            .clickable(role = Role.Button) {
                                requestCloseCamera(openGalleryAfter = true)
                            },
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            Icon(
                                Icons.Rounded.PhotoLibrary,
                                contentDescription = null,
                                tint = Color(0xFFE2E2EB),
                                modifier = Modifier.size(18.dp),
                            )
                            Text(
                                AppI18n.s(R.string.camera_gallery),
                                color = Color(0xFFE2E2EB),
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                }

                // 72dp Double-Ring Shutter Button (mathematically centered with TalkBack semantics)
                val shutterDesc = AppI18n.s(R.string.camera_shutter_desc)
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(72.dp)
                        .clip(CircleShape)
                        .border(4.dp, Color(0xFFE2E2EB), CircleShape)
                        .semantics {
                            contentDescription = shutterDesc
                            role = Role.Button
                        }
                        .clickable(enabled = !capturing, role = Role.Button) { takePhoto() }
                        .padding(6.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .clip(CircleShape)
                            .background(if (capturing) Color(0xFFB3C5FF) else Color(0xFFE2E2EB)),
                    )
                }

                Box(
                    modifier = Modifier.weight(1f),
                    contentAlignment = Alignment.CenterEnd,
                ) {
                    if (allowBurst && onBurstDone != null) {
                        if (burstMode && burstFiles.isNotEmpty()) {
                            Surface(
                                color = Color(0xFF165DFF),
                                shape = RoundedCornerShape(50),
                                modifier = Modifier
                                    .heightIn(min = 48.dp)
                                    .clip(RoundedCornerShape(50))
                                    .clickable(enabled = !capturing, role = Role.Button) {
                                        val filesSnapshot = burstFiles.toList()
                                        burstHandedOff = true
                                        burstFiles.clear()
                                        onBurstDone(filesSnapshot)
                                        onClose()
                                    },
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Text(
                                        AppI18n.s(R.string.camera_burst_done, burstFiles.size),
                                        color = Color.White,
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        } else {
                            Surface(
                                color = if (burstMode) Color(0xFF165DFF) else Color(0xFF1E1F26),
                                shape = RoundedCornerShape(50),
                                modifier = Modifier
                                    .heightIn(min = 48.dp)
                                    .clip(RoundedCornerShape(50))
                                    .clickable(role = Role.Button) { burstMode = !burstMode },
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Icon(
                                        Icons.Rounded.AutoAwesomeMotion,
                                        contentDescription = null,
                                        tint = Color(0xFFE2E2EB),
                                        modifier = Modifier.size(18.dp),
                                    )
                                    Text(
                                        AppI18n.s(R.string.camera_burst),
                                        color = Color(0xFFE2E2EB),
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Medium,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showDiscardBurstDialog) {
        AlertDialog(
            onDismissRequest = { showDiscardBurstDialog = false },
            title = { Text(AppI18n.s(R.string.camera_discard_burst_title)) },
            text = { Text(AppI18n.s(R.string.camera_discard_burst_body, burstFiles.size)) },
            confirmButton = {
                Button(
                    onClick = {
                        val openGallery = pendingPickGalleryAfterDiscard
                        showDiscardBurstDialog = false
                        pendingPickGalleryAfterDiscard = false
                        closeCamera()
                        if (openGallery) onPickGallery()
                    },
                ) {
                    Text(AppI18n.s(R.string.camera_discard_burst_confirm))
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        showDiscardBurstDialog = false
                        pendingPickGalleryAfterDiscard = false
                    },
                ) {
                    Text(AppI18n.s(R.string.camera_continue_shooting))
                }
            },
        )
    }
}
