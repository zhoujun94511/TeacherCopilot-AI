import { t, useI18n } from '@/i18n'

const SUBJECT_PAIRS: Array<[string, string]> = [
  ['语文', 'Chinese'],
  ['数学', 'Math'],
  ['英语', 'English'],
  ['物理', 'Physics'],
  ['化学', 'Chemistry'],
  ['生物', 'Biology'],
  ['历史', 'History'],
  ['地理', 'Geography'],
  ['道德与法治', 'Civics'],
  ['科学', 'Science'],
  ['信息科技', 'IT'],
  ['体育', 'PE'],
  ['音乐', 'Music'],
  ['美术', 'Art'],
  ['班会', 'Homeroom']
]

const GRADE_LEVEL_PAIRS: Array<[string, string]> = [
  ['一年级', 'Grade 1'],
  ['二年级', 'Grade 2'],
  ['三年级', 'Grade 3'],
  ['四年级', 'Grade 4'],
  ['五年级', 'Grade 5'],
  ['六年级', 'Grade 6'],
  ['初一', 'Grade 7'],
  ['初二', 'Grade 8'],
  ['初三', 'Grade 9'],
  ['高一', 'Grade 10'],
  ['高二', 'Grade 11'],
  ['高三', 'Grade 12']
]

const RESOURCE_CATEGORY_PAIRS: Array<[string, string]> = [
  ['教案', 'Lesson Plan'],
  ['课件', 'Slides'],
  ['试卷', 'Exam Paper'],
  ['习题', 'Exercises'],
  ['班会材料', 'Homeroom'],
  ['其他', 'Other']
]

const SUBJECT_ZH_TO_EN = new Map<string, string>(SUBJECT_PAIRS)
const SUBJECT_EN_TO_ZH = new Map<string, string>(SUBJECT_PAIRS.map(([zh, en]) => [en.toLowerCase(), zh]))
const GRADE_ZH_TO_EN = new Map<string, string>(GRADE_LEVEL_PAIRS)
const GRADE_EN_TO_ZH = new Map<string, string>(GRADE_LEVEL_PAIRS.map(([zh, en]) => [en.toLowerCase(), zh]))
const CATEGORY_ZH_TO_EN = new Map<string, string>(RESOURCE_CATEGORY_PAIRS)
const CATEGORY_EN_TO_ZH = new Map<string, string>(RESOURCE_CATEGORY_PAIRS.map(([zh, en]) => [en.toLowerCase(), zh]))

const CJK_RE = /[\u4e00-\u9fff]/

export function formatLocalDate(date: Date = new Date()): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function formatLeaveDateRange(startAt?: string | null, endAt?: string | null): string {
  const start = (startAt || '').slice(0, 10)
  const end = (endAt || '').slice(0, 10)
  if (!start && !end) return '—'
  if (!end || start === end) return start
  if (!start) return end
  return start.slice(0, 4) === end.slice(0, 4) ? `${start.slice(5)} ~ ${end.slice(5)}` : `${start} ~ ${end}`
}

export function localizeSubject(raw: string | null | undefined): string {
  const s = (raw || '').trim()
  if (!s) return ''
  const { isEnglish } = useI18n()
  if (isEnglish.value) {
    return SUBJECT_ZH_TO_EN.get(s) || s
  }
  return SUBJECT_EN_TO_ZH.get(s.toLowerCase()) || s
}

export function localizeGradeLevel(raw: string | null | undefined): string {
  const s = (raw || '').trim()
  if (!s) return ''
  const { isEnglish } = useI18n()
  if (isEnglish.value) {
    return GRADE_ZH_TO_EN.get(s) || s
  }
  return GRADE_EN_TO_ZH.get(s.toLowerCase()) || s
}

export function localizeResourceCategory(raw: string | null | undefined): string {
  const s = (raw || '').trim()
  if (!s) return ''
  const { isEnglish } = useI18n()
  if (isEnglish.value) {
    return CATEGORY_ZH_TO_EN.get(s) || s
  }
  return CATEGORY_EN_TO_ZH.get(s.toLowerCase()) || s
}

export function localizePlatform(raw: string | null | undefined): string {
  const key = (raw || '').trim().toLowerCase()
  if (key === 'web') return t('display.platformWeb')
  if (key === 'ios') return t('display.platformIos')
  if (key === 'android') return t('display.platformAndroid')
  return raw || '—'
}

export function localizeStudentStatus(status: string | null | undefined): string {
  if (status === 'active') return t('pages.student_profile_active')
  if (status === 'transferred') return t('pages.student_status_transferred')
  if (status === 'graduated') return t('pages.student_status_graduated')
  return status || '—'
}

export function localizeOcrStatus(status: string | null | undefined): string {
  if (!status) return t('pages.grading_review_n_a')
  if (status === 'ok') return t('display.ocrOk')
  if (status === 'not_configured') return t('display.ocrNotConfigured')
  if (status === 'error') return t('display.ocrError')
  if (status === 'skipped') return t('display.ocrSkipped')
  return status
}

export function localizeOcrError(raw: string | null | undefined): string {
  const s = (raw || '').trim()
  if (!s) return t('pages.grading_review_no_separate_ocr_text')
  if (/PADDLE_OCR_ENDPOINT|OCR_ENDPOINT|not\s+configured/i.test(s)) {
    return t('display.ocrFallbackHint')
  }
  return s
}

export function localizeGradingStage(stage: string | null | undefined): string {
  switch (stage) {
    case 'queued':
      return t('display.stageQueued')
    case 'preprocess':
      return t('display.stagePreprocess')
    case 'ocr':
      return t('display.stageOcr')
    case 'llm_grading':
      return t('display.stageLlmGrading')
    case 'review_required':
      return t('display.stageReviewRequired')
    case 'completed':
      return t('display.stageCompleted')
    case 'failed':
      return t('display.stageFailed')
    case 'cancelled':
      return t('display.stageCancelled')
    default:
      return stage || '—'
  }
}

export function localizeQualityWarning(raw: string): string {
  const { isEnglish } = useI18n()
  if (!isEnglish.value) return raw
  const s = (raw || '').trim()
  if (!s || !CJK_RE.test(s)) return s
  if (s.includes('\u5206\u8fa8\u7387')) return t('display.qcLowResWarning')
  if (s.includes('\u6a21\u7cca')) return t('display.qcBlurWarning')
  if (s.includes('\u504f\u6697')) return t('display.qcDarkWarning')
  if (s.includes('\u8fc7\u66dd')) return t('display.qcOverexposedWarning')
  if (s.includes('\u9634\u5f71')) return t('display.qcShadowWarning')
  if (s.includes('\u5bf9\u6bd4\u5ea6')) return t('display.qcLowContrastWarning')
  if (s.includes('\u7f6e\u4fe1\u5ea6')) return t('display.qcLowConfWarning')
  return t('display.qcWarnFallback')
}

export function localizeQualityRecommendation(raw: string | null | undefined, passLevel?: 'good' | 'warn' | 'retake'): string {
  const { isEnglish } = useI18n()
  const s = (raw || '').trim()
  if (!isEnglish.value) {
    if (s) return s
  } else if (s && !CJK_RE.test(s)) {
    return s
  }
  if (passLevel === 'retake') return t('display.qcRetakeFallback')
  if (passLevel === 'warn') return t('display.qcWarnFallback')
  return t('display.qcGoodFallback')
}

export function localizeTaskLogMessage(stage: string, raw: string | null | undefined): string {
  const { isEnglish } = useI18n()
  const s = (raw || '').trim()
  if (!s) return localizeGradingStage(stage)
  if (/PADDLE_OCR_ENDPOINT|OCR_ENDPOINT/i.test(s)) return t('display.logOcrFallback')
  if (!isEnglish.value && !s.includes('OCR')) return s
  if (stage === 'queued') return t('display.logQueued')
  if (stage === 'cancelled') return t('display.logCancelled')
  if (stage === 'review_required') return t('display.logReviewReady')
  if (stage === 'failed') return isEnglish.value ? t('display.logFailed') : s
  if (stage === 'llm_grading') return t('display.logLlmGrading')
  if (stage === 'preprocess') {
    return s.includes('\u5931\u8d25') ? t('display.logPreprocessImageFail') : t('display.logPreprocessStart')
  }
  if (stage === 'ocr') {
    if (s.includes('\u8d28\u91cf\u9884\u8b66')) return t('display.logOcrQualityWarning')
    if (s.includes('\u5339\u914d\u5b66\u751f')) return t('display.logOcrMatchedStudent')
    if (s.includes('\u5f02\u5e38')) return t('display.logOcrErrorFallback')
    return t('display.logOcrFallback')
  }
  if (isEnglish.value && CJK_RE.test(s)) return localizeGradingStage(stage)
  return s
}

export function localizeAuditDetailValue(key: string, val: unknown): string {
  if (val === null || val === undefined) return '—'
  if (typeof val === 'boolean') return val ? t('display.boolYes') : t('display.boolNo')
  if (typeof val === 'object') return JSON.stringify(val)
  const str = String(val)
  if (key === 'platform') return localizePlatform(str)
  if (key === 'role') {
    const roleMap: Record<string, string> = {
      owner: t('pages.settings_owner'),
      admin: t('pages.settings_admin'),
      teacher: t('pages.settings_teacher'),
      viewer: t('pages.settings_viewer'),
      homeroom_teacher: t('pages.settings_homeroom'),
      subject_teacher: t('pages.settings_subject_teacher')
    }
    return roleMap[str] || str
  }
  if (key === 'strategy') {
    if (str === 'keep_server') return t('display.strategyKeepServer')
    if (str === 'apply_client_as_new_revision') return t('display.strategyApplyClient')
    return str
  }
  if (key === 'status') {
    const statusMap: Record<string, string> = {
      present: t('pages.attendance_leave_present'),
      late: t('pages.student_profile_late'),
      absent: t('pages.student_profile_absent'),
      leave: t('pages.student_profile_leave'),
      early_leave: t('pages.student_profile_early'),
      open: t('pages.attendance_leave_open'),
      submitted: t('pages.attendance_leave_submitted'),
      closed: t('pages.attendance_leave_closed'),
      locked: t('display.sessionLocked'),
      pending: t('pages.student_profile_pending'),
      approved: t('pages.attendance_leave_approved'),
      rejected: t('pages.student_profile_rejected'),
      returned: t('pages.attendance_leave_returned'),
      active: t('pages.student_profile_active'),
      transferred: t('pages.student_status_transferred'),
      graduated: t('pages.student_status_graduated'),
      published: t('pages.teaching_extende_published'),
      draft: t('pages.teaching_extende_draft'),
      completed: t('pages.grading_studio_completed'),
      failed: t('pages.grading_studio_failed'),
      cancelled: t('display.statusCancelled'),
      resolved: t('pages.sync_conflicts_resolved')
    }
    return statusMap[str] || str
  }
  return str
}
