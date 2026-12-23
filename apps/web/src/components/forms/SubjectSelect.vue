<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '@/i18n'

const { t, isEnglish } = useI18n()

const DEFAULT_SUBJECTS: Array<[string, string]> = [
  ['语文', 'Chinese'],
  ['数学', 'Math'],
  ['英语', 'English'],
  ['物理', 'Physics'],
  ['化学', 'Chemistry'],
  ['生物', 'Biology'],
  ['历史', 'History'],
  ['地理', 'Geography'],
  ['道德与法治', 'Civics'],
  ['科学', 'Science'],
  ['信息科技', 'IT'],
  ['体育', 'PE'],
  ['音乐', 'Music'],
  ['美术', 'Art'],
  ['班会', 'Homeroom']
]

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    size?: 'large' | 'default' | 'small'
    clearable?: boolean
    width?: string
  }>(),
  {
    placeholder: '',
    size: 'default',
    clearable: true,
    width: '132px'
  }
)

const resolvedPlaceholder = computed(() => props.placeholder || t('pages.subject_select_subject'))
const emit = defineEmits<{ (e: 'update:modelValue', value: string): void }>()
</script>

<template>
  <el-select
    :model-value="modelValue"
    :placeholder="resolvedPlaceholder"
    :size="size"
    :clearable="clearable"
    filterable
    allow-create
    default-first-option
    :style="{ width }"
    @update:model-value="(v: string) => emit('update:modelValue', v || '')"
  >
    <el-option v-for="[zh, en] in DEFAULT_SUBJECTS" :key="zh" :label="isEnglish ? en : zh" :value="zh" />
  </el-select>
</template>
