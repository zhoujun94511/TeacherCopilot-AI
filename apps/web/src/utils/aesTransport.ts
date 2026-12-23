import axios from 'axios'
import { aes256GcmDecrypt, aes256GcmEncrypt } from '@/utils/aesGcmPure'

export const AES_ALGORITHM = 'AES-256-GCM'
export const AES_VERSION = 'aes-256-gcm-v1'
export const AES_HEADER_ENCRYPTED = 'X-TC-Encrypted'
export const AES_HEADER_KEY_ID = 'X-TC-Key-Id'
export const AES_HEADER_ACCEPT = 'X-TC-Accept-Encrypted'
const DEFAULT_HKDF_INFO = 'teachercopilot-aes-transport-v1'
const HANDSHAKE_PATH = '/api/v1/security/handshake'
const ENCRYPTED_METHODS = new Set(['POST', 'PUT', 'PATCH'])
const ENCRYPTED_NO_BODY_METHODS = new Set(['GET', 'DELETE'])
const MAX_KEY_RING_SIZE = 8

export const MANDATORY_ENCRYPTED_PATHS: readonly string[] = [
  '/api/v1/auth/login',
  '/api/v1/auth/register',
  '/api/v1/auth/refresh',
  '/api/v1/auth/password',
  '/api/v1/auth/qr/confirm',
  '/api/v1/auth/qr-login/*/confirm'
]

export const DEFAULT_ENCRYPTED_PATHS: readonly string[] = [
  '/api/v1/auth/login',
  '/api/v1/auth/register',
  '/api/v1/auth/refresh',
  '/api/v1/auth/password',
  '/api/v1/auth/logout',
  '/api/v1/auth/qr-login/*',
  '/api/v1/auth/qr-login/*/confirm',
  '/api/v1/ai/providers',
  '/api/v1/ai/providers/*',
  '/api/v1/students/*/guardians',
  '/api/v1/guardians/*'
]

export interface AesEnvelope {
  alg: typeof AES_ALGORITHM
  v: typeof AES_VERSION
  iv: string
  ct: string
}

export interface AesTransportPolicy {
  enabled: boolean
  enforceRequired: boolean
  whitelistPaths: string[]
  encryptedPaths: string[]
}

export interface AesSessionState extends AesTransportPolicy {
  keyId: string
  mode: 'ecdh' | 'compat'
  keyBytes: Uint8Array
  cryptoKey: CryptoKey | null
  expiresAt: number
}

interface HandshakeResponseData {
  enabled: boolean
  algorithm?: string
  version?: string
  key_id?: string
  mode?: 'ecdh' | 'compat'
  server_pub_key?: string
  hkdf_salt?: string
  hkdf_info?: string
  session_key?: string
  expires_in?: number
  enforce_required?: boolean
  whitelist_paths?: string[]
  encrypted_paths?: string[]
}

let cachedSession: AesSessionState | null = null
const sessionKeyRing = new Map<string, AesSessionState>()
const patternRegexCache = new Map<string, RegExp>()
const MAX_PATTERN_CACHE_SIZE = 256
let handshakeInFlight: Promise<AesSessionState | null> | null = null
let handshakeBackoffUntil = 0
let sessionGen = 0

function rememberSessionInRing(session: AesSessionState): void {
  if (!session.keyId || !session.enabled) return
  sessionKeyRing.delete(session.keyId)
  sessionKeyRing.set(session.keyId, session)
  while (sessionKeyRing.size > MAX_KEY_RING_SIZE) {
    const oldestKey = sessionKeyRing.keys().next().value
    if (oldestKey === undefined) break
    sessionKeyRing.delete(oldestKey)
  }
}

export function bytesToBase64(bytes: Uint8Array): string {
  const chunkSize = 0x8000
  let binary = ''
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, Math.min(i + chunkSize, bytes.length))
    binary += String.fromCharCode(...slice)
  }
  return btoa(binary)
}

export function base64ToBytes(b64: string): Uint8Array {
  const clean = b64.trim()
  const binary = atob(clean)
  const out = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) {
    out[i] = binary.charCodeAt(i)
  }
  return out
}

function getSubtleCrypto(): SubtleCrypto | null {
  if (typeof globalThis === 'undefined') return null
  return globalThis.crypto?.subtle ?? null
}

function randomBytes(length: number): Uint8Array {
  const out = new Uint8Array(length)
  if (typeof globalThis !== 'undefined' && globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(out)
  } else {
    for (let i = 0; i < length; i++) {
      out[i] = Math.floor(Math.random() * 256)
    }
  }
  return out
}

function toArrayBuffer(bytes: Uint8Array): ArrayBuffer {
  const copy = new Uint8Array(bytes.byteLength)
  copy.set(bytes)
  return copy.buffer
}

function extractBasePath(apiBaseUrl: string): string {
  const raw = (apiBaseUrl || '/api/v1').trim()
  try {
    if (/^https?:\/\//i.test(raw)) {
      const parsed = new URL(raw)
      return parsed.pathname.replace(/\/+$/, '') || '/api/v1'
    }
  } catch {
    // fallback to string handling
  }
  const normalized = raw.startsWith('/') ? raw : `/${raw}`
  return normalized.replace(/\/+$/, '') || '/api/v1'
}

export function normalizeApiPath(url: string, apiBaseUrl = '/api/v1'): string {
  let path = (url || '').trim()
  if (!path) return '/'
  if (/^https?:\/\//i.test(path)) {
    try {
      path = new URL(path).pathname
    } catch {
      // keep raw
    }
  }
  const qIdx = path.indexOf('?')
  if (qIdx !== -1) path = path.slice(0, qIdx)
  const hIdx = path.indexOf('#')
  if (hIdx !== -1) path = path.slice(0, hIdx)

  if (!path.startsWith('/')) path = `/${path}`
  const basePath = extractBasePath(apiBaseUrl)
  if (!path.startsWith(`${basePath}/`) && path !== basePath && !path.startsWith('/api/')) {
    path = `${basePath}${path}`
  }
  path = path.replace(/\/{2,}/g, '/')
  if (path.length > 1 && path.endsWith('/')) {
    path = path.slice(0, -1)
  }
  return path
}

function patternToRegex(pattern: string): RegExp {
  let clean = pattern.trim()
  if (!clean.startsWith('/')) clean = `/${clean}`
  if (clean.length > 1 && clean.endsWith('/')) clean = clean.slice(0, -1)
  const cached = patternRegexCache.get(clean)
  if (cached) return cached
  const escaped = clean.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*').replace(/\?/g, '.')
  const regex = new RegExp(`^${escaped}$`)
  if (patternRegexCache.size >= MAX_PATTERN_CACHE_SIZE) {
    const oldestKey = patternRegexCache.keys().next().value
    if (oldestKey !== undefined) {
      patternRegexCache.delete(oldestKey)
    }
  }
  patternRegexCache.set(clean, regex)
  return regex
}

export function matchesApiPattern(url: string, patterns: readonly string[], apiBaseUrl = '/api/v1'): boolean {
  if (!patterns || patterns.length === 0) return false
  const normalized = normalizeApiPath(url, apiBaseUrl)
  for (const raw of patterns) {
    const p = (raw || '').trim()
    if (!p) continue
    if (patternToRegex(p).test(normalized)) {
      return true
    }
  }
  return false
}

export function shouldEncryptRequest(
  url: string,
  method: string | undefined,
  policy: AesTransportPolicy | null,
  apiBaseUrl = '/api/v1'
): boolean {
  if (!policy || !policy.enabled) return false
  const upperMethod = (method || 'GET').toUpperCase()
  if (!ENCRYPTED_METHODS.has(upperMethod)) return false

  const normalized = normalizeApiPath(url, apiBaseUrl)
  if (normalized === HANDSHAKE_PATH || normalized.endsWith('/security/handshake')) {
    return false
  }
  if (matchesApiPattern(normalized, MANDATORY_ENCRYPTED_PATHS, apiBaseUrl)) {
    return true
  }
  if (matchesApiPattern(normalized, policy.whitelistPaths, apiBaseUrl)) {
    return false
  }
  return matchesApiPattern(normalized, policy.encryptedPaths, apiBaseUrl)
}

export function shouldRequestEncryptedResponse(
  url: string,
  method: string | undefined,
  policy: AesTransportPolicy | null,
  apiBaseUrl = '/api/v1',
  responseType?: string
): boolean {
  if (!policy || !policy.enabled) return false
  const upperMethod = (method || 'GET').toUpperCase()
  if (!ENCRYPTED_NO_BODY_METHODS.has(upperMethod)) return false
  if (responseType === 'blob' || responseType === 'arraybuffer') return false

  const normalized = normalizeApiPath(url, apiBaseUrl)
  if (normalized === HANDSHAKE_PATH || normalized.endsWith('/security/handshake')) {
    return false
  }
  if (matchesApiPattern(normalized, MANDATORY_ENCRYPTED_PATHS, apiBaseUrl)) {
    return true
  }
  if (matchesApiPattern(normalized, policy.whitelistPaths, apiBaseUrl)) {
    return false
  }
  return matchesApiPattern(normalized, policy.encryptedPaths, apiBaseUrl)
}

export function isPlainJsonPayload(data: unknown): boolean {
  if (data === null || data === undefined) return false
  if (typeof data !== 'object') return false
  if (typeof FormData !== 'undefined' && data instanceof FormData) return false
  if (typeof Blob !== 'undefined' && data instanceof Blob) return false
  if (typeof ArrayBuffer !== 'undefined' && (data instanceof ArrayBuffer || ArrayBuffer.isView(data))) return false
  if (typeof URLSearchParams !== 'undefined' && data instanceof URLSearchParams) return false
  return true
}

export function isAesEnvelope(data: unknown): data is AesEnvelope {
  if (!data || typeof data !== 'object') return false
  const rec = data as Record<string, unknown>
  return (
    rec.alg === AES_ALGORITHM &&
    rec.v === AES_VERSION &&
    typeof rec.iv === 'string' &&
    typeof rec.ct === 'string'
  )
}

export function getCachedAesSession(): AesSessionState | null {
  if (!cachedSession) return null
  if (Date.now() >= cachedSession.expiresAt) {
    cachedSession = null
    return null
  }
  return cachedSession
}

export function getAesSessionByKeyId(keyId?: string): AesSessionState | null {
  if (!keyId) return null
  const inRing = sessionKeyRing.get(keyId)
  if (inRing) return inRing
  if (cachedSession && cachedSession.keyId === keyId) return cachedSession
  return null
}

export function clearAesSession(clearKeyRing = false): void {
  sessionGen += 1
  cachedSession = null
  handshakeInFlight = null
  handshakeBackoffUntil = 0
  if (clearKeyRing) {
    sessionKeyRing.clear()
  }
}

async function hmacSha256(subtle: SubtleCrypto, keyBytes: Uint8Array, message: Uint8Array): Promise<Uint8Array> {
  const hmacKey = await subtle.importKey(
    'raw',
    toArrayBuffer(keyBytes),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  )
  const sig = await subtle.sign('HMAC', hmacKey, toArrayBuffer(message))
  return new Uint8Array(sig)
}

async function deriveEcdhAesKey(
  subtle: SubtleCrypto,
  clientPrivateKey: CryptoKey,
  serverPubKeyB64: string,
  hkdfSaltB64: string,
  hkdfInfo: string
): Promise<{ keyBytes: Uint8Array; cryptoKey: CryptoKey }> {
  const serverPubBytes = base64ToBytes(serverPubKeyB64)
  const serverPubKey = await subtle.importKey(
    'raw',
    toArrayBuffer(serverPubBytes),
    { name: 'ECDH', namedCurve: 'P-256' },
    false,
    []
  )
  const sharedBits = await subtle.deriveBits(
    { name: 'ECDH', public: serverPubKey },
    clientPrivateKey,
    256
  )
  const z = new Uint8Array(sharedBits)
  const saltBytes = base64ToBytes(hkdfSaltB64)
  const prk = await hmacSha256(subtle, saltBytes, z)

  const infoBytes = new TextEncoder().encode(hkdfInfo || DEFAULT_HKDF_INFO)
  const expandInput = new Uint8Array(infoBytes.length + 1)
  expandInput.set(infoBytes, 0)
  expandInput[infoBytes.length] = 0x01
  const keyBytes = await hmacSha256(subtle, prk, expandInput)

  const cryptoKey = await subtle.importKey(
    'raw',
    toArrayBuffer(keyBytes),
    { name: 'AES-GCM' },
    false,
    ['encrypt', 'decrypt']
  )
  return { keyBytes, cryptoKey }
}

async function performHandshake(apiBaseUrl: string): Promise<AesSessionState | null> {
  const endpoint = `${apiBaseUrl.replace(/\/+$/, '')}/security/handshake`
  const subtle = getSubtleCrypto()

  let clientKeyPair: CryptoKeyPair | null = null
  let requestBody: Record<string, string> = { mode: 'compat' }

  if (subtle) {
    try {
      clientKeyPair = await subtle.generateKey(
        { name: 'ECDH', namedCurve: 'P-256' },
        true,
        ['deriveBits']
      )
      const rawPub = await subtle.exportKey('raw', clientKeyPair.publicKey)
      requestBody = {
        mode: 'ecdh',
        client_pub_key: bytesToBase64(new Uint8Array(rawPub))
      }
    } catch {
      clientKeyPair = null
      requestBody = { mode: 'compat' }
    }
  }

  const resp = await axios.post<{ data?: HandshakeResponseData }>(endpoint, requestBody, {
    timeout: 8000
  })
  const data = resp.data?.data
  if (!data || typeof data.enabled !== 'boolean') {
    return null
  }

  const expiresInSec = typeof data.expires_in === 'number' && data.expires_in > 30 ? data.expires_in : 3600
  const expiresAt = Date.now() + Math.max(15, expiresInSec - 30) * 1000
  const policy: AesTransportPolicy = {
    enabled: data.enabled,
    enforceRequired: Boolean(data.enforce_required),
    whitelistPaths: Array.isArray(data.whitelist_paths) ? data.whitelist_paths : [],
    encryptedPaths: Array.isArray(data.encrypted_paths) ? data.encrypted_paths : [...DEFAULT_ENCRYPTED_PATHS]
  }

  if (!data.enabled) {
    return {
      ...policy,
      keyId: data.key_id || '',
      mode: data.mode || 'compat',
      keyBytes: new Uint8Array(0),
      cryptoKey: null,
      expiresAt
    }
  }

  if (!data.key_id) {
    return null
  }

  if (data.mode === 'ecdh' && subtle && clientKeyPair && data.server_pub_key && data.hkdf_salt) {
    const derived = await deriveEcdhAesKey(
      subtle,
      clientKeyPair.privateKey,
      data.server_pub_key,
      data.hkdf_salt,
      data.hkdf_info || DEFAULT_HKDF_INFO
    )
    return {
      ...policy,
      keyId: data.key_id,
      mode: 'ecdh',
      keyBytes: derived.keyBytes,
      cryptoKey: derived.cryptoKey,
      expiresAt
    }
  }

  if (data.session_key) {
    const keyBytes = base64ToBytes(data.session_key)
    let cryptoKey: CryptoKey | null = null
    if (subtle) {
      try {
        cryptoKey = await subtle.importKey(
          'raw',
          toArrayBuffer(keyBytes),
          { name: 'AES-GCM' },
          false,
          ['encrypt', 'decrypt']
        )
      } catch {
        cryptoKey = null
      }
    }
    return {
      ...policy,
      keyId: data.key_id,
      mode: 'compat',
      keyBytes,
      cryptoKey,
      expiresAt
    }
  }

  return null
}

export interface RefreshAesSessionOptions {
  forcePolicyRefresh?: boolean
  reqUrl?: string
  method?: string
}

export async function refreshAesSessionForFailedKey(
  failedKeyId?: string | null,
  apiBaseUrl = '/api/v1',
  options?: RefreshAesSessionOptions
): Promise<AesSessionState | null> {
  const existing = getCachedAesSession()
  if (existing) {
    if (options?.forcePolicyRefresh) {
      const upperMethod = (options.method || 'GET').toUpperCase()
      const policyAlreadyEncrypts = options.reqUrl
        ? ENCRYPTED_NO_BODY_METHODS.has(upperMethod)
          ? shouldRequestEncryptedResponse(options.reqUrl, upperMethod, existing, apiBaseUrl)
          : shouldEncryptRequest(options.reqUrl, upperMethod, existing, apiBaseUrl)
        : false
      if (
        policyAlreadyEncrypts &&
        existing.enabled &&
        existing.keyId &&
        (!failedKeyId || existing.keyId !== failedKeyId)
      ) {
        return existing
      }
      // Cached policy does not cover this request (policy tightened on server); evict and re-handshake.
      cachedSession = null
    } else {
      if (failedKeyId && existing.keyId !== failedKeyId) {
        return existing
      }
      if (!failedKeyId && existing.enabled && existing.keyId) {
        return existing
      }
      // Current cached session matches the failed key (or disabled/empty state); evict cache only
      // without disturbing in-flight single-flight handshake or failure backoff window.
      cachedSession = null
    }
  }
  if (handshakeInFlight) {
    return handshakeInFlight
  }
  return ensureAesSession(apiBaseUrl)
}

export async function ensureAesSession(apiBaseUrl = '/api/v1'): Promise<AesSessionState | null> {
  const existing = getCachedAesSession()
  if (existing) return existing
  if (Date.now() < handshakeBackoffUntil) return null

  if (!handshakeInFlight) {
    const gen = sessionGen
    const promise = performHandshake(apiBaseUrl)
      .then((session) => {
        if (gen !== sessionGen) {
          return null
        }
        if (session) {
          cachedSession = session
          rememberSessionInRing(session)
          handshakeBackoffUntil = 0
        } else {
          handshakeBackoffUntil = Date.now() + 5000
        }
        return session
      })
      .catch(() => {
        if (gen === sessionGen) {
          handshakeBackoffUntil = Date.now() + 5000
        }
        return null
      })
      .finally(() => {
        if (handshakeInFlight === promise) {
          handshakeInFlight = null
        }
      })
    handshakeInFlight = promise
  }
  return handshakeInFlight
}

export async function encryptPayload(data: unknown, session: AesSessionState): Promise<AesEnvelope> {
  const plaintext = new TextEncoder().encode(JSON.stringify(data))
  const iv = randomBytes(12)
  const subtle = getSubtleCrypto()

  let ctBytes: Uint8Array
  if (subtle && session.cryptoKey) {
    const encrypted = await subtle.encrypt(
      { name: 'AES-GCM', iv: toArrayBuffer(iv) },
      session.cryptoKey,
      toArrayBuffer(plaintext)
    )
    ctBytes = new Uint8Array(encrypted)
  } else {
    ctBytes = aes256GcmEncrypt(session.keyBytes, iv, plaintext)
  }

  return {
    alg: AES_ALGORITHM,
    v: AES_VERSION,
    iv: bytesToBase64(iv),
    ct: bytesToBase64(ctBytes)
  }
}

export async function decryptPayload<T = unknown>(
  envelope: AesEnvelope,
  session: AesSessionState
): Promise<T> {
  const iv = base64ToBytes(envelope.iv)
  const ctBytes = base64ToBytes(envelope.ct)
  const subtle = getSubtleCrypto()

  let plainBytes: Uint8Array
  if (subtle && session.cryptoKey) {
    const decrypted = await subtle.decrypt(
      { name: 'AES-GCM', iv: toArrayBuffer(iv) },
      session.cryptoKey,
      toArrayBuffer(ctBytes)
    )
    plainBytes = new Uint8Array(decrypted)
  } else {
    plainBytes = aes256GcmDecrypt(session.keyBytes, iv, ctBytes)
  }

  const text = new TextDecoder().decode(plainBytes)
  return JSON.parse(text) as T
}
