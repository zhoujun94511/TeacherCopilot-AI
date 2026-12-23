<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { httpClient, tokenStorage, type ApiEnvelope } from '@/api/client/http'
import {
  Calendar,
  ChatDotRound,
  Checked,
  Cpu,
  DataBoard,
  Grid,
  Medal,
  Menu,
  Monitor,
  Moon,
  Setting,
  Sunny,
  TrendCharts,
  UserFilled
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import { useThemeStore } from '@/stores/theme'
import { useViewport } from '@/composables/useViewport'
import AppSidebar, { type SidebarNavGroup } from '@/components/layout/AppSidebar.vue'
import SyncStatusBadge from '@/components/common/SyncStatusBadge.vue'
import NotificationBell from '@/components/common/NotificationBell.vue'
import LocaleSwitch from '@/components/common/LocaleSwitch.vue'
import GlobalAiDrawer from '@/components/business/ai/GlobalAiDrawer.vue'
import { useI18n } from '@/i18n'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const classroom = useClassroomStore()
const theme = useThemeStore()
const { isMobile, isTablet } = useViewport()
const { t } = useI18n()

const mobileMenuOpen = ref(false)
const sidebarCollapsed = ref(isTablet.value)
const aiDrawerOpen = ref(false)
const syncState = ref<'synced' | 'conflict' | 'offline'>(
  typeof navigator !== 'undefined' && navigator.onLine === false ? 'offline' : 'synced'
)
const openConflicts = ref(0)
let syncPollTimer: ReturnType<typeof setInterval> | null = null

const SYNC_STATUS_COOLDOWN_MS = 5_000
let syncStatusSeq = 0
let syncStatusInFlight: Promise<void> | null = null
let lastSyncStatusAt = 0

async function refreshSyncStatus(force = false) {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    syncState.value = 'offline'
    return
  }
  if (!auth.isAuthenticated || !tokenStorage.getAccess()) return
  if (!force && syncStatusInFlight) {
    return syncStatusInFlight
  }
  if (!force && lastSyncStatusAt > 0 && Date.now() - lastSyncStatusAt < SYNC_STATUS_COOLDOWN_MS) {
    return
  }
  const seq = ++syncStatusSeq
  let req: Promise<void> | null = null
  req = (async () => {
    try {
      const r = await httpClient.get<ApiEnvelope<{ open_conflicts: number }>>('/sync/status')
      if (seq !== syncStatusSeq) return
      const cnt = r.data.data.open_conflicts || 0
      openConflicts.value = cnt
      syncState.value = cnt > 0 ? 'conflict' : 'synced'
      lastSyncStatusAt = Date.now()
    } catch {
      // Keep existing badge state on transient errors
    } finally {
      if (syncStatusInFlight === req) {
        syncStatusInFlight = null
      }
    }
  })()
  syncStatusInFlight = req
  return req
}

function handleVisibilityChange() {
  if (typeof document !== 'undefined' && !document.hidden) {
    void refreshSyncStatus(false)
  }
}

function handleOnline() {
  void refreshSyncStatus(false)
}

function handleOffline() {
  syncState.value = 'offline'
}

function handleSyncUpdated() {
  void refreshSyncStatus(true)
}

onMounted(() => {
  if (auth.isAuthenticated && !auth.user) {
    void auth.fetchMe()
  }
  if (auth.isAuthenticated && classroom.classes.length === 0) {
    void classroom.fetchClasses()
  }
  void refreshSyncStatus(true)
  window.addEventListener('online', handleOnline)
  window.addEventListener('offline', handleOffline)
  window.addEventListener('tc-sync-updated', handleSyncUpdated)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  syncPollTimer = setInterval(() => {
    if (typeof document !== 'undefined' && document.hidden) return
    void refreshSyncStatus(false)
  }, 45_000)
})

onBeforeUnmount(() => {
  window.removeEventListener('online', handleOnline)
  window.removeEventListener('offline', handleOffline)
  window.removeEventListener('tc-sync-updated', handleSyncUpdated)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  if (syncPollTimer) clearInterval(syncPollTimer)
})

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    syncStatusSeq += 1
    syncStatusInFlight = null
    lastSyncStatusAt = 0
    if (wsId) {
      void classroom.fetchClasses()
      void refreshSyncStatus(true)
    }
  }
)

watch(isTablet, (tablet) => {
  sidebarCollapsed.value = tablet
})

const navGroups = computed<SidebarNavGroup[]>(() => [
  {
    title: t('nav.groupDaily'),
    items: [
      { path: '/dashboard', label: t('nav.dashboard'), icon: DataBoard },
      { path: '/classes', label: t('nav.classes'), icon: UserFilled },
      { path: '/schedule-seats', label: t('nav.scheduleSeats'), icon: Grid },
      { path: '/attendance', label: t('nav.attendance'), icon: Checked }
    ]
  },
  {
    title: t('nav.groupTeaching'),
    items: [
      { path: '/points', label: t('nav.points'), icon: Medal },
      { path: '/evaluation', label: t('nav.evaluation'), icon: Calendar },
      { path: '/grades', label: t('nav.grades'), icon: TrendCharts },
      { path: '/teaching', label: t('nav.teaching'), icon: ChatDotRound }
    ]
  },
  {
    title: t('nav.groupSystem'),
    items: [
      { path: '/ai-assistant', label: t('nav.aiAssistant'), icon: Cpu },
      { path: '/sync-conflicts', label: t('pages.main_sync_audit'), icon: Checked },
      { path: '/settings', label: t('nav.settings'), icon: Setting }
    ]
  }
])

const currentNavLabel = computed(() => {
  for (const g of navGroups.value) {
    const found = g.items.find((i) => route.path.startsWith(i.path))
    if (found) return found.label
  }
  return t('brand.subtitle')
})

async function handleLogout() {
  try {
    await auth.logout()
  } finally {
    await router.push('/login')
  }
}
</script>

<template>
  <div class="shell">
    <AppSidebar
      :groups="navGroups"
      :collapsed="sidebarCollapsed"
      :mobile-open="mobileMenuOpen"
      :is-mobile="isMobile"
      @toggle-collapse="sidebarCollapsed = !sidebarCollapsed"
      @close-mobile="mobileMenuOpen = false"
    />

    <div class="workspace-area">
      <header class="topbar">
        <div class="topbar-left">
          <button
            v-if="isMobile"
            type="button"
            class="mobile-toggle"
            :aria-label="mobileMenuOpen ? t('ux.closeMenu') : t('ux.openMenu')"
            :aria-expanded="mobileMenuOpen"
            @click="mobileMenuOpen = !mobileMenuOpen"
          >
            <el-icon><Menu /></el-icon>
          </button>
          <span class="ws-title">{{ currentNavLabel }}</span>
          <el-select
            v-if="!isMobile && classroom.classes.length > 0"
            v-model="classroom.activeClassId"
            size="small"
            :placeholder="t('nav.classes')"
            class="class-select"
          >
            <el-option v-for="c in classroom.classes" :key="c.id" :value="c.id" :label="c.name" />
          </el-select>
        </div>

        <div class="topbar-right">
          <button type="button" class="stitch-ask-ai" @click="aiDrawerOpen = true">
            <el-icon :size="15"><Cpu /></el-icon>
            <span>{{ isMobile ? 'AI' : t('pages.main_ask_ai') }}</span>
          </button>
          <SyncStatusBadge v-if="!isMobile" :state="syncState" :count="openConflicts" @action="router.push('/sync-conflicts')" />
          <NotificationBell />
          <LocaleSwitch />
          <div v-if="!isMobile" class="stitch-theme-group" role="group" :aria-label="t('pages.main_appearance')">
            <button
              type="button"
              class="stitch-theme-btn"
              :class="{ active: theme.mode === 'system' }"
              :title="t('pages.main_system')"
              :aria-label="t('pages.main_system')"
              @click="theme.setMode('system')"
            >
              <el-icon :size="14"><Monitor /></el-icon>
            </button>
            <button
              type="button"
              class="stitch-theme-btn"
              :class="{ active: theme.mode === 'light' }"
              :title="t('pages.main_light')"
              :aria-label="t('pages.main_light')"
              @click="theme.setMode('light')"
            >
              <el-icon :size="14"><Sunny /></el-icon>
            </button>
            <button
              type="button"
              class="stitch-theme-btn"
              :class="{ active: theme.mode === 'dark' }"
              :title="t('pages.main_dark')"
              :aria-label="t('pages.main_dark')"
              @click="theme.setMode('dark')"
            >
              <el-icon :size="14"><Moon /></el-icon>
            </button>
          </div>
          <el-button size="small" type="danger" plain @click="handleLogout">
            {{ isMobile ? t('topbar.logoutShort') : t('topbar.logout') }}
          </el-button>
        </div>
      </header>

      <div v-if="isMobile && (syncState === 'offline' || syncState === 'conflict')" class="mobile-sync-banner" :class="syncState">
        <button
          v-if="syncState === 'conflict'"
          type="button"
          class="mobile-sync-btn"
          @click="router.push('/sync-conflicts')"
        >
          ⚠ {{ t('ux.mobileConflictBanner', { count: openConflicts }) }}
        </button>
        <span v-else class="mobile-sync-text">⚠ {{ t('ux.mobileOfflineBanner') }}</span>
      </div>

      <div v-if="isMobile && classroom.classes.length > 0" class="mobile-class-bar">
        <span class="mobile-class-label">{{ t('nav.classes') }}</span>
        <el-select
          v-model="classroom.activeClassId"
          size="small"
          :placeholder="t('nav.classes')"
          class="mobile-class-select"
        >
          <el-option v-for="c in classroom.classes" :key="c.id" :value="c.id" :label="c.name" />
        </el-select>
      </div>

      <main class="content">
        <div class="content-fluid">
          <router-view />
        </div>
      </main>
    </div>

    <GlobalAiDrawer v-model="aiDrawerOpen" />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
  min-height: 100dvh;
  width: 100%;
  max-width: 100vw;
  overflow-x: clip;
  background: var(--tc-surface-bg);
  padding-bottom: env(safe-area-inset-bottom, 0px);
}
.workspace-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  width: 100%;
}
.topbar {
  height: 56px;
  background: var(--tc-surface-card);
  border-bottom: 1px solid var(--tc-border-default);
  padding: 0 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  position: sticky;
  top: 0;
  z-index: 20;
}
.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.stitch-ask-ai {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 12px;
  border: none;
  border-radius: 999px;
  background: var(--tc-brand-primary-container, #dde1ff);
  color: var(--tc-brand-on-primary-container, #001453);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.12s ease;
}
.stitch-ask-ai:hover {
  opacity: 0.88;
}
html.dark .stitch-ask-ai {
  background: var(--tc-brand-soft);
  color: var(--tc-brand-primary);
}
.stitch-theme-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 999px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
}
.stitch-theme-btn {
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 999px;
  background: transparent;
  color: var(--tc-text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.stitch-theme-btn.active {
  background: var(--tc-surface-subtle);
  color: var(--tc-brand-primary);
}
.ws-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--tc-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.class-select {
  width: 164px;
}
.mobile-toggle {
  width: 34px;
  height: 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--tc-radius-sm);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
  cursor: pointer;
}
.content {
  padding: 20px 24px;
  flex: 1;
  width: 100%;
}
.content-fluid {
  width: 100%;
}
@media (max-width: 767px) {
  .topbar {
    padding: 0 10px;
    gap: 6px;
  }
  .topbar-left {
    gap: 6px;
    flex: 1;
    min-width: 0;
  }
  .topbar-right {
    gap: 6px;
    flex-shrink: 0;
  }
  .stitch-ask-ai {
    padding: 0 9px;
  }
  .mobile-sync-banner {
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 600;
    border-bottom: 1px solid var(--tc-border-default);
  }
  .mobile-sync-banner.offline {
    background: #fef3c7;
    color: #92400e;
  }
  .mobile-sync-banner.conflict {
    background: #fee2e2;
    color: #991b1b;
  }
  .mobile-sync-btn {
    width: 100%;
    text-align: left;
    border: none;
    background: transparent;
    color: inherit;
    font: inherit;
    padding: 0;
    cursor: pointer;
  }
  .mobile-class-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 8px 12px;
    background: var(--tc-surface-card);
    border-bottom: 1px solid var(--tc-border-default);
  }
  .mobile-class-label {
    font-size: 12px;
    color: var(--tc-text-muted);
    white-space: nowrap;
  }
  .mobile-class-select {
    flex: 1;
    max-width: 240px;
  }
  .content {
    padding: 14px 12px;
  }
}
@media print {
  .topbar,
  .mobile-class-bar,
  .global-ai-fab,
  .no-print {
    display: none !important;
  }
  .shell,
  .layout-shell {
    display: block !important;
    min-height: auto !important;
    max-width: none !important;
    overflow: visible !important;
    background: #ffffff !important;
    color: #111827 !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .workspace-area,
  .main-area {
    display: block !important;
    width: 100% !important;
    background: #ffffff !important;
    color: #111827 !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .content,
  .content-fluid {
    margin: 0 !important;
    padding: 0 !important;
    width: 100% !important;
    background: #ffffff !important;
    color: #111827 !important;
  }
}
</style>
