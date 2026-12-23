<script setup lang="ts">
import { onBeforeUnmount } from 'vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

withDefaults(
  defineProps<{
    total: number
    currentPage: number
    pageSize: number
    pageSizes?: number[]
  }>(),
  {
    pageSizes: () => [10, 20, 50]
  }
)

const emit = defineEmits<{
  (e: 'update:currentPage', page: number): void
  (e: 'update:pageSize', size: number): void
  (e: 'change'): void
}>()

let changeQueued = false
let unmounted = false

function scheduleEmitChange() {
  if (changeQueued) return
  changeQueued = true
  queueMicrotask(() => {
    changeQueued = false
    if (!unmounted) {
      emit('change')
    }
  })
}

function handleCurrentPageUpdate(p: number) {
  emit('update:currentPage', p)
  scheduleEmitChange()
}

function handlePageSizeUpdate(s: number) {
  emit('update:pageSize', s)
  emit('update:currentPage', 1)
  scheduleEmitChange()
}

onBeforeUnmount(() => {
  unmounted = true
})
</script>

<template>
  <div v-if="total > 0" class="tc-pagination-bar">
    <span class="tc-page-total tc-num">{{ t('pages.table_pagination_items', { p0: total }) }}</span>
    <el-pagination
      background
      layout="sizes, prev, pager, next"
      :total="total"
      :current-page="currentPage"
      :page-size="pageSize"
      :page-sizes="pageSizes"
      @update:current-page="handleCurrentPageUpdate"
      @update:page-size="handlePageSizeUpdate"
    />
  </div>
</template>

<style scoped>
.tc-pagination-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 16px;
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-md);
}
.tc-page-total {
  font-size: 13px;
  color: var(--tc-text-secondary);
}
</style>
