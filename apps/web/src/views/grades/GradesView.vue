<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import { useFeedbackStore } from '@/stores/feedback'
import {
  coreBusinessApi,
  type ExamItem,
  type ExamSummaryData,
  type StudentItem
} from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import { downloadCsvTemplate } from '@/utils/csvTemplate'
import { formatLocalDate, localizeSubject } from '@/utils/displayLabels'
import { getLastSubject, saveLastSubject } from '@/utils/lastSubject'
import SimpleBarChart from '@/components/charts/SimpleBarChart.vue'
import SubjectSelect from '@/components/forms/SubjectSelect.vue'
import TablePagination from '@/components/tables/TablePagination.vue'
import WrongQuestionsPanel from '@/components/business/grades/WrongQuestionsPanel.vue'

const classroom = useClassroomStore()
const feedback = useFeedbackStore()
const { t, isEnglish } = useI18n()

const exams = ref<ExamItem[]>([])
const students = ref<StudentItem[]>([])
const activeExamId = ref('')
const summary = ref<ExamSummaryData | null>(null)
const loadingExams = ref(false)
const loadingDetail = ref(false)
const showBatchDialog = ref(false)
const batchRows = ref<{ student_id: string; student_name: string; score: number | null; comment: string }[]>([])

const activeExam = computed(() => exams.value.find((e) => e.id === activeExamId.value) || null)
const activeExamFullScore = computed(() => activeExam.value?.full_score || summary.value?.exam?.full_score || 100)

const currentPage = ref(1)
const pageSize = ref(10)
const pagedScores = computed(() => {
  const items = summary.value?.items || []
  const start = (currentPage.value - 1) * pageSize.value
  return items.slice(start, start + pageSize.value)
})

const form = reactive({
  title: '',
  subject: getLastSubject(),
  exam_date: formatLocalDate(),
  full_score: 100,
  pass_score: 60,
  excellent_score: 85
})

function onFullScoreChange(val: number | undefined) {
  const full = Number(val) || 100
  form.pass_score = Math.round(full * 0.6)
  form.excellent_score = Math.round(full * 0.85)
}

function resolveThresholdScore(raw: number | string | null | undefined, fallback: number): number {
  if (raw === '' || raw === null || raw === undefined) return fallback
  const parsed = Number(raw)
  return Number.isNaN(parsed) ? fallback : parsed
}

const distribution = computed(() => {
  const full = summary.value?.exam?.full_score || 100
  const t60 = Math.round(full * 0.6)
  const t70 = Math.round(full * 0.7)
  const t80 = Math.round(full * 0.8)
  const t90 = Math.round(full * 0.9)
  const buckets = [0, 0, 0, 0, 0]
  for (const item of summary.value?.items || []) {
    if (item.score < t60) buckets[0]++
    else if (item.score < t70) buckets[1]++
    else if (item.score < t80) buckets[2]++
    else if (item.score < t90) buckets[3]++
    else buckets[4]++
  }
  return {
    labels: [`<${t60}`, `${t60}-${t70 - 1}`, `${t70}-${t80 - 1}`, `${t80}-${t90 - 1}`, `${t90}-${full}`],
    values: buckets
  }
})

let loadSeq = 0
let summarySeq = 0
let detailAbort: AbortController | null = null
const creatingExam = ref(false)
const savingScores = ref(false)
const importingScores = ref(false)
const actingExam = ref(false)
const showEditExamDialog = ref(false)
const editExamForm = reactive({
  id: '',
  title: '',
  subject: '数学',
  exam_date: '',
  full_score: 100,
  pass_score: 60,
  excellent_score: 85
})

function abortExamDetail() {
  if (detailAbort) {
    detailAbort.abort()
    detailAbort = null
  }
}

async function reloadExamsOnly(targetClassId = classroom.activeClassId) {
  if (!targetClassId) return
  const seq = ++loadSeq
  try {
    const exList = await coreBusinessApi.listExams(targetClassId)
    if (seq !== loadSeq || classroom.activeClassId !== targetClassId) return
    exams.value = exList
  } catch (err: unknown) {
    if (seq === loadSeq && !axios.isCancel(err)) feedback.error(t('pages.action_failed'))
  }
}

async function loadExamDetail(eid: string) {
  abortExamDetail()
  const seq = ++summarySeq
  const cid = classroom.activeClassId
  if (!cid || !eid) {
    summary.value = null
    return
  }
  const controller = new AbortController()
  detailAbort = controller
  loadingDetail.value = true
  try {
    const sum = await coreBusinessApi.getExamSummary(eid, controller.signal)
    if (seq !== summarySeq || classroom.activeClassId !== cid || activeExamId.value !== eid) return
    summary.value = sum
  } catch (err: unknown) {
    if (seq !== summarySeq || axios.isCancel(err)) return
    summary.value = null
    feedback.error(t('pages.action_failed'))
  } finally {
    if (detailAbort === controller) detailAbort = null
    if (seq === summarySeq) loadingDetail.value = false
  }
}

async function loadExams() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++loadSeq
  loadingExams.value = true
  try {
    const [exList, stuList] = await Promise.all([
      coreBusinessApi.listExams(targetClassId),
      coreBusinessApi.listStudents(targetClassId)
    ])
    if (seq !== loadSeq || classroom.activeClassId !== targetClassId) return
    exams.value = exList
    students.value = stuList
    if (exList.length > 0 && !activeExamId.value) {
      activeExamId.value = exList[0].id
      return
    }
    if (activeExamId.value && !exList.some((e) => e.id === activeExamId.value)) {
      activeExamId.value = exList[0]?.id || ''
      return
    }
    await loadExamDetail(activeExamId.value)
  } catch (err: unknown) {
    if (seq === loadSeq && !axios.isCancel(err)) feedback.error(t('pages.action_failed'))
  } finally {
    if (seq === loadSeq) loadingExams.value = false
  }
}

async function onCreateExam() {
  if (creatingExam.value) return
  const targetClassId = classroom.activeClassId
  if (!targetClassId || !form.title.trim()) {
    feedback.warning(t('pages.grades_enter_exam_title'))
    return
  }
  creatingExam.value = true
  saveLastSubject(form.subject)
  try {
    const fullScore = Number(form.full_score) || 100
    const created = await coreBusinessApi.createExam(targetClassId, {
      title: form.title.trim(),
      subject: form.subject,
      exam_date: form.exam_date,
      full_score: fullScore,
      pass_score: resolveThresholdScore(form.pass_score, Math.round(fullScore * 0.6)),
      excellent_score: resolveThresholdScore(form.excellent_score, Math.round(fullScore * 0.85))
    })
    if (classroom.activeClassId !== targetClassId) return
    form.title = ''
    activeExamId.value = created.id
    feedback.success(t('pages.grades_exam_created'))
    await reloadExamsOnly(targetClassId)
  } catch (err) {
    if (classroom.activeClassId !== targetClassId) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    creatingExam.value = false
  }
}

function openEditExam() {
  const ex = activeExam.value
  if (!ex) return
  editExamForm.id = ex.id
  editExamForm.title = ex.title
  editExamForm.subject = ex.subject
  editExamForm.exam_date = (ex.exam_date || '').slice(0, 10)
  editExamForm.full_score = ex.full_score
  editExamForm.pass_score = ex.pass_score
  editExamForm.excellent_score = ex.excellent_score
  showEditExamDialog.value = true
}

async function onSaveEditExam() {
  if (!editExamForm.id || !editExamForm.title.trim() || actingExam.value) return
  actingExam.value = true
  try {
    const fullScore = Number(editExamForm.full_score) || 100
    await coreBusinessApi.updateExam(editExamForm.id, {
      title: editExamForm.title.trim(),
      subject: editExamForm.subject,
      exam_date: editExamForm.exam_date,
      full_score: fullScore,
      pass_score: resolveThresholdScore(editExamForm.pass_score, Math.round(fullScore * 0.6)),
      excellent_score: resolveThresholdScore(editExamForm.excellent_score, Math.round(fullScore * 0.85))
    })
    showEditExamDialog.value = false
    feedback.success(t('aligned.examUpdated'))
    await reloadExamsOnly()
    await loadExamDetail(editExamForm.id)
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingExam.value = false
  }
}

async function onDeleteExam() {
  const ex = activeExam.value
  if (!ex || actingExam.value) return
  try {
    await ElMessageBox.confirm(t('aligned.deleteExamConfirm', { title: ex.title }), t('aligned.deleteExam'), {
      type: 'warning'
    })
  } catch {
    return
  }
  actingExam.value = true
  try {
    await coreBusinessApi.deleteExam(ex.id)
    feedback.success(t('aligned.examDeleted'))
    activeExamId.value = ''
    summary.value = null
    await loadExams()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingExam.value = false
  }
}

function openBatchEntry() {
  const scoreMap = new Map((summary.value?.items || []).map((i) => [i.student_id, i]))
  batchRows.value = students.value.map((s) => ({
    student_id: s.id,
    student_name: s.name,
    score: scoreMap.has(s.id) ? (scoreMap.get(s.id)?.score ?? null) : null,
    comment: scoreMap.get(s.id)?.comment || ''
  }))
  showBatchDialog.value = true
}

async function onSaveBatchScores() {
  const targetExamId = activeExamId.value
  if (!targetExamId || savingScores.value) return
  const validRows = batchRows.value.filter(
    (r): r is { student_id: string; student_name: string; score: number; comment: string } =>
      typeof r.score === 'number' && Number.isFinite(r.score)
  )
  if (validRows.length === 0) {
    feedback.warning(t('pages.grades_at_least_one_score'))
    return
  }
  savingScores.value = true
  try {
    await coreBusinessApi.saveExamScores(
      targetExamId,
      validRows.map((r) => ({ student_id: r.student_id, score: r.score, comment: r.comment }))
    )
    showBatchDialog.value = false
    feedback.success(t('pages.grades_scores_saved'))
    if (activeExamId.value === targetExamId) await loadExamDetail(targetExamId)
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    savingScores.value = false
  }
}

const scoreImportInput = ref<HTMLInputElement | null>(null)
const exporting = ref(false)

async function onExportScores(format: 'xlsx' | 'csv' = 'xlsx') {
  if (!activeExamId.value || exporting.value) return
  exporting.value = true
  try {
    const fallbackTitle = activeExam.value ? `${activeExam.value.title}-${t('pages.grades_scores')}` : t('pages.grades_scores')
    await downloadAuthenticatedFile(`/exams/${activeExamId.value}/scores/export`, {
      params: { format },
      fallbackFilename: `${fallbackTitle}.${format}`
    })
    feedback.success(t('pages.grades_scores_exported', { p0: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    feedback.error(msg)
  } finally {
    exporting.value = false
  }
}

function onDownloadScoresTemplate() {
  const headers = isEnglish.value
    ? ['student_no', 'name', 'score', 'comment']
    : ['学号', '姓名', '分数', '评语']
  const rows =
    students.value.length > 0
      ? students.value.map((s) => [s.student_no || '', s.name, '', ''])
      : isEnglish.value
        ? [['202601', 'Alice', '92', 'Well done']]
        : [['202601', '张小明', '92', '计算准确，继续保持']]
  downloadCsvTemplate(t('ux.scoresTemplateFilename'), headers, rows)
  feedback.success(t('ux.templateDownloaded'))
}

async function onImportScoresFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  const targetExamId = activeExamId.value
  if (!file || !targetExamId || importingScores.value) return
  importingScores.value = true
  const fd = new FormData()
  fd.append('file', file)
  try {
    const r = await httpClient.post<
      ApiEnvelope<{
        imported: number
        error_count: number
        errors?: Array<{ row?: number; reason?: string }>
      }>
    >(`/exams/${targetExamId}/scores/import`, fd)
    const { imported, error_count, errors } = r.data.data
    if (error_count > 0) {
      const summaryMsg = t('pages.grades_imported_scores_unmatched', { p0: imported, p1: error_count })
      const previewList = (Array.isArray(errors) ? errors : [])
        .slice(0, 5)
        .map((item) => {
          const rowPrefix =
            typeof item.row === 'number' ? t('aligned.importErrorRowPrefix', { row: item.row }) : ''
          return `${rowPrefix}${item.reason || ''}`.trim()
        })
        .filter(Boolean)
      if (previewList.length > 0) {
        const moreCount = Math.max(0, error_count - previewList.length)
        const moreSuffix = moreCount > 0 ? t('aligned.importErrorMoreSuffix', { count: moreCount }) : ''
        feedback.warning(`${summaryMsg} — ${previewList.join('; ')}${moreSuffix}`)
      } else {
        feedback.warning(summaryMsg)
      }
    } else {
      feedback.success(t('pages.grades_imported_scores', { p0: imported }))
    }
    if (activeExamId.value === targetExamId) await loadExamDetail(targetExamId)
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.grades_import_failed_ensure_xlsx'))
  } finally {
    importingScores.value = false
    input.value = ''
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    loadSeq += 1
    summarySeq += 1
    abortExamDetail()
    activeExamId.value = ''
    exams.value = []
    students.value = []
    summary.value = null
    currentPage.value = 1
    if (id) void loadExams()
  },
  { immediate: true }
)

watch(activeExamId, (eid) => {
  currentPage.value = 1
  if (!eid) {
    summarySeq += 1
    abortExamDetail()
    summary.value = null
    return
  }
  void loadExamDetail(eid)
})

onMounted(async () => {
  await classroom.fetchClasses()
})

onBeforeUnmount(() => {
  summarySeq += 1
  abortExamDetail()
})
</script>

<template>
  <section aria-labelledby="grades-title">
    <h1 id="grades-title" class="page-heading">{{ t('pages.grades_exams_grades') }}</h1>
    <el-empty v-if="!classroom.activeClassId" :description="t('pages.attendance_leave_create_a_class_first')" />
    <template v-else>
      <div class="bar">
        <el-input v-model="form.title" :placeholder="t('pages.grades_exam_title')" style="width: 190px" />
        <SubjectSelect v-model="form.subject" />
        <el-input v-model="form.exam_date" type="date" style="width: 142px" :aria-label="t('aligned.examDate')" />
        <div class="score-field">
          <span>{{ t('pages.grades_full_score') }}</span>
          <el-input-number v-model="form.full_score" :min="10" :max="300" :step="10" size="small" style="width: 96px" @change="onFullScoreChange" />
        </div>
        <div class="score-field">
          <span>{{ t('aligned.passScore') }}</span>
          <el-input-number v-model="form.pass_score" :min="0" :max="form.full_score" :step="5" size="small" style="width: 90px" />
        </div>
        <div class="score-field">
          <span>{{ t('aligned.excellentScore') }}</span>
          <el-input-number v-model="form.excellent_score" :min="0" :max="form.full_score" :step="5" size="small" style="width: 90px" />
        </div>
        <el-button type="primary" :loading="creatingExam" :disabled="!classroom.activeClassId || creatingExam" @click="onCreateExam">
          {{ t('pages.grades_new_exam') }}
        </el-button>
      </div>

      <div class="bar">
        <el-select v-model="activeExamId" :placeholder="t('pages.grades_select_exam')" style="width: 230px">
          <el-option v-for="e in exams" :key="e.id" :value="e.id" :label="`${e.title} (${localizeSubject(e.subject)})`" />
        </el-select>
        <el-button :disabled="!activeExamId || actingExam" @click="openEditExam">{{ t('aligned.editExam') }}</el-button>
        <el-button type="danger" plain :disabled="!activeExamId || actingExam" @click="onDeleteExam">{{ t('aligned.deleteExam') }}</el-button>
        <el-button type="success" :disabled="!activeExamId || students.length === 0" @click="openBatchEntry">
          {{ t('pages.grades_batch_entry') }}
        </el-button>
        <el-button :loading="importingScores" :disabled="!activeExamId || importingScores" @click="scoreImportInput?.click()">
          {{ t('pages.grades_import') }}
        </el-button>
        <el-button @click="onDownloadScoresTemplate">
          {{ t('ux.downloadImportTemplate') }}
        </el-button>
        <el-dropdown :disabled="!activeExamId || exporting" @command="(fmt: 'xlsx' | 'csv') => onExportScores(fmt)">
          <el-button :loading="exporting" :disabled="!activeExamId">{{ t('pages.grades_export_excel') }}</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="xlsx">{{ t('pages.export_excel') }}</el-dropdown-item>
              <el-dropdown-item command="csv">{{ t('pages.export_csv') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <input
          ref="scoreImportInput"
          type="file"
          accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
          style="display: none"
          @change="onImportScoresFile"
        />
      </div>

      <div v-if="summary" class="w11-kpis">
        <div class="w11-kpi"><span>{{ t('pages.grades_count') }}</span><strong class="tc-num">{{ summary.stats.count }}</strong></div>
        <div class="w11-kpi primary"><span>{{ t('pages.grades_average') }}</span><strong class="tc-num">{{ summary.stats.average }}</strong></div>
        <div class="w11-kpi"><span>{{ t('pages.grades_high_low') }}</span><strong class="tc-num">{{ summary.stats.highest }} / {{ summary.stats.lowest }}</strong></div>
        <div class="w11-kpi success"><span>{{ t('pages.grades_pass_rate') }}</span><strong class="tc-num">{{ summary.stats.pass_rate }}%</strong></div>
        <div class="w11-kpi"><span>{{ t('pages.grades_excellent') }}</span><strong class="tc-num">{{ summary.stats.excellent_rate }}%</strong></div>
      </div>

      <div v-if="summary && summary.stats.count > 0" class="card">
        <SimpleBarChart :title="t('pages.grades_score_distribution')" :labels="distribution.labels" :values="distribution.values" />
      </div>

      <el-table v-if="summary" :data="pagedScores" v-loading="loadingExams || loadingDetail" stripe>
        <el-table-column prop="student_no" :label="t('pages.student_profile_id')" width="100" />
        <el-table-column prop="student_name" :label="t('pages.student_profile_name')" width="130" />
        <el-table-column prop="score" :label="t('pages.student_profile_score')" width="100" />
        <el-table-column prop="comment" :label="t('pages.grades_comment')" />
      </el-table>

      <TablePagination
        v-if="summary"
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :total="summary.items.length"
        style="margin-top: 12px"
      />

      <WrongQuestionsPanel
        :class-id="classroom.activeClassId"
        :exam-id="activeExamId"
        :students="students"
      />

      <el-dialog v-model="showBatchDialog" :title="t('pages.grades_batch_score_entry')" width="600px">
        <el-table :data="batchRows" max-height="360">
          <el-table-column prop="student_name" :label="t('pages.grades_student')" width="120" />
          <el-table-column :label="t('pages.grades_score')" width="150">
            <template #default="{ row }">
              <el-input-number v-model="row.score" :min="0" :max="activeExamFullScore" :step="0.5" :placeholder="t('pages.grades_score_placeholder')" size="small" />
            </template>
          </el-table-column>
          <el-table-column :label="t('pages.grades_comment')">
            <template #default="{ row }">
              <el-input v-model="row.comment" size="small" :placeholder="t('pages.grades_optional_comment')" />
            </template>
          </el-table-column>
        </el-table>
        <template #footer>
          <el-button @click="showBatchDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
          <el-button type="primary" :loading="savingScores" :disabled="savingScores" @click="onSaveBatchScores">
            {{ t('pages.grades_save_all') }}
          </el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="showEditExamDialog" :title="t('aligned.editExam')" width="460px">
        <el-form label-position="top">
          <el-form-item :label="t('pages.grades_exam_title')" required>
            <el-input v-model="editExamForm.title" />
          </el-form-item>
          <el-form-item :label="t('pages.schedule_seats_subject')">
            <SubjectSelect v-model="editExamForm.subject" width="100%" />
          </el-form-item>
          <el-form-item :label="t('aligned.examDate')">
            <el-input v-model="editExamForm.exam_date" type="date" />
          </el-form-item>
          <div class="edit-score-grid">
            <el-form-item :label="t('pages.grades_full_score')">
              <el-input-number v-model="editExamForm.full_score" :min="10" :max="300" style="width: 100%" />
            </el-form-item>
            <el-form-item :label="t('aligned.passScore')">
              <el-input-number v-model="editExamForm.pass_score" :min="0" :max="editExamForm.full_score" style="width: 100%" />
            </el-form-item>
            <el-form-item :label="t('aligned.excellentScore')">
              <el-input-number v-model="editExamForm.excellent_score" :min="0" :max="editExamForm.full_score" style="width: 100%" />
            </el-form-item>
          </div>
        </el-form>
        <template #footer>
          <el-button @click="showEditExamDialog = false">{{ t('common.cancel') }}</el-button>
          <el-button type="primary" :loading="actingExam" @click="onSaveEditExam">{{ t('common.save') }}</el-button>
        </template>
      </el-dialog>
    </template>
  </section>
</template>

<style scoped>
.page-heading {
  margin: 0 0 16px;
  font-size: 22px;
}
.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}
.score-field {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.edit-score-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.w11-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.w11-kpi {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: 10px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.w11-kpi span {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.w11-kpi strong {
  font-size: 20px;
  font-weight: 700;
  color: var(--tc-text-primary);
}
.w11-kpi.primary strong { color: var(--tc-brand-primary); }
.w11-kpi.success strong { color: #146c2e; }
@media (max-width: 900px) {
  .w11-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 16px;
  margin-bottom: 16px;
}
</style>
