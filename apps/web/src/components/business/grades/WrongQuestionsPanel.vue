<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import axios from 'axios'
import { useRouter } from 'vue-router'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'

interface WrongQuestionItem {
  exam_id: string | null
  exam_title: string
  subject: string
  question_no: string
  full_score: number
  wrong_count: number
  avg_score: number
  score_rate: number
  standard_answer: string
  sample_reasons: string[]
  students: string[]
}

const props = defineProps<{
  classId: string
  examId: string
  students: StudentItem[]
}>()

const router = useRouter()
const feedback = useFeedbackStore()
const { t, isEnglish } = useI18n()

const selectedStudentId = ref('')
const loading = ref(false)
const wrongItems = ref<WrongQuestionItem[]>([])
const selectedRows = ref<WrongQuestionItem[]>([])
const generatingPractice = ref(false)
const exportingPaper = ref(false)
const lastPracticeTitle = ref('')

let seq = 0
let abortCtrl: AbortController | null = null

function abortLoad() {
  if (abortCtrl) {
    abortCtrl.abort()
    abortCtrl = null
  }
}

async function loadWrongQuestions() {
  abortLoad()
  const mySeq = ++seq
  if (!props.classId) {
    wrongItems.value = []
    selectedRows.value = []
    return
  }
  const ctrl = new AbortController()
  abortCtrl = ctrl
  loading.value = true
  try {
    const params: { exam_id?: string; student_id?: string } = {}
    if (props.examId) params.exam_id = props.examId
    if (selectedStudentId.value) params.student_id = selectedStudentId.value
    const res = await coreBusinessApi.listWrongQuestions(props.classId, params, ctrl.signal)
    if (mySeq !== seq) return
    wrongItems.value = res.items || []
    selectedRows.value = []
  } catch (err: unknown) {
    if (mySeq !== seq || axios.isCancel(err)) return
    wrongItems.value = []
  } finally {
    if (abortCtrl === ctrl) abortCtrl = null
    if (mySeq === seq) loading.value = false
  }
}

function onSelectionChange(rows: WrongQuestionItem[]) {
  selectedRows.value = rows
}

async function onGeneratePractice() {
  if (!props.classId || generatingPractice.value) return
  generatingPractice.value = true
  try {
    const questionNos = Array.from(new Set(selectedRows.value.map((r) => r.question_no)))
    const res = await coreBusinessApi.generateWrongQuestionPractice(props.classId, {
      exam_id: props.examId || undefined,
      student_id: selectedStudentId.value || undefined,
      ...(questionNos.length > 0 ? { question_nos: questionNos } : {})
    })
    lastPracticeTitle.value = res.title
    feedback.success(t('pages.grades_practice_generated', { p0: res.title, p1: res.question_count }), {
      actionLabel: t('aligned.goToTeachingHomework'),
      onAction: () => {
        void router.push('/teaching')
      }
    })
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    generatingPractice.value = false
  }
}

async function onExportPaper(format: 'md' | 'csv') {
  if (!props.classId || exportingPaper.value) return
  exportingPaper.value = true
  try {
    const params: Record<string, string> = { format }
    if (props.examId) params.exam_id = props.examId
    if (selectedStudentId.value) params.student_id = selectedStudentId.value
    await downloadAuthenticatedFile(`/classes/${props.classId}/wrong-questions/export`, {
      params,
      fallbackFilename: `wrong-questions.${format}`
    })
    feedback.success(t('aligned.wrongPaperExported', { format: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    feedback.error(msg)
  } finally {
    exportingPaper.value = false
  }
}

watch(
  () => props.classId,
  () => {
    selectedStudentId.value = ''
    lastPracticeTitle.value = ''
    void loadWrongQuestions()
  },
  { immediate: true }
)

watch([() => props.examId, selectedStudentId], () => {
  void loadWrongQuestions()
})

onBeforeUnmount(() => {
  seq += 1
  abortLoad()
})
</script>

<template>
  <div class="card wq-card" v-loading="loading">
    <div class="wq-head">
      <div class="wq-title-group">
        <strong class="wq-title">{{ t('pages.grades_wrong_questions_title') }}</strong>
        <el-select
          v-model="selectedStudentId"
          size="small"
          clearable
          filterable
          :placeholder="t('aligned.filterByStudent')"
          style="width: 170px"
        >
          <el-option value="" :label="t('aligned.allStudents')" />
          <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
        </el-select>
      </div>
      <div class="wq-actions">
        <el-dropdown
          :disabled="wrongItems.length === 0 || exportingPaper"
          @command="(fmt: 'md' | 'csv') => onExportPaper(fmt)"
        >
          <el-button size="small" :loading="exportingPaper" :disabled="wrongItems.length === 0">
            {{ t('aligned.exportWrongPaper') }}
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="md">{{ t('aligned.exportMarkdown') }}</el-dropdown-item>
              <el-dropdown-item command="csv">{{ t('aligned.exportCsv') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button
          type="primary"
          size="small"
          :disabled="wrongItems.length === 0"
          :loading="generatingPractice"
          @click="onGeneratePractice"
        >
          {{ t('pages.grades_generate_practice') }}
        </el-button>
      </div>
    </div>

    <div v-if="wrongItems.length > 0" class="wq-hint">
      <span>{{ t('aligned.practiceSelectedHint', { count: selectedRows.length }) }}</span>
      <el-button v-if="lastPracticeTitle" link type="primary" size="small" @click="router.push('/teaching')">
        {{ t('aligned.goToTeachingHomework') }} →
      </el-button>
    </div>

    <el-empty v-if="wrongItems.length === 0" :description="t('pages.grades_wrong_questions_empty')" :image-size="60" />

    <el-table v-else :data="wrongItems" stripe size="small" @selection-change="onSelectionChange">
      <el-table-column type="selection" width="42" />
      <el-table-column prop="question_no" :label="t('pages.grades_question_no')" width="76" />
      <el-table-column prop="exam_title" :label="t('pages.grades_exam_title')" min-width="125" />
      <el-table-column prop="wrong_count" :label="t('pages.grades_wrong_count')" width="84" />
      <el-table-column :label="t('pages.grades_score_rate')" width="102">
        <template #default="{ row }">{{ row.score_rate }}%</template>
      </el-table-column>
      <el-table-column :label="t('aligned.missedStudents')" min-width="150">
        <template #default="{ row }">
          <div v-if="row.students && row.students.length > 0" class="stu-tags">
            <el-tag v-for="name in row.students.slice(0, 6)" :key="name" size="small" type="warning" effect="plain">
              {{ name }}
            </el-tag>
            <el-tag v-if="row.students.length > 6" size="small" type="info">+{{ row.students.length - 6 }}</el-tag>
          </div>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column prop="standard_answer" :label="t('pages.grades_std_answer')" min-width="105" />
      <el-table-column :label="t('pages.grades_typical_reason')" min-width="170">
        <template #default="{ row }">{{ (row.sample_reasons || []).join(isEnglish ? '; ' : '；') || '-' }}</template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.wq-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 16px;
  margin-top: 16px;
}
.wq-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 10px;
}
.wq-title-group,
.wq-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.wq-title {
  font-size: 16px;
}
.wq-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--tc-text-secondary);
  margin-bottom: 10px;
}
.stu-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
</style>
