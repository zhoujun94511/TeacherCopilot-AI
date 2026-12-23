<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import { useFeedbackStore } from '@/stores/feedback'
import { Plus, Search } from '@element-plus/icons-vue'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import { downloadCsvTemplate } from '@/utils/csvTemplate'
import StudentProfileDrawer from '@/components/business/StudentProfileDrawer.vue'
import GradeLevelSelect from '@/components/forms/GradeLevelSelect.vue'
import TablePagination from '@/components/tables/TablePagination.vue'

const classroom = useClassroomStore()
const { t, isEnglish } = useI18n()
const students = ref<StudentItem[]>([])
const loading = ref(false)
const keyword = ref('')
const genderFilter = ref<string>('all')
const currentPage = ref(1)
const pageSize = ref(10)
const showClassDialog = ref(false)
const editingClassId = ref<string | null>(null)
const showStudentDialog = ref(false)
const showProfileDrawer = ref(false)
const activeProfileStudentId = ref<string | null>(null)

const classForm = reactive({ name: '', grade_level: '' })
const editingStudentId = ref<string | null>(null)
const savingStudent = ref(false)
const studentForm = reactive({
  name: '',
  student_no: '',
  gender: '',
  birth_date: '',
  group_name: '',
  is_special_attention: false,
  special_tags: [] as string[],
  status: 'active',
  class_id: '',
  teacher_note: ''
})

function openAddStudent() {
  editingStudentId.value = null
  studentForm.name = ''
  studentForm.student_no = ''
  studentForm.gender = ''
  studentForm.birth_date = ''
  studentForm.group_name = ''
  studentForm.is_special_attention = false
  studentForm.special_tags = []
  studentForm.status = 'active'
  studentForm.class_id = classroom.activeClassId || ''
  studentForm.teacher_note = ''
  showStudentDialog.value = true
}

function openEditStudent(stu: StudentItem) {
  editingStudentId.value = stu.id
  studentForm.name = stu.name
  studentForm.student_no = stu.student_no || ''
  studentForm.gender = stu.gender || ''
  studentForm.birth_date = stu.birth_date || ''
  studentForm.group_name = stu.group_name || ''
  studentForm.is_special_attention = Boolean(stu.is_special_attention)
  studentForm.special_tags = Array.isArray(stu.special_tags) ? [...stu.special_tags] : []
  studentForm.status = stu.status || 'active'
  studentForm.class_id = stu.class_id
  studentForm.teacher_note = stu.teacher_note || ''
  showStudentDialog.value = true
}

const activeClassName = computed(
  () => classroom.classes.find((c) => c.id === classroom.activeClassId)?.name || t('pages.classes_students_current_class')
)

const filteredStudents = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return students.value.filter((s) => {
    if (genderFilter.value !== 'all' && s.gender !== genderFilter.value) return false
    if (!q) return true
    return (
      s.name.toLowerCase().includes(q) ||
      (s.student_no || '').toLowerCase().includes(q) ||
      (s.teacher_note || '').toLowerCase().includes(q) ||
      (s.special_tags || []).some((tag) => tag.toLowerCase().includes(q))
    )
  })
})

const pagedStudents = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredStudents.value.slice(start, start + pageSize.value)
})

watch([keyword, genderFilter], () => {
  currentPage.value = 1
})

function avatarColor(name: string): string {
  const palette = ['#165DFF', '#0EA5E9', '#15803D', '#D97706', '#7C3AED', '#DB2777']
  let hash = 0
  for (let i = 0; i < name.length; i++) hash = (hash * 31 + name.charCodeAt(i)) % palette.length
  return palette[Math.abs(hash) % palette.length]
}

function genderLabel(g: string | null): string {
  if (g === 'male') return t('pages.classes_students_male')
  if (g === 'female') return t('pages.classes_students_female')
  if (g === 'other') return t('pages.student_profile_other')
  return t('pages.classes_students_text')
}

function openStudentProfile(stu: StudentItem) {
  activeProfileStudentId.value = stu.id
  showProfileDrawer.value = true
}

let studentLoadSeq = 0

async function loadStudents() {
  const seq = ++studentLoadSeq
  const targetClassId = classroom.activeClassId
  if (!targetClassId) {
    students.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const fetched = await coreBusinessApi.listStudents(targetClassId)
    if (seq !== studentLoadSeq || classroom.activeClassId !== targetClassId) return
    students.value = fetched
  } catch (err: unknown) {
    if (seq === studentLoadSeq && classroom.activeClassId === targetClassId && !axios.isCancel(err)) {
      useFeedbackStore().error(t('pages.classes_students_failed_to_load_students'))
    }
  } finally {
    if (seq === studentLoadSeq) loading.value = false
  }
}

function openCreateClass() {
  editingClassId.value = null
  classForm.name = ''
  classForm.grade_level = ''
  showClassDialog.value = true
}

function openEditClass() {
  const cur = classroom.classes.find((c) => c.id === classroom.activeClassId)
  if (!cur) return
  editingClassId.value = cur.id
  classForm.name = cur.name
  classForm.grade_level = cur.grade_level || ''
  showClassDialog.value = true
}

const savingClass = ref(false)
const archivingClass = ref(false)
const deletingStudentId = ref<string | null>(null)

async function onSaveClass() {
  if (savingClass.value) return
  if (!classForm.name.trim()) return useFeedbackStore().warning(t('pages.classes_students_enter_class_name'))
  savingClass.value = true
  try {
    if (editingClassId.value) {
      await coreBusinessApi.updateClass(editingClassId.value, {
        name: classForm.name.trim(),
        grade_level: classForm.grade_level.trim() || null
      })
      await classroom.fetchClasses(true)
      useFeedbackStore().success(t('pages.class_updated'))
    } else {
      const created = await coreBusinessApi.createClass({
        name: classForm.name.trim(),
        grade_level: classForm.grade_level || undefined
      })
      await classroom.fetchClasses(true)
      classroom.activeClassId = created.id
      useFeedbackStore().success(t('pages.classes_students_class_created'))
    }
    classForm.name = ''
    classForm.grade_level = ''
    showClassDialog.value = false
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingClass.value = false
  }
}

async function onArchiveClass() {
  const targetClassId = editingClassId.value
  if (!targetClassId || archivingClass.value || savingClass.value) return
  archivingClass.value = true
  try {
    await ElMessageBox.confirm(
      t('pages.class_archive_confirm', { p0: activeClassName.value }),
      t('pages.class_archive'),
      {
        type: 'warning',
        confirmButtonText: t('pages.class_archive'),
        cancelButtonText: t('pages.grading_studio_cancel')
      }
    )
    await coreBusinessApi.archiveClass(targetClassId)
    showClassDialog.value = false
    await classroom.fetchClasses(true)
    useFeedbackStore().success(t('pages.class_archived'))
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    archivingClass.value = false
  }
}

async function onSaveStudent() {
  if (savingStudent.value) return
  if (!classroom.activeClassId || !studentForm.name.trim()) {
    return useFeedbackStore().warning(t('pages.classes_students_enter_student_name'))
  }
  savingStudent.value = true
  try {
    const cleanedTags = studentForm.special_tags.map((tag) => tag.trim()).filter(Boolean)
    if (editingStudentId.value) {
      await coreBusinessApi.updateStudent(editingStudentId.value, {
        name: studentForm.name.trim(),
        student_no: studentForm.student_no.trim() || null,
        gender: studentForm.gender || null,
        birth_date: studentForm.birth_date || null,
        group_name: studentForm.group_name.trim() || null,
        is_special_attention: studentForm.is_special_attention,
        special_tags: cleanedTags,
        status: studentForm.status,
        class_id: studentForm.class_id || classroom.activeClassId,
        teacher_note: studentForm.teacher_note.trim() || null
      })
      useFeedbackStore().success(t('pages.student_updated'))
    } else {
      await coreBusinessApi.createStudent(classroom.activeClassId, {
        name: studentForm.name.trim(),
        student_no: studentForm.student_no.trim() || undefined,
        gender: studentForm.gender || null,
        birth_date: studentForm.birth_date || null,
        group_name: studentForm.group_name.trim() || undefined,
        is_special_attention: studentForm.is_special_attention,
        special_tags: cleanedTags,
        teacher_note: studentForm.teacher_note.trim() || undefined
      })
      useFeedbackStore().success(t('pages.classes_students_student_added'))
    }
    showStudentDialog.value = false
    await loadStudents()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.student_save_failed'))
  } finally {
    savingStudent.value = false
  }
}

async function onDeleteStudent(stu: StudentItem) {
  if (deletingStudentId.value) return
  deletingStudentId.value = stu.id
  try {
    await ElMessageBox.confirm(
      t('pages.classes_students_delete_student_attendance_a', { p0: stu.name }),
      t('pages.classes_students_confirm_delete'),
      {
        type: 'warning',
        confirmButtonText: t('pages.classes_students_delete'),
        cancelButtonText: t('pages.grading_studio_cancel')
      }
    )
    await coreBusinessApi.deleteStudent(stu.id)
    useFeedbackStore().success(t('pages.classes_students_deleted'))
    await loadStudents()
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    deletingStudentId.value = null
  }
}

const studentImportInput = ref<HTMLInputElement | null>(null)
const exporting = ref(false)
const importingStudents = ref(false)

async function onExportStudents(format: 'xlsx' | 'csv' = 'xlsx') {
  if (!classroom.activeClassId || exporting.value) return
  exporting.value = true
  try {
    await downloadAuthenticatedFile(`/classes/${classroom.activeClassId}/students/export`, {
      params: { format },
      fallbackFilename: `${activeClassName.value}-${t('pages.classes_students_roster')}.${format}`
    })
    useFeedbackStore().success(t('pages.classes_students_roster_exported', { p0: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    useFeedbackStore().error(msg)
  } finally {
    exporting.value = false
  }
}

function onDownloadRosterTemplate() {
  const headers = isEnglish.value
    ? ['student_no', 'name', 'gender', 'group_name', 'teacher_note']
    : ['学号', '姓名', '性别', '分组', '备注']
  const sampleRows = isEnglish.value
    ? [['202601', 'Alice', 'female', 'Group A', 'Class monitor']]
    : [['202601', '张小明', '男', '第一组', '学习认真']]
  downloadCsvTemplate(t('ux.rosterTemplateFilename'), headers, sampleRows)
  useFeedbackStore().success(t('ux.templateDownloaded'))
}

async function onImportStudentsFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || !classroom.activeClassId || importingStudents.value) return
  importingStudents.value = true
  const fd = new FormData()
  fd.append('file', file)
  try {
    const r = await httpClient.post<ApiEnvelope<{ imported: number }>>(
      `/classes/${classroom.activeClassId}/students/import`,
      fd
    )
    useFeedbackStore().success(t('pages.classes_students_imported_students', { p0: r.data.data.imported }))
    await loadStudents()
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.classes_students_import_failed_ensure_xlsx'))
  } finally {
    importingStudents.value = false
    input.value = ''
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    currentPage.value = 1
    if (id) {
      void loadStudents()
    } else {
      studentLoadSeq += 1
      students.value = []
      loading.value = false
    }
  },
  { immediate: true }
)
onMounted(async () => {
  await classroom.fetchClasses()
})
</script>

<template>
  <section class="page-wrap" aria-labelledby="classes-title">
    <header class="w03-header">
      <div>
        <h1 id="classes-title" class="page-heading">
          {{ activeClassName }} · {{ t('pages.global_ai_student_roster') }}
        </h1>
        <p class="page-sub">
          <template v-if="isEnglish">
            <span class="tc-num">{{ students.length }}</span> students enrolled
          </template>
          <template v-else>
            共 <span class="tc-num">{{ students.length }}</span> 名在读学生
          </template>
        </p>
      </div>
      <div class="actions">
        <el-button :icon="Plus" @click="openCreateClass">{{ t('pages.classes_students_new_class') }}</el-button>
        <el-button :disabled="!classroom.activeClassId" @click="openEditClass">{{ t('pages.class_edit') }}</el-button>
        <el-dropdown
          :disabled="!classroom.activeClassId || students.length === 0 || exporting"
          @command="(fmt: 'xlsx' | 'csv') => onExportStudents(fmt)"
        >
          <el-button :loading="exporting" :disabled="!classroom.activeClassId || students.length === 0">
            {{ t('pages.classes_students_export') }}
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="xlsx">{{ t('pages.export_excel') }}</el-dropdown-item>
              <el-dropdown-item command="csv">{{ t('pages.export_csv') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button
          plain
          type="primary"
          :loading="importingStudents"
          :disabled="!classroom.activeClassId || importingStudents"
          @click="studentImportInput?.click()"
        >
          {{ t('pages.classes_students_import_excel_csv') }}
        </el-button>
        <el-button :disabled="!classroom.activeClassId" @click="onDownloadRosterTemplate">
          {{ t('ux.downloadImportTemplate') }}
        </el-button>
        <input
          ref="studentImportInput"
          type="file"
          accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
          style="display: none"
          @change="onImportStudentsFile"
        />
        <el-button type="primary" :icon="Plus" :disabled="!classroom.activeClassId" @click="openAddStudent">
          {{ t('pages.classes_students_add_student') }}
        </el-button>
      </div>
    </header>

    <div v-if="classroom.activeClassId" class="filter-toolbar">
      <div class="filter-left">
        <el-input
          v-model="keyword"
          :prefix-icon="Search"
          :placeholder="t('pages.classes_students_search_name_id_or')"
          clearable
          class="search-input"
        />
        <el-select v-model="genderFilter" class="filter-select" :aria-label="t('pages.classes_students_filter_by_gender')">
          <el-option value="all" :label="t('pages.classes_students_all_genders')" />
          <el-option value="male" :label="t('pages.classes_students_male')" />
          <el-option value="female" :label="t('pages.classes_students_female')" />
          <el-option value="other" :label="t('pages.student_profile_other')" />
        </el-select>
      </div>
      <span class="toolbar-meta tc-num">
        {{ t('pages.classes_students_students_name_pinned', { p0: filteredStudents.length }) }}
      </span>
    </div>

    <div v-if="!classroom.activeClassId" class="empty-surface">
      <el-empty :description="t('pages.classes_students_no_classes_yet_click')" />
    </div>

    <div v-else class="table-card">
      <el-table :data="pagedStudents" v-loading="loading" @row-dblclick="openStudentProfile">
        <el-table-column :label="t('pages.classes_students_student')" min-width="180" fixed="left">
          <template #default="{ row }">
            <div class="stu-cell">
              <span class="stu-avatar" :style="{ backgroundColor: avatarColor(row.name) }">
                {{ row.name.slice(0, 1) }}
              </span>
              <button type="button" class="stu-name-btn" @click="openStudentProfile(row)">
                {{ row.name }}
              </button>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="student_no" :label="t('pages.classes_students_student_id')" width="140">
          <template #default="{ row }">
            <span class="tc-num mono-no">{{ row.student_no || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.classes_students_gender')" width="84">
          <template #default="{ row }">
            <span class="gender-text">{{ genderLabel(row.gender) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.student_profile_status')" width="108">
          <template #default="{ row }">
            <span class="status-pill" :class="row.status === 'active' ? 'pill-ok' : 'pill-muted'">
              {{
                row.status === 'active'
                  ? t('pages.student_profile_active')
                  : row.status === 'transferred'
                    ? t('pages.student_status_transferred')
                    : t('pages.student_status_graduated')
              }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="teacher_note" :label="t('pages.classes_students_notes')" min-width="200">
          <template #default="{ row }">
            <div class="note-cell">
              <el-tag v-if="row.is_special_attention" size="small" type="warning" style="margin-right: 6px">
                {{ t('pages.student_special_attention') }}
              </el-tag>
              <el-tag
                v-for="tag in row.special_tags || []"
                :key="tag"
                size="small"
                type="danger"
                effect="plain"
                style="margin-right: 6px"
              >
                {{ tag }}
              </el-tag>
              <el-tag v-if="row.group_name" size="small" type="info" style="margin-right: 6px">
                {{ row.group_name }}
              </el-tag>
              <span class="note-text">{{ row.teacher_note || '—' }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.grading_studio_actions')" width="200" fixed="right" align="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openStudentProfile(row)">{{ t('pages.classes_students_profile') }}</el-button>
            <el-button link type="primary" @click="openEditStudent(row)">{{ t('pages.student_edit') }}</el-button>
            <el-button
              link
              type="danger"
              :loading="deletingStudentId === row.id"
              :disabled="Boolean(deletingStudentId)"
              @click="onDeleteStudent(row)"
            >
              {{ t('pages.provider_list_delete') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <TablePagination
      v-if="classroom.activeClassId"
      v-model:current-page="currentPage"
      v-model:page-size="pageSize"
      :total="filteredStudents.length"
    />

    <StudentProfileDrawer v-model="showProfileDrawer" :student-id="activeProfileStudentId" />

    <el-dialog
      v-model="showClassDialog"
      :title="editingClassId ? t('pages.class_edit') : t('pages.classes_students_new_class')"
      width="420px"
    >
      <el-form label-position="top">
        <el-form-item :label="t('pages.classes_students_class_name')" required>
          <el-input v-model="classForm.name" :placeholder="t('pages.classes_students_e_g_grade_3')" />
        </el-form-item>
        <el-form-item :label="t('pages.classes_students_grade_level')">
          <GradeLevelSelect v-model="classForm.grade_level" />
        </el-form-item>
      </el-form>
      <template #footer>
        <div style="display: flex; justify-content: space-between; width: 100%">
          <el-button
            v-if="editingClassId"
            type="danger"
            plain
            :loading="archivingClass"
            :disabled="archivingClass || savingClass"
            @click="onArchiveClass"
          >
            {{ t('pages.class_archive') }}
          </el-button>
          <span v-else />
          <div>
            <el-button @click="showClassDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
            <el-button type="primary" :loading="savingClass" @click="onSaveClass">
              {{ editingClassId ? t('pages.classes_students_save') : t('pages.classes_students_create') }}
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="showStudentDialog"
      :title="editingStudentId ? t('pages.student_edit_title') : t('pages.classes_students_add_student_2')"
      width="460px"
      align-center
    >
      <div class="student-dialog-body">
        <el-form label-position="top">
        <el-form-item :label="t('pages.student_profile_name')" required>
          <el-input v-model="studentForm.name" />
        </el-form-item>
        <el-form-item :label="t('pages.classes_students_student_id')">
          <el-input v-model="studentForm.student_no" />
        </el-form-item>
        <el-form-item :label="t('pages.classes_students_gender')">
          <el-radio-group v-model="studentForm.gender">
            <el-radio value="">{{ t('pages.student_gender_unspecified') }}</el-radio>
            <el-radio value="male">{{ t('pages.classes_students_male') }}</el-radio>
            <el-radio value="female">{{ t('pages.classes_students_female') }}</el-radio>
            <el-radio value="other">{{ t('pages.student_profile_other') }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="t('pages.student_birth_date')">
          <el-input v-model="studentForm.birth_date" type="date" />
        </el-form-item>
        <el-form-item :label="t('pages.student_group_name')">
          <el-input v-model="studentForm.group_name" :placeholder="t('pages.student_group_placeholder')" />
        </el-form-item>
        <el-form-item v-if="editingStudentId" :label="t('pages.student_status_label')">
          <el-select v-model="studentForm.status" style="width: 100%">
            <el-option value="active" :label="t('pages.student_profile_active')" />
            <el-option value="transferred" :label="t('pages.student_status_transferred')" />
            <el-option value="graduated" :label="t('pages.student_status_graduated')" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="editingStudentId && classroom.classes.length > 1" :label="t('pages.student_class_transfer')">
          <el-select v-model="studentForm.class_id" style="width: 100%">
            <el-option v-for="c in classroom.classes" :key="c.id" :value="c.id" :label="c.name" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="studentForm.is_special_attention">
            {{ t('pages.student_special_attention') }}
          </el-checkbox>
        </el-form-item>
        <el-form-item :label="t('pages.student_special_tags')">
          <el-select
            v-model="studentForm.special_tags"
            multiple
            filterable
            allow-create
            default-first-option
            :reserve-keyword="false"
            :placeholder="t('pages.student_special_tags_placeholder')"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item :label="t('pages.classes_students_notes_2')">
          <el-input v-model="studentForm.teacher_note" type="textarea" :rows="3" />
        </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="showStudentDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
        <el-button type="primary" :loading="savingStudent" @click="onSaveStudent">{{ t('pages.classes_students_save') }}</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.page-wrap {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.w03-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 14px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
  color: var(--tc-text-primary);
}
.page-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.student-dialog-body {
  max-height: 60vh;
  overflow-y: auto;
  padding-right: 6px;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.filter-toolbar {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.filter-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.search-input {
  width: 280px;
}
.filter-select {
  width: 132px;
}
.toolbar-meta {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.table-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.empty-surface {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 28px;
}
.stu-cell {
  display: flex;
  align-items: center;
  gap: 10px;
}
.stu-avatar {
  width: 30px;
  height: 30px;
  border-radius: 999px;
  color: #ffffff;
  font-weight: 600;
  font-size: 13px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.stu-name-btn {
  border: none;
  background: transparent;
  padding: 0;
  font-weight: 600;
  font-size: 14px;
  color: var(--tc-brand-primary);
  cursor: pointer;
}
.stu-name-btn:hover {
  text-decoration: underline;
}
.gender-text {
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
}
.pill-ok {
  background: #dcfce7;
  color: #166534;
}
.pill-muted {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
}
html.dark .pill-ok {
  background: rgba(21, 128, 61, 0.25);
  color: #86efac;
}
.mono-no {
  font-weight: 500;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.note-text {
  color: var(--tc-text-secondary);
  font-size: 13px;
}
</style>
