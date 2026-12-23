<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import type { DashboardSummary } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'

const props = defineProps<{
  summary: DashboardSummary
  activeClassName: string
}>()

const router = useRouter()
const { t } = useI18n()

const overviewItems = computed(() => [
  {
    key: 'rollcall',
    label: t('ux.overviewRollCallStatus'),
    value:
      props.summary.today_attendance_sessions > 0
        ? t('pages.dashboard_completed')
        : t('pages.dashboard_pending_2'),
    desc:
      props.summary.today_attendance_sessions > 0
        ? t('ux.overviewRollCallDone', { count: props.summary.today_attendance_sessions })
        : t('ux.overviewRollCallPending'),
    tone: props.summary.today_attendance_sessions > 0 ? 'success' : 'warning',
    path: '/attendance'
  },
  {
    key: 'grading',
    label: t('ux.overviewAiQueue'),
    value: String(props.summary.pending_ai_review_count || 0),
    desc: t('ux.overviewAiQueueDesc'),
    tone: (props.summary.pending_ai_review_count || 0) > 0 ? 'info' : 'neutral',
    path: '/ai-assistant?tab=grading'
  },
  {
    key: 'leaves',
    label: t('ux.overviewLeaves'),
    value: String(props.summary.pending_leaves || 0),
    desc: t('ux.overviewLeavesDesc'),
    tone: props.summary.pending_leaves > 0 ? 'warning' : 'neutral',
    path: '/attendance?tab=leave'
  },
  {
    key: 'exams',
    label: t('ux.overviewExams'),
    value: String(props.summary.exam_count || 0),
    desc: t('ux.overviewExamsDesc'),
    tone: 'neutral',
    path: '/grades'
  },
  {
    key: 'lessons',
    label: t('ux.overviewTodayLessons'),
    value: String(props.summary.today_schedules?.length || 0),
    desc: t('ux.overviewTodayLessonsDesc'),
    tone: 'neutral',
    path: '/schedule-seats'
  }
])
</script>

<template>
  <section class="w02-card">
    <div class="w02-card-head">
      <h2 class="w02-card-title">{{ t('pages.dashboard_workspace_overview') }}</h2>
      <span class="w02-count">{{ activeClassName }}</span>
    </div>
    <div class="w02-overview-grid">
      <button
        v-for="item in overviewItems"
        :key="item.key"
        type="button"
        class="w02-overview-tile"
        @click="router.push(item.path)"
      >
        <div class="w02-overview-top">
          <span class="w02-overview-label">{{ item.label }}</span>
          <span class="w02-pill" :class="item.tone">{{ item.value }}</span>
        </div>
        <p class="w02-overview-desc">{{ item.desc }}</p>
      </button>
    </div>
  </section>
</template>

<style scoped>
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
.w02-count {
  font-size: 12px;
  color: var(--tc-text-muted);
}
.w02-overview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
}
.w02-overview-tile {
  width: 100%;
  text-align: left;
  font: inherit;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-bg);
  display: flex;
  flex-direction: column;
  gap: 6px;
  cursor: pointer;
  transition: border-color 0.15s ease;
}
.w02-overview-tile:hover,
.w02-overview-tile:focus-visible {
  border-color: var(--tc-brand-primary);
  outline: none;
}
.w02-overview-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.w02-overview-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w02-overview-desc {
  margin: 0;
  font-size: 12px;
  color: var(--tc-text-secondary);
  line-height: 1.45;
}
.w02-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.w02-pill.success { background: #d3f3d8; color: #063614; }
.w02-pill.warning { background: #ffedc2; color: #382000; }
.w02-pill.info { background: #d3e3fd; color: #041e49; }
.w02-pill.neutral { background: var(--tc-surface-subtle); color: var(--tc-text-secondary); }
html.dark .w02-pill.success { background: rgba(21, 128, 61, 0.24); color: #86efac; }
html.dark .w02-pill.warning { background: rgba(180, 83, 9, 0.26); color: #fde68a; }
html.dark .w02-pill.info { background: rgba(59, 130, 246, 0.22); color: #93c5fd; }
</style>
