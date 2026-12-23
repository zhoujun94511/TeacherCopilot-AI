<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type HomeworkStatsData, type StudentItem } from '@/api/modules/coreBusiness'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'
import { localizeSubject } from '@/utils/displayLabels'
import { getLastSubject, saveLastSubject } from '@/utils/lastSubject'
import SubjectSelect from '@/components/forms/SubjectSelect.vue'
import TablePagination from '@/components/tables/TablePagination.vue'

export interface HomeworkItem {
  id: string
  title: string
  subject: string
  content?: string | null
  due_at?: string | null
  status: string
  has_answer_ref: boolean
}

interface SubRowItem {
  student_id: string
  student_name: string
  status: 'pending' | 'submitted' | 'graded' | 'missing'
  score: number | null
  scoreEdited: boolean
  feedback: string
}

const props = defineProps<{
  classId: string
  homeworks: HomeworkItem[]
  students: StudentItem[]
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

const hwForm = reactive({ title: '', subject: getLastSubject(), due_date: '', content: '' })
const hwPage = ref(1)
const hwPageSize = ref(10)
const creatingHomework = ref(false)
const actingHwId = ref<string | null>(null)
const remindingHomeworkId = ref<string | null>(null)
const statsByHwId = ref<Record<string, HomeworkStatsData>>({})

const pagedHomeworks = computed(() =>
  props.homeworks.slice((hwPage.value - 1) * hwPageSize.value, hwPage.value * hwPageSize.value)
)

let statsSeq = 0
async function loadVisibleStats(rows: HomeworkItem[]) {
  const seq = ++statsSeq
  const toFetch = rows.filter((r) => !statsByHwId.value[r.id])
  if (toFetch.length === 0) return
  const results = await Promise.allSettled(toFetch.map((r) => coreBusinessApi.getHomeworkStats(r.id)))
  if (seq !== statsSeq) return
  const next = { ...statsByHwId.value }
  results.forEach((res, idx) => {
    if (res.status === 'fulfilled' && res.value) {
      next[toFetch[idx].id] = res.value
    }
  })
  statsByHwId.value = next
}

watch(
  pagedHomeworks,
  (rows) => {
    if (rows.length > 0) void loadVisibleStats(rows)
  },
  { immediate: true }
)

watch(
  () => props.classId,
  () => {
    statsSeq += 1
    statsByHwId.value = {}
    hwPage.value = 1
    showSubDrawer.value = false
    activeHomework.value = null
  }
)

async function refreshHomeworkStat(hwId: string) {
  try {
    const stat = await coreBusinessApi.getHomeworkStats(hwId)
    statsByHwId.value = { ...statsByHwId.value, [hwId]: stat }
  } catch {
    // ignore if stats endpoint unavailable
  }
}

async function onCreateHomework() {
  if (creatingHomework.value) return
  if (!props.classId || !hwForm.title.trim()) {
    feedback.warning(t('pages.teaching_extende_enter_homework_title'))
    return
  }
  creatingHomework.value = true
  saveLastSubject(hwForm.subject)
  try {
    await httpClient.post(`/classes/${props.classId}/homeworks`, {
      title: hwForm.title.trim(),
      subject: hwForm.subject,
      content: hwForm.content.trim() || null,
      due_at: hwForm.due_date ? `${hwForm.due_date}T23:59:59Z` : null
    })
    hwForm.title = ''
    hwForm.due_date = ''
    hwForm.content = ''
    feedback.success(t('pages.teaching_extende_homework_published'))
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    creatingHomework.value = false
  }
}

const editDialogOpen = ref(false)
const editHw = reactive({ id: '', title: '', subject: '数学', due_date: '', content: '', status: 'published' })

function openEditHomework(hw: HomeworkItem) {
  editHw.id = hw.id
  editHw.title = hw.title
  editHw.subject = hw.subject || '数学'
  editHw.due_date = (hw.due_at || '').slice(0, 10)
  editHw.content = hw.content || ''
  editHw.status = hw.status || 'published'
  editDialogOpen.value = true
}

async function onSaveEditHomework() {
  if (!editHw.id || !editHw.title.trim() || actingHwId.value) return
  actingHwId.value = editHw.id
  try {
    await coreBusinessApi.updateHomework(editHw.id, {
      title: editHw.title.trim(),
      subject: editHw.subject,
      content: editHw.content.trim() || null,
      due_at: editHw.due_date ? `${editHw.due_date}T23:59:59Z` : null,
      status: editHw.status
    })
    editDialogOpen.value = false
    feedback.success(t('aligned.homeworkUpdated'))
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingHwId.value = null
  }
}

async function onToggleHomeworkStatus(hw: HomeworkItem) {
  if (actingHwId.value) return
  const nextStatus = hw.status === 'closed' ? 'published' : 'closed'
  actingHwId.value = hw.id
  try {
    await coreBusinessApi.updateHomework(hw.id, { status: nextStatus })
    feedback.success(t('aligned.homeworkUpdated'))
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingHwId.value = null
  }
}

async function onDeleteHomework(hw: HomeworkItem) {
  if (actingHwId.value) return
  try {
    await ElMessageBox.confirm(t('aligned.deleteHomeworkConfirm', { title: hw.title }), t('common.delete'), {
      type: 'warning'
    })
  } catch {
    return
  }
  actingHwId.value = hw.id
  try {
    await coreBusinessApi.deleteHomework(hw.id)
    feedback.success(t('aligned.homeworkDeleted'))
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    actingHwId.value = null
  }
}

const showSubDrawer = ref(false)
const activeHomework = ref<HomeworkItem | null>(null)
const subRows = ref<SubRowItem[]>([])
const subSearch = ref('')
const initialSubSnapshot = ref('')
const loadingSubs = ref(false)
const savingSubs = ref(false)
let subLoadSeq = 0

const filteredSubRows = computed(() => {
  const q = subSearch.value.trim().toLowerCase()
  if (!q) return subRows.value
  return subRows.value.filter((r) => r.student_name.toLowerCase().includes(q))
})

function serializeSubRows(rows: SubRowItem[]): string {
  return JSON.stringify(
    rows.map((r) => ({ id: r.student_id, s: r.status, sc: r.score, fb: r.feedback }))
  )
}

const hasUnsavedSubChanges = computed(
  () => Boolean(initialSubSnapshot.value) && serializeSubRows(subRows.value) !== initialSubSnapshot.value
)

async function handleSubDrawerBeforeClose(done: () => void) {
  if (!hasUnsavedSubChanges.value || savingSubs.value) {
    done()
    return
  }
  try {
    await ElMessageBox.confirm(t('ux.hwUnsavedBody'), t('ux.hwUnsavedTitle'), {
      type: 'warning',
      confirmButtonText: t('ux.hwDiscardAndClose'),
      cancelButtonText: t('ux.hwKeepEditing')
    })
    done()
  } catch {
    // keep drawer open
  }
}

function setRowStatus(row: SubRowItem, next: 'submitted' | 'missing' | 'graded') {
  row.status = next
}

async function openHomeworkSubmissions(hw: HomeworkItem) {
  const seq = ++subLoadSeq
  activeHomework.value = hw
  subRows.value = []
  subSearch.value = ''
  initialSubSnapshot.value = ''
  loadingSubs.value = true
  showSubDrawer.value = true
  try {
    const r = await httpClient.get<
      ApiEnvelope<{
        items: { student_id: string; student_name: string; status: string; score?: number | null; feedback: string | null }[]
      }>
    >(`/homeworks/${hw.id}/submissions`)
    if (seq !== subLoadSeq) return
    const existingMap = new Map(r.data.data.items.map((x) => [x.student_id, x]))
    subRows.value = props.students.map((s) => {
      const ex = existingMap.get(s.id)
      const st =
        ex?.status === 'submitted' || ex?.status === 'graded' || ex?.status === 'missing' ? ex.status : 'pending'
      return {
        student_id: s.id,
        student_name: s.name,
        status: st,
        score: ex?.score ?? null,
        scoreEdited: false,
        feedback: ex?.feedback || ''
      }
    })
    initialSubSnapshot.value = serializeSubRows(subRows.value)
  } catch {
    if (seq === subLoadSeq) feedback.error(t('pages.action_failed'))
  } finally {
    if (seq === subLoadSeq) loadingSubs.value = false
  }
}

function markAllSubmitted() {
  for (const row of subRows.value) {
    if (row.status === 'pending' || row.status === 'missing') {
      row.status = 'submitted'
    }
  }
  feedback.success(t('aligned.allMarkedSubmitted'))
}

async function onSaveHomeworkSubmissions() {
  if (!activeHomework.value || savingSubs.value || loadingSubs.value || subRows.value.length === 0) return
  const hwId = activeHomework.value.id
  savingSubs.value = true
  try {
    await httpClient.put(`/homeworks/${hwId}/submissions`, {
      submissions: subRows.value.map((r) => ({
        student_id: r.student_id,
        status: r.status,
        ...(r.score !== null || r.scoreEdited ? { score: r.score } : {}),
        feedback: r.feedback.trim() || null
      }))
    })
    initialSubSnapshot.value = serializeSubRows(subRows.value)
    showSubDrawer.value = false
    feedback.success(t('pages.hw_submissions_saved'))
    void refreshHomeworkStat(hwId)
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    savingSubs.value = false
  }
}

const showRemindDialog = ref(false)
const remindResult = ref<{
  unsubmitted_count: number
  unsubmitted_students: { id: string; student_no: string; name: string }[]
  draft_notice: string
} | null>(null)

async function onRemindHomework(hwId: string) {
  if (remindingHomeworkId.value) return
  remindingHomeworkId.value = hwId
  try {
    const res = await coreBusinessApi.remindHomework(hwId)
    if (res.unsubmitted_count > 0) {
      remindResult.value = res
      showRemindDialog.value = true
    } else {
      feedback.success(t('pages.teaching_extende_all_students_have_submitted'))
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    remindingHomeworkId.value = null
  }
}

async function copyRemindNotice() {
  if (!remindResult.value?.draft_notice) return
  try {
    await navigator.clipboard.writeText(remindResult.value.draft_notice)
    feedback.success(t('pages.hw_remind_copied'))
  } catch {
    feedback.warning(t('pages.action_failed'))
  }
}

function homeworkStatusLabel(status: string): string {
  if (status === 'published' || status === 'open') return t('pages.teaching_extende_published')
  if (status === 'draft') return t('pages.teaching_extende_draft')
  if (status === 'closed') return t('pages.teaching_extende_closed')
  return status
}
</script>

<template>
  <div>
    <el-empty v-if="!classId" :description="t('pages.attendance_leave_create_a_class_first')" />
    <template v-else>
    <div class="toolbar-card toolbar-stack">
      <div class="toolbar-row">
        <el-input v-model="hwForm.title" :placeholder="t('pages.teaching_extende_homework_title')" style="width: 240px" />
        <SubjectSelect v-model="hwForm.subject" />
        <el-input v-model="hwForm.due_date" type="date" style="width: 150px" :aria-label="t('aligned.dueDate')" />
        <el-button type="primary" :loading="creatingHomework" :disabled="!classId || creatingHomework" @click="onCreateHomework">
          {{ t('pages.teaching_extende_publish') }}
        </el-button>
      </div>
      <el-input v-model="hwForm.content" type="textarea" :rows="2" :placeholder="t('homework.contentPlaceholder')" />
    </div>

    <div class="table-card">
      <el-table :data="pagedHomeworks">
        <el-table-column :label="t('pages.teaching_extende_title')" min-width="230">
          <template #default="{ row }">
            <div class="hw-title">{{ row.title }}</div>
            <div v-if="row.content" class="hw-preview">{{ row.content }}</div>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.schedule_seats_subject')" width="96">
          <template #default="{ row }">
            <el-tag size="small">{{ localizeSubject(row.subject) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('aligned.dueDate')" width="116">
          <template #default="{ row }">
            <span class="tc-num">{{ row.due_at ? row.due_at.slice(0, 10) : '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('aligned.completionRate')" width="145">
          <template #default="{ row }">
            <template v-if="statsByHwId[row.id]">
              <el-tag
                size="small"
                :type="
                  (statsByHwId[row.id].completion_rate ?? 0) >= 100
                    ? 'success'
                    : (statsByHwId[row.id].completion_rate ?? 0) >= 60
                      ? 'warning'
                      : 'info'
                "
              >
                {{
                  t('aligned.submittedRatio', {
                    submitted: statsByHwId[row.id].completed ?? statsByHwId[row.id].submitted_count ?? 0,
                    total: statsByHwId[row.id].total ?? statsByHwId[row.id].total_students ?? 0,
                    rate: Math.round(statsByHwId[row.id].completion_rate ?? 0)
                  })
                }}
              </el-tag>
            </template>
            <span v-else class="muted-text">—</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.student_profile_status')" width="96">
          <template #default="{ row }">
            <el-tag :type="row.status === 'published' || row.status === 'open' ? 'success' : 'info'" size="small">
              {{ homeworkStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.grading_studio_actions')" width="300" align="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openHomeworkSubmissions(row)">{{ t('pages.hw_submissions_btn') }}</el-button>
            <el-button
              link
              type="primary"
              :loading="remindingHomeworkId === row.id"
              :disabled="Boolean(remindingHomeworkId)"
              @click="onRemindHomework(row.id)"
            >
              {{ t('pages.teaching_extende_remind_unsubmitted') }}
            </el-button>
            <el-button link @click="openEditHomework(row)">{{ t('aligned.editHomework') }}</el-button>
            <el-button link type="warning" :disabled="Boolean(actingHwId)" @click="onToggleHomeworkStatus(row)">
              {{ row.status === 'closed' ? t('aligned.reopenHomework') : t('aligned.closeHomework') }}
            </el-button>
            <el-button link type="danger" :disabled="Boolean(actingHwId)" @click="onDeleteHomework(row)">
              {{ t('common.delete') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <TablePagination
      v-model:current-page="hwPage"
      v-model:page-size="hwPageSize"
      :total="homeworks.length"
      style="margin-top: 12px"
    />
    </template>

    <el-drawer
      v-model="showSubDrawer"
      :title="`${activeHomework?.title || ''} · ${t('pages.hw_submissions_title')}`"
      size="660px"
      :before-close="handleSubDrawerBeforeClose"
    >
      <div class="drawer-top-bar">
        <el-input
          v-model="subSearch"
          size="small"
          clearable
          :placeholder="t('ux.hwSearchStudentPlaceholder')"
          style="width: 220px"
        />
        <el-button size="small" type="success" plain :disabled="loadingSubs || subRows.length === 0" @click="markAllSubmitted">
          {{ t('aligned.markAllSubmitted') }}
        </el-button>
      </div>
      <el-table :data="filteredSubRows" v-loading="loadingSubs" size="small">
        <el-table-column prop="student_name" :label="t('pages.grades_student')" width="110" />
        <el-table-column :label="t('pages.student_profile_status')" width="196">
          <template #default="{ row }">
            <div class="sub-toggle-group">
              <button
                type="button"
                class="sub-toggle-btn ok"
                :class="{ active: row.status === 'submitted' || row.status === 'graded' }"
                @click="setRowStatus(row, 'submitted')"
              >
                ✓ {{ row.status === 'graded' ? t('ux.hwGradedShort') : t('ux.hwSubmittedShort') }}
              </button>
              <button
                type="button"
                class="sub-toggle-btn miss"
                :class="{ active: row.status === 'pending' || row.status === 'missing' }"
                @click="setRowStatus(row, 'missing')"
              >
                ✗ {{ t('ux.hwMissingShort') }}
              </button>
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.hw_submission_score')" width="106">
          <template #default="{ row }">
            <el-input-number
              :model-value="row.score ?? undefined"
              :min="0"
              :max="9999"
              :precision="1"
              :controls="false"
              size="small"
              style="width: 82px"
              placeholder="—"
              @update:model-value="(val: number | undefined) => { row.score = val ?? null; row.scoreEdited = true }"
            />
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.classes_students_notes')">
          <template #default="{ row }">
            <el-input v-model="row.feedback" size="small" />
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="handleSubDrawerBeforeClose(() => { showSubDrawer = false })">{{ t('pages.grading_studio_cancel') }}</el-button>
        <el-button type="primary" :loading="savingSubs" :disabled="loadingSubs || subRows.length === 0 || savingSubs" @click="onSaveHomeworkSubmissions">
          {{ t('pages.classes_students_save') }}
        </el-button>
      </template>
    </el-drawer>

    <el-dialog v-model="editDialogOpen" :title="t('aligned.editHomework')" width="480px">
      <el-form label-position="top">
        <el-form-item :label="t('pages.teaching_extende_title')" required>
          <el-input v-model="editHw.title" />
        </el-form-item>
        <el-form-item :label="t('pages.schedule_seats_subject')">
          <SubjectSelect v-model="editHw.subject" width="100%" />
        </el-form-item>
        <el-form-item :label="t('aligned.dueDate')">
          <el-input v-model="editHw.due_date" type="date" />
        </el-form-item>
        <el-form-item :label="t('aligned.contentPreview')">
          <el-input v-model="editHw.content" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogOpen = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" :loading="Boolean(actingHwId)" @click="onSaveEditHomework">{{ t('common.save') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showRemindDialog" :title="t('pages.hw_remind_dialog_title')" width="480px">
      <div v-if="remindResult" style="display: flex; flex-direction: column; gap: 12px">
        <div style="display: flex; flex-wrap: wrap; gap: 6px">
          <el-tag v-for="stu in remindResult.unsubmitted_students" :key="stu.id" size="small" type="warning">{{ stu.name }}</el-tag>
        </div>
        <el-input :model-value="remindResult.draft_notice" type="textarea" :rows="5" readonly />
      </div>
      <template #footer>
        <el-button @click="showRemindDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
        <el-button type="primary" @click="copyRemindNotice">{{ t('pages.hw_remind_copy') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.toolbar-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 14px;
}
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.table-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.hw-title {
  font-weight: 600;
  color: var(--tc-text-primary);
}
.hw-preview {
  font-size: 12px;
  color: var(--tc-text-secondary);
  margin-top: 2px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.muted-text {
  color: var(--tc-text-muted);
}
.drawer-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}
.sub-toggle-group {
  display: inline-flex;
  gap: 6px;
}
.sub-toggle-btn {
  border: 1px solid var(--tc-border-default);
  border-radius: 6px;
  padding: 3px 9px;
  font-size: 12px;
  font-weight: 600;
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
  cursor: pointer;
}
.sub-toggle-btn.ok.active {
  background: #15803d;
  border-color: #15803d;
  color: #ffffff;
}
.sub-toggle-btn.miss.active {
  background: #dc2626;
  border-color: #dc2626;
  color: #ffffff;
}
</style>
