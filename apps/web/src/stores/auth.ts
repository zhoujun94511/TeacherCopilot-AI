import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { authApi, type AuthTokenData, type UserProfile, type WorkspaceSummary } from '@/api/modules/auth'
import {
  resetUnauthorizedNotice,
  setTokenSyncHandler,
  setWorkspaceSyncHandler,
  TOKEN_STORAGE_KEYS,
  tokenStorage
} from '@/api/client/http'
import { clearAesSession } from '@/utils/aesTransport'
import { useClassroomStore } from '@/stores/classroom'

export type AuthUser = UserProfile

export function isPublicSharePath(path: string): boolean {
  return path.startsWith('/share/')
}

export function shouldRedirectToLoginOnUnauthorized(currentPath: string): boolean {
  return currentPath !== '/login' && !isPublicSharePath(currentPath)
}

function isPublicShareLocation(): boolean {
  return typeof window !== 'undefined' && isPublicSharePath(window.location.pathname)
}

let activeStorageListener: ((event: StorageEvent) => void) | null = null

export const useAuthStore = defineStore('auth', () => {
  const user = ref<AuthUser | null>(null)
  const workspaces = ref<WorkspaceSummary[]>([])
  const activeWorkspaceId = ref<string>(tokenStorage.getWorkspaceId() || '')
  const accessToken = ref<string>(tokenStorage.getAccess() || '')

  const isAuthenticated = computed(() => Boolean(accessToken.value))
  let meInFlight: Promise<void> | null = null
  let meGen = 0

  function clearLocalSession() {
    meGen += 1
    meInFlight = null
    user.value = null
    workspaces.value = []
    accessToken.value = ''
    activeWorkspaceId.value = ''
    tokenStorage.clear()
    clearAesSession(true)
    useClassroomStore().reset()
  }

  function applyTokenData(data: AuthTokenData) {
    meGen += 1
    meInFlight = null
    user.value = data.user
    workspaces.value = data.workspaces
    accessToken.value = data.access_token
    const prevWsId = activeWorkspaceId.value
    const preserved =
      activeWorkspaceId.value && data.workspaces.some((w) => w.id === activeWorkspaceId.value)
        ? activeWorkspaceId.value
        : data.workspaces[0]?.id || ''
    activeWorkspaceId.value = preserved
    tokenStorage.setSession(data.access_token, data.refresh_token, preserved)
    if (prevWsId && prevWsId !== preserved) {
      useClassroomStore().reset()
    }
    resetUnauthorizedNotice()
  }

  async function login(usernameOrEmail: string, password: string) {
    const data = await authApi.login(usernameOrEmail, password)
    applyTokenData(data)
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch {
      // Ignore network/401 errors during logout; always clear local session
    } finally {
      clearLocalSession()
    }
  }

  async function fetchMe() {
    if (!accessToken.value) return
    if (meInFlight) return meInFlight
    const gen = meGen
    let req: Promise<void> | null = null
    req = (async () => {
      try {
        const data = await authApi.me()
        if (gen !== meGen || !accessToken.value) return
        const nextUser: AuthUser =
          typeof data.is_platform_admin === 'boolean' && data.user.is_platform_admin === undefined
            ? { ...data.user, is_platform_admin: data.is_platform_admin }
            : data.user
        user.value = nextUser
        workspaces.value = data.workspaces
        const prevWsId = activeWorkspaceId.value
        const hasValidWs = data.workspaces.some((w) => w.id === prevWsId)
        if ((!prevWsId || !hasValidWs) && data.workspaces[0]?.id) {
          const nextWsId = data.workspaces[0].id
          activeWorkspaceId.value = nextWsId
          tokenStorage.setWorkspaceId(nextWsId)
          if (prevWsId !== nextWsId) {
            useClassroomStore().reset()
          }
        } else if (!hasValidWs && data.workspaces.length === 0 && prevWsId) {
          activeWorkspaceId.value = ''
          tokenStorage.setWorkspaceId('')
          useClassroomStore().reset()
        }
      } catch {
        // handled centrally by httpClient interceptor
      } finally {
        if (meInFlight === req) {
          meInFlight = null
        }
      }
    })()
    meInFlight = req
    return req
  }

  function selectWorkspace(wsId: string) {
    activeWorkspaceId.value = wsId
    tokenStorage.setWorkspaceId(wsId)
    useClassroomStore().reset()
  }

  function syncAccessTokenFromRefresh(nextAccessToken: string) {
    if (accessToken.value !== nextAccessToken) {
      accessToken.value = nextAccessToken
    }
  }

  function syncWorkspaceFromRefresh(wsId: string) {
    if (activeWorkspaceId.value !== wsId) {
      activeWorkspaceId.value = wsId
      useClassroomStore().reset()
    }
  }

  function handleStorageSyncEvent(
    event: Pick<StorageEvent, 'key' | 'newValue' | 'oldValue'>,
    onLoggedOut?: () => void
  ) {
    const onPublicShare = isPublicShareLocation()
    if (event.key === TOKEN_STORAGE_KEYS.access || event.key === null) {
      if (!event.newValue) {
        clearLocalSession()
        onLoggedOut?.()
        return
      }
      syncAccessTokenFromRefresh(event.newValue)
      resetUnauthorizedNotice()
      const storedWs = tokenStorage.getWorkspaceId() || ''
      if (storedWs && activeWorkspaceId.value !== storedWs) {
        activeWorkspaceId.value = storedWs
        useClassroomStore().reset()
      }
      if (!user.value && !onPublicShare) {
        void fetchMe()
      }
      return
    }

    if (event.key === TOKEN_STORAGE_KEYS.workspace) {
      const nextWsId = event.newValue || ''
      if (activeWorkspaceId.value !== nextWsId) {
        activeWorkspaceId.value = nextWsId
        const classroom = useClassroomStore()
        classroom.reset()
        if (nextWsId && isAuthenticated.value && !onPublicShare) {
          void fetchMe()
          void classroom.fetchClasses()
        }
      }
    }
  }

  function setupStorageSync(onLoggedOut?: () => void): () => void {
    if (typeof window === 'undefined') {
      return () => {}
    }
    if (activeStorageListener) {
      window.removeEventListener('storage', activeStorageListener)
      activeStorageListener = null
    }
    const listener = (event: StorageEvent) => {
      handleStorageSyncEvent(event, onLoggedOut)
    }
    activeStorageListener = listener
    window.addEventListener('storage', listener)
    return () => {
      window.removeEventListener('storage', listener)
      if (activeStorageListener === listener) {
        activeStorageListener = null
      }
    }
  }

  setTokenSyncHandler(syncAccessTokenFromRefresh)
  setWorkspaceSyncHandler(syncWorkspaceFromRefresh)

  return {
    user,
    workspaces,
    activeWorkspaceId,
    accessToken,
    isAuthenticated,
    applyTokenData,
    login,
    logout,
    fetchMe,
    clearLocalSession,
    selectWorkspace,
    syncAccessTokenFromRefresh,
    syncWorkspaceFromRefresh,
    handleStorageSyncEvent,
    setupStorageSync
  }
})
