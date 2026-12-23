import {
  AES_HEADER_KEY_ID,
  decryptPayload,
  getAesSessionByKeyId,
  getCachedAesSession,
  isAesEnvelope
} from '@/utils/aesTransport'

export interface SseChatEvent {
  type: 'delta' | 'replace' | 'done' | 'error'
  text?: string
  message?: string
  repetitionHalted?: boolean
  messageId?: string
  modelName?: string
}

interface RawSsePayload {
  text?: string
  delta?: string
  content?: string
  error?: string
  message?: string
  repetition_halted?: boolean
  message_id?: string
  model_name?: string
}

export function createSseChatParser(fallbackError: string) {
  let buffer = ''
  let currentEvent = ''
  const decoder = new TextDecoder()

  function processLine(rawLine: string, onEvent: (event: SseChatEvent) => void): void {
    const line = rawLine.replace(/\r$/, '')
    if (line === '') {
      currentEvent = ''
      return
    }
    if (line.startsWith(':')) {
      return
    }
    if (line.startsWith('event:')) {
      currentEvent = line.slice(6).trim()
      return
    }
    if (!line.startsWith('data:')) {
      return
    }

    const raw = line.slice(5).trim()
    if (!raw) {
      if (currentEvent === 'error') {
        onEvent({ type: 'error', message: fallbackError })
      } else if (currentEvent === 'done') {
        onEvent({ type: 'done', repetitionHalted: false })
      }
      return
    }
    if (raw === '[DONE]') {
      onEvent({ type: 'done', repetitionHalted: false })
      return
    }

    let evt: RawSsePayload | null = null
    try {
      evt = JSON.parse(raw) as RawSsePayload
    } catch {
      if (currentEvent === 'error') {
        onEvent({ type: 'error', message: raw || fallbackError })
        return
      }
      if (currentEvent === 'done') {
        onEvent({ type: 'done', repetitionHalted: false })
        return
      }
      onEvent({ type: 'delta', text: raw })
      return
    }

    if (currentEvent === 'error' || evt.error) {
      onEvent({
        type: 'error',
        message: evt.error || evt.message || fallbackError
      })
      return
    }
    if (currentEvent === 'done') {
      onEvent({
        type: 'done',
        repetitionHalted: Boolean(evt.repetition_halted),
        ...(evt.message_id ? { messageId: evt.message_id } : {}),
        ...(evt.model_name ? { modelName: evt.model_name } : {})
      })
      return
    }
    if (evt.text) {
      onEvent({ type: 'delta', text: evt.text })
    } else if (evt.delta) {
      onEvent({ type: 'delta', text: evt.delta })
    } else if (evt.content) {
      onEvent({ type: 'replace', text: evt.content })
    }
  }

  function push(chunk: Uint8Array, onEvent: (event: SseChatEvent) => void): void {
    buffer += decoder.decode(chunk, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      processLine(line, onEvent)
    }
  }

  function flush(onEvent: (event: SseChatEvent) => void): void {
    buffer += decoder.decode()
    if (!buffer) return
    const lines = buffer.split('\n')
    buffer = ''
    for (const line of lines) {
      processLine(line, onEvent)
    }
  }

  return { push, flush }
}

function extractMessageFromObject(obj: unknown): string {
  if (!obj || typeof obj !== 'object') return ''
  const rec = obj as { message?: unknown; detail?: unknown; error?: unknown }
  if (typeof rec.message === 'string' && rec.message.trim()) return rec.message.trim()
  if (typeof rec.detail === 'string' && rec.detail.trim()) return rec.detail.trim()
  if (typeof rec.error === 'string' && rec.error.trim()) return rec.error.trim()
  if (rec.error && typeof rec.error === 'object') {
    const nested = (rec.error as { message?: unknown }).message
    if (typeof nested === 'string' && nested.trim()) return nested.trim()
  }
  return ''
}

export async function extractSseErrorMessage(resp: Response, fallback: string): Promise<string> {
  const statusFallback = resp.status ? `${fallback} (HTTP ${resp.status})` : fallback
  const rawText = (await resp.text().catch(() => '')).trim()
  if (!rawText) return statusFallback

  try {
    const parsed = JSON.parse(rawText) as unknown
    if (isAesEnvelope(parsed)) {
      const keyId =
        resp.headers?.get?.(AES_HEADER_KEY_ID) ?? resp.headers?.get?.(AES_HEADER_KEY_ID.toLowerCase()) ?? undefined
      const session = getAesSessionByKeyId(keyId) ?? getCachedAesSession()
      if (session) {
        try {
          const decrypted = await decryptPayload(parsed, session)
          const decryptedMsg = extractMessageFromObject(decrypted)
          if (decryptedMsg) return decryptedMsg
        } catch {
          return statusFallback
        }
      }
      return statusFallback
    }
    const msg = extractMessageFromObject(parsed)
    if (msg) return msg
    return statusFallback
  } catch {
    if (rawText.startsWith('<')) {
      return statusFallback
    }
    return rawText.slice(0, 200)
  }
}
