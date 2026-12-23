<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/i18n'

const { t, isEnglish } = useI18n()

const GRADE_LEVELS: Array<[string, string]> = [
  ['一年级', 'Grade 1'],
  ['二年级', 'Grade 2'],
  ['三年级', 'Grade 3'],
  ['四年级', 'Grade 4'],
  ['五年级', 'Grade 5'],
  ['六年级', 'Grade 6'],
  ['初一', 'Grade 7'],
  ['初二', 'Grade 8'],
  ['初三', 'Grade 9'],
  ['高一', 'Grade 10'],
  ['高二', 'Grade 11'],
  ['高三', 'Grade 12']
]

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
  }>(),
  {
    placeholder: ''
  }
)

const resolvedPlaceholder = computed(() => props.placeholder || t('pages.grade_level_sele_grade'))
const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()
</script>

<template>
  <el-select
    :model-value="modelValue"
    :placeholder="resolvedPlaceholder"
    clearable
    filterable
    allow-create
    default-first-option
    style="width: 100%"
    @update:model-value="(v: string) => emit('update:modelValue', v || '')"
  >
    <el-option v-for="[zh, en] in GRADE_LEVELS" :key="zh" :label="isEnglish ? en : zh" :value="zh" />
  </el-select>
</template>
