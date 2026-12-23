<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import SeatingChartPanel, { type SeatSlot } from '@/components/business/classes/SeatingChartPanel.vue'
import WeeklySchedulePanel, { type ScheduleSlot } from '@/components/business/classes/WeeklySchedulePanel.vue'

const { t } = useI18n()
const router = useRouter()
const classroom = useClassroomStore()
const activeTab = ref('seats')
const students = ref<StudentItem[]>([])
const seatColumns = ref(6)
const seats = ref<SeatSlot[]>([])
const rawSchedules = ref<ScheduleSlot[]>([])
const savingSeats = ref(false)
const savingSchedules = ref(false)
const loading = ref(false)
let loadSeq = 0

const activeClassName = computed(
  () => classroom.classes.find((c) => c.id === classroom.activeClassId)?.name || t('pages.classes_students_current_class')
)

async function loadAll() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++loadSeq
  loading.value = true
  try {
    const [stuList, seatResp, schResp] = await Promise.all([
      coreBusinessApi.listStudents(targetClassId),
      httpClient.get<ApiEnvelope<{ seat_columns: number; seats: SeatSlot[] }>>(`/classes/${targetClassId}/seats`),
      httpClient.get<ApiEnvelope<{ items: ScheduleSlot[] }>>(`/classes/${targetClassId}/schedules`)
    ])
    if (seq !== loadSeq || classroom.activeClassId !== targetClassId) return
    students.value = stuList
    seatColumns.value = seatResp.data.data.seat_columns || 6
    seats.value = seatResp.data.data.seats || []
    rawSchedules.value = schResp.data.data.items || []
  } catch {
    if (seq === loadSeq) useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function saveSeats() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId || savingSeats.value) return
  savingSeats.value = true
  try {
    const normalized = seats.value.map((s, idx) => ({
      ...s,
      row: Number.isFinite(s.row) ? s.row : Math.floor(idx / seatColumns.value),
      col: Number.isFinite(s.col) ? s.col : idx % seatColumns.value
    }))
    seats.value = normalized
    await httpClient.put(`/classes/${targetClassId}/seats`, {
      seat_columns: seatColumns.value,
      seats: normalized
    })
    useFeedbackStore().success(t('pages.schedule_seats_seating_saved'))
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingSeats.value = false
  }
}

async function saveSchedules(items: ScheduleSlot[]) {
  const targetClassId = classroom.activeClassId
  if (!targetClassId || savingSchedules.value) return
  savingSchedules.value = true
  try {
    await httpClient.put(`/classes/${targetClassId}/schedules`, { items })
    if (classroom.activeClassId === targetClassId) {
      rawSchedules.value = items
    }
    useFeedbackStore().success(t('pages.schedule_seats_schedule_saved'))
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingSchedules.value = false
  }
}

function handlePrint() {
  if (typeof window !== 'undefined' && typeof window.print === 'function') {
    window.print()
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    loadSeq += 1
    if (id) {
      void loadAll()
    } else {
      students.value = []
      seats.value = []
      rawSchedules.value = []
    }
  },
  { immediate: true }
)

onMounted(async () => {
  await classroom.fetchClasses()
})
</script>

<template>
  <section class="ss-page" aria-labelledby="ss-title">
    <header class="ss-header no-print">
      <h1 id="ss-title" class="page-heading">
        {{ activeClassName }} · {{ activeTab === 'seats' ? t('pages.schedule_seats_seating_chart') : t('pages.schedule_seats_weekly_schedule') }}
      </h1>
    </header>

    <el-empty v-if="!classroom.activeClassId" :description="t('pages.schedule_seats_create_a_class_first')" />

    <el-tabs v-else v-model="activeTab" v-loading="loading" class="ss-tabs">
      <el-tab-pane :label="t('pages.schedule_seats_seating_chart')" name="seats">
        <SeatingChartPanel
          v-model:seats="seats"
          v-model:seat-columns="seatColumns"
          :class-id="classroom.activeClassId"
          :class-name="activeClassName"
          :students="students"
          :saving="savingSeats"
          @save="saveSeats"
          @print="handlePrint"
        />
      </el-tab-pane>

      <el-tab-pane :label="t('pages.schedule_seats_weekly_schedule')" name="schedule">
        <WeeklySchedulePanel
          :class-name="activeClassName"
          :schedules="rawSchedules"
          :saving="savingSchedules"
          @save="saveSchedules"
          @go-attendance="router.push('/attendance')"
          @print="handlePrint"
        />
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.ss-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.ss-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
@media print {
  .no-print,
  .ss-tabs :deep(.el-tabs__header) {
    display: none !important;
  }
}
</style>
