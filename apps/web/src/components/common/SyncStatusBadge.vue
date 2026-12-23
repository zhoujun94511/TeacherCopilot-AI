<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/i18n'

export type SyncState = 'synced' | 'offline' | 'pending' | 'syncing' | 'failed' | 'conflict'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    state: SyncState
    count?: number
  }>(),
  { count: 0 }
)

const emit = defineEmits<{
  (e: 'action'): void
}>()

const meta = computed(() => {
  switch (props.state) {
    case 'synced':
      return { label: t('pages.sync_status_badg_synced'), tone: 'success' }
    case 'offline':
      return { label: t('pages.sync_status_badg_offline_saved_locally'), tone: 'warning' }
    case 'pending':
      return { label: t('pages.sync_status_badg_pending', { p0: props.count }), tone: 'warning' }
    case 'syncing':
      return { label: t('pages.sync_status_badg_syncing', { p0: props.count }), tone: 'info' }
    case 'failed':
      return { label: t('pages.sync_status_badg_sync_failed', { p0: props.count }), tone: 'danger' }
    case 'conflict':
      return { label: t('pages.sync_status_badg_conflicts', { p0: props.count }), tone: 'danger' }
  }
})
</script>

<template>
  <button
    type="button"
    class="sync-badge"
    :class="`tone-${meta.tone}`"
    :aria-label="meta.label"
    @click="emit('action')"
  >
    <span class="dot" aria-hidden="true" />
    <span>{{ meta.label }}</span>
  </button>
</template>

<style scoped>
.sync-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border-radius: 9999px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.tone-success .dot { background: var(--tc-semantic-success); }
.tone-warning .dot { background: var(--tc-semantic-warning); }
.tone-info .dot { background: var(--tc-semantic-info); }
.tone-danger .dot { background: var(--tc-semantic-danger); }
</style>
