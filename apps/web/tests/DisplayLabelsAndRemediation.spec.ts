import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { setLocale } from '@/i18n'
import { zhCN } from '@/i18n/locales/zh-CN'
import { enUS } from '@/i18n/locales/en-US'
import { useThemeStore } from '@/stores/theme'
import {
  formatLeaveDateRange,
  formatLocalDate,
  localizeAuditDetailValue,
  localizeGradeLevel,
  localizeGradingStage,
  localizeOcrStatus,
  localizePlatform,
  localizeQualityRecommendation,
  localizeQualityWarning,
  localizeResourceCategory,
  localizeStudentStatus,
  localizeSubject,
  localizeTaskLogMessage
} from '@/utils/displayLabels'

function collectKeys(obj: Record<string, unknown>, prefix = ''): string[] {
  const out: string[] = []
  for (const [k, v] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${k}` : k
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      out.push(...collectKeys(v as Record<string, unknown>, path))
    } else {
      out.push(path)
    }
  }
  return out.sort()
}

describe('i18n full recursive key parity', () => {
  it('matches every nested key between zh-CN and en-US', () => {
    const zhKeys = collectKeys(zhCN as unknown as Record<string, unknown>)
    const enKeys = collectKeys(enUS as unknown as Record<string, unknown>)
    expect(enKeys).toEqual(zhKeys)
  })
})

describe('displayLabels helpers', () => {
  it('formats local date as YYYY-MM-DD', () => {
    const d = new Date(2026, 2, 5, 0, 30, 0)
    expect(formatLocalDate(d)).toBe('2026-03-05')
  })

  it('formats leave date ranges cleanly for single-day, same-year, and cross-year ranges', () => {
    expect(formatLeaveDateRange('2026-12-22T00:00:00Z', '2026-12-22T23:59:59Z')).toBe('2026-12-22')
    expect(formatLeaveDateRange('2026-12-22T00:00:00Z', '2026-12-24T23:59:59Z')).toBe('12-22 ~ 12-24')
    expect(formatLeaveDateRange('2026-12-30T00:00:00Z', '2027-01-02T23:59:59Z')).toBe('2026-12-30 ~ 2027-01-02')
    expect(formatLeaveDateRange('', '')).toBe('—')
  })

  it('localizes subjects, grades, categories, platforms, statuses, OCR and logs in en-US and zh-CN', () => {
    setLocale('en-US')
    expect(localizeSubject('数学')).toBe('Math')
    expect(localizeGradeLevel('三年级')).toBe('Grade 3')
    expect(localizeResourceCategory('教案')).toBe('Lesson Plan')
    expect(localizePlatform('ios')).toBe('iOS')
    expect(localizeStudentStatus('transferred')).toBe('Transferred')
    expect(localizeStudentStatus('graduated')).toBe('Graduated')
    expect(localizeOcrStatus('ok')).toBe('Recognized')
    expect(localizeGradingStage('llm_grading')).toBe('AI Grading')
    expect(localizeGradingStage('cancelled')).toBe('Cancelled')
    expect(localizeQualityWarning('图片偏模糊，字迹边缘不清晰')).not.toMatch(/[\u4e00-\u9fff]/)
    expect(localizeQualityRecommendation('照片过暗或严重虚焦', 'retake')).not.toMatch(/[\u4e00-\u9fff]/)
    expect(localizeTaskLogMessage('ocr', '未配置独立 OCR 服务')).not.toMatch(/[\u4e00-\u9fff]/)
    expect(localizeAuditDetailValue('strategy', 'keep_server')).toBe('Keep Server Version')
    expect(localizeAuditDetailValue('role', 'homeroom_teacher')).toBe('Homeroom')
    expect(localizeAuditDetailValue('enforce_required', true)).toBe('Yes')
    expect(localizeAuditDetailValue('enabled', false)).toBe('No')

    setLocale('zh-CN')
    expect(localizeSubject('Math')).toBe('数学')
    expect(localizePlatform('web')).toBe('Web 端')
    expect(localizeStudentStatus('transferred')).toBe('已转学')
    expect(localizeAuditDetailValue('enforce_required', true)).toBe('是')
    expect(localizeAuditDetailValue('enabled', false)).toBe('否')
  })
})

describe('useThemeStore reactive system matchMedia listener', () => {
  beforeEach(() => {
    const store = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      get length() {
        return store.size
      },
      clear: () => store.clear(),
      getItem: (k: string) => store.get(k) ?? null,
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      removeItem: (k: string) => store.delete(k),
      setItem: (k: string, v: string) => store.set(k, v)
    })
    document.documentElement.classList.remove('dark')
    setActivePinia(createPinia())
  })

  it('updates resolved theme and html.dark class when OS color scheme changes in system mode', async () => {
    const listeners: Array<(e: MediaQueryListEvent) => void> = []
    const mockMql = {
      matches: false,
      media: '(prefers-color-scheme: dark)',
      addEventListener: (_ev: string, cb: (e: MediaQueryListEvent) => void) => {
        listeners.push(cb)
      },
      removeEventListener: vi.fn()
    }
    vi.stubGlobal('matchMedia', vi.fn(() => mockMql))

    const theme = useThemeStore()
    theme.setMode('system')
    await nextTick()
    expect(theme.resolved).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    listeners.forEach((cb) => cb({ matches: true } as MediaQueryListEvent))
    await nextTick()
    expect(theme.resolved).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)

    listeners.forEach((cb) => cb({ matches: false } as MediaQueryListEvent))
    await nextTick()
    expect(theme.resolved).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    vi.unstubAllGlobals()
  })
})
