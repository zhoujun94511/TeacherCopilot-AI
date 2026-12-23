package com.teachercopilot.app

import android.content.Context
import android.media.MediaRecorder
import android.os.Build
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Off-main-thread MediaRecorder controller for in-app voice dictation.
 * Runs MediaRecorder prepare/start/stop/release and cache file cleanup strictly on [Dispatchers.IO]
 * and serializes start/stop/cancel transitions via a Mutex.
 */
internal class VoiceRecorderController(
    private val appContext: Context,
    private val cleanupScope: CoroutineScope,
) {
    private val lock = Mutex()
    private var recorder: MediaRecorder? = null
    private var audioFile: File? = null

    @Suppress("DEPRECATION")
    suspend fun start(): Boolean = lock.withLock {
        stopAndReleaseLocked(deleteFile = true)
        withContext(Dispatchers.IO) {
            val dir = File(appContext.cacheDir, "voice").apply { mkdirs() }
            val outFile = File(dir, "voice_${System.currentTimeMillis()}.m4a")
            var rec: MediaRecorder? = null
            try {
                val r = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    MediaRecorder(appContext)
                } else {
                    MediaRecorder()
                }
                rec = r
                r.setAudioSource(MediaRecorder.AudioSource.MIC)
                r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
                r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
                r.setOutputFile(outFile.absolutePath)
                r.prepare()
                r.start()
                recorder = r
                audioFile = outFile
                true
            } catch (_: Exception) {
                runCatching { rec?.release() }
                runCatching { outFile.delete() }
                false
            }
        }
    }

    suspend fun stopAndCaptureFile(): File? = lock.withLock {
        val currentRecorder = recorder
        val currentFile = audioFile
        recorder = null
        audioFile = null
        withContext(NonCancellable + Dispatchers.IO) {
            try {
                runCatching { currentRecorder?.stop() }
            } finally {
                runCatching { currentRecorder?.release() }
            }
            if (currentFile != null && currentFile.exists() && currentFile.length() > 0L) {
                currentFile
            } else {
                runCatching { currentFile?.delete() }
                null
            }
        }
    }

    fun cancelAsync() {
        cleanupScope.launch(NonCancellable + Dispatchers.IO) {
            lock.withLock {
                stopAndReleaseLocked(deleteFile = true)
            }
        }
    }

    private suspend fun stopAndReleaseLocked(deleteFile: Boolean) {
        val currentRecorder = recorder
        val currentFile = audioFile
        recorder = null
        audioFile = null
        if (currentRecorder == null && currentFile == null) return
        withContext(NonCancellable + Dispatchers.IO) {
            try {
                runCatching { currentRecorder?.stop() }
            } finally {
                runCatching { currentRecorder?.release() }
            }
            if (deleteFile) {
                runCatching { currentFile?.delete() }
            }
        }
    }
}
