<script setup lang="ts">
import { Delete, EditPen, Refresh } from '@element-plus/icons-vue'
import { useI18n } from '@/i18n'

export interface AiConversationSummary {
  id: string
  skill_name: string
  title: string
}

defineProps<{
  conversations: AiConversationSummary[]
  activeConvId: string
  busyConvId: string | null
}>()

const emit = defineEmits<{
  (e: 'new-chat'): void
  (e: 'refresh'): void
  (e: 'select', conv: AiConversationSummary): void
  (e: 'rename', conv: AiConversationSummary): void
  (e: 'delete', conv: AiConversationSummary): void
}>()

const { t } = useI18n()
</script>

<template>
  <aside class="w21-history" :aria-label="t('pages.ai_chat_recent_chats')">
    <el-button type="primary" class="w21-new-btn" @click="emit('new-chat')">
      + {{ t('pages.ai_chat_new_teaching_chat') }}
    </el-button>

    <div class="w21-history-head">
      <span class="w21-history-label">{{ t('pages.ai_chat_recent') }}</span>
      <el-button
        link
        size="small"
        :icon="Refresh"
        :aria-label="t('common.refresh')"
        :title="t('common.refresh')"
        @click="emit('refresh')"
      />
    </div>

    <div class="w21-history-list">
      <div
        v-for="c in conversations"
        :key="c.id"
        class="w21-conv-item"
        :class="{ active: c.id === activeConvId, busy: busyConvId === c.id }"
      >
        <button
          type="button"
          class="w21-conv-select"
          :title="c.title || t('pages.ai_chat_untitled_chat')"
          @click="emit('select', c)"
        >
          <span class="w21-conv-title">{{ c.title || t('pages.ai_chat_untitled_chat') }}</span>
        </button>

        <div class="w21-conv-actions">
          <button
            type="button"
            class="w21-conv-icon-btn"
            :disabled="busyConvId === c.id"
            :title="t('ux.renameConv')"
            :aria-label="t('ux.renameConv')"
            @click.stop="emit('rename', c)"
          >
            <el-icon :size="13"><EditPen /></el-icon>
          </button>
          <button
            type="button"
            class="w21-conv-icon-btn is-danger"
            :disabled="busyConvId === c.id"
            :title="t('ux.deleteConv')"
            :aria-label="t('ux.deleteConv')"
            @click.stop="emit('delete', c)"
          >
            <el-icon :size="13"><Delete /></el-icon>
          </button>
        </div>
      </div>

      <div v-if="conversations.length === 0" class="w21-conv-empty">
        {{ t('pages.ai_chat_no_history_yet') }}
      </div>
    </div>
  </aside>
</template>

<style scoped>
.w21-history {
  width: 248px;
  flex-shrink: 0;
  border-right: 1px solid var(--tc-border-default);
  background: var(--tc-surface-bg);
  padding: 14px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
}
.w21-new-btn {
  width: 100%;
}
.w21-history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.w21-history-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--tc-text-muted);
  padding: 2px 4px;
}
.w21-history-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.w21-conv-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px 4px 8px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  transition: background-color 120ms ease, border-color 120ms ease;
}
.w21-conv-item:hover {
  background: var(--tc-surface-subtle);
}
.w21-conv-item.active {
  background: var(--tc-brand-primary-container, var(--tc-brand-soft));
  border-color: rgba(23, 59, 171, 0.24);
}
.w21-conv-item.busy {
  opacity: 0.6;
}
.w21-conv-select {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  padding: 4px 2px;
  text-align: left;
  cursor: pointer;
}
.w21-conv-title {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.w21-conv-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
  opacity: 0;
  transition: opacity 120ms ease;
}
.w21-conv-item:hover .w21-conv-actions,
.w21-conv-item:focus-within .w21-conv-actions,
.w21-conv-item.active .w21-conv-actions {
  opacity: 1;
}
.w21-conv-icon-btn {
  width: 24px;
  height: 24px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--tc-text-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
}
.w21-conv-icon-btn:hover:not(:disabled) {
  background: var(--tc-surface-card);
  color: var(--tc-brand-primary);
}
.w21-conv-icon-btn.is-danger:hover:not(:disabled) {
  background: var(--tc-danger-soft);
  color: var(--tc-semantic-danger);
}
.w21-conv-icon-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.w21-conv-empty {
  font-size: 12px;
  color: var(--tc-text-muted);
  padding: 8px 4px;
}
@media (hover: none) {
  .w21-conv-actions {
    opacity: 1;
  }
}
@media (max-width: 900px) {
  .w21-history {
    width: 100%;
    max-height: 170px;
    border-right: none;
    border-bottom: 1px solid var(--tc-border-default);
  }
}
</style>
