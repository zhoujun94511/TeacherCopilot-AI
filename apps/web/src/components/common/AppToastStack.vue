<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'
import { CircleCheck, CircleClose, Close, InfoFilled, Warning } from '@element-plus/icons-vue'
import { useFeedbackStore, type FeedbackToast } from '@/stores/feedback'
import { useI18n } from '@/i18n'

const feedback = useFeedbackStore()
const { t } = useI18n()
const timers = new Map<number, number>()

function dismiss(id: number) {
  const timer = timers.get(id)
  if (timer) {
    window.clearTimeout(timer)
    timers.delete(id)
  }
  feedback.remove(id)
}

function handleAction(toast: FeedbackToast) {
  toast.onAction?.()
  dismiss(toast.id)
}

watch(
  () => feedback.toasts.map((t) => ({ id: t.id, timeout: t.timeout })),
  (entries) => {
    const activeIds = new Set(entries.map((e) => e.id))
    timers.forEach((timer, id) => {
      if (!activeIds.has(id)) {
        window.clearTimeout(timer)
        timers.delete(id)
      }
    })
    entries.forEach((e) => {
      if (timers.has(e.id) || e.timeout <= 0) return
      const timer = window.setTimeout(() => dismiss(e.id), e.timeout)
      timers.set(e.id, timer)
    })
  },
  { deep: true, immediate: true }
)

onBeforeUnmount(() => {
  timers.forEach((timer) => window.clearTimeout(timer))
  timers.clear()
})
</script>

<template>
  <div class="toast-stack" aria-live="polite" aria-relevant="additions text">
    <TransitionGroup name="toast-slide">
      <article
        v-for="toast in feedback.toasts"
        :key="toast.id"
        class="toast-item"
        :class="`type-${toast.type}`"
        :role="toast.type === 'danger' ? 'alert' : 'status'"
      >
        <div class="toast-left">
          <span class="toast-icon-badge" aria-hidden="true">
            <el-icon v-if="toast.type === 'success'" :size="18"><CircleCheck /></el-icon>
            <el-icon v-else-if="toast.type === 'warning'" :size="18"><Warning /></el-icon>
            <el-icon v-else-if="toast.type === 'danger'" :size="18"><CircleClose /></el-icon>
            <el-icon v-else :size="18"><InfoFilled /></el-icon>
          </span>

          <div class="toast-body">
            <div v-if="toast.title" class="toast-title">{{ toast.title }}</div>
            <div :class="toast.title ? 'toast-message' : 'toast-title'">{{ toast.message }}</div>
          </div>
        </div>

        <div class="toast-right">
          <button
            v-if="toast.actionLabel && toast.onAction"
            type="button"
            class="toast-action"
            @click="handleAction(toast)"
          >
            {{ toast.actionLabel }}
          </button>
          <button
            type="button"
            class="toast-close"
            :aria-label="t('pages.app_toast_stack_close')"
            @click="dismiss(toast.id)"
          >
            <el-icon :size="16"><Close /></el-icon>
          </button>
        </div>
      </article>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-stack {
  position: fixed;
  top: 72px;
  right: 20px;
  z-index: 2000;
  width: min(440px, calc(100vw - 32px));
  display: flex;
  flex-direction: column;
  gap: 10px;
  pointer-events: none;
}

.toast-item {
  pointer-events: auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.1), 0 2px 6px rgba(15, 23, 42, 0.06);
}

.toast-item.type-success {
  border-color: rgba(20, 108, 46, 0.3);
}
.toast-item.type-info {
  border-color: rgba(0, 90, 141, 0.3);
}
.toast-item.type-warning {
  border-color: rgba(138, 83, 0, 0.4);
}
.toast-item.type-danger {
  border-color: rgba(186, 26, 26, 0.4);
}

.toast-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.toast-icon-badge {
  width: 32px;
  height: 32px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.type-success .toast-icon-badge {
  background: #d3f3d8;
  color: #063614;
}
.type-info .toast-icon-badge {
  background: #d6ecff;
  color: #00243c;
}
.type-warning .toast-icon-badge {
  background: #ffedc2;
  color: #382000;
}
.type-danger .toast-icon-badge {
  background: #ffdad6;
  color: #410002;
}

.toast-body {
  min-width: 0;
  flex: 1;
}

.toast-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
  line-height: 1.4;
  word-break: break-word;
}

.toast-message {
  font-size: 12px;
  color: var(--tc-text-secondary);
  line-height: 1.45;
  margin-top: 2px;
  word-break: break-word;
}

.toast-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.toast-action {
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: #dde1ff;
  color: #001453;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: opacity 100ms ease;
}
.toast-action:hover {
  opacity: 0.88;
}
.type-info .toast-action {
  background: transparent;
  border-color: var(--tc-border-default);
  color: var(--tc-brand-primary);
}
.type-danger .toast-action {
  background: #ffdad6;
  color: #410002;
}
.type-warning .toast-action {
  background: #ffedc2;
  color: #382000;
}

.toast-close {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--tc-text-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}
.toast-close:hover {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
}

:global(html.dark) .toast-item {
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
}
:global(html.dark) .toast-item.type-success {
  border-color: rgba(134, 223, 155, 0.35);
}
:global(html.dark) .toast-item.type-info {
  border-color: rgba(145, 206, 255, 0.35);
}
:global(html.dark) .toast-item.type-warning {
  border-color: rgba(255, 201, 120, 0.4);
}
:global(html.dark) .toast-item.type-danger {
  border-color: rgba(255, 180, 171, 0.4);
}
:global(html.dark) .type-success .toast-icon-badge {
  background: #0f5223;
  color: #d3f3d8;
}
:global(html.dark) .type-info .toast-icon-badge {
  background: #004b76;
  color: #d6ecff;
}
:global(html.dark) .type-warning .toast-icon-badge {
  background: #6b4000;
  color: #ffedc2;
}
:global(html.dark) .type-danger .toast-icon-badge {
  background: #93000a;
  color: #ffdad6;
}
:global(html.dark) .toast-action {
  background: #1e40af;
  color: #dde1ff;
}
:global(html.dark) .type-danger .toast-action {
  background: #93000a;
  color: #ffdad6;
}
:global(html.dark) .type-warning .toast-action {
  background: #6b4000;
  color: #ffedc2;
}

.toast-slide-enter-active {
  transition: all 220ms cubic-bezier(0.2, 0, 0, 1);
}
.toast-slide-leave-active {
  transition: all 150ms cubic-bezier(0.3, 0, 1, 1);
}
.toast-slide-enter-from,
.toast-slide-leave-to {
  opacity: 0;
  transform: translateX(24px);
}
@media print {
  .toast-stack {
    display: none !important;
  }
}
</style>
