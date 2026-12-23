<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { httpClient } from '@/api/client/http'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'

export interface CommFollowupItem {
  id: string
  note: string
  status: 'pending' | 'done' | string
  due_at?: string | null
}

export interface CommItem {
  id: string
  student_name: string
  channel: string
  summary: string
  result?: string | null
  ai_draft_used: boolean
  communicated_at: string
  followups?: CommFollowupItem[]
}

const props = defineProps<{
  classId: string
  comms: CommItem[]
  students: StudentItem[]
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

const commForm = reactive({
  student_id: '',
  channel: 'wechat',
  summary: '',
  result: '',
  followup_note: ''
})
const creatingComm = ref(false)
const togglingFollowupId = ref<string | null>(null)

watch(
  () => props.classId,
  () => {
    commForm.student_id = ''
  }
)

function commChannelLabel(channel: string): string {
  if (channel === 'wechat') return t('pages.student_profile_wechat')
  if (channel === 'phone') return t('pages.student_profile_phone')
  if (channel === 'in_person') return t('pages.student_profile_in_person')
  if (channel === 'sms') return t('pages.student_profile_sms')
  return channel
}

function formatCommTime(ts?: string): string {
  if (!ts) return ''
  return ts.replace('T', ' ').slice(0, 16)
}

async function onCreateComm() {
  if (creatingComm.value) return
  if (!props.classId || !commForm.student_id || !commForm.summary.trim()) {
    feedback.warning(t('pages.teaching_extende_select_a_student_and'))
    return
  }
  creatingComm.value = true
  try {
    await httpClient.post(`/classes/${props.classId}/communications`, {
      student_id: commForm.student_id,
      channel: commForm.channel,
      summary: commForm.summary.trim(),
      result: commForm.result.trim() || null,
      followup_note: commForm.followup_note.trim() || null,
      teacher_confirmed: true
    })
    commForm.summary = ''
    commForm.result = ''
    commForm.followup_note = ''
    feedback.success(t('pages.teaching_extende_communication_logged'))
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    creatingComm.value = false
  }
}

async function onToggleFollowup(f: CommFollowupItem) {
  if (togglingFollowupId.value) return
  const nextStatus: 'done' | 'pending' = f.status === 'done' ? 'pending' : 'done'
  togglingFollowupId.value = f.id
  try {
    await coreBusinessApi.updateFollowupStatus(f.id, nextStatus)
    f.status = nextStatus
    feedback.success(t('aligned.followupUpdated'))
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    togglingFollowupId.value = null
  }
}
</script>

<template>
  <el-empty v-if="!classId" :description="t('pages.attendance_leave_create_a_class_first')" />
  <div v-else class="w10-grid">
    <section class="comm-draft-card">
      <div class="card-head">
        <h2 class="card-title">{{ t('pages.teaching_extende_parent_notice_draft') }}</h2>
        <el-tag type="warning" size="small">{{ t('pages.teaching_extende_confirm_to_log') }}</el-tag>
      </div>
      <div class="draft-row">
        <el-select v-model="commForm.student_id" filterable :placeholder="t('pages.grading_studio_select_student')" style="width: 180px">
          <el-option v-for="s in students" :key="s.id" :value="s.id" :label="s.name" />
        </el-select>
        <el-select v-model="commForm.channel" style="width: 130px">
          <el-option value="wechat" :label="t('pages.student_profile_wechat')" />
          <el-option value="phone" :label="t('pages.student_profile_phone')" />
          <el-option value="in_person" :label="t('pages.student_profile_in_person')" />
          <el-option value="sms" :label="t('pages.student_profile_sms')" />
        </el-select>
      </div>
      <el-input
        v-model="commForm.summary"
        type="textarea"
        :rows="3"
        :placeholder="t('pages.teaching_extende_enter_parent_notice_or')"
      />
      <el-input
        v-model="commForm.result"
        :placeholder="t('aligned.commResultPlaceholder')"
      />
      <el-input
        v-model="commForm.followup_note"
        :placeholder="t('aligned.commFollowupNotePlaceholder')"
      />
      <div class="draft-footer">
        <el-button type="primary" :loading="creatingComm" :disabled="!classId || creatingComm" @click="onCreateComm">
          {{ t('pages.teaching_extende_confirm_log') }}
        </el-button>
      </div>
    </section>

    <aside class="comm-history-card">
      <div class="card-head">
        <h2 class="card-title">{{ t('pages.teaching_extende_sent_history') }}</h2>
        <span class="count-mono tc-num">{{ comms.length }}</span>
      </div>
      <div v-if="comms.length" class="comm-list">
        <div v-for="c in comms" :key="c.id" class="comm-item">
          <div class="comm-item-top">
            <div class="comm-top-left">
              <strong class="comm-stu">{{ c.student_name }}</strong>
              <el-tag size="small" type="info">{{ commChannelLabel(c.channel) }}</el-tag>
            </div>
            <span class="comm-time tc-num">{{ formatCommTime(c.communicated_at) }}</span>
          </div>
          <p class="comm-text">{{ c.summary }}</p>
          <div v-if="c.result" class="comm-result">
            <strong>{{ t('aligned.commResultLabel') }}:</strong> {{ c.result }}
          </div>
          <div v-if="c.followups && c.followups.length > 0" class="comm-followups">
            <div class="followup-head">{{ t('aligned.commFollowupsTitle') }}</div>
            <div v-for="f in c.followups" :key="f.id" class="followup-row">
              <el-checkbox
                :model-value="f.status === 'done'"
                :disabled="togglingFollowupId === f.id"
                @change="onToggleFollowup(f)"
              >
                <span :class="{ 'followup-done': f.status === 'done' }">{{ f.note }}</span>
              </el-checkbox>
              <el-tag size="small" :type="f.status === 'done' ? 'success' : 'warning'">
                {{ f.status === 'done' ? t('aligned.followupDone') : t('aligned.followupPending') }}
              </el-tag>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-else :description="t('pages.teaching_extende_no_records_yet')" :image-size="56" />
    </aside>
  </div>
</template>

<style scoped>
.w10-grid {
  display: grid;
  grid-template-columns: minmax(0, 7fr) minmax(280px, 5fr);
  gap: 20px;
  align-items: start;
}
@media (max-width: 960px) {
  .w10-grid {
    grid-template-columns: 1fr;
  }
}
.comm-draft-card,
.comm-history-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--tc-border-default);
}
.card-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.count-mono {
  font-family: var(--tc-font-mono);
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.draft-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.draft-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 10px;
  border-top: 1px solid var(--tc-border-default);
}
.comm-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.comm-item {
  border: 1px solid var(--tc-border-default);
  background: var(--tc-bg-page);
  border-radius: var(--tc-radius-md);
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.comm-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.comm-top-left {
  display: flex;
  align-items: center;
  gap: 6px;
}
.comm-stu {
  font-size: 13px;
}
.comm-time {
  font-size: 11px;
  color: var(--tc-text-muted);
}
.comm-text {
  margin: 0;
  font-size: 13px;
  color: var(--tc-text-secondary);
  line-height: 1.5;
}
.comm-result {
  font-size: 12px;
  color: var(--tc-text-primary);
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--tc-surface-subtle);
}
.comm-followups {
  border-top: 1px dashed var(--tc-border-default);
  padding-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.followup-head {
  font-size: 11px;
  font-weight: 600;
  color: var(--tc-text-muted);
}
.followup-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.followup-done {
  text-decoration: line-through;
  color: var(--tc-text-muted);
}
</style>
