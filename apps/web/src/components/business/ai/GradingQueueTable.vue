<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ClassItem, StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'

export interface GradingTaskRow {
  id: string
  class_id?: string | null
  class_name?: string | null
  task_type: string
  source_type?: 'exam' | 'homework' | string | null
  status: string
  triage_tier?: 'green' | 'yellow' | 'red' | 'completed' | 'processing'
  has_quality_warning?: boolean
  question_count?: number
  model_name: string
  student_name: string | null
  exam_title: string | null
  homework_title?: string | null
  total_score: number | null
  full_score: number | null
  low_confidence_count: number
  error_message: string | null
  adopted_at: string | null
  created_at: string
}

const props = defineProps<{
  tasks: GradingTaskRow[]
  classes: ClassItem[]
  activeClassId: string
  studentsByClass: Record<string, StudentItem[]>
  fallbackStudents: StudentItem[]
  batchAdopting: boolean
  assigningTaskId: string | null
  actingTaskId: string | null
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
  (e: 'review', taskId: string): void
  (e: 'batch-adopt', taskIds: string[]): void
  (e: 'quick-adopt', taskId: string): void
  (e: 'assign-student', taskId: string, studentId: string): void
  (e: 'retry', taskId: string): void
  (e: 'cancel', taskId: string): void
  (e: 'ensure-class-students', classId: string): void
}>()

const { t } = useI18n()

const scopeFilter = ref<'current' | 'all'>('current')
const sourceFilter = ref<string>('')
const triageFilter = ref<'all' | 'green' | 'flagged' | 'completed'>('all')

const scopedTasks = computed(() => {
  if (scopeFilter.value === 'all' || !props.activeClassId) return props.tasks
  return props.tasks.filter((task) => !task.class_id || task.class_id === props.activeClassId)
})

const sourceTitleOptions = computed(() => {
  const seen = new Set<string>()
  const list: string[] = []
  for (const task of scopedTasks.value) {
    const title = (isHomeworkRow(task) ? task.homework_title : task.exam_title) || task.exam_title || task.homework_title || ''
    if (title && !seen.has(title)) {
      seen.add(title)
      list.push(title)
    }
  }
  return list
})

const sourceFilteredTasks = computed(() => {
  if (!sourceFilter.value) return scopedTasks.value
  return scopedTasks.value.filter((task) => {
    const title = (isHomeworkRow(task) ? task.homework_title : task.exam_title) || task.exam_title || task.homework_title || ''
    return title === sourceFilter.value
  })
})

const greenTasks = computed(() =>
  sourceFilteredTasks.value.filter(
    (task) =>
      Boolean(task.student_name) &&
      (task.triage_tier === 'green' ||
        (!task.triage_tier && task.status === 'review_required' && (task.low_confidence_count || 0) === 0))
  )
)

const flaggedTasks = computed(() =>
  sourceFilteredTasks.value.filter(
    (task) =>
      task.triage_tier === 'yellow' ||
      task.triage_tier === 'red' ||
      (!task.triage_tier && task.status === 'review_required' && (task.low_confidence_count || 0) > 0)
  )
)

const filteredTasks = computed(() => {
  if (triageFilter.value === 'green') return greenTasks.value
  if (triageFilter.value === 'flagged') return flaggedTasks.value
  if (triageFilter.value === 'completed') return sourceFilteredTasks.value.filter((task) => task.status === 'completed')
  return sourceFilteredTasks.value
})

function classNameFor(row: GradingTaskRow): string {
  if (row.class_name) return row.class_name
  if (row.class_id) {
    const found = props.classes.find((c) => c.id === row.class_id)
    if (found) return found.name
    return t('aligned.classBadgeFallback')
  }
  return ''
}

function studentsForRow(row: GradingTaskRow): StudentItem[] {
  if (row.class_id && props.studentsByClass[row.class_id]) {
    return props.studentsByClass[row.class_id]
  }
  if (!row.class_id || row.class_id === props.activeClassId) {
    return props.fallbackStudents
  }
  return []
}

function onDropdownVisible(visible: boolean, row: GradingTaskRow) {
  if (visible && row.class_id && !props.studentsByClass[row.class_id]) {
    emit('ensure-class-students', row.class_id)
  }
}

function isHomeworkRow(row: GradingTaskRow): boolean {
  return row.source_type === 'homework' || row.task_type === 'homework_grading'
}

function taskSourceTitle(row: GradingTaskRow): string {
  if (isHomeworkRow(row)) {
    return row.homework_title || row.exam_title || t('pages.grading_studio_unlinked_exam')
  }
  return row.exam_title || row.homework_title || t('pages.grading_studio_unlinked_exam')
}

function statusMeta(st: string): { label: string; type: 'info' | 'warning' | 'success' | 'danger' } {
  switch (st) {
    case 'queued': return { label: t('pages.grading_studio_queued'), type: 'info' }
    case 'processing': return { label: t('pages.grading_studio_grading'), type: 'warning' }
    case 'review_required': return { label: t('pages.grading_studio_needs_review'), type: 'warning' }
    case 'completed': return { label: t('pages.grading_studio_completed'), type: 'success' }
    case 'failed': return { label: t('pages.grading_studio_failed'), type: 'danger' }
    case 'cancelled': return { label: t('display.statusCancelled'), type: 'info' }
    default: return { label: st, type: 'info' }
  }
}

function triageBadge(row: GradingTaskRow): { label: string; type: 'success' | 'warning' | 'danger' | 'info' } {
  if (row.status === 'completed' || row.triage_tier === 'completed') {
    return { label: t('pages.grading_studio_recorded'), type: 'success' }
  }
  if (row.triage_tier === 'red' || row.status === 'failed') {
    return {
      label: row.status === 'failed' ? t('pages.grading_studio_failed') : t('pages.grading_studio_red_flagged', { p0: row.low_confidence_count }),
      type: 'danger'
    }
  }
  if (row.triage_tier === 'yellow') {
    return { label: t('pages.grading_studio_yellow_flagged', { p0: row.low_confidence_count }), type: 'warning' }
  }
  if (row.triage_tier === 'green') {
    return row.student_name
      ? { label: t('pages.grading_studio_green_ready'), type: 'success' }
      : { label: t('pages.grading_studio_needs_review'), type: 'warning' }
  }
  if (row.status === 'review_required') {
    return row.student_name && (row.low_confidence_count || 0) === 0
      ? { label: t('pages.grading_studio_green_ready'), type: 'success' }
      : { label: t('pages.grading_studio_yellow_flagged', { p0: row.low_confidence_count }), type: 'warning' }
  }
  return statusMeta(row.status)
}
</script>

<template>
  <div class="queue-card">
    <div class="queue-head">
      <div class="queue-title-row">
        <h3>{{ t('pages.grading_studio_grading_queue') }}</h3>
        <el-radio-group v-if="activeClassId" v-model="scopeFilter" size="small">
          <el-radio-button value="current">{{ t('aligned.scopeCurrentClass') }}</el-radio-button>
          <el-radio-button value="all">{{ t('aligned.scopeAllClasses') }} ({{ tasks.length }})</el-radio-button>
        </el-radio-group>
        <el-select
          v-if="sourceTitleOptions.length > 1"
          v-model="sourceFilter"
          size="small"
          clearable
          filterable
          :placeholder="t('ux.filterByExamOrHw')"
          style="width: 200px"
        >
          <el-option value="" :label="t('ux.allExamsAndHws')" />
          <el-option v-for="title in sourceTitleOptions" :key="title" :value="title" :label="title" />
        </el-select>
        <el-radio-group v-model="triageFilter" size="small">
          <el-radio-button value="all">{{ t('pages.grading_studio_all') }} ({{ sourceFilteredTasks.length }})</el-radio-button>
          <el-radio-button value="green">{{ t('pages.grading_studio_green') }} ({{ greenTasks.length }})</el-radio-button>
          <el-radio-button value="flagged">{{ t('pages.grading_studio_flagged') }} ({{ flaggedTasks.length }})</el-radio-button>
          <el-radio-button value="completed">{{ t('pages.grading_studio_done') }}</el-radio-button>
        </el-radio-group>
      </div>
      <div class="queue-actions">
        <el-button
          v-if="greenTasks.length > 0"
          type="success"
          size="small"
          :loading="batchAdopting"
          @click="emit('batch-adopt', greenTasks.map((item) => item.id))"
        >
          {{ t('pages.grading_studio_batch_adopt_green', { p0: greenTasks.length }) }}
        </el-button>
        <el-button size="small" @click="emit('refresh')">{{ t('pages.grading_studio_refresh') }}</el-button>
      </div>
    </div>

    <el-table :data="filteredTasks" stripe>
      <el-table-column :label="t('pages.grading_studio_exam_student')" min-width="240">
        <template #default="{ row }">
          <div class="cell-title-line">
            <el-tag size="small" :type="isHomeworkRow(row) ? 'warning' : 'info'" effect="plain">
              {{ isHomeworkRow(row) ? t('aligned.homeworkTaskLabel') : t('aligned.examTaskLabel') }}
            </el-tag>
            <el-tag v-if="classNameFor(row)" size="small" type="info">{{ classNameFor(row) }}</el-tag>
            <span class="cell-main">{{ taskSourceTitle(row) }}</span>
          </div>
          <div v-if="row.student_name" class="cell-sub">{{ row.student_name }}</div>
          <el-select
            v-else
            size="small"
            filterable
            :model-value="''"
            :disabled="Boolean(assigningTaskId)"
            :loading="assigningTaskId === row.id"
            :placeholder="t('pages.grading_studio_assign_student_placeholder')"
            style="width: 170px; margin-top: 4px"
            @visible-change="(v: boolean) => onDropdownVisible(v, row)"
            @change="(val: string) => emit('assign-student', row.id, val)"
          >
            <el-option
              v-for="s in studentsForRow(row)"
              :key="s.id"
              :value="s.id"
              :label="`${s.name} (${s.student_no || '-'})`"
            />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column prop="model_name" :label="t('pages.grading_studio_model')" width="150" />
      <el-table-column :label="t('pages.grading_studio_triage')" width="160">
        <template #default="{ row }">
          <el-tag :type="triageBadge(row).type" size="small">{{ triageBadge(row).label }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="t('pages.grading_studio_score')" width="140">
        <template #default="{ row }">
          <span v-if="row.total_score !== null" class="tc-num">
            <strong>{{ row.total_score }}</strong> / {{ row.full_score ?? 100 }}
          </span>
          <span v-else class="cell-sub">—</span>
        </template>
      </el-table-column>
      <el-table-column :label="t('pages.grading_studio_actions')" width="230">
        <template #default="{ row }">
          <template v-if="row.status === 'review_required'">
            <el-button
              v-if="row.student_name && (row.triage_tier === 'green' || (!row.triage_tier && row.low_confidence_count === 0))"
              type="success"
              size="small"
              :loading="actingTaskId === row.id"
              :disabled="Boolean(actingTaskId)"
              @click="emit('quick-adopt', row.id)"
            >
              {{ t('pages.grading_studio_adopt') }}
            </el-button>
            <el-button type="primary" size="small" @click="emit('review', row.id)">
              {{ row.low_confidence_count > 0 ? t('pages.grading_studio_review', { p0: row.low_confidence_count }) : t('pages.grading_studio_details') }}
            </el-button>
          </template>
          <el-button v-else link size="small" @click="emit('review', row.id)">{{ t('pages.grading_studio_details') }}</el-button>
          <el-button
            v-if="row.status === 'failed'"
            link
            type="warning"
            size="small"
            :loading="actingTaskId === row.id"
            :disabled="Boolean(actingTaskId)"
            @click="emit('retry', row.id)"
          >
            {{ t('pages.grading_studio_retry') }}
          </el-button>
          <el-button
            v-if="row.status === 'queued' || row.status === 'processing'"
            link
            type="danger"
            size="small"
            :loading="actingTaskId === row.id"
            :disabled="Boolean(actingTaskId)"
            @click="emit('cancel', row.id)"
          >
            {{ t('pages.grading_studio_cancel') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.queue-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px;
}
.queue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 14px;
}
.queue-head h3 {
  margin: 0;
  font-size: 16px;
}
.queue-title-row,
.queue-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.cell-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.cell-main {
  font-weight: 600;
  font-size: 13px;
}
.cell-sub {
  font-size: 12px;
  color: var(--tc-text-muted);
  margin-top: 2px;
}
</style>
