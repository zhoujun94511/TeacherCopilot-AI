import axios, { type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'
import {
  AES_HEADER_ACCEPT,
  AES_HEADER_ENCRYPTED,
  AES_HEADER_KEY_ID,
  AES_VERSION,
  decryptPayload,
  encryptPayload,
  ensureAesSession,
  getAesSessionByKeyId,
  getCachedAesSession,
  isAesEnvelope,
  isPlainJsonPayload,
  refreshAesSessionForFailedKey,
  shouldEncryptRequest,
  shouldRequestEncryptedResponse,
  type AesSessionState
} from '@/utils/aesTransport'

export interface ApiEnvelope<T> {
  code: string
  message: string
  data: T
  request_id: string
}

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retried?: boolean
  _aesRetried?: boolean
  _plainData?: unknown
  _aesEncrypted?: boolean
  _aesSession?: AesSessionState | null
}

function getHeaderIgnoreCase(headers: unknown, targetKey: string): string | undefined {
  if (!headers || typeof headers !== 'object') return undefined
  const h = headers as { get?: (k: string) => unknown } & Record<string, unknown>
  if (typeof h.get === 'function') {
    const val = h.get(targetKey) ?? h.get(targetKey.toLowerCase())
    if (typeof val === 'string') return val
  }
  const lower = targetKey.toLowerCase()
  for (const [k, v] of Object.entries(h)) {
    if (k.toLowerCase() === lower && typeof v === 'string') {
      return v
    }
  }
  return undefined
}

function deleteHeaderIgnoreCase(headers: unknown, targetKey: string): void {
  if (!headers || typeof headers !== 'object') return
  const h = headers as { delete?: (k: string) => void } & Record<string, unknown>
  if (typeof h.delete === 'function') {
    h.delete(targetKey)
    h.delete(targetKey.toLowerCase())
  } else {
    const lower = targetKey.toLowerCase()
    for (const k of Object.keys(h)) {
      if (k.toLowerCase() === lower) {
        delete h[k]
      }
    }
  }
}

function resolveDecryptSession(headers: unknown, cfg?: RetryableConfig, fallback?: AesSessionState | null): AesSessionState | null {
  const respKeyId = getHeaderIgnoreCase(headers, AES_HEADER_KEY_ID)
  return getAesSessionByKeyId(respKeyId) ?? cfg?._aesSession ?? fallback ?? getCachedAesSession()
}

function restorePlainPayloadForRetry(cfg: RetryableConfig): void {
  if (cfg._plainData !== undefined) {
    cfg.data = cfg._plainData
  }
  cfg._aesEncrypted = false
  cfg._aesSession = null
  if (cfg.headers) {
    deleteHeaderIgnoreCase(cfg.headers, AES_HEADER_ENCRYPTED)
    deleteHeaderIgnoreCase(cfg.headers, AES_HEADER_KEY_ID)
    deleteHeaderIgnoreCase(cfg.headers, AES_HEADER_ACCEPT)
  }
}

export const TOKEN_STORAGE_KEYS = {
  access: 'tc_access_token',
  refresh: 'tc_refresh_token',
  workspace: 'tc_workspace_id'
} as const

const TOKEN_KEY = TOKEN_STORAGE_KEYS.access
const REFRESH_KEY = TOKEN_STORAGE_KEYS.refresh
const WORKSPACE_KEY = TOKEN_STORAGE_KEYS.workspace
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

function decodeJwtExp(token: string): number | null {
  try {
    const parts = token.split('.')
    if (parts.length !== 3) return null
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=')
    const payload = JSON.parse(atob(padded)) as { exp?: number }
    return typeof payload.exp === 'number' ? payload.exp : null
  } catch {
    return null
  }
}

export const tokenStorage = {
  getAccess: () => localStorage.getItem(TOKEN_KEY),
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  getWorkspaceId: () => localStorage.getItem(WORKSPACE_KEY),
  isAccessExpired(skewSeconds = 15): boolean {
    const token = localStorage.getItem(TOKEN_KEY)
    if (!token) return true
    const exp = decodeJwtExp(token)
    if (exp === null) return false
    return Date.now() / 1000 >= exp - skewSeconds
  },
  setSession(access: string, refresh: string, workspaceId?: string) {
    localStorage.setItem(TOKEN_KEY, access)
    localStorage.setItem(REFRESH_KEY, refresh)
    if (workspaceId !== undefined) {
      if (workspaceId) localStorage.setItem(WORKSPACE_KEY, workspaceId)
      else localStorage.removeItem(WORKSPACE_KEY)
    }
  },
  setWorkspaceId(workspaceId: string) {
    if (workspaceId) localStorage.setItem(WORKSPACE_KEY, workspaceId)
    else localStorage.removeItem(WORKSPACE_KEY)
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
    localStorage.removeItem(WORKSPACE_KEY)
  }
}

type RefreshFailureKind = 'auth_failed' | 'transient'

interface RefreshResult {
  accessToken: string | null
  failureKind?: RefreshFailureKind
}

function classifyRefreshError(err: unknown): RefreshFailureKind {
  const errObj = err as {
    response?: { status?: number }
    isAxiosError?: boolean
    code?: string
    request?: unknown
    message?: string
  }
  const status = errObj?.response?.status
  if (typeof status === 'number') {
    return status === 401 || status === 403 ? 'auth_failed' : 'transient'
  }
  if (errObj?.isAxiosError || errObj?.code || errObj?.request) {
    return 'transient'
  }
  const msg = (errObj?.message || '').trim()
  if (msg === '401' || msg === '403') {
    return 'auth_failed'
  }
  return 'transient'
}

let unauthorizedHandler: ((hadSession?: boolean) => void) | null = null
let tokenSyncHandler: ((accessToken: string) => void) | null = null
let workspaceSyncHandler: ((workspaceId: string) => void) | null = null
let unauthorizedNotified = false
let refreshPromise: Promise<RefreshResult> | null = null

export function setUnauthorizedHandler(handler: (hadSession?: boolean) => void) {
  unauthorizedHandler = handler
}

export function setTokenSyncHandler(handler: ((accessToken: string) => void) | null) {
  tokenSyncHandler = handler
}

export function setWorkspaceSyncHandler(handler: ((workspaceId: string) => void) | null) {
  workspaceSyncHandler = handler
}

export function resetUnauthorizedNotice() {
  unauthorizedNotified = false
}

export async function refreshSessionOnUnauthorized(failedToken?: string): Promise<string | null> {
  const result = await performSingleFlightRefresh(failedToken)
  if (result.accessToken) {
    return result.accessToken
  }
  if (result.failureKind === 'auth_failed') {
    tokenStorage.clear()
    if (!unauthorizedNotified) {
      unauthorizedNotified = true
      unauthorizedHandler?.(true)
    }
  }
  return null
}

export type FreshSessionStatus = 'ok' | 'transient' | 'auth_failed'

export async function ensureFreshSessionStatus(): Promise<FreshSessionStatus> {
  const token = tokenStorage.getAccess()
  const hadSession = Boolean(token || tokenStorage.getRefresh())
  if (token && !tokenStorage.isAccessExpired(15)) {
    return 'ok'
  }
  const result = await performSingleFlightRefresh()
  if (result.accessToken) {
    return 'ok'
  }
  if (result.failureKind === 'auth_failed') {
    tokenStorage.clear()
    if (hadSession && !unauthorizedNotified) {
      unauthorizedNotified = true
      unauthorizedHandler?.(true)
    }
    return 'auth_failed'
  }
  return 'transient'
}

export async function ensureFreshSession(): Promise<boolean> {
  return (await ensureFreshSessionStatus()) === 'ok'
}

async function postRefreshRequest(
  refreshToken: string,
  allowAesRetry = true,
  preloadedSession: AesSessionState | null = null
): Promise<RefreshResult> {
  const plainBody = { refresh_token: refreshToken }
  const headers: Record<string, string> = {}
  let body: unknown = plainBody
  let usedSession = preloadedSession ?? (getCachedAesSession() ?? (await ensureAesSession(API_BASE_URL)))
  if (usedSession && shouldEncryptRequest('/auth/refresh', 'POST', usedSession, API_BASE_URL)) {
    body = await encryptPayload(plainBody, usedSession)
    headers[AES_HEADER_ENCRYPTED] = AES_VERSION
    headers[AES_HEADER_KEY_ID] = usedSession.keyId
    headers[AES_HEADER_ACCEPT] = AES_VERSION
  } else {
    usedSession = null
  }
  try {
    const res = await axios.post<
      ApiEnvelope<{
        access_token: string
        refresh_token: string
        workspaces?: Array<{ id: string }>
      }>
    >(`${API_BASE_URL}/auth/refresh`, body, { timeout: 10000, headers })
    let data = res.data as unknown
    const encHdr = getHeaderIgnoreCase(res.headers, AES_HEADER_ENCRYPTED)
    if (encHdr === AES_VERSION && isAesEnvelope(data)) {
      const decryptSession = resolveDecryptSession(res.headers, undefined, usedSession)
      if (!decryptSession) return { accessToken: null, failureKind: 'transient' }
      data = await decryptPayload(data, decryptSession)
    }
    const envelope = data as ApiEnvelope<{
      access_token: string
      refresh_token: string
      workspaces?: Array<{ id: string }>
    }>
    const payload = envelope?.data
    if (!payload?.access_token || !payload?.refresh_token) {
      return { accessToken: null, failureKind: 'transient' }
    }
    const curWs = tokenStorage.getWorkspaceId()
    const wsId =
      curWs && payload.workspaces?.some((w) => w.id === curWs)
        ? curWs
        : payload.workspaces?.[0]?.id || ''
    tokenStorage.setSession(payload.access_token, payload.refresh_token, wsId)
    tokenStorage.setWorkspaceId(wsId)
    tokenSyncHandler?.(payload.access_token)
    workspaceSyncHandler?.(wsId)
    unauthorizedNotified = false
    return { accessToken: payload.access_token }
  } catch (err: unknown) {
    const errResp = (err as { response?: { status?: number; headers?: unknown; data?: unknown } })?.response
    if (errResp) {
      const encHdr = getHeaderIgnoreCase(errResp.headers, AES_HEADER_ENCRYPTED)
      if (encHdr === AES_VERSION && isAesEnvelope(errResp.data)) {
        const decryptSession = resolveDecryptSession(errResp.headers, undefined, usedSession)
        if (decryptSession) {
          try {
            errResp.data = await decryptPayload(errResp.data, decryptSession)
          } catch {
            // keep original response on decrypt failure
          }
        }
      }
    }
    const status = errResp?.status
    const code = (errResp?.data as { code?: string } | undefined)?.code
    if (
      allowAesRetry &&
      (status === 428 || code === 'AES_KEY_EXPIRED' || code === 'AES_ENCRYPTION_REQUIRED')
    ) {
      const refreshedSession = await refreshAesSessionForFailedKey(
        usedSession?.keyId ?? null,
        API_BASE_URL,
        code === 'AES_ENCRYPTION_REQUIRED'
          ? { forcePolicyRefresh: true, reqUrl: '/auth/refresh', method: 'POST' }
          : undefined
      )
      if (!refreshedSession) {
        return { accessToken: null, failureKind: 'transient' }
      }
      return postRefreshRequest(refreshToken, false, refreshedSession)
    }
    return { accessToken: null, failureKind: classifyRefreshError(err) }
  }
}

async function performSingleFlightRefresh(failedToken?: string): Promise<RefreshResult> {
  const currentAccess = tokenStorage.getAccess()
  if (failedToken && currentAccess && currentAccess !== failedToken && !tokenStorage.isAccessExpired(15)) {
    tokenSyncHandler?.(currentAccess)
    return { accessToken: currentAccess }
  }
  const refreshToken = tokenStorage.getRefresh()
  if (!refreshToken) return { accessToken: null, failureKind: 'auth_failed' }

  if (!refreshPromise) {
    refreshPromise = postRefreshRequest(refreshToken).finally(() => {
      refreshPromise = null
    })
  }

  return refreshPromise
}

export const httpClient: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000
})

const AUTH_BYPASS_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/qr-login/',
  '/security/handshake'
]

httpClient.interceptors.request.use(async (config) => {
  const retryCfg = config as RetryableConfig
  const reqUrl = config.url || ''
  const isAuthBypass = AUTH_BYPASS_PATHS.some((p) => reqUrl.includes(p))
  let token = tokenStorage.getAccess()
  const locale = typeof window !== 'undefined' ? window.localStorage?.getItem('tc_locale') || 'zh-CN' : 'zh-CN'
  config.headers['Accept-Language'] = locale
  if (!isAuthBypass) {
    if (!token || tokenStorage.isAccessExpired(15)) {
      const hadSession = Boolean(token || tokenStorage.getRefresh())
      const refreshRes = tokenStorage.getRefresh()
        ? await performSingleFlightRefresh(token || undefined)
        : { accessToken: null, failureKind: 'auth_failed' as const }
      if (refreshRes.accessToken) {
        token = refreshRes.accessToken
      } else {
        if (refreshRes.failureKind === 'auth_failed') {
          tokenStorage.clear()
          if (!unauthorizedNotified) {
            unauthorizedNotified = true
            unauthorizedHandler?.(hadSession)
          }
          return Promise.reject(new axios.CanceledError('Unauthenticated request blocked'))
        }
        return Promise.reject(new Error('Session refresh temporarily unavailable'))
      }
    }
  }
  const wsId = tokenStorage.getWorkspaceId()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  if (wsId) {
    config.headers['X-Workspace-Id'] = wsId
  } else {
    delete config.headers['X-Workspace-Id']
  }

  const upperMethod = (config.method || 'GET').toUpperCase()
  const isWriteMethod = upperMethod === 'POST' || upperMethod === 'PUT' || upperMethod === 'PATCH'
  const isBinaryResponse = config.responseType === 'blob' || config.responseType === 'arraybuffer'
  if (isWriteMethod && !reqUrl.includes('/security/handshake')) {
    if (retryCfg._plainData === undefined && isPlainJsonPayload(config.data)) {
      retryCfg._plainData = config.data
    }
    if (!retryCfg._aesEncrypted && (isPlainJsonPayload(config.data) || config.data === undefined)) {
      const session = getCachedAesSession() ?? (await ensureAesSession(API_BASE_URL))
      if (session && shouldEncryptRequest(reqUrl, upperMethod, session, API_BASE_URL)) {
        const plainPayload = config.data === undefined ? {} : config.data
        if (retryCfg._plainData === undefined) {
          retryCfg._plainData = plainPayload
        }
        config.data = await encryptPayload(plainPayload, session)
        config.headers[AES_HEADER_ENCRYPTED] = AES_VERSION
        config.headers[AES_HEADER_KEY_ID] = session.keyId
        config.headers[AES_HEADER_ACCEPT] = AES_VERSION
        retryCfg._aesEncrypted = true
        retryCfg._aesSession = session
      }
    }
  } else if (
    (upperMethod === 'GET' || upperMethod === 'DELETE') &&
    !isBinaryResponse &&
    !reqUrl.includes('/security/handshake')
  ) {
    const session = getCachedAesSession() ?? (await ensureAesSession(API_BASE_URL))
    if (session && shouldRequestEncryptedResponse(reqUrl, upperMethod, session, API_BASE_URL, config.responseType)) {
      config.headers[AES_HEADER_KEY_ID] = session.keyId
      config.headers[AES_HEADER_ACCEPT] = AES_VERSION
      retryCfg._aesSession = session
    }
  }

  return config
})

httpClient.interceptors.response.use(
  async (response) => {
    const encHeader = getHeaderIgnoreCase(response.headers, AES_HEADER_ENCRYPTED)
    if (encHeader === AES_VERSION && isAesEnvelope(response.data)) {
      const retryCfg = response.config as RetryableConfig | undefined
      const session = resolveDecryptSession(response.headers, retryCfg)
      if (!session) {
        throw new Error('AES response decryption failed: matching session key unavailable')
      }
      response.data = await decryptPayload(response.data, session)
    }
    return response
  },
  async (error) => {
    const originalConfig = error?.config as RetryableConfig | undefined
    if (error?.response) {
      const encHeader = getHeaderIgnoreCase(error.response.headers, AES_HEADER_ENCRYPTED)
      if (encHeader === AES_VERSION && isAesEnvelope(error.response.data)) {
        const session = resolveDecryptSession(error.response.headers, originalConfig)
        if (session) {
          try {
            error.response.data = await decryptPayload(error.response.data, session)
          } catch {
            // Keep original HTTP error intact if error payload cannot be decrypted
          }
        }
      }
    }

    const status = error?.response?.status
    const reqUrl = originalConfig?.url || ''
    const isAuthBypass = AUTH_BYPASS_PATHS.some((p) => reqUrl.includes(p))
    const errCode = error?.response?.data?.code

    if (
      (status === 428 || errCode === 'AES_KEY_EXPIRED' || errCode === 'AES_ENCRYPTION_REQUIRED') &&
      originalConfig &&
      !originalConfig._aesRetried
    ) {
      originalConfig._aesRetried = true
      const failedKeyId =
        originalConfig._aesSession?.keyId ||
        getHeaderIgnoreCase(originalConfig.headers, AES_HEADER_KEY_ID) ||
        null
      const refreshedSession = await refreshAesSessionForFailedKey(
        failedKeyId,
        API_BASE_URL,
        errCode === 'AES_ENCRYPTION_REQUIRED'
          ? {
              forcePolicyRefresh: true,
              reqUrl,
              method: originalConfig.method
            }
          : undefined
      )
      if (!refreshedSession) {
        return Promise.reject(error)
      }
      restorePlainPayloadForRetry(originalConfig)
      return httpClient(originalConfig)
    }

    if (status === 401 && originalConfig && !originalConfig._retried && !isAuthBypass) {
      originalConfig._retried = true
      restorePlainPayloadForRetry(originalConfig)
      const rawAuth = String(originalConfig.headers?.Authorization || '')
      const failedToken = rawAuth.startsWith('Bearer ') ? rawAuth.slice(7) : undefined
      const refreshRes = await performSingleFlightRefresh(failedToken)
      if (refreshRes.accessToken) {
        originalConfig.headers = originalConfig.headers || {}
        originalConfig.headers.Authorization = `Bearer ${refreshRes.accessToken}`
        return httpClient(originalConfig)
      }

      if (refreshRes.failureKind === 'auth_failed') {
        tokenStorage.clear()
        if (!unauthorizedNotified) {
          unauthorizedNotified = true
          unauthorizedHandler?.(true)
        }
      }
    }

    return Promise.reject(error)
  }
)
