<script setup lang="ts">
import type { PointRuleItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'

defineProps<{
  rules: PointRuleItem[]
  actingRuleId: string | null
}>()

const emit = defineEmits<{
  (e: 'edit', rule: PointRuleItem): void
  (e: 'toggle-active', rule: PointRuleItem): void
  (e: 'delete', rule: PointRuleItem): void
}>()

const { t } = useI18n()
</script>

<template>
  <div class="rank-card">
    <h2 class="rank-heading">{{ t('aligned.pointRulesCard') }}</h2>
    <div v-if="rules.length" class="rules-list">
      <div v-for="r in rules" :key="r.id" class="rule-row" :class="{ inactive: r.is_active === false }">
        <div class="rule-info">
          <span class="rule-name">{{ r.name }}</span>
          <span class="delta-num tc-num" :class="r.default_delta >= 0 ? 'pos' : 'neg'">
            {{ r.default_delta > 0 ? `+${r.default_delta}` : r.default_delta }}
          </span>
          <el-tag v-if="r.is_active === false" size="small" type="info">{{ t('aligned.ruleInactive') }}</el-tag>
        </div>
        <div class="rule-actions">
          <el-button link size="small" :disabled="Boolean(actingRuleId)" @click="emit('edit', r)">
            {{ t('aligned.editRule') }}
          </el-button>
          <el-button link size="small" type="warning" :disabled="Boolean(actingRuleId)" @click="emit('toggle-active', r)">
            {{ r.is_active === false ? t('aligned.activateRule') : t('aligned.deactivateRule') }}
          </el-button>
          <el-button link size="small" type="danger" :disabled="Boolean(actingRuleId)" @click="emit('delete', r)">
            {{ t('common.delete') }}
          </el-button>
        </div>
      </div>
    </div>
    <el-empty v-else :description="t('ux.noPointRulesYet')" :image-size="44" />
  </div>
</template>

<style scoped>
.rank-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px 20px;
}
.rank-heading {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
}
.rules-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.rule-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tc-border-default);
}
.rule-row:last-child {
  border-bottom: none;
}
.rule-row.inactive {
  opacity: 0.6;
}
.rule-info {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.rule-name {
  font-weight: 500;
}
.rule-actions {
  display: flex;
  gap: 6px;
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
</style>
