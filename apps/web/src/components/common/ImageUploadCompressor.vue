<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { Close, Picture, UploadFilled } from '@element-plus/icons-vue'
import { useI18n } from '@/i18n'
import {
  compressImageUnder2MB,
  formatBytes,
  ImageCompressionError,
  TARGET_MODEL_IMAGE_BYTES,
  type CompressedImageItem
} from '@/utils/imageCompressor'

const props = withDefaults(
  defineProps<{
    mode?: 'single' | 'batch'
    compact?: boolean
    hideTrigger?: boolean
    maxFiles?: number
    maxBytes?: number
    disabled?: boolean
    loading?: boolean
    buttonLabel?: string
    hint?: string
  }>(),
  {
    mode: 'single',
    compact: false,
    hideTrigger: false,
    maxFiles: 60,
    maxBytes: TARGET_MODEL_IMAGE_BYTES,
    disabled: false,
    loading: false,
    buttonLabel: '',
    hint: ''
  }
)

const emit = defineEmits<{
  select: [items: CompressedImageItem[]]
  clear: []
  error: [message: string]
}>()

const { t } = useI18n()

const inputRef = ref<HTMLInputElement | null>(null)
const items = ref<CompressedImageItem[]>([])
const compressing = ref(false)
const progress = ref({ done: 0, total: 0 })
const dragging = ref(false)
let runSeq = 0
let isUnmounted = false

const isBusy = computed(() => compressing.value || props.loading)
const isInteractiveDisabled = computed(() => props.disabled || isBusy.value)

const resolvedButtonLabel = computed(() => {
  if (compressing.value) {
    return props.mode === 'batch' && progress.value.total > 1
      ? t('imageCompressor.compressingBatch', {
          done: progress.value.done,
          total: progress.value.total
        })
      : t('imageCompressor.compressing')
  }
  if (props.buttonLabel) return props.buttonLabel
  return props.mode === 'batch' ? t('imageCompressor.uploadBatch') : t('imageCompressor.uploadImage')
})

const resolvedHint = computed(() => {
  if (props.hint) return props.hint
  return props.compact ? t('imageCompressor.compactHint') : t('imageCompressor.dropHint')
})

const batchSummaryText = computed(() => {
  if (items.value.length === 0) return ''
  const orig = items.value.reduce((acc, it) => acc + it.originalBytes, 0)
  const comp = items.value.reduce((acc, it) => acc + it.compressedBytes, 0)
  return t('imageCompressor.batchSummary', {
    count: items.value.length,
    orig: formatBytes(orig),
    compressed: formatBytes(comp)
  })
})

function revokeItems(list: CompressedImageItem[]) {
  for (const item of list) {
    if (item.previewUrl) {
      URL.revokeObjectURL(item.previewUrl)
    }
  }
}

function clear(emitEvent = true) {
  runSeq += 1
  compressing.value = false
  progress.value = { done: 0, total: 0 }
  revokeItems(items.value)
  items.value = []
  if (inputRef.value) inputRef.value.value = ''
  if (emitEvent) emit('clear')
}

function removeItem(idx: number) {
  if (isInteractiveDisabled.value) return
  const target = items.value[idx]
  if (!target) return
  if (target.previewUrl) URL.revokeObjectURL(target.previewUrl)
  const next = items.value.filter((_, i) => i !== idx)
  items.value = next
  if (next.length === 0) {
    if (inputRef.value) inputRef.value.value = ''
    emit('clear')
  } else {
    emit('select', [...next])
  }
}

function triggerPick() {
  if (isInteractiveDisabled.value) return
  inputRef.value?.click()
}

async function processFileList(rawFiles: File[]) {
  if (rawFiles.length === 0 || isInteractiveDisabled.value) return

  let selected = rawFiles
  if (props.mode === 'single') {
    selected = rawFiles.slice(0, 1)
  } else if (rawFiles.length > props.maxFiles) {
    emit('error', t('imageCompressor.maxFilesExceeded', { max: props.maxFiles }))
    selected = rawFiles.slice(0, props.maxFiles)
  }

  const seq = ++runSeq
  compressing.value = true
  progress.value = { done: 0, total: selected.length }

  const results: CompressedImageItem[] = []
  let unsupportedCount = 0
  let failedCount = 0

  try {
    for (const file of selected) {
      if (seq !== runSeq || isUnmounted) {
        revokeItems(results)
        return
      }
      try {
        const compressed = await compressImageUnder2MB(file, { maxBytes: props.maxBytes })
        if (seq !== runSeq || isUnmounted) {
          if (compressed.previewUrl) URL.revokeObjectURL(compressed.previewUrl)
          revokeItems(results)
          return
        }
        results.push(compressed)
      } catch (err: unknown) {
        if (seq !== runSeq || isUnmounted) {
          revokeItems(results)
          return
        }
        if (err instanceof ImageCompressionError && err.code === 'UNSUPPORTED_TYPE') {
          unsupportedCount += 1
        } else {
          failedCount += 1
        }
      } finally {
        if (seq === runSeq && !isUnmounted) {
          progress.value = { done: progress.value.done + 1, total: selected.length }
        }
      }
    }

    if (seq !== runSeq || isUnmounted) {
      revokeItems(results)
      return
    }

    if (unsupportedCount > 0) {
      emit('error', t('imageCompressor.unsupportedType'))
    }
    if (failedCount > 0) {
      emit(
        'error',
        results.length > 0
          ? t('imageCompressor.partialCompressFailed', { count: failedCount })
          : t('imageCompressor.compressFailed')
      )
    }

    if (results.length > 0) {
      revokeItems(items.value)
      items.value = results
      emit('select', results)
    }
  } finally {
    if (seq === runSeq) {
      compressing.value = false
      if (inputRef.value) inputRef.value.value = ''
    }
  }
}

function onInputChange(ev: Event) {
  const input = ev.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  void processFileList(files)
}

function onDragOver(ev: DragEvent) {
  if (isInteractiveDisabled.value) return
  ev.preventDefault()
  dragging.value = true
}

function onDragLeave() {
  dragging.value = false
}

function onDrop(ev: DragEvent) {
  dragging.value = false
  if (isInteractiveDisabled.value) return
  ev.preventDefault()
  const files = Array.from(ev.dataTransfer?.files ?? [])
  void processFileList(files)
}

onBeforeUnmount(() => {
  isUnmounted = true
  runSeq += 1
  revokeItems(items.value)
  items.value = []
})

defineExpose({ triggerPick, clear })
</script>

<template>
  <div class="tc-img-comp" :class="{ 'is-compact': compact, 'is-disabled': disabled }">
    <input
      ref="inputRef"
      type="file"
      accept="image/jpeg,image/png,image/webp"
      :multiple="mode === 'batch'"
      class="tc-img-hidden-input"
      @change="onInputChange"
    />

    <!-- Compact inline mode (Chat composer / Batch header trigger) -->
    <template v-if="compact">
      <div v-if="!hideTrigger || items.length > 0" class="tc-img-compact-bar">
        <el-button
          v-if="!hideTrigger"
          :loading="isBusy"
          :disabled="disabled"
          :title="resolvedHint"
          @click="triggerPick"
        >
          <el-icon v-if="!isBusy"><Picture /></el-icon>
          <span>{{ resolvedButtonLabel }}</span>
        </el-button>

        <div v-if="mode === 'single' && items.length === 1" class="tc-img-pill">
          <img :src="items[0].previewUrl" :alt="items[0].file.name" class="tc-img-pill-thumb" />
          <div class="tc-img-pill-meta">
            <span class="tc-img-pill-name" :title="items[0].file.name">{{ items[0].file.name }}</span>
            <span class="tc-img-pill-stats tc-num">
              <template v-if="items[0].wasCompressed">
                {{ formatBytes(items[0].originalBytes) }} → {{ formatBytes(items[0].compressedBytes) }}
              </template>
              <template v-else>
                {{ formatBytes(items[0].compressedBytes) }} · {{ t('imageCompressor.originalKept') }}
              </template>
              · {{ items[0].width }}×{{ items[0].height }}
            </span>
          </div>
          <el-tag size="small" type="success" effect="light">{{ t('imageCompressor.under2MB') }}</el-tag>
          <button
            type="button"
            class="tc-img-remove-btn"
            :disabled="isInteractiveDisabled"
            :aria-label="t('imageCompressor.removeItem')"
            @click="clear(true)"
          >
            <el-icon><Close /></el-icon>
          </button>
        </div>

        <div v-else-if="mode === 'batch' && items.length > 0" class="tc-img-pill">
          <span class="tc-img-pill-stats tc-num">{{ batchSummaryText }}</span>
          <el-tag size="small" type="success" effect="light">{{ t('imageCompressor.under2MB') }}</el-tag>
          <button
            type="button"
            class="tc-img-remove-btn"
            :disabled="isInteractiveDisabled"
            :aria-label="t('imageCompressor.clearAll')"
            @click="clear(true)"
          >
            <el-icon><Close /></el-icon>
          </button>
        </div>
      </div>
    </template>

    <!-- Rich drop-zone card mode (Grading Studio single / batch card) -->
    <template v-else>
      <div
        role="button"
        tabindex="0"
        class="tc-img-dropzone"
        :class="{ 'is-dragging': dragging, 'has-items': items.length > 0 }"
        :aria-label="resolvedButtonLabel"
        :aria-busy="isBusy"
        @click="triggerPick"
        @keydown.enter.prevent="triggerPick"
        @keydown.space.prevent="triggerPick"
        @dragover="onDragOver"
        @dragleave="onDragLeave"
        @drop="onDrop"
      >
        <template v-if="mode === 'single' && items.length === 1">
          <div class="tc-img-card-preview">
            <img :src="items[0].previewUrl" :alt="items[0].file.name" class="tc-img-card-thumb" />
            <div class="tc-img-card-overlay">
              <div class="tc-img-card-info">
                <span class="tc-img-card-name" :title="items[0].file.name">{{ items[0].file.name }}</span>
                <span class="tc-img-card-stats tc-num">
                  <template v-if="items[0].wasCompressed">
                    {{ formatBytes(items[0].originalBytes) }} → {{ formatBytes(items[0].compressedBytes) }}
                  </template>
                  <template v-else>
                    {{ formatBytes(items[0].compressedBytes) }}
                  </template>
                  · {{ items[0].width }}×{{ items[0].height }}
                </span>
              </div>
              <div class="tc-img-card-actions" @click.stop>
                <el-tag size="small" type="success" effect="light">{{ t('imageCompressor.under2MB') }}</el-tag>
                <el-button
                  size="small"
                  link
                  type="danger"
                  :disabled="isInteractiveDisabled"
                  @click="clear(true)"
                >
                  {{ t('imageCompressor.clearAll') }}
                </el-button>
              </div>
            </div>
          </div>
        </template>

        <div v-else class="tc-img-placeholder">
          <el-icon :size="26"><UploadFilled /></el-icon>
          <span class="tc-img-placeholder-title">{{ resolvedButtonLabel }}</span>
          <span class="tc-img-placeholder-hint">{{ resolvedHint }}</span>
        </div>
      </div>

      <div v-if="mode === 'batch' && items.length > 0" class="tc-img-batch-list">
        <div class="tc-img-batch-head">
          <span class="tc-img-pill-stats tc-num">{{ batchSummaryText }}</span>
          <div class="tc-img-card-actions">
            <el-tag size="small" type="success" effect="light">{{ t('imageCompressor.under2MB') }}</el-tag>
            <el-button size="small" link type="danger" :disabled="isInteractiveDisabled" @click="clear(true)">
              {{ t('imageCompressor.clearAll') }}
            </el-button>
          </div>
        </div>
        <div class="tc-img-batch-items">
          <div v-for="(item, idx) in items" :key="`${item.file.name}-${idx}`" class="tc-img-pill">
            <img :src="item.previewUrl" :alt="item.file.name" class="tc-img-pill-thumb" />
            <div class="tc-img-pill-meta">
              <span class="tc-img-pill-name" :title="item.file.name">{{ item.file.name }}</span>
              <span class="tc-img-pill-stats tc-num">
                {{ formatBytes(item.originalBytes) }} → {{ formatBytes(item.compressedBytes) }}
                · {{ item.width }}×{{ item.height }}
              </span>
            </div>
            <button
              type="button"
              class="tc-img-remove-btn"
              :disabled="isInteractiveDisabled"
              :aria-label="t('imageCompressor.removeItem')"
              @click="removeItem(idx)"
            >
              <el-icon><Close /></el-icon>
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.tc-img-hidden-input {
  display: none;
}
.tc-img-comp {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.tc-img-compact-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.tc-img-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 10px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle);
  max-width: 100%;
}
.tc-img-pill-thumb {
  width: 34px;
  height: 34px;
  border-radius: var(--tc-radius-sm);
  object-fit: cover;
  flex-shrink: 0;
}
.tc-img-pill-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 1px;
}
.tc-img-pill-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-primary);
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tc-img-pill-stats {
  font-size: 11px;
  color: var(--tc-text-secondary);
  white-space: nowrap;
}
.tc-img-remove-btn {
  border: none;
  background: transparent;
  color: var(--tc-text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px;
  border-radius: var(--tc-radius-sm);
}
.tc-img-remove-btn:hover:not(:disabled) {
  color: var(--tc-semantic-danger);
  background: var(--tc-danger-soft);
}
.tc-img-remove-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.tc-img-dropzone {
  border: 1.5px dashed var(--tc-border-default);
  border-radius: var(--tc-radius-md);
  background: var(--tc-surface-bg);
  min-height: 124px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  overflow: hidden;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.tc-img-dropzone:hover,
.tc-img-dropzone.is-dragging {
  border-color: var(--tc-brand-primary);
  background: var(--tc-brand-soft);
}
.tc-img-comp.is-disabled .tc-img-dropzone {
  opacity: 0.6;
  cursor: not-allowed;
}
.tc-img-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 14px;
  text-align: center;
  color: var(--tc-text-secondary);
}
.tc-img-placeholder-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.tc-img-placeholder-hint {
  font-size: 11px;
  color: var(--tc-text-muted);
  max-width: 240px;
}
.tc-img-card-preview {
  width: 100%;
  display: flex;
  flex-direction: column;
}
.tc-img-card-thumb {
  width: 100%;
  height: 110px;
  object-fit: cover;
  display: block;
}
.tc-img-card-overlay {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  background: var(--tc-surface-card);
  border-top: 1px solid var(--tc-border-default);
}
.tc-img-card-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}
.tc-img-card-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tc-img-card-stats {
  font-size: 11px;
  color: var(--tc-text-secondary);
}
.tc-img-card-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.tc-img-batch-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.tc-img-batch-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.tc-img-batch-items {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
