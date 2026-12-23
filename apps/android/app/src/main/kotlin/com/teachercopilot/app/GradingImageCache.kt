package com.teachercopilot.app

import android.content.Context
import java.io.File

/**
 * Bounded disk cache in [Context.getCacheDir] for downloaded grading exam photos,
 * keyed by sanitized fileId with a 20 MB total LRU eviction cap.
 */
internal object GradingImageCache {
    const val MAX_FILE_BYTES: Int = 20 * 1024 * 1024
    private const val MAX_CACHE_TOTAL_BYTES: Long = 20L * 1024L * 1024L
    private const val DIR_NAME = "tc_grading_images"
    private val cacheLock = Any()

    private fun cacheDir(context: Context): File =
        File(context.cacheDir, DIR_NAME).apply { if (!exists()) mkdirs() }

    private fun fileFor(context: Context, fileId: String): File {
        val safeName = fileId.replace(Regex("[^a-zA-Z0-9._-]"), "_")
        return File(cacheDir(context), "$safeName.img")
    }

    fun get(context: Context, fileId: String): ByteArray? {
        if (fileId.isBlank()) return null
        return synchronized(cacheLock) {
            val file = fileFor(context, fileId)
            if (!file.exists() || !file.isFile) return@synchronized null
            val len = file.length()
            if (len <= 0L || len > MAX_FILE_BYTES) {
                runCatching { file.delete() }
                return@synchronized null
            }
            runCatching {
                file.setLastModified(System.currentTimeMillis())
                file.readBytes()
            }.getOrNull()
        }
    }

    fun put(context: Context, fileId: String, bytes: ByteArray) {
        if (fileId.isBlank() || bytes.isEmpty() || bytes.size > MAX_FILE_BYTES) return
        synchronized(cacheLock) {
            val dir = cacheDir(context)
            val target = fileFor(context, fileId)
            val tmp = File(dir, "${target.name}.tmp")
            runCatching {
                tmp.writeBytes(bytes)
                if (target.exists()) target.delete()
                if (!tmp.renameTo(target)) {
                    target.writeBytes(bytes)
                    tmp.delete()
                }
                target.setLastModified(System.currentTimeMillis())
            }.onFailure {
                runCatching { tmp.delete() }
            }
            trimLocked(dir)
        }
    }

    fun clearAll(context: Context) {
        synchronized(cacheLock) {
            val dir = File(context.cacheDir, DIR_NAME)
            if (!dir.exists()) return
            dir.listFiles()?.forEach { file ->
                runCatching { file.delete() }
            }
        }
    }

    private fun trimLocked(dir: File) {
        val files = dir.listFiles()?.filter { it.isFile && !it.name.endsWith(".tmp") } ?: return
        var totalBytes = files.sumOf { it.length() }
        if (totalBytes <= MAX_CACHE_TOTAL_BYTES) return
        val oldestFirst = files.sortedBy { it.lastModified() }
        for (f in oldestFirst) {
            if (totalBytes <= MAX_CACHE_TOTAL_BYTES) break
            val len = f.length()
            if (runCatching { f.delete() }.getOrDefault(false)) {
                totalBytes -= len
            }
        }
    }
}
