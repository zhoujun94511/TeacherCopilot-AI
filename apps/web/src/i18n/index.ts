import { computed, ref } from 'vue'
import { zhCN } from './locales/zh-CN'
import { enUS } from './locales/en-US'

export type SupportedLocale = 'zh-CN' | 'en-US'

const STORAGE_KEY = 'tc_locale'

const messages: Record<SupportedLocale, Record<string, unknown>> = {
  'zh-CN': zhCN,
  'en-US': enUS
}

function resolveInitialLocale(): SupportedLocale {
  if (typeof window !== 'undefined') {
    const saved = typeof window.localStorage?.getItem === 'function' ? window.localStorage.getItem(STORAGE_KEY) : null
    if (saved === 'zh-CN' || saved === 'en-US') return saved
    if (typeof navigator !== 'undefined' && navigator.language?.toLowerCase().startsWith('en')) return 'en-US'
  }
  return 'zh-CN'
}

const currentLocale = ref<SupportedLocale>(resolveInitialLocale())

function syncDocumentMeta(locale: SupportedLocale) {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = locale
    document.title = locale === 'en-US'
      ? 'TeacherCopilot · Smart Teacher Workbench'
      : 'TeacherCopilot · 智能教师工作台'
  }
}

syncDocumentMeta(currentLocale.value)

function resolvePath(obj: Record<string, unknown>, path: string): string {
  const parts = path.split('.')
  let cur: unknown = obj
  for (const p of parts) {
    if (cur && typeof cur === 'object' && p in (cur as Record<string, unknown>)) {
      cur = (cur as Record<string, unknown>)[p]
    } else {
      return path
    }
  }
  return typeof cur === 'string' ? cur : path
}

export function setLocale(locale: SupportedLocale) {
  currentLocale.value = locale
  if (typeof window !== 'undefined') {
    if (typeof window.localStorage?.setItem === 'function') {
      window.localStorage.setItem(STORAGE_KEY, locale)
    }
    syncDocumentMeta(locale)
  }
}

export function toggleLocale() {
  setLocale(currentLocale.value === 'zh-CN' ? 'en-US' : 'zh-CN')
}

export function t(key: string, params?: Record<string, string | number>): string {
  let out = resolvePath(messages[currentLocale.value], key)
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      out = out.replaceAll(`{${k}}`, String(v))
    }
  }
  return out
}

export function useI18n() {
  return {
    locale: computed(() => currentLocale.value),
    isEnglish: computed(() => currentLocale.value === 'en-US'),
    setLocale,
    toggleLocale,
    t
  }
}
