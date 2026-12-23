<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import type { AiVendorKey, ProviderItem, ProviderPayload, ProviderPresetItem } from '@/api/modules/aiProviders'
import { useI18n } from '@/i18n'
import { useFeedbackStore } from '@/stores/feedback'

const { t } = useI18n()

const props = defineProps<{
  modelValue: boolean
  presets: ProviderPresetItem[]
  editing?: ProviderItem | null
  initialPreset?: ProviderPresetItem | null
  saving?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'save', payload: ProviderPayload, editingId?: string): void
}>()

const form = reactive({
  name: '',
  provider_type: 'deepseek' as AiVendorKey,
  base_url: '',
  api_key: '',
  model_name: '',
  temperature: 0.1,
  stream: true,
  thinking_mode: 'default' as 'default' | 'limited' | 'suppress'
})

const showAdvanced = ref(false)

const currentPreset = computed(() => props.presets.find((p) => p.key === form.provider_type))
const needsManualEndpoint = computed(
  () => form.provider_type === 'openai_compatible' || form.provider_type === 'dify' || form.provider_type === 'ollama'
)

watch(
  () => [props.modelValue, props.editing, props.initialPreset] as const,
  ([open, edit, preset]) => {
    if (!open) return
    if (edit) {
      form.name = edit.name
      form.provider_type = edit.provider_type
      form.base_url = edit.base_url
      form.api_key = edit.api_key_masked || ''
      form.model_name = edit.model_name
      form.temperature = edit.default_params?.temperature ?? 0.1
      form.stream = edit.default_params?.stream ?? true
      form.thinking_mode = edit.default_params?.thinking_mode ?? 'default'
      showAdvanced.value = true
    } else if (preset) {
      form.name = preset.label
      form.provider_type = preset.key
      form.base_url = preset.default_base_url
      form.api_key = ''
      form.model_name = preset.default_model
      form.temperature = 0.1
      form.stream = true
      form.thinking_mode = 'default'
      showAdvanced.value = preset.key === 'ollama'
    } else {
      form.name = ''
      form.provider_type = 'openai_compatible'
      form.base_url = ''
      form.api_key = ''
      form.model_name = ''
      form.temperature = 0.1
      form.stream = true
      form.thinking_mode = 'default'
      showAdvanced.value = true
    }
  },
  { immediate: true }
)

function onVendorChange(vendorKey: AiVendorKey) {
  const p = props.presets.find((item) => item.key === vendorKey)
  if (p && !props.editing) {
    form.base_url = p.default_base_url
    form.model_name = p.default_model
    form.name = p.label
    showAdvanced.value = p.key === 'ollama'
  } else if (!p) {
    showAdvanced.value = true
  }
}

function submit() {
  const preset = currentPreset.value
  const requiresKey = preset ? preset.requires_api_key : form.provider_type !== 'ollama'
  const rawKey = form.api_key.trim()
  if (!props.editing && requiresKey && !rawKey) {
    useFeedbackStore().warning(t('pages.provider_config_api_key_required'))
    return
  }
  const resolvedName = form.name.trim() || preset?.label || form.model_name.trim()
  const resolvedModel = form.model_name.trim() || preset?.default_model || ''
  const resolvedBaseUrl = form.base_url.trim() || preset?.default_base_url || ''
  if (!resolvedModel || !resolvedBaseUrl) {
    useFeedbackStore().warning(t('pages.ai_assistant_enter_name_and_model'))
    showAdvanced.value = true
    return
  }
  emit(
    'save',
    {
      name: resolvedName,
      provider_type: form.provider_type,
      base_url: resolvedBaseUrl,
      api_key: rawKey,
      model_name: resolvedModel,
      default_params: {
        temperature: form.temperature,
        stream: form.stream,
        thinking_mode: form.thinking_mode
      }
    },
    props.editing?.id
  )
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="editing ? t('pages.provider_config_edit_provider') : (currentPreset?.label || t('pages.provider_config_add_model_provider'))"
    width="480px"
    align-center
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <div v-if="currentPreset && !editing" class="preset-summary">
      <span class="vendor-dot" :style="{ backgroundColor: currentPreset.badge_color }" aria-hidden="true" />
      <div class="preset-summary-text">
        <div class="preset-summary-title">
          <strong>{{ currentPreset.label }}</strong>
          <el-tag v-if="currentPreset.supports_vision" size="small" type="success">{{ t('pages.provider_preset__vision') }}</el-tag>
        </div>
        <div class="preset-summary-hint">
          {{ t('pages.provider_config_auto_preset_hint', { p0: form.model_name || currentPreset.default_model }) }}
        </div>
      </div>
    </div>

    <el-form label-position="top" @submit.prevent="submit">
      <el-form-item
        :label="currentPreset?.requires_api_key === false ? t('pages.provider_config_api_key_optional_for') : 'API Key'"
        :required="!editing && currentPreset?.requires_api_key !== false"
      >
        <el-input
          v-model="form.api_key"
          type="password"
          show-password
          autofocus
          :placeholder="editing ? t('pages.provider_config_leave_blank_to_keep') : t('pages.provider_config_api_key_placeholder')"
          @keyup.enter="submit"
        />
      </el-form-item>

      <button
        type="button"
        class="advanced-toggle"
        :aria-expanded="showAdvanced || needsManualEndpoint"
        @click="showAdvanced = !showAdvanced"
      >
        <span>{{ t('pages.provider_config_advanced_settings') }}</span>
        <span>{{ showAdvanced || needsManualEndpoint ? '▲' : '▼' }}</span>
      </button>

      <div v-if="showAdvanced || needsManualEndpoint" class="advanced-panel">
        <el-form-item :label="t('pages.provider_config_protocol')" required>
          <el-select v-model="form.provider_type" style="width: 100%" @change="onVendorChange">
            <el-option v-for="p in presets" :key="p.key" :value="p.key" :label="`${p.label} (${p.protocol})`" />
            <el-option value="openai_compatible" :label="t('pages.provider_config_custom_openai_compatible')" />
            <el-option value="dify" :label="t('pages.provider_config_dify_workflow_optional')" />
          </el-select>
        </el-form-item>

        <el-form-item :label="t('pages.provider_config_model_name')" required>
          <el-select
            v-model="form.model_name"
            filterable
            allow-create
            default-first-option
            style="width: 100%"
            :placeholder="t('pages.provider_config_select_or_enter_model')"
          >
            <el-option
              v-for="m in currentPreset?.recommended_models || []"
              :key="m"
              :value="m"
              :label="m"
            />
          </el-select>
        </el-form-item>

        <el-form-item :label="t('pages.provider_config_base_url')" required>
          <el-input v-model="form.base_url" :placeholder="t('pages.provider_config_official_or_proxy_endpoint')" />
        </el-form-item>

        <el-form-item :label="t('pages.provider_config_name')">
          <el-input v-model="form.name" :placeholder="t('pages.provider_config_e_g_claude_sonnet')" />
        </el-form-item>

        <div class="inline-row">
          <el-form-item :label="t('pages.provider_config_temperature')">
            <el-input-number v-model="form.temperature" :min="0" :max="1" :step="0.1" />
          </el-form-item>
          <el-form-item :label="t('pages.provider_config_thinking')">
            <el-select v-model="form.thinking_mode" style="width: 140px">
              <el-option value="default" :label="t('pages.provider_config_default')" />
              <el-option value="limited" :label="t('pages.provider_config_limited')" />
              <el-option value="suppress" :label="t('pages.provider_config_suppress')" />
            </el-select>
          </el-form-item>
          <el-form-item :label="t('pages.provider_config_streaming')">
            <el-switch v-model="form.stream" />
          </el-form-item>
        </div>
      </div>
    </el-form>

    <template #footer>
      <el-button :disabled="saving" @click="emit('update:modelValue', false)">{{ t('pages.grading_studio_cancel') }}</el-button>
      <el-button type="primary" :loading="saving" :disabled="saving" @click="submit">
        {{ editing ? t('pages.provider_config_save') : t('pages.provider_config_save_and_enable') }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.preset-summary {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  margin-bottom: 14px;
  border-radius: var(--tc-radius-md);
  background: var(--tc-surface-subtle, rgba(37, 99, 235, 0.06));
  border: 1px solid var(--tc-border-default);
}
.vendor-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-top: 5px;
  flex-shrink: 0;
}
.preset-summary-text {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.preset-summary-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}
.preset-summary-hint {
  font-size: 12px;
  color: var(--tc-text-secondary);
  line-height: 1.45;
}
.advanced-toggle {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 10px;
  margin-bottom: 10px;
  border: 1px dashed var(--tc-border-default);
  border-radius: var(--tc-radius-sm, 6px);
  background: transparent;
  color: var(--tc-text-secondary);
  font-size: 12px;
  cursor: pointer;
}
.advanced-toggle:hover {
  border-color: var(--tc-brand-primary);
  color: var(--tc-brand-primary);
}
.advanced-panel {
  max-height: 45vh;
  overflow-y: auto;
  padding: 10px 12px 2px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle, rgba(148, 163, 184, 0.06));
}
.inline-row {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
}
</style>
