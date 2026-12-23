<script setup lang="ts">
import { useI18n } from '@/i18n'

const { locale, toggleLocale } = useI18n()
</script>

<template>
  <button
    type="button"
    class="tc-locale-toggle"
    :aria-label="locale === 'zh-CN' ? '切换为英文' : 'Switch to Chinese'"
    :title="locale === 'zh-CN' ? '点击切换英文' : 'Click to switch to Chinese'"
    @click="toggleLocale"
  >
    <span :class="['tc-locale-opt', { active: locale === 'zh-CN' }]">简中</span>
    <span class="tc-locale-sep">/</span>
    <span :class="['tc-locale-opt', { active: locale === 'en-US' }]">EN</span>
  </button>
</template>

<style scoped>
.tc-locale-toggle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-muted);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease, color 0.16s ease;
}

.tc-locale-toggle:hover {
  border-color: var(--tc-brand-primary);
  background: var(--tc-brand-soft);
}

.tc-locale-opt {
  font-weight: 600;
  color: var(--tc-text-muted);
  transition: color 0.15s ease;
}

.tc-locale-opt.active {
  color: var(--tc-brand-primary);
}

.tc-locale-sep {
  opacity: 0.4;
}
</style>
