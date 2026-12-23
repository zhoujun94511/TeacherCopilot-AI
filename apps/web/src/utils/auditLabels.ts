import { t } from '@/i18n'
import { localizeAuditDetailValue, localizePlatform } from '@/utils/displayLabels'

export const AUDIT_ACTION_KEYS = [
  'auth.login',
  'auth.qr_login',
  'auth.logout',
  'class.create',
  'class.update',
  'class.archive',
  'student.create',
  'student.update',
  'student.delete',
  'student.import_roster',
  'student.export_roster',
  'student.report_card_share',
  'attendance.submit',
  'attendance.export',
  'leave.approve',
  'leave.reject',
  'points.add',
  'points.batch_add',
  'points.void',
  'points.export',
  'grade.export_scores',
  'grade.delete_exam',
  'evaluation.export',
  'wrong_questions.export',
  'wrong_questions.generate_practice',
  'homework.remind',
  'ai.adopt_grading',
  'ai.batch_adopt_grading',
  'ai.apply_create_homework',
  'ai.apply_create_resource',
  'ai.apply_create_communication',
  'ai.apply_evaluation_comment',
  'ai.apply_student_note',
  'sync.resolve_conflict',
  'security.aes_whitelist_update'
] as const

export const AUDIT_ENTITY_KEYS = [
  'class',
  'student',
  'student_guardian',
  'attendance_session',
  'attendance_record',
  'leave_request',
  'point_record',
  'homework',
  'teaching_resource',
  'communication_record',
  'evaluation_record',
  'exam',
  'score',
  'ai_task',
  'sync_conflict',
  'workspace',
  'aes_policy'
] as const

export function localizeConflictType(type: string): string {
  const map: Record<string, string> = {
    SESSION_LOCKED: t('pages.sync_conflicts_session_locked'),
    ENTITY_DELETED: t('pages.sync_conflicts_entity_deleted'),
    VERSION_CONFLICT: t('pages.sync_conflicts_version_conflict')
  }
  return map[type] ?? type
}

export function localizeAuditAction(action: string): string {
  const map: Record<string, string> = {
    'auth.register': t('pages.sync_conflicts_register'),
    'auth.login': t('pages.sync_conflicts_sign_in'),
    'auth.qr_login': t('audit.qrLogin'),
    'auth.refresh': t('pages.sync_conflicts_refresh_session'),
    'auth.logout': t('pages.sync_conflicts_sign_out'),
    'auth.change_password': t('pages.sync_conflicts_change_password'),
    'workspace.create': t('pages.sync_conflicts_create_workspace'),
    'workspace.member_add': t('pages.settings_add_member'),
    'workspace.member_role_update': t('pages.sync_conflicts_update_member_role'),
    'workspace.member_remove': t('pages.sync_conflicts_remove_member'),
    'class.create': t('pages.sync_conflicts_create_class'),
    'class.update': t('audit.classUpdate'),
    'class.archive': t('audit.classArchive'),
    'class.member_assign': t('pages.sync_conflicts_assign_class_permission'),
    'class.member_remove': t('pages.sync_conflicts_remove_class_permission'),
    'student.create': t('pages.classes_students_add_student'),
    'student.update': t('audit.studentUpdate'),
    'student.delete': t('pages.sync_conflicts_delete_student'),
    'student.import_roster': t('pages.sync_conflicts_import_roster'),
    'student.export_roster': t('audit.studentExportRoster'),
    'student.guardian_create': t('audit.guardianCreate'),
    'student.guardian_update': t('audit.guardianUpdate'),
    'student.guardian_delete': t('audit.guardianDelete'),
    'student.report_card_share': t('audit.reportCardShare'),
    'attendance.submit': t('pages.sync_conflicts_submit_attendance'),
    'attendance.export': t('audit.attendanceExport'),
    'leave.approve': t('pages.sync_conflicts_approve_leave'),
    'leave.reject': t('pages.sync_conflicts_reject_leave'),
    'points.add': t('pages.points_record_points'),
    'points.batch_add': t('audit.pointsBatchAdd'),
    'points.void': t('pages.sync_conflicts_void_points'),
    'points.export': t('audit.pointsExport'),
    'grade.export_scores': t('audit.gradeExportScores'),
    'grade.delete_exam': t('audit.gradeDeleteExam'),
    'evaluation.export': t('audit.evaluationExport'),
    'wrong_questions.export': t('audit.wrongQuestionsExport'),
    'wrong_questions.generate_practice': t('audit.wrongQuestionsGeneratePractice'),
    'ai.adopt_grading': t('pages.sync_conflicts_adopt_ai_grading'),
    'ai.batch_adopt_grading': t('pages.sync_conflicts_batch_adopt_grading'),
    'ai.apply_create_homework': t('audit.aiApplyCreateHomework'),
    'ai.apply_create_resource': t('audit.aiApplyCreateResource'),
    'ai.apply_create_communication': t('audit.aiApplyCreateCommunication'),
    'ai.apply_evaluation_comment': t('audit.aiApplyEvaluationComment'),
    'ai.apply_student_note': t('audit.aiApplyStudentNote'),
    'homework.remind': t('pages.sync_conflicts_send_homework_reminder'),
    'sync.resolve_conflict': t('pages.sync_conflicts_resolve_sync_conflict'),
    'security.aes_whitelist_update': t('securityAes.title')
  }
  return map[action] ?? action
}

export function localizeAuditEntityType(type: string): string {
  const map: Record<string, string> = {
    user: t('pages.sync_conflicts_user'),
    device: t('pages.sync_conflicts_device'),
    refresh_token: t('pages.sync_conflicts_session_token'),
    workspace: t('pages.sync_conflicts_workspace'),
    workspace_member: t('pages.sync_conflicts_workspace_member'),
    class: t('pages.sync_conflicts_class'),
    classroom: t('pages.sync_conflicts_class'),
    class_member: t('pages.sync_conflicts_class_member'),
    student: t('pages.grades_student'),
    student_guardian: t('audit.entityStudentGuardian'),
    attendance_session: t('pages.sync_conflicts_attendance_session'),
    attendance_record: t('pages.sync_conflicts_attendance_record'),
    leave_request: t('pages.sync_conflicts_leave_request'),
    point_record: t('pages.sync_conflicts_points_entry'),
    homework: t('pages.sync_conflicts_homework'),
    teaching_resource: t('audit.entityTeachingResource'),
    communication_record: t('audit.entityCommunicationRecord'),
    evaluation_record: t('audit.entityEvaluationRecord'),
    recitation_task: t('audit.entityRecitationTask'),
    recitation_record: t('audit.entityRecitationRecord'),
    exam: t('audit.entityExam'),
    score: t('audit.entityScore'),
    ai_task: t('pages.sync_conflicts_ai_task'),
    sync_conflict: t('pages.sync_conflicts_sync_conflict'),
    aes_policy: t('audit.entityAesPolicy')
  }
  return map[type] ?? type
}

export function localizeConflictField(key: string): string {
  const map: Record<string, string> = {
    status: t('ux.conflictFieldStatus'),
    remark: t('ux.conflictFieldRemark'),
    note: t('ux.conflictFieldNote'),
    reason: t('ux.conflictFieldReason'),
    score: t('ux.conflictFieldScore'),
    delta: t('ux.conflictFieldDelta'),
    name: t('ux.conflictFieldName'),
    student: t('pages.grades_student'),
    student_name: t('ux.conflictFieldStudentName'),
    student_id: t('ux.conflictFieldStudentId'),
    teacher_note: t('ux.conflictFieldTeacherNote'),
    teacher_comment: t('ux.conflictFieldTeacherComment'),
    title: t('ux.conflictFieldTitle'),
    subject: t('ux.conflictFieldSubject'),
    content: t('ux.conflictFieldContent'),
    session_date: t('ux.conflictFieldSessionDate'),
    period_label: t('ux.conflictFieldPeriodLabel'),
    leave_type: t('ux.conflictFieldLeaveType'),
    start_at: t('ux.conflictFieldStartAt'),
    end_at: t('ux.conflictFieldEndAt'),
    updated_at: t('ux.conflictFieldUpdatedAt'),
    version: t('ux.conflictFieldVersion'),
    feedback: t('ux.conflictFieldFeedback'),
    is_voided: t('ux.conflictFieldIsVoided'),
    group_name: t('ux.conflictFieldGroupName'),
    student_no: t('pages.classes_students_student_id'),
    gender: t('pages.classes_students_gender'),
    phone: t('pages.student_profile_phone'),
    grade_level: t('pages.classes_students_grade_level')
  }
  return map[key] || key
}

function localizeFormatValue(raw: string): string {
  const lower = raw.trim().toLowerCase()
  if (lower === 'csv') return t('audit.valueFormatCsv')
  if (lower === 'xlsx' || lower === 'xls') return t('audit.valueFormatXlsx')
  if (lower === 'md' || lower === 'markdown') return t('audit.valueFormatMd')
  if (lower === 'pdf') return t('audit.valueFormatPdf')
  if (lower === 'json') return t('audit.valueFormatJson')
  return raw
}

function formatDetailValue(key: string, val: unknown): string {
  if (val === null || val === undefined || val === '') {
    if (key === 'term_label') return t('audit.allTerms')
    return '—'
  }
  if (key === 'format') return localizeFormatValue(String(val))
  if (key === 'via') return String(val) === 'qr_code' ? t('audit.valueViaQrCode') : String(val)
  if (key === 'approved_from_platform') return localizePlatform(String(val))
  if (key === 'old_role' || key === 'new_role') return localizeAuditDetailValue('role', val)
  if (key === 'resolution') return localizeAuditDetailValue('strategy', val)
  if (key === 'entity_type') return localizeAuditEntityType(String(val))
  if (key === 'fields' && Array.isArray(val)) {
    return val.map((item) => localizeConflictField(String(item))).join('、')
  }
  if (key === 'adopted_ids' && Array.isArray(val)) {
    return t('audit.valueItemCount', { count: val.length })
  }
  return localizeAuditDetailValue(key, val)
}

export function formatAuditDetails(details: Record<string, unknown> | null | undefined): string {
  if (!details || Object.keys(details).length === 0) return '—'
  const keyMap: Record<string, string> = {
    platform: t('pages.settings_platform'),
    device_name: t('pages.sync_conflicts_device'),
    username: t('pages.sync_conflicts_username'),
    role: t('pages.settings_role'),
    old_role: t('audit.detailOldRole'),
    new_role: t('audit.detailNewRole'),
    name: t('pages.settings_name'),
    title: t('audit.detailTitle'),
    filename: t('audit.detailFilename'),
    student_no: t('pages.classes_students_student_id'),
    imported: t('pages.sync_conflicts_imported'),
    count: t('pages.sync_conflicts_count'),
    created: t('audit.detailCreated'),
    updated: t('audit.detailUpdated'),
    skipped: t('audit.detailSkipped'),
    skipped_count: t('audit.detailSkipped'),
    adopted_count: t('audit.detailAdoptedCount'),
    adopted_ids: t('audit.detailAdoptedIds'),
    unsubmitted_count: t('audit.detailUnsubmittedCount'),
    question_count: t('audit.detailQuestionCount'),
    score: t('pages.grades_score'),
    total_score: t('pages.sync_conflicts_total_score'),
    delta: t('pages.sync_conflicts_delta'),
    reason: t('pages.student_profile_reason_2'),
    void_reason: t('audit.detailVoidReason'),
    strategy: t('pages.sync_conflicts_strategy'),
    resolution: t('audit.detailResolution'),
    status: t('pages.student_profile_status'),
    note: t('pages.attendance_leave_note'),
    format: t('audit.detailFormat'),
    term_label: t('audit.detailTermLabel'),
    expires_in_hours: t('audit.detailExpiresInHours'),
    has_passcode: t('audit.detailHasPasscode'),
    fields: t('audit.detailFields'),
    via: t('audit.detailVia'),
    approved_from_platform: t('audit.detailApprovedFromPlatform'),
    approved_from_device_id: t('audit.detailApprovedFromDevice'),
    entity_type: t('audit.detailEntityType'),
    entity_id: t('audit.detailEntityId'),
    entity_version: t('audit.detailEntityVersion'),
    class_id: t('audit.detailClassId'),
    student_id: t('audit.detailStudentId'),
    user_id: t('audit.detailUserId'),
    target_user_id: t('audit.detailTargetUserId'),
    conversation_id: t('audit.detailConversationId'),
    whitelist_count: t('audit.detailWhitelistCount'),
    encrypted_count: t('audit.detailEncryptedCount'),
    enforce_required: t('audit.detailEnforceRequired'),
    enabled: t('audit.detailEnabled')
  }
  const hiddenIdKeys = new Set(['class_id', 'student_id', 'user_id', 'target_user_id', 'conversation_id', 'entity_id', 'approved_from_device_id'])
  const entries = Object.entries(details).filter(([k, v]) => {
    if (v === null || v === undefined || v === '') {
      return k === 'term_label'
    }
    if (hiddenIdKeys.has(k) && Object.keys(details).length > 1) return false
    return true
  })
  if (entries.length === 0) return '—'
  return entries
    .map(([k, v]) => `${keyMap[k] ?? localizeConflictField(k)}: ${formatDetailValue(k, v)}`)
    .join(' · ')
}
