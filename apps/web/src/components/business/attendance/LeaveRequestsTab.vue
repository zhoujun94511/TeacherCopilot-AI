<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import type { LeaveItem, StudentItem } from '@/api/modules/coreBusiness'
import { formatLeaveDateRange, formatLocalDate } from '@/utils/displayLabels'
import { useI18n } from '@/i18n'

export interface NewLeavePayload {
  student_id: string
  leave_type: string
  start_date: string
  end_date: string
  reason: string
}

const props = defineProps<{
  classId: string
  leaves: LeaveItem[]
  students: StudentItem[]
  creatingLeave: boolean
  actingLeaveId: string | null
  loading: boolean
}>()

const emit = defineEmits<{
  (e: 'create-leave', payload: NewLeavePayload, onSuccess: () => void): void
  (e: 'approve-leave', id: string): void
  (e: 'reject-leave', id: string): void
  (e: 'return-leave', id: string): void
}>()

const { t } = useI18n()

const leaveFilter = ref<'pending' | 'approved' | 'archived'>('pending')
const newLeave = reactive<NewLeavePayload>({
  student_id: '',
  leave_type: 'sick',
  start_date: formatLocalDate(),
  end_date: formatLocalDate(),
  reason: ''
})

watch(
  () => props.classId,
  () => {
    newLeave.student_id = ''
  }
)

const pendingLeaves = computed(() => props.leaves.filter((l) => l.status === 'pending'))
const approvedLeaves = computed(() => props.leaves.filter((l) => l.status === 'approved'))
const archivedLeaves = computed(() => props.leaves.filter((l) => l.status !== 'pending' && l.status !== 'approved'))
const filteredLeaves = computed(() => {
  if (leaveFilter.value === 'pending') return pendingLeaves.value
  if (leaveFilter.value === 'approved') return approvedLeaves.value
  return archivedLeaves.value
})

function leaveTypeLabel(leaveType: string): string {
  if (leaveType === 'sick') return t('pages.student_profile_sick')
  if (leaveType === 'personal') return t('pages.student_profile_personal')
  if (leaveType === 'official') return t('pages.leave_official')
  if (leaveType === 'other') return t('pages.student_profile_other')
  return leaveType
}

function leaveStatusTag(status: string): { label: string; type: 'warning' | 'success' | 'danger' | 'info' } {
  switch (status) {
    case 'pending': return { label: t('pages.student_profile_pending'), type: 'warning' }
    case 'approved': return { label: t('pages.attendance_leave_approved'), type: 'success' }
    case 'rejected': return { label: t('pages.student_profile_rejected'), type: 'danger' }
    default: return { label: t('pages.attendance_leave_returned'), type: 'info' }
  }
}

function handleCreate() {
  emit('create-leave', { ...newLeave }, () => {
    newLeave.reason = ''
  })
}
</script>

<template>
  <div v-loading="loading">
    <div class="bar">
      <el-select v-model="newLeave.student_id" filterable :placeholder="t('pages.grading_studio_select_student')" style="width: 170px">
        <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
      </el-select>
      <el-select v-model="newLeave.leave_type" style="width: 110px">
        <el-option value="sick" :label="t('pages.student_profile_sick')" />
        <el-option value="personal" :label="t('pages.student_profile_personal')" />
        <el-option value="official" :label="t('pages.leave_official')" />
        <el-option value="other" :label="t('pages.student_profile_other')" />
      </el-select>
      <el-input v-model="newLeave.start_date" type="date" style="width: 145px" :aria-label="t('ux.leaveStartDate')" />
      <el-input v-model="newLeave.end_date" type="date" style="width: 145px" :aria-label="t('ux.leaveEndDate')" />
      <el-input
        v-model="newLeave.reason"
        :placeholder="t('pages.attendance_leave_reason')"
        style="flex: 1; min-width: 200px"
        @keyup.enter="handleCreate"
      />
      <el-button type="primary" :loading="creatingLeave" :disabled="creatingLeave" @click="handleCreate">
        {{ t('pages.attendance_leave_add_leave') }}
      </el-button>
    </div>

    <div class="w08-subtabs">
      <button type="button" class="w08-subtab" :class="{ active: leaveFilter === 'pending' }" @click="leaveFilter = 'pending'">
        {{ t('pages.student_profile_pending') }} <span class="tc-num">({{ pendingLeaves.length }})</span>
      </button>
      <button type="button" class="w08-subtab" :class="{ active: leaveFilter === 'approved' }" @click="leaveFilter = 'approved'">
        {{ t('pages.attendance_leave_active_return') }} <span class="tc-num">({{ approvedLeaves.length }})</span>
      </button>
      <button type="button" class="w08-subtab" :class="{ active: leaveFilter === 'archived' }" @click="leaveFilter = 'archived'">
        {{ t('pages.attendance_leave_archived') }} <span class="tc-num">({{ archivedLeaves.length }})</span>
      </button>
    </div>

    <el-empty v-if="filteredLeaves.length === 0" :description="t('pages.attendance_leave_no_leave_requests_in')" :image-size="60" />

    <div v-else class="w08-card-list">
      <article v-for="lv in filteredLeaves" :key="lv.id" class="w08-card" :class="{ muted: lv.status !== 'pending' }">
        <div class="w08-card-main">
          <div class="w08-card-top">
            <strong class="w08-stu-name">{{ lv.student_name }}</strong>
            <el-tag size="small" type="info">{{ leaveTypeLabel(lv.leave_type) }}</el-tag>
            <el-tag :type="leaveStatusTag(lv.status).type" size="small">
              {{ leaveStatusTag(lv.status).label }}
            </el-tag>
            <span class="w08-date tc-num">{{ formatLeaveDateRange(lv.start_at, lv.end_at) }}</span>
          </div>
          <p class="w08-reason">{{ lv.reason }}</p>
        </div>
        <div class="w08-card-actions">
          <template v-if="lv.status === 'pending'">
            <el-button
              type="danger"
              plain
              size="small"
              :loading="actingLeaveId === lv.id"
              :disabled="Boolean(actingLeaveId)"
              @click="emit('reject-leave', lv.id)"
            >
              {{ t('pages.attendance_leave_reject_2') }}
            </el-button>
            <el-button
              type="primary"
              size="small"
              :loading="actingLeaveId === lv.id"
              :disabled="Boolean(actingLeaveId)"
              @click="emit('approve-leave', lv.id)"
            >
              {{ t('pages.attendance_leave_approve') }}
            </el-button>
          </template>
          <el-button
            v-else-if="lv.status === 'approved'"
            type="primary"
            plain
            size="small"
            :loading="actingLeaveId === lv.id"
            :disabled="Boolean(actingLeaveId)"
            @click="emit('return-leave', lv.id)"
          >
            {{ t('pages.attendance_leave_mark_returned') }}
          </el-button>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 16px;
}
.w08-subtabs {
  display: flex;
  flex-wrap: wrap;
  gap: 20px;
  border-bottom: 1px solid var(--tc-border-default);
  margin-bottom: 14px;
}
.w08-subtab {
  border: none;
  background: transparent;
  padding: 0 2px 10px;
  font-size: 13px;
  font-weight: 500;
  color: var(--tc-text-secondary);
  border-bottom: 2px solid transparent;
  cursor: pointer;
}
.w08-subtab.active {
  color: var(--tc-brand-primary);
  border-bottom-color: var(--tc-brand-primary);
  font-weight: 600;
}
.w08-card-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.w08-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 16px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.w08-card.muted {
  background: var(--tc-surface-subtle);
}
.w08-card-main {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.w08-card-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.w08-stu-name {
  font-size: 16px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w08-date {
  font-size: 12px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.w08-reason {
  margin: 0;
  font-size: 13px;
  color: var(--tc-text-secondary);
}
.w08-card-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
