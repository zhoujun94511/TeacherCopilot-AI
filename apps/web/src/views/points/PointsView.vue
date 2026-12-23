<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useFeedbackStore } from '@/stores/feedback'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import {
  coreBusinessApi,
  type LeaderboardItem,
  type PointRecordItem,
  type PointRuleItem,
  type StudentItem
} from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import TablePagination from '@/components/tables/TablePagination.vue'
import PointsRulesCard from '@/components/business/points/PointsRulesCard.vue'
import PointsBatchDialog from '@/components/business/points/PointsBatchDialog.vue'

const classroom = useClassroomStore()
const { t } = useI18n()
const students = ref<StudentItem[]>([])
const records = ref<PointRecordItem[]>([])
const recPage = ref(1)
const recPageSize = ref(10)
const pagedRecords = computed(() =>
  records.value.slice((recPage.value - 1) * recPageSize.value, recPage.value * recPageSize.value)
)
const leaderboard = ref<LeaderboardItem[]>([])
const rules = ref<PointRuleItem[]>([])
const form = reactive({ student_id: '', rule_id: '', delta: 2, reason: '' })
const showRuleDialog = ref(false)
const savingRule = ref(false)
const editingRuleId = ref<string | null>(null)
const actingRuleId = ref<string | null>(null)
const ruleForm = reactive({ name: '', default_delta: 2, scope_class: true })
const showBatchDialog = ref(false)
const submitting = ref(false)
const loading = ref(false)
const voidingId = ref<string | null>(null)
const activeRules = computed(() => rules.value.filter((r) => r.is_active !== false))
let loadSeq = 0

async function loadAll() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++loadSeq
  loading.value = true
  try {
    const [stus, recs, lb, ruleList] = await Promise.all([
      coreBusinessApi.listStudents(targetClassId),
      coreBusinessApi.listPoints(targetClassId),
      coreBusinessApi.getLeaderboard(targetClassId),
      coreBusinessApi.listPointRules(targetClassId, true)
    ])
    if (seq !== loadSeq) return
    students.value = stus
    records.value = recs
    leaderboard.value = lb
    rules.value = ruleList
  } catch {
    if (seq === loadSeq) useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function onSelectRule(ruleId: string) {
  if (!ruleId) return
  const matched = rules.value.find((r) => r.id === ruleId)
  if (matched) {
    form.delta = matched.default_delta
    form.reason = matched.name
  }
}

function openAddRule() {
  editingRuleId.value = null
  ruleForm.name = ''
  ruleForm.default_delta = 2
  ruleForm.scope_class = true
  showRuleDialog.value = true
}

function openEditRule(rule: PointRuleItem) {
  editingRuleId.value = rule.id
  ruleForm.name = rule.name
  ruleForm.default_delta = rule.default_delta
  ruleForm.scope_class = Boolean(rule.class_id)
  showRuleDialog.value = true
}

async function onCreateRule() {
  if (savingRule.value) return
  if (!ruleForm.name.trim()) {
    return useFeedbackStore().warning(t('pages.points_rule_name_required'))
  }
  if (ruleForm.default_delta === 0) {
    return useFeedbackStore().warning(t('pages.points_delta_nonzero'))
  }
  savingRule.value = true
  try {
    if (editingRuleId.value) {
      await coreBusinessApi.updatePointRule(editingRuleId.value, {
        name: ruleForm.name.trim(),
        default_delta: ruleForm.default_delta
      })
      useFeedbackStore().success(t('aligned.ruleUpdated'))
    } else {
      await coreBusinessApi.createPointRule({
        class_id: ruleForm.scope_class ? classroom.activeClassId || null : null,
        name: ruleForm.name.trim(),
        default_delta: ruleForm.default_delta
      })
      useFeedbackStore().success(t('pages.points_rule_saved'))
    }
    showRuleDialog.value = false
    if (classroom.activeClassId) {
      rules.value = await coreBusinessApi.listPointRules(classroom.activeClassId, true)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingRule.value = false
  }
}

async function onToggleRuleActive(rule: PointRuleItem) {
  if (actingRuleId.value) return
  actingRuleId.value = rule.id
  try {
    const nextActive = rule.is_active === false
    await coreBusinessApi.updatePointRule(rule.id, { is_active: nextActive })
    if (!nextActive && form.rule_id === rule.id) form.rule_id = ''
    useFeedbackStore().success(t('aligned.ruleUpdated'))
    if (classroom.activeClassId) {
      rules.value = await coreBusinessApi.listPointRules(classroom.activeClassId, true)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingRuleId.value = null
  }
}

async function onDeleteRule(rule: PointRuleItem) {
  if (actingRuleId.value) return
  try {
    await ElMessageBox.confirm(t('aligned.deleteRuleConfirm', { name: rule.name }), t('common.delete'), {
      type: 'warning'
    })
  } catch {
    return
  }
  actingRuleId.value = rule.id
  try {
    await coreBusinessApi.deletePointRule(rule.id)
    if (form.rule_id === rule.id) form.rule_id = ''
    useFeedbackStore().success(t('aligned.ruleDeleted'))
    if (classroom.activeClassId) {
      rules.value = await coreBusinessApi.listPointRules(classroom.activeClassId, true)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingRuleId.value = null
  }
}

function openBatchAward() {
  showBatchDialog.value = true
}

async function reloadPointsOnly() {
  const targetClassId = classroom.activeClassId
  if (!targetClassId) return
  const seq = ++loadSeq
  try {
    const [recs, lb] = await Promise.all([
      coreBusinessApi.listPoints(targetClassId),
      coreBusinessApi.getLeaderboard(targetClassId)
    ])
    if (seq !== loadSeq) return
    records.value = recs
    leaderboard.value = lb
  } catch {
    if (seq === loadSeq) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function onAddPoint() {
  if (!classroom.activeClassId || !form.student_id) {
    return useFeedbackStore().warning(t('ux.selectStudentFirst'))
  }
  if (form.delta === 0) {
    return useFeedbackStore().warning(t('pages.points_delta_nonzero'))
  }
  if (submitting.value) return
  const matchedRule = form.rule_id ? rules.value.find((r) => r.id === form.rule_id) : null
  const finalReason = form.reason.trim() || matchedRule?.name || t('ux.defaultPointReason')
  submitting.value = true
  try {
    await coreBusinessApi.addPoint(classroom.activeClassId, {
      student_id: form.student_id,
      rule_id: form.rule_id || null,
      delta: form.delta,
      reason: finalReason
    })
    form.reason = ''
    form.rule_id = ''
    useFeedbackStore().success(t('pages.points_points_recorded'))
    await reloadPointsOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    submitting.value = false
  }
}

async function onQuickRuleAward(rule: PointRuleItem) {
  if (!classroom.activeClassId || submitting.value) return
  if (!form.student_id) {
    form.rule_id = rule.id
    form.delta = rule.default_delta
    form.reason = rule.name
    useFeedbackStore().warning(t('ux.selectStudentFirst'))
    return
  }
  submitting.value = true
  try {
    await coreBusinessApi.addPoint(classroom.activeClassId, {
      student_id: form.student_id,
      rule_id: rule.id,
      delta: rule.default_delta,
      reason: rule.name
    })
    useFeedbackStore().success(t('pages.points_points_recorded'))
    await reloadPointsOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    submitting.value = false
  }
}

async function onVoid(id: string) {
  if (voidingId.value) return
  let voidReason = ''
  try {
    const { value } = await ElMessageBox.prompt(t('aligned.voidReasonPrompt'), t('aligned.voidReasonTitle'), {
      confirmButtonText: t('common.confirm'),
      cancelButtonText: t('common.cancel'),
      inputValidator: (v: string) => (v && v.trim().length > 0 ? true : t('aligned.voidReasonRequired'))
    })
    voidReason = (value || '').trim()
  } catch {
    return
  }
  if (!voidReason) return
  voidingId.value = id
  try {
    await coreBusinessApi.voidPoint(id, voidReason)
    useFeedbackStore().success(t('pages.points_entry_voided'))
    await reloadPointsOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    voidingId.value = null
  }
}

const exportingPoints = ref(false)

async function onExportPoints(format: 'xlsx' | 'csv' = 'xlsx') {
  if (!classroom.activeClassId || exportingPoints.value) return
  exportingPoints.value = true
  try {
    await downloadAuthenticatedFile(`/classes/${classroom.activeClassId}/points/export`, {
      params: { format },
      fallbackFilename: `points.${format}`
    })
    useFeedbackStore().success(t('pages.points_exported', { p0: format.toUpperCase() }))
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    useFeedbackStore().error(msg)
  } finally {
    exportingPoints.value = false
  }
}

watch(
  () => classroom.activeClassId,
  (id) => {
    loadSeq += 1
    form.student_id = ''
    form.rule_id = ''
    recPage.value = 1
    if (id) {
      void loadAll()
    } else {
      students.value = []
      records.value = []
      leaderboard.value = []
      rules.value = []
    }
  },
  { immediate: true }
)
onMounted(async () => {
  await classroom.fetchClasses()
})
</script>

<template>
  <section class="w09-page" aria-labelledby="points-title">
    <header class="w09-header">
      <h1 id="points-title" class="page-heading">{{ t('pages.points_points_ledger_leaderboard') }}</h1>
      <div class="w09-head-actions">
        <el-button type="primary" plain :disabled="!classroom.activeClassId || students.length === 0" @click="openBatchAward">
          {{ t('aligned.batchAwardBtn') }}
        </el-button>
        <el-button :disabled="!classroom.activeClassId" @click="openAddRule">
          + {{ t('pages.points_add_rule') }}
        </el-button>
        <el-dropdown
          :disabled="!classroom.activeClassId || exportingPoints"
          @command="(fmt: 'xlsx' | 'csv') => onExportPoints(fmt)"
        >
          <el-button :loading="exportingPoints" :disabled="!classroom.activeClassId">
            {{ t('pages.points_export_btn') }}
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="xlsx">{{ t('pages.export_excel') }}</el-dropdown-item>
              <el-dropdown-item command="csv">{{ t('pages.export_csv') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <el-empty v-if="!classroom.activeClassId" :description="t('pages.attendance_leave_create_a_class_first')" />

    <template v-else>
    <div class="record-card">
      <div class="record-bar">
        <el-select v-model="form.student_id" filterable :placeholder="t('pages.grading_studio_select_student')" style="width: 180px">
          <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
        </el-select>
        <el-select
          v-model="form.rule_id"
          clearable
          :placeholder="t('pages.points_rule_select')"
          style="width: 200px"
          @change="onSelectRule"
        >
          <el-option
            v-for="r in activeRules"
            :key="r.id"
            :value="r.id"
            :label="`${r.name} (${r.default_delta > 0 ? `+${r.default_delta}` : r.default_delta})`"
          />
        </el-select>
        <el-input-number v-model="form.delta" :min="-100" :max="100" />
        <el-input
          v-model="form.reason"
          :placeholder="t('pages.points_reason')"
          class="reason-input"
          @keyup.enter="onAddPoint"
        />
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="!classroom.activeClassId || form.delta === 0 || submitting"
          @click="onAddPoint"
        >
          {{ t('pages.points_record_points') }}
        </el-button>
      </div>

      <div v-if="activeRules.length > 0" class="quick-chips-bar">
        <span class="quick-chips-label">{{ t('ux.quickRulesLabel') }}</span>
        <div class="quick-chips-list">
          <button
            v-for="r in activeRules"
            :key="r.id"
            type="button"
            class="quick-rule-chip"
            :class="r.default_delta >= 0 ? 'pos' : 'neg'"
            :disabled="submitting"
            @click="onQuickRuleAward(r)"
          >
            <span class="tc-num">{{ r.default_delta > 0 ? `+${r.default_delta}` : r.default_delta }}</span>
            <span>{{ r.name }}</span>
          </button>
        </div>
        <span class="quick-chips-hint">{{ t('ux.quickRulesHint') }}</span>
      </div>
    </div>

    <div class="w09-grid">
      <div class="ledger-col">
        <section class="ledger-card" v-loading="loading">
          <div class="card-bar">
            <span class="card-title">{{ t('pages.points_points_history') }}</span>
            <span class="card-count tc-num">{{ t('pages.points_entries', { p0: records.length }) }}</span>
          </div>
          <el-table :data="pagedRecords">
            <el-table-column prop="student_name" :label="t('pages.grades_student')" width="110">
              <template #default="{ row }">
                <span class="stu-name">{{ row.student_name }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="reason" :label="t('pages.points_reason_2')" min-width="180" />
            <el-table-column :label="t('aligned.recordedAt')" width="142">
              <template #default="{ row }">
                <span class="tc-num time-cell">{{ (row.recorded_at || '').replace('T', ' ').slice(0, 16) || '—' }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="t('pages.student_profile_delta')" width="84" align="right">
              <template #default="{ row }">
                <span class="delta-num tc-num" :class="row.delta >= 0 ? 'pos' : 'neg'">
                  {{ row.delta > 0 ? `+${row.delta}` : row.delta }}
                </span>
              </template>
            </el-table-column>
            <el-table-column :label="t('pages.settings_action')" width="96" align="right">
              <template #default="{ row }">
                <el-tag v-if="row.is_voided" type="info" size="small">{{ t('pages.student_profile_voided') }}</el-tag>
                <el-button
                  v-else
                  link
                  type="danger"
                  :loading="voidingId === row.id"
                  :disabled="Boolean(voidingId)"
                  @click="onVoid(row.id)"
                >
                  {{ t('pages.points_void') }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </section>
        <TablePagination
          v-model:current-page="recPage"
          v-model:page-size="recPageSize"
          :total="records.length"
          style="margin-top: 12px"
        />
      </div>

      <aside class="right-col">
        <div class="rank-card" v-loading="loading">
          <h2 class="rank-heading">{{ t('pages.points_leaderboard') }}</h2>
          <div v-if="leaderboard.length" class="rank-list">
            <div v-for="(item, idx) in leaderboard" :key="item.student_id" class="rank-row">
              <div class="rank-left">
                <span class="rank-idx tc-num" :class="{ top: idx < 3 }">{{ idx + 1 }}.</span>
                <span class="rank-name">{{ item.student_name }}</span>
              </div>
              <span class="rank-score tc-num" :class="{ top: idx < 3 && item.total_points > 0 }">
                {{ item.total_points > 0 ? `+${item.total_points}` : item.total_points }}
              </span>
            </div>
          </div>
          <el-empty v-else :description="t('pages.points_no_points_yet')" :image-size="56" />
        </div>

        <PointsRulesCard
          :rules="rules"
          :acting-rule-id="actingRuleId"
          @edit="openEditRule"
          @toggle-active="onToggleRuleActive"
          @delete="onDeleteRule"
        />
      </aside>
    </div>
    </template>

    <PointsBatchDialog
      v-model="showBatchDialog"
      :class-id="classroom.activeClassId"
      :students="students"
      :active-rules="activeRules"
      @saved="reloadPointsOnly"
    />

    <el-dialog v-model="showRuleDialog" :title="editingRuleId ? t('aligned.editRule') : t('pages.points_add_rule')" width="420px">
      <el-form label-position="top">
        <el-form-item :label="t('pages.points_rule_name')" required>
          <el-input v-model="ruleForm.name" :placeholder="t('pages.points_rule_name_placeholder')" />
        </el-form-item>
        <el-form-item :label="t('pages.points_rule_default_delta')" required>
          <el-input-number v-model="ruleForm.default_delta" :min="-100" :max="100" />
        </el-form-item>
        <el-form-item>
          <el-checkbox v-model="ruleForm.scope_class" :disabled="Boolean(editingRuleId)">
            {{ t('pages.points_rule_scope_class') }}
          </el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showRuleDialog = false">{{ t('pages.grading_studio_cancel') }}</el-button>
        <el-button
          type="primary"
          :loading="savingRule"
          :disabled="savingRule || ruleForm.default_delta === 0"
          @click="onCreateRule"
        >
          {{ t('pages.classes_students_save') }}
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.w09-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.w09-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.w09-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
.record-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.record-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.quick-chips-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--tc-border-default);
}
.quick-chips-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-secondary);
}
.quick-chips-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.quick-rule-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.12s ease, background-color 0.12s ease;
}
.quick-rule-chip.pos:hover:not(:disabled) {
  border-color: #15803d;
  background: rgba(21, 128, 61, 0.1);
  color: #15803d;
}
.quick-rule-chip.neg:hover:not(:disabled) {
  border-color: #b91c1c;
  background: rgba(185, 28, 28, 0.1);
  color: #b91c1c;
}
html.dark .quick-rule-chip.pos:hover:not(:disabled) {
  color: #86efac;
}
html.dark .quick-rule-chip.neg:hover:not(:disabled) {
  color: #fca5a5;
}
.quick-rule-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.quick-chips-hint {
  margin-left: auto;
  font-size: 11px;
  color: var(--tc-text-muted);
}
.reason-input {
  flex: 1;
  min-width: 220px;
}
.w09-grid {
  display: grid;
  grid-template-columns: minmax(0, 8fr) minmax(280px, 4fr);
  gap: 20px;
  align-items: start;
}
@media (max-width: 960px) {
  .w09-grid {
    grid-template-columns: 1fr;
  }
}
.ledger-card,
.rank-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.card-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--tc-surface-subtle);
  border-bottom: 1px solid var(--tc-border-default);
}
.card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.card-count {
  font-size: 12px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.stu-name {
  font-weight: 600;
  color: var(--tc-brand-primary);
}
.delta-num {
  font-family: var(--tc-font-mono);
  font-weight: 600;
}
.delta-num.pos {
  color: #15803d;
}
.delta-num.neg {
  color: #b91c1c;
}
html.dark .delta-num.pos {
  color: #86efac;
}
html.dark .delta-num.neg {
  color: #fca5a5;
}
.pager-wrap {
  padding: 10px 16px;
  border-top: 1px solid var(--tc-border-default);
}
.rank-card {
  padding: 18px 20px;
}
.rank-heading {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
}
.rank-list {
  display: flex;
  flex-direction: column;
}
.rank-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 0;
  border-bottom: 1px solid var(--tc-border-default);
  font-size: 14px;
}
.rank-row:last-child {
  border-bottom: none;
}
.rank-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rank-idx {
  width: 24px;
  font-family: var(--tc-font-mono);
  color: var(--tc-text-secondary);
}
.rank-idx.top {
  color: var(--tc-brand-primary);
  font-weight: 600;
}
.rank-name {
  font-weight: 500;
}
.rank-score {
  font-family: var(--tc-font-mono);
  font-weight: 600;
  color: var(--tc-text-primary);
}
.right-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.time-cell {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.rank-score.top {
  color: var(--tc-brand-primary);
}
</style>
