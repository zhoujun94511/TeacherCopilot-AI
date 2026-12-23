package com.teachercopilot.app

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.io.InterruptedIOException
import java.net.HttpURLConnection
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Cancellation-safe replacement for kotlin.runCatching inside suspend functions.
 * Always rethrows [CancellationException] so structured concurrency is never broken.
 */
internal inline fun <T> suspendRunCatching(block: () -> T): Result<T> = try {
    Result.success(block())
} catch (ce: CancellationException) {
    throw ce
} catch (t: Throwable) {
    Result.failure(t)
}

/**
 * Tracks the currently executing [HttpURLConnection] on a cancellable I/O worker thread
 * so coroutine cancellation immediately aborts blocked socket I/O via [HttpURLConnection.disconnect].
 */
internal object ActiveHttpConnectionRegistry {
    private val threadSlot = ThreadLocal<AtomicReference<HttpURLConnection?>>()
    private val threadCancelled = ThreadLocal<AtomicBoolean>()

    fun isCurrentThreadCancelled(): Boolean =
        Thread.currentThread().isInterrupted || (threadCancelled.get()?.get() == true)

    fun register(conn: HttpURLConnection) {
        if (isCurrentThreadCancelled()) {
            runCatching { conn.disconnect() }
            throw InterruptedIOException("Request cancelled")
        }
        threadSlot.get()?.set(conn)
        if (isCurrentThreadCancelled()) {
            threadSlot.get()?.compareAndSet(conn, null)
            runCatching { conn.disconnect() }
            throw InterruptedIOException("Request cancelled")
        }
    }

    fun unregister(conn: HttpURLConnection) {
        threadSlot.get()?.compareAndSet(conn, null)
    }

    internal fun attachSlot(
        slot: AtomicReference<HttpURLConnection?>,
        cancelledFlag: AtomicBoolean,
    ): Pair<AtomicReference<HttpURLConnection?>?, AtomicBoolean?> {
        val prevSlot = threadSlot.get()
        val prevCancelled = threadCancelled.get()
        threadSlot.set(slot)
        threadCancelled.set(cancelledFlag)
        return prevSlot to prevCancelled
    }

    internal fun restoreSlot(prev: Pair<AtomicReference<HttpURLConnection?>?, AtomicBoolean?>) {
        val (prevSlot, prevCancelled) = prev
        if (prevSlot == null) threadSlot.remove() else threadSlot.set(prevSlot)
        if (prevCancelled == null) threadCancelled.remove() else threadCancelled.set(prevCancelled)
    }
}

internal inline fun <T> withTrackedConnection(
    conn: HttpURLConnection,
    block: (HttpURLConnection) -> T,
): T {
    ActiveHttpConnectionRegistry.register(conn)
    return try {
        block(conn)
    } finally {
        ActiveHttpConnectionRegistry.unregister(conn)
        runCatching { conn.disconnect() }
    }
}

private val tcCancellableIoExecutor = Executors.newCachedThreadPool { runnable ->
    Thread(runnable, "tc-cancellable-io").apply { isDaemon = true }
}

private val tcDisconnectExecutor = Executors.newCachedThreadPool { runnable ->
    Thread(runnable, "tc-http-disconnect").apply { isDaemon = true }
}

/**
 * Disconnects an [HttpURLConnection] on a dedicated background daemon executor so
 * socket teardown still runs even when the caller's coroutine scope is already cancelled.
 */
internal fun disconnectAsync(conn: HttpURLConnection?) {
    if (conn == null) return
    tcDisconnectExecutor.execute {
        runCatching { conn.disconnect() }
    }
}

/**
 * Executes a blocking network/IO call on a background daemon thread with immediate
 * coroutine cancellation support: disconnects the active [HttpURLConnection] and interrupts
 * the worker thread as soon as the calling coroutine is cancelled.
 */
internal suspend fun <T> withCancellableIo(block: () -> T): T =
    withContext(Dispatchers.IO) {
        suspendCancellableCoroutine { cont ->
            val connSlot = AtomicReference<HttpURLConnection?>(null)
            val cancelled = AtomicBoolean(false)
            val future = tcCancellableIoExecutor.submit {
                val prevSlot = ActiveHttpConnectionRegistry.attachSlot(connSlot, cancelled)
                try {
                    if (cancelled.get()) return@submit
                    val value = block()
                    if (cont.isActive) cont.resume(value)
                } catch (t: Throwable) {
                    if (cancelled.get() || !cont.isActive) return@submit
                    cont.resumeWithException(t)
                } finally {
                    ActiveHttpConnectionRegistry.restoreSlot(prevSlot)
                    Thread.interrupted()
                }
            }
            cont.invokeOnCancellation {
                cancelled.set(true)
                disconnectAsync(connSlot.getAndSet(null))
                future.cancel(true)
            }
        }
    }

internal data class BatchUploadOutcome(
    val fileIds: List<String>,
    val failedCount: Int,
)

/**
 * Runs batch image compression/uploads with bounded concurrency ([maxConcurrency])
 * while preserving item order and propagating structured cancellation.
 */
internal suspend fun <T> uploadBatchBounded(
    items: List<T>,
    maxConcurrency: Int = 3,
    onProgress: ((completed: Int, total: Int) -> Unit)? = null,
    uploadItem: suspend (index: Int, item: T) -> String?,
): BatchUploadOutcome = coroutineScope {
    val semaphore = Semaphore(maxConcurrency.coerceAtLeast(1))
    val completed = AtomicInteger(0)
    val total = items.size
    val deferreds = items.mapIndexed { idx, item ->
        async {
            semaphore.withPermit {
                currentCoroutineContext().ensureActive()
                val uploadedId = try {
                    uploadItem(idx, item)
                } catch (ce: CancellationException) {
                    throw ce
                } catch (_: Exception) {
                    null
                }
                onProgress?.invoke(completed.incrementAndGet(), total)
                uploadedId
            }
        }
    }
    val results = deferreds.awaitAll()
    val fileIds = results.filterNotNull()
    BatchUploadOutcome(
        fileIds = fileIds,
        failedCount = results.size - fileIds.size,
    )
}
