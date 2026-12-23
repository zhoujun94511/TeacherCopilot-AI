<script setup lang="ts">
import type { ProviderPresetItem } from '@/api/modules/aiProviders'
import { useI18n } from '@/i18n'

const { t } = useI18n()

defineProps<{
  presets: ProviderPresetItem[]
  selectedKey?: string
}>()

const emit = defineEmits<{
  (e: 'select', preset: ProviderPresetItem): void
}>()
</script>

<template>
  <div class="preset-grid" role="list" :aria-label="t('pages.provider_preset__provider_presets')">
    <button
      v-for="preset in presets"
      :key="preset.key"
      type="button"
      class="preset-card"
      :class="{ active: selectedKey === preset.key }"
      @click="emit('select', preset)"
    >
      <div class="preset-top">
        <span class="vendor-dot" :style="{ backgroundColor: preset.badge_color }" aria-hidden="true" />
        <strong class="vendor-title">{{ preset.label }}</strong>
        <el-tag v-if="preset.supports_vision" size="small" type="info">{{ t('pages.provider_preset__vision') }}</el-tag>
      </div>
      <div class="preset-model">{{ preset.default_model }}</div>
    </button>
  </div>
</template>

<style scoped>
.preset-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 960px) {
  .preset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .preset-grid {
    grid-template-columns: 1fr;
  }
}
.preset-card {
  text-align: left;
  padding: 14px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.15s ease;
}
.preset-card:hover,
.preset-card.active {
  border-color: var(--tc-brand-primary);
}
.preset-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.vendor-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}
.vendor-title {
  font-size: 14px;
  flex: 1;
}
.preset-model {
  font-size: 12px;
  color: var(--tc-brand-primary);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.preset-hint {
  font-size: 12px;
  color: var(--tc-text-secondary);
  line-height: 1.45;
}
</style>
