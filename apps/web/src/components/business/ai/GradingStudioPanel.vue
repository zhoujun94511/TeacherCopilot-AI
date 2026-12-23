<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type ExamItem, type StudentItem } from '@/api/modules/coreBusiness'
import type { ProviderItem } from '@/api/modules/aiProviders'
import { useI18n } from '@/i18n'
import { useGradingPolling } from '@/composables/useGradingPolling'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import { useFeedbackStore } from '@/stores/feedback'
import { localizeQualityRecommendation, localizeSubject } from '@/utils/displayLabels'
import type { CompressedImageItem } from '@/utils/imageCompressor'
import ImageUploadCompressor from '@/components/common/ImageUploadCompressor.vue'
import PhotoGuideBanner from '@/components/business/ai/PhotoGuideBanner.vue'
import GradingQueueTable, { type GradingTaskRow } from '@/components/business/ai/GradingQueueTable.vue'

export type { GradingTaskRow }

interface HomeworkOption {
  id: string
  title: string
  subject: string
}

interface QualityCheckResult {
  pass_level: 'good' | 'warn' | 'retake'
  recommendation: string
  elapsed_ms: number
  quality?: { blur_score?: number; shadow_spread?: number; warnings?: string[] }
}

const props = withDefaults(
  defineProps<{
    providers: ProviderItem[]
    tasks: GradingTaskRow[]
    active?: boolean
    refreshTasks?: (force?: boolean) => Promise<boolean>
  }>(),
  { active: true }
)

const emit = defineEmits<{
  (e: 'refresh'): void
  (e: 'review', taskId: string): void
  (e: 'open-providers'): void
}>()

const auth = useAuthStore()
const classroom = useClassroomStore()
const feedback = useFeedbackStore()
const { t } = useI18n()

const sourceType = ref<'exam' | 'homework'>('exam')
const exams = ref<ExamItem[]>([])
const homeworks = ref<HomeworkOption[]>([])
const students = ref<StudentItem[]>([])
const studentsByClass = ref<Record<string, StudentItem[]>>({})
const selectedExamId = ref('')
const selectedHomeworkId = ref('')
const selectedStudentId = ref('')
const selectedProviderId = ref('')
const answerKey = ref('')
const uploadedFileId = ref('')
const uploadedFilename = ref('')
const uploading = ref(false)
const batchUploading = ref(false)
const batchProgress = ref({ done: 0, total: 0 })
const submitting = ref(false)
const batchAdopting = ref(false)
const assigningTaskId = ref<string | null>(null)
const actingTaskId = ref<string | null>(null)
const singleCompressorRef = ref<InstanceType<typeof ImageUploadCompressor> | null>(null)
const batchCompressorRef = ref<InstanceType<typeof ImageUploadCompressor> | null>(null)

let isUnmounted = false
let uploadSeq = 0
let batchUploadSeq = 0
let classLoadSeq = 0
let singleUploadAbort: AbortController | null = null
let batchUploadAbort: AbortController | null = null

function isVisionProvider(p: ProviderItem): boolean {
  return Boolean(p.capabilities?.vision)
}

const selectedProvider = computed(() => props.providers.find((p) => p.id === selectedProviderId.value) || null)
const selectedTextOnlyWithImage = computed(
  () => Boolean(uploadedFileId.value && selectedProvider.value && !isVisionProvider(selectedProvider.value))
)

const hasInFlightTasks = computed(() =>
  props.tasks.some((task) => task.status === 'queued' || task.status === 'processing')
)

const { resetPollBackoff } = useGradingPolling({
  active: computed(() => props.active),
  hasInFlightTasks,
  refresh: async (force = false) => {
    if (props.refreshTasks) return props.refreshTasks(force)
    emit('refresh')
    return true
  }
})

async function triggerTaskRefresh(force = true, resetBackoff = false) {
  if (resetBackoff) resetPollBackoff()
  if (props.refreshTasks) {
    await props.refreshTasks(force)
  } else {
    emit('refresh')
  }
  if (resetBackoff) resetPollBackoff()
}

function abortSingleUpload() {
  if (singleUploadAbort) {
    singleUploadAbort.abort()
    singleUploadAbort = null
  }
}

function abortBatchUpload() {
  if (batchUploadAbort) {
    batchUploadAbort.abort()
    batchUploadAbort = null
  }
}

const batchButtonLabel = computed(() =>
  batchUploading.value
    ? t('pages.grading_studio_batch_uploading', { p0: batchProgress.value.done, p1: batchProgress.value.total })
    : t('pages.grading_studio_batch_upload')
)

const singleUploadLabel = computed(() =>
  uploading.value
    ? t('pages.grading_studio_uploading_checking_quality')
    : t('pages.grading_studio_upload_exam_photo_jpg')
)

async function ensureClassStudents(classId: string) {
  if (!classId || studentsByClass.value[classId]) return
  try {
    const list = await coreBusinessApi.listStudents(classId)
    if (!isUnmounted) {
      studentsByClass.value = { ...studentsByClass.value, [classId]: list }
    }
  } catch {
    // ignore transient lookup failure
  }
}

async function loadClassContext() {
  const seq = ++classLoadSeq
  const cid = classroom.activeClassId
  if (!cid) {
    exams.value = []
    homeworks.value = []
    students.value = []
    return
  }
  try {
    const [exList, stuList, hwResp] = await Promise.all([
      coreBusinessApi.listExams(cid),
      coreBusinessApi.listStudents(cid),
      httpClient
        .get<ApiEnvelope<{ items: HomeworkOption[] }>>(`/classes/${cid}/homeworks`)
        .then((r) => r.data.data.items || [])
        .catch(() => [] as HomeworkOption[])
    ])
    if (seq !== classLoadSeq || classroom.activeClassId !== cid) return
    exams.value = exList
    homeworks.value = hwResp
    students.value = stuList
    studentsByClass.value = { ...studentsByClass.value, [cid]: stuList }
    if (!selectedExamId.value && exList.length > 0) selectedExamId.value = exList[0].id
    if (!selectedHomeworkId.value && hwResp.length > 0) selectedHomeworkId.value = hwResp[0].id
    if (!selectedStudentId.value && stuList.length > 0) selectedStudentId.value = stuList[0].id
  } catch {
    if (seq === classLoadSeq) feedback.error(t('pages.action_failed'))
  }
}

function onClearSingleImage() {
  uploadSeq += 1
  abortSingleUpload()
  uploading.value = false
  uploadedFileId.value = ''
  uploadedFilename.value = ''
}

function onCompressorError(message: string) {
  feedback.warning(message)
}

async function onCompressedSingleSelected(items: CompressedImageItem[]) {
  const item = items[0]
  if (!item || uploading.value) return
  abortSingleUpload()
  const controller = new AbortController()
  singleUploadAbort = controller
  const seq = ++uploadSeq
  uploading.value = true
  try {
    const fd = new FormData()
    fd.append('file', item.file)
    const r = await httpClient.post<ApiEnvelope<{ id: string; original_filename: string }>>('/files/upload', fd, {
      signal: controller.signal
    })
    if (isUnmounted || seq !== uploadSeq || controller.signal.aborted) return
    uploadedFileId.value = r.data.data.id
    uploadedFilename.value = r.data.data.original_filename || item.file.name
    try {
      const qc = await httpClient.post<ApiEnvelope<QualityCheckResult>>(
        '/ai/grading/quality-check',
        { file_id: uploadedFileId.value },
        { signal: controller.signal }
      )
      if (isUnmounted || seq !== uploadSeq || controller.signal.aborted) return
      const level = qc.data.data.pass_level
      const recText = localizeQualityRecommendation(qc.data.data.recommendation, level)
      if (level === 'retake') {
        feedback.warning(recText, {
          title: t('pages.grading_studio_retake_recommended'),
          actionLabel: t('pages.grading_studio_replace'),
          onAction: () => {
            if (!uploading.value) singleCompressorRef.value?.triggerPick()
          }
        })
      } else if (level === 'warn') {
        feedback.warning(recText, { title: t('pages.grading_studio_mild_shadow_warning') })
      } else {
        feedback.success(t('pages.grading_studio_uploaded_quality_checked_ms', { p0: qc.data.data.elapsed_ms }), {
          title: t('pages.grading_studio_quality_passed')
        })
      }
    } catch (qcErr: unknown) {
      if (!isUnmounted && seq === uploadSeq && !controller.signal.aborted && !axios.isCancel(qcErr)) {
        feedback.success(t('pages.grading_studio_uploaded', { p0: uploadedFilename.value }))
      }
    }
  } catch (err: unknown) {
    if (isUnmounted || seq !== uploadSeq || controller.signal.aborted || axios.isCancel(err)) return
    onClearSingleImage()
    singleCompressorRef.value?.clear(false)
    feedback.error(t('pages.grading_studio_upload_failed_png_jpg'))
  } finally {
    if (singleUploadAbort === controller) singleUploadAbort = null
    if (seq === uploadSeq) uploading.value = false
  }
}

function matchStudentByFilename(filename: string, list: StudentItem[]): StudentItem | null {
  const norm = (filename || '').trim()
  if (!norm) return null
  const byNo = [...list].sort((a, b) => (b.student_no || '').length - (a.student_no || '').length)
  for (const s of byNo) {
    const sno = (s.student_no || '').trim()
    if (sno && norm.includes(sno)) return s
  }
  const byName = [...list].sort((a, b) => b.name.length - a.name.length)
  for (const s of byName) {
    if (s.name && s.name.length >= 2 && norm.includes(s.name)) return s
  }
  return null
}

async function onCompressedBatchSelected(items: CompressedImageItem[]) {
  const isHw = sourceType.value === 'homework'
  const limit = isHw ? 30 : 60
  const files = items.map((it) => it.file).slice(0, limit)
  if (files.length === 0 || batchUploading.value) return
  if (selectedProvider.value && !isVisionProvider(selectedProvider.value)) {
    feedback.warning(t('aligned.textOnlyImageWarning'))
    batchCompressorRef.value?.clear(false)
    return
  }
  const targetClassId = classroom.activeClassId
  const targetSourceId = isHw ? selectedHomeworkId.value : selectedExamId.value
  const targetProviderId = selectedProviderId.value || null
  const targetAnswerKey = answerKey.value.trim()
  if (!targetClassId || !targetSourceId) {
    feedback.warning(isHw ? t('ux.selectHomeworkFirst') : t('pages.grading_studio_select_exam_first'))
    batchCompressorRef.value?.clear(false)
    return
  }
  abortBatchUpload()
  const controller = new AbortController()
  batchUploadAbort = controller
  const seq = ++batchUploadSeq
  batchUploading.value = true
  batchProgress.value = { done: 0, total: files.length }
  try {
    const uploadedFiles: Array<{ id: string; filename: string }> = []
    let failedCount = 0
    const CONCURRENCY = 4
    let cursor = 0
    const workers = Array.from({ length: Math.min(CONCURRENCY, files.length) }, async () => {
      while (cursor < files.length && !isUnmounted && seq === batchUploadSeq && !controller.signal.aborted) {
        const file = files[cursor++]
        try {
          const fd = new FormData()
          fd.append('file', file)
          const r = await httpClient.post<ApiEnvelope<{ id: string; original_filename?: string }>>('/files/upload', fd, {
            timeout: 60000,
            signal: controller.signal
          })
          if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted) return
          uploadedFiles.push({ id: r.data.data.id, filename: r.data.data.original_filename || file.name })
        } catch (err: unknown) {
          if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted || axios.isCancel(err)) return
          failedCount += 1
        }
        if (!isUnmounted && seq === batchUploadSeq) {
          batchProgress.value = { done: uploadedFiles.length + failedCount, total: files.length }
        }
      }
    })
    await Promise.all(workers)
    if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted) return
    if (uploadedFiles.length === 0) {
      feedback.error(t('pages.grading_studio_upload_failed_png_jpg'))
      return
    }
    if (!isHw) {
      const res = await httpClient.post<
        ApiEnvelope<{ created_count: number; matched_count: number; unmatched_count: number }>
      >(
        '/ai/tasks/batch-create',
        {
          class_id: targetClassId,
          exam_id: targetSourceId,
          file_ids: uploadedFiles.map((f) => f.id),
          provider_id: targetProviderId,
          answer_key: targetAnswerKey
        },
        { timeout: 120000, signal: controller.signal }
      )
      if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted) return
      const d = res.data.data
      feedback.success(
        t('pages.grading_studio_batch_submitted', { p0: d.created_count, p1: d.matched_count, p2: d.unmatched_count })
      )
    } else {
      let createdCount = 0
      let matchedCount = 0
      for (const item of uploadedFiles) {
        if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted) return
        const matchedStu = matchStudentByFilename(item.filename, students.value)
        try {
          await httpClient.post(
            '/ai/tasks',
            {
              class_id: targetClassId,
              task_type: 'homework_grading',
              source_type: 'homework',
              source_id: targetSourceId,
              student_id: matchedStu?.id || null,
              provider_id: targetProviderId,
              image_filenames: [item.filename],
              input_payload: {
                file_id: item.id,
                answer_key: targetAnswerKey || undefined
              }
            },
            { signal: controller.signal }
          )
          createdCount += 1
          if (matchedStu) matchedCount += 1
        } catch (err: unknown) {
          if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted || axios.isCancel(err)) return
          failedCount += 1
        }
      }
      if (createdCount > 0) {
        feedback.success(
          t('ux.batchHomeworkSubmitted', {
            count: createdCount,
            matched: matchedCount,
            unmatched: createdCount - matchedCount
          })
        )
      }
    }
    if (failedCount > 0) feedback.warning(t('pages.grading_studio_upload_failed_png_jpg'))
    void triggerTaskRefresh(true, true)
  } catch (err: unknown) {
    if (isUnmounted || seq !== batchUploadSeq || controller.signal.aborted || axios.isCancel(err)) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.grading_studio_submit_failed'))
  } finally {
    if (batchUploadAbort === controller) batchUploadAbort = null
    if (seq === batchUploadSeq) {
      batchUploading.value = false
      batchCompressorRef.value?.clear(false)
    }
  }
}

async function onSubmitGrading() {
  if (submitting.value || uploading.value) return
  if (selectedTextOnlyWithImage.value) {
    feedback.warning(t('aligned.textOnlyImageWarning'))
    return
  }
  const targetClassId = classroom.activeClassId
  const targetSourceId = sourceType.value === 'homework' ? selectedHomeworkId.value : selectedExamId.value
  const targetStudentId = selectedStudentId.value
  if (!targetClassId || !targetSourceId || !targetStudentId) {
    feedback.warning(
      sourceType.value === 'homework'
        ? t('aligned.selectHomeworkAndStudent')
        : t('pages.grading_studio_select_exam_and_student')
    )
    return
  }
  if (!uploadedFileId.value && !answerKey.value.trim()) {
    feedback.warning(t('pages.grading_studio_upload_an_exam_photo'))
    return
  }
  submitting.value = true
  try {
    await httpClient.post('/ai/tasks', {
      class_id: targetClassId,
      task_type: sourceType.value === 'homework' ? 'homework_grading' : 'exam_grading',
      source_type: sourceType.value,
      source_id: targetSourceId,
      student_id: targetStudentId,
      provider_id: selectedProviderId.value || null,
      image_filenames: uploadedFilename.value ? [uploadedFilename.value] : [],
      input_payload: {
        file_id: uploadedFileId.value || undefined,
        answer_key: answerKey.value.trim() || undefined
      }
    })
    feedback.success(t('pages.grading_studio_grading_task_submitted'))
    if (classroom.activeClassId === targetClassId) {
      onClearSingleImage()
      singleCompressorRef.value?.clear(false)
    }
    void triggerTaskRefresh(true, true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.grading_studio_submit_failed'))
  } finally {
    submitting.value = false
  }
}

async function onAssignStudent(taskId: string, studentId: string) {
  if (!studentId || assigningTaskId.value) return
  assigningTaskId.value = taskId
  try {
    const res = await httpClient.patch<ApiEnvelope<{ student_name: string }>>(`/ai/tasks/${taskId}/assign-student`, {
      student_id: studentId
    })
    feedback.success(t('pages.grading_studio_student_assigned', { p0: res.data.data.student_name }))
    void triggerTaskRefresh(true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    assigningTaskId.value = null
  }
}

async function onBatchAdoptGreen(taskIds: string[]) {
  if (taskIds.length === 0 || batchAdopting.value) return
  try {
    await ElMessageBox.confirm(
      t('ux.confirmBatchAdoptBody', { count: taskIds.length }),
      t('ux.confirmBatchAdoptTitle'),
      {
        type: 'warning',
        confirmButtonText: t('common.confirm'),
        cancelButtonText: t('common.cancel')
      }
    )
  } catch {
    return
  }
  batchAdopting.value = true
  try {
    const r = await httpClient.post<
      ApiEnvelope<{ adopted_count: number; exam_stats?: { average: number; pass_rate: number } | null }>
    >('/ai/tasks/batch-adopt', { task_ids: taskIds, only_green: true })
    const d = r.data.data
    const statMsg = d.exam_stats
      ? t('pages.grading_studio_avg_pass', { p0: d.exam_stats.average, p1: d.exam_stats.pass_rate })
      : ''
    feedback.success(t('pages.grading_studio_adopted_green_papers', { p0: d.adopted_count, p1: statMsg }))
    void triggerTaskRefresh(true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    batchAdopting.value = false
  }
}

async function onQuickAdoptSingle(id: string) {
  if (actingTaskId.value) return
  actingTaskId.value = id
  try {
    const r = await httpClient.post<ApiEnvelope<{ adopted_score: number }>>(`/ai/tasks/${id}/adopt`)
    feedback.success(t('pages.grading_studio_adopted_score', { p0: r.data.data.adopted_score }))
    void triggerTaskRefresh(true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingTaskId.value = null
  }
}

async function onRetry(id: string) {
  if (actingTaskId.value) return
  actingTaskId.value = id
  try {
    await httpClient.post(`/ai/tasks/${id}/retry`)
    feedback.info(t('pages.grading_studio_task_re_queued'))
    void triggerTaskRefresh(true, true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingTaskId.value = null
  }
}

async function onCancel(id: string) {
  if (actingTaskId.value) return
  actingTaskId.value = id
  try {
    await httpClient.post(`/ai/tasks/${id}/cancel`)
    feedback.info(t('pages.grading_studio_task_cancelled'))
    void triggerTaskRefresh(true)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingTaskId.value = null
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    classLoadSeq += 1
    batchUploadSeq += 1
    abortBatchUpload()
    batchUploading.value = false
    onClearSingleImage()
    singleCompressorRef.value?.clear(false)
    batchCompressorRef.value?.clear(false)
    selectedExamId.value = ''
    selectedHomeworkId.value = ''
    selectedStudentId.value = ''
    if (id) {
      void loadClassContext()
    } else {
      exams.value = []
      homeworks.value = []
      students.value = []
    }
  },
  { immediate: true }
)

watch(
  () => auth.activeWorkspaceId,
  () => {
    batchUploadSeq += 1
    abortBatchUpload()
    batchUploading.value = false
    onClearSingleImage()
    singleCompressorRef.value?.clear(false)
    batchCompressorRef.value?.clear(false)
    selectedProviderId.value = ''
    studentsByClass.value = {}
  }
)

onMounted(async () => {
  try {
    await classroom.fetchClasses()
  } catch {
    // handled centrally
  }
})

onBeforeUnmount(() => {
  isUnmounted = true
  uploadSeq += 1
  batchUploadSeq += 1
  abortSingleUpload()
  abortBatchUpload()
})
</script>

<template>
  <div class="studio-wrap">
    <el-alert
      v-if="providers.length === 0"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 12px"
    >
      <template #title>
        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap">
          <span>{{ t('ux.noModelConfiguredTitle') }} — {{ t('ux.noModelConfiguredDesc') }}</span>
          <el-button size="small" type="primary" plain @click="emit('open-providers')">
            {{ t('ux.goConfigureModel') }}
          </el-button>
        </div>
      </template>
    </el-alert>

    <el-empty v-if="!classroom.activeClassId" :description="t('pages.attendance_leave_create_a_class_first')" />

    <div v-else class="submit-card">
      <div class="submit-header">
        <div class="queue-title-row">
          <h3>{{ t('pages.grading_studio_ai_exam_grading') }}</h3>
          <el-radio-group v-model="sourceType" size="small">
            <el-radio-button value="exam">{{ t('aligned.sourceExam') }}</el-radio-button>
            <el-radio-button value="homework">{{ t('aligned.sourceHomework') }}</el-radio-button>
          </el-radio-group>
        </div>
        <div class="queue-actions">
          <ImageUploadCompressor
            ref="batchCompressorRef"
            mode="batch"
            compact
            :max-files="sourceType === 'exam' ? 60 : 30"
            :disabled="batchUploading"
            :loading="batchUploading"
            :button-label="batchButtonLabel"
            @select="onCompressedBatchSelected"
            @error="onCompressorError"
          />
          <el-button
            type="primary"
            :loading="submitting"
            :disabled="uploading || selectedTextOnlyWithImage"
            @click="onSubmitGrading"
          >
            {{ t('pages.grading_studio_start_grading') }}
          </el-button>
        </div>
      </div>

      <PhotoGuideBanner />

      <el-alert
        v-if="selectedTextOnlyWithImage"
        type="warning"
        show-icon
        :closable="false"
        :title="t('aligned.textOnlyImageWarning')"
        style="margin-bottom: 12px"
      />

      <div class="submit-grid">
        <div class="form-col">
          <div class="select-row">
            <el-select
              v-if="sourceType === 'exam'"
              v-model="selectedExamId"
              :placeholder="t('pages.grading_studio_select_exam')"
              style="flex: 1"
            >
              <el-option v-for="e in exams" :key="e.id" :value="e.id" :label="`${e.title} (${localizeSubject(e.subject)})`" />
            </el-select>
            <el-select
              v-else
              v-model="selectedHomeworkId"
              :placeholder="homeworks.length ? t('aligned.selectHomework') : t('aligned.noHomeworksForGrading')"
              style="flex: 1"
            >
              <el-option v-for="hw in homeworks" :key="hw.id" :value="hw.id" :label="`${hw.title} (${localizeSubject(hw.subject)})`" />
            </el-select>
            <el-select v-model="selectedStudentId" filterable :placeholder="t('pages.grading_studio_select_student')" style="flex: 1">
              <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
            </el-select>
            <el-select v-model="selectedProviderId" clearable :placeholder="t('pages.grading_studio_default_vision_model')" style="flex: 1">
              <el-option
                v-for="p in providers"
                :key="p.id"
                :value="p.id"
                :label="`${p.name} (${p.model_name})`"
                :disabled="Boolean(uploadedFileId) && !isVisionProvider(p)"
              >
                <div style="display: flex; justify-content: space-between; align-items: center; gap: 8px">
                  <span>{{ p.name }} ({{ p.model_name }})</span>
                  <el-tag :type="isVisionProvider(p) ? 'success' : 'info'" size="small" effect="plain">
                    {{ isVisionProvider(p) ? t('aligned.visionCapable') : t('aligned.textOnlyModel') }}
                  </el-tag>
                </div>
              </el-option>
            </el-select>
          </div>
          <el-input
            v-model="answerKey"
            type="textarea"
            :rows="3"
            :placeholder="t('pages.grading_studio_optional_paste_answer_key')"
          />
        </div>

        <ImageUploadCompressor
          ref="singleCompressorRef"
          mode="single"
          :disabled="submitting"
          :loading="uploading"
          :button-label="singleUploadLabel"
          @select="onCompressedSingleSelected"
          @clear="onClearSingleImage"
          @error="onCompressorError"
        />
      </div>
    </div>

    <GradingQueueTable
      :tasks="tasks"
      :classes="classroom.classes"
      :active-class-id="classroom.activeClassId"
      :students-by-class="studentsByClass"
      :fallback-students="students"
      :batch-adopting="batchAdopting"
      :assigning-task-id="assigningTaskId"
      :acting-task-id="actingTaskId"
      @refresh="triggerTaskRefresh(true, true)"
      @review="emit('review', $event)"
      @batch-adopt="onBatchAdoptGreen"
      @quick-adopt="onQuickAdoptSingle"
      @assign-student="onAssignStudent"
      @retry="onRetry"
      @cancel="onCancel"
      @ensure-class-students="ensureClassStudents"
    />
  </div>
</template>

<style scoped src="./GradingStudioPanel.css"></style>
