<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type AuditLogItem } from '@/api/modules/coreBusiness'
import TablePagination from '@/components/tables/TablePagination.vue'
import { useI18n } from '@/i18n'
import { localizeAuditDetailValue } from '@/utils/displayLabels'
import {
  AUDIT_ACTION_KEYS,
  AUDIT_ENTITY_KEYS,
  formatAuditDetails,
  localizeAuditAction,
  localizeAuditEntityType,
  localizeConflictField,
  localizeConflictType
} from '@/utils/auditLabels'

const { t } = useI18n()
const auth = useAuthStore()

interface SyncConflictItem {
  id: string
  entity_type: string
  entity_id: string
  conflict_type: string
  local_payload: Record<string, unknown>
  server_payload: Record<string, unknown>
  server_version: number
  status: string
  resolution_strategy: string | null
  created_at: string
}

const statusFilter = ref<'open' | 'resolved' | 'all'>('open')
const conflicts = ref<SyncConflictItem[]>([])
const loading = ref(false)
const resolvingId = ref<string | null>(null)

const auditLogs = ref<AuditLogItem[]>([])
const auditTotal = ref(0)
const auditPage = ref(1)
const auditPageSize = ref(20)
const auditLoading = ref(false)
const auditDenied = ref(false)
const auditActionFilter = ref('')
const auditEntityFilter = ref('')
const rawJsonOpen = ref<Record<string, boolean>>({})

interface ConflictDiffRow {
  field: string
  fieldLabel: string
  localText: string
  serverText: string
  changed: boolean
}

function conflictSummarySubject(c: SyncConflictItem): string {
  const localObj = c.local_payload || {}
  const serverObj = c.server_payload || {}
  const candidate =
    serverObj.student_name ||
    localObj.student_name ||
    serverObj.title ||
    localObj.title ||
    serverObj.name ||
    localObj.name ||
    serverObj.reason ||
    localObj.reason
  return typeof candidate === 'string' && candidate.trim() ? candidate.trim() : ''
}

function formatDiffVal(key: string, v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'boolean' || key === 'status' || key === 'platform' || key === 'role' || key === 'strategy') {
    return localizeAuditDetailValue(key, v)
  }
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function conflictDiffRows(c: SyncConflictItem): ConflictDiffRow[] {
  const localObj = c.local_payload || {}
  const serverObj = c.server_payload || {}
  const keys = Array.from(new Set([...Object.keys(localObj), ...Object.keys(serverObj)])).sort()
  return keys.map((key) => {
    const lv = formatDiffVal(key, localObj[key])
    const sv = formatDiffVal(key, serverObj[key])
    return { field: key, fieldLabel: localizeConflictField(key), localText: lv, serverText: sv, changed: lv !== sv }
  })
}

function toggleRawJson(id: string) {
  rawJsonOpen.value = { ...rawJsonOpen.value, [id]: !rawJsonOpen.value[id] }
}

function onAuditFilterChange() {
  auditPage.value = 1
  void loadAuditLogs()
}

function resetAuditFilters() {
  auditActionFilter.value = ''
  auditEntityFilter.value = ''
  auditPage.value = 1
  void loadAuditLogs()
}

const conflictTypeLabel = localizeConflictType
const actionLabel = localizeAuditAction
const entityTypeLabel = localizeAuditEntityType
const formatDetails = formatAuditDetails

let conflictLoadSeq = 0
let auditLoadSeq = 0

async function loadConflicts() {
  const wsId = auth.activeWorkspaceId
  const seq = ++conflictLoadSeq
  if (!wsId) {
    conflicts.value = []
    loading.value = false
    return
  }
  loading.value = true
  try {
    const r = await httpClient.get<ApiEnvelope<{ items: SyncConflictItem[] }>>(
      `/sync/conflicts?status=${statusFilter.value}`
    )
    if (seq !== conflictLoadSeq || wsId !== auth.activeWorkspaceId) return
    conflicts.value = r.data.data.items
  } catch {
    // handled centrally
  } finally {
    if (seq === conflictLoadSeq) loading.value = false
  }
}

async function loadAuditLogs() {
  const wsId = auth.activeWorkspaceId
  const seq = ++auditLoadSeq
  if (!wsId) {
    auditLogs.value = []
    auditTotal.value = 0
    auditLoading.value = false
    return
  }
  auditLoading.value = true
  auditDenied.value = false
  try {
    const res = await coreBusinessApi.listAuditLogs({
      page: auditPage.value,
      page_size: auditPageSize.value,
      ...(auditActionFilter.value ? { action: auditActionFilter.value } : {}),
      ...(auditEntityFilter.value ? { entity_type: auditEntityFilter.value } : {})
    })
    if (seq !== auditLoadSeq || wsId !== auth.activeWorkspaceId) return
    auditLogs.value = res.items
    auditTotal.value = res.total
  } catch (err: unknown) {
    if (seq !== auditLoadSeq || wsId !== auth.activeWorkspaceId) return
    const status = (err as { response?: { status?: number } })?.response?.status
    if (status === 403) auditDenied.value = true
  } finally {
    if (seq === auditLoadSeq) auditLoading.value = false
  }
}

async function resolve(conflictId: string, strategy: 'keep_server' | 'apply_client_as_new_revision') {
  if (resolvingId.value) return
  try {
    await ElMessageBox.confirm(
      strategy === 'keep_server' ? t('ux.confirmKeepServerBody') : t('ux.confirmApplyClientBody'),
      t('ux.confirmResolveConflictTitle'),
      {
        type: 'warning',
        confirmButtonText: t('common.confirm'),
        cancelButtonText: t('common.cancel')
      }
    )
  } catch {
    return
  }
  resolvingId.value = conflictId
  try {
    await httpClient.post('/sync/resolve-conflict', {
      conflict_id: conflictId,
      strategy,
      note:
        strategy === 'keep_server'
          ? t('pages.sync_conflicts_kept_server_version_on')
          : t('pages.sync_conflicts_applied_mobile_revision_on')
    })
    useFeedbackStore().success(t('pages.sync_conflicts_conflict_resolved'))
    await loadConflicts()
    window.dispatchEvent(new CustomEvent('tc-sync-updated'))
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    resolvingId.value = null
  }
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    conflictLoadSeq += 1
    auditLoadSeq += 1
    conflicts.value = []
    auditLogs.value = []
    auditTotal.value = 0
    auditPage.value = 1
    auditDenied.value = false
    loading.value = false
    auditLoading.value = false
    if (wsId) {
      void loadConflicts()
      void loadAuditLogs()
    }
  }
)

onMounted(() => {
  void loadConflicts()
  void loadAuditLogs()
})
</script>

<template>
  <section class="w17-page" aria-labelledby="sync-title">
    <header class="toolbar">
      <h1 id="sync-title" class="page-heading">{{ t('pages.sync_conflicts_sync_conflicts_audit_log') }}</h1>
      <el-radio-group v-model="statusFilter" size="small" @change="loadConflicts">
        <el-radio-button value="open">{{ t('pages.sync_conflicts_open') }}</el-radio-button>
        <el-radio-button value="resolved">{{ t('pages.sync_conflicts_resolved') }}</el-radio-button>
        <el-radio-button value="all">{{ t('pages.grading_studio_all') }}</el-radio-button>
      </el-radio-group>
    </header>

    <section v-if="conflicts.length > 0" class="conflicts-section" :class="{ refreshing: loading }">
      <div v-for="c in conflicts" :key="c.id" class="conflict-card">
        <div class="card-head">
          <el-tag :type="c.status === 'open' ? 'warning' : 'success'" size="small">
            {{ conflictTypeLabel(c.conflict_type) }}
          </el-tag>
          <span class="entity-title">
            {{ entityTypeLabel(c.entity_type) }}<template v-if="conflictSummarySubject(c)"> · {{ conflictSummarySubject(c) }}</template>
          </span>
          <div v-if="c.status === 'open'" class="card-actions-inline">
            <el-button size="small" link @click="toggleRawJson(c.id)">
              {{ rawJsonOpen[c.id] ? t('aligned.hideRawJson') : t('aligned.showRawJson') }}
            </el-button>
            <el-button
              size="small"
              :loading="resolvingId === c.id"
              :disabled="Boolean(resolvingId)"
              @click="resolve(c.id, 'keep_server')"
            >
              {{ t('pages.sync_conflicts_keep_server') }}
            </el-button>
            <el-button
              size="small"
              type="primary"
              :loading="resolvingId === c.id"
              :disabled="Boolean(resolvingId)"
              @click="resolve(c.id, 'apply_client_as_new_revision')"
            >
              {{ t('pages.sync_conflicts_apply_client') }}
            </el-button>
          </div>
          <div v-else class="card-actions-inline">
            <el-button size="small" link @click="toggleRawJson(c.id)">
              {{ rawJsonOpen[c.id] ? t('aligned.hideRawJson') : t('aligned.showRawJson') }}
            </el-button>
          </div>
        </div>

        <div class="field-diff-wrap">
          <table class="field-diff-table">
            <thead>
              <tr>
                <th>{{ t('aligned.diffField') }}</th>
                <th>{{ t('aligned.diffLocal') }}</th>
                <th>{{ t('aligned.diffServer') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in conflictDiffRows(c)" :key="row.field" :class="{ 'diff-changed': row.changed }">
                <td class="field-col">{{ row.fieldLabel }}</td>
                <td :class="{ 'val-local': row.changed }">{{ row.localText }}</td>
                <td :class="{ 'val-server': row.changed }">{{ row.serverText }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="rawJsonOpen[c.id]" class="tech-detail-wrap">
          <div class="tech-meta tc-num">ID: {{ c.entity_id }} · v{{ c.server_version }}</div>
          <div class="diff-grid">
            <div class="diff-box">
              <h4>{{ t('pages.sync_conflicts_local_mobile_payload') }}</h4>
              <pre>{{ JSON.stringify(c.local_payload, null, 2) }}</pre>
            </div>
            <div class="diff-box">
              <h4>{{ t('pages.sync_conflicts_server_snapshot') }}</h4>
              <pre>{{ JSON.stringify(c.server_payload, null, 2) }}</pre>
            </div>
          </div>
        </div>
      </div>
    </section>
    <section v-else-if="!loading" class="conflicts-empty-card">
      <el-empty :description="t('display.noConflicts')" :image-size="52" />
    </section>

    <section class="audit-card" v-loading="auditLoading">
      <div class="audit-bar">
        <div class="audit-bar-left">
          <span class="audit-title">{{ t('pages.sync_conflicts_audit_trail') }}</span>
          <span class="audit-count tc-num">{{ t('pages.sync_conflicts_entries', { p0: auditTotal }) }}</span>
        </div>
        <div v-if="!auditDenied" class="audit-filters">
          <el-select
            v-model="auditActionFilter"
            size="small"
            clearable
            filterable
            allow-create
            :placeholder="t('aligned.filterAction')"
            style="width: 175px"
            @change="onAuditFilterChange"
          >
            <el-option v-for="act in AUDIT_ACTION_KEYS" :key="act" :value="act" :label="actionLabel(act)" />
          </el-select>
          <el-select
            v-model="auditEntityFilter"
            size="small"
            clearable
            filterable
            allow-create
            :placeholder="t('aligned.filterEntityType')"
            style="width: 165px"
            @change="onAuditFilterChange"
          >
            <el-option v-for="ent in AUDIT_ENTITY_KEYS" :key="ent" :value="ent" :label="entityTypeLabel(ent)" />
          </el-select>
          <el-button
            v-if="auditActionFilter || auditEntityFilter"
            size="small"
            @click="resetAuditFilters"
          >
            {{ t('aligned.resetFilters') }}
          </el-button>
        </div>
      </div>
      <el-empty
        v-if="auditDenied"
        :description="t('pages.sync_conflicts_admin_permission_required_to')"
      />
      <template v-else>
        <el-table :data="auditLogs" size="small">
          <el-table-column prop="created_at" :label="t('pages.sync_conflicts_time')" width="180">
            <template #default="{ row }">
              <span class="tc-num time-mono">{{ row.created_at.replace('T', ' ').slice(0, 19) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="actor_name" :label="t('pages.sync_conflicts_actor')" width="140" />
          <el-table-column prop="action" :label="t('pages.sync_conflicts_action')" width="180">
            <template #default="{ row }">
              <el-tag size="small">{{ actionLabel(row.action) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="entity_type" :label="t('pages.sync_conflicts_entity')" width="140">
            <template #default="{ row }">
              <span>{{ entityTypeLabel(row.entity_type) }}</span>
            </template>
          </el-table-column>
          <el-table-column :label="t('pages.sync_conflicts_details')" min-width="220">
            <template #default="{ row }">
              <span class="details-text">{{ formatDetails(row.details) }}</span>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </section>
    <TablePagination
      v-if="!auditDenied && auditTotal > 0"
      v-model:current-page="auditPage"
      v-model:page-size="auditPageSize"
      :total="auditTotal"
      @change="loadAuditLogs"
    />
  </section>
</template>

<style scoped>
.w17-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
.conflicts-section {
  transition: opacity 120ms ease;
}
.conflicts-section.refreshing {
  opacity: 0.6;
}
.conflicts-empty-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
}
.conflict-card {
  background: var(--tc-surface-card);
  border: 1px solid #d97706;
  border-radius: var(--tc-radius-lg);
  padding: 16px;
  margin-bottom: 12px;
}
.card-head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
  font-size: 13px;
}
.entity-title {
  font-weight: 600;
  color: var(--tc-text-primary);
}
.tech-detail-wrap {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.tech-meta {
  font-size: 11px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-muted);
}
.time-mono {
  font-family: var(--tc-font-mono);
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.card-actions-inline {
  margin-left: auto;
  display: flex;
  gap: 8px;
}
.diff-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}
.diff-box {
  background: var(--tc-bg-page);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-md);
  padding: 10px 12px;
}
.diff-box h4 {
  margin: 0 0 6px;
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.diff-box pre {
  margin: 0;
  font-size: 12px;
  font-family: var(--tc-font-mono);
  overflow-x: auto;
}
.audit-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.audit-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  background: var(--tc-surface-subtle);
  border-bottom: 1px solid var(--tc-border-default);
}
.audit-bar-left,
.audit-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.field-diff-wrap {
  overflow-x: auto;
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-md);
}
.field-diff-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.field-diff-table th,
.field-diff-table td {
  padding: 6px 10px;
  border-bottom: 1px solid var(--tc-border-default);
  text-align: left;
  word-break: break-word;
}
.field-diff-table tr:last-child td {
  border-bottom: none;
}
.field-diff-table th {
  background: var(--tc-surface-subtle);
  font-weight: 600;
  color: var(--tc-text-secondary);
}
.field-diff-table tr.diff-changed {
  background: rgba(217, 119, 6, 0.1);
}
.field-col {
  font-weight: 600;
  width: 150px;
}
.val-local {
  color: #b45309;
  font-weight: 600;
}
.val-server {
  color: var(--tc-brand-primary);
  font-weight: 600;
}
html.dark .val-local {
  color: #fcd34d;
}
.audit-title {
  font-size: 13px;
  font-weight: 600;
}
.audit-count {
  font-size: 12px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.details-text {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
</style>
