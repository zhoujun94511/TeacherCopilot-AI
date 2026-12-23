<script setup lang="ts">
import { useI18n } from '@/i18n'

const { t } = useI18n()
</script>

<template>
  <div class="photo-guide" :aria-label="t('pages.photo_guide_bann_exam_photo_quality_guide')">
    <div class="guide-item good">
      <svg viewBox="0 0 64 46" class="guide-svg" aria-hidden="true">
        <rect x="6" y="4" width="52" height="38" rx="4" fill="#FFFFFF" stroke="#16A34A" stroke-width="2" />
        <line x1="14" y1="14" x2="46" y2="14" stroke="#1E293B" stroke-width="2.2" stroke-linecap="round" />
        <line x1="14" y1="22" x2="50" y2="22" stroke="#64748B" stroke-width="1.8" stroke-linecap="round" />
        <line x1="14" y1="30" x2="38" y2="30" stroke="#2558D9" stroke-width="2" stroke-linecap="round" />
        <circle cx="51" cy="34" r="7" fill="#16A34A" />
        <path d="M48 34l2 2 4-4.5" fill="none" stroke="#FFF" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <div>
        <div class="guide-title">{{ t('pages.photo_guide_bann_clear_flat') }}</div>
        <div class="guide-desc">{{ t('pages.photo_guide_bann_even_light_crisp_text') }}</div>
      </div>
    </div>

    <div class="guide-item warn">
      <svg viewBox="0 0 64 46" class="guide-svg" aria-hidden="true">
        <rect x="6" y="4" width="52" height="38" rx="4" fill="#FFFFFF" stroke="#D97706" stroke-width="2" />
        <path d="M26 4h32v38H14z" fill="#0F172A" opacity="0.22" />
        <line x1="14" y1="14" x2="46" y2="14" stroke="#334155" stroke-width="2" stroke-linecap="round" />
        <line x1="14" y1="22" x2="50" y2="22" stroke="#64748B" stroke-width="1.6" stroke-linecap="round" />
        <circle cx="51" cy="34" r="7" fill="#D97706" />
        <path d="M51 30.5v4M51 37v.6" stroke="#FFF" stroke-width="1.8" stroke-linecap="round" />
      </svg>
      <div>
        <div class="guide-title">{{ t('pages.photo_guide_bann_light_shadow') }}</div>
        <div class="guide-desc">{{ t('pages.photo_guide_bann_auto_shadow_removal') }}</div>
      </div>
    </div>

    <div class="guide-item bad">
      <svg viewBox="0 0 64 46" class="guide-svg" aria-hidden="true">
        <rect x="6" y="4" width="52" height="38" rx="4" fill="#F8FAFC" stroke="#DC2626" stroke-width="2" />
        <line x1="14" y1="15" x2="46" y2="15" stroke="#94A3B8" stroke-width="3.2" stroke-linecap="round" opacity="0.45" />
        <line x1="16" y1="23" x2="48" y2="23" stroke="#94A3B8" stroke-width="3.2" stroke-linecap="round" opacity="0.35" />
        <circle cx="51" cy="34" r="7" fill="#DC2626" />
        <path d="M48.5 31.5l5 5M53.5 31.5l-5 5" stroke="#FFF" stroke-width="1.8" stroke-linecap="round" />
      </svg>
      <div>
        <div class="guide-title">{{ t('pages.photo_guide_bann_blurry') }}</div>
        <div class="guide-desc">{{ t('pages.photo_guide_bann_retake_recommended') }}</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.photo-guide {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.guide-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-bg);
}
.guide-svg {
  width: 52px;
  height: 38px;
  flex-shrink: 0;
}
.guide-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.guide-desc {
  font-size: 11px;
  color: var(--tc-text-muted);
}
@media (max-width: 768px) {
  .photo-guide {
    grid-template-columns: 1fr;
  }
}
</style>
