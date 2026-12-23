import { describe, expect, it } from 'vitest'
import { useI18n } from '@/i18n'
import {
  formatAuditDetails,
  localizeAuditAction,
  localizeAuditEntityType
} from '@/utils/auditLabels'

describe('auditLabels localization completeness', () => {
  it('localizes previously unmapped export and AI audit actions in zh-CN', () => {
    const { setLocale } = useI18n()
    setLocale('zh-CN')

    expect(localizeAuditAction('evaluation.export')).toBe('导出综合评价')
    expect(localizeAuditAction('wrong_questions.export')).toBe('导出错题本')
    expect(localizeAuditAction('points.batch_add')).toBe('批量登记积分')
    expect(localizeAuditAction('grade.delete_exam')).toBe('删除考试')
    expect(localizeAuditAction('ai.apply_create_resource')).toBe('AI 归档教学资源')
    expect(localizeAuditAction('ai.apply_create_communication')).toBe('AI 记录家校沟通')
    expect(localizeAuditAction('ai.apply_evaluation_comment')).toBe('AI 写入综合评语')

    expect(localizeAuditEntityType('teaching_resource')).toBe('教学资源')
    expect(localizeAuditEntityType('communication_record')).toBe('家校沟通记录')
    expect(localizeAuditEntityType('evaluation_record')).toBe('综合评价记录')
  })

  it('formats live audit details without leaking raw English keys in zh-CN', () => {
    const { setLocale } = useI18n()
    setLocale('zh-CN')

    const evalDetails = formatAuditDetails({ format: 'csv', term_label: null, count: 6 })
    expect(evalDetails).toContain('导出格式: CSV 表格')
    expect(evalDetails).toContain('学期: 全部学期')
    expect(evalDetails).toContain('数量: 6')
    expect(evalDetails).not.toContain('format:')
    expect(evalDetails).not.toContain('term_label:')

    const wqDetails = formatAuditDetails({ format: 'md', count: 0 })
    expect(wqDetails).toBe('导出格式: Markdown 文档 · 数量: 0')

    const roleDetails = formatAuditDetails({
      old_role: 'teacher',
      new_role: 'admin',
      fields: ['name', 'status']
    })
    expect(roleDetails).toContain('原角色: 任课教师')
    expect(roleDetails).toContain('新角色: 管理员')
    expect(roleDetails).toContain('修改字段: 姓名、状态')
  })
})
