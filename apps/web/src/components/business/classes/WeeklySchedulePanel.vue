<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from '@/i18n'
import { localizeSubject } from '@/utils/displayLabels'
import SubjectSelect from '@/components/forms/SubjectSelect.vue'

export interface ScheduleSlot {
  week_day: number
  period: number
  subject: string
  room?: string | null
  teacher_name?: string | null
}

const props = defineProps<{
  className: string
  schedules: ScheduleSlot[]
  saving: boolean
}>()

const emit = defineEmits<{
  (e: 'save', items: ScheduleSlot[]): void
  (e: 'go-attendance'): void
  (e: 'print'): void
}>()

const { t } = useI18n()

const showWeekend = ref(false)
const showEvening = ref(false)
const gridMap = ref<Record<string, ScheduleSlot>>({})

const periodTimes: Record<number, string> = {
  1: '08:00–08:45',
  2: '08:55–09:40',
  3: '10:00–10:45',
  4: '10:55–11:40',
  5: '14:00–14:45',
  6: '14:55–15:40',
  7: '16:00–16:45',
  8: '16:55–17:40',
  9: '18:30–19:15',
  10: '19:25–20:10',
  11: '20:20–21:05',
  12: '21:15–22:00'
}

const visibleDays = computed(() => (showWeekend.value ? [1, 2, 3, 4, 5, 6, 7] : [1, 2, 3, 4, 5]))
const visiblePeriods = computed(() =>
  showEvening.value ? [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] : [1, 2, 3, 4, 5, 6]
)

const todayWeekDay = computed(() => {
  const d = new Date().getDay()
  return d === 0 ? 7 : d
})

watch(
  () => props.schedules,
  (list) => {
    const next: Record<string, ScheduleSlot> = {}
    let hasWeekend = false
    let hasEvening = false
    for (const item of list) {
      next[`${item.week_day}-${item.period}`] = {
        week_day: item.week_day,
        period: item.period,
        subject: item.subject || '',
        room: item.room || '',
        teacher_name: item.teacher_name || ''
      }
      if (item.week_day >= 6) hasWeekend = true
      if (item.period >= 7) hasEvening = true
    }
    gridMap.value = next
    if (hasWeekend) showWeekend.value = true
    if (hasEvening) showEvening.value = true
  },
  { immediate: true }
)

function cellKey(day: number, period: number): string {
  return `${day}-${period}`
}

function getSubject(day: number, period: number): string {
  return gridMap.value[cellKey(day, period)]?.subject || ''
}

function setSubject(day: number, period: number, subject: string) {
  const key = cellKey(day, period)
  const prev = gridMap.value[key]
  gridMap.value = {
    ...gridMap.value,
    [key]: {
      week_day: day,
      period,
      subject,
      room: prev?.room || '',
      teacher_name: prev?.teacher_name || ''
    }
  }
}

const editDialogOpen = ref(false)
const editCell = reactive({
  week_day: 1,
  period: 1,
  subject: '',
  room: '',
  teacher_name: ''
})

function openCellEditor(day: number, period: number) {
  const cur = gridMap.value[cellKey(day, period)]
  editCell.week_day = day
  editCell.period = period
  editCell.subject = cur?.subject || ''
  editCell.room = cur?.room || ''
  editCell.teacher_name = cur?.teacher_name || ''
  editDialogOpen.value = true
}

function saveCellEditor() {
  const key = cellKey(editCell.week_day, editCell.period)
  gridMap.value = {
    ...gridMap.value,
    [key]: {
      week_day: editCell.week_day,
      period: editCell.period,
      subject: editCell.subject.trim(),
      room: editCell.room.trim() || null,
      teacher_name: editCell.teacher_name.trim() || null
    }
  }
  editDialogOpen.value = false
}

function cellMeta(day: number, period: number): string {
  const slot = gridMap.value[cellKey(day, period)]
  const room = (slot?.room || '').trim()
  const teacher = (slot?.teacher_name || '').trim()
  if (!room && !teacher) return ''
  return t('aligned.scheduleCellMeta', {
    room,
    sep: room && teacher ? ' · ' : '',
    teacher
  })
}

function dayLabel(d: number): string {
  const labels: Record<number, string> = {
    1: t('pages.schedule_seats_mon'),
    2: t('pages.schedule_seats_tue'),
    3: t('pages.schedule_seats_wed'),
    4: t('pages.schedule_seats_thu'),
    5: t('pages.schedule_seats_fri'),
    6: t('aligned.sat'),
    7: t('aligned.sun')
  }
  const base = labels[d] || ''
  return d === todayWeekDay.value ? `${base} ${t('pages.schedule_seats_today')}` : base
}

function onSaveSchedule() {
  const items: ScheduleSlot[] = []
  for (const slot of Object.values(gridMap.value)) {
    const sub = (slot.subject || '').trim()
    if (sub) {
      items.push({
        week_day: slot.week_day,
        period: slot.period,
        subject: sub,
        room: slot.room?.trim() || null,
        teacher_name: slot.teacher_name?.trim() || null
      })
    }
  }
  emit('save', items)
}
</script>

<template>
  <div>
    <div class="sched-toolbar no-print">
      <div class="sched-toggles">
        <el-switch v-model="showWeekend" :active-text="t('aligned.showWeekend')" size="small" />
        <el-switch v-model="showEvening" :active-text="t('aligned.showEveningPeriods')" size="small" />
      </div>
      <div class="sched-actions">
        <el-button size="small" @click="emit('go-attendance')">{{ t('pages.schedule_seats_roll_call') }}</el-button>
        <el-button size="small" @click="emit('print')">{{ t('aligned.printTimetable') }}</el-button>
        <el-button type="primary" size="small" :loading="saving" :disabled="saving" @click="onSaveSchedule">
          {{ t('pages.schedule_seats_save_schedule') }}
        </el-button>
      </div>
    </div>

    <div class="schedule-card print-target">
      <div class="print-only-title">{{ t('aligned.printHeaderSchedule', { className }) }}</div>
      <table class="schedule-table">
        <thead>
          <tr>
            <th class="period-col">{{ t('pages.schedule_seats_period_time') }}</th>
            <th v-for="d in visibleDays" :key="d" :class="{ 'is-today-th': d === todayWeekDay }">
              {{ dayLabel(d) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <template v-for="p in visiblePeriods" :key="p">
            <tr v-if="p === 5" class="lunch-row">
              <td :colspan="visibleDays.length + 1">{{ t('pages.schedule_seats_lunch_break_11_45') }}</td>
            </tr>
            <tr>
              <td class="period-cell">
                <div class="period-name">{{ t('pages.schedule_seats_period', { p0: p }) }}</div>
                <div class="period-time tc-num">{{ periodTimes[p] }}</div>
              </td>
              <td
                v-for="d in visibleDays"
                :key="d"
                :class="{
                  'has-subject': !!getSubject(d, p),
                  'is-today-cell': d === todayWeekDay
                }"
              >
                <div class="cell-edit-wrap no-print">
                  <SubjectSelect
                    :model-value="getSubject(d, p)"
                    size="small"
                    :placeholder="t('pages.schedule_seats_subject')"
                    width="100%"
                    @update:model-value="(val: string) => setSubject(d, p, val)"
                  />
                  <button
                    type="button"
                    class="cell-meta-btn"
                    :title="t('aligned.editScheduleCell')"
                    @click="openCellEditor(d, p)"
                  >
                    {{ cellMeta(d, p) || '+ ' + t('aligned.roomPlaceholder').split('（')[0].split(' (')[0] }}
                  </button>
                </div>
                <div class="print-only-cell">
                  <div class="print-subj">{{ localizeSubject(getSubject(d, p)) || '—' }}</div>
                  <div v-if="cellMeta(d, p)" class="print-meta">{{ cellMeta(d, p) }}</div>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <el-dialog v-model="editDialogOpen" :title="t('aligned.editScheduleCell')" width="400px">
      <el-form label-position="top">
        <el-form-item :label="t('pages.schedule_seats_subject')">
          <SubjectSelect v-model="editCell.subject" width="100%" />
        </el-form-item>
        <el-form-item :label="t('aligned.roomPlaceholder')">
          <el-input v-model="editCell.room" :placeholder="t('aligned.roomPlaceholder')" />
        </el-form-item>
        <el-form-item :label="t('aligned.teacherPlaceholder')">
          <el-input v-model="editCell.teacher_name" :placeholder="t('aligned.teacherPlaceholder')" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogOpen = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" @click="saveCellEditor">{{ t('common.save') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.sched-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.sched-toggles,
.sched-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.schedule-card {
  overflow-x: auto;
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  background: var(--tc-surface-card);
}
.print-only-title,
.print-only-cell {
  display: none;
}
.schedule-table {
  width: 100%;
  border-collapse: collapse;
}
.schedule-table thead {
  background: var(--tc-surface-subtle);
}
.schedule-table th {
  border-bottom: 1px solid var(--tc-border-default);
  padding: 10px 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-secondary);
  text-align: left;
}
.schedule-table th.is-today-th {
  color: var(--tc-brand-primary);
}
.schedule-table td {
  border-bottom: 1px solid var(--tc-border-default);
  border-right: 1px solid var(--tc-border-default);
  padding: 7px 8px;
  vertical-align: top;
}
.schedule-table td:last-child {
  border-right: none;
}
.period-col {
  width: 122px;
}
.period-cell {
  background: var(--tc-surface-subtle);
}
.period-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.period-time {
  font-size: 11px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.cell-edit-wrap {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cell-meta-btn {
  border: none;
  background: transparent;
  padding: 1px 2px;
  text-align: left;
  font-size: 11px;
  color: var(--tc-text-muted);
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cell-meta-btn:hover {
  color: var(--tc-brand-primary);
}
.has-subject {
  background: rgba(22, 93, 255, 0.05);
}
.is-today-cell {
  background: rgba(22, 93, 255, 0.08);
}
.lunch-row td {
  background: var(--tc-surface-subtle);
  text-align: center;
  font-size: 12px;
  color: var(--tc-text-secondary);
  padding: 6px;
}
@media print {
  .no-print {
    display: none !important;
  }
  .print-only-title {
    display: block !important;
    text-align: center;
    font-size: 18px;
    font-weight: 700;
    margin-bottom: 12px;
  }
  .print-only-cell {
    display: block !important;
  }
  .print-subj {
    font-weight: 600;
    font-size: 12px;
  }
  .print-meta {
    font-size: 10px;
    color: #555;
  }
  .schedule-card {
    border: none;
    overflow: visible;
  }
  .schedule-table th,
  .schedule-table td {
    border: 1px solid #333;
  }
}
</style>
