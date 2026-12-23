<script setup lang="ts">
import { computed } from 'vue'
import type { ProviderItem } from '@/api/modules/aiProviders'
import { useI18n } from '@/i18n'

const { t } = useI18n()

defineProps<{
  providers: ProviderItem[]
  loading?: boolean
  actingId?: string | null
}>()

const emit = defineEmits<{
  (e: 'activate', id: string): void
  (e: 'test', id: string): void
  (e: 'edit', item: ProviderItem): void
  (e: 'delete', item: ProviderItem): void
}>()

const vendorLabels = computed<Record<string, string>>(() => ({
  anthropic: 'Anthropic',
  qwen: t('pages.provider_list_qwen'),
  gemini: 'Gemini',
  deepseek: 'DeepSeek',
  openai: 'OpenAI',
  ollama: 'Ollama',
  openai_compatible: t('pages.provider_list_openai_compat'),
  dify: 'Dify'
}))
</script>

<template>
  <el-table :data="providers" v-loading="loading" stripe>
    <el-table-column prop="name" :label="t('pages.provider_config_name')" min-width="160">
      <template #default="{ row }">
        <span>{{ row.name }}</span>
        <el-tag v-if="row.is_default" type="success" size="small" style="margin-left: 8px">{{ t('pages.provider_list_default') }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column :label="t('pages.provider_list_vendor')" width="120">
      <template #default="{ row }">
        <el-tag size="small">{{ vendorLabels[row.provider_type] || row.provider_type }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column prop="model_name" :label="t('pages.grading_studio_model')" min-width="180" />
    <el-table-column prop="api_key_masked" :label="t('pages.provider_list_api_key')" width="130">
      <template #default="{ row }">
        {{ row.api_key_masked || t('pages.provider_list_none_local') }}
      </template>
    </el-table-column>
    <el-table-column :label="t('pages.grading_studio_actions')" width="240">
      <template #default="{ row }">
        <el-button
          v-if="!row.is_default"
          link
          type="primary"
          :loading="actingId === row.id"
          :disabled="Boolean(actingId)"
          @click="emit('activate', row.id)"
        >
          {{ t('pages.provider_list_set_default') }}
        </el-button>
        <el-button
          link
          type="success"
          :loading="actingId === row.id"
          :disabled="Boolean(actingId)"
          @click="emit('test', row.id)"
        >
          {{ t('pages.provider_list_verify') }}
        </el-button>
        <el-button link :disabled="Boolean(actingId)" @click="emit('edit', row)">{{ t('pages.provider_list_edit') }}</el-button>
        <el-button
          link
          type="danger"
          :loading="actingId === row.id"
          :disabled="Boolean(actingId)"
          @click="emit('delete', row)"
        >
          {{ t('pages.provider_list_delete') }}
        </el-button>
      </template>
    </el-table-column>
  </el-table>
</template>
