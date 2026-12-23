package com.teachercopilot.sync

/**
 * Shared 6-state sync model aligned with docs/ui/design-system.md & packages/shared-schemas/enums.json.
 */
enum class SyncState {
    SYNCED,
    OFFLINE,
    PENDING,
    SYNCING,
    FAILED,
    CONFLICT;

    fun displayLabel(count: Int = 0, isEnglish: Boolean = false): String = when (this) {
        SYNCED -> if (isEnglish) "Synced" else "已同步"
        OFFLINE -> if (isEnglish) "Offline · Saved locally" else "离线模式 · 操作将本地保存"
        PENDING -> if (isEnglish) "Pending ($count)" else "待同步 ($count 条)"
        SYNCING -> if (isEnglish) "Syncing ($count)" else "正在同步 ($count 条)"
        FAILED -> if (isEnglish) "Sync failed ($count)" else "同步失败 ($count 条)"
        CONFLICT -> if (isEnglish) "$count conflict(s) to resolve" else "存在 $count 项冲突待处理"
    }
}

object TCDesignTokenHex {
    const val BRAND_PRIMARY_LIGHT = "#165DFF"
    const val BRAND_PRIMARY_DARK = "#4C8DFF"
    const val BRAND_CYAN_LIGHT = "#009CEB"
    const val BRAND_AI_LIGHT = "#D97706"
    const val BRAND_AI_DARK = "#FBBF24"
}
