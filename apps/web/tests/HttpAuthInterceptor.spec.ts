import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import axios from 'axios'
import { createPinia, setActivePinia } from 'pinia'
import {
  ensureFreshSession,
  httpClient,
  resetUnauthorizedNotice,
  setUnauthorizedHandler,
  tokenStorage
} from '@/api/client/http'
import {
  AES_ALGORITHM,
  AES_HEADER_ACCEPT,
  AES_HEADER_ENCRYPTED,
  AES_HEADER_KEY_ID,
  AES_VERSION,
  bytesToBase64,
  clearAesSession,
  ensureAesSession,
  getAesSessionByKeyId,
  getCachedAesSession
} from '@/utils/aesTransport'
import { useAuthStore } from '@/stores/auth'

function nodeAes256GcmEncrypt(key: Uint8Array, iv: Uint8Array, plaintext: Uint8Array): Uint8Array {
  const cipher = createCipheriv('aes-256-gcm', key, iv)
  const ct = Buffer.concat([cipher.update(plaintext), cipher.final()])
  const tag = cipher.getAuthTag()
  return new Uint8Array(Buffer.concat([ct, tag]))
}

function nodeAes256GcmDecrypt(key: Uint8Array, iv: Uint8Array, ctWithTag: Uint8Array): Uint8Array {
  const ct = ctWithTag.subarray(0, ctWithTag.length - 16)
  const tag = ctWithTag.subarray(ctWithTag.length - 16)
  const decipher = createDecipheriv('aes-256-gcm', key, iv)
  decipher.setAuthTag(tag)
  return new Uint8Array(Buffer.concat([decipher.update(ct), decipher.final()]))
}

describe('httpClient 401 refresh interceptor', () => {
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

  it('refreshes expired access token once and retries original request', async () => {
    tokenStorage.setSession('expired-access', 'valid-refresh', 'ws-1')

    let refreshCalls = 0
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
      refreshCalls += 1
      return {
        data: {
          code: 'OK',
          message: '刷新成功',
          request_id: 'r1',
          data: {
            access_token: 'fresh-access',
            refresh_token: 'fresh-refresh',
            workspaces: [{ id: 'ws-1' }]
          }
        }
      }
    })

    let callCount = 0
    const adapter = vi.fn(async (config) => {
      callCount += 1
      if (callCount === 1) {
        return Promise.reject({
          response: { status: 401 },
          config
        })
      }
      return {
        data: { code: 'OK', data: { ok: true } },
        status: 200,
        statusText: 'OK',
        headers: {},
        config
      }
    })

    const res = await httpClient.get('/notifications', { adapter })
    expect(res.status).toBe(200)
    expect(refreshCalls).toBe(1)
    expect(tokenStorage.getAccess()).toBe('fresh-access')
    expect(tokenStorage.getRefresh()).toBe('fresh-refresh')
  })

  it('clears session and invokes unauthorized handler when refresh fails', async () => {
    tokenStorage.setSession('expired-access', 'revoked-refresh', 'ws-1')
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
      throw new Error('401')
    })
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    const adapter = vi.fn(async (config) =>
      Promise.reject({
        response: { status: 401 },
        config
      })
    )

    await expect(httpClient.get('/notifications', { adapter })).rejects.toBeTruthy()
    expect(tokenStorage.getAccess()).toBeNull()
    expect(tokenStorage.getRefresh()).toBeNull()
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(onUnauthorized).toHaveBeenCalledWith(true)
  })

  it('negotiates AES handshake on cold-start /auth/refresh and encrypts the refresh envelope (WEB-P1-2)', async () => {
    // Expired JWT (exp = 1) with valid refresh token and empty AES session cache
    const expiredPayload = btoa(JSON.stringify({ exp: 1 }))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '')
    const expiredJwt = `eyJhbGciOiJIUzI1NiJ9.${expiredPayload}.sig`
    tokenStorage.setSession(expiredJwt, 'cold-start-refresh-token', 'ws-1')
    expect(getCachedAesSession()).toBeNull()

    const sessionKey = new Uint8Array(randomBytes(32))
    let handshakeCalls = 0
    let refreshCalls = 0

    vi.spyOn(axios, 'post').mockImplementation(async (url, data, config) => {
      const target = String(url)
      if (target.includes('/security/handshake')) {
        handshakeCalls += 1
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: 'kid-cold-refresh',
              mode: 'compat',
              session_key: bytesToBase64(sessionKey),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: [],
              encrypted_paths: ['/api/v1/auth/refresh']
            }
          }
        }
      }
      if (target.includes('/auth/refresh')) {
        refreshCalls += 1
        const hdrs = (config?.headers || {}) as Record<string, string>
        expect(hdrs[AES_HEADER_ENCRYPTED]).toBe(AES_VERSION)
        expect(hdrs[AES_HEADER_KEY_ID]).toBe('kid-cold-refresh')
        expect(hdrs[AES_HEADER_ACCEPT]).toBe(AES_VERSION)

        const env = data as { alg: string; v: string; iv: string; ct: string }
        expect(env.alg).toBe(AES_ALGORITHM)
        expect(env.v).toBe(AES_VERSION)
        const plain = JSON.parse(
          new TextDecoder().decode(
            nodeAes256GcmDecrypt(
              sessionKey,
              new Uint8Array(Buffer.from(env.iv, 'base64')),
              new Uint8Array(Buffer.from(env.ct, 'base64'))
            )
          )
        ) as { refresh_token: string }
        expect(plain).toEqual({ refresh_token: 'cold-start-refresh-token' })

        const respIv = new Uint8Array(randomBytes(12))
        const respPlain = new TextEncoder().encode(
          JSON.stringify({
            code: 'OK',
            message: 'ok',
            request_id: 'r-cold',
            data: {
              access_token: 'new-encrypted-access',
              refresh_token: 'new-encrypted-refresh',
              workspaces: [{ id: 'ws-1' }]
            }
          })
        )
        const respCt = nodeAes256GcmEncrypt(sessionKey, respIv, respPlain)
        return {
          headers: {
            'x-tc-encrypted': AES_VERSION,
            'x-tc-key-id': 'kid-cold-refresh'
          },
          data: {
            alg: AES_ALGORITHM,
            v: AES_VERSION,
            iv: bytesToBase64(respIv),
            ct: bytesToBase64(respCt)
          }
        }
      }
      throw new Error(`Unexpected axios.post URL: ${target}`)
    })

    const ok = await ensureFreshSession()
    expect(ok).toBe(true)
    expect(handshakeCalls).toBe(1)
    expect(refreshCalls).toBe(1)
    expect(tokenStorage.getAccess()).toBe('new-encrypted-access')
    expect(tokenStorage.getRefresh()).toBe('new-encrypted-refresh')
  })

  it('does not invoke unauthorized handler for fresh unauthenticated visitors (WEB-P2-2)', async () => {
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    const ok = await ensureFreshSession()
    expect(ok).toBe(false)
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('invokes unauthorized handler with hadSession=true when prior session cannot refresh (WEB-P2-2)', async () => {
    const expiredPayload = btoa(JSON.stringify({ exp: 1 }))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '')
    const expiredJwt = `eyJhbGciOiJIUzI1NiJ9.${expiredPayload}.sig`
    tokenStorage.setSession(expiredJwt, 'dead-refresh', 'ws-1')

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
      throw new Error('401')
    })

    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)

    const ok = await ensureFreshSession()
    expect(ok).toBe(false)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(onUnauthorized).toHaveBeenCalledWith(true)
  })

  it('wipes AES session and key ring on auth.clearLocalSession() (WEB-P2-3)', async () => {
    const keyBytes = new Uint8Array(randomBytes(32))
    vi.spyOn(axios, 'post').mockResolvedValueOnce({
      data: {
        code: 'OK',
        message: 'ok',
        data: {
          enabled: true,
          algorithm: AES_ALGORITHM,
          version: AES_VERSION,
          key_id: 'kid-logout-wipe',
          mode: 'compat',
          session_key: bytesToBase64(keyBytes),
          expires_in: 3600,
          enforce_required: true,
          whitelist_paths: [],
          encrypted_paths: ['/api/v1/*']
        }
      }
    })

    const session = await ensureAesSession('/api/v1')
    expect(session?.keyId).toBe('kid-logout-wipe')
    expect(getAesSessionByKeyId('kid-logout-wipe')).not.toBeNull()

    setActivePinia(createPinia())
    const auth = useAuthStore()
    auth.clearLocalSession()

    expect(getCachedAesSession()).toBeNull()
    expect(getAesSessionByKeyId('kid-logout-wipe')).toBeNull()
  })

  it('falls back to first returned workspace and syncs authStore when cached workspace was revoked on refresh (X-P1-4)', async () => {
    const expiredPayload = btoa(JSON.stringify({ exp: 1 }))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '')
    const expiredJwt = `eyJhbGciOiJIUzI1NiJ9.${expiredPayload}.sig`
    tokenStorage.setSession(expiredJwt, 'valid-refresh', 'ws-revoked')

    setActivePinia(createPinia())
    const auth = useAuthStore()
    expect(auth.activeWorkspaceId).toBe('ws-revoked')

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
      return {
        data: {
          code: 'OK',
          message: '刷新成功',
          request_id: 'r-ws',
          data: {
            access_token: 'fresh-access-2',
            refresh_token: 'fresh-refresh-2',
            workspaces: [{ id: 'ws-active-2' }, { id: 'ws-active-3' }]
          }
        }
      }
    })

    const ok = await ensureFreshSession()
    expect(ok).toBe(true)
    expect(tokenStorage.getWorkspaceId()).toBe('ws-active-2')
    expect(auth.activeWorkspaceId).toBe('ws-active-2')
  })
})
