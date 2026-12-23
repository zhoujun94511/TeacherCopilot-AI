import { describe, expect, it } from 'vitest'
import { setLocale, t, toggleLocale, useI18n } from '@/i18n'
import { zhCN } from '@/i18n/locales/zh-CN'
import { enUS } from '@/i18n/locales/en-US'

describe('Modular i18n (zh-CN / en-US)', () => {
  it('switches cleanly between zh-CN and en-US with parameter interpolation', () => {
    setLocale('zh-CN')
    expect(t('brand.subtitle')).toBe('智能教师工作台')
    expect(t('grading.batchAdoptGreen', { count: 5 })).toBe('一键采纳 5 份无异议试卷')

    toggleLocale()
    const { locale, isEnglish } = useI18n()
    expect(locale.value).toBe('en-US')
    expect(isEnglish.value).toBe(true)
    expect(t('brand.subtitle')).toBe('Smart Teacher Workbench')
    expect(t('grading.batchAdoptGreen', { count: 5 })).toBe('Adopt 5 Ready Papers')

    setLocale('zh-CN')
  })

  it('keeps aligned locale keys in parity between zh-CN and en-US', () => {
    const zhKeys = Object.keys(zhCN.aligned).sort()
    const enKeys = Object.keys(enUS.aligned).sort()
    expect(enKeys).toEqual(zhKeys)
  })
})
