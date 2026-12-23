<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useFeedbackStore } from '@/stores/feedback'

export interface SeatSlot {
  row: number
  col: number
  student_id: string | null
  student_name: string | null
}

const props = defineProps<{
  classId?: string
  className: string
  students: StudentItem[]
  seats: SeatSlot[]
  seatColumns: number
  saving: boolean
}>()

const emit = defineEmits<{
  (e: 'update:seats', v: SeatSlot[]): void
  (e: 'update:seatColumns', v: number): void
  (e: 'save'): void
  (e: 'print'): void
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

const selectedIndex = ref<number | null>(null)
const lastSwapSnapshot = ref<SeatSlot[] | null>(null)
let lastEmittedSeats: SeatSlot[] | null = null

function emitSeats(next: SeatSlot[]) {
  lastEmittedSeats = next
  emit('update:seats', next)
}

watch(
  () => props.classId,
  () => {
    selectedIndex.value = null
    lastSwapSnapshot.value = null
    lastEmittedSeats = null
  }
)

watch(
  () => props.seats,
  (nextSeats) => {
    if (nextSeats !== lastEmittedSeats) {
      selectedIndex.value = null
      lastSwapSnapshot.value = null
      return
    }
    if (selectedIndex.value !== null && (selectedIndex.value < 0 || selectedIndex.value >= nextSeats.length)) {
      selectedIndex.value = null
    }
  }
)

const seatedStudentIds = computed(() => new Set(props.seats.map((s) => s.student_id).filter(Boolean)))
const unseatedStudents = computed(() => props.students.filter((s) => !seatedStudentIds.value.has(s.id)))
const selectedSeat = computed(() => (selectedIndex.value !== null ? props.seats[selectedIndex.value] ?? null : null))

function reindexSeats(list: SeatSlot[], cols = props.seatColumns): SeatSlot[] {
  return list.map((s, idx) => ({
    ...s,
    row: Math.floor(idx / cols),
    col: idx % cols
  }))
}

function autoArrangeSeats() {
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  const arranged: SeatSlot[] = props.students.map((s, idx) => ({
    row: Math.floor(idx / props.seatColumns),
    col: idx % props.seatColumns,
    student_id: s.id,
    student_name: s.name
  }))
  emitSeats(arranged)
  selectedIndex.value = null
}

function onSeatClick(idx: number) {
  if (idx < 0 || idx >= props.seats.length) return
  if (selectedIndex.value === null) {
    selectedIndex.value = idx
    return
  }
  if (selectedIndex.value === idx) {
    selectedIndex.value = null
    return
  }
  const next = props.seats.map((s) => ({ ...s }))
  const a = next[selectedIndex.value]
  const b = next[idx]
  if (!a || !b) {
    selectedIndex.value = null
    return
  }
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  next[selectedIndex.value] = { ...a, student_id: b.student_id, student_name: b.student_name }
  next[idx] = { ...b, student_id: a.student_id, student_name: a.student_name }
  emitSeats(next)
  selectedIndex.value = null
}

function undoLastSwap() {
  if (!lastSwapSnapshot.value) return
  emitSeats(lastSwapSnapshot.value)
  lastSwapSnapshot.value = null
  selectedIndex.value = null
  feedback.info(t('pages.schedule_seats_last_swap_undone'))
}

function onSeatColumnsChange(cols: number | undefined) {
  if (!cols || cols < 1) return
  emit('update:seatColumns', cols)
  emitSeats(reindexSeats(props.seats, cols))
}

function addEmptySeat() {
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  const next = [...props.seats.map((s) => ({ ...s }))]
  const insertAt =
    selectedIndex.value !== null && selectedIndex.value >= 0 && selectedIndex.value < next.length
      ? selectedIndex.value + 1
      : next.length
  next.splice(insertAt, 0, { row: 0, col: 0, student_id: null, student_name: null })
  emitSeats(reindexSeats(next))
  selectedIndex.value = insertAt
}

function removeSelectedEmptySeat() {
  if (selectedIndex.value === null) return
  const target = props.seats[selectedIndex.value]
  if (!target || target.student_id) return
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  const next = props.seats.filter((_s, idx) => idx !== selectedIndex.value)
  emitSeats(reindexSeats(next))
  selectedIndex.value = null
}

function clearSelectedSeat() {
  if (selectedIndex.value === null) return
  const target = props.seats[selectedIndex.value]
  if (!target || !target.student_id) return
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  const next = props.seats.map((s, idx) =>
    idx === selectedIndex.value ? { ...s, student_id: null, student_name: null } : { ...s }
  )
  emitSeats(next)
  feedback.info(t('aligned.seatCleared'))
}

function assignStudent(stu: StudentItem) {
  lastSwapSnapshot.value = props.seats.map((s) => ({ ...s }))
  const next = props.seats.map((s) => ({ ...s }))
  if (selectedIndex.value !== null && next[selectedIndex.value] && !next[selectedIndex.value].student_id) {
    next[selectedIndex.value] = { ...next[selectedIndex.value], student_id: stu.id, student_name: stu.name }
    selectedIndex.value = null
    emitSeats(next)
    return
  }
  const firstEmpty = next.findIndex((s) => !s.student_id)
  if (firstEmpty !== -1) {
    next[firstEmpty] = { ...next[firstEmpty], student_id: stu.id, student_name: stu.name }
    emitSeats(next)
    return
  }
  next.push({ row: 0, col: 0, student_id: stu.id, student_name: stu.name })
  emitSeats(reindexSeats(next))
}

function seatCoord(seat: SeatSlot | undefined, idx: number): string {
  const cols = Math.max(1, props.seatColumns || 1)
  const r = seat && Number.isFinite(seat.row) ? seat.row + 1 : Math.floor(idx / cols) + 1
  const c = seat && Number.isFinite(seat.col) ? seat.col + 1 : (idx % cols) + 1
  return `${r}-${c}`
}
</script>

<template>
  <div>
    <div class="seat-toolbar no-print">
      <div class="bar-left">
        <span class="bar-label">{{ t('pages.schedule_seats_columns') }}</span>
        <el-input-number
          :model-value="seatColumns"
          :min="3"
          :max="10"
          size="small"
          @change="onSeatColumnsChange"
        />
        <el-button size="small" @click="addEmptySeat">+ {{ t('aligned.addEmptySeat') }}</el-button>
        <el-button
          v-if="selectedSeat && !selectedSeat.student_id"
          size="small"
          type="danger"
          plain
          @click="removeSelectedEmptySeat"
        >
          {{ t('aligned.removeSelectedEmptySeat') }}
        </el-button>
        <el-button
          v-if="selectedSeat && selectedSeat.student_id"
          size="small"
          type="warning"
          plain
          @click="clearSelectedSeat"
        >
          {{ t('aligned.clearSeatStudent') }}
        </el-button>
      </div>
      <div class="bar-right">
        <el-button size="small" :disabled="!lastSwapSnapshot" @click="undoLastSwap">
          {{ t('pages.schedule_seats_undo_swap') }}
        </el-button>
        <el-button size="small" @click="autoArrangeSeats">{{ t('pages.schedule_seats_auto_arrange') }}</el-button>
        <el-button size="small" @click="emit('print')">{{ t('aligned.printSeating') }}</el-button>
        <el-button type="primary" size="small" :loading="saving" :disabled="saving" @click="emit('save')">
          {{ t('pages.schedule_seats_save_seating') }}
        </el-button>
      </div>
    </div>

    <div v-if="selectedIndex !== null && seats[selectedIndex]" class="swap-banner no-print">
      <span>
        {{ t('pages.schedule_seats_selected') }}
        <strong>{{ seats[selectedIndex]?.student_name || t('pages.schedule_seats_empty') }}</strong>
        ({{ seatCoord(seats[selectedIndex], selectedIndex) }})
      </span>
      <el-button size="small" @click="selectedIndex = null">{{ t('pages.schedule_seats_cancel') }}</el-button>
    </div>

    <div v-if="unseatedStudents.length > 0" class="unseated-bar no-print">
      <div class="unseated-head">
        <strong>{{ t('aligned.unseatedStudentsTitle', { count: unseatedStudents.length }) }}</strong>
        <span class="unseated-hint">{{ t('aligned.assignSeatHint') }}</span>
      </div>
      <div class="unseated-chips">
        <button
          v-for="stu in unseatedStudents"
          :key="stu.id"
          type="button"
          class="unseated-chip"
          @click="assignStudent(stu)"
        >
          + {{ stu.name }}
        </button>
      </div>
    </div>

    <div class="seat-canvas print-target">
      <div class="print-only-title">{{ t('aligned.printHeaderSeats', { className }) }}</div>
      <div class="podium">{{ t('pages.schedule_seats_podium_blackboard') }}</div>
      <div v-if="seats.length === 0" class="seat-empty">
        <el-empty :description="t('pages.schedule_seats_no_seats_saved_yet')" :image-size="64">
          <el-button type="primary" :disabled="students.length === 0" @click="autoArrangeSeats">
            {{ t('pages.schedule_seats_auto_arrange_seats') }}
          </el-button>
        </el-empty>
      </div>
      <div v-else class="seat-grid" :style="{ gridTemplateColumns: `repeat(${seatColumns}, minmax(96px, 1fr))` }">
        <button
          v-for="(seat, idx) in seats"
          :key="idx"
          type="button"
          class="seat-cell"
          :class="{ selected: selectedIndex === idx, empty: !seat.student_name }"
          @click="onSeatClick(idx)"
        >
          <span class="seat-coord tc-num">{{ seatCoord(seat, idx) }}</span>
          <span class="seat-name">{{ seat.student_name || t('pages.schedule_seats_empty') }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.seat-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}
.bar-left,
.bar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.bar-label {
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.swap-banner {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 6px 12px;
  margin-bottom: 12px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-brand-primary);
  background: #dde1ff;
  color: #001453;
  font-size: 13px;
}
html.dark .swap-banner {
  background: rgba(182, 196, 255, 0.16);
  color: #dde1ff;
}
.unseated-bar {
  border: 1px dashed var(--tc-border-default);
  background: var(--tc-surface-subtle);
  border-radius: var(--tc-radius-md);
  padding: 10px 14px;
  margin-bottom: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.unseated-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}
.unseated-hint {
  color: var(--tc-text-secondary);
}
.unseated-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.unseated-chip {
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
  border-radius: 999px;
  padding: 3px 10px;
  font-size: 12px;
  cursor: pointer;
}
.unseated-chip:hover {
  border-color: var(--tc-brand-primary);
  color: var(--tc-brand-primary);
}
.seat-canvas {
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  background: var(--tc-surface-card);
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.print-only-title {
  display: none;
  text-align: center;
  font-size: 18px;
  font-weight: 700;
}
.podium {
  width: 280px;
  max-width: 100%;
  margin: 0 auto;
  text-align: center;
  padding: 8px 16px;
  background: var(--tc-surface-subtle);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-md);
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-secondary);
}
.seat-grid {
  display: grid;
  gap: 12px;
}
.seat-cell {
  text-align: left;
  padding: 10px 12px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-bg-page);
  color: var(--tc-text-primary);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 3px;
  transition: border-color 100ms ease, background 100ms ease;
}
.seat-cell:hover {
  border-color: var(--tc-brand-primary);
}
.seat-cell.selected {
  border: 2px solid var(--tc-brand-primary);
  background: #dde1ff;
  color: #001453;
}
html.dark .seat-cell.selected {
  background: rgba(182, 196, 255, 0.18);
  color: #dde1ff;
}
.seat-cell.empty {
  opacity: 0.65;
  border-style: dashed;
}
.seat-coord {
  font-size: 11px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.seat-name {
  font-size: 14px;
  font-weight: 600;
}
@media print {
  .no-print {
    display: none !important;
  }
  .print-only-title {
    display: block !important;
  }
  .seat-canvas {
    border: none;
    padding: 0;
  }
  .seat-cell {
    break-inside: avoid;
    border: 1px solid #333;
  }
}
</style>
