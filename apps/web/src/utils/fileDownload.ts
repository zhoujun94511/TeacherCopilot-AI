import { httpClient } from '@/api/client/http'

function parseFilenameFromDisposition(header?: string): string | null {
  if (!header) return null
  const utf8Match = header.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ''))
    } catch {
      // fall through
    }
  }
  const plainMatch = header.match(/filename\s*=\s*"?([^";]+)"?/i)
  return plainMatch?.[1]?.trim() || null
}

function sanitizeDownloadName(name: string): string {
  return name.replace(/[\\/:*?"<>|\r\n]+/g, '_').trim() || 'download'
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = sanitizeDownloadName(filename)
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1500)
}

export async function extractBlobErrorMessage(err: unknown, fallback: string): Promise<string> {
  const maybeResp = (err as { response?: { data?: unknown } })?.response
  const data = maybeResp?.data
  if (data instanceof Blob) {
    try {
      const text = await data.text()
      const parsed = JSON.parse(text) as { message?: string; detail?: string }
      if (parsed.message) return parsed.message
      if (parsed.detail) return parsed.detail
    } catch {
      // ignore non-JSON blob
    }
  } else if (data && typeof data === 'object') {
    const obj = data as { message?: string; detail?: string }
    if (obj.message) return obj.message
    if (obj.detail) return obj.detail
  }
  return fallback
}

export async function downloadAuthenticatedFile(
  endpoint: string,
  options: {
    params?: Record<string, string | number | boolean>
    fallbackFilename: string
  }
): Promise<string> {
  const response = await httpClient.get(endpoint, {
    params: options.params,
    responseType: 'blob'
  })
  const disposition = response.headers?.['content-disposition'] as string | undefined
  const filename = parseFilenameFromDisposition(disposition) || options.fallbackFilename
  triggerBlobDownload(response.data as Blob, filename)
  return filename
}
