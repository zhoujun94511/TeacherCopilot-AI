/**
 * Aspect-ratio-preserving high-quality image compressor strictly under 2MB,
 * plus client-side prompt base64 data-URI hygiene helper.
 */

export const MAX_MODEL_IMAGE_BYTES = 2 * 1024 * 1024
export const TARGET_MODEL_IMAGE_BYTES = 1_950_000
export const DEFAULT_MAX_IMAGE_SIDE = 2048

const SUPPORTED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const SUPPORTED_EXTENSIONS = /\.(jpe?g|png|webp)$/i
const QUALITY_STEPS = [0.92, 0.86, 0.80, 0.74, 0.68, 0.62, 0.55] as const
const SCALE_STEP = 0.85
const MAX_SCALE_ROUNDS = 10
const MIN_SIDE_PX = 64

const DATA_IMAGE_BASE64_RE = /data:image\/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]{16,}/g

export interface CompressImageOptions {
  maxBytes?: number
  maxSide?: number
}

export interface CompressedImageItem {
  file: File
  originalBytes: number
  compressedBytes: number
  width: number
  height: number
  originalWidth: number
  originalHeight: number
  wasCompressed: boolean
  previewUrl: string
}

export class ImageCompressionError extends Error {
  readonly code: 'UNSUPPORTED_TYPE' | 'LOAD_FAILED' | 'ENCODE_FAILED' | 'SIZE_LIMIT_EXCEEDED'

  constructor(
    code: 'UNSUPPORTED_TYPE' | 'LOAD_FAILED' | 'ENCODE_FAILED' | 'SIZE_LIMIT_EXCEEDED',
    message: string
  ) {
    super(message)
    this.name = 'ImageCompressionError'
    this.code = code
  }
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${Math.round(bytes)} B`
  const kb = bytes / 1024
  if (kb < 1024) {
    return kb >= 100 ? `${Math.round(kb)} KB` : `${Number(kb.toFixed(1))} KB`
  }
  const mb = kb / 1024
  return `${mb.toFixed(2)} MB`
}

export function isSupportedImageFile(file: File): boolean {
  const mime = (file.type || '').toLowerCase().trim()
  if (mime) {
    return SUPPORTED_MIME_TYPES.has(mime)
  }
  return SUPPORTED_EXTENSIONS.test(file.name || '')
}

export function computeProportionalDimensions(
  originalWidth: number,
  originalHeight: number,
  maxSide: number = DEFAULT_MAX_IMAGE_SIDE
): { width: number; height: number } {
  const safeW = Math.max(1, Math.round(originalWidth))
  const safeH = Math.max(1, Math.round(originalHeight))
  const longest = Math.max(safeW, safeH)
  if (longest <= maxSide) {
    return { width: safeW, height: safeH }
  }
  const ratio = maxSide / longest
  return {
    width: Math.max(1, Math.round(safeW * ratio)),
    height: Math.max(1, Math.round(safeH * ratio))
  }
}

export function buildCompressedFilename(originalName: string): string {
  const trimmed = (originalName || 'image.jpg').trim()
  if (/\.jpe?g$/i.test(trimmed)) return trimmed
  if (/\.[^.]+$/.test(trimmed)) return trimmed.replace(/\.[^.]+$/, '.jpg')
  return `${trimmed}.jpg`
}

/**
 * Strips raw `data:image/...;base64,...` strings from user prompts so huge base64 blobs
 * are never injected into LLM text prompts.
 */
export function sanitizePromptText(prompt: string): { sanitized: string; strippedCount: number } {
  let strippedCount = 0
  const sanitized = (prompt || '')
    .replace(DATA_IMAGE_BASE64_RE, () => {
      strippedCount += 1
      return ''
    })
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  return { sanitized, strippedCount }
}

interface LoadedImageSource {
  drawable: CanvasImageSource
  width: number
  height: number
  release: () => void
}

async function loadImageSource(file: File): Promise<LoadedImageSource> {
  if (typeof createImageBitmap === 'function') {
    try {
      const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
      return {
        drawable: bitmap,
        width: bitmap.width,
        height: bitmap.height,
        release: () => bitmap.close()
      }
    } catch {
      // Fallback to HTMLImageElement below
    }
  }

  return new Promise<LoadedImageSource>((resolve, reject) => {
    const tempUrl = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(tempUrl)
      resolve({
        drawable: img,
        width: img.naturalWidth || img.width,
        height: img.naturalHeight || img.height,
        release: () => {
          img.src = ''
        }
      })
    }
    img.onerror = () => {
      URL.revokeObjectURL(tempUrl)
      reject(new ImageCompressionError('LOAD_FAILED', `Failed to decode image: ${file.name}`))
    }
    img.src = tempUrl
  })
}

function encodeCanvasToJpeg(canvas: HTMLCanvasElement, quality: number): Promise<Blob> {
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new ImageCompressionError('ENCODE_FAILED', 'Canvas JPEG encoding returned null'))
        } else {
          resolve(blob)
        }
      },
      'image/jpeg',
      quality
    )
  })
}

export async function compressImageUnder2MB(
  file: File,
  options?: CompressImageOptions
): Promise<CompressedImageItem> {
  if (!isSupportedImageFile(file)) {
    throw new ImageCompressionError(
      'UNSUPPORTED_TYPE',
      `Unsupported image format: ${file.type || file.name}. Only JPEG, PNG, and WebP are allowed.`
    )
  }

  const effectiveMaxBytes = Math.min(
    options?.maxBytes ?? TARGET_MODEL_IMAGE_BYTES,
    MAX_MODEL_IMAGE_BYTES - 1
  )
  const maxSide = options?.maxSide ?? DEFAULT_MAX_IMAGE_SIDE
  const loaded = await loadImageSource(file)
  let canvas: HTMLCanvasElement | null = null

  try {
    const { width: originalWidth, height: originalHeight } = loaded
    if (file.size <= effectiveMaxBytes && Math.max(originalWidth, originalHeight) <= maxSide) {
      return {
        file,
        originalBytes: file.size,
        compressedBytes: file.size,
        width: originalWidth,
        height: originalHeight,
        originalWidth,
        originalHeight,
        wasCompressed: false,
        previewUrl: URL.createObjectURL(file)
      }
    }

    canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d')
    if (!ctx) {
      throw new ImageCompressionError('ENCODE_FAILED', 'Canvas 2D context unavailable')
    }

    let { width: curW, height: curH } = computeProportionalDimensions(
      originalWidth,
      originalHeight,
      maxSide
    )
    let bestBlob: Blob | null = null
    let bestW = curW
    let bestH = curH

    for (let round = 0; round < MAX_SCALE_ROUNDS; round++) {
      canvas.width = curW
      canvas.height = curH
      ctx.imageSmoothingEnabled = true
      ctx.imageSmoothingQuality = 'high'
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, curW, curH)
      ctx.drawImage(loaded.drawable, 0, 0, curW, curH)

      for (const quality of QUALITY_STEPS) {
        const candidate = await encodeCanvasToJpeg(canvas, quality)
        if (!bestBlob || candidate.size < bestBlob.size) {
          bestBlob = candidate
          bestW = curW
          bestH = curH
        }
        if (candidate.size <= effectiveMaxBytes) {
          const outFile = new File([candidate], buildCompressedFilename(file.name), {
            type: 'image/jpeg',
            lastModified: file.lastModified
          })
          return {
            file: outFile,
            originalBytes: file.size,
            compressedBytes: outFile.size,
            width: curW,
            height: curH,
            originalWidth,
            originalHeight,
            wasCompressed: true,
            previewUrl: URL.createObjectURL(outFile)
          }
        }
      }

      if (Math.max(curW, curH) <= MIN_SIDE_PX) break
      curW = Math.max(1, Math.round(curW * SCALE_STEP))
      curH = Math.max(1, Math.round(curH * SCALE_STEP))
    }

    if (bestBlob && bestBlob.size < MAX_MODEL_IMAGE_BYTES) {
      const outFile = new File([bestBlob], buildCompressedFilename(file.name), {
        type: 'image/jpeg',
        lastModified: file.lastModified
      })
      return {
        file: outFile,
        originalBytes: file.size,
        compressedBytes: outFile.size,
        width: bestW,
        height: bestH,
        originalWidth,
        originalHeight,
        wasCompressed: true,
        previewUrl: URL.createObjectURL(outFile)
      }
    }

    throw new ImageCompressionError(
      'SIZE_LIMIT_EXCEEDED',
      `Unable to compress image under ${formatBytes(effectiveMaxBytes)}`
    )
  } finally {
    if (canvas) {
      canvas.width = 0
      canvas.height = 0
    }
    loaded.release()
  }
}
