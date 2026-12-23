<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import { useI18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'

const { t } = useI18n()

interface DimensionItem {
  id: string
  name: string
  weight: number
}
interface EvaluationItem {
  id: string
  student_id: string
  student_name: string
  student_no: string | null
  term_label: string
  dimension_scores: Record<string, number>
  total_score: number
  final_grade: string
  teacher_comment: string | null
  status: 'draft' | 'published' | string
}

const TERM_OPTIONS = [
  { code: '2026-spring', key: 'pages.eval_term_2026_spring' },
  { code: '2026-fall', key: 'pages.eval_term_2026_fall' },
  { code: '2027-spring', key: 'pages.eval_term_2027_spring' },
  { code: '2027-fall', key: 'pages.eval_term_2027_fall' }
] as const

function formatTermLabel(code: string): string {
  const found = TERM_OPTIONS.find((opt) => opt.code === code)
  return found ? t(found.key) : code
}

const auth = useAuthStore()
const classroom = useClassroomStore()
const dimensions = ref<DimensionItem[]>([])
const evaluations = ref<EvaluationItem[]>([])
const students = ref<StudentItem[]>([])

const dimForm = reactive({ name: '', weight: 1 })
const evalForm = reactive({
  student_id: '',
  term_label: '2026-fall',
  status: 'published' as 'draft' | 'published',
  scores: {} as Record<string, number>,
  teacher_comment: ''
})

let dimLoadSeq = 0
let classLoadSeq = 0
let evalOnlySeq = 0
let dimensionsLoadedWsId = ''
const addingDimension = ref(false)
const savingEvaluation = ref(false)
const draftingComment = ref(false)
const loadingEvaluations = ref(false)
const exportingEval = ref(false)
const filterTerm = ref('')
const editingStudentName = ref('')

const availableTermOptions = computed(() => {
  const map = new Map<string, string>()
  for (const opt of TERM_OPTIONS) {
    map.set(opt.code, t(opt.key))
  }
  for (const ev of evaluations.value) {
    const code = (ev.term_label || '').trim()
    if (code && !map.has(code)) {
      map.set(code, formatTermLabel(code))
    }
  }
  const currentCode = (evalForm.term_label || '').trim()
  if (currentCode && !map.has(currentCode)) {
    map.set(currentCode, formatTermLabel(currentCode))
  }
  return Array.from(map.entries()).map(([code, label]) => ({ code, label }))
})

const filteredEvaluations = computed(() => {
  if (!filterTerm.value) return evaluations.value
  return evaluations.value.filter((ev) => ev.term_label === filterTerm.value)
})

function cancelEditEvaluation() {
  editingStudentName.value = ''
  evalForm.student_id = ''
  evalForm.teacher_comment = ''
  evalForm.status = 'published'
  syncDimensionScores(dimensions.value, true)
}

async function onExportEvaluations(format: 'xlsx' | 'csv') {
  if (!classroom.activeClassId || exportingEval.value) return
  exportingEval.value = true
  try {
    const params: Record<string, string> = { format }
    if (filterTerm.value) params.term_label = filterTerm.value
    await downloadAuthenticatedFile(`/classes/${classroom.activeClassId}/evaluations/export`, {
      params,
      fallbackFilename: `evaluations.${format}`
    })
    useFeedbackStore().success(t('aligned.evaluationsExported', { format: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    useFeedbackStore().error(msg)
  } finally {
    exportingEval.value = false
  }
}

function syncDimensionScores(items: DimensionItem[], resetAll = false) {
  const validNames = new Set(items.map((d) => d.name))
  for (const key of Object.keys(evalForm.scores)) {
    if (resetAll || !validNames.has(key)) {
      delete evalForm.scores[key]
    }
  }
  for (const d of items) {
    if (resetAll || evalForm.scores[d.name] === undefined) {
      evalForm.scores[d.name] = 90
    }
  }
}

async function loadDimensions(force = false) {
  const wsId = auth.activeWorkspaceId
  if (!wsId) {
    dimensionsLoadedWsId = ''
    dimensions.value = []
    syncDimensionScores([], true)
    return
  }
  if (!force && dimensionsLoadedWsId === wsId) return
  const seq = ++dimLoadSeq
  try {
    const dimResp = await httpClient.get<ApiEnvelope<{ items: DimensionItem[] }>>('/evaluation-dimensions')
    if (seq !== dimLoadSeq || auth.activeWorkspaceId !== wsId) return
    dimensions.value = dimResp.data.data.items
    dimensionsLoadedWsId = wsId
    syncDimensionScores(dimensions.value)
  } catch {
    if (seq === dimLoadSeq) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function reloadEvaluationsOnly(targetClassId = classroom.activeClassId) {
  if (!targetClassId) return
  const seq = ++evalOnlySeq
  loadingEvaluations.value = true
  try {
    const evResp = await httpClient.get<ApiEnvelope<{ items: EvaluationItem[] }>>(
      `/classes/${targetClassId}/evaluations`,
      { params: filterTerm.value ? { term_label: filterTerm.value } : undefined }
    )
    if (seq !== evalOnlySeq || classroom.activeClassId !== targetClassId) return
    evaluations.value = evResp.data.data.items
  } catch {
    if (seq === evalOnlySeq) useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    if (seq === evalOnlySeq) loadingEvaluations.value = false
  }
}

async function loadClassData(targetClassId = classroom.activeClassId) {
  const seq = ++classLoadSeq
  const eSeq = ++evalOnlySeq
  if (!targetClassId) {
    evaluations.value = []
    students.value = []
    loadingEvaluations.value = false
    return
  }
  loadingEvaluations.value = true
  try {
    const [evRes, stuRes] = await Promise.allSettled([
      httpClient.get<ApiEnvelope<{ items: EvaluationItem[] }>>(`/classes/${targetClassId}/evaluations`, {
        params: filterTerm.value ? { term_label: filterTerm.value } : undefined
      }),
      coreBusinessApi.listStudents(targetClassId)
    ])
    if (seq !== classLoadSeq || classroom.activeClassId !== targetClassId) return
    let nonCancelFailed = 0
    if (evRes.status === 'fulfilled') {
      if (eSeq === evalOnlySeq) evaluations.value = evRes.value.data.data.items
    } else if (!axios.isCancel(evRes.reason)) {
      nonCancelFailed += 1
    }
    if (stuRes.status === 'fulfilled') {
      students.value = stuRes.value
    } else if (!axios.isCancel(stuRes.reason)) {
      nonCancelFailed += 1
    }
    if (nonCancelFailed > 0) {
      useFeedbackStore().error(t('pages.action_failed'))
    }
  } finally {
    if (seq === classLoadSeq) loadingEvaluations.value = false
  }
}

async function onAddDimension() {
  if (addingDimension.value) return
  if (!dimForm.name.trim()) return useFeedbackStore().warning(t('pages.evaluation_enter_dimension_name'))
  addingDimension.value = true
  try {
    await httpClient.post('/evaluation-dimensions', dimForm)
    dimForm.name = ''
    useFeedbackStore().success(t('pages.evaluation_dimension_saved'))
    await loadDimensions(true)
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    addingDimension.value = false
  }
}

async function onSaveEvaluation() {
  const targetClassId = classroom.activeClassId
  if (savingEvaluation.value) return
  if (dimensions.value.length === 0) {
    return useFeedbackStore().warning(t('pages.evaluation_create_dimension_first'))
  }
  if (!targetClassId || !evalForm.student_id) return useFeedbackStore().warning(t('pages.evaluation_select_a_student'))
  savingEvaluation.value = true
  try {
    await httpClient.post(`/classes/${targetClassId}/evaluations`, {
      student_id: evalForm.student_id,
      term_label: evalForm.term_label,
      dimension_scores: evalForm.scores,
      teacher_comment: evalForm.teacher_comment,
      status: evalForm.status
    })
    evalForm.teacher_comment = ''
    editingStudentName.value = ''
    useFeedbackStore().success(t('pages.evaluation_evaluation_saved'))
    await reloadEvaluationsOnly(targetClassId)
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingEvaluation.value = false
  }
}

async function onAiDraftComment() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId || !evalForm.student_id || draftingComment.value) {
    if (!evalForm.student_id) useFeedbackStore().warning(t('pages.evaluation_select_a_student'))
    return
  }
  // H3: Pseudonymize student identity before sending prompt/title to external LLM
  const stuAlias = t('ux.anonymousStudent')
  const scoreParts = Object.entries(evalForm.scores)
    .map(([k, v]) => `${k}: ${v}`)
    .join(', ')
  draftingComment.value = true
  try {
    const convResp = await httpClient.post<ApiEnvelope<{ id: string }>>('/ai/conversations', {
      skill_name: 'semester-comments',
      title: `${stuAlias} ${formatTermLabel(evalForm.term_label)}`.slice(0, 60),
      class_id: targetClassId
    })
    const convId = convResp.data.data.id
    const prompt = t('ux.aiDraftCommentPrompt', {
      name: stuAlias,
      term: formatTermLabel(evalForm.term_label),
      scores: scoreParts || '—'
    })
    const chatResp = await httpClient.post<ApiEnvelope<{ reply?: string }>>(
      `/ai/conversations/${convId}/chat`,
      {
        prompt,
        class_id: targetClassId,
        student_id: evalForm.student_id,
        skill_name: 'semester-comments'
      },
      { timeout: 60000 }
    )
    const reply = (chatResp.data.data.reply || '').trim()
    if (reply) {
      evalForm.teacher_comment = reply
      useFeedbackStore().success(t('ux.aiDraftCommentSuccess'))
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.ai_chat_ai_request_failed'))
  } finally {
    draftingComment.value = false
  }
}

function onEditEvaluation(row: EvaluationItem) {
  editingStudentName.value = row.student_name
  evalForm.student_id = row.student_id
  evalForm.term_label = row.term_label
  evalForm.status = row.status === 'draft' ? 'draft' : 'published'
  evalForm.teacher_comment = row.teacher_comment || ''
  syncDimensionScores(dimensions.value, true)
  if (row.dimension_scores) {
    for (const [key, val] of Object.entries(row.dimension_scores)) {
      if (typeof val === 'number' && Number.isFinite(val)) {
        evalForm.scores[key] = val
      }
    }
  }
}

watch(filterTerm, () => {
  if (classroom.activeClassId) {
    void reloadEvaluationsOnly(classroom.activeClassId)
  }
})

watch(
  () => auth.activeWorkspaceId,
  async (wsId) => {
    dimLoadSeq += 1
    classLoadSeq += 1
    evalOnlySeq += 1
    dimensionsLoadedWsId = ''
    dimensions.value = []
    evaluations.value = []
    students.value = []
    evalForm.student_id = ''
    evalForm.teacher_comment = ''
    syncDimensionScores([], true)
    if (!wsId) return
    await Promise.allSettled([loadDimensions(true), classroom.fetchClasses()])
  }
)
watch(
  () => classroom.activeClassId,
  (id) => {
    classLoadSeq += 1
    evalOnlySeq += 1
    evalForm.student_id = ''
    editingStudentName.value = ''
    evaluations.value = []
    students.value = []
    if (id) {
      void loadClassData(id)
    }
  },
  { immediate: true }
)
onMounted(() => {
  void Promise.allSettled([loadDimensions(), classroom.fetchClasses()])
})
</script>

<template>
  <section class="eval-page" aria-labelledby="eval-title">
    <header class="eval-header">
      <h1 id="eval-title" class="page-heading">{{ t('pages.evaluation_holistic_evaluation') }}</h1>
    </header>

    <section class="eval-card">
      <div class="card-bar">
        <span class="card-title">{{ t('pages.evaluation_evaluation_dimensions') }}</span>
        <span class="card-count tc-num">{{ t('pages.evaluation_dimensions', { p0: dimensions.length }) }}</span>
      </div>
      <div class="card-body">
        <div class="bar">
          <el-input v-model="dimForm.name" :placeholder="t('pages.evaluation_dimension_name')" style="width: 260px" />
          <div class="dim-input">
            <span>{{ t('pages.evaluation_weight') }}</span>
            <el-input-number v-model="dimForm.weight" :min="0.1" :max="10" :step="0.1" />
          </div>
          <el-button type="primary" :loading="addingDimension" :disabled="addingDimension" @click="onAddDimension">{{ t('pages.evaluation_add_dimension') }}</el-button>
        </div>
        <div class="tags">
          <span v-for="d in dimensions" :key="d.id" class="dim-pill">
            <span>{{ d.name }}</span>
            <span class="dim-w tc-num">×{{ d.weight }}</span>
          </span>
        </div>
      </div>
    </section>

    <section class="eval-card">
      <div class="card-bar">
        <span class="card-title">{{ t('pages.evaluation_student_evaluations') }}</span>
        <div class="card-bar-right">
          <el-select v-model="filterTerm" size="small" clearable :placeholder="t('aligned.filterByTerm')" style="width: 168px">
            <el-option value="" :label="t('aligned.allTerms')" />
            <el-option v-for="opt in availableTermOptions" :key="opt.code" :value="opt.code" :label="opt.label" />
          </el-select>
          <el-dropdown
            :disabled="!classroom.activeClassId || exportingEval"
            @command="(fmt: 'xlsx' | 'csv') => onExportEvaluations(fmt)"
          >
            <el-button size="small" :loading="exportingEval" :disabled="!classroom.activeClassId">
              {{ t('aligned.exportEvaluations') }}
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="xlsx">{{ t('pages.export_excel') }}</el-dropdown-item>
                <el-dropdown-item command="csv">{{ t('pages.export_csv') }}</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <span class="card-count tc-num">{{ t('pages.evaluation_records', { p0: filteredEvaluations.length }) }}</span>
        </div>
      </div>

      <el-empty v-if="!classroom.activeClassId" :description="t('pages.attendance_leave_create_a_class_first')" />

      <template v-else>
      <div class="card-body">
        <div v-if="editingStudentName" class="editing-banner">
          <span>{{ t('aligned.editingStudentBanner', { name: editingStudentName, term: formatTermLabel(evalForm.term_label) }) }}</span>
          <el-button size="small" link type="primary" @click="cancelEditEvaluation">{{ t('aligned.cancelEdit') }}</el-button>
        </div>
        <el-alert
          v-if="dimensions.length === 0"
          type="info"
          :title="t('pages.evaluation_create_dimension_first')"
          show-icon
          :closable="false"
          style="margin-bottom: 12px"
        />
        <div class="bar">
          <el-select v-model="evalForm.student_id" filterable :placeholder="t('pages.grading_studio_select_student')" style="width: 170px">
            <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
          </el-select>
          <el-select
            v-model="evalForm.term_label"
            filterable
            allow-create
            default-first-option
            style="width: 168px"
          >
            <el-option v-for="opt in availableTermOptions" :key="opt.code" :value="opt.code" :label="opt.label" />
          </el-select>
          <el-select v-model="evalForm.status" style="width: 112px">
            <el-option value="published" :label="t('pages.teaching_extende_published')" />
            <el-option value="draft" :label="t('pages.teaching_extende_draft')" />
          </el-select>
          <div v-for="d in dimensions" :key="d.id" class="dim-input">
            <span>{{ d.name }}</span>
            <el-input-number v-model="evalForm.scores[d.name]" :min="0" :max="100" size="small" />
          </div>
        </div>
        <div class="comment-row">
          <el-input
            v-model="evalForm.teacher_comment"
            type="textarea"
            :rows="2"
            :placeholder="t('pages.evaluation_teacher_comment')"
            style="flex: 1"
          />
          <div class="comment-actions">
            <el-button
              plain
              type="warning"
              :loading="draftingComment"
              :disabled="!evalForm.student_id || draftingComment"
              @click="onAiDraftComment"
            >
              {{ draftingComment ? t('ux.aiDraftingComment') : t('ux.aiDraftComment') }}
            </el-button>
            <el-button
              type="primary"
              :loading="savingEvaluation"
              :disabled="!classroom.activeClassId || savingEvaluation || dimensions.length === 0"
              @click="onSaveEvaluation"
            >
              {{ t('pages.evaluation_save') }}
            </el-button>
          </div>
        </div>
        <p v-if="evaluations.length > 0" class="eval-hint">{{ t('pages.evaluation_click_row_to_edit') }}</p>
      </div>
      <el-table :data="filteredEvaluations" v-loading="loadingEvaluations" row-class-name="eval-clickable-row" @row-click="onEditEvaluation">
        <el-table-column :label="t('pages.grades_student')" width="150">
          <template #default="{ row }">
            <div class="eval-stu-name">{{ row.student_name }}</div>
            <div v-if="row.student_no" class="eval-stu-no tc-num">{{ row.student_no }}</div>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.evaluation_term')" width="136">
          <template #default="{ row }">{{ formatTermLabel(row.term_label) }}</template>
        </el-table-column>
        <el-table-column :label="t('pages.evaluation_dimension_scores')" min-width="200">
          <template #default="{ row }">
            <div class="dim-score-list">
              <span v-for="(val, key) in row.dimension_scores || {}" :key="key" class="dim-score-chip tc-num">
                {{ key }}: {{ val }}
              </span>
              <span v-if="!row.dimension_scores || Object.keys(row.dimension_scores).length === 0">—</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.evaluation_score')" width="92" align="right">
          <template #default="{ row }">
            <span class="tc-num score-mono">{{ row.total_score }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.evaluation_grade')" width="78" align="center">
          <template #default="{ row }">
            <el-tag :type="row.final_grade === 'A' ? 'success' : row.final_grade === 'B' ? 'primary' : 'warning'" size="small">
              {{ row.final_grade }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.student_profile_status')" width="92" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === 'published' ? 'success' : 'info'" size="small">
              {{ row.status === 'published' ? t('pages.teaching_extende_published') : t('pages.teaching_extende_draft') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="teacher_comment" :label="t('pages.evaluation_comment')" min-width="160" />
        <el-table-column :label="t('pages.settings_action')" width="84" align="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="onEditEvaluation(row)">
              {{ t('ux.editRow') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      </template>
    </section>
  </section>
</template>

<style scoped>
.eval-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
.eval-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.card-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 16px;
  background: var(--tc-surface-subtle);
  border-bottom: 1px solid var(--tc-border-default);
}
.card-bar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.editing-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  margin-bottom: 12px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-brand-primary);
  background: var(--tc-brand-soft);
  color: var(--tc-brand-primary);
  font-size: 13px;
  font-weight: 600;
}
.card-title {
  font-size: 13px;
  font-weight: 600;
}
.card-count {
  font-size: 12px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.card-body {
  padding: 14px 16px;
}
.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.comment-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-start;
  margin-top: 10px;
}
.comment-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}
.dim-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: #dde1ff;
  color: #001453;
  font-size: 12px;
  font-weight: 500;
}
html.dark .dim-pill {
  background: rgba(182, 196, 255, 0.16);
  color: #dde1ff;
}
.dim-w {
  font-family: var(--tc-font-mono);
  opacity: 0.8;
}
.dim-input {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.score-mono {
  font-family: var(--tc-font-mono);
  font-weight: 600;
  color: var(--tc-brand-primary);
}
.eval-hint {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.eval-stu-name {
  font-weight: 600;
}
.eval-stu-no {
  font-size: 11px;
  color: var(--tc-text-secondary);
}
.dim-score-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.dim-score-chip {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
}
:deep(.eval-clickable-row) {
  cursor: pointer;
}
</style>
