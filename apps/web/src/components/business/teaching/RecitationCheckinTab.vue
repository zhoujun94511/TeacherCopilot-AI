<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import {
  coreBusinessApi,
  type RecitationRecordItem,
  type RecitationStatus,
  type RecitationTaskItem,
  type StudentItem
} from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useFeedbackStore } from '@/stores/feedback'
import { localizeSubject } from '@/utils/displayLabels'
import SubjectSelect from '@/components/forms/SubjectSelect.vue'

const props = defineProps<{
  classId: string
  students: StudentItem[]
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

const tasks = ref<RecitationTaskItem[]>([])
const activeTaskId = ref('')
const records = ref<RecitationRecordItem[]>([])
const loadingTasks = ref(false)
const loadingRecords = ref(false)
const creating = ref(false)
const updatingKeys = ref<Set<string>>(new Set())
const remarks = reactive<Record<string, string>>({})

function isRowUpdating(studentId: string): boolean {
  return updatingKeys.value.has(`${activeTaskId.value}:${studentId}`)
}

const form = reactive({
  title: '',
  subject: '语文',
  content: ''
})

let tasksSeq = 0
let recordsSeq = 0
const studentSaveSeq = new Map<string, number>()
const studentSaveChains = new Map<string, Promise<void>>()
const remarkBlurTimers = new Map<string, ReturnType<typeof setTimeout>>()

function cancelRemarkTimer(saveKey: string) {
  const timer = remarkBlurTimers.get(saveKey)
  if (timer !== undefined) {
    clearTimeout(timer)
    remarkBlurTimers.delete(saveKey)
  }
}

function clearAllRemarkTimers() {
  for (const timer of remarkBlurTimers.values()) {
    clearTimeout(timer)
  }
  remarkBlurTimers.clear()
}

function enqueueStudentSave(saveKey: string, task: () => Promise<void>): Promise<void> {
  const prev = studentSaveChains.get(saveKey) ?? Promise.resolve()
  const next = prev.catch(() => {}).then(task)
  studentSaveChains.set(saveKey, next)
  void next.finally(() => {
    if (studentSaveChains.get(saveKey) === next) {
      studentSaveChains.delete(saveKey)
    }
  })
  return next
}

const activeTask = computed(() => tasks.value.find((item) => item.id === activeTaskId.value) || null)

const recordByStudent = computed(() => {
  const map = new Map<string, RecitationRecordItem>()
  for (const r of records.value) {
    map.set(r.student_id, r)
  }
  return map
})

const studentRows = computed(() =>
  props.students.map((s) => {
    const rec = recordByStudent.value.get(s.id)
    return {
      student_id: s.id,
      student_no: s.student_no,
      student_name: s.name,
      status: (rec?.status || 'pending') as RecitationStatus,
      remark: remarks[s.id] ?? rec?.remark ?? ''
    }
  })
)

const statusCounts = computed(() => {
  let passed = 0
  let needsRetry = 0
  let pending = 0
  for (const row of studentRows.value) {
    if (row.status === 'passed') passed += 1
    else if (row.status === 'needs_retry') needsRetry += 1
    else pending += 1
  }
  return { passed, needsRetry, pending }
})

function statusLabel(st: RecitationStatus): string {
  if (st === 'passed') return t('recitation.statusPassed')
  if (st === 'needs_retry') return t('recitation.statusNeedsRetry')
  return t('recitation.statusPending')
}

async function loadTasks(preferredTaskId?: string) {
  const seq = ++tasksSeq
  const cid = props.classId
  if (!cid) {
    tasks.value = []
    activeTaskId.value = ''
    records.value = []
    loadingTasks.value = false
    return
  }
  loadingTasks.value = true
  try {
    const list = await coreBusinessApi.listRecitations(cid)
    if (seq !== tasksSeq || props.classId !== cid) return
    tasks.value = list
    if (preferredTaskId && list.some((item) => item.id === preferredTaskId)) {
      activeTaskId.value = preferredTaskId
    } else if (!activeTaskId.value || !list.some((item) => item.id === activeTaskId.value)) {
      activeTaskId.value = list[0]?.id || ''
    }
  } catch {
    if (seq === tasksSeq) feedback.error(t('pages.action_failed'))
  } finally {
    if (seq === tasksSeq) loadingTasks.value = false
  }
}

async function loadRecords(taskId: string) {
  const seq = ++recordsSeq
  if (!taskId) {
    records.value = []
    loadingRecords.value = false
    return
  }
  loadingRecords.value = true
  try {
    const list = await coreBusinessApi.listRecitationRecords(taskId)
    if (seq !== recordsSeq || activeTaskId.value !== taskId) return
    records.value = list
    for (const k of Object.keys(remarks)) {
      delete remarks[k]
    }
    for (const r of list) {
      remarks[r.student_id] = r.remark || ''
    }
  } catch {
    if (seq === recordsSeq) {
      records.value = []
      feedback.error(t('pages.action_failed'))
    }
  } finally {
    if (seq === recordsSeq) loadingRecords.value = false
  }
}

async function onCreateTask() {
  if (creating.value) return
  const cid = props.classId
  if (!cid) return
  if (!form.title.trim()) {
    feedback.warning(t('recitation.enterTitle'))
    return
  }
  creating.value = true
  try {
    const created = await coreBusinessApi.createRecitation(cid, {
      title: form.title.trim(),
      subject: form.subject || '语文',
      content: form.content.trim() || null
    })
    form.title = ''
    form.content = ''
    feedback.success(t('recitation.taskCreated'))
    if (props.classId === cid) {
      await loadTasks(created.id)
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    creating.value = false
  }
}

function applyLocalRecord(
  studentId: string,
  studentName: string,
  nextStatus: RecitationStatus,
  remarkVal: string | null
) {
  const idx = records.value.findIndex((r) => r.student_id === studentId)
  if (idx >= 0) {
    records.value[idx] = { ...records.value[idx], status: nextStatus, remark: remarkVal }
  } else {
    records.value.push({
      id: `local-${studentId}`,
      student_id: studentId,
      student_name: studentName,
      student_no: props.students.find((s) => s.id === studentId)?.student_no || null,
      status: nextStatus,
      remark: remarkVal,
      completed_at: nextStatus === 'passed' ? new Date().toISOString() : null
    })
  }
}

async function onUpdateStatus(studentId: string, studentName: string, nextStatus: RecitationStatus) {
  const cid = props.classId
  const taskId = activeTaskId.value
  const saveKey = `${taskId}:${studentId}`
  if (!cid || !taskId || updatingKeys.value.has(saveKey)) return
  cancelRemarkTimer(saveKey)
  const seq = (studentSaveSeq.get(saveKey) || 0) + 1
  studentSaveSeq.set(saveKey, seq)
  const nextSet = new Set(updatingKeys.value)
  nextSet.add(saveKey)
  updatingKeys.value = nextSet
  try {
    await enqueueStudentSave(saveKey, async () => {
      if (activeTaskId.value !== taskId || props.classId !== cid) return
      if (studentSaveSeq.get(saveKey) !== seq) return
      const remarkVal = (remarks[studentId] || '').trim() || null
      await coreBusinessApi.updateRecitationRecord(taskId, {
        student_id: studentId,
        status: nextStatus,
        remark: remarkVal
      })
      if (activeTaskId.value !== taskId || props.classId !== cid) return
      if (studentSaveSeq.get(saveKey) !== seq) return
      applyLocalRecord(studentId, studentName, nextStatus, remarkVal)
      feedback.success(t('recitation.statusUpdated', { name: studentName, status: statusLabel(nextStatus) }))
    })
  } catch (err: unknown) {
    if (activeTaskId.value !== taskId || props.classId !== cid) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    const cleaned = new Set(updatingKeys.value)
    cleaned.delete(saveKey)
    updatingKeys.value = cleaned
  }
}

function onSaveRemark(studentId: string, studentName: string) {
  const cid = props.classId
  const taskId = activeTaskId.value
  if (!cid || !taskId) return
  const saveKey = `${taskId}:${studentId}`
  cancelRemarkTimer(saveKey)
  const timer = setTimeout(() => {
    remarkBlurTimers.delete(saveKey)
    void enqueueStudentSave(saveKey, async () => {
      if (activeTaskId.value !== taskId || props.classId !== cid) return
      const savedRec = recordByStudent.value.get(studentId)
      const nextRemark = (remarks[studentId] || '').trim()
      const savedRemark = (savedRec?.remark || '').trim()
      if (nextRemark === savedRemark) return

      const seq = (studentSaveSeq.get(saveKey) || 0) + 1
      studentSaveSeq.set(saveKey, seq)
      const currentStatus = (savedRec?.status || 'pending') as RecitationStatus
      const remarkVal = nextRemark || null
      try {
        await coreBusinessApi.updateRecitationRecord(taskId, {
          student_id: studentId,
          status: currentStatus,
          remark: remarkVal
        })
        if (activeTaskId.value !== taskId || props.classId !== cid) return
        if (studentSaveSeq.get(saveKey) !== seq) return
        applyLocalRecord(studentId, studentName, currentStatus, remarkVal)
      } catch (err: unknown) {
        if (activeTaskId.value !== taskId || props.classId !== cid) return
        if (studentSaveSeq.get(saveKey) !== seq) return
        const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
        feedback.error(msg || t('pages.action_failed'))
      }
    })
  }, 120)
  remarkBlurTimers.set(saveKey, timer)
}

watch(
  () => props.classId,
  () => {
    clearAllRemarkTimers()
    activeTaskId.value = ''
    records.value = []
    void loadTasks()
  },
  { immediate: true }
)

watch(activeTaskId, (tid) => {
  clearAllRemarkTimers()
  void loadRecords(tid)
})

onBeforeUnmount(() => {
  clearAllRemarkTimers()
})
</script>

<template>
  <div class="rec-wrap">
    <div class="rec-toolbar-card">
      <div class="rec-form-row">
        <el-input
          v-model="form.title"
          :placeholder="t('recitation.taskTitlePlaceholder')"
          style="width: 280px"
          maxlength="120"
        />
        <SubjectSelect v-model="form.subject" />
        <el-button
          type="primary"
          :loading="creating"
          :disabled="!classId || creating"
          @click="onCreateTask"
        >
          {{ t('recitation.createTask') }}
        </el-button>
      </div>
      <el-input
        v-model="form.content"
        type="textarea"
        :rows="2"
        :placeholder="t('recitation.contentPlaceholder')"
      />
    </div>

    <el-empty v-if="!classId" :description="t('pages.attendance_leave_create_a_class_first')" :image-size="60" />

    <template v-else>
      <div class="rec-selector-bar" v-loading="loadingTasks">
        <el-select
          v-model="activeTaskId"
          :placeholder="t('recitation.selectTask')"
          style="width: 300px"
          :disabled="tasks.length === 0"
        >
          <el-option
            v-for="task in tasks"
            :key="task.id"
            :value="task.id"
            :label="`${task.title} (${localizeSubject(task.subject)})`"
          />
        </el-select>
        <div v-if="activeTask" class="rec-summary-pills">
          <el-tag type="success" size="small">{{ t('recitation.summaryPassed', { count: statusCounts.passed }) }}</el-tag>
          <el-tag type="warning" size="small">{{ t('recitation.summaryRetry', { count: statusCounts.needsRetry }) }}</el-tag>
          <el-tag type="info" size="small">{{ t('recitation.summaryPending', { count: statusCounts.pending }) }}</el-tag>
        </div>
      </div>

      <p v-if="activeTask?.content" class="rec-task-content">{{ activeTask.content }}</p>

      <div class="rec-table-card" v-loading="loadingRecords">
        <el-empty v-if="tasks.length === 0" :description="t('recitation.noTasks')" :image-size="60" />
        <el-empty v-else-if="students.length === 0" :description="t('recitation.noStudents')" :image-size="60" />
        <el-table v-else :data="studentRows" stripe size="small">
          <el-table-column prop="student_no" :label="t('pages.student_profile_id')" width="110">
            <template #default="{ row }">
              <span class="tc-num">{{ row.student_no || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="student_name" :label="t('pages.grades_student')" width="130" />
          <el-table-column :label="t('pages.student_profile_status')" min-width="260">
            <template #default="{ row }">
              <el-radio-group
                :model-value="row.status"
                size="small"
                :disabled="isRowUpdating(row.student_id)"
                @update:model-value="(val: string | number | boolean | undefined) => onUpdateStatus(row.student_id, row.student_name, String(val) as RecitationStatus)"
              >
                <el-radio-button value="pending">{{ t('recitation.statusPending') }}</el-radio-button>
                <el-radio-button value="passed">{{ t('recitation.statusPassed') }}</el-radio-button>
                <el-radio-button value="needs_retry">{{ t('recitation.statusNeedsRetry') }}</el-radio-button>
              </el-radio-group>
            </template>
          </el-table-column>
          <el-table-column :label="t('pages.classes_students_notes')" min-width="200">
            <template #default="{ row }">
              <el-input
                v-model="remarks[row.student_id]"
                size="small"
                :placeholder="t('recitation.remarkPlaceholder')"
                :disabled="isRowUpdating(row.student_id)"
                @blur="onSaveRemark(row.student_id, row.student_name)"
              />
            </template>
          </el-table-column>
        </el-table>
      </div>
    </template>
  </div>
</template>

<style scoped>
.rec-wrap {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.rec-toolbar-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.rec-form-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.rec-selector-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.rec-summary-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.rec-task-content {
  margin: 0;
  padding: 10px 14px;
  border-radius: var(--tc-radius-md);
  background: var(--tc-surface-subtle);
  border: 1px solid var(--tc-border-default);
  font-size: 13px;
  color: var(--tc-text-secondary);
  white-space: pre-wrap;
}
.rec-table-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
</style>
