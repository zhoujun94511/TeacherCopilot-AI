<script setup lang="ts">
import { ref } from 'vue'
import { coreBusinessApi, type AttendanceRecordEventItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'

const props = defineProps<{
  recordId: string
}>()

const { t } = useI18n()
const loading = ref(false)
const events = ref<AttendanceRecordEventItem[]>([])

function statusText(st?: string | null): string {
  if (!st) return '—'
  const map: Record<string, string> = {
    present: t('pages.student_profile_present'),
    absent: t('pages.student_profile_absent'),
    late: t('pages.student_profile_late'),
    leave: t('pages.student_profile_leave'),
    early_leave: t('pages.student_profile_early')
  }
  return map[st] || st
}

async function loadEvents() {
  if (!props.recordId || loading.value) return
  loading.value = true
  try {
    events.value = await coreBusinessApi.listAttendanceRecordEvents(props.recordId)
  } catch {
    events.value = []
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <el-popover placement="left" :width="320" trigger="click" @show="loadEvents">
    <template #reference>
      <el-button link size="small" type="primary">{{ t('aligned.recordHistory') }}</el-button>
    </template>
    <div v-if="loading" class="evt-state">{{ t('aligned.loadingEvents') }}</div>
    <div v-else-if="events.length === 0" class="evt-state">{{ t('aligned.noRecordEvents') }}</div>
    <ul v-else class="evt-list">
      <li v-for="ev in events" :key="ev.id" class="evt-item">
        <div class="evt-top">
          <span class="evt-change">
            <template v-if="ev.previous_status || ev.old_status || ev.from_status">
              {{ statusText(ev.previous_status || ev.old_status || ev.from_status) }} → {{ statusText(ev.new_status || ev.to_status || ev.status) }}
            </template>
            <template v-else>
              {{ statusText(ev.new_status || ev.to_status || ev.status) }}
            </template>
          </span>
          <span class="evt-time tc-num">{{ (ev.created_at || '').replace('T', ' ').slice(0, 16) }}</span>
        </div>
        <div v-if="ev.actor_name || ev.operator_name || ev.remark || ev.reason" class="evt-meta">
          <span v-if="ev.actor_name || ev.operator_name">{{ ev.actor_name || ev.operator_name }}</span>
          <span v-if="ev.remark || ev.reason"> · {{ ev.remark || ev.reason }}</span>
        </div>
      </li>
    </ul>
  </el-popover>
</template>

<style scoped>
.evt-state {
  font-size: 12px;
  color: var(--tc-text-secondary);
  padding: 8px 4px;
}
.evt-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 240px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.evt-item {
  border-bottom: 1px solid var(--tc-border-default);
  padding-bottom: 6px;
}
.evt-item:last-child {
  border-bottom: none;
  padding-bottom: 0;
}
.evt-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}
.evt-change {
  font-weight: 600;
  color: var(--tc-text-primary);
}
.evt-time {
  font-size: 11px;
  color: var(--tc-text-muted);
}
.evt-meta {
  margin-top: 2px;
  font-size: 11px;
  color: var(--tc-text-secondary);
}
</style>
