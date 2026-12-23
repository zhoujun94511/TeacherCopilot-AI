<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Bell, Calendar, Cpu, Document, Refresh, Warning } from '@element-plus/icons-vue'
import { httpClient, tokenStorage, type ApiEnvelope } from '@/api/client/http'
import { useAuthStore } from '@/stores/auth'
import { useI18n } from '@/i18n'

const router = useRouter()
const auth = useAuthStore()
const { t } = useI18n()

interface NotificationItem {
  id: string
  category: string
  title: string
  body: string
  is_read: boolean
  created_at: string
}

type CategoryTab = 'all' | 'ai' | 'leave' | 'homework' | 'sync'

const items = ref<NotificationItem[]>([])
const serverUnreadCount = ref<number | null>(null)
const activeTab = ref<CategoryTab>('all')
const popoverVisible = ref(false)
const markingAll = ref(false)

function classifyCategory(cat: string): Exclude<CategoryTab, 'all'> | 'general' {
  const c = (cat || '').toLowerCase()
  if (c.includes('ai') || c.includes('grad')) return 'ai'
  if (c.includes('home') || c.includes('parent') || c.includes('comm') || c.includes('teach')) return 'homework'
  if (c.includes('leave') || c.includes('attend')) return 'leave'
  if (c.includes('sync') || c.includes('conflict')) return 'sync'
  return 'general'
}

const unreadCount = computed(() => {
  if (typeof serverUnreadCount.value === 'number' && Number.isFinite(serverUnreadCount.value)) {
    return Math.max(0, serverUnreadCount.value)
  }
  return items.value.filter((i) => !i.is_read).length
})

const filteredItems = computed(() => {
  if (activeTab.value === 'all') return items.value
  return items.value.filter((i) => classifyCategory(i.category) === activeTab.value)
})

function actionFor(item: NotificationItem): { label: string; to: string; primary?: boolean } | null {
  const kind = classifyCategory(item.category)
  if (kind === 'ai') return { label: t('pages.notification_bel_review'), to: '/ai-assistant?tab=grading', primary: true }
  if (kind === 'homework') return { label: t('pages.notification_bel_view'), to: '/teaching' }
  if (kind === 'leave') return { label: t('pages.notification_bel_approve'), to: '/attendance?tab=leave' }
  if (kind === 'sync') return { label: t('pages.notification_bel_resolve'), to: '/sync-conflicts' }
  return null
}

const NOTIF_COOLDOWN_MS = 10_000
let loadSeq = 0
let inFlight: Promise<void> | null = null
let lastLoadedAt = 0

async function loadNotifications(force = false) {
  if (!auth.isAuthenticated || !tokenStorage.getAccess()) {
    loadSeq += 1
    inFlight = null
    lastLoadedAt = 0
    items.value = []
    serverUnreadCount.value = null
    return
  }
  if (!force && inFlight) {
    return inFlight
  }
  if (!force && lastLoadedAt > 0 && Date.now() - lastLoadedAt < NOTIF_COOLDOWN_MS) {
    return
  }
  const seq = ++loadSeq
  let req: Promise<void> | null = null
  req = (async () => {
    try {
      const r = await httpClient.get<ApiEnvelope<{ items: NotificationItem[]; unread_count?: number }>>('/notifications')
      if (seq !== loadSeq) return
      items.value = r.data.data.items
      const rawUnread = r.data?.data?.unread_count
      serverUnreadCount.value =
        typeof rawUnread === 'number' && Number.isFinite(rawUnread) ? Math.max(0, rawUnread) : null
      lastLoadedAt = Date.now()
    } catch {
      // Preserve existing notification list on transient network errors
    } finally {
      if (inFlight === req) {
        inFlight = null
      }
    }
  })()
  inFlight = req
  return req
}

async function markRead(id: string) {
  try {
    await httpClient.post(`/notifications/${id}/read`)
    const target = items.value.find((i) => i.id === id)
    const wasUnread = Boolean(target && !target.is_read)
    if (target) target.is_read = true
    if (wasUnread && typeof serverUnreadCount.value === 'number') {
      serverUnreadCount.value = Math.max(0, serverUnreadCount.value - 1)
    }
  } catch {
    // ignore transient error
  }
}

async function markAllRead() {
  if (unreadCount.value <= 0 || markingAll.value) return
  markingAll.value = true
  try {
    await httpClient.post('/notifications/read-all')
    items.value.forEach((i) => {
      i.is_read = true
    })
    serverUnreadCount.value = 0
  } catch {
    // ignore transient error
  } finally {
    markingAll.value = false
  }
}

async function handleAction(item: NotificationItem) {
  const act = actionFor(item)
  if (!item.is_read) {
    void markRead(item.id)
  }
  popoverVisible.value = false
  if (act) {
    await router.push(act.to)
  }
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    loadSeq += 1
    inFlight = null
    lastLoadedAt = 0
    if (wsId) {
      serverUnreadCount.value = null
      void loadNotifications(true)
    } else {
      items.value = []
      serverUnreadCount.value = null
    }
  }
)

let refreshTimer: ReturnType<typeof setInterval> | null = null

function refreshWhenActive() {
  if (!auth.isAuthenticated) return
  if (typeof document !== 'undefined' && document.hidden) return
  void loadNotifications(false)
}

function handleVisibilityChange() {
  if (typeof document !== 'undefined' && !document.hidden) {
    refreshWhenActive()
  }
}

onMounted(() => {
  void loadNotifications(true)
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleVisibilityChange)
  }
  refreshTimer = setInterval(refreshWhenActive, 60_000)
})

onBeforeUnmount(() => {
  if (typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', handleVisibilityChange)
  }
  if (refreshTimer) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
})
</script>

<template>
  <el-popover
    v-model:visible="popoverVisible"
    placement="bottom-end"
    :width="420"
    trigger="click"
    popper-class="tc-notif-popper"
    @show="loadNotifications(true)"
  >
    <template #reference>
      <button
        type="button"
        class="bell-trigger"
        :aria-label="t('pages.notification_bel_notifications_unread', { p0: unreadCount })"
      >
        <el-icon :size="18"><Bell /></el-icon>
        <span v-if="unreadCount > 0" class="bell-badge tc-num">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
      </button>
    </template>

    <div class="notif-panel">
      <div class="notif-header">
        <div class="notif-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            class="notif-tab"
            :class="{ active: activeTab === 'all' }"
            :aria-selected="activeTab === 'all'"
            @click="activeTab = 'all'"
          >
            {{ t('pages.grading_studio_all') }}<span v-if="unreadCount > 0" class="tc-num"> ({{ unreadCount }})</span>
          </button>
          <button
            type="button"
            role="tab"
            class="notif-tab"
            :class="{ active: activeTab === 'ai' }"
            :aria-selected="activeTab === 'ai'"
            @click="activeTab = 'ai'"
          >
            {{ t('pages.notification_bel_ai_grading') }}
          </button>
          <button
            type="button"
            role="tab"
            class="notif-tab"
            :class="{ active: activeTab === 'leave' }"
            :aria-selected="activeTab === 'leave'"
            @click="activeTab = 'leave'"
          >
            {{ t('pages.notification_bel_leave') }}
          </button>
          <button
            type="button"
            role="tab"
            class="notif-tab"
            :class="{ active: activeTab === 'homework' }"
            :aria-selected="activeTab === 'homework'"
            @click="activeTab = 'homework'"
          >
            {{ t('pages.notification_bel_homework') }}
          </button>
          <button
            type="button"
            role="tab"
            class="notif-tab"
            :class="{ active: activeTab === 'sync' }"
            :aria-selected="activeTab === 'sync'"
            @click="activeTab = 'sync'"
          >
            {{ t('pages.notification_bel_sync') }}
          </button>
        </div>

        <button
          v-if="unreadCount > 0"
          type="button"
          class="mark-all-btn"
          :disabled="markingAll"
          @click="markAllRead"
        >
          {{ t('pages.notification_bel_mark_all_read') }}
        </button>
      </div>

      <el-empty v-if="filteredItems.length === 0" :description="t('pages.notification_bel_no_notifications')" :image-size="48" />

      <ul v-else class="notif-list">
        <li
          v-for="n in filteredItems"
          :key="n.id"
          class="notif-row"
          :class="{ unread: !n.is_read }"
        >
          <div class="notif-left">
            <span class="notif-icon" :class="`tone-${classifyCategory(n.category)}`" aria-hidden="true">
              <el-icon v-if="classifyCategory(n.category) === 'ai'" :size="16"><Cpu /></el-icon>
              <el-icon v-else-if="classifyCategory(n.category) === 'leave'" :size="16"><Calendar /></el-icon>
              <el-icon v-else-if="classifyCategory(n.category) === 'homework'" :size="16"><Document /></el-icon>
              <el-icon v-else-if="classifyCategory(n.category) === 'sync'" :size="16"><Warning /></el-icon>
              <el-icon v-else :size="16"><Refresh /></el-icon>
            </span>

            <div class="notif-content">
              <div class="notif-title-row">
                <span class="notif-title">{{ n.title }}</span>
                <span v-if="!n.is_read" class="unread-dot" aria-hidden="true" />
              </div>
              <p class="notif-body">
                {{ n.body }} · <span class="tc-num">{{ (n.created_at || '').replace('T', ' ').slice(0, 16) }}</span>
              </p>
            </div>
          </div>

          <button
            v-if="actionFor(n)"
            type="button"
            class="notif-action-btn"
            :class="{ primary: actionFor(n)?.primary }"
            @click="handleAction(n)"
          >
            {{ actionFor(n)?.label }}
          </button>
          <button
            v-else-if="!n.is_read"
            type="button"
            class="notif-action-btn"
            @click="markRead(n.id)"
          >
            {{ t('pages.notification_bel_read') }}
          </button>
        </li>
      </ul>
    </div>
  </el-popover>
</template>

<style scoped>
.bell-trigger {
  position: relative;
  width: 34px;
  height: 34px;
  border-radius: 9999px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background 100ms ease;
}
.bell-trigger:hover {
  background: var(--tc-surface-subtle);
}

.bell-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 9999px;
  background: #ba1a1a;
  color: #ffffff;
  font-size: 10px;
  font-weight: 600;
  font-family: var(--tc-font-mono);
  line-height: 16px;
  text-align: center;
}

.notif-panel {
  margin: -12px;
  border-radius: 12px;
  overflow: hidden;
  background: var(--tc-surface-card);
}

.notif-header {
  padding: 10px 14px;
  background: var(--tc-surface-subtle);
  border-bottom: 1px solid var(--tc-border-default);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.notif-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.notif-tab {
  padding: 3px 9px;
  border-radius: 9999px;
  border: none;
  background: transparent;
  color: var(--tc-text-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background 100ms ease, color 100ms ease;
}
.notif-tab:hover {
  color: var(--tc-text-primary);
}
.notif-tab.active {
  background: #dde1ff;
  color: #001453;
}

.mark-all-btn {
  border: none;
  background: transparent;
  color: var(--tc-brand-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  padding: 2px 4px;
}
.mark-all-btn:hover {
  text-decoration: underline;
}

.notif-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 360px;
  overflow-y: auto;
}

.notif-row {
  padding: 12px 14px;
  border-bottom: 1px solid var(--tc-border-default);
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.notif-row:last-child {
  border-bottom: none;
}
.notif-row.unread {
  background: rgba(221, 225, 255, 0.22);
}

.notif-left {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.notif-icon {
  width: 32px;
  height: 32px;
  border-radius: 9999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.notif-icon.tone-ai {
  background: #dde1ff;
  color: #001453;
}
.notif-icon.tone-leave {
  background: #ffedc2;
  color: #382000;
}
.notif-icon.tone-homework {
  background: #d3f3d8;
  color: #063614;
}
.notif-icon.tone-sync {
  background: #ffdad6;
  color: #410002;
}
.notif-icon.tone-general {
  background: #d6ecff;
  color: #00243c;
}

.notif-content {
  min-width: 0;
  flex: 1;
}

.notif-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.notif-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
  line-height: 1.4;
}

.unread-dot {
  width: 7px;
  height: 7px;
  border-radius: 9999px;
  background: var(--tc-brand-primary);
  flex-shrink: 0;
}

.notif-body {
  margin: 3px 0 0;
  font-size: 12px;
  color: var(--tc-text-secondary);
  line-height: 1.45;
  word-break: break-word;
}

.notif-action-btn {
  padding: 4px 10px;
  border-radius: 8px;
  border: 1px solid var(--tc-border-default);
  background: transparent;
  color: var(--tc-text-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
  white-space: nowrap;
}
.notif-action-btn:hover {
  background: var(--tc-surface-subtle);
}
.notif-action-btn.primary {
  border-color: transparent;
  background: #dde1ff;
  color: #001453;
}

:global(html.dark) .notif-tab.active,
:global(html.dark) .notif-action-btn.primary,
:global(html.dark) .notif-icon.tone-ai {
  background: #1e40af;
  color: #dde1ff;
}
:global(html.dark) .notif-icon.tone-leave {
  background: #6b4000;
  color: #ffedc2;
}
:global(html.dark) .notif-icon.tone-homework {
  background: rgba(21, 128, 61, 0.28);
  color: #86efac;
}
:global(html.dark) .notif-icon.tone-sync {
  background: #93000a;
  color: #ffdad6;
}
:global(html.dark) .notif-icon.tone-general {
  background: #004b76;
  color: #d6ecff;
}
:global(html.dark) .notif-row.unread {
  background: rgba(30, 64, 175, 0.16);
}
</style>
