import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto'
import axios from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { aes256GcmDecrypt, aes256GcmEncrypt } from '@/utils/aesGcmPure'
import {
  AES_ALGORITHM,
  AES_HEADER_ACCEPT,
  AES_HEADER_ENCRYPTED,
  AES_HEADER_KEY_ID,
  AES_VERSION,
  bytesToBase64,
  clearAesSession,
  DEFAULT_ENCRYPTED_PATHS,
  decryptPayload,
  encryptPayload,
  ensureAesSession,
  getAesSessionByKeyId,
  matchesApiPattern,
  normalizeApiPath,
  shouldEncryptRequest,
  shouldRequestEncryptedResponse,
  type AesSessionState,
  type AesTransportPolicy
} from '@/utils/aesTransport'
import { httpClient, resetUnauthorizedNotice, tokenStorage } from '@/api/client/http'
import {
  buildCompressedFilename,
  compressImageUnder2MB,
  computeProportionalDimensions,
  formatBytes,
  ImageCompressionError,
  isSupportedImageFile,
  MAX_MODEL_IMAGE_BYTES,
  sanitizePromptText,
  TARGET_MODEL_IMAGE_BYTES
} from '@/utils/imageCompressor'
import { zhCN } from '@/i18n/locales/zh-CN'
import { enUS } from '@/i18n/locales/en-US'

function nodeAes256GcmEncrypt(
  key: Uint8Array,
  iv: Uint8Array,
  plaintext: Uint8Array,
  aad: Uint8Array = new Uint8Array(0)
): Uint8Array {
  const cipher = createCipheriv('aes-256-gcm', key, iv)
  if (aad.length > 0) cipher.setAAD(aad)
  const ct = Buffer.concat([cipher.update(plaintext), cipher.final()])
  const tag = cipher.getAuthTag()
  return new Uint8Array(Buffer.concat([ct, tag]))
}

function nodeAes256GcmDecrypt(
  key: Uint8Array,
  iv: Uint8Array,
  ctWithTag: Uint8Array,
  aad: Uint8Array = new Uint8Array(0)
): Uint8Array {
  const ct = ctWithTag.subarray(0, ctWithTag.length - 16)
  const tag = ctWithTag.subarray(ctWithTag.length - 16)
  const decipher = createDecipheriv('aes-256-gcm', key, iv)
  if (aad.length > 0) decipher.setAAD(aad)
  decipher.setAuthTag(tag)
  return new Uint8Array(Buffer.concat([decipher.update(ct), decipher.final()]))
}

describe('aesGcmPure bit-for-bit interoperability with node:crypto', () => {
  it('matches node:crypto AES-256-GCM across empty, short, multi-block UTF-8, and AAD vectors', () => {
    const vectors = [
      { text: '', aad: '' },
      { text: '{"ok":true}', aad: '' },
      {
        text: JSON.stringify({
          student: '张小明',
          exam: '2026春季期中数学测验',
          comment: '表现优秀 🎉 继续保持！'.repeat(12),
          scores: [98, 95.5, 100]
        }),
        aad: ''
      },
      { text: 'Authenticated associated data vector', aad: 'teachercopilot-aad-v1' }
    ]

    for (const vec of vectors) {
      const key = new Uint8Array(randomBytes(32))
      const iv = new Uint8Array(randomBytes(12))
      const plaintext = new TextEncoder().encode(vec.text)
      const aad = new TextEncoder().encode(vec.aad)

      const pureEncrypted = aes256GcmEncrypt(key, iv, plaintext, aad)
      const nodeEncrypted = nodeAes256GcmEncrypt(key, iv, plaintext, aad)

      // Pure -> matches Node bit-for-bit
      expect(Buffer.from(pureEncrypted).equals(Buffer.from(nodeEncrypted))).toBe(true)

      // Pure -> Node decrypt
      const nodeDecrypted = nodeAes256GcmDecrypt(key, iv, pureEncrypted, aad)
      expect(new TextDecoder().decode(nodeDecrypted)).toBe(vec.text)

      // Node -> Pure decrypt
      const pureDecrypted = aes256GcmDecrypt(key, iv, nodeEncrypted, aad)
      expect(new TextDecoder().decode(pureDecrypted)).toBe(vec.text)
    }
  })

  it('rejects tampered authentication tag, ciphertext, or wrong IV', () => {
    const key = new Uint8Array(randomBytes(32))
    const iv = new Uint8Array(randomBytes(12))
    const plaintext = new TextEncoder().encode('{"secret":"grade-payload"}')
    const encrypted = aes256GcmEncrypt(key, iv, plaintext)

    const tamperedTag = new Uint8Array(encrypted)
    tamperedTag[tamperedTag.length - 1] ^= 0x01
    expect(() => aes256GcmDecrypt(key, iv, tamperedTag)).toThrow(/tag verification failed/i)

    const tamperedCt = new Uint8Array(encrypted)
    tamperedCt[0] ^= 0x80
    expect(() => aes256GcmDecrypt(key, iv, tamperedCt)).toThrow(/tag verification failed/i)

    const wrongIv = new Uint8Array(iv)
    wrongIv[0] ^= 0xff
    expect(() => aes256GcmDecrypt(key, wrongIv, encrypted)).toThrow(/tag verification failed/i)
  })

  it('matches node:crypto bit-for-bit on large 64KB multi-block payloads with 4-bit Shoup GHASH', () => {
    const key = new Uint8Array(randomBytes(32))
    const iv = new Uint8Array(randomBytes(12))
    const aad = new TextEncoder().encode('tc-large-payload-aad-v6')
    const plaintext = new Uint8Array(randomBytes(64 * 1024 + 13))

    const pureEncrypted = aes256GcmEncrypt(key, iv, plaintext, aad)
    const nodeEncrypted = nodeAes256GcmEncrypt(key, iv, plaintext, aad)

    expect(Buffer.from(pureEncrypted).equals(Buffer.from(nodeEncrypted))).toBe(true)

    const pureDecrypted = aes256GcmDecrypt(key, iv, nodeEncrypted, aad)
    expect(Buffer.from(pureDecrypted).equals(Buffer.from(plaintext))).toBe(true)
  })
})

describe('aesTransport whitelist precedence & httpClient encryption lifecycle', () => {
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

  it('normalizes relative Axios URLs and enforces whitelist precedence over encrypted_paths', () => {
    expect(normalizeApiPath('/auth/login')).toBe('/api/v1/auth/login')
    expect(normalizeApiPath('/api/v1/ai/providers?page=1')).toBe('/api/v1/ai/providers')
    expect(matchesApiPattern('/auth/login', ['/api/v1/auth/*'])).toBe(true)

    const policy: AesTransportPolicy = {
      enabled: true,
      enforceRequired: true,
      whitelistPaths: ['/api/v1/auth/*', '/api/v1/files/upload', '/api/v1/ai/providers'],
      encryptedPaths: ['/api/v1/*']
    }

    // Mandatory auth paths ALWAYS encrypt even if whitelisted or omitted from encryptedPaths
    expect(shouldEncryptRequest('/auth/login', 'POST', policy)).toBe(true)
    expect(shouldEncryptRequest('/auth/refresh', 'POST', { ...policy, encryptedPaths: [] })).toBe(true)
    expect(shouldEncryptRequest('/auth/qr-login/t1/confirm', 'POST', { ...policy, encryptedPaths: [] })).toBe(true)

    // Non-mandatory whitelist wins over encrypted_paths
    expect(shouldEncryptRequest('/auth/logout', 'POST', policy)).toBe(false)
    expect(shouldEncryptRequest('/files/upload', 'POST', policy)).toBe(false)
    expect(shouldEncryptRequest('/ai/providers', 'POST', policy)).toBe(false)
    expect(shouldEncryptRequest('/security/handshake', 'POST', policy)).toBe(false)

    // Non-whitelisted write requests match encrypted_paths
    expect(shouldEncryptRequest('/security/aes-whitelist', 'PUT', policy)).toBe(true)
    expect(shouldEncryptRequest('/classes/c1', 'PATCH', policy)).toBe(true)

    // GET / DELETE are not encrypted
    expect(shouldEncryptRequest('/security/aes-whitelist', 'GET', policy)).toBe(false)
    expect(shouldEncryptRequest('/ai/providers/1', 'DELETE', policy)).toBe(false)

    // Disabled policy never encrypts
    expect(shouldEncryptRequest('/auth/login', 'POST', { ...policy, enabled: false })).toBe(false)
    expect(shouldEncryptRequest('/security/aes-whitelist', 'PUT', { ...policy, enabled: false })).toBe(false)
  })

  it('round-trips JSON payload via compat AES-256-GCM session', async () => {
    const keyBytes = new Uint8Array(randomBytes(32))
    const session: AesSessionState = {
      keyId: 'kid-test-1',
      mode: 'compat',
      keyBytes,
      cryptoKey: null,
      expiresAt: Date.now() + 60_000,
      enabled: true,
      enforceRequired: true,
      whitelistPaths: [],
      encryptedPaths: ['/api/v1/*']
    }

    const payload = { teacher: '王老师', scores: [92, 88], nested: { ok: true } }
    const envelope = await encryptPayload(payload, session)
    expect(envelope.alg).toBe(AES_ALGORITHM)
    expect(envelope.v).toBe(AES_VERSION)

    const decrypted = await decryptPayload<typeof payload>(envelope, session)
    expect(decrypted).toEqual(payload)
  })

  it('encrypts non-whitelisted requests, decrypts encrypted responses, and recovers from HTTP 428 key expiry', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))
    const key2 = new Uint8Array(randomBytes(32))

    let handshakeCount = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        handshakeCount += 1
        const activeKey = handshakeCount === 1 ? key1 : key2
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: `kid-${handshakeCount}`,
              mode: 'compat',
              session_key: bytesToBase64(activeKey),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: ['/api/v1/auth/*'],
              encrypted_paths: ['/api/v1/*']
            }
          }
        }
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    let attempt = 0
    const adapter = vi.fn(async (config) => {
      attempt += 1
      const reqHeaders = config.headers as Record<string, string>
      expect(reqHeaders[AES_HEADER_ENCRYPTED]).toBe(AES_VERSION)
      expect(reqHeaders[AES_HEADER_ACCEPT]).toBe(AES_VERSION)

      const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
      expect(body.alg).toBe(AES_ALGORITHM)

      if (attempt === 1) {
        expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-1')
        return Promise.reject({
          response: {
            status: 428,
            data: { code: 'AES_KEY_EXPIRED', message: 'Key expired' }
          },
          config
        })
      }

      // Second attempt must use freshly negotiated kid-2 and decrypt cleanly to original plaintext
      expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-2')
      const iv = new Uint8Array(Buffer.from(body.iv, 'base64'))
      const ct = new Uint8Array(Buffer.from(body.ct, 'base64'))
      const plain = JSON.parse(new TextDecoder().decode(nodeAes256GcmDecrypt(key2, iv, ct)))
      expect(plain).toEqual({ name: '数学教案' })

      // Return AES-encrypted response
      const respIv = new Uint8Array(randomBytes(12))
      const respPlain = new TextEncoder().encode(
        JSON.stringify({ code: 'OK', message: 'ok', data: { saved: true, id: 'res-99' } })
      )
      const respCt = nodeAes256GcmEncrypt(key2, respIv, respPlain)
      return {
        status: 200,
        statusText: 'OK',
        headers: { 'x-tc-encrypted': AES_VERSION },
        data: {
          alg: AES_ALGORITHM,
          v: AES_VERSION,
          iv: bytesToBase64(respIv),
          ct: bytesToBase64(respCt)
        },
        config
      }
    })

    const res = await httpClient.post('/resources', { name: '数学教案' }, { adapter })
    expect(handshakeCount).toBe(2)
    expect(attempt).toBe(2)
    expect(res.data).toEqual({ code: 'OK', message: 'ok', data: { saved: true, id: 'res-99' } })
  })

  it('includes synced default encrypted paths for password, logout, qr-login, and guardians', () => {
    expect(DEFAULT_ENCRYPTED_PATHS).toContain('/api/v1/auth/password')
    expect(DEFAULT_ENCRYPTED_PATHS).toContain('/api/v1/auth/logout')
    expect(DEFAULT_ENCRYPTED_PATHS).toContain('/api/v1/auth/qr-login/*')
    expect(DEFAULT_ENCRYPTED_PATHS).toContain('/api/v1/guardians/*')
  })

  it('negotiates AES encrypted responses on GET requests for /auth/qr-login/t1 and /students/s1/guardians with 428 retry (X-P1-3)', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const policy: AesTransportPolicy = {
      enabled: true,
      enforceRequired: true,
      whitelistPaths: ['/api/v1/health'],
      encryptedPaths: [...DEFAULT_ENCRYPTED_PATHS]
    }
    expect(shouldRequestEncryptedResponse('/auth/qr-login/t1', 'GET', policy)).toBe(true)
    expect(shouldRequestEncryptedResponse('/students/s1/guardians', 'GET', policy)).toBe(true)
    expect(shouldRequestEncryptedResponse('/health', 'GET', policy)).toBe(false)
    expect(shouldRequestEncryptedResponse('/auth/qr-login/t1', 'POST', policy)).toBe(false)

    const key1 = new Uint8Array(randomBytes(32))
    const key2 = new Uint8Array(randomBytes(32))
    let hsCalls = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        hsCalls += 1
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: `kid-get-${hsCalls}`,
              mode: 'compat',
              session_key: bytesToBase64(hsCalls === 1 ? key1 : key2),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: [],
              encrypted_paths: [...DEFAULT_ENCRYPTED_PATHS]
            }
          }
        }
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    let qrAttempt = 0
    const qrAdapter = vi.fn(async (config) => {
      qrAttempt += 1
      const reqHeaders = config.headers as Record<string, string>
      expect(reqHeaders[AES_HEADER_ACCEPT]).toBe(AES_VERSION)
      expect(reqHeaders[AES_HEADER_ENCRYPTED]).toBeUndefined()
      if (qrAttempt === 1) {
        expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-get-1')
        return Promise.reject({
          response: { status: 428, data: { code: 'AES_KEY_EXPIRED', message: 'Key expired' } },
          config
        })
      }
      expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-get-2')
      const iv = new Uint8Array(randomBytes(12))
      const ct = nodeAes256GcmEncrypt(
        key2,
        iv,
        new TextEncoder().encode(JSON.stringify({ code: 'OK', data: { status: 'confirmed', access_token: 'tok-qr' } }))
      )
      return {
        status: 200,
        statusText: 'OK',
        headers: { 'x-tc-encrypted': AES_VERSION, 'x-tc-key-id': 'kid-get-2' },
        data: { alg: AES_ALGORITHM, v: AES_VERSION, iv: bytesToBase64(iv), ct: bytesToBase64(ct) },
        config
      }
    })

    const qrRes = await httpClient.get('/auth/qr-login/t1', { adapter: qrAdapter })
    expect(hsCalls).toBe(2)
    expect(qrAttempt).toBe(2)
    expect(qrRes.data).toEqual({ code: 'OK', data: { status: 'confirmed', access_token: 'tok-qr' } })

    const guardianAdapter = vi.fn(async (config) => {
      const reqHeaders = config.headers as Record<string, string>
      expect(reqHeaders[AES_HEADER_ACCEPT]).toBe(AES_VERSION)
      expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('kid-get-2')
      const iv = new Uint8Array(randomBytes(12))
      const ct = nodeAes256GcmEncrypt(
        key2,
        iv,
        new TextEncoder().encode(JSON.stringify({ code: 'OK', data: { items: [{ id: 'g1', phone: '13800001111' }] } }))
      )
      return {
        status: 200,
        statusText: 'OK',
        headers: { 'x-tc-encrypted': AES_VERSION, 'x-tc-key-id': 'kid-get-2' },
        data: { alg: AES_ALGORITHM, v: AES_VERSION, iv: bytesToBase64(iv), ct: bytesToBase64(ct) },
        config
      }
    })

    const guardianRes = await httpClient.get('/students/s1/guardians', { adapter: guardianAdapter })
    expect(guardianRes.data).toEqual({ code: 'OK', data: { items: [{ id: 'g1', phone: '13800001111' }] } })
  })

  it('decrypts AES-encrypted 4xx/5xx error responses so message and code are restored', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))

    vi.spyOn(axios, 'post').mockResolvedValueOnce({
      data: {
        code: 'OK',
        message: 'ok',
        data: {
          enabled: true,
          algorithm: AES_ALGORITHM,
          version: AES_VERSION,
          key_id: 'kid-err-1',
          mode: 'compat',
          session_key: bytesToBase64(key1),
          expires_in: 3600,
          enforce_required: true,
          whitelist_paths: [],
          encrypted_paths: ['/api/v1/*']
        }
      }
    })

    const adapter = vi.fn(async (config) => {
      const errIv = new Uint8Array(randomBytes(12))
      const errPlain = new TextEncoder().encode(
        JSON.stringify({ code: 'VALIDATION_ERROR', message: '旧密码不正确' })
      )
      const errCt = nodeAes256GcmEncrypt(key1, errIv, errPlain)
      return Promise.reject({
        response: {
          status: 422,
          headers: {
            'x-tc-encrypted': AES_VERSION,
            'x-tc-key-id': 'kid-err-1'
          },
          data: {
            alg: AES_ALGORITHM,
            v: AES_VERSION,
            iv: bytesToBase64(errIv),
            ct: bytesToBase64(errCt)
          }
        },
        config
      })
    })

    await expect(
      httpClient.put('/auth/password', { old_password: 'wrong', new_password: 'NewPassword123!' }, { adapter })
    ).rejects.toMatchObject({
      response: {
        status: 422,
        data: {
          code: 'VALIDATION_ERROR',
          message: '旧密码不正确'
        }
      }
    })
  })

  it('decrypts in-flight k_1 response via bounded key ring even after rotation to k_2', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key1 = new Uint8Array(randomBytes(32))
    const key2 = new Uint8Array(randomBytes(32))

    let hsCall = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        hsCall += 1
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: hsCall === 1 ? 'k_1' : 'k_2',
              mode: 'compat',
              session_key: bytesToBase64(hsCall === 1 ? key1 : key2),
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

    const adapter = vi.fn(async (config) => {
      // Simulate concurrent rotation to k_2 while this k_1 request is in flight
      clearAesSession()
      const rotated = await ensureAesSession()
      expect(rotated?.keyId).toBe('k_2')
      expect(getAesSessionByKeyId('k_1')?.keyId).toBe('k_1')

      const respIv = new Uint8Array(randomBytes(12))
      const respPlain = new TextEncoder().encode(
        JSON.stringify({ code: 'OK', message: 'ok', data: { fromKey: 'k_1' } })
      )
      const respCt = nodeAes256GcmEncrypt(key1, respIv, respPlain)
      return {
        status: 200,
        statusText: 'OK',
        headers: {
          'x-tc-encrypted': AES_VERSION,
          'x-tc-key-id': 'k_1'
        },
        data: {
          alg: AES_ALGORITHM,
          v: AES_VERSION,
          iv: bytesToBase64(respIv),
          ct: bytesToBase64(respCt)
        },
        config
      }
    })

    const res = await httpClient.post('/ai/providers/p1/activate', undefined, { adapter })
    expect(res.data).toEqual({ code: 'OK', message: 'ok', data: { fromKey: 'k_1' } })
  })

  it('recovers from AES_ENCRYPTION_REQUIRED by restoring _plainData after stringification', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const key2 = new Uint8Array(randomBytes(32))

    let hsCall = 0
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        hsCall += 1
        if (hsCall === 1) {
          // Attempt 1: server reports encryption disabled so request goes out plaintext
          return {
            data: {
              code: 'OK',
              message: 'ok',
              data: {
                enabled: false,
                enforce_required: false,
                whitelist_paths: [],
                encrypted_paths: ['/api/v1/*']
              }
            }
          }
        }
        // Attempt 2: server has strict encryption enabled
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: 'k_enforce',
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

    let attempt = 0
    const adapter = vi.fn(async (config) => {
      attempt += 1
      if (attempt === 1) {
        // Axios transformRequest stringifies plain object body before adapter sees it
        expect(typeof config.data).toBe('string')
        return Promise.reject({
          response: {
            status: 400,
            headers: {},
            data: { code: 'AES_ENCRYPTION_REQUIRED', message: 'Encryption required' }
          },
          config
        })
      }

      const reqHeaders = config.headers as Record<string, string>
      expect(reqHeaders[AES_HEADER_ENCRYPTED]).toBe(AES_VERSION)
      expect(reqHeaders[AES_HEADER_KEY_ID]).toBe('k_enforce')
      const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
      expect(body.alg).toBe(AES_ALGORITHM)
      const iv = new Uint8Array(Buffer.from(body.iv, 'base64'))
      const ct = new Uint8Array(Buffer.from(body.ct, 'base64'))
      const plain = JSON.parse(new TextDecoder().decode(nodeAes256GcmDecrypt(key2, iv, ct)))
      expect(plain).toEqual({ name: '张妈妈', phone: '13800001111' })

      return {
        status: 200,
        statusText: 'OK',
        headers: {},
        data: { code: 'OK', message: 'ok', data: { updated: true } },
        config
      }
    })

    const res = await httpClient.patch('/guardians/g1', { name: '张妈妈', phone: '13800001111' }, { adapter })
    expect(attempt).toBe(2)
    expect(res.data).toEqual({ code: 'OK', message: 'ok', data: { updated: true } })
  })
})

describe('imageCompressor helpers & prompt base64 hygiene', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('formats byte sizes cleanly', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(12_800)).toBe('12.5 KB')
    expect(formatBytes(640 * 1024)).toBe('640 KB')
    expect(formatBytes(1.42 * 1024 * 1024)).toBe('1.42 MB')
    expect(TARGET_MODEL_IMAGE_BYTES).toBeLessThan(MAX_MODEL_IMAGE_BYTES)
  })

  it('preserves strict aspect ratio when computing proportional dimensions', () => {
    expect(computeProportionalDimensions(1600, 1200, 2048)).toEqual({ width: 1600, height: 1200 })
    const scaled = computeProportionalDimensions(4096, 3072, 2048)
    expect(scaled).toEqual({ width: 2048, height: 1536 })
    expect(scaled.width / scaled.height).toBeCloseTo(4096 / 3072, 4)

    const portrait = computeProportionalDimensions(2000, 4000, 2048)
    expect(portrait).toEqual({ width: 1024, height: 2048 })
    expect(portrait.width / portrait.height).toBeCloseTo(2000 / 4000, 4)
  })

  it('validates supported image formats and preserves student filename stems', async () => {
    expect(isSupportedImageFile(new File(['a'], 'paper.jpg', { type: 'image/jpeg' }))).toBe(true)
    expect(isSupportedImageFile(new File(['a'], 'paper.png', { type: 'image/png' }))).toBe(true)
    expect(isSupportedImageFile(new File(['a'], 'paper.webp', { type: 'image/webp' }))).toBe(true)
    expect(isSupportedImageFile(new File(['a'], 'vector.svg', { type: 'image/svg+xml' }))).toBe(false)
    expect(isSupportedImageFile(new File(['a'], 'photo.heic', { type: 'image/heic' }))).toBe(false)
    expect(isSupportedImageFile(new File(['a'], 'anim.gif', { type: 'image/gif' }))).toBe(false)

    expect(buildCompressedFilename('张三_数学试卷.png')).toBe('张三_数学试卷.jpg')
    expect(buildCompressedFilename('李四_英语.jpeg')).toBe('李四_英语.jpeg')

    const svgFile = new File(['<svg></svg>'], 'bad.svg', { type: 'image/svg+xml' })
    await expect(compressImageUnder2MB(svgFile)).rejects.toThrow(ImageCompressionError)
    await expect(compressImageUnder2MB(svgFile)).rejects.toMatchObject({ code: 'UNSUPPORTED_TYPE' })
  })

  it('keeps crisp original image untouched when already under limit and maxSide', async () => {
    const closeSpy = vi.fn()
    vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1200, height: 900, close: closeSpy })))
    const prevCreate = URL.createObjectURL
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      writable: true,
      value: vi.fn(() => 'blob:mock-preview')
    })

    try {
      const smallBytes = new Uint8Array(120 * 1024)
      const file = new File([smallBytes], '王五_数学.jpg', { type: 'image/jpeg' })
      const result = await compressImageUnder2MB(file)

      expect(result.wasCompressed).toBe(false)
      expect(result.file).toBe(file)
      expect(result.originalBytes).toBe(smallBytes.length)
      expect(result.compressedBytes).toBe(smallBytes.length)
      expect(result.width).toBe(1200)
      expect(result.height).toBe(900)
      expect(result.previewUrl).toBe('blob:mock-preview')
      expect(closeSpy).toHaveBeenCalledTimes(1)
    } finally {
      Object.defineProperty(URL, 'createObjectURL', {
        configurable: true,
        writable: true,
        value: prevCreate
      })
    }
  })

  it('compresses oversized images proportionally strictly below 2MB while keeping filename stem', async () => {
    const closeSpy = vi.fn()
    vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 4000, height: 3000, close: closeSpy })))
    const prevCreate = URL.createObjectURL
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      writable: true,
      value: vi.fn(() => 'blob:mock-compressed')
    })

    const mockCtx = {
      imageSmoothingEnabled: false,
      imageSmoothingQuality: 'low',
      fillStyle: '',
      fillRect: vi.fn(),
      drawImage: vi.fn()
    }
    const createdCanvases: Array<{ width: number; height: number }> = []
    const origCreateElement = document.createElement.bind(document)
    vi.spyOn(document, 'createElement').mockImplementation((tagName: string) => {
      if (tagName === 'canvas') {
        const mockCanvas = {
          width: 0,
          height: 0,
          getContext: () => mockCtx,
          toBlob: (cb: (b: Blob | null) => void, type?: string, quality?: number) => {
            const size = quality && quality >= 0.9 ? 2_200_000 : 620_000
            cb(new Blob([new Uint8Array(size)], { type: type || 'image/jpeg' }))
          }
        }
        createdCanvases.push(mockCanvas)
        return mockCanvas as unknown as HTMLCanvasElement
      }
      return origCreateElement(tagName)
    })

    try {
      const hugeBytes = new Uint8Array(4 * 1024 * 1024)
      const file = new File([hugeBytes], '赵六_期中数学.png', { type: 'image/png' })
      const result = await compressImageUnder2MB(file)

      expect(result.wasCompressed).toBe(true)
      expect(result.file.name).toBe('赵六_期中数学.jpg')
      expect(result.file.type).toBe('image/jpeg')
      expect(result.compressedBytes).toBeLessThan(MAX_MODEL_IMAGE_BYTES)
      expect(result.width).toBe(2048)
      expect(result.height).toBe(1536)
      expect(result.width / result.height).toBeCloseTo(4000 / 3000, 4)
      expect(result.previewUrl).toBe('blob:mock-compressed')
      expect(closeSpy).toHaveBeenCalledTimes(1)
      // Reuses a single canvas, draws once per scale round, and releases GPU memory in finally
      expect(createdCanvases).toHaveLength(1)
      expect(mockCtx.drawImage).toHaveBeenCalledTimes(1)
      expect(createdCanvases[0].width).toBe(0)
      expect(createdCanvases[0].height).toBe(0)
    } finally {
      Object.defineProperty(URL, 'createObjectURL', {
        configurable: true,
        writable: true,
        value: prevCreate
      })
    }
  })

  it('strips raw base64 data:image URIs from chat prompts', () => {
    const dirty = '请分析这道几何题 data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg== 并给出解题步骤'
    const { sanitized, strippedCount } = sanitizePromptText(dirty)
    expect(strippedCount).toBe(1)
    expect(sanitized).toBe('请分析这道几何题 并给出解题步骤')
    expect(sanitized).not.toContain('data:image')
    expect(sanitized).not.toContain('base64')

    const clean = sanitizePromptText('请生成一份 40 分钟教案')
    expect(clean.strippedCount).toBe(0)
    expect(clean.sanitized).toBe('请生成一份 40 分钟教案')
  })

  it('maintains 100% zh-CN and en-US key parity for imageCompressor and securityAes', () => {
    expect(Object.keys(zhCN.imageCompressor).sort()).toEqual(Object.keys(enUS.imageCompressor).sort())
    expect(Object.keys(zhCN.securityAes).sort()).toEqual(Object.keys(enUS.securityAes).sort())
  })
})
