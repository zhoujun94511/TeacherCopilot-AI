<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { downloadAuthenticatedFile } from '@/utils/fileDownload'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'

const props = defineProps<{
  modelValue: boolean
  studentId: string | null
  studentName: string
}>()

const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void }>()

const { t } = useI18n()
const creatingReportShare = ref(false)
const revokingReportShare = ref(false)
const downloadingSvg = ref(false)
const reportShareForm = reactive({ passcode: '', expires_in_hours: 72, teacher_note: '' })
const reportShareUrl = ref('')
const reportShareToken = ref('')

function generateRandomPasscode(): string {
  const arr = new Uint32Array(1)
  crypto.getRandomValues(arr)
  return String(100000 + (arr[0] % 900000))
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      reportShareForm.passcode = generateRandomPasscode()
      reportShareForm.expires_in_hours = 72
      reportShareForm.teacher_note = ''
      reportShareUrl.value = ''
      reportShareToken.value = ''
    } else {
      reportShareUrl.value = ''
      reportShareToken.value = ''
    }
  }
)

async function onCreateReportShare() {
  const targetStudentId = props.studentId
  if (!targetStudentId || creatingReportShare.value) return
  creatingReportShare.value = true
  try {
    const res = await httpClient.post<ApiEnvelope<{ token: string; share_path: string }>>(
      `/students/${targetStudentId}/report-card/share`,
      {
        expires_in_hours: reportShareForm.expires_in_hours,
        passcode: reportShareForm.passcode.trim() || null,
        teacher_note: reportShareForm.teacher_note.trim() || null
      }
    )
    if (props.studentId !== targetStudentId) return
    const fullUrl = `${window.location.origin}${res.data.data.share_path}`
    reportShareUrl.value = fullUrl
    reportShareToken.value = res.data.data.token || ''
    try {
      await navigator.clipboard.writeText(fullUrl)
      useFeedbackStore().success(t('pages.report_card_link_copied'))
    } catch {
      useFeedbackStore().info(t('pages.report_card_generate_link'))
    }
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    creatingReportShare.value = false
  }
}

async function onRevokeReportShare() {
  const targetStudentId = props.studentId
  const token = reportShareToken.value
  if (!targetStudentId || !token || revokingReportShare.value) return
  revokingReportShare.value = true
  try {
    await httpClient.delete(`/students/${targetStudentId}/report-card/share/${encodeURIComponent(token)}`)
    reportShareUrl.value = ''
    reportShareToken.value = ''
    useFeedbackStore().success(t('ux.reportCardRevoked'))
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    revokingReportShare.value = false
  }
}

async function onDownloadReportSvg() {
  const targetStudentId = props.studentId
  if (!targetStudentId || downloadingSvg.value) return
  downloadingSvg.value = true
  try {
    const customNote = reportShareForm.teacher_note.trim()
    await downloadAuthenticatedFile(`/students/${targetStudentId}/report-card/svg`, {
      params: customNote ? { teacher_note: customNote } : undefined,
      fallbackFilename: `${props.studentName || 'student'}_report_card.svg`
    })
  } catch {
    useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    downloadingSvg.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="t('pages.report_card_dialog_title')"
    width="460px"
    append-to-body
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <el-form label-position="top">
      <el-form-item :label="t('pages.report_card_passcode_opt')">
        <el-input v-model="reportShareForm.passcode" :placeholder="t('pages.report_card_passcode_placeholder')" maxlength="16" />
      </el-form-item>
      <el-form-item :label="t('pages.report_card_expires_hours')">
        <el-input-number v-model="reportShareForm.expires_in_hours" :min="1" :max="720" />
      </el-form-item>
      <el-form-item :label="t('pages.report_card_teacher_note')">
        <el-input v-model="reportShareForm.teacher_note" type="textarea" :rows="3" />
      </el-form-item>
      <el-form-item v-if="reportShareUrl">
        <div style="display: flex; gap: 8px; width: 100%">
          <el-input :model-value="reportShareUrl" readonly />
          <el-button
            v-if="reportShareToken"
            type="danger"
            plain
            :loading="revokingReportShare"
            @click="onRevokeReportShare"
          >
            {{ t('ux.reportCardRevoke') }}
          </el-button>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :loading="downloadingSvg" :disabled="downloadingSvg" @click="onDownloadReportSvg">
        {{ t('pages.report_card_download_svg') }}
      </el-button>
      <el-button type="primary" :loading="creatingReportShare" :disabled="creatingReportShare" @click="onCreateReportShare">
        {{ t('pages.report_card_generate_link') }}
      </el-button>
    </template>
  </el-dialog>
</template>
