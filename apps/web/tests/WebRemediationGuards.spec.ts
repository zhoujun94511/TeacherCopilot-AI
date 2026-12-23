import { randomBytes } from 'node:crypto'
import { defineComponent } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import axios from 'axios'
import { createPinia, setActivePinia } from 'pinia'
import {
  AES_ALGORITHM,
  AES_HEADER_ENCRYPTED,
  AES_HEADER_KEY_ID,
  AES_VERSION,
  bytesToBase64,
  clearAesSession,
  ensureAesSession,
  getCachedAesSession,
  refreshAesSessionForFailedKey
} from '@/utils/aesTransport'
import {
  ensureFreshSession,
  ensureFreshSessionStatus,
  httpClient,
  resetUnauthorizedNotice,
  setUnauthorizedHandler,
  tokenStorage
} from '@/api/client/http'
import { useAuthStore } from '@/stores/auth'
import { authApi } from '@/api/modules/auth'
import TablePagination from '@/components/tables/TablePagination.vue'

function makeExpiredJwt(): string {
  const payload = btoa(JSON.stringify({ exp: 1 }))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`
}

describe('WEB-P0-01 & WEB-P2-04: AES single-flight 428 recovery, backoff, and transient refresh tolerance', () => {
  const store = new Map<string, string>()

  beforeEach(() => {
    store.clear()
    clearAesSession(true)
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v)
      },
      removeItem: (k: string) => {
        store.delete(k)
      }
    })
  })

  afterEach(() => {
    clearAesSession(true)
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    resetUnauthorizedNotice()
  })

  it('coalesces concurrent 428 AES_KEY_EXPIRED recoveries into one single-flight handshake and reuses new key on late 428', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))
    const key2 = new Uint8Array(randomBytes(32))

    let handshakeCount = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        handshakeCount += 1
        const seq = handshakeCount
        // Yield a macrotask so concurrent 428 callers collide on handshakeInFlight
        await new Promise((resolve) => setTimeout(resolve, 10))
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: `kid-${seq}`,
              mode: 'compat',
              session_key: bytesToBase64(seq === 1 ? key1 : key2),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: [],
              encrypted_paths: ['/api/v1/*']
            }
          }
        }
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    // Seed initial session kid-1
    const initial = await ensureAesSession('/api/v1')
    expect(initial?.keyId).toBe('kid-1')
    expect(handshakeCount).toBe(1)

    const adapter = vi.fn(async (config) => {
      const reqHeaders = config.headers as Record<string, string>
      const usedKeyId = reqHeaders[AES_HEADER_KEY_ID]
      if (usedKeyId === 'kid-1') {
        return Promise.reject({
          response: { status: 428, data: { code: 'AES_KEY_EXPIRED', message: 'Expired' } },
          config
        })
      }
      expect(usedKeyId).toBe('kid-2')
      return {
        status: 200,
        statusText: 'OK',
        headers: {},
        data: { code: 'OK', data: { ok: true, key: usedKeyId } },
        config
      }
    })

    const results = await Promise.all(
      Array.from({ length: 5 }, (_, idx) =>
        httpClient.post('/resources', { title: `doc-${idx}` }, { adapter })
      )
    )

    expect(results).toHaveLength(5)
    for (const r of results) {
      expect(r.status).toBe(200)
      expect(r.data).toEqual({ code: 'OK', data: { ok: true, key: 'kid-2' } })
    }
    // 1 initial handshake + 1 coalesced recovery handshake (never 1 + 5)
    expect(handshakeCount).toBe(2)

    // A late 428 carrying stale kid-1 must directly reuse cached kid-2 without wiping or handshaking
    const reused = await refreshAesSessionForFailedKey('kid-1', '/api/v1')
    expect(reused?.keyId).toBe('kid-2')
    expect(getCachedAesSession()?.keyId).toBe('kid-2')
    expect(handshakeCount).toBe(2)
  })

  it('respects handshake backoff window on 428 recovery and rejects without plaintext retry when handshake fails', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))

    let handshakeCount = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        handshakeCount += 1
        if (handshakeCount === 1) {
          return {
            data: {
              code: 'OK',
              message: 'ok',
              data: {
                enabled: true,
                algorithm: AES_ALGORITHM,
                version: AES_VERSION,
                key_id: 'kid-1',
                mode: 'compat',
                session_key: bytesToBase64(key1),
                expires_in: 3600,
                enforce_required: true,
                whitelist_paths: [],
                encrypted_paths: ['/api/v1/*']
              }
            }
          }
        }
        throw new Error('handshake unavailable')
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    await ensureAesSession('/api/v1')
    expect(handshakeCount).toBe(1)

    let adapterCalls = 0
    const adapter = vi.fn(async (config) => {
      adapterCalls += 1
      return Promise.reject({
        response: { status: 428, data: { code: 'AES_KEY_EXPIRED', message: 'Key expired' } },
        config
      })
    })

    // First 428 triggers 1 failed handshake -> sets 5s backoff -> rejects WITHOUT plaintext retry
    await expect(httpClient.post('/resources', { title: 'secret' }, { adapter })).rejects.toMatchObject({
      response: { status: 428 }
    })
    expect(handshakeCount).toBe(2)
    expect(adapterCalls).toBe(1)

    // Subsequent 428 recovery inside backoff window must NOT bypass backoff or call handshake again
    const duringBackoff = await refreshAesSessionForFailedKey('kid-1', '/api/v1')
    expect(duringBackoff).toBeNull()
    expect(handshakeCount).toBe(2)
  })

  it('preserves local session on transient 5xx or network refresh failures, and clears only on explicit 401/403', async () => {
    const expiredJwt = makeExpiredJwt()
    tokenStorage.setSession(expiredJwt, 'valid-refresh-token', 'ws-1')

    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    let mode: '503' | 'network' | '401' = '503'
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: { enabled: false, enforce_required: false, whitelist_paths: [], encrypted_paths: [] }
          }
        }
      }
      if (mode === '503') {
        return Promise.reject({ response: { status: 503, data: { message: 'Service Unavailable' } } })
      }
      if (mode === 'network') {
        return Promise.reject({ isAxiosError: true, code: 'ERR_NETWORK', message: 'Network Error' })
      }
      return Promise.reject({ response: { status: 401, data: { message: 'Refresh token revoked' } } })
    })

    // 1. Transient 503 -> ensureFreshSessionStatus returns 'transient', keeps local session intact and does NOT kick user out
    expect(await ensureFreshSessionStatus()).toBe('transient')
    expect(await ensureFreshSession()).toBe(false)
    expect(tokenStorage.getAccess()).toBe(expiredJwt)
    expect(tokenStorage.getRefresh()).toBe('valid-refresh-token')
    expect(onUnauthorized).not.toHaveBeenCalled()

    // 2. Transient network error -> also returns 'transient' and preserves local session
    mode = 'network'
    expect(await ensureFreshSessionStatus()).toBe('transient')
    expect(tokenStorage.getAccess()).toBe(expiredJwt)
    expect(tokenStorage.getRefresh()).toBe('valid-refresh-token')
    expect(onUnauthorized).not.toHaveBeenCalled()

    // 3. Explicit HTTP 401 -> returns 'auth_failed', clears session and invokes unauthorized handler
    mode = '401'
    expect(await ensureFreshSessionStatus()).toBe('auth_failed')
    expect(tokenStorage.getAccess()).toBeNull()
    expect(tokenStorage.getRefresh()).toBeNull()
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(onUnauthorized).toHaveBeenCalledWith(true)
  })

  it('forces policy re-handshake on 400 AES_ENCRYPTION_REQUIRED when cached enabled policy tightened dynamically (P0-1)', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))
    const key2 = new Uint8Array(randomBytes(32))

    let handshakeCount = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        handshakeCount += 1
        const seq = handshakeCount
        if (seq === 1) {
          // Enabled session with narrow policy: /resources is NOT covered yet
          return {
            data: {
              code: 'OK',
              message: 'ok',
              data: {
                enabled: true,
                algorithm: AES_ALGORITHM,
                version: AES_VERSION,
                key_id: 'kid-loose',
                mode: 'compat',
                session_key: bytesToBase64(key1),
                expires_in: 3600,
                enforce_required: true,
                whitelist_paths: [],
                encrypted_paths: ['/api/v1/auth/*']
              }
            }
          }
        }
        // Server dynamically tightened policy to encrypt /api/v1/*
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: 'kid-tight',
              mode: 'compat',
              session_key: bytesToBase64(key2),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: [],
              encrypted_paths: ['/api/v1/*']
            }
          }
        }
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    // Seed enabled session kid-loose
    const seeded = await ensureAesSession('/api/v1')
    expect(seeded?.keyId).toBe('kid-loose')
    expect(handshakeCount).toBe(1)

    let attempts = 0
    const adapter = vi.fn(async (config) => {
      attempts += 1
      const reqHeaders = config.headers as Record<string, string>
      if (attempts === 1) {
        // Sent plaintext under old loose policy -> server tightened policy and rejects 400 AES_ENCRYPTION_REQUIRED
        expect(reqHeaders[AES_HEADER_ENCRYPTED]).toBeUndefined()
        return Promise.reject({
          response: {
            status: 400,
            headers: {},
            data: { code: 'AES_ENCRYPTION_REQUIRED', message: 'Encryption required' }
          },
          config
        })
      }

      // Retry MUST use newly negotiated kid-tight with AES envelope
      expect(reqHeaders[AES_HEADER_ENCRYPTED]).toBe(AES_VERSION)
      expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-tight')
      const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
      expect(body.alg).toBe(AES_ALGORITHM)
      return {
        status: 200,
        statusText: 'OK',
        headers: {},
        data: { code: 'OK', data: { saved: true } },
        config
      }
    })

    const res = await httpClient.post('/resources', { title: '动态收紧策略测试' }, { adapter })
    expect(attempts).toBe(2)
    expect(handshakeCount).toBe(2)
    expect(res.data).toEqual({ code: 'OK', data: { saved: true } })

    // A late concurrent AES_ENCRYPTION_REQUIRED for the same route reuses kid-tight without a 3rd handshake
    const reused = await refreshAesSessionForFailedKey(null, '/api/v1', {
      forcePolicyRefresh: true,
      reqUrl: '/resources',
      method: 'POST'
    })
    expect(reused?.keyId).toBe('kid-tight')
    expect(handshakeCount).toBe(2)
  })
})

describe('WEB-P1-02 & WEB-P1-07: auth.fetchMe single-flight and TablePagination coalesced change emit', () => {
  const store = new Map<string, string>()

  beforeEach(() => {
    store.clear()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v)
      },
      removeItem: (k: string) => {
        store.delete(k)
      }
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('deduplicates concurrent auth.fetchMe() calls into a single /auth/me request', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    setActivePinia(createPinia())
    const auth = useAuthStore()

    const meSpy = vi.spyOn(authApi, 'me').mockImplementation(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10))
      return {
        user: {
          id: 'u-1',
          username: 'teacher',
          email: 't@example.com',
          display_name: 'Teacher',
          is_active: true,
          created_at: '2026-01-01T00:00:00Z'
        },
        workspaces: [{ id: 'ws-1', name: 'Workspace 1', slug: 'ws-1', role: 'owner' }]
      }
    })

    await Promise.all([auth.fetchMe(), auth.fetchMe(), auth.fetchMe()])
    expect(meSpy).toHaveBeenCalledTimes(1)
    expect(auth.user?.id).toBe('u-1')
  })

  it('coalesces simultaneous pageSize and currentPage updates in TablePagination into a single change emit', async () => {
    const ElPaginationStub = defineComponent({
      name: 'ElPagination',
      props: {
        total: Number,
        currentPage: Number,
        pageSize: Number,
        pageSizes: Array
      },
      emits: ['update:current-page', 'update:page-size'],
      template: '<button class="trigger-size-jump" @click="triggerDoubleEmit">jump</button>',
      methods: {
        triggerDoubleEmit() {
          // Simulates Element Plus emitting both update:page-size and update:current-page in one tick
          this.$emit('update:page-size', 50)
          this.$emit('update:current-page', 1)
        }
      }
    })

    const wrapper = mount(TablePagination, {
      props: {
        total: 120,
        currentPage: 3,
        pageSize: 10
      },
      global: {
        stubs: {
          'el-pagination': ElPaginationStub
        }
      }
    })

    await wrapper.find('.trigger-size-jump').trigger('click')
    await Promise.resolve()

    expect(wrapper.emitted('update:pageSize')).toEqual([[50]])
    expect(wrapper.emitted('update:currentPage')).toEqual([[1], [1]])
    expect(wrapper.emitted('change')).toHaveLength(1)
  })
})
