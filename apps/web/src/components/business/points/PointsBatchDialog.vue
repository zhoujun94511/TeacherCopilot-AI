<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { coreBusinessApi, type PointRuleItem, type StudentItem } from '@/api/modules/coreBusiness'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'

const props = defineProps<{
  modelValue: boolean
  classId: string
  students: StudentItem[]
  activeRules: PointRuleItem[]
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'saved'): void
}>()

const { t } = useI18n()
const savingBatch = ref(false)
const batchForm = reactive({ student_ids: [] as string[], rule_id: '', delta: 2, reason: '' })

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      batchForm.student_ids = []
      batchForm.rule_id = ''
      batchForm.delta = 2
      batchForm.reason = ''
    }
  }
)

function onSelectBatchRule(ruleId: string) {
  const matched = props.activeRules.find((r) => r.id === ruleId)
  if (matched) {
    batchForm.delta = matched.default_delta
    batchForm.reason = matched.name
  }
}

async function onSubmitBatchPoints() {
  if (!props.classId || savingBatch.value) return
  if (batchForm.student_ids.length === 0) {
    return useFeedbackStore().warning(t('ux.selectStudentFirst'))
  }
  if (batchForm.delta === 0) {
    return useFeedbackStore().warning(t('pages.points_delta_nonzero'))
  }
  const matchedRule = batchForm.rule_id ? props.activeRules.find((r) => r.id === batchForm.rule_id) : null
  const finalReason = batchForm.reason.trim() || matchedRule?.name || t('ux.defaultPointReason')
  savingBatch.value = true
  try {
    const res = await coreBusinessApi.batchAddPoints(props.classId, {
      student_ids: batchForm.student_ids,
      rule_id: batchForm.rule_id || null,
      delta: batchForm.delta,
      reason: finalReason
    })
    emit('update:modelValue', false)
    useFeedbackStore().success(t('aligned.batchPointsRecorded', { count: res.created ?? batchForm.student_ids.length }))
    emit('saved')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingBatch.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="t('aligned.batchAwardTitle')"
    width="480px"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <el-form label-position="top">
      <el-form-item :label="t('aligned.selectMultipleStudents')" required>
        <div style="display: flex; gap: 8px; margin-bottom: 6px">
          <el-button size="small" @click="batchForm.student_ids = students.map((s) => s.id)">
            {{ t('aligned.selectAllStudents') }}
          </el-button>
          <el-button size="small" @click="batchForm.student_ids = []">{{ t('aligned.clearSelection') }}</el-button>
        </div>
        <el-select v-model="batchForm.student_ids" multiple filterable style="width: 100%" :placeholder="t('aligned.selectMultipleStudents')">
          <el-option v-for="s in students" :key="s.id" :value="s.id" :label="`${s.name} (${s.student_no || '-'})`" />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('pages.points_rule_select')">
        <el-select v-model="batchForm.rule_id" clearable style="width: 100%" @change="onSelectBatchRule">
          <el-option
            v-for="r in activeRules"
            :key="r.id"
            :value="r.id"
            :label="`${r.name} (${r.default_delta > 0 ? `+${r.default_delta}` : r.default_delta})`"
          />
        </el-select>
      </el-form-item>
      <el-form-item :label="t('pages.student_profile_delta')" required>
        <el-input-number v-model="batchForm.delta" :min="-100" :max="100" />
      </el-form-item>
      <el-form-item :label="t('pages.points_reason')">
        <el-input v-model="batchForm.reason" :placeholder="t('pages.points_reason')" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">{{ t('common.cancel') }}</el-button>
      <el-button type="primary" :loading="savingBatch" :disabled="savingBatch || batchForm.delta === 0" @click="onSubmitBatchPoints">
        {{ t('common.confirm') }}
      </el-button>
    </template>
  </el-dialog>
</template>
