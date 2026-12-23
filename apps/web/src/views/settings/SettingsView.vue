<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type ClassMemberItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import { localizePlatform } from '@/utils/displayLabels'
import AesWhitelistPanel from '@/components/business/settings/AesWhitelistPanel.vue'

interface DeviceItem {
  id: string
  device_identifier: string
  platform: string
  device_name: string | null
  is_revoked: boolean
  last_seen_at: string
}
interface WorkspaceItem {
  id: string
  name: string
  slug: string
  plan_type: string
  role: string
}
interface WorkspaceMemberItem {
  id: string
  workspace_id: string
  user_id: string
  username: string
  display_name: string
  email: string
  role: 'owner' | 'admin' | 'teacher' | 'viewer'
  status: string
  created_at: string
}

const auth = useAuthStore()
const classroom = useClassroomStore()
const activeClassName = computed(
  () => classroom.classes.find((c) => c.id === classroom.activeClassId)?.name || ''
)
const classMembers = ref<ClassMemberItem[]>([])
const classMemberForm = reactive({
  user_id: '',
  role: 'subject_teacher' as 'homeroom_teacher' | 'subject_teacher' | 'viewer',
  can_approve_leave: false
})

let classMembersSeq = 0

async function runSafe(fn: () => Promise<void>) {
  try {
    await fn()
  } catch (err: unknown) {
    if (err === 'cancel' || err === 'close') return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  }
}

async function loadClassMembers() {
  const seq = ++classMembersSeq
  const cid = classroom.activeClassId
  if (!cid) {
    classMembers.value = []
    return
  }
  try {
    const rows = await coreBusinessApi.listClassMembers(cid)
    if (seq === classMembersSeq && classroom.activeClassId === cid) classMembers.value = rows
  } catch {
    if (seq === classMembersSeq) classMembers.value = []
  }
}

const changingPassword = ref(false)
const creatingWorkspace = ref(false)
const invitingMember = ref(false)
const actingMemberId = ref<string | null>(null)
const assigningClassMember = ref(false)
const removingClassMemberId = ref<string | null>(null)
const revokingDeviceId = ref<string | null>(null)

async function onAssignClassMember() {
  if (!classroom.activeClassId || !classMemberForm.user_id || assigningClassMember.value) return
  assigningClassMember.value = true
  try {
    await runSafe(async () => {
      await coreBusinessApi.assignClassMember(classroom.activeClassId!, {
        user_id: classMemberForm.user_id,
        role: classMemberForm.role,
        can_approve_leave: classMemberForm.can_approve_leave
      })
      useFeedbackStore().success(t('pages.settings_class_member_permissions_saved'))
      classMemberForm.user_id = ''
      await loadClassMembers()
    })
  } finally {
    assigningClassMember.value = false
  }
}

async function onRemoveClassMember(row: ClassMemberItem) {
  if (!classroom.activeClassId || removingClassMemberId.value) return
  try {
    await ElMessageBox.confirm(
      t('ux.confirmRemoveClassMemberBody', { name: localizeBuiltInName(row.display_name) }),
      t('ux.confirmRemoveClassMemberTitle'),
      {
        type: 'warning',
        confirmButtonText: t('common.confirm'),
        cancelButtonText: t('common.cancel')
      }
    )
  } catch {
    return
  }
  removingClassMemberId.value = row.id
  try {
    await runSafe(async () => {
      await coreBusinessApi.removeClassMember(classroom.activeClassId!, row.id)
      useFeedbackStore().success(t('pages.settings_class_member_removed'))
      await loadClassMembers()
    })
  } finally {
    removingClassMemberId.value = null
  }
}

watch(
  () => classroom.activeClassId,
  () => {
    void loadClassMembers()
  },
  { immediate: true }
)
const { t } = useI18n()
const devices = ref<DeviceItem[]>([])
const workspaces = ref<WorkspaceItem[]>([])
const members = ref<WorkspaceMemberItem[]>([])
const callerRole = ref<string>('teacher')
const loading = ref(false)
const membersLoading = ref(false)

const pwdForm = reactive({ old_password: '', new_password: '', confirm_password: '' })
const wsForm = reactive({ name: '', plan_type: 'personal' })
const memberForm = reactive({ identifier: '', role: 'teacher' as 'admin' | 'teacher' | 'viewer' })

const roleLabelMap = computed<Record<string, string>>(() => ({
  owner: t('pages.settings_owner'),
  admin: t('pages.settings_admin'),
  teacher: t('pages.settings_teacher'),
  viewer: t('pages.settings_viewer'),
  homeroom_teacher: t('pages.settings_homeroom'),
  subject_teacher: t('pages.settings_subject_teacher')
}))

function localizeBuiltInName(raw: string): string {
  const s = (raw || '').trim()
  if (s === '\u7cfb\u7edf\u7ba1\u7406\u5458' || s.toLowerCase() === 'system admin') {
    return t('pages.settings_system_admin')
  }
  if (s === '\u7cfb\u7edf\u7ba1\u7406\u5458\u7684\u5de5\u4f5c\u7a7a\u95f4' || s.toLowerCase() === "system admin's workspace") {
    return t('pages.settings_system_admin_workspace')
  }
  return raw
}

function formatTimestamp(ts: string): string {
  if (!ts) return '—'
  return ts.replace('T', ' ').replace(/\.\d+Z?$/, '').replace(/Z$/, '').slice(0, 19)
}

let membersLoadSeq = 0

async function loadMembers(wsId?: string | null) {
  const targetWsId = wsId || auth.activeWorkspaceId || workspaces.value[0]?.id
  if (!targetWsId) {
    members.value = []
    callerRole.value = 'member'
    return
  }
  const seq = ++membersLoadSeq
  membersLoading.value = true
  try {
    const resp = await httpClient.get<ApiEnvelope<{ items: WorkspaceMemberItem[]; caller_role: string }>>(
      `/workspaces/${targetWsId}/members`
    )
    if (seq !== membersLoadSeq) return
    members.value = resp.data.data.items
    callerRole.value = resp.data.data.caller_role
  } catch {
    if (seq === membersLoadSeq) {
      members.value = []
      callerRole.value = 'member'
    }
  } finally {
    if (seq === membersLoadSeq) membersLoading.value = false
  }
}

let loadSeq = 0
let devicesSeq = 0
let workspacesSeq = 0

async function loadDevicesOnly() {
  const seq = ++devicesSeq
  try {
    const dResp = await httpClient.get<ApiEnvelope<{ items: DeviceItem[] }>>('/auth/devices')
    if (seq !== devicesSeq) return
    devices.value = dResp.data.data.items
  } catch {
    if (seq === devicesSeq) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function loadWorkspacesOnly() {
  const seq = ++workspacesSeq
  try {
    const wResp = await httpClient.get<ApiEnvelope<{ items: WorkspaceItem[] }>>('/workspaces')
    if (seq !== workspacesSeq) return
    workspaces.value = wResp.data.data.items
    auth.workspaces = wResp.data.data.items.map((w) => ({
      id: w.id,
      name: w.name,
      slug: w.slug,
      role: w.role
    }))
  } catch {
    if (seq === workspacesSeq) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function loadAll() {
  const seq = ++loadSeq
  const dSeq = ++devicesSeq
  const wSeq = ++workspacesSeq
  loading.value = true
  try {
    if (!auth.user) {
      await auth.fetchMe()
    }
    if (seq !== loadSeq) return
    const activeWsBefore = auth.activeWorkspaceId
    const [dRes, wRes] = await Promise.allSettled([
      httpClient.get<ApiEnvelope<{ items: DeviceItem[] }>>('/auth/devices'),
      httpClient.get<ApiEnvelope<{ items: WorkspaceItem[] }>>('/workspaces'),
      classroom.fetchClasses(),
      activeWsBefore ? loadMembers(activeWsBefore) : Promise.resolve()
    ])
    if (seq !== loadSeq) return
    let failed = 0
    if (dRes.status === 'fulfilled') {
      if (dSeq === devicesSeq) devices.value = dRes.value.data.data.items
    } else {
      failed += 1
    }
    if (wRes.status === 'fulfilled') {
      if (wSeq === workspacesSeq) workspaces.value = wRes.value.data.data.items
    } else {
      failed += 1
    }
    if (!activeWsBefore) {
      const fallbackWsId = auth.activeWorkspaceId || workspaces.value[0]?.id
      if (fallbackWsId) {
        await loadMembers(fallbackWsId)
      }
    }
    if (failed === 2) {
      useFeedbackStore().error(t('pages.action_failed'))
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function onChangePassword() {
  if (changingPassword.value) return
  if (!pwdForm.old_password || pwdForm.new_password.length < 8) {
    return useFeedbackStore().warning(t('pages.settings_password_must_be_at'))
  }
  if (pwdForm.new_password !== pwdForm.confirm_password) {
    return useFeedbackStore().warning(t('pages.settings_passwords_do_not_match'))
  }
  changingPassword.value = true
  try {
    await runSafe(async () => {
      const resp = await httpClient.put('/auth/password', {
        old_password: pwdForm.old_password,
        new_password: pwdForm.new_password
      })
      const tokenData = resp.data?.data
      if (tokenData?.access_token && tokenData?.refresh_token && tokenData?.user) {
        auth.applyTokenData(tokenData)
      }
      pwdForm.old_password = ''
      pwdForm.new_password = ''
      pwdForm.confirm_password = ''
      useFeedbackStore().success(t('pages.settings_password_updated_other_sessions'))
      await loadDevicesOnly()
    })
  } finally {
    changingPassword.value = false
  }
}

async function onRevokeDevice(dev: DeviceItem) {
  if (revokingDeviceId.value) return
  revokingDeviceId.value = dev.id
  const displayName = dev.device_name || localizePlatform(dev.platform)
  try {
    await runSafe(async () => {
      await ElMessageBox.confirm(
        t('pages.settings_revoke_device', { p0: displayName }),
        t('pages.settings_revoke_device_2'),
        { type: 'warning' }
      )
      await httpClient.delete(`/auth/devices/${dev.id}`)
      useFeedbackStore().success(t('pages.settings_device_revoked'))
      await loadDevicesOnly()
    })
  } finally {
    revokingDeviceId.value = null
  }
}

async function onCreateWorkspace() {
  if (creatingWorkspace.value) return
  if (!wsForm.name.trim()) return useFeedbackStore().warning(t('pages.settings_enter_workspace_name'))
  creatingWorkspace.value = true
  try {
    await runSafe(async () => {
      await httpClient.post('/workspaces', wsForm)
      wsForm.name = ''
      useFeedbackStore().success(t('pages.settings_workspace_created'))
      await Promise.all([loadWorkspacesOnly(), auth.fetchMe()])
    })
  } finally {
    creatingWorkspace.value = false
  }
}

function onSwitchWorkspace(wsId: string) {
  callerRole.value = 'member'
  auth.selectWorkspace(wsId)
  classMemberForm.user_id = ''
  useFeedbackStore().success(t('pages.settings_switched_workspace'))
}

watch(
  () => auth.activeWorkspaceId,
  (wsId, prevWsId) => {
    if (wsId !== prevWsId) {
      membersLoadSeq += 1
      callerRole.value = 'member'
      members.value = []
      classMemberForm.user_id = ''
      if (wsId) {
        void loadAll()
      }
    }
  }
)

async function onInviteMember() {
  if (invitingMember.value) return
  const targetWsId = auth.activeWorkspaceId || workspaces.value[0]?.id
  if (!targetWsId) return
  if (!memberForm.identifier.trim()) {
    return useFeedbackStore().warning(t('pages.settings_enter_teacher_username_or'))
  }
  invitingMember.value = true
  try {
    await runSafe(async () => {
      await httpClient.post(`/workspaces/${targetWsId}/members`, {
        identifier: memberForm.identifier.trim(),
        role: memberForm.role
      })
      memberForm.identifier = ''
      useFeedbackStore().success(t('pages.settings_member_added'))
      await loadMembers(targetWsId)
    })
  } finally {
    invitingMember.value = false
  }
}

async function onChangeMemberRole(m: WorkspaceMemberItem, newRole: string) {
  if (actingMemberId.value) return
  const targetWsId = auth.activeWorkspaceId || workspaces.value[0]?.id
  if (!targetWsId || newRole === m.role) return
  actingMemberId.value = m.id
  try {
    await runSafe(async () => {
      await httpClient.patch(`/workspaces/${targetWsId}/members/${m.id}`, { role: newRole })
      useFeedbackStore().success(
        t('pages.settings_updated_to', { p0: m.display_name, p1: roleLabelMap.value[newRole] || newRole })
      )
      await loadMembers(targetWsId)
    })
  } finally {
    actingMemberId.value = null
  }
}

async function onRemoveMember(m: WorkspaceMemberItem) {
  if (actingMemberId.value) return
  const targetWsId = auth.activeWorkspaceId || workspaces.value[0]?.id
  if (!targetWsId) return
  actingMemberId.value = m.id
  try {
    await runSafe(async () => {
      await ElMessageBox.confirm(
        t('pages.settings_remove', { p0: m.display_name, p1: m.username }),
        t('pages.settings_remove_member'),
        { type: 'warning' }
      )
      await httpClient.delete(`/workspaces/${targetWsId}/members/${m.id}`)
      useFeedbackStore().success(t('pages.settings_member_removed'))
      await Promise.all([loadMembers(targetWsId), loadClassMembers()])
    })
  } finally {
    actingMemberId.value = null
  }
}

onMounted(loadAll)
</script>

<template>
  <section aria-labelledby="settings-title">
    <h1 id="settings-title" class="page-heading">{{ t('pages.settings_settings_security') }}</h1>

    <div class="grid-two">
      <div class="card">
        <h3>{{ t('pages.settings_change_password') }}</h3>
        <el-form label-position="top">
          <el-form-item :label="t('pages.settings_current_password')">
            <el-input v-model="pwdForm.old_password" type="password" show-password />
          </el-form-item>
          <el-form-item :label="t('pages.settings_new_password')">
            <el-input v-model="pwdForm.new_password" type="password" show-password :placeholder="t('pages.settings_at_least_8_chars')" />
          </el-form-item>
          <el-form-item :label="t('pages.settings_confirm_password')">
            <el-input v-model="pwdForm.confirm_password" type="password" show-password />
          </el-form-item>
          <el-button type="primary" :loading="changingPassword" :disabled="changingPassword" @click="onChangePassword">{{ t('pages.settings_update_password') }}</el-button>
        </el-form>
      </div>

      <div class="card">
        <h3>{{ t('pages.settings_workspaces') }}</h3>
        <div class="bar">
          <el-input v-model="wsForm.name" :placeholder="t('pages.settings_new_workspace_name')" style="flex: 1" />
          <el-select v-model="wsForm.plan_type" style="width: 110px">
            <el-option value="personal" :label="t('pages.settings_personal')" />
            <el-option value="team" :label="t('pages.settings_team')" />
          </el-select>
          <el-button type="primary" :loading="creatingWorkspace" :disabled="creatingWorkspace" @click="onCreateWorkspace">{{ t('pages.settings_create') }}</el-button>
        </div>
        <el-table :data="workspaces" v-loading="loading" stripe>
          <el-table-column :label="t('pages.settings_name')">
            <template #default="{ row }">{{ localizeBuiltInName(row.name) }}</template>
          </el-table-column>
          <el-table-column prop="role" :label="t('pages.settings_role')" width="90">
            <template #default="{ row }">{{ roleLabelMap[row.role] || row.role }}</template>
          </el-table-column>
          <el-table-column :label="t('pages.settings_action')" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.id === auth.activeWorkspaceId" type="success" size="small">{{ t('pages.settings_active') }}</el-tag>
              <el-button v-else link type="primary" @click="onSwitchWorkspace(row.id)">{{ t('pages.settings_switch') }}</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <div class="card card-gap">
      <div class="card-head">
        <h3>{{ t('pages.settings_workspace_members') }}</h3>
        <el-tag size="small" type="info">{{ t('pages.settings_my_role') }}{{ roleLabelMap[callerRole] || callerRole }}</el-tag>
      </div>
      <div v-if="callerRole === 'owner' || callerRole === 'admin'" class="bar">
        <el-input
          v-model="memberForm.identifier"
          :placeholder="t('pages.settings_username_or_email')"
          style="flex: 1"
          @keyup.enter="onInviteMember"
        />
        <el-select v-model="memberForm.role" style="width: 120px">
          <el-option value="teacher" :label="t('pages.settings_teacher')" />
          <el-option value="admin" :label="t('pages.settings_admin')" />
          <el-option value="viewer" :label="t('pages.settings_viewer')" />
        </el-select>
        <el-button type="primary" :loading="invitingMember" :disabled="invitingMember" @click="onInviteMember">{{ t('pages.settings_add_member') }}</el-button>
      </div>
      <el-table :data="members" v-loading="membersLoading" stripe>
        <el-table-column :label="t('pages.student_profile_name')" min-width="120">
          <template #default="{ row }">{{ localizeBuiltInName(row.display_name) }}</template>
        </el-table-column>
        <el-table-column prop="username" :label="t('pages.settings_username')" min-width="120" />
        <el-table-column prop="email" :label="t('pages.settings_email')" min-width="180" />
        <el-table-column :label="t('pages.settings_role')" width="140">
          <template #default="{ row }">
            <el-select
              v-if="(callerRole === 'owner' || callerRole === 'admin') && (row.role !== 'owner' || callerRole === 'owner')"
              :model-value="row.role"
              :disabled="Boolean(actingMemberId)"
              size="small"
              style="width: 112px"
              @change="(val: string) => onChangeMemberRole(row, val)"
            >
              <el-option v-if="callerRole === 'owner'" value="owner" :label="t('pages.settings_owner')" />
              <el-option value="admin" :label="t('pages.settings_admin')" />
              <el-option value="teacher" :label="t('pages.settings_teacher')" />
              <el-option value="viewer" :label="t('pages.settings_viewer')" />
            </el-select>
            <el-tag v-else size="small">{{ roleLabelMap[row.role] || row.role }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_action')" width="100">
          <template #default="{ row }">
            <el-button
              v-if="(callerRole === 'owner' || callerRole === 'admin') && row.user_id !== auth.user?.id && (row.role !== 'owner' || callerRole === 'owner')"
              link
              type="danger"
              :loading="actingMemberId === row.id"
              :disabled="Boolean(actingMemberId)"
              @click="onRemoveMember(row)"
            >
              {{ t('pages.settings_remove_2') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="card card-gap">
      <div class="card-head">
        <h3>{{ t('pages.settings_class_member_permissions') }}</h3>
        <el-tag v-if="activeClassName" size="small" type="primary">
          {{ t('aligned.currentClassBadge', { name: activeClassName }) }}
        </el-tag>
      </div>
      <el-alert
        v-if="!classroom.activeClassId"
        type="info"
        :title="t('aligned.noClassSelectedHint')"
        show-icon
        :closable="false"
        style="margin-bottom: 12px"
      />
      <div v-else-if="callerRole === 'owner' || callerRole === 'admin'" class="bar" style="margin-bottom: 12px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center;">
        <el-select v-model="classMemberForm.user_id" :placeholder="t('pages.settings_select_member')" style="width: 180px">
          <el-option v-for="m in members" :key="m.user_id" :value="m.user_id" :label="`${localizeBuiltInName(m.display_name)} (${m.username})`" />
        </el-select>
        <el-select v-model="classMemberForm.role" style="width: 150px">
          <el-option value="homeroom_teacher" :label="t('pages.settings_homeroom')" />
          <el-option value="subject_teacher" :label="t('pages.settings_subject_teacher')" />
          <el-option value="viewer" :label="t('pages.settings_viewer_2')" />
        </el-select>
        <el-checkbox v-model="classMemberForm.can_approve_leave">{{ t('pages.settings_approve_leaves') }}</el-checkbox>
        <el-button
          type="primary"
          :loading="assigningClassMember"
          :disabled="!classroom.activeClassId || !classMemberForm.user_id || assigningClassMember"
          @click="onAssignClassMember"
        >
          {{ t('pages.settings_assign') }}
        </el-button>
      </div>
      <el-empty
        v-if="classroom.activeClassId && classMembers.length === 0"
        :description="t('aligned.noClassMembersEmpty')"
        :image-size="48"
      />
      <el-table v-else-if="classroom.activeClassId" :data="classMembers" stripe size="small">
        <el-table-column :label="t('pages.settings_member')" min-width="120">
          <template #default="{ row }">{{ localizeBuiltInName(row.display_name) }}</template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_class_role')" width="150">
          <template #default="{ row }">
            <el-tag size="small" :type="row.role === 'homeroom_teacher' ? 'primary' : 'info'">
              {{ roleLabelMap[row.role] || row.role }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_leave_approval')" width="120">
          <template #default="{ row }">
            <el-tag :type="row.can_approve_leave ? 'success' : 'info'" size="small">
              {{ row.can_approve_leave ? t('pages.settings_allowed') : t('pages.settings_no') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="callerRole === 'owner' || callerRole === 'admin'" :label="t('pages.settings_action')" width="90">
          <template #default="{ row }">
            <el-button
              link
              type="danger"
              :loading="removingClassMemberId === row.id"
              :disabled="Boolean(removingClassMemberId)"
              @click="onRemoveClassMember(row)"
            >
              {{ t('pages.settings_remove_2') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <AesWhitelistPanel
      v-if="auth.user?.is_platform_admin === true"
      class="card-gap"
    />

    <div class="card">
      <h3>{{ t('pages.settings_active_devices') }}</h3>
      <el-table :data="devices" v-loading="loading" stripe>
        <el-table-column :label="t('pages.settings_device_id')">
          <template #default="{ row }">{{ row.device_name || localizePlatform(row.platform) }}</template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_platform')" width="110">
          <template #default="{ row }">{{ localizePlatform(row.platform) }}</template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_last_seen')" width="180">
          <template #default="{ row }">
            <span class="tc-num" style="white-space: nowrap">{{ formatTimestamp(row.last_seen_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.student_profile_status')" width="100">
          <template #default="{ row }">
            <el-tag :type="row.is_revoked ? 'info' : 'success'" size="small">
              {{ row.is_revoked ? t('pages.settings_revoked') : t('pages.settings_active_2') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('pages.settings_action')" width="110">
          <template #default="{ row }">
            <el-button
              v-if="!row.is_revoked"
              link
              type="danger"
              :loading="revokingDeviceId === row.id"
              :disabled="Boolean(revokingDeviceId)"
              @click="onRevokeDevice(row)"
            >
              {{ t('pages.settings_revoke') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </section>
</template>

<style scoped>
.page-heading {
  margin: 0 0 18px;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
.grid-two {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 18px;
  margin-bottom: 18px;
}
.card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px 20px;
}
.card h3 {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
}
.card-gap {
  margin-bottom: 18px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.card-head h3 {
  margin: 0;
}
.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
</style>
