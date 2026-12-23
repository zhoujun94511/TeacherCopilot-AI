<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TitleComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useFeedbackStore } from '@/stores/feedback'
import { coreBusinessApi, type GuardianItem, type StudentProfileData } from '@/api/modules/coreBusiness'
import { formatLeaveDateRange, localizeStudentStatus } from '@/utils/displayLabels'
import { useI18n } from '@/i18n'
import { useThemeStore } from '@/stores/theme'
import StudentReportShareDialog from '@/components/business/student/StudentReportShareDialog.vue'

echarts.use([LineChart, GridComponent, TooltipComponent, TitleComponent, CanvasRenderer])

const { t, locale } = useI18n()

const props = defineProps<{
  modelValue: boolean
  studentId: string | null
}>()

const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void }>()

const themeStore = useThemeStore()
const loading = ref(false)
const loadError = ref(false)
const profile = ref<StudentProfileData | null>(null)
const showGuardianDialog = ref(false)
const editingGuardianId = ref<string | null>(null)
const savingGuardian = ref(false)
const deletingGuardianId = ref<string | null>(null)
const showReportShareDialog = ref(false)

function openReportShareDialog() {
  showReportShareDialog.value = true
}
const guardianForm = reactive({
  name: '',
  relation: '',
  phone: '',
  wechat: '',
  address: '',
  is_primary: false
})

function openAddGuardian() {
  editingGuardianId.value = null
  guardianForm.name = ''
  guardianForm.relation = ''
  guardianForm.phone = ''
  guardianForm.wechat = ''
  guardianForm.address = ''
  guardianForm.is_primary = (profile.value?.guardians.length || 0) === 0
  showGuardianDialog.value = true
}

function openEditGuardian(g: GuardianItem) {
  editingGuardianId.value = g.id
  guardianForm.name = g.name
  guardianForm.relation = g.relation
  guardianForm.phone = g.phone || ''
  guardianForm.wechat = g.wechat || ''
  guardianForm.address = g.address || ''
  guardianForm.is_primary = g.is_primary
  showGuardianDialog.value = true
}

async function onSaveGuardian() {
  if (savingGuardian.value) return
  const targetStudentId = props.studentId
  const targetGuardianId = editingGuardianId.value
  if (!targetStudentId || profile.value?.student.id !== targetStudentId || !guardianForm.name.trim() || !guardianForm.relation.trim()) {
    return useFeedbackStore().warning(t('pages.guardian_required'))
  }
  savingGuardian.value = true
  try {
    if (targetGuardianId) {
      await coreBusinessApi.updateGuardian(targetGuardianId, {
        name: guardianForm.name.trim(),
        relation: guardianForm.relation.trim(),
        phone: guardianForm.phone.trim() || null,
        wechat: guardianForm.wechat.trim() || null,
        address: guardianForm.address.trim() || null,
        is_primary: guardianForm.is_primary
      })
    } else {
      await coreBusinessApi.addGuardian(targetStudentId, {
        name: guardianForm.name.trim(),
        relation: guardianForm.relation.trim(),
        phone: guardianForm.phone.trim() || undefined,
        wechat: guardianForm.wechat.trim() || undefined,
        address: guardianForm.address.trim() || undefined,
        is_primary: guardianForm.is_primary
      })
    }
    showGuardianDialog.value = false
    useFeedbackStore().success(t('pages.guardian_saved'))
    if (props.studentId === targetStudentId) {
      await loadProfile()
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingGuardian.value = false
  }
}

async function onDeleteGuardian(g: GuardianItem) {
  const targetStudentId = props.studentId
  if (!targetStudentId || deletingGuardianId.value) return
  try {
    await ElMessageBox.confirm(
      t('pages.guardian_confirm_delete', { p0: g.name }),
      t('pages.classes_students_confirm_delete'),
      {
        type: 'warning',
        confirmButtonText: t('pages.classes_students_delete'),
        cancelButtonText: t('pages.grading_studio_cancel')
      }
    )
  } catch {
    return
  }
  deletingGuardianId.value = g.id
  try {
    await coreBusinessApi.deleteGuardian(g.id)
    useFeedbackStore().success(t('pages.guardian_deleted'))
    if (props.studentId === targetStudentId) {
      await loadProfile()
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    deletingGuardianId.value = null
  }
}

function leaveTypeLabel(leaveType: string): string {
  const m: Record<string, string> = {
    sick: t('pages.student_profile_sick'),
    personal: t('pages.student_profile_personal'),
    official: t('pages.leave_official'),
    other: t('pages.student_profile_other')
  }
  return m[leaveType] || leaveType
}

function leaveStatusLabel(s: string): string {
  const m: Record<string, string> = {
    pending: t('pages.student_profile_pending'),
    approved: t('pages.student_profile_approved'),
    rejected: t('pages.student_profile_rejected'),
    returned: t('pages.attendance_leave_returned')
  }
  return m[s] || s
}

function channelLabel(c: string): string {
  const m: Record<string, string> = {
    wechat: t('pages.student_profile_wechat'),
    phone: t('pages.student_profile_phone'),
    in_person: t('pages.student_profile_in_person'),
    sms: t('pages.student_profile_sms')
  }
  return m[c] || c
}
const activeTab = ref('points')
const chartRef = ref<HTMLDivElement | null>(null)
let chartInstance: echarts.ECharts | null = null
let chartResizeObserver: ResizeObserver | null = null
let profileReqSeq = 0
let profileAbort: AbortController | null = null

function abortProfileRequest() {
  if (profileAbort) {
    profileAbort.abort()
    profileAbort = null
  }
}

function disposeChart() {
  chartResizeObserver?.disconnect()
  chartResizeObserver = null
  chartInstance?.dispose()
  chartInstance = null
}

const primaryGuardian = computed(() => {
  const list = profile.value?.guardians || []
  return (
    list.find((g) => g.is_primary && g.phone) ||
    list.find((g) => Boolean(g.phone)) ||
    list.find((g) => g.is_primary) ||
    null
  )
})

async function copyGuardianPhone(phone: string) {
  if (!phone) return
  try {
    await navigator.clipboard.writeText(phone)
    useFeedbackStore().success(t('ux.phoneCopied'))
  } catch {
    useFeedbackStore().warning(t('aligned.copyFailed'))
  }
}

const latestExamScore = computed(() => {
  const trends = profile.value?.score_trends || []
  for (let i = trends.length - 1; i >= 0; i--) {
    if (!trends[i].is_absent && trends[i].score !== null) {
      return `${trends[i].score}`
    }
  }
  return '—'
})

const attendanceRate = computed(() => {
  const a = profile.value?.attendance_summary
  if (!a) return '—'
  const total = a.present + a.late + a.leave + a.absent + a.early_leave
  if (total === 0) return '—'
  return `${Math.round((a.present / total) * 100)}%`
})

function renderTrendChart() {
  if (!props.modelValue || !chartRef.value || !profile.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
    if (typeof ResizeObserver !== 'undefined') {
      chartResizeObserver?.disconnect()
      chartResizeObserver = new ResizeObserver(() => {
        if (props.modelValue && chartInstance) {
          chartInstance.resize()
        }
      })
      chartResizeObserver.observe(chartRef.value)
    }
  }
  const trends = profile.value.score_trends
  const isDark = themeStore.resolved === 'dark'
  const titleColor = isDark ? '#F1F5F9' : '#0F172A'
  const axisColor = isDark ? '#94A3B8' : '#475569'
  const splitColor = isDark ? 'rgba(148,163,184,0.16)' : '#E2E8F0'
  chartInstance.setOption({
    title: { text: t('pages.student_profile_exam_score_trend'), left: 0, textStyle: { fontSize: 14, color: titleColor } },
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 16, top: 38, bottom: 28 },
    xAxis: {
      type: 'category',
      data: trends.map((t) => t.exam_title),
      axisLabel: { color: axisColor }
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: axisColor },
      splitLine: { lineStyle: { color: splitColor } }
    },
    series: [
      {
        name: t('pages.student_profile_score'),
        type: 'line',
        smooth: true,
        data: trends.map((t) => (t.is_absent ? null : t.score)),
        itemStyle: { color: isDark ? '#4E83FF' : '#165DFF' },
        areaStyle: { color: isDark ? 'rgba(78,131,255,0.18)' : 'rgba(22,93,255,0.12)' }
      }
    ]
  })
  chartInstance.resize()
}

async function loadProfile() {
  const targetStudentId = props.studentId
  if (!targetStudentId) return
  abortProfileRequest()
  const seq = ++profileReqSeq
  const controller = new AbortController()
  profileAbort = controller
  loading.value = true
  loadError.value = false
  profile.value = null
  disposeChart()
  try {
    const data = await coreBusinessApi.getStudentProfile(targetStudentId, controller.signal)
    if (seq !== profileReqSeq || !props.modelValue || props.studentId !== targetStudentId) return
    profile.value = data
    await nextTick()
    if (seq !== profileReqSeq || !props.modelValue || props.studentId !== targetStudentId) return
    if (profile.value.score_trends.length > 0) {
      renderTrendChart()
    } else {
      disposeChart()
    }
  } catch (err: unknown) {
    if (seq !== profileReqSeq || axios.isCancel(err)) return
    profile.value = null
    disposeChart()
    loadError.value = true
    useFeedbackStore().error(t('pages.student_profile_failed_to_load_student'))
  } finally {
    if (profileAbort === controller) {
      profileAbort = null
    }
    if (seq === profileReqSeq) {
      loading.value = false
    }
  }
}

watch(
  () => [props.modelValue, props.studentId],
  ([open, id]) => {
    if (open && id) {
      void loadProfile()
    } else {
      profileReqSeq++
      abortProfileRequest()
      loading.value = false
      loadError.value = false
      profile.value = null
      showGuardianDialog.value = false
      showReportShareDialog.value = false
      disposeChart()
    }
  }
)

watch(() => [themeStore.resolved, locale.value], () => {
  if (props.modelValue && profile.value?.score_trends.length) renderTrendChart()
})

onBeforeUnmount(() => {
  profileReqSeq++
  abortProfileRequest()
  disposeChart()
})
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="t('pages.student_profile_student_growth_profile')"
    size="540px"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <div v-loading="loading" class="profile-body">
      <div v-if="loadError" class="drawer-error">
        <el-empty :description="t('pages.student_profile_failed_to_load_student_2')" :image-size="64">
          <el-button type="primary" size="small" @click="loadProfile">{{ t('pages.student_profile_retry') }}</el-button>
        </el-empty>
      </div>
      <template v-else-if="profile">
        <header class="w04-header">
          <div class="w04-avatar">{{ profile.student.name.slice(0, 1) }}</div>
          <div class="w04-identity">
            <div class="w04-name-row">
              <h2 class="stu-name">{{ profile.student.name }}</h2>
              <span class="w04-badge">
                {{ localizeStudentStatus(profile.student.status) }}
              </span>
            </div>
            <p class="stu-meta tc-num">
              {{ t('pages.student_profile_id') }} {{ profile.student.student_no || '—' }}
            </p>
          </div>
          <el-button size="small" type="primary" plain style="margin-left: auto" @click="openReportShareDialog">
            {{ t('pages.report_card_share_btn') }}
          </el-button>
        </header>

        <div v-if="primaryGuardian?.phone" class="w04-guardian-bar">
          <div class="w04-guardian-info">
            <span class="w04-guardian-label">{{ t('ux.primaryContactLabel') }}:</span>
            <strong>{{ primaryGuardian.name }}</strong>
            <span class="w04-guardian-rel">({{ primaryGuardian.relation }})</span>
            <a :href="`tel:${primaryGuardian.phone}`" class="phone-link tc-num">{{ primaryGuardian.phone }}</a>
          </div>
          <div class="w04-guardian-actions">
            <a :href="`tel:${primaryGuardian.phone}`" class="guardian-call-btn">{{ t('ux.callGuardian') }}</a>
            <el-button size="small" link type="primary" @click="copyGuardianPhone(primaryGuardian.phone)">
              {{ t('ux.copyPhone') }}
            </el-button>
          </div>
        </div>

        <div class="w04-kpi-grid">
          <div class="w04-kpi">
            <span class="kpi-label">{{ t('pages.student_profile_latest_exam') }}</span>
            <strong class="kpi-val primary tc-num">{{ latestExamScore }}</strong>
          </div>
          <div class="w04-kpi">
            <span class="kpi-label">{{ t('pages.student_profile_attendance') }}</span>
            <strong class="kpi-val success tc-num">{{ attendanceRate }}</strong>
          </div>
          <div class="w04-kpi">
            <span class="kpi-label">{{ t('pages.student_profile_active_points') }}</span>
            <strong class="kpi-val tc-num">{{ profile.points_total >= 0 ? `+${profile.points_total}` : profile.points_total }}</strong>
          </div>
        </div>

        <div class="att-grid">
          <div class="att-chip"><span>{{ t('pages.student_profile_present') }}</span><strong class="tc-num">{{ profile.attendance_summary.present }}</strong></div>
          <div class="att-chip"><span>{{ t('pages.student_profile_late') }}</span><strong class="tc-num">{{ profile.attendance_summary.late }}</strong></div>
          <div class="att-chip"><span>{{ t('pages.student_profile_leave') }}</span><strong class="tc-num">{{ profile.attendance_summary.leave }}</strong></div>
          <div class="att-chip"><span>{{ t('pages.student_profile_absent') }}</span><strong class="tc-num">{{ profile.attendance_summary.absent }}</strong></div>
          <div class="att-chip"><span>{{ t('pages.student_profile_early') }}</span><strong class="tc-num">{{ profile.attendance_summary.early_leave }}</strong></div>
        </div>

        <div v-if="profile.score_trends.length" ref="chartRef" class="trend-chart" :aria-label="t('pages.student_profile_exam_score_trend')" />
        <el-empty v-else :description="t('pages.student_profile_no_exam_scores_yet')" :image-size="56" />

        <el-tabs v-model="activeTab" class="detail-tabs">
          <el-tab-pane :label="t('pages.student_profile_points')" name="points">
            <el-table :data="profile.point_records" size="small">
              <el-table-column prop="delta" :label="t('pages.student_profile_delta')" width="80">
                <template #default="{ row }">
                  <span class="tc-num" :class="row.delta >= 0 ? 'text-ok' : 'text-err'">
                    {{ row.delta >= 0 ? `+${row.delta}` : row.delta }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column prop="reason" :label="t('pages.student_profile_reason')" />
              <el-table-column :label="t('pages.student_profile_status')" width="80">
                <template #default="{ row }">
                  <el-tag :type="row.is_voided ? 'info' : 'success'" size="small">
                    {{ row.is_voided ? t('pages.student_profile_voided') : t('pages.student_profile_active_2') }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="t('pages.student_profile_leaves')" name="leaves">
            <el-table :data="profile.leaves" size="small">
              <el-table-column :label="t('pages.student_profile_type')" width="72">
                <template #default="{ row }">{{ leaveTypeLabel(row.leave_type) }}</template>
              </el-table-column>
              <el-table-column :label="t('pages.leave_date_range')" width="118">
                <template #default="{ row }">
                  <span class="tc-num">{{ formatLeaveDateRange(row.start_at, row.end_at) }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="reason" :label="t('pages.student_profile_reason_2')" />
              <el-table-column :label="t('pages.student_profile_status')" width="84">
                <template #default="{ row }">
                  <el-tag :type="row.status === 'approved' ? 'success' : row.status === 'rejected' ? 'danger' : 'warning'" size="small">
                    {{ leaveStatusLabel(row.status) }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="t('pages.student_profile_messages')" name="comms">
            <el-table :data="profile.communications" size="small">
              <el-table-column :label="t('pages.student_profile_channel')" width="84">
                <template #default="{ row }">{{ channelLabel(row.channel) }}</template>
              </el-table-column>
              <el-table-column prop="content" :label="t('pages.student_profile_content')" />
            </el-table>
          </el-tab-pane>

          <el-tab-pane :label="t('pages.student_profile_guardians')" name="guardians">
            <div style="display: flex; justify-content: flex-end; margin-bottom: 10px">
              <el-button size="small" type="primary" @click="openAddGuardian">
                {{ t('pages.guardian_add') }}
              </el-button>
            </div>
            <el-table :data="profile.guardians" size="small">
              <el-table-column prop="name" :label="t('pages.student_profile_name')" width="110">
                <template #default="{ row }">
                  <span>{{ row.name }}</span>
                  <el-tag v-if="row.is_primary" size="small" type="success" style="margin-left: 4px">
                    {{ t('pages.guardian_primary') }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="relation" :label="t('pages.student_profile_relation')" width="78" />
              <el-table-column :label="t('pages.student_profile_phone_2')" min-width="120">
                <template #default="{ row }">
                  <div>
                    <a v-if="row.phone" :href="`tel:${row.phone}`" class="phone-link tc-num">{{ row.phone }}</a>
                    <span v-else>—</span>
                  </div>
                  <div v-if="row.wechat" style="font-size: 11px; color: var(--tc-text-secondary)">
                    {{ t('pages.guardian_wechat') }}: {{ row.wechat }}
                  </div>
                </template>
              </el-table-column>
              <el-table-column :label="t('pages.grading_studio_actions')" width="108" align="right">
                <template #default="{ row }">
                  <el-button link type="primary" size="small" @click="openEditGuardian(row)">
                    {{ t('pages.student_edit') }}
                  </el-button>
                  <el-button
                    link
                    type="danger"
                    size="small"
                    :loading="deletingGuardianId === row.id"
                    :disabled="Boolean(deletingGuardianId)"
                    @click="onDeleteGuardian(row)"
                  >
                    {{ t('pages.provider_list_delete') }}
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>

        <el-dialog
          v-model="showGuardianDialog"
          :title="editingGuardianId ? t('pages.guardian_edit') : t('pages.guardian_add')"
          width="420px"
          append-to-body
        >
          <el-form label-position="top">
            <el-form-item :label="t('pages.student_profile_name')" required>
              <el-input v-model="guardianForm.name" />
            </el-form-item>
            <el-form-item :label="t('pages.student_profile_relation')" required>
              <el-input v-model="guardianForm.relation" />
            </el-form-item>
            <el-form-item :label="t('pages.student_profile_phone_2')">
              <el-input v-model="guardianForm.phone" />
            </el-form-item>
            <el-form-item :label="t('pages.guardian_wechat')">
              <el-input v-model="guardianForm.wechat" />
            </el-form-item>
            <el-form-item :label="t('pages.guardian_address')">
              <el-input v-model="guardianForm.address" />
            </el-form-item>
            <el-form-item>
              <el-checkbox v-model="guardianForm.is_primary">{{ t('pages.guardian_primary') }}</el-checkbox>
            </el-form-item>
          </el-form>
          <template #footer>
            <el-button @click="showGuardianDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
            <el-button type="primary" :loading="savingGuardian" @click="onSaveGuardian">
              {{ t('pages.classes_students_save') }}
            </el-button>
          </template>
        </el-dialog>

        <StudentReportShareDialog
          v-model="showReportShareDialog"
          :student-id="studentId"
          :student-name="profile.student.name"
        />
      </template>
    </div>
  </el-drawer>
</template>

<style scoped>
.profile-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.w04-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--tc-border-default);
}
.w04-avatar {
  width: 48px;
  height: 48px;
  border-radius: 999px;
  background: #dde1ff;
  color: #001453;
  display: grid;
  place-items: center;
  font-size: 20px;
  font-weight: 700;
  flex-shrink: 0;
}
html.dark .w04-avatar {
  background: #173bab;
  color: #dde1ff;
}
.w04-identity {
  min-width: 0;
}
.w04-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.stu-name {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}
.w04-badge {
  padding: 2px 8px;
  border-radius: 6px;
  background: #dde1ff;
  color: #001453;
  font-size: 11px;
  font-weight: 500;
}
html.dark .w04-badge {
  background: rgba(182, 196, 255, 0.16);
  color: #b6c4ff;
}
.stu-meta {
  margin: 3px 0 0;
  font-size: 13px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.w04-kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.w04-kpi {
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle);
  border-radius: var(--tc-radius-md);
  padding: 10px 12px;
}
.kpi-label {
  display: block;
  font-size: 11px;
  color: var(--tc-text-secondary);
}
.kpi-val {
  display: block;
  margin-top: 4px;
  font-size: 20px;
  font-weight: 600;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-primary);
}
.kpi-val.primary {
  color: var(--tc-brand-primary);
}
.kpi-val.success {
  color: #15803d;
}
html.dark .kpi-val.success {
  color: #86efac;
}
.att-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
}
.att-chip {
  padding: 8px 6px;
  text-align: center;
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-sm);
  background: var(--tc-surface-card);
}
.att-chip span {
  display: block;
  font-size: 11px;
  color: var(--tc-text-secondary);
}
.att-chip strong {
  font-size: 14px;
}
.trend-chart {
  width: 100%;
  height: 200px;
}
.text-ok {
  color: #15803d;
  font-weight: 600;
}
.text-err {
  color: #b91c1c;
  font-weight: 600;
}
.phone-link {
  color: var(--tc-brand-primary);
  text-decoration: none;
}
.phone-link:hover {
  text-decoration: underline;
}
.w04-guardian-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle);
  font-size: 13px;
}
.w04-guardian-info {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.w04-guardian-label,
.w04-guardian-rel {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.w04-guardian-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.guardian-call-btn {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 6px;
  background: var(--tc-brand-primary);
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}
.guardian-call-btn:hover {
  opacity: 0.9;
}
</style>
