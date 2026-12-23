import { createRouter, createWebHistory } from 'vue-router'
import { getActivePinia } from 'pinia'
import MainLayout from '@/layouts/MainLayout.vue'
import { ensureFreshSessionStatus, tokenStorage } from '@/api/client/http'
import { useFeedbackStore } from '@/stores/feedback'
import { t } from '@/i18n'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/auth/LoginView.vue')
    },
    {
      path: '/share/report/:token',
      name: 'PublicReportCard',
      component: () => import('@/views/public/PublicReportCardView.vue')
    },
    {
      path: '/',
      component: MainLayout,
      redirect: '/dashboard',
      children: [
        {
          path: 'dashboard',
          name: 'Dashboard',
          component: () => import('@/views/dashboard/DashboardView.vue')
        },
        {
          path: 'classes',
          name: 'Classes',
          component: () => import('@/views/classes/ClassesStudentsView.vue')
        },
        {
          path: 'schedule-seats',
          name: 'ScheduleSeats',
          component: () => import('@/views/classes/ScheduleSeatsView.vue')
        },
        {
          path: 'attendance',
          name: 'Attendance',
          component: () => import('@/views/attendance/AttendanceLeaveView.vue')
        },
        {
          path: 'points',
          name: 'Points',
          component: () => import('@/views/points/PointsView.vue')
        },
        {
          path: 'evaluation',
          name: 'Evaluation',
          component: () => import('@/views/evaluation/EvaluationView.vue')
        },
        {
          path: 'grades',
          name: 'Grades',
          component: () => import('@/views/grades/GradesView.vue')
        },
        {
          path: 'teaching',
          name: 'Teaching',
          component: () => import('@/views/teaching/TeachingExtendedView.vue')
        },
        {
          path: 'ai-assistant',
          name: 'AiAssistant',
          component: () => import('@/views/ai-assistant/AiAssistantView.vue')
        },
        {
          path: 'sync-conflicts',
          name: 'SyncConflicts',
          component: () => import('@/views/sync/SyncConflictsView.vue')
        },
        {
          path: 'settings',
          name: 'Settings',
          component: () => import('@/views/settings/SettingsView.vue')
        }
      ]
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'NotFound',
      redirect: '/dashboard'
    }
  ]
})

router.beforeEach(async (to) => {
  if (to.path.startsWith('/share/')) {
    return true
  }
  if (to.path === '/login') {
    const hasValidToken = Boolean(tokenStorage.getAccess()) && !tokenStorage.isAccessExpired(15)
    return hasValidToken ? '/dashboard' : true
  }
  const status = await ensureFreshSessionStatus()
  if (status === 'auth_failed') {
    return '/login'
  }
  if (status === 'transient') {
    if (!tokenStorage.getRefresh()) {
      return '/login'
    }
    if (getActivePinia()) {
      useFeedbackStore().warning(t('pages.network_temporarily_unavailable'))
    }
    return true
  }
  return true
})

const CHUNK_RELOAD_KEY = 'tc_chunk_reload_at'

function isDynamicChunkLoadError(error: unknown): boolean {
  const msg = String((error as { message?: unknown })?.message ?? error ?? '')
  return (
    msg.includes('Failed to fetch dynamically imported module') ||
    msg.includes('Importing a module script failed') ||
    msg.includes('Expected a JavaScript-or-Wasm module script') ||
    msg.includes('error loading dynamically imported module') ||
    msg.includes('ChunkLoadError')
  )
}

export function reloadOnceOnStaleChunk(targetPath?: string): boolean {
  if (typeof window === 'undefined') return false
  try {
    const lastReload = Number(window.sessionStorage.getItem(CHUNK_RELOAD_KEY) || '0')
    if (Date.now() - lastReload < 15_000) return false
    window.sessionStorage.setItem(CHUNK_RELOAD_KEY, String(Date.now()))
  } catch {
    // ignore storage restriction
  }
  if (targetPath) {
    window.location.assign(targetPath)
  } else {
    window.location.reload()
  }
  return true
}

router.onError((error, to) => {
  if (isDynamicChunkLoadError(error)) {
    reloadOnceOnStaleChunk(to?.fullPath)
  }
})

export default router
