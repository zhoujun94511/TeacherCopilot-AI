const LAST_SUBJECT_KEY = 'tc_last_subject'
const DEFAULT_FALLBACK_SUBJECT = '\u6570\u5b66'

export function getLastSubject(fallback = DEFAULT_FALLBACK_SUBJECT): string {
  if (typeof window === 'undefined' || typeof window.localStorage?.getItem !== 'function') {
    return fallback
  }
  const saved = window.localStorage.getItem(LAST_SUBJECT_KEY)?.trim()
  return saved || fallback
}

export function saveLastSubject(subject: string | null | undefined): void {
  const clean = (subject || '').trim()
  if (!clean || typeof window === 'undefined' || typeof window.localStorage?.setItem !== 'function') {
    return
  }
  try {
    window.localStorage.setItem(LAST_SUBJECT_KEY, clean)
  } catch {
    // ignore storage quota errors
  }
}
