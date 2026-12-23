package com.teachercopilot.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import android.media.ExifInterface
import android.net.Uri
import android.provider.OpenableColumns
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.teachercopilot.core.designsystem.TeacherTheme
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.Locale
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Aspect-ratio-preserving high-quality image compressor strictly keeping upload payloads `< 2MB`
 * for multimodal AI model ingestion and exam grading uploads.
 */
object TcImageCompressor {
    const val MAX_MODEL_IMAGE_BYTES = 2 * 1024 * 1024
    const val TARGET_MODEL_IMAGE_BYTES = 1_950_000
    const val MAX_SIDE_PX = 2048

    private const val MIN_SIDE_PX = 480
    private const val PREVIEW_MAX_SIDE_PX = 1024
    private const val SCALE_STEP = 0.85f
    private val QUALITY_STEPS = intArrayOf(92, 86, 80, 74, 68, 62, 55)
    private val FALLBACK_QUALITY_STEPS = intArrayOf(48, 40, 32, 25)

    data class CompressedImagePayload(
        val bytes: ByteArray,
        val preview: Bitmap?,
        val originalBytes: Int,
        val compressedBytes: Int,
        val width: Int,
        val height: Int,
        val quality: Int,
    ) {
        override fun equals(other: Any?): Boolean {
            if (this === other) return true
            if (other !is CompressedImagePayload) return false
            return bytes.contentEquals(other.bytes) &&
                preview === other.preview &&
                originalBytes == other.originalBytes &&
                compressedBytes == other.compressedBytes &&
                width == other.width &&
                height == other.height &&
                quality == other.quality
        }

        override fun hashCode(): Int {
            var result = bytes.contentHashCode()
            result = 31 * result + System.identityHashCode(preview)
            result = 31 * result + originalBytes
            result = 31 * result + compressedBytes
            result = 31 * result + width
            result = 31 * result + height
            result = 31 * result + quality
            return result
        }
    }

    /**
     * Compresses [bitmap] preserving exact aspect ratio until JPEG bytes are strictly `<= maxBytes` (`< 2MB`).
     * Does NOT recycle the caller's input [bitmap].
     * Set [includePreview] = false for batch/burst/guardrail upload paths to avoid extra bitmap allocation.
     */
    fun compressBitmapUnder2Mb(
        bitmap: Bitmap,
        originalBytesHint: Int = 0,
        maxBytes: Int = TARGET_MODEL_IMAGE_BYTES,
        maxSide: Int = MAX_SIDE_PX,
        includePreview: Boolean = true,
    ): CompressedImagePayload {
        val safeMaxBytes = maxBytes.coerceIn(64_000, MAX_MODEL_IMAGE_BYTES - 1)
        val safeMaxSide = maxSide.coerceAtLeast(MIN_SIDE_PX)

        val srcW = bitmap.width.coerceAtLeast(1)
        val srcH = bitmap.height.coerceAtLeast(1)
        val longest = max(srcW, srcH)
        val initScale = min(1f, safeMaxSide.toFloat() / longest.toFloat())

        var working: Bitmap = if (initScale < 1f) {
            val dstW = (srcW * initScale).roundToInt().coerceAtLeast(1)
            val dstH = (srcH * initScale).roundToInt().coerceAtLeast(1)
            Bitmap.createScaledBitmap(bitmap, dstW, dstH, true)
        } else {
            bitmap
        }
        var ownsWorking = working !== bitmap
        var previewBmp: Bitmap? = null

        var firstEncodedSize = 0
        var bestBytes: ByteArray? = null
        var bestQuality = QUALITY_STEPS.last()

        try {
            while (true) {
                for (q in QUALITY_STEPS) {
                    val encoded = encodeJpeg(working, q)
                    if (firstEncodedSize == 0) firstEncodedSize = encoded.size
                    bestBytes = encoded
                    bestQuality = q
                    if (encoded.size <= safeMaxBytes) {
                        previewBmp = if (includePreview) createPreviewBitmap(working) else null
                        val resolvedOriginal = if (originalBytesHint > 0) originalBytesHint else firstEncodedSize
                        return CompressedImagePayload(
                            bytes = encoded,
                            preview = previewBmp,
                            originalBytes = resolvedOriginal,
                            compressedBytes = encoded.size,
                            width = working.width,
                            height = working.height,
                            quality = q,
                        )
                    }
                }

                val curMax = max(working.width, working.height)
                if (curMax <= MIN_SIDE_PX) break

                val nextMax = max(MIN_SIDE_PX, (curMax * SCALE_STEP).roundToInt())
                val ratio = nextMax.toFloat() / curMax.toFloat()
                val nextW = (working.width * ratio).roundToInt().coerceAtLeast(1)
                val nextH = (working.height * ratio).roundToInt().coerceAtLeast(1)
                if (nextW == working.width && nextH == working.height) break

                val scaled = Bitmap.createScaledBitmap(working, nextW, nextH, true)
                if (ownsWorking && scaled !== working) {
                    working.recycle()
                }
                working = scaled
                ownsWorking = working !== bitmap
            }

            // Ultra-dense noise fallback at MIN_SIDE_PX to guarantee strictly < 2MB
            for (q in FALLBACK_QUALITY_STEPS) {
                val encoded = encodeJpeg(working, q)
                bestBytes = encoded
                bestQuality = q
                if (encoded.size <= safeMaxBytes) break
            }

            val finalBytes = bestBytes ?: encodeJpeg(working, FALLBACK_QUALITY_STEPS.last())
            previewBmp = if (includePreview) createPreviewBitmap(working) else null
            val resolvedOriginal = if (originalBytesHint > 0) originalBytesHint else max(firstEncodedSize, finalBytes.size)
            return CompressedImagePayload(
                bytes = finalBytes,
                preview = previewBmp,
                originalBytes = resolvedOriginal,
                compressedBytes = finalBytes.size,
                width = working.width,
                height = working.height,
                quality = bestQuality,
            )
        } finally {
            if (ownsWorking && working !== previewBmp && !working.isRecycled) {
                working.recycle()
            }
        }
    }

    /**
     * Reads original byte length from ContentResolver, decodes with two-pass `inSampleSize` + EXIF orientation,
     * and compresses strictly `< 2MB`.
     */
    fun compressUriUnder2Mb(
        context: Context,
        uri: Uri,
        maxBytes: Int = TARGET_MODEL_IMAGE_BYTES,
        includePreview: Boolean = true,
    ): CompressedImagePayload? {
        val originalSize = resolveUriByteSize(context, uri)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        val rawMax = max(bounds.outWidth, bounds.outHeight)
        if (rawMax <= 0) return null

        val sampleSize = computeInSampleSize(rawMax, MAX_SIDE_PX)
        val decodeOpts = BitmapFactory.Options().apply {
            inSampleSize = sampleSize
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val decoded = context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, decodeOpts)
        } ?: return null

        val orientation = runCatching {
            context.contentResolver.openInputStream(uri)?.use { stream ->
                ExifInterface(stream).getAttributeInt(
                    ExifInterface.TAG_ORIENTATION,
                    ExifInterface.ORIENTATION_NORMAL,
                )
            }
        }.getOrNull() ?: ExifInterface.ORIENTATION_NORMAL

        val oriented = applyExifOrientation(decoded, orientation)
        return try {
            compressBitmapUnder2Mb(
                oriented,
                originalBytesHint = originalSize,
                maxBytes = maxBytes,
                includePreview = includePreview,
            )
        } finally {
            if (!oriented.isRecycled) oriented.recycle()
        }
    }

    /**
     * Decodes [file] with two-pass `inSampleSize` + EXIF orientation and compresses strictly `< 2MB`.
     */
    fun compressFileUnder2Mb(
        file: File,
        maxBytes: Int = TARGET_MODEL_IMAGE_BYTES,
        includePreview: Boolean = true,
    ): CompressedImagePayload? {
        if (!file.exists() || file.length() <= 0L) return null
        val originalSize = file.length().coerceAtMost(Int.MAX_VALUE.toLong()).toInt()

        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        val rawMax = max(bounds.outWidth, bounds.outHeight)
        if (rawMax <= 0) return null

        val sampleSize = computeInSampleSize(rawMax, MAX_SIDE_PX)
        val decodeOpts = BitmapFactory.Options().apply {
            inSampleSize = sampleSize
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val decoded = BitmapFactory.decodeFile(file.absolutePath, decodeOpts) ?: return null

        val orientation = runCatching {
            ExifInterface(file.absolutePath).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)

        val oriented = applyExifOrientation(decoded, orientation)
        return try {
            compressBitmapUnder2Mb(
                oriented,
                originalBytesHint = originalSize,
                maxBytes = maxBytes,
                includePreview = includePreview,
            )
        } finally {
            if (!oriented.isRecycled) oriented.recycle()
        }
    }

    /**
     * Final upload guardrail: ensures raw image bytes are strictly `< 2MB` before multipart upload.
     */
    fun ensureBytesUnder2Mb(
        bytes: ByteArray,
        maxBytes: Int = TARGET_MODEL_IMAGE_BYTES,
    ): ByteArray {
        val safeLimit = maxBytes.coerceIn(64_000, MAX_MODEL_IMAGE_BYTES - 1)
        if (bytes.size <= safeLimit) return bytes

        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        val rawMax = max(bounds.outWidth, bounds.outHeight)
        if (rawMax <= 0) return bytes

        val sampleSize = computeInSampleSize(rawMax, MAX_SIDE_PX)
        val decodeOpts = BitmapFactory.Options().apply {
            inSampleSize = sampleSize
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, decodeOpts) ?: return bytes
        val orientation = runCatching {
            ExifInterface(ByteArrayInputStream(bytes)).getAttributeInt(
                ExifInterface.TAG_ORIENTATION,
                ExifInterface.ORIENTATION_NORMAL,
            )
        }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)

        val oriented = applyExifOrientation(decoded, orientation)
        return try {
            compressBitmapUnder2Mb(
                oriented,
                originalBytesHint = bytes.size,
                maxBytes = safeLimit,
                includePreview = false,
            ).bytes
        } finally {
            if (!oriented.isRecycled) oriented.recycle()
        }
    }

    fun formatImageSize(bytes: Int): String {
        val safe = bytes.coerceAtLeast(0)
        return when {
            safe >= 1024 * 1024 -> String.format(Locale.US, "%.2f MB", safe / (1024.0 * 1024.0))
            safe >= 1024 -> String.format(Locale.US, "%d KB", max(1, (safe + 512) / 1024))
            else -> "$safe B"
        }
    }

    private fun computeInSampleSize(rawMaxSide: Int, targetMaxSide: Int): Int {
        var sample = 1
        while (rawMaxSide / (sample * 2) >= targetMaxSide) {
            sample *= 2
        }
        return sample
    }

    private fun encodeJpeg(bitmap: Bitmap, quality: Int): ByteArray {
        val baos = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.JPEG, quality, baos)
        return baos.toByteArray()
    }

    /**
     * Always allocates a fresh ARGB_8888 Bitmap independent from [source] so recycling [source]
     * in compression finally blocks can never invalidate the preview Bitmap rendered by Compose.
     */
    private fun createPreviewBitmap(source: Bitmap): Bitmap {
        val srcW = source.width.coerceAtLeast(1)
        val srcH = source.height.coerceAtLeast(1)
        val longest = max(srcW, srcH)
        val scale = min(1f, PREVIEW_MAX_SIDE_PX.toFloat() / longest.toFloat())
        val dstW = (srcW * scale).roundToInt().coerceAtLeast(1)
        val dstH = (srcH * scale).roundToInt().coerceAtLeast(1)
        val fresh = Bitmap.createBitmap(dstW, dstH, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(fresh)
        val paint = Paint(Paint.FILTER_BITMAP_FLAG)
        canvas.drawBitmap(source, null, Rect(0, 0, dstW, dstH), paint)
        return fresh
    }

    private fun resolveUriByteSize(context: Context, uri: Uri): Int {
        val fromAfd = runCatching {
            context.contentResolver.openAssetFileDescriptor(uri, "r")?.use { it.length }
        }.getOrNull() ?: -1L
        if (fromAfd > 0L) return fromAfd.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()

        val fromQuery = runCatching {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (idx >= 0 && !cursor.isNull(idx)) cursor.getLong(idx) else -1L
                } else {
                    -1L
                }
            }
        }.getOrNull() ?: -1L
        return if (fromQuery > 0L) fromQuery.coerceAtMost(Int.MAX_VALUE.toLong()).toInt() else 0
    }

    private fun applyExifOrientation(bitmap: Bitmap, orientation: Int): Bitmap {
        val matrix = Matrix()
        when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.postRotate(90f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.postRotate(180f)
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.postRotate(270f)
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.postScale(-1f, 1f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> matrix.postScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> {
                matrix.postRotate(90f)
                matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_TRANSVERSE -> {
                matrix.postRotate(270f)
                matrix.postScale(-1f, 1f)
            }
            else -> return bitmap
        }
        val transformed = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
        if (transformed !== bitmap) {
            bitmap.recycle()
        }
        return transformed
    }
}

/**
 * Reusable Jetpack Compose attachment preview card displaying thumbnail, resolution,
 * compression delta (`4.80 MB → 612 KB`), semantic green `≤ 2MB` badge, and remove action.
 */
@Composable
fun TcCompressedImagePreviewCard(
    bitmap: Bitmap,
    originalBytes: Int,
    compressedBytes: Int,
    width: Int,
    height: Int,
    onRemove: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val semantic = TeacherTheme.semantic
    val sizeDelta = if (originalBytes > 0 && compressedBytes > 0) {
        "${TcImageCompressor.formatImageSize(originalBytes)} → ${TcImageCompressor.formatImageSize(compressedBytes)}"
    } else if (compressedBytes > 0) {
        TcImageCompressor.formatImageSize(compressedBytes)
    } else {
        AppI18n.s(R.string.img_compress_ready)
    }
    val resolutionText = if (width > 0 && height > 0) "${width}×${height}" else ""
    val cardSummary = buildString {
        append(AppI18n.s(R.string.img_compress_preview_desc))
        if (resolutionText.isNotEmpty()) append(", $resolutionText")
        append(", $sizeDelta, ${AppI18n.s(R.string.img_compress_badge_under_2mb)}")
    }

    Surface(
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.75f)),
        shape = RoundedCornerShape(14.dp),
        modifier = modifier
            .fillMaxWidth()
            .semantics { contentDescription = cardSummary },
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
        ) {
            val imageBitmap = remember(bitmap) {
                if (!bitmap.isRecycled) runCatching { bitmap.asImageBitmap() }.getOrNull() else null
            }
            if (imageBitmap != null) {
                Image(
                    bitmap = imageBitmap,
                    contentDescription = AppI18n.s(R.string.img_compress_preview_desc),
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .size(54.dp)
                        .clip(RoundedCornerShape(10.dp)),
                )
            } else {
                Box(
                    modifier = Modifier
                        .size(54.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.surfaceContainerHighest),
                )
            }

            Column(
                verticalArrangement = Arrangement.spacedBy(3.dp),
                modifier = Modifier.weight(1f),
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = if (resolutionText.isNotEmpty()) resolutionText else AppI18n.s(R.string.img_compress_ready),
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurface,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Surface(
                        color = semantic.successContainer,
                        shape = RoundedCornerShape(6.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(3.dp),
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.CheckCircle,
                                contentDescription = null,
                                tint = semantic.success,
                                modifier = Modifier.size(12.dp),
                            )
                            Text(
                                text = AppI18n.s(R.string.img_compress_badge_under_2mb),
                                fontSize = 11.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = semantic.success,
                                maxLines = 1,
                                softWrap = false,
                            )
                        }
                    }
                }
                Text(
                    text = sizeDelta,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            IconButton(
                onClick = onRemove,
                modifier = Modifier.size(40.dp),
            ) {
                Icon(
                    imageVector = Icons.Rounded.Close,
                    contentDescription = AppI18n.s(R.string.img_compress_remove),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.size(18.dp),
                )
            }
        }
    }
}
