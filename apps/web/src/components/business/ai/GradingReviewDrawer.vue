<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import axios from 'axios'
import { useRouter } from 'vue-router'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { useI18n } from '@/i18n'
import {
  localizeGradingStage,
  localizeOcrError,
  localizeOcrStatus,
  localizeQualityWarning,
  localizeTaskLogMessage
} from '@/utils/displayLabels'

interface QuestionItem {
  no: string
  question?: string
  student_answer?: string
  standard_answer?: string
  score: number
  full_score: number
  result?: string
  confidence: number | null
  math_verify?: 'consistent' | 'conflict' | 'na'
  crop_data_url?: string
  comment: string
}

interface TaskLogItem {
  stage: string
  level: string
  message: string
  created_at: string
}

interface ExamStats {
  exam_id: string
  exam_title: string
  count: number
  average: number
  highest: number
  lowest: number
  pass_rate: number
  excellent_rate: number
}

interface TaskDetailData {
  id: string
  status: string
  task_type?: string
  source_type?: 'exam' | 'homework' | string | null
  model_name: string
  student_name: string | null
  exam_title: string | null
  homework_title?: string | null
  file_id: string | null
  answer_key: string | null
  error_message: string | null
  result: {
    total_score: number | null
    full_score: number | null
    overall_comment: string | null
    low_confidence_count: number
    partial_salvaged: boolean
    raw_ai_output: {
      questions?: QuestionItem[]
      ocr?: {
        status?: string
        full_text?: string
        annotated_text?: string
        block_count?: number
        selected_pass?: string
        avg_confidence?: number
        low_confidence_blocks?: number
        elapsed_ms?: number
        quality?: { brightness?: number; contrast?: number; blur_score?: number; warnings?: string[] }
        error?: string
      }
    } | null
    teacher_edited_output: { questions?: QuestionItem[] } | null
  } | null
  logs: TaskLogItem[]
}

const props = defineProps<{
  modelValue: boolean
  taskId: string
  nextTaskId?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'saved'): void
  (e: 'adopted'): void
  (e: 'next', taskId: string): void
}>()

const router = useRouter()
const feedback = useFeedbackStore()
const { t } = useI18n()

const loading = ref(false)
const saving = ref(false)
const detail = ref<TaskDetailData | null>(null)
const questions = ref<QuestionItem[]>([])
const overallComment = ref('')
const leftTab = ref<'image' | 'ocr' | 'logs'>('image')
const showDetailedLogs = ref(false)
const onlyLowConfidence = ref(false)
const activeQuestionNo = ref<string | null>(null)
const imageUrl = ref<string | null>(null)
const zoom = ref(100)
const rotation = ref(0)
const adoptedStats = ref<ExamStats | null>(null)
let detailReqSeq = 0
let detailAbort: AbortController | null = null
let imageAbort: AbortController | null = null

function abortActiveRequests() {
  detailAbort?.abort()
  detailAbort = null
  imageAbort?.abort()
  imageAbort = null
}

function questionPillGlyph(q: QuestionItem): string {
  if (isLowConfidence(q)) return '?'
  if (q.result === 'correct') return '✓'
  if (q.result === 'wrong') return '✗'
  if (q.result === 'partial') return '◐'
  return ''
}

function resetDetailState() {
  detail.value = null
  questions.value = []
  overallComment.value = ''
  activeQuestionNo.value = null
  adoptedStats.value = null
  showDetailedLogs.value = false
  clearImageUrl()
}

function isLowConfidence(q: QuestionItem): boolean {
  return typeof q.confidence === 'number' && q.confidence < 60
}

async function jumpToQuestion(no: string) {
  activeQuestionNo.value = no
  if (onlyLowConfidence.value) {
    const q = questions.value.find((item) => item.no === no)
    if (q && !isLowConfidence(q)) {
      onlyLowConfidence.value = false
      await nextTick()
    }
  }
  const el = document.getElementById(`tc-review-q-${no}`)
  el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function clearImageUrl() {
  if (imageUrl.value) {
    URL.revokeObjectURL(imageUrl.value)
    imageUrl.value = null
  }
}

onBeforeUnmount(() => {
  detailReqSeq++
  abortActiveRequests()
  clearImageUrl()
})

async function loadExamImage(fileId: string, seq: number) {
  imageAbort?.abort()
  clearImageUrl()
  const controller = new AbortController()
  imageAbort = controller
  try {
    const r = await httpClient.get(`/files/${fileId}/content`, {
      responseType: 'blob',
      signal: controller.signal
    })
    if (seq !== detailReqSeq || !props.modelValue) return
    imageUrl.value = URL.createObjectURL(r.data as Blob)
  } catch (err: unknown) {
    if (seq === detailReqSeq && !axios.isCancel(err)) imageUrl.value = null
  } finally {
    if (imageAbort === controller) imageAbort = null
  }
}

async function loadDetail() {
  const targetTaskId = props.taskId
  if (!targetTaskId) return
  abortActiveRequests()
  const seq = ++detailReqSeq
  resetDetailState()
  loading.value = true
  zoom.value = 100
  rotation.value = 0
  const controller = new AbortController()
  detailAbort = controller
  try {
    const r = await httpClient.get<ApiEnvelope<TaskDetailData>>(`/ai/tasks/${targetTaskId}`, {
      signal: controller.signal
    })
    if (seq !== detailReqSeq || !props.modelValue || props.taskId !== targetTaskId) return
    detail.value = r.data.data
    if (detail.value.error_message) {
      feedback.error(detail.value.error_message, { title: t('pages.grading_review_grading_failed') })
    }
    const src =
      detail.value.result?.teacher_edited_output?.questions ||
      detail.value.result?.raw_ai_output?.questions ||
      []
    questions.value = src.map((q) => ({ ...q }))
    overallComment.value = detail.value.result?.overall_comment || ''
    onlyLowConfidence.value = questions.value.some((q) => isLowConfidence(q))
    if (detail.value.file_id) {
      await loadExamImage(detail.value.file_id, seq)
      if (seq === detailReqSeq) leftTab.value = 'image'
    } else {
      clearImageUrl()
      leftTab.value = 'logs'
    }
  } catch (err: unknown) {
    if (seq !== detailReqSeq || axios.isCancel(err)) return
    resetDetailState()
    feedback.error(t('pages.action_failed'))
  } finally {
    if (detailAbort === controller) detailAbort = null
    if (seq === detailReqSeq) {
      loading.value = false
    }
  }
}

watch(
  () => [props.modelValue, props.taskId] as const,
  ([open, id]) => {
    if (open && id) {
      void loadDetail()
    } else {
      detailReqSeq++
      abortActiveRequests()
      loading.value = false
      resetDetailState()
    }
  }
)

const visibleQuestions = computed(() => {
  if (!onlyLowConfidence.value) return questions.value
  return questions.value.filter((q) => isLowConfidence(q))
})

const hiddenHighConfidenceCount = computed(() => Math.max(0, questions.value.length - visibleQuestions.value.length))

const computedTotal = computed(() => {
  if (questions.value.length === 0) {
    return detail.value?.result?.total_score ?? 0
  }
  return Math.round(questions.value.reduce((acc, q) => acc + Number(q.score || 0), 0) * 100) / 100
})

const ocrInfo = computed(() => detail.value?.result?.raw_ai_output?.ocr || null)

const sourceTitle = computed(() => {
  const d = detail.value
  if (!d) return ''
  const isHw = d.source_type === 'homework' || d.task_type === 'homework_grading'
  return isHw ? d.homework_title || d.exam_title || '' : d.exam_title || d.homework_title || ''
})

function resultTagType(res?: string): 'success' | 'warning' | 'danger' | 'info' {
  if (res === 'correct') return 'success'
  if (res === 'partial') return 'warning'
  if (res === 'wrong') return 'danger'
  return 'info'
}

function resultLabel(res?: string): string {
  if (res === 'correct') return t('pages.grading_review_correct')
  if (res === 'partial') return t('pages.grading_review_partial')
  if (res === 'wrong') return t('pages.grading_review_wrong')
  return t('pages.grading_review_pending')
}

async function saveDraft() {
  const targetTaskId = props.taskId
  if (!targetTaskId || saving.value || loading.value || detail.value?.id !== targetTaskId) return
  const payload = {
    total_score: computedTotal.value,
    overall_comment: overallComment.value,
    questions: questions.value.map((q) => ({ ...q }))
  }
  saving.value = true
  try {
    await httpClient.put(`/ai/tasks/${targetTaskId}/review`, payload)
    if (detail.value?.id === targetTaskId && detail.value.result) {
      detail.value.result.total_score = payload.total_score
      detail.value.result.overall_comment = payload.overall_comment
    }
    feedback.success(t('pages.grading_review_review_draft_saved'))
    emit('saved')
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    saving.value = false
  }
}

async function saveAndAdopt(goNext = false) {
  const targetTaskId = props.taskId
  const targetNextTaskId = props.nextTaskId
  if (!targetTaskId || saving.value || loading.value || detail.value?.id !== targetTaskId) return
  const payload = {
    total_score: computedTotal.value,
    overall_comment: overallComment.value,
    questions: questions.value.map((q) => ({ ...q }))
  }
  saving.value = true
  try {
    await httpClient.put(`/ai/tasks/${targetTaskId}/review`, payload)
    const resp = await httpClient.post<ApiEnvelope<{ adopted_score: number; exam_stats: ExamStats | null }>>(
      `/ai/tasks/${targetTaskId}/adopt`
    )
    if (detail.value?.id === targetTaskId) {
      adoptedStats.value = resp.data.data.exam_stats
      detail.value.status = 'completed'
      if (detail.value.result) {
        detail.value.result.total_score = resp.data.data.adopted_score
        detail.value.result.overall_comment = payload.overall_comment
      }
    }
    feedback.success(t('pages.grading_review_adopted_score', { p0: resp.data.data.adopted_score }))
    emit('adopted')
    if (goNext && targetNextTaskId && props.modelValue && props.taskId === targetTaskId) {
      emit('next', targetNextTaskId)
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    saving.value = false
  }
}

function goToGrades() {
  emit('update:modelValue', false)
  router.push('/grades')
}
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    size="86%"
    :title="`${t('pages.grading_review_ai_grading_review')}${sourceTitle ? ' · ' + sourceTitle : ''}${detail?.student_name ? ' · ' + detail.student_name : ''}`"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <div v-loading="loading" class="review-split">
      <!-- Left Pane: Original Exam Image + OCR Text + 5-Stage Logs -->
      <section class="pane-left">
        <el-radio-group v-model="leftTab" size="small" style="margin-bottom: 12px">
          <el-radio-button value="image">{{ t('pages.grading_review_original') }}</el-radio-button>
          <el-radio-button value="ocr">{{ t('pages.grading_review_ocr_text') }}</el-radio-button>
          <el-radio-button value="logs">{{ t('pages.grading_review_logs') }} ({{ detail?.logs?.length || 0 }})</el-radio-button>
        </el-radio-group>

        <div v-if="leftTab === 'image'" class="image-stage">
          <div v-if="imageUrl" class="image-toolbar">
            <el-button size="small" @click="zoom = Math.max(50, zoom - 25)">{{ t('pages.grading_review_zoom') }}</el-button>
            <span class="tc-num zoom-label">{{ zoom }}%</span>
            <el-button size="small" @click="zoom = Math.min(200, zoom + 25)">{{ t('pages.grading_review_zoom_2') }}</el-button>
            <el-button size="small" @click="rotation = (rotation + 90) % 360">{{ t('pages.grading_review_rotate_90') }}</el-button>
            <el-button size="small" @click="zoom = 100; rotation = 0">{{ t('pages.grading_review_reset') }}</el-button>
          </div>
          <div class="image-viewport">
            <img
              v-if="imageUrl"
              :src="imageUrl"
              :alt="t('pages.grading_review_exam_image')"
              class="exam-img"
              :style="{ transform: `scale(${zoom / 100}) rotate(${rotation}deg)` }"
            />
            <el-empty v-else :description="t('pages.grading_review_no_image_attached')" :image-size="72" />
          </div>
        </div>

        <div v-else-if="leftTab === 'ocr'" class="ocr-stage">
          <div class="ocr-meta">
            <span>{{ t('pages.grading_review_ocr') }}<strong>{{ localizeOcrStatus(ocrInfo?.status) }}</strong></span>
            <span v-if="ocrInfo?.avg_confidence !== undefined && ocrInfo?.block_count">
              {{ t('pages.grading_review_avg_conf') }}<strong class="tc-num">{{ Math.round(ocrInfo.avg_confidence * 100) }}%</strong>
            </span>
            <span v-if="ocrInfo?.low_confidence_blocks">
              <el-tag type="warning" size="small">{{ t('pages.grading_review_low_conf', { p0: ocrInfo.low_confidence_blocks }) }}</el-tag>
            </span>
          </div>
          <div v-if="ocrInfo?.quality?.warnings?.length" class="ocr-warnings">
            <span style="font-size: 12px; font-weight: 600; color: var(--tc-text-secondary)">{{ t('ux.clarityTipsTitle') }}:</span>
            <el-tag
              v-for="(w, wi) in ocrInfo.quality.warnings"
              :key="wi"
              type="warning"
              effect="light"
              size="small"
            >
              ⚠ {{ localizeQualityWarning(w) }}
            </el-tag>
          </div>
          <pre v-if="ocrInfo?.annotated_text || ocrInfo?.full_text" class="ocr-text">{{
            ocrInfo?.annotated_text || ocrInfo?.full_text
          }}</pre>
          <el-empty v-else :description="localizeOcrError(ocrInfo?.error)" :image-size="64" />
        </div>

        <div v-else class="logs-stage">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px">
            <el-tag :type="detail?.status === 'failed' ? 'danger' : detail?.status === 'completed' ? 'success' : 'primary'" size="small">
              {{ localizeGradingStage(detail?.status) }}
            </el-tag>
            <el-button
              v-if="(detail?.logs?.length || 0) > 0"
              size="small"
              link
              type="primary"
              @click="showDetailedLogs = !showDetailedLogs"
            >
              {{ showDetailedLogs ? t('ux.hideDetailedLogs') : t('ux.showDetailedLogs') }} ({{ detail?.logs?.length || 0 }})
            </el-button>
          </div>
          <el-timeline v-if="showDetailedLogs">
            <el-timeline-item
              v-for="(lg, idx) in detail?.logs || []"
              :key="idx"
              :type="lg.level === 'error' ? 'danger' : lg.level === 'warning' ? 'warning' : 'primary'"
              :timestamp="localizeGradingStage(lg.stage)"
            >
              {{ localizeTaskLogMessage(lg.stage, lg.message) }}
            </el-timeline-item>
          </el-timeline>
          <el-timeline v-else-if="(detail?.logs?.length || 0) > 0">
            <el-timeline-item
              :type="detail!.logs[detail!.logs.length - 1].level === 'error' ? 'danger' : 'primary'"
              :timestamp="localizeGradingStage(detail!.logs[detail!.logs.length - 1].stage)"
            >
              {{ localizeTaskLogMessage(detail!.logs[detail!.logs.length - 1].stage, detail!.logs[detail!.logs.length - 1].message) }}
            </el-timeline-item>
          </el-timeline>
        </div>
      </section>

      <!-- Right Pane: Score Summary + Per-Question Cards + Adopt & Analytics -->
      <section class="pane-right">
        <div class="score-hero">
          <div class="score-nums">
            <div>
              <span class="score-label">{{ t('pages.grading_review_ai_score') }}</span>
              <strong class="tc-num score-val">{{ detail?.result?.total_score ?? '—' }}</strong>
            </div>
            <div>
              <span class="score-label">{{ t('pages.grading_review_reviewed') }}</span>
              <strong class="tc-num score-val primary">{{ computedTotal }}</strong>
              <span class="score-full"> / {{ detail?.result?.full_score ?? 100 }}</span>
            </div>
            <div>
              <span class="score-label">{{ t('pages.grading_review_flagged') }}</span>
              <el-tag :type="(detail?.result?.low_confidence_count || 0) > 0 ? 'warning' : 'success'" size="small">
                {{ detail?.result?.low_confidence_count || 0 }}
              </el-tag>
            </div>
          </div>
          <el-switch v-model="onlyLowConfidence" :active-text="t('pages.grading_review_flagged_only')" />
        </div>

        <div v-if="adoptedStats" class="adopted-stats-card">
          <div class="adopted-title">{{ t('pages.grading_review_score_recorded_class_stats') }}</div>
          <div class="adopted-grid tc-num">
            <span>{{ t('pages.grading_review_count') }}<strong>{{ adoptedStats.count }}</strong></span>
            <span>{{ t('pages.grading_review_avg') }}<strong>{{ adoptedStats.average }}</strong></span>
            <span>{{ t('pages.grading_review_pass_2') }}<strong>{{ adoptedStats.pass_rate }}%</strong></span>
            <span>{{ t('pages.grading_review_excellent') }}<strong>{{ adoptedStats.excellent_rate }}%</strong></span>
          </div>
          <el-button type="primary" size="small" @click="goToGrades">{{ t('pages.grading_review_view_grade_analytics') }}</el-button>
        </div>

        <div v-if="questions.length" class="q-nav-pills">
          <span class="q-nav-label">{{ t('pages.grading_review_questions') }}:</span>
          <button
            v-for="q in questions"
            :key="q.no"
            type="button"
            class="q-pill tc-num"
            :class="{
              'pill-active': activeQuestionNo === q.no,
              'pill-warn': activeQuestionNo !== q.no && isLowConfidence(q),
              'pill-ok': activeQuestionNo !== q.no && !isLowConfidence(q) && q.result === 'correct',
              'pill-err': activeQuestionNo !== q.no && !isLowConfidence(q) && q.result === 'wrong'
            }"
            @click="jumpToQuestion(q.no)"
          >
            {{ q.no }}<template v-if="questionPillGlyph(q)"> {{ questionPillGlyph(q) }}</template>
          </button>
        </div>

        <div class="question-list">
          <div v-if="onlyLowConfidence && hiddenHighConfidenceCount > 0" class="collapsed-summary">
            <span>{{ t('pages.grading_review_high_confidence_items_auto', { p0: hiddenHighConfidenceCount }) }}</span>
            <el-button link type="primary" size="small" @click="onlyLowConfidence = false">{{ t('pages.grading_review_show_all') }}</el-button>
          </div>
          <el-empty v-if="visibleQuestions.length === 0" :description="t('pages.grading_review_no_items_to_review')" :image-size="60" />
          <article
            v-for="q in visibleQuestions"
            :key="q.no"
            :id="`tc-review-q-${q.no}`"
            class="q-card"
            :class="{
              low: isLowConfidence(q),
              focused: activeQuestionNo === q.no
            }"
            @click="activeQuestionNo = q.no"
          >
            <div class="q-head">
              <div class="q-title">
                <strong>{{ t('pages.grading_review_q', { p0: q.no }) }}</strong>
                <el-tag :type="resultTagType(q.result)" size="small">{{ resultLabel(q.result) }}</el-tag>
                <el-tag
                  v-if="typeof q.confidence === 'number'"
                  :type="q.confidence < 60 ? 'warning' : 'info'"
                  size="small"
                >
                  {{ t('pages.grading_review_conf') }} {{ q.confidence }}%
                </el-tag>
                <el-tag v-if="q.math_verify === 'conflict'" type="danger" size="small">
                  {{ t('pages.grading_review_math_mismatch') }}
                </el-tag>
                <el-tag v-else-if="q.math_verify === 'consistent'" type="success" size="small">
                  {{ t('pages.grading_review_math_verified') }}
                </el-tag>
              </div>
              <div class="q-score">
                <el-input-number v-model="q.score" :min="0" :max="q.full_score || 100" :step="0.5" size="small" />
                <span class="tc-num q-full">/ {{ q.full_score || 100 }}</span>
              </div>
            </div>
            <div v-if="q.crop_data_url" class="q-crop-box">
              <img :src="q.crop_data_url" :alt="`Q${q.no}`" class="q-crop-img" />
            </div>
            <div v-if="q.student_answer || q.standard_answer" class="q-answers">
              <span v-if="q.student_answer">{{ t('pages.grading_review_student') }}<strong>{{ q.student_answer }}</strong></span>
              <span v-if="q.standard_answer">{{ t('pages.grading_review_key') }}<strong>{{ q.standard_answer }}</strong></span>
            </div>
            <el-input v-model="q.comment" size="small" :placeholder="t('pages.grading_review_review_comment')" />
          </article>
        </div>

        <el-form label-position="top" style="margin-top: 12px">
          <el-form-item :label="t('pages.grading_review_overall_comment')">
            <el-input v-model="overallComment" type="textarea" :rows="2" />
          </el-form-item>
        </el-form>

        <div class="drawer-footer">
          <el-button @click="emit('update:modelValue', false)">{{ t('pages.grading_review_close') }}</el-button>
          <el-button
            v-if="detail?.status === 'review_required'"
            :loading="saving"
            :disabled="loading || saving || detail?.id !== taskId"
            @click="saveDraft"
          >
            {{ t('pages.grading_review_save_draft') }}
          </el-button>
          <el-button
            v-if="detail?.status === 'review_required'"
            type="primary"
            :plain="Boolean(nextTaskId)"
            :loading="saving"
            :disabled="loading || saving || detail?.id !== taskId"
            @click="saveAndAdopt(false)"
          >
            {{ t('pages.grading_review_adopt_record') }}
          </el-button>
          <el-button
            v-if="detail?.status === 'review_required' && nextTaskId"
            type="primary"
            :loading="saving"
            :disabled="loading || saving || detail?.id !== taskId"
            @click="saveAndAdopt(true)"
          >
            {{ t('pages.grading_review_adopt_next') }}
          </el-button>
        </div>
      </section>
    </div>
  </el-drawer>
</template>

<style scoped src="./GradingReviewDrawer.css"></style>
