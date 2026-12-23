<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/i18n'
import { renderSafeMarkdown } from '@/utils/markdown'

export interface ChatMessageItem {
  id: string
  role: string
  content: string
  provider_type: string | null
  model_name: string | null
}

const props = defineProps<{
  message: ChatMessageItem
  sending: boolean
  hasActiveConv: boolean
  hasActiveClass: boolean
  savingResourceId: string | null
  savingHomeworkId: string | null
  savingNoteId: string | null
}>()

const emit = defineEmits<{
  (e: 'copy', m: ChatMessageItem): void
  (e: 'save-resource', m: ChatMessageItem): void
  (e: 'save-homework', m: ChatMessageItem): void
  (e: 'apply-student-note', m: ChatMessageItem): void
  (e: 'export-md', m: ChatMessageItem): void
}>()

const { t } = useI18n()

const isStreamingDraft = computed(() => props.message.model_name === 'streaming')
const modelDisplayLabel = computed(() => {
  if (isStreamingDraft.value) return t('ux.aiThinking')
  return props.message.model_name || t('display.autoModel')
})
const renderedHtml = computed(() => renderSafeMarkdown(props.message.content))
</script>

<template>
  <div v-if="message.role === 'user'" class="w21-user-row">
    <div class="w21-user-bubble">{{ message.content }}</div>
  </div>
  <div v-else class="w21-ai-row">
    <div class="w21-ai-avatar">AI</div>
    <div class="w21-ai-card">
      <div class="w21-ai-meta-row">
        <span class="w21-ai-meta">{{ t('pages.ai_chat_ai_copilot') }} · {{ modelDisplayLabel }}</span>
        <el-button
          v-if="message.content"
          link
          size="small"
          class="w21-copy-top"
          @click="emit('copy', message)"
        >
          {{ t('aligned.copy') }}
        </el-button>
      </div>
      <div v-if="isStreamingDraft && !message.content" class="w21-ai-thinking">{{ t('ux.aiThinking') }}</div>
      <div v-else class="w21-ai-body tc-md" v-html="renderedHtml" />
      <div v-if="message.content && !sending" class="w21-ai-actions">
        <el-button size="small" plain @click="emit('copy', message)">
          {{ t('aligned.copy') }}
        </el-button>
        <el-button
          v-if="hasActiveClass && hasActiveConv"
          size="small"
          plain
          type="warning"
          :loading="savingNoteId === message.id"
          @click="emit('apply-student-note', message)"
        >
          {{ t('aligned.applyToStudentNote') }}
        </el-button>
        <el-button
          size="small"
          plain
          type="primary"
          :loading="savingResourceId === message.id"
          @click="emit('save-resource', message)"
        >
          {{ t('aligned.saveResourceTitle') }}
        </el-button>
        <el-button
          v-if="hasActiveClass && hasActiveConv"
          size="small"
          plain
          type="success"
          :loading="savingHomeworkId === message.id"
          @click="emit('save-homework', message)"
        >
          {{ t('pages.ai_chat_save_as_homework') }}
        </el-button>
        <el-button size="small" plain @click="emit('export-md', message)">
          {{ t('pages.ai_chat_export_md') }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.w21-user-row {
  display: flex;
  justify-content: flex-end;
}
.w21-user-bubble {
  max-width: 78%;
  padding: 9px 14px;
  border-radius: 8px;
  background: var(--tc-brand-primary);
  color: #ffffff;
  font-size: 13px;
  line-height: 1.55;
  white-space: pre-wrap;
}
.w21-ai-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}
.w21-ai-avatar {
  width: 30px;
  height: 30px;
  border-radius: 999px;
  background: var(--tc-brand-primary-container, #dde1ff);
  color: var(--tc-brand-on-primary-container, #001453);
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.w21-ai-card {
  flex: 1;
  min-width: 0;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  border-radius: 8px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.w21-ai-meta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.w21-ai-meta {
  font-size: 11px;
  font-weight: 600;
  color: var(--tc-brand-primary);
}
.w21-copy-top {
  font-size: 11px;
}
.w21-ai-thinking {
  font-size: 13px;
  color: var(--tc-text-secondary);
  font-style: italic;
}
.w21-ai-body {
  font-size: 13px;
  line-height: 1.65;
  color: var(--tc-text-primary);
  word-break: break-word;
}
.w21-ai-body :deep(.md-p) {
  margin: 0 0 8px;
}
.w21-ai-body :deep(.md-p:last-child) {
  margin-bottom: 0;
}
.w21-ai-body :deep(.md-h) {
  margin: 10px 0 6px;
  font-weight: 700;
  color: var(--tc-text-primary);
}
.w21-ai-body :deep(.md-h1) { font-size: 16px; }
.w21-ai-body :deep(.md-h2) { font-size: 15px; }
.w21-ai-body :deep(.md-h3),
.w21-ai-body :deep(.md-h4) { font-size: 13.5px; }
.w21-ai-body :deep(.md-list) {
  margin: 4px 0 8px;
  padding-left: 20px;
}
.w21-ai-body :deep(.md-list li) {
  margin: 2px 0;
}
.w21-ai-body :deep(.md-quote) {
  margin: 6px 0;
  padding: 6px 10px;
  border-left: 3px solid var(--tc-brand-primary);
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
  border-radius: 0 6px 6px 0;
}
.w21-ai-body :deep(.md-pre) {
  margin: 8px 0;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--tc-surface-subtle);
  border: 1px solid var(--tc-border-default);
  overflow-x: auto;
  font-family: var(--tc-font-mono, ui-monospace, monospace);
  font-size: 12px;
  line-height: 1.5;
}
.w21-ai-body :deep(.md-inline-code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--tc-surface-subtle);
  font-family: var(--tc-font-mono, ui-monospace, monospace);
  font-size: 12px;
}
.w21-ai-body :deep(.md-table-wrap) {
  overflow-x: auto;
  margin: 8px 0;
}
.w21-ai-body :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.w21-ai-body :deep(.md-table th),
.w21-ai-body :deep(.md-table td) {
  border: 1px solid var(--tc-border-default);
  padding: 5px 8px;
  text-align: left;
}
.w21-ai-body :deep(.md-table th) {
  background: var(--tc-surface-subtle);
  font-weight: 600;
}
.w21-ai-body :deep(.md-hr) {
  border: none;
  border-top: 1px solid var(--tc-border-default);
  margin: 10px 0;
}
.w21-ai-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 8px;
  margin-top: 4px;
  border-top: 1px solid var(--tc-border-default);
}
</style>
