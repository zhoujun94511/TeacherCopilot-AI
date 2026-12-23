<script setup lang="ts">
import { reactive, ref } from 'vue'
import { httpClient } from '@/api/client/http'
import type { StudentItem } from '@/api/modules/coreBusiness'
import type { ChatMessageItem } from '@/components/business/ai/AiChatMessageCard.vue'
import SubjectSelect from '@/components/forms/SubjectSelect.vue'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'
import { getLastSubject, saveLastSubject } from '@/utils/lastSubject'

const props = defineProps<{
  activeConvId: string
  activeClassId: string
  students: StudentItem[]
  selectedStudentId: string
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

const TERM_OPTIONS = [
  { code: '2026-spring', key: 'pages.eval_term_2026_spring' },
  { code: '2026-fall', key: 'pages.eval_term_2026_fall' },
  { code: '2027-spring', key: 'pages.eval_term_2027_spring' },
  { code: '2027-fall', key: 'pages.eval_term_2027_fall' }
] as const

const savingHomeworkId = ref<string | null>(null)
const savingNoteId = ref<string | null>(null)
const hwDialogVisible = ref(false)
const hwDraft = reactive({ messageId: '', title: '', subject: getLastSubject(), content: '' })
const noteDialogVisible = ref(false)
const noteDraft = reactive({
  messageId: '',
  studentId: '',
  actionType: 'update_student_note' as 'update_student_note' | 'update_evaluation_comment',
  termLabel: '2026-fall',
  content: ''
})

function extractFirstHeading(content: string, fallback: string): string {
  const firstLine = content
    .split('\n')
    .map((s) => s.replace(/^#+\s*/, '').trim())
    .find(Boolean)
  return (firstLine || fallback).slice(0, 60)
}

function openSaveHomework(m: ChatMessageItem) {
  if (!m.content.trim() || !props.activeConvId) return
  if (!props.activeClassId) {
    feedback.warning(t('pages.ai_chat_select_class_first'))
    return
  }
  hwDraft.messageId = m.id
  hwDraft.title = extractFirstHeading(m.content, t('pages.ai_chat_save_as_homework'))
  hwDraft.subject = getLastSubject()
  hwDraft.content = m.content.slice(0, 8000)
  hwDialogVisible.value = true
}

async function confirmSaveHomework() {
  if (!props.activeConvId || !props.activeClassId || savingHomeworkId.value) return
  const title = hwDraft.title.trim() || t('pages.ai_chat_save_as_homework')
  saveLastSubject(hwDraft.subject)
  savingHomeworkId.value = hwDraft.messageId
  try {
    await httpClient.post(`/ai/conversations/${props.activeConvId}/apply-action`, {
      action_type: 'create_homework',
      class_id: props.activeClassId,
      title,
      subject: hwDraft.subject || '综合',
      content: hwDraft.content
    })
    hwDialogVisible.value = false
    feedback.success(t('aligned.homeworkSaved', { title }))
  } catch {
    feedback.error(t('pages.action_failed'))
  } finally {
    savingHomeworkId.value = null
  }
}

async function executeApplyStudentNote() {
  if (!props.activeConvId || !props.activeClassId || savingNoteId.value) return
  const cleanContent = noteDraft.content.trim()
  if (!cleanContent) {
    feedback.warning(t('ux.aiApplyContentRequired'))
    return
  }
  const stu = props.students.find((s) => s.id === noteDraft.studentId)
  savingNoteId.value = noteDraft.messageId
  try {
    const payload: Record<string, unknown> = {
      action_type: noteDraft.actionType,
      class_id: props.activeClassId,
      student_id: noteDraft.studentId,
      content: cleanContent.slice(0, 4000)
    }
    if (noteDraft.actionType === 'update_evaluation_comment') {
      payload.term_label = noteDraft.termLabel
    }
    await httpClient.post(`/ai/conversations/${props.activeConvId}/apply-action`, payload)
    noteDialogVisible.value = false
    feedback.success(
      noteDraft.actionType === 'update_evaluation_comment'
        ? t('ux.evalCommentSaved', { name: stu?.name || '' })
        : t('aligned.studentNoteSaved', { name: stu?.name || '' })
    )
  } catch {
    feedback.error(t('pages.action_failed'))
  } finally {
    savingNoteId.value = null
  }
}

function triggerApplyStudentNote(m: ChatMessageItem) {
  if (!m.content.trim() || !props.activeConvId) return
  if (!props.activeClassId) {
    feedback.warning(t('pages.ai_chat_select_class_first'))
    return
  }
  noteDraft.messageId = m.id
  noteDraft.studentId = props.selectedStudentId || props.students[0]?.id || ''
  noteDraft.actionType = 'update_student_note'
  noteDraft.termLabel = '2026-fall'
  noteDraft.content = m.content.slice(0, 4000)
  noteDialogVisible.value = true
}

function confirmApplyStudentNote() {
  if (!noteDraft.studentId) {
    feedback.warning(t('aligned.selectStudentForNote'))
    return
  }
  void executeApplyStudentNote()
}

defineExpose({
  openSaveHomework,
  triggerApplyStudentNote,
  savingHomeworkId,
  savingNoteId
})
</script>

<template>
  <el-dialog v-model="hwDialogVisible" :title="t('aligned.saveHomeworkTitle')" width="460px">
    <el-form label-position="top">
      <el-form-item :label="t('aligned.homeworkTitleLabel')" required>
        <el-input v-model="hwDraft.title" maxlength="120" />
      </el-form-item>
      <el-form-item :label="t('aligned.homeworkSubjectLabel')">
        <SubjectSelect v-model="hwDraft.subject" width="100%" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="hwDialogVisible = false">{{ t('common.cancel') }}</el-button>
      <el-button type="primary" :loading="Boolean(savingHomeworkId)" @click="confirmSaveHomework">
        {{ t('common.save') }}
      </el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="noteDialogVisible" :title="t('aligned.applyToStudentNote')" width="520px">
    <el-form label-position="top">
      <el-form-item :label="t('pages.grades_student')" required>
        <el-select v-model="noteDraft.studentId" filterable style="width: 100%" :placeholder="t('pages.grading_studio_select_student')">
          <el-option v-for="stu in students" :key="stu.id" :value="stu.id" :label="`${stu.name} (${stu.student_no || '-'})`" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('ux.aiApplyTargetLabel')" required>
        <el-radio-group v-model="noteDraft.actionType">
          <el-radio value="update_student_note">{{ t('ux.aiApplyTargetStudentNote') }}</el-radio>
          <el-radio value="update_evaluation_comment">{{ t('ux.aiApplyTargetEvalComment') }}</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="noteDraft.actionType === 'update_evaluation_comment'" :label="t('ux.aiApplyTermLabel')">
        <el-select v-model="noteDraft.termLabel" filterable allow-create default-first-option style="width: 100%">
          <el-option v-for="opt in TERM_OPTIONS" :key="opt.code" :value="opt.code" :label="t(opt.key)" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('ux.aiApplyContentLabel')" required>
        <el-input v-model="noteDraft.content" type="textarea" :rows="6" maxlength="4000" show-word-limit />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="noteDialogVisible = false">{{ t('common.cancel') }}</el-button>
      <el-button type="primary" :loading="Boolean(savingNoteId)" @click="confirmApplyStudentNote">
        {{ t('common.confirm') }}
      </el-button>
    </template>
  </el-dialog>
</template>
