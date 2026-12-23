<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { Calendar, Checked, Cpu, Refresh, UploadFilled } from '@element-plus/icons-vue'
import { coreBusinessApi, type DashboardSummary } from '@/api/modules/coreBusiness'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'
import { formatLeaveDateRange, localizeGradeLevel, localizeSubject } from '@/utils/displayLabels'
import DashboardOverviewCard from '@/components/business/dashboard/DashboardOverviewCard.vue'

const router = useRouter()
const auth = useAuthStore()
const classroom = useClassroomStore()
const feedback = useFeedbackStore()
const { t, isEnglish } = useI18n()

const loading = ref(false)
const summary = ref<DashboardSummary>({
  class_count: 0,
  student_count: 0,
  today_attendance_sessions: 0,
  pending_leaves: 0,
  exam_count: 0,
  pending_ai_review_count: 0,
  today_schedules: [],
  recent_pending_leaves: [],
  caller_role: ''
})

const totalPriorities = computed(
  () =>
    (summary.value.pending_ai_review_count || 0) +
    (summary.value.pending_leaves || 0) +
    (summary.value.today_attendance_sessions === 0 ? 1 : 0)
)

const activeClassName = computed(
  () => classroom.classes.find((c) => c.id === classroom.activeClassId)?.name || t('pages.dashboard_workspace')
)

let dashLoadSeq = 0
let lastLoadedClassId = ''
let syncingClasses = false

async function load() {
  const seq = ++dashLoadSeq
  loading.value = true
  syncingClasses = true
  try {
    try {
      await classroom.fetchClasses()
    } finally {
      if (seq === dashLoadSeq) {
        lastLoadedClassId = classroom.activeClassId || ''
        syncingClasses = false
      }
    }
    if (seq !== dashLoadSeq) return
    const cid = classroom.activeClassId || ''
    lastLoadedClassId = cid
    const sum = await coreBusinessApi.getDashboardSummary(cid || undefined)
    if (seq !== dashLoadSeq) return
    summary.value = sum
  } catch {
    if (seq !== dashLoadSeq) return
    feedback.error(t('pages.dashboard_failed_to_load_dashboard'), {
      title: t('pages.dashboard_load_failed'),
      actionLabel: t('pages.student_profile_retry'),
      onAction: load
    })
  } finally {
    if (seq === dashLoadSeq) {
      loading.value = false
    }
  }
}

async function loadSummaryOnly() {
  const seq = ++dashLoadSeq
  loading.value = true
  try {
    const cid = classroom.activeClassId || ''
    lastLoadedClassId = cid
    const sum = await coreBusinessApi.getDashboardSummary(cid || undefined)
    if (seq !== dashLoadSeq) return
    summary.value = sum
  } catch {
    // keep previous summary on transient error
  } finally {
    if (seq === dashLoadSeq) loading.value = false
  }
}

const actingLeaveId = ref<string | null>(null)

async function onQuickApproveLeave(id: string) {
  if (actingLeaveId.value) return
  actingLeaveId.value = id
  try {
    await coreBusinessApi.approveLeave(id)
    feedback.success(t('pages.dashboard_leave_approved'))
    await load()
  } catch {
    feedback.error(t('pages.action_failed'))
  } finally {
    actingLeaveId.value = null
  }
}

async function onQuickRejectLeave(id: string) {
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
    feedback.success(t('pages.attendance_leave_leave_rejected'))
    await load()
  } catch {
    feedback.error(t('pages.action_failed'))
  } finally {
    actingLeaveId.value = null
  }
}

function selectClass(classId: string) {
  classroom.activeClassId = classId
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    if (wsId) void load()
  }
)

watch(
  () => classroom.activeClassId,
  (cid) => {
    if (syncingClasses) return
    const nextCid = cid || ''
    if (nextCid !== lastLoadedClassId) void loadSummaryOnly()
  }
)

onMounted(load)
</script>

<template>
  <section class="w02-page" aria-labelledby="w02-title">
    <!-- Stitch W02 Open Page Header -->
    <header class="w02-head">
      <div>
        <h1 id="w02-title" class="w02-title">{{ t('pages.dashboard_today_s_tasks_homeroom') }}</h1>
        <p class="w02-sub">
          {{
            isEnglish
              ? `${activeClassName} · ${totalPriorities} prioritized item(s) for today`
              : `${activeClassName} · 今日共 ${totalPriorities} 项待处理事项`
          }}
        </p>
      </div>
      <div class="w02-head-actions">
        <el-button :icon="UploadFilled" @click="router.push('/ai-assistant?tab=grading')">
          {{ t('pages.dashboard_upload_exam_scans') }}
        </el-button>
        <el-button type="primary" :icon="Checked" @click="router.push('/attendance')">
          {{ t('pages.dashboard_take_roll_call') }}
        </el-button>
        <el-button
          :icon="Refresh"
          :loading="loading"
          :aria-label="t('pages.dashboard_refresh_dashboard')"
          :title="t('pages.dashboard_refresh')"
          circle
          @click="load"
        />
      </div>
    </header>

    <!-- Stitch W02 4-Column Metric Strip -->
    <section class="w02-metrics">
      <div class="w02-metric-card">
        <span class="w02-metric-label">{{ t('pages.dashboard_enrolled_students') }}</span>
        <div class="w02-metric-row">
          <span class="w02-metric-num tc-num">{{ summary.student_count }}</span>
          <span class="w02-pill neutral">
            {{ isEnglish ? `${summary.class_count} classes` : `${summary.class_count} 个班级` }}
          </span>
        </div>
      </div>

      <button type="button" class="w02-metric-card clickable" @click="router.push('/ai-assistant?tab=grading')">
        <span class="w02-metric-label">{{ t('pages.dashboard_ai_grading_review') }}</span>
        <div class="w02-metric-row">
          <span class="w02-metric-num primary tc-num">{{ summary.pending_ai_review_count || 0 }}</span>
          <span class="w02-pill info">{{ t('pages.dashboard_needs_review') }}</span>
        </div>
      </button>

      <button type="button" class="w02-metric-card clickable" @click="router.push('/attendance?tab=leave')">
        <span class="w02-metric-label">{{ t('pages.dashboard_pending_leave') }}</span>
        <div class="w02-metric-row">
          <span class="w02-metric-num tc-num">{{ summary.pending_leaves }}</span>
          <span class="w02-pill warning">{{ t('pages.dashboard_pending') }}</span>
        </div>
      </button>

      <button type="button" class="w02-metric-card clickable" @click="router.push('/grades')">
        <span class="w02-metric-label">{{ t('pages.dashboard_exams_recorded') }}</span>
        <div class="w02-metric-row">
          <span class="w02-metric-num tc-num">{{ summary.exam_count }}</span>
          <span class="w02-pill success">
            {{ isEnglish ? `${summary.today_attendance_sessions} roll calls` : `今日点名 ${summary.today_attendance_sessions}` }}
          </span>
        </div>
      </button>
    </section>

    <!-- Stitch W02 12-Col Main Split (8 cols Left + 4 cols Right) -->
    <div class="w02-grid">
      <div class="w02-left">
        <!-- Today's Actionable Tasks -->
        <section class="w02-card">
          <div class="w02-card-head">
            <h2 class="w02-card-title">{{ t('pages.dashboard_today_s_priorities') }}</h2>
            <div class="w02-head-right">
              <el-tag v-if="summary.caller_role === 'viewer'" type="info" size="small">
                {{ t('pages.dashboard_read_only') }}
              </el-tag>
              <span class="w02-count tc-num">
                {{ isEnglish ? `${totalPriorities} pending` : `${totalPriorities} 项待办` }}
              </span>
            </div>
          </div>

          <div class="w02-task-list">
            <!-- Row 1: Roll Call -->
            <div class="w02-task-row">
              <div class="w02-task-main">
                <div class="w02-task-icon primary"><el-icon :size="18"><Checked /></el-icon></div>
                <div>
                  <div class="w02-task-title-line">
                    <span class="w02-task-title">{{ t('pages.dashboard_classroom_roll_call') }} · {{ activeClassName }}</span>
                    <span class="w02-pill" :class="summary.today_attendance_sessions > 0 ? 'success' : 'warning'">
                      {{ summary.today_attendance_sessions > 0 ? t('pages.dashboard_completed') : t('pages.dashboard_pending_2') }}
                    </span>
                  </div>
                  <p class="w02-task-desc">
                    {{
                      isEnglish
                        ? `${summary.student_count} students enrolled · approved leaves auto-linked`
                        : `共 ${summary.student_count} 名学生，已批准请假将自动带入点名表`
                    }}
                  </p>
                </div>
              </div>
              <el-button type="primary" size="small" @click="router.push('/attendance')">
                {{ t('pages.dashboard_roll_call') }}
              </el-button>
            </div>

            <!-- Row 2: AI Grading Review -->
            <div class="w02-task-row">
              <div class="w02-task-main">
                <div class="w02-task-icon warning"><el-icon :size="18"><Cpu /></el-icon></div>
                <div>
                  <div class="w02-task-title-line">
                    <span class="w02-task-title">{{ t('pages.dashboard_ai_exam_grading_split') }}</span>
                    <span class="w02-pill info">
                      {{ isEnglish ? `${summary.pending_ai_review_count || 0} pending` : `${summary.pending_ai_review_count || 0} 份待确认` }}
                    </span>
                  </div>
                  <p class="w02-task-desc">
                    {{ t('pages.dashboard_batch_adopt_green_papers') }}
                  </p>
                </div>
              </div>
              <el-button size="small" @click="router.push('/ai-assistant?tab=grading')">
                {{ t('pages.dashboard_review') }}
              </el-button>
            </div>

            <!-- Rows 3+: Pending Leaves -->
            <div v-for="lv in summary.recent_pending_leaves || []" :key="lv.id" class="w02-task-row">
              <div class="w02-task-main">
                <div class="w02-task-icon neutral"><el-icon :size="18"><Calendar /></el-icon></div>
                <div>
                  <div class="w02-task-title-line">
                    <span class="w02-task-title">{{ lv.student_name }} · {{ lv.class_name }}</span>
                    <span class="w02-pill warning">{{ t('pages.student_profile_pending') }}</span>
                    <span class="w02-pill neutral tc-num">{{ formatLeaveDateRange(lv.start_at, lv.end_at) }}</span>
                  </div>
                  <p class="w02-task-desc">{{ lv.reason }}</p>
                </div>
              </div>
              <div v-if="summary.caller_role !== 'viewer'" class="w02-inline-btns">
                <el-button
                  size="small"
                  type="primary"
                  plain
                  :loading="actingLeaveId === lv.id"
                  :disabled="Boolean(actingLeaveId)"
                  @click="onQuickApproveLeave(lv.id)"
                >
                  {{ t('pages.dashboard_approve') }}
                </el-button>
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :loading="actingLeaveId === lv.id"
                  :disabled="Boolean(actingLeaveId)"
                  @click="onQuickRejectLeave(lv.id)"
                >
                  {{ t('pages.attendance_leave_reject_2') }}
                </el-button>
              </div>
            </div>
          </div>
        </section>

        <!-- Teaching Overview Summary Cards (same-context cards, no mixed-unit chart) -->
        <DashboardOverviewCard :summary="summary" :active-class-name="activeClassName" />
      </div>

      <!-- Right 4 Cols: My Classes + Today's Schedule -->
      <aside class="w02-right">
        <section class="w02-card">
          <div class="w02-card-head">
            <h2 class="w02-card-title">{{ t('pages.dashboard_my_classes') }}</h2>
            <el-button link type="primary" size="small" @click="router.push('/classes')">
              {{ t('pages.dashboard_manage') }}
            </el-button>
          </div>
          <div v-if="classroom.classes.length === 0" class="w02-empty">
            <span>{{ t('pages.dashboard_no_classes_yet') }}</span>
            <el-button type="primary" size="small" @click="router.push('/classes')">
              {{ t('pages.dashboard_create_class') }}
            </el-button>
          </div>
          <div v-else class="w02-class-list">
            <button
              v-for="c in classroom.classes"
              :key="c.id"
              type="button"
              class="w02-class-card"
              :class="{ active: c.id === classroom.activeClassId }"
              @click="selectClass(c.id)"
            >
              <div>
                <div class="w02-class-name">{{ c.name }}</div>
                <div class="w02-class-meta">{{ localizeGradeLevel(c.grade_level) || t('pages.dashboard_homeroom') }}</div>
              </div>
              <span class="w02-class-tag">
                {{ c.id === classroom.activeClassId ? t('pages.dashboard_current') : t('pages.dashboard_select') }}
              </span>
            </button>
          </div>
        </section>

        <section class="w02-card">
          <div class="w02-card-head">
            <h2 class="w02-card-title">{{ t('pages.dashboard_today_s_schedule') }}</h2>
            <el-button link type="primary" size="small" @click="router.push('/schedule-seats')">
              {{ t('pages.dashboard_weekly') }}
            </el-button>
          </div>
          <div v-if="!(summary.today_schedules?.length)" class="w02-empty">
            <span>{{ t('pages.dashboard_no_classes_scheduled_today') }}</span>
          </div>
          <div v-else class="w02-sched-list">
            <div v-for="s in summary.today_schedules" :key="s.id" class="w02-sched-row">
              <div class="w02-sched-left">
                <span class="w02-period tc-num">{{ isEnglish ? `P${s.period}` : `第${s.period}节` }}</span>
                <span class="w02-sched-subj">{{ localizeSubject(s.subject) }}</span>
                <span class="w02-sched-cls">{{ s.class_name }}</span>
              </div>
              <span v-if="s.room" class="w02-pill neutral">{{ s.room }}</span>
            </div>
          </div>
          <el-button type="primary" class="w02-full-btn" @click="router.push('/attendance')">
            {{ t('pages.dashboard_open_roll_call_students', { p0: summary.student_count }) }}
          </el-button>
        </section>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.w02-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.w02-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.w02-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: var(--tc-text-primary);
  letter-spacing: -0.02em;
}
.w02-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.w02-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.w02-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.w02-metric-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: 10px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.15s ease;
}
.w02-metric-card.clickable {
  width: 100%;
  text-align: left;
  font: inherit;
  cursor: pointer;
}
.w02-metric-card.clickable:hover,
.w02-metric-card.clickable:focus-visible {
  border-color: var(--tc-brand-primary);
  outline: none;
}
.w02-metric-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--tc-text-secondary);
}
.w02-metric-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.w02-metric-num {
  font-size: 26px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--tc-text-primary);
}
.w02-metric-num.primary {
  color: var(--tc-brand-primary);
}
.w02-grid {
  display: grid;
  grid-template-columns: minmax(0, 8fr) minmax(0, 4fr);
  gap: 20px;
  align-items: start;
}
.w02-left,
.w02-right {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.w02-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: 10px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.w02-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--tc-border-default);
}
.w02-card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--tc-text-primary);
}
.w02-head-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.w02-count {
  font-size: 12px;
  color: var(--tc-text-muted);
}
.w02-task-list {
  display: flex;
  flex-direction: column;
}
.w02-task-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px solid var(--tc-border-default);
}
.w02-task-row:last-child {
  border-bottom: none;
  padding-bottom: 2px;
}
.w02-task-main {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  flex: 1;
  min-width: 220px;
}
.w02-task-icon {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.w02-task-icon.primary {
  background: var(--tc-brand-primary-container, #dde1ff);
  color: var(--tc-brand-on-primary-container, #001453);
}
.w02-task-icon.warning {
  background: #ffedc2;
  color: #382000;
}
.w02-task-icon.neutral {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
}
.w02-task-title-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.w02-task-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w02-task-desc {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.w02-inline-btns {
  display: flex;
  gap: 6px;
}
.w02-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.w02-pill.success {
  background: #d3f3d8;
  color: #063614;
}
.w02-pill.warning {
  background: #ffedc2;
  color: #382000;
}
.w02-pill.info {
  background: #d3e3fd;
  color: #041e49;
}
.w02-pill.neutral {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
}
html.dark .w02-task-icon.primary {
  background: rgba(182, 196, 255, 0.16);
  color: #b6c4ff;
}
html.dark .w02-task-icon.warning {
  background: rgba(251, 191, 36, 0.16);
  color: #fcd34d;
}
html.dark .w02-pill.success {
  background: rgba(21, 128, 61, 0.24);
  color: #86efac;
}
html.dark .w02-pill.warning {
  background: rgba(180, 83, 9, 0.26);
  color: #fde68a;
}
html.dark .w02-pill.info {
  background: rgba(59, 130, 246, 0.22);
  color: #93c5fd;
}
.w02-class-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.w02-class-card {
  width: 100%;
  text-align: left;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-bg);
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
}
.w02-class-card.active {
  border: 2px solid var(--tc-brand-primary);
  background: var(--tc-brand-soft);
}
.w02-class-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w02-class-meta {
  font-size: 12px;
  color: var(--tc-text-secondary);
  margin-top: 2px;
}
.w02-class-tag {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-brand-primary);
}
.w02-sched-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.w02-sched-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid var(--tc-border-default);
  font-size: 13px;
}
.w02-sched-row:last-child {
  border-bottom: none;
}
.w02-sched-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.w02-period {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-muted);
}
.w02-sched-subj {
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w02-sched-cls {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.w02-full-btn {
  width: 100%;
  margin-top: 4px;
}
.w02-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 16px 0;
  font-size: 13px;
  color: var(--tc-text-muted);
}
@media (max-width: 1024px) {
  .w02-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .w02-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 600px) {
  .w02-metrics {
    grid-template-columns: 1fr;
  }
}
</style>
