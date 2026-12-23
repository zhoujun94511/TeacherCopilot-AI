package com.teachercopilot.app

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class CachedClass(
    val id: String,
    val name: String,
    val gradeLevel: String,
    val studentCount: Int? = null,
)
data class CachedStudent(
    val id: String,
    val classId: String,
    val studentNo: String,
    val name: String,
    val status: String = "active",
)
data class SyncMirrorRecord(
    val entityType: String,
    val entityId: String,
    val payloadJson: String,
    val entityVersion: Int,
    val updatedAt: Long,
)
data class PersistedOutboxOp(
    val operationId: String,
    val entityType: String,
    val entityId: String,
    val operationType: String,
    val payloadJson: String,
    val baseVersion: Int,
    val status: String,
    val errorMessage: String = "",
    val retryCount: Int = 0,
    val nextRetryAt: Long = 0L,
)

/**
 * Local SQLite persistence for offline-first classroom roster & transactional Outbox queue.
 * Process-wide thread-safe singleton with WAL mode & busy_timeout enabled.
 */
class LocalTeacherDatabase private constructor(context: Context) :
    SQLiteOpenHelper(context.applicationContext, "teacher_copilot_local.db", null, 6) {

    init {
        setWriteAheadLoggingEnabled(true)
    }

    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.enableWriteAheadLogging()
        db.rawQuery("PRAGMA busy_timeout=5000", null).use { it.moveToFirst() }
    }

    companion object {
        @Volatile
        private var instance: LocalTeacherDatabase? = null

        fun getInstance(context: Context): LocalTeacherDatabase =
            instance ?: synchronized(this) {
                instance ?: LocalTeacherDatabase(context.applicationContext).also { instance = it }
            }
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE local_classes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                grade_level TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE local_students (
                id TEXT PRIMARY KEY,
                class_id TEXT NOT NULL,
                student_no TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS sync_mirror (
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                entity_version INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (entity_type, entity_id)
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE outbox_operations (
                operation_id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                operation_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                base_version INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                error_message TEXT NOT NULL DEFAULT '',
                retry_count INTEGER NOT NULL DEFAULT 0,
                next_retry_at INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                is_user INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_outbox_status_created ON outbox_operations(status, created_at)")
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_local_students_class_id ON local_students(class_id)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL(
                """
                CREATE TABLE IF NOT EXISTS ai_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    is_user INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                )
                """.trimIndent(),
            )
        }
        if (oldVersion < 3) {
            runCatching {
                db.execSQL("ALTER TABLE outbox_operations ADD COLUMN error_message TEXT NOT NULL DEFAULT ''")
            }
        }
        if (oldVersion < 4) {
            db.execSQL("CREATE INDEX IF NOT EXISTS idx_outbox_status_created ON outbox_operations(status, created_at)")
            db.execSQL("CREATE INDEX IF NOT EXISTS idx_local_students_class_id ON local_students(class_id)")
        }
        if (oldVersion < 5) {
            runCatching {
                db.execSQL("ALTER TABLE local_students ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
            }
            db.execSQL(
                """
                CREATE TABLE IF NOT EXISTS sync_mirror (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    entity_version INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (entity_type, entity_id)
                )
                """.trimIndent(),
            )
        }
        if (oldVersion < 6) {
            runCatching {
                db.execSQL("ALTER TABLE outbox_operations ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0")
            }
            runCatching {
                db.execSQL("ALTER TABLE outbox_operations ADD COLUMN next_retry_at INTEGER NOT NULL DEFAULT 0")
            }
            // Clear unbounded write-only sync_mirror rows accumulated in older builds
            runCatching { db.delete("sync_mirror", null, null) }
        }
    }

    fun replaceAiMessages(messages: List<Pair<Boolean, String>>, limit: Int = 40) {
        val trimmed = messages.filter { it.second.isNotBlank() }.takeLast(limit)
        val baseNow = System.currentTimeMillis()
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("ai_messages", null, null)
            trimmed.forEachIndexed { idx, (isUser, text) ->
                db.insert(
                    "ai_messages",
                    null,
                    ContentValues().apply {
                        put("is_user", if (isUser) 1 else 0)
                        put("text", text)
                        put("created_at", baseNow + idx)
                    },
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun appendAiMessage(isUser: Boolean, text: String) {
        if (text.isBlank()) return
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.insert(
                "ai_messages",
                null,
                ContentValues().apply {
                    put("is_user", if (isUser) 1 else 0)
                    put("text", text)
                    put("created_at", System.currentTimeMillis())
                },
            )
            db.execSQL(
                "DELETE FROM ai_messages WHERE id NOT IN (SELECT id FROM ai_messages ORDER BY id DESC LIMIT 100)",
            )
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun listAiMessages(limit: Int = 40): List<Pair<Boolean, String>> {
        val out = mutableListOf<Pair<Boolean, String>>()
        readableDatabase.rawQuery(
            "SELECT is_user, text FROM (SELECT id, is_user, text FROM ai_messages ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            arrayOf(limit.toString()),
        ).use { c ->
            while (c.moveToNext()) {
                out.add((c.getInt(0) == 1) to c.getString(1))
            }
        }
        return out
    }

    fun replaceClasses(items: List<CachedClass>) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("local_classes", null, null)
            items.forEach { item ->
                db.insertWithOnConflict(
                    "local_classes",
                    null,
                    ContentValues().apply {
                        put("id", item.id)
                        put("name", item.name)
                        put("grade_level", item.gradeLevel)
                    },
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun listClasses(): List<CachedClass> {
        val out = mutableListOf<CachedClass>()
        readableDatabase.rawQuery("SELECT id, name, grade_level FROM local_classes ORDER BY name", null).use { c ->
            while (c.moveToNext()) {
                out.add(CachedClass(c.getString(0), c.getString(1), c.getString(2)))
            }
        }
        return out
    }

    fun replaceStudents(classId: String, items: List<CachedStudent>) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("local_students", "class_id = ?", arrayOf(classId))
            items.forEach { s ->
                db.insertWithOnConflict(
                    "local_students",
                    null,
                    ContentValues().apply {
                        put("id", s.id)
                        put("class_id", s.classId)
                        put("student_no", s.studentNo)
                        put("name", s.name)
                        put("status", s.status.ifBlank { "active" })
                    },
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun listStudents(classId: String): List<CachedStudent> {
        val out = mutableListOf<CachedStudent>()
        readableDatabase.rawQuery(
            "SELECT id, class_id, student_no, name, status FROM local_students WHERE class_id = ? ORDER BY student_no, name",
            arrayOf(classId),
        ).use { c ->
            while (c.moveToNext()) {
                out.add(
                    CachedStudent(
                        id = c.getString(0),
                        classId = c.getString(1),
                        studentNo = c.getString(2),
                        name = c.getString(3),
                        status = c.getString(4)?.takeIf { it.isNotBlank() } ?: "active",
                    ),
                )
            }
        }
        return out
    }

    fun upsertSyncMirrorChanges(changes: List<SyncMirrorRecord>) {
        if (changes.isEmpty()) return
        val db = writableDatabase
        db.beginTransaction()
        try {
            changes.takeLast(200).forEach { ch ->
                db.insertWithOnConflict(
                    "sync_mirror",
                    null,
                    ContentValues().apply {
                        put("entity_type", ch.entityType)
                        put("entity_id", ch.entityId)
                        put("payload_json", ch.payloadJson)
                        put("entity_version", ch.entityVersion)
                        put("updated_at", ch.updatedAt)
                    },
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.execSQL(
                "DELETE FROM sync_mirror WHERE rowid NOT IN (SELECT rowid FROM sync_mirror ORDER BY updated_at DESC LIMIT 200)",
            )
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun listSyncMirrorChanges(entityType: String? = null): List<SyncMirrorRecord> {
        val out = mutableListOf<SyncMirrorRecord>()
        val cursor = if (entityType.isNullOrBlank()) {
            readableDatabase.rawQuery(
                "SELECT entity_type, entity_id, payload_json, entity_version, updated_at FROM sync_mirror ORDER BY updated_at DESC",
                null,
            )
        } else {
            readableDatabase.rawQuery(
                "SELECT entity_type, entity_id, payload_json, entity_version, updated_at FROM sync_mirror WHERE entity_type = ? ORDER BY updated_at DESC",
                arrayOf(entityType),
            )
        }
        cursor.use { c ->
            while (c.moveToNext()) {
                out.add(
                    SyncMirrorRecord(
                        entityType = c.getString(0),
                        entityId = c.getString(1),
                        payloadJson = c.getString(2),
                        entityVersion = c.getInt(3),
                        updatedAt = c.getLong(4),
                    ),
                )
            }
        }
        return out
    }

    fun enqueueOutboxBatch(ops: List<PersistedOutboxOp>) {
        val db = writableDatabase
        val now = System.currentTimeMillis()
        db.beginTransaction()
        try {
            ops.forEach { op ->
                db.insertWithOnConflict(
                    "outbox_operations",
                    null,
                    ContentValues().apply {
                        put("operation_id", op.operationId)
                        put("entity_type", op.entityType)
                        put("entity_id", op.entityId)
                        put("operation_type", op.operationType)
                        put("payload_json", op.payloadJson)
                        put("base_version", op.baseVersion)
                        put("status", op.status)
                        put("created_at", now)
                        put("error_message", op.errorMessage)
                        put("retry_count", op.retryCount)
                        put("next_retry_at", op.nextRetryAt)
                    },
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    /**
     * Atomically replaces any unsynced (pending/failed) outbox rows belonging to [sessionId]
     * before enqueueing the updated roll-call batch so repeated offline submits for the same
     * (workspace, class, date, period) reuse one deterministic session without duplicating rows.
     */
    fun replacePendingRollCallOutbox(sessionId: String, ops: List<PersistedOutboxOp>) {
        val db = writableDatabase
        val now = System.currentTimeMillis()
        db.beginTransaction()
        try {
            db.delete(
                "outbox_operations",
                "status IN ('pending','failed') AND ((entity_type = 'attendance_session' AND entity_id = ?) OR (entity_type = 'attendance_record' AND payload_json LIKE ?))",
                arrayOf(sessionId, "%\"session_id\":\"$sessionId\"%"),
            )
            ops.forEach { op ->
                db.insertWithOnConflict(
                    "outbox_operations",
                    null,
                    ContentValues().apply {
                        put("operation_id", op.operationId)
                        put("entity_type", op.entityType)
                        put("entity_id", op.entityId)
                        put("operation_type", op.operationType)
                        put("payload_json", op.payloadJson)
                        put("base_version", op.baseVersion)
                        put("status", op.status)
                        put("created_at", now)
                        put("error_message", op.errorMessage)
                        put("retry_count", op.retryCount)
                        put("next_retry_at", op.nextRetryAt)
                    },
                    SQLiteDatabase.CONFLICT_REPLACE,
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    /**
     * Atomically coalesces any unsynced (pending/failed) recitation_record outbox rows for the same
     * (workspaceId, taskId, studentId) before inserting [op], preserving the earliest pending baseVersion
     * so repeated offline status toggles or remark edits never cause self-inflicted VERSION_CONFLICT.
     */
    fun replacePendingRecitationOutbox(
        workspaceId: String,
        taskId: String,
        studentId: String,
        op: PersistedOutboxOp,
    ) {
        val db = writableDatabase
        val now = System.currentTimeMillis()
        db.beginTransaction()
        try {
            val existingPending = mutableListOf<PersistedOutboxOp>()
            db.rawQuery(
                "SELECT operation_id, entity_type, entity_id, operation_type, payload_json, base_version, status, error_message, retry_count, next_retry_at FROM outbox_operations WHERE status IN ('pending','failed') AND entity_type = 'recitation_record' ORDER BY created_at ASC, rowid ASC",
                null,
            ).use { c ->
                while (c.moveToNext()) {
                    existingPending.add(
                        PersistedOutboxOp(
                            c.getString(0), c.getString(1), c.getString(2), c.getString(3),
                            c.getString(4), c.getInt(5), c.getString(6), c.getString(7) ?: "",
                            c.getInt(8), c.getLong(9),
                        ),
                    )
                }
            }
            val plan = coalescePendingRecitationOutbox(existingPending, workspaceId, taskId, studentId, op)
            plan.deleteOperationIds.forEach { oldOpId ->
                db.delete("outbox_operations", "operation_id = ?", arrayOf(oldOpId))
            }
            val coalesced = plan.coalescedOp
            db.insertWithOnConflict(
                "outbox_operations",
                null,
                ContentValues().apply {
                    put("operation_id", coalesced.operationId)
                    put("entity_type", coalesced.entityType)
                    put("entity_id", coalesced.entityId)
                    put("operation_type", coalesced.operationType)
                    put("payload_json", coalesced.payloadJson)
                    put("base_version", coalesced.baseVersion)
                    put("status", coalesced.status)
                    put("created_at", now)
                    put("error_message", coalesced.errorMessage)
                    put("retry_count", coalesced.retryCount)
                    put("next_retry_at", coalesced.nextRetryAt)
                },
                SQLiteDatabase.CONFLICT_REPLACE,
            )
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    private fun queryOutboxRows(whereClause: String, whereArgs: Array<String>?): List<PersistedOutboxOp> {
        val out = mutableListOf<PersistedOutboxOp>()
        readableDatabase.rawQuery(
            "SELECT operation_id, entity_type, entity_id, operation_type, payload_json, base_version, status, error_message, retry_count, next_retry_at FROM outbox_operations WHERE $whereClause ORDER BY CASE WHEN entity_type = 'attendance_session' THEN 0 ELSE 1 END ASC, created_at ASC, rowid ASC",
            whereArgs,
        ).use { c ->
            while (c.moveToNext()) {
                out.add(
                    PersistedOutboxOp(
                        c.getString(0),
                        c.getString(1),
                        c.getString(2),
                        c.getString(3),
                        c.getString(4),
                        c.getInt(5),
                        c.getString(6),
                        c.getString(7) ?: "",
                        c.getInt(8),
                        c.getLong(9),
                    ),
                )
            }
        }
        return out
    }

    /** Returns ONLY operations ready for an immediate network push (respecting backoff & retry cap). */
    fun listEligibleOutboxForSync(nowMs: Long = System.currentTimeMillis()): List<PersistedOutboxOp> =
        queryOutboxRows(
            OutboxBackoffPolicy.ELIGIBLE_FOR_SYNC_WHERE,
            arrayOf(OutboxBackoffPolicy.MAX_RETRIES.toString(), nowMs.toString()),
        )

    /** Returns ALL unsynced local operations (including backoff-deferred & retry-exhausted) for UI/status. */
    fun listPendingOutbox(): List<PersistedOutboxOp> =
        queryOutboxRows(OutboxBackoffPolicy.PENDING_UI_WHERE, null)

    fun hasExhaustedFailedOutbox(): Boolean {
        readableDatabase.rawQuery(
            "SELECT 1 FROM outbox_operations WHERE status = 'failed' OR (status = 'pending' AND retry_count >= ?) LIMIT 1",
            arrayOf(OutboxBackoffPolicy.MAX_RETRIES.toString()),
        ).use { c ->
            return c.moveToFirst()
        }
    }

    fun recordOutboxPushFailure(
        operationIds: List<String>,
        errorMessage: String,
        nowMs: Long = System.currentTimeMillis(),
    ) {
        if (operationIds.isEmpty()) return
        val db = writableDatabase
        db.beginTransaction()
        try {
            operationIds.forEach { opId ->
                val curRetry = db.rawQuery(
                    "SELECT retry_count FROM outbox_operations WHERE operation_id = ? AND status IN ('pending','failed')",
                    arrayOf(opId),
                ).use { c -> if (c.moveToFirst()) c.getInt(0) else null } ?: return@forEach
                val (nextCount, nextRetryAt, nextStatus) = OutboxBackoffPolicy.computeNextRetry(curRetry, nowMs)
                db.update(
                    "outbox_operations",
                    ContentValues().apply {
                        put("retry_count", nextCount)
                        put("next_retry_at", nextRetryAt)
                        put("status", nextStatus)
                        if (errorMessage.isNotBlank()) put("error_message", errorMessage)
                    },
                    "operation_id = ?",
                    arrayOf(opId),
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun resetOutboxBackoffForManualRetry() {
        writableDatabase.update(
            "outbox_operations",
            ContentValues().apply {
                put("retry_count", 0)
                put("next_retry_at", 0L)
                put("status", "pending")
            },
            "status IN ('pending','failed')",
            null,
        )
    }

    fun listRejectedOutbox(): List<PersistedOutboxOp> {
        val out = mutableListOf<PersistedOutboxOp>()
        readableDatabase.rawQuery(
            "SELECT operation_id, entity_type, entity_id, operation_type, payload_json, base_version, status, error_message FROM outbox_operations WHERE status = 'rejected' ORDER BY created_at DESC, rowid DESC",
            null,
        ).use { c ->
            while (c.moveToNext()) {
                out.add(
                    PersistedOutboxOp(
                        c.getString(0),
                        c.getString(1),
                        c.getString(2),
                        c.getString(3),
                        c.getString(4),
                        c.getInt(5),
                        c.getString(6),
                        c.getString(7) ?: "",
                    ),
                )
            }
        }
        return out
    }

    fun countConflictOutbox(): Int {
        readableDatabase.rawQuery(
            "SELECT COUNT(*) FROM outbox_operations WHERE status = 'conflict'",
            null,
        ).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    fun markOutboxRejected(errors: Map<String, String>) {
        if (errors.isEmpty()) return
        val db = writableDatabase
        db.beginTransaction()
        try {
            errors.forEach { (id, errMsg) ->
                db.update(
                    "outbox_operations",
                    ContentValues().apply {
                        put("status", "rejected")
                        put("error_message", errMsg)
                    },
                    "operation_id = ?",
                    arrayOf(id),
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun deleteOutboxOp(operationId: String) {
        writableDatabase.delete("outbox_operations", "operation_id = ?", arrayOf(operationId))
    }

    fun markOutboxSynced(operationIds: List<String>) {
        markOutboxStatus(operationIds, "synced")
        pruneSyncedOutbox()
    }

    fun pruneSyncedOutbox(olderThanMs: Long = 7L * 24L * 60L * 60L * 1000L) {
        val cutoff = System.currentTimeMillis() - olderThanMs
        writableDatabase.delete(
            "outbox_operations",
            "status = 'synced' AND created_at < ?",
            arrayOf(cutoff.toString()),
        )
    }

    fun applyOutboxChunkOutcome(outcome: LiveBackendClient.SyncPushOutcome) {
        markOutboxSynced(outcome.syncedIds)
        markOutboxStatus(outcome.conflictIds, "conflict")
        if (outcome.rejectedErrors.isNotEmpty()) {
            markOutboxRejected(outcome.rejectedErrors)
        } else {
            markOutboxStatus(outcome.rejectedIds, "rejected")
        }
    }

    fun markOutboxStatus(operationIds: List<String>, status: String) {
        if (operationIds.isEmpty()) return
        val db = writableDatabase
        db.beginTransaction()
        try {
            operationIds.forEach { id ->
                db.update(
                    "outbox_operations",
                    ContentValues().apply { put("status", status) },
                    "operation_id = ?",
                    arrayOf(id),
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun purgeResolvedConflictOutboxRows(
        keepingEntityIds: Set<String>? = null,
        keepingOperationIds: Set<String> = emptySet(),
        keepingCompositeKeys: Set<String> = emptySet(),
    ): Int {
        val keptEntities = keepingEntityIds?.map { it.trim() }?.filter { it.isNotEmpty() }?.toSet().orEmpty()
        val keptOps = keepingOperationIds.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        val keptComposites = keepingCompositeKeys.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        if (keptEntities.isEmpty() && keptOps.isEmpty() && keptComposites.isEmpty()) {
            return writableDatabase.delete("outbox_operations", "status = 'conflict'", null)
        }
        val conflictRows = queryOutboxRows("status = 'conflict'", null)
        val idsToPurge = selectConflictOutboxOperationIdsToPurge(
            rows = conflictRows,
            keepingEntityIds = keptEntities,
            keepingOperationIds = keptOps,
            keepingCompositeKeys = keptComposites,
        )
        if (idsToPurge.isEmpty()) return 0
        val db = writableDatabase
        var deleted = 0
        db.beginTransaction()
        try {
            idsToPurge.forEach { opId ->
                deleted += db.delete("outbox_operations", "operation_id = ? AND status = 'conflict'", arrayOf(opId))
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        return deleted
    }

    fun clearAiMessages() {
        writableDatabase.delete("ai_messages", null, null)
    }

    fun clearWorkspaceCache() {
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("local_classes", null, null)
            db.delete("local_students", null, null)
            db.delete("outbox_operations", null, null)
            db.delete("sync_mirror", null, null)
            db.delete("ai_messages", null, null)
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun clearAllOnLogout() {
        clearWorkspaceCache()
    }
}

internal fun buildPurgeConflictOutboxWhereClause(
    keepingEntityIds: Set<String>?,
): Pair<String, Array<String>?> {
    val kept = keepingEntityIds?.map { it.trim() }?.filter { it.isNotEmpty() }.orEmpty().distinct()
    if (kept.isEmpty()) {
        return "status = 'conflict'" to null
    }
    val placeholders = kept.joinToString(",") { "?" }
    return "status = 'conflict' AND entity_id NOT IN ($placeholders)" to kept.toTypedArray()
}
