<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import { useFeedbackStore } from '@/stores/feedback'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import { formatLocalDate } from '@/utils/displayLabels'
import {
  coreBusinessApi,
  type AttendanceRecordItem,
  type AttendanceSessionItem,
  type LeaveItem,
  type StudentItem
} from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import AttendanceRecordHistoryPopover from '@/components/business/attendance/AttendanceRecordHistoryPopover.vue'
import LeaveRequestsTab, { type NewLeavePayload } from '@/components/business/attendance/LeaveRequestsTab.vue'

const route = useRoute()
const router = useRouter()
const classroom = useClassroomStore()
const { t } = useI18n()

function normalizeAttTab(raw: unknown): 'attendance' | 'leave' {
  const val = Array.isArray(raw) ? raw[0] : raw
  return val === 'leave' ? 'leave' : 'attendance'
}

const activeTab = ref<'attendance' | 'leave'>(normalizeAttTab(route.query.tab))

watch(
  () => route.query.tab,
  (tabQuery) => {
    const next = normalizeAttTab(tabQuery)
    if (activeTab.value !== next) activeTab.value = next
  }
)

watch(activeTab, (tab) => {
  if (normalizeAttTab(route.query.tab) !== tab || !route.query.tab) {
    void router.replace({ query: { ...route.query, tab } })
  }
})

const sessions = ref<AttendanceSessionItem[]>([])
const activeSessionId = ref('')
const records = ref<AttendanceRecordItem[]>([])
const leaves = ref<LeaveItem[]>([])
const students = ref<StudentItem[]>([])
const loadingAll = ref(false)
const loadingRecords = ref(false)
const saving = ref(false)
const savingDraft = ref(false)

const todayStr = () => formatLocalDate()
const activeSession = computed(() => sessions.value.find((s) => s.id === activeSessionId.value) || null)
const todaySession = computed(() => sessions.value.find((s) => s.session_date === todayStr()) || null)
const hasTodaySession = computed(() => Boolean(todaySession.value))
const isSessionLocked = computed(() => activeSession.value?.status === 'locked')
const isHistoricalSession = computed(
  () => Boolean(activeSession.value && activeSession.value.session_date !== todayStr())
)

const newSession = reactive({
  session_date: formatLocalDate(),
  period_label: t('pages.attendance_leave_morning_reading')
})

let loadSeq = 0
let sessionsLoadSeq = 0
let leavesLoadSeq = 0
let recordsSeq = 0
let recordsAbort: AbortController | null = null
const baselineRecords = new Map<string, { status: string; remark: string }>()
const creatingSession = ref(false)
const creatingLeave = ref(false)
const actingLeaveId = ref<string | null>(null)
const pendingPresetAllPresentForSessionId = ref('')

function syncBaseline(list: AttendanceRecordItem[]) {
  baselineRecords.clear()
  for (const r of list) baselineRecords.set(r.student_id, { status: r.status, remark: r.remark ?? '' })
}

function abortRecordsRequest() {
  if (!recordsAbort) return
  recordsAbort.abort()
  recordsAbort = null
}

async function loadRecords(sessionId: string, preserveDirty = false) {
  abortRecordsRequest()
  const seq = ++recordsSeq
  if (!sessionId) {
    records.value = []
    baselineRecords.clear()
    loadingRecords.value = false
    return
  }
  const controller = new AbortController()
  recordsAbort = controller
  loadingRecords.value = true
  try {
    const fetched = await coreBusinessApi.listAttendanceRecords(sessionId, controller.signal)
    if (seq !== recordsSeq || activeSessionId.value !== sessionId) return
    if (preserveDirty && records.value.length > 0) {
      const localMap = new Map(records.value.map((r) => [r.student_id, r]))
      records.value = fetched.map((srv) => {
        const local = localMap.get(srv.student_id)
        const base = baselineRecords.get(srv.student_id)
        const isDirty = Boolean(local && base && (local.status !== base.status || (local.remark ?? '') !== base.remark))
        return isDirty && !(srv.status === 'leave' && base?.status !== 'leave') && local
          ? { ...srv, status: local.status, remark: local.remark }
          : srv
      })
    } else if (pendingPresetAllPresentForSessionId.value === sessionId) {
      pendingPresetAllPresentForSessionId.value = ''
      records.value = fetched.map((srv) => (srv.status === 'leave' ? srv : { ...srv, status: 'present' }))
    } else {
      records.value = fetched
    }
    syncBaseline(fetched)
  } catch (err: unknown) {
    if (seq !== recordsSeq || axios.isCancel(err)) return
    if (!preserveDirty) {
      records.value = []
      baselineRecords.clear()
    }
  } finally {
    if (recordsAbort === controller) recordsAbort = null
    if (seq === recordsSeq) loadingRecords.value = false
  }
}

async function reloadSessionsOnly(targetClassId = classroom.activeClassId) {
  if (!targetClassId) return
  const seq = ++sessionsLoadSeq
  try {
    const sessList = await coreBusinessApi.listAttendanceSessions(targetClassId)
    if (seq !== sessionsLoadSeq || classroom.activeClassId !== targetClassId) return
    sessions.value = sessList
  } catch {
    // ignore transient error
  }
}

async function loadAll() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++loadSeq
  const sessSeq = ++sessionsLoadSeq
  const lvSeq = ++leavesLoadSeq
  loadingAll.value = true
  try {
    const [sessList, lvList, stuList] = await Promise.all([
      coreBusinessApi.listAttendanceSessions(targetClassId),
      coreBusinessApi.listLeaves(targetClassId),
      coreBusinessApi.listStudents(targetClassId)
    ])
    if (seq !== loadSeq || classroom.activeClassId !== targetClassId) return
    if (sessSeq === sessionsLoadSeq) sessions.value = sessList
    if (lvSeq === leavesLoadSeq) leaves.value = lvList
    students.value = stuList
    if (sessList.length > 0 && !activeSessionId.value) {
      const todayMatch = sessList.find((s) => s.session_date === todayStr())
      activeSessionId.value = todayMatch ? todayMatch.id : sessList[0].id
    } else if (activeSessionId.value) {
      await loadRecords(activeSessionId.value)
    }
  } catch {
    if (seq === loadSeq) useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    if (seq === loadSeq) loadingAll.value = false
  }
}

async function reloadLeavesOnly() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++leavesLoadSeq
  try {
    const fetched = await coreBusinessApi.listLeaves(targetClassId)
    if (seq !== leavesLoadSeq || classroom.activeClassId !== targetClassId) return
    leaves.value = fetched
  } catch {
    // ignore transient error
  }
}

async function onCreateSession() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId || creatingSession.value) return
  creatingSession.value = true
  try {
    const created = await coreBusinessApi.createAttendanceSession(targetClassId, newSession)
    if (classroom.activeClassId !== targetClassId) return
    activeSessionId.value = created.id
    useFeedbackStore().success(t('pages.attendance_leave_session_started_with_approv'))
    await reloadSessionsOnly(targetClassId)
  } catch (err) {
    if (classroom.activeClassId !== targetClassId) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    creatingSession.value = false
  }
}

async function onStartTodayRollCall() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId || creatingSession.value) return
  if (todaySession.value) {
    activeSessionId.value = todaySession.value.id
    return
  }
  creatingSession.value = true
  try {
    const created = await coreBusinessApi.createAttendanceSession(targetClassId, {
      session_date: todayStr(),
      period_label: newSession.period_label.trim() || t('pages.attendance_leave_morning_reading')
    })
    if (classroom.activeClassId !== targetClassId) return
    pendingPresetAllPresentForSessionId.value = created.id
    activeSessionId.value = created.id
    useFeedbackStore().success(t('ux.todayRollCallReady'))
    await reloadSessionsOnly(targetClassId)
  } catch (err) {
    if (classroom.activeClassId !== targetClassId) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    creatingSession.value = false
  }
}

async function onSaveDraft() {
  const targetSessionId = activeSessionId.value
  const targetClassId = classroom.activeClassId
  if (!targetSessionId || !targetClassId || saving.value || savingDraft.value || isSessionLocked.value) return
  if (records.value.length === 0) {
    useFeedbackStore().warning(t('pages.attendance_leave_no_students_to_submit'))
    return
  }
  const payloadRecords = records.value.map((r) => ({
    student_id: r.student_id,
    status: r.status,
    remark: r.remark
  }))
  savingDraft.value = true
  try {
    await coreBusinessApi.saveAttendanceRecords(targetSessionId, payloadRecords)
    useFeedbackStore().success(t('aligned.draftSaved'))
    if (classroom.activeClassId === targetClassId && activeSessionId.value === targetSessionId) {
      syncBaseline(records.value)
      await loadRecords(targetSessionId)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingDraft.value = false
  }
}

async function onSaveAndSubmit() {
  const targetSessionId = activeSessionId.value
  const targetClassId = classroom.activeClassId
  if (!targetSessionId || !targetClassId || saving.value || savingDraft.value || isSessionLocked.value) return
  if (records.value.length === 0) {
    useFeedbackStore().warning(t('pages.attendance_leave_no_students_to_submit'))
    return
  }
  const payloadRecords = records.value.map((r) => ({
    student_id: r.student_id,
    status: r.status,
    remark: r.remark
  }))
  saving.value = true
  try {
    await coreBusinessApi.saveAttendanceRecords(targetSessionId, payloadRecords)
    await coreBusinessApi.submitAttendanceSession(targetSessionId)
    useFeedbackStore().success(t('pages.attendance_leave_attendance_submitted'))
    await reloadSessionsOnly(targetClassId)
    if (classroom.activeClassId === targetClassId && activeSessionId.value === targetSessionId) {
      syncBaseline(records.value)
      await loadRecords(targetSessionId)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    saving.value = false
  }
}

async function onCreateLeave(payload: NewLeavePayload, onSuccess: () => void) {
  if (creatingLeave.value) return
  if (!classroom.activeClassId || !payload.student_id || !payload.reason.trim()) {
    return useFeedbackStore().warning(t('pages.attendance_leave_select_a_student_and'))
  }
  creatingLeave.value = true
  const today = todayStr()
  const startDate = payload.start_date || today
  const endDate = payload.end_date && payload.end_date >= startDate ? payload.end_date : startDate
  try {
    await coreBusinessApi.createLeave(classroom.activeClassId, {
      student_id: payload.student_id,
      leave_type: payload.leave_type,
      start_at: `${startDate}T00:00:00Z`,
      end_at: `${endDate}T23:59:59Z`,
      reason: payload.reason
    })
    onSuccess()
    useFeedbackStore().success(t('pages.attendance_leave_leave_recorded'))
    await reloadLeavesOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    creatingLeave.value = false
  }
}

async function onApproveLeave(id: string) {
  if (actingLeaveId.value) return
  const targetClassId = classroom.activeClassId
  actingLeaveId.value = id
  try {
    await coreBusinessApi.approveLeave(id)
    useFeedbackStore().success(t('pages.attendance_leave_approved'))
    await reloadLeavesOnly()
    if (classroom.activeClassId === targetClassId && activeSessionId.value) {
      await loadRecords(activeSessionId.value, true)
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingLeaveId.value = null
  }
}

async function onRejectLeave(id: string) {
  if (actingLeaveId.value) return
  let reason = ''
  try {
    const { value } = await ElMessageBox.prompt(
      t('pages.attendance_leave_rejection_reason_optional'),
      t('pages.attendance_leave_reject_leave_request'),
      {
        confirmButtonText: t('pages.attendance_leave_reject'),
        cancelButtonText: t('pages.grading_studio_cancel')
      }
    )
    reason = value || ''
  } catch {
    return
  }
  actingLeaveId.value = id
  try {
    await coreBusinessApi.rejectLeave(id, reason)
    useFeedbackStore().success(t('pages.attendance_leave_leave_rejected'))
    await reloadLeavesOnly()
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingLeaveId.value = null
  }
}

async function onReturnLeave(id: string) {
  if (actingLeaveId.value) return
  actingLeaveId.value = id
  try {
    await coreBusinessApi.returnLeave(id)
    useFeedbackStore().success(t('pages.attendance_leave_returned'))
    await reloadLeavesOnly()
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingLeaveId.value = null
  }
}

const attSummary = computed(() => {
  const total = records.value.length
  const present = records.value.filter((r) => r.status === 'present').length
  const late = records.value.filter((r) => r.status === 'late').length
  const earlyLeave = records.value.filter((r) => r.status === 'early_leave').length
  const leaveOrAbsent = records.value.filter((r) => r.status === 'leave' || r.status === 'absent').length
  return { total, present, late, earlyLeave, leaveOrAbsent }
})

function markAllPresent() {
  let changed = 0
  for (const r of records.value) {
    if (r.status !== 'present' && r.status !== 'leave') {
      r.status = 'present'
      changed++
    }
  }
  useFeedbackStore().success(
    changed > 0
      ? t('pages.attendance_leave_marked_student_s_present', { p0: changed })
      : t('pages.attendance_leave_all_non_leave_students')
  )
}

function sessionStatusLabel(status: string): string {
  if (status === 'open') return t('pages.attendance_leave_open')
  if (status === 'submitted') return t('pages.attendance_leave_submitted')
  if (status === 'locked') return t('display.sessionLocked')
  if (status === 'closed') return t('pages.attendance_leave_closed')
  return status
}

const exportingAtt = ref(false)

async function onExportAttendance(format: 'xlsx' | 'csv' = 'xlsx') {
  if (!classroom.activeClassId || exportingAtt.value) return
  exportingAtt.value = true
  try {
    await downloadAuthenticatedFile(`/classes/${classroom.activeClassId}/attendance/export`, {
      params: { format },
      fallbackFilename: `attendance.${format}`
    })
    useFeedbackStore().success(t('pages.attendance_exported', { p0: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    useFeedbackStore().error(msg)
  } finally {
    exportingAtt.value = false
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    loadSeq += 1
    sessionsLoadSeq += 1
    leavesLoadSeq += 1
    recordsSeq += 1
    abortRecordsRequest()
    activeSessionId.value = ''
    pendingPresetAllPresentForSessionId.value = ''
    records.value = []
    baselineRecords.clear()
    loadingRecords.value = false
    if (id) {
      void loadAll()
    } else {
      sessions.value = []
      leaves.value = []
      students.value = []
    }
  },
  { immediate: true }
)
watch(activeSessionId, (sid) => {
  void loadRecords(sid)
})
onMounted(async () => {
  await classroom.fetchClasses()
})
onBeforeUnmount(() => {
  recordsSeq += 1
  abortRecordsRequest()
})
</script>

<template>
  <section aria-labelledby="att-title">
    <h1 id="att-title" class="page-heading">{{ t('pages.attendance_leave_attendance_leave') }}</h1>
    <el-empty v-if="!classroom.activeClassId" :description="t('pages.attendance_leave_create_a_class_first')" />

    <el-tabs v-else v-model="activeTab">
      <el-tab-pane :label="t('pages.attendance_leave_roll_call')" name="attendance">
        <div class="att-toolbar-card">
          <div class="toolbar-row">
            <el-button
              v-if="!hasTodaySession"
              type="primary"
              :loading="creatingSession"
              :disabled="creatingSession"
              @click="onStartTodayRollCall"
            >
              ✓ {{ t('ux.startTodayRollCall') }}
            </el-button>
            <el-select v-model="activeSessionId" :disabled="saving" :placeholder="t('pages.attendance_leave_select_session')" style="width: 280px">
              <el-option
                v-for="s in sessions"
                :key="s.id"
                :value="s.id"
                :label="`${s.session_date} ${s.period_label} (${sessionStatusLabel(s.status)})`"
              />
            </el-select>
            <div class="toolbar-divider" />
            <el-input v-model="newSession.session_date" type="date" style="width: 146px" :aria-label="t('ux.sessionDate')" />
            <el-input v-model="newSession.period_label" style="width: 132px" :placeholder="t('pages.attendance_leave_period')" />
            <el-button :loading="creatingSession" :disabled="creatingSession" @click="onCreateSession">
              {{ t('pages.attendance_leave_new_session') }}
            </el-button>
          </div>

          <div class="toolbar-row toolbar-actions">
            <el-button :disabled="saving || savingDraft || isSessionLocked || records.length === 0" @click="markAllPresent">
              {{ t('pages.attendance_leave_mark_rest_present') }}
            </el-button>
            <el-button
              :loading="savingDraft"
              :disabled="saving || savingDraft || isSessionLocked || !activeSessionId || records.length === 0"
              @click="onSaveDraft"
            >
              {{ t('aligned.saveDraft') }}
            </el-button>
            <el-button
              type="success"
              :loading="saving"
              :disabled="saving || savingDraft || isSessionLocked || !activeSessionId || records.length === 0"
              @click="onSaveAndSubmit"
            >
              {{ t('pages.attendance_leave_save_submit') }}
            </el-button>
            <el-dropdown
              :disabled="!classroom.activeClassId || exportingAtt"
              @command="(fmt: 'xlsx' | 'csv') => onExportAttendance(fmt)"
            >
              <el-button :loading="exportingAtt" :disabled="!classroom.activeClassId">
                {{ t('pages.attendance_export_btn') }}
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="xlsx">{{ t('pages.export_excel') }}</el-dropdown-item>
                  <el-dropdown-item command="csv">{{ t('pages.export_csv') }}</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>

        <el-alert
          v-if="isHistoricalSession && activeSession"
          type="warning"
          show-icon
          :closable="false"
          class="empty-records-alert"
        >
          <template #title>
            <div class="history-alert-row">
              <span>{{ t('ux.historicalSessionBanner', { date: activeSession.session_date }) }}</span>
              <el-button v-if="todaySession" size="small" type="primary" plain @click="activeSessionId = todaySession.id">
                {{ t('ux.jumpToTodaySession') }}
              </el-button>
              <el-button v-else size="small" type="primary" :loading="creatingSession" @click="onStartTodayRollCall">
                {{ t('ux.startTodayRollCall') }}
              </el-button>
            </div>
          </template>
        </el-alert>

        <el-alert
          v-if="isSessionLocked"
          type="info"
          :title="t('aligned.sessionLockedBanner')"
          show-icon
          :closable="false"
          class="empty-records-alert"
        />

        <el-alert
          v-if="activeSessionId && !loadingRecords && records.length === 0"
          type="warning"
          :title="t('pages.attendance_leave_no_students_to_submit')"
          show-icon
          :closable="false"
          class="empty-records-alert"
        />

        <div v-if="records.length > 0" class="w07-kpis">
          <div class="w07-kpi"><span>{{ t('pages.attendance_leave_expected') }}</span><strong class="tc-num">{{ attSummary.total }}</strong></div>
          <div class="w07-kpi success"><span>{{ t('pages.attendance_leave_present') }}</span><strong class="tc-num">{{ attSummary.present }}</strong></div>
          <div class="w07-kpi warning"><span>{{ t('pages.student_profile_late') }}</span><strong class="tc-num">{{ attSummary.late }}</strong></div>
          <div class="w07-kpi warning"><span>{{ t('pages.student_profile_early') }}</span><strong class="tc-num">{{ attSummary.earlyLeave }}</strong></div>
          <div class="w07-kpi danger"><span>{{ t('pages.attendance_leave_leave_absent') }}</span><strong class="tc-num">{{ attSummary.leaveOrAbsent }}</strong></div>
        </div>

        <el-table :data="records" v-loading="loadingRecords || loadingAll" stripe>
          <el-table-column prop="student_no" :label="t('pages.student_profile_id')" width="100" />
          <el-table-column prop="student_name" :label="t('pages.student_profile_name')" width="130" />
          <el-table-column :label="t('pages.attendance_leave_status')" min-width="390">
            <template #default="{ row }">
              <el-radio-group v-model="row.status" size="small" :disabled="isSessionLocked" class="att-status-group">
                <el-radio-button value="present" class="att-btn-present">✓ {{ t('pages.student_profile_present') }}</el-radio-button>
                <el-radio-button value="late" class="att-btn-late">⏰ {{ t('pages.student_profile_late') }}</el-radio-button>
                <el-radio-button value="leave" class="att-btn-leave">📄 {{ t('pages.student_profile_leave') }}</el-radio-button>
                <el-radio-button value="early_leave" class="att-btn-early">↗ {{ t('pages.student_profile_early') }}</el-radio-button>
                <el-radio-button value="absent" class="att-btn-absent">✗ {{ t('pages.student_profile_absent') }}</el-radio-button>
              </el-radio-group>
            </template>
          </el-table-column>
          <el-table-column :label="t('pages.attendance_leave_note')" min-width="150">
            <template #default="{ row }">
              <el-input v-model="row.remark" size="small" :disabled="isSessionLocked" :placeholder="t('pages.attendance_leave_optional_note')" />
            </template>
          </el-table-column>
          <el-table-column :label="t('aligned.recordHistory')" width="96" align="right">
            <template #default="{ row }">
              <AttendanceRecordHistoryPopover :record-id="row.id" />
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane :label="t('pages.attendance_leave_leave_requests')" name="leave">
        <LeaveRequestsTab
          :class-id="classroom.activeClassId"
          :leaves="leaves"
          :students="students"
          :creating-leave="creatingLeave"
          :acting-leave-id="actingLeaveId"
          :loading="loadingAll"
          @create-leave="onCreateLeave"
          @approve-leave="onApproveLeave"
          @reject-leave="onRejectLeave"
          @return-leave="onReturnLeave"
        />
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.page-heading {
  margin: 0 0 16px;
  font-size: 22px;
}
.att-toolbar-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 14px;
}
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.toolbar-actions {
  padding-top: 8px;
  border-top: 1px dashed var(--tc-border-default);
}
.toolbar-divider {
  width: 1px;
  height: 22px;
  background: var(--tc-border-default);
  margin: 0 4px;
}
.history-alert-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.empty-records-alert {
  margin-bottom: 14px;
}
.w07-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.w07-kpi {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: 10px;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.w07-kpi span {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.w07-kpi strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--tc-text-primary);
}
.w07-kpi.success strong { color: #146c2e; }
.w07-kpi.warning strong { color: #8a5300; }
.w07-kpi.danger strong { color: #ba1a1a; }
html.dark .w07-kpi.success strong { color: #86efac; }
html.dark .w07-kpi.warning strong { color: #fcd34d; }
html.dark .w07-kpi.danger strong { color: #fca5a5; }
.att-status-group :deep(.att-btn-present.is-active .el-radio-button__inner) {
  background-color: #15803d;
  border-color: #15803d;
  color: #ffffff;
  box-shadow: none;
}
.att-status-group :deep(.att-btn-late.is-active .el-radio-button__inner) {
  background-color: #d97706;
  border-color: #d97706;
  color: #ffffff;
  box-shadow: none;
}
.att-status-group :deep(.att-btn-leave.is-active .el-radio-button__inner) {
  background-color: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  box-shadow: none;
}
.att-status-group :deep(.att-btn-early.is-active .el-radio-button__inner) {
  background-color: #7c3aed;
  border-color: #7c3aed;
  color: #ffffff;
  box-shadow: none;
}
.att-status-group :deep(.att-btn-absent.is-active .el-radio-button__inner) {
  background-color: #dc2626;
  border-color: #dc2626;
  color: #ffffff;
  box-shadow: none;
}
@media (max-width: 768px) {
  .w07-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .toolbar-divider { display: none; }
}
</style>
