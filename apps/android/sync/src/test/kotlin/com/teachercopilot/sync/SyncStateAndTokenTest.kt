package com.teachercopilot.sync

import org.junit.Assert.assertEquals
import org.junit.Test

class SyncStateAndTokenTest {
    @Test
    fun syncStateProducesExplicitChineseLabels() {
        assertEquals(6, SyncState.entries.size)
        assertEquals("离线模式 · 操作将本地保存", SyncState.OFFLINE.displayLabel())
        assertEquals("待同步 (3 条)", SyncState.PENDING.displayLabel(3))
        assertEquals("存在 2 项冲突待处理", SyncState.CONFLICT.displayLabel(2))
    }

    @Test
    fun designTokensMatchCanonicalPalette() {
        assertEquals("#165DFF", TCDesignTokenHex.BRAND_PRIMARY_LIGHT)
        assertEquals("#4C8DFF", TCDesignTokenHex.BRAND_PRIMARY_DARK)
        assertEquals("#D97706", TCDesignTokenHex.BRAND_AI_LIGHT)
    }
}
