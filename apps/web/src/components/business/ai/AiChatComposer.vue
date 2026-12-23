<script setup lang="ts">
import { ref } from 'vue'
import { Picture } from '@element-plus/icons-vue'
import ImageUploadCompressor from '@/components/common/ImageUploadCompressor.vue'
import VoiceInputButton from '@/components/common/VoiceInputButton.vue'
import { useI18n } from '@/i18n'
import type { CompressedImageItem } from '@/utils/imageCompressor'

const props = defineProps<{
  modelValue: string
  sending: boolean
  uploadingImage: boolean
  hasAttachedImage: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'select-image', items: CompressedImageItem[]): void
  (e: 'clear-image'): void
  (e: 'image-error', message: string): void
  (e: 'voice-transcript', text: string): void
  (e: 'send'): void
  (e: 'stop'): void
}>()

const { t } = useI18n()
const compressorRef = ref<InstanceType<typeof ImageUploadCompressor> | null>(null)

function onComposerKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault()
    emit('send')
  }
}

function clearCompressor(emitEvent = false) {
  compressorRef.value?.clear(emitEvent)
}

defineExpose({ clearCompressor })
</script>

<template>
  <div class="w21-composer-wrap">
    <div class="w21-composer-chips">
      <button
        type="button"
        class="w21-chip"
        @click="emit('update:modelValue', t('pages.ai_chat_summarize_recent_attendance_homework'))"
      >
        {{ t('pages.ai_chat_attendance_homework') }}
      </button>
      <button
        type="button"
        class="w21-chip"
        @click="emit('update:modelValue', t('pages.ai_chat_generate_3_tiered_practice'))"
      >
        {{ t('pages.ai_chat_3_practice_questions') }}
      </button>
    </div>

    <div class="w21-composer-box">
      <ImageUploadCompressor
        ref="compressorRef"
        mode="single"
        compact
        hide-trigger
        :disabled="props.sending"
        :loading="props.uploadingImage"
        :button-label="t('pages.ai_chat_image_2')"
        :hint="t('pages.ai_chat_upload_image')"
        @select="emit('select-image', $event)"
        @clear="emit('clear-image')"
        @error="emit('image-error', $event)"
      />

      <el-input
        :model-value="props.modelValue"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 5 }"
        :placeholder="t('pages.ai_chat_ask_ai_copilot_via')"
        class="w21-composer-input"
        @update:model-value="emit('update:modelValue', $event)"
        @keydown="onComposerKeydown"
      />

      <div class="w21-composer-toolbar">
        <div class="w21-composer-tools">
          <el-button
            size="small"
            plain
            :loading="props.uploadingImage"
            :disabled="props.sending"
            :title="t('pages.ai_chat_upload_image')"
            @click="compressorRef?.triggerPick()"
          >
            <el-icon v-if="!props.uploadingImage"><Picture /></el-icon>
            <span>{{ t('pages.ai_chat_image_2') }}</span>
          </el-button>
          <VoiceInputButton
            size="small"
            :disabled="props.sending"
            @transcript="emit('voice-transcript', $event)"
          />
        </div>

        <div class="w21-composer-submit">
          <span class="w21-shortcut-hint">{{ t('aligned.ctrlEnterHint') }}</span>
          <el-button v-if="props.sending" size="small" type="warning" plain @click="emit('stop')">
            {{ t('pages.ai_chat_stop') }}
          </el-button>
          <el-button
            v-else
            size="small"
            type="primary"
            :disabled="props.uploadingImage || (!props.modelValue.trim() && !props.hasAttachedImage)"
            @click="emit('send')"
          >
            {{ t('pages.ai_chat_send') }}
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.w21-composer-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.w21-composer-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.w21-chip {
  border: 1px solid var(--tc-border-default);
  border-radius: 999px;
  padding: 4px 11px;
  font-size: 12px;
  background: var(--tc-surface-bg);
  color: var(--tc-text-secondary);
  cursor: pointer;
  transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease;
}
.w21-chip:hover {
  border-color: var(--tc-brand-primary);
  background: var(--tc-brand-soft);
  color: var(--tc-brand-primary);
}
.w21-composer-box {
  border: 1px solid var(--tc-border-default);
  border-radius: 12px;
  padding: 10px 12px 8px;
  background: var(--tc-surface-card);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.w21-composer-box:focus-within {
  border-color: var(--tc-brand-primary);
  box-shadow: 0 0 0 3px var(--tc-brand-soft);
}
.w21-composer-input :deep(.el-textarea__inner) {
  border: none !important;
  box-shadow: none !important;
  background: transparent;
  padding: 2px 2px 4px;
  resize: none;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--tc-text-primary);
}
.w21-composer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--tc-border-subtle, var(--tc-border-default));
}
.w21-composer-tools {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.w21-composer-submit {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}
.w21-shortcut-hint {
  font-size: 11px;
  color: var(--tc-text-muted);
  white-space: nowrap;
}
@media (max-width: 640px) {
  .w21-shortcut-hint {
    display: none;
  }
}
</style>
