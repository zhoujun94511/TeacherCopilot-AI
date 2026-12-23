import { httpClient, type ApiEnvelope } from '@/api/client/http'

export interface TodayScheduleItem {
  id: string
  class_id: string
  class_name: string
  period: number
  subject: string
  teacher_name: string | null
  room: string | null
}

export interface PendingLeaveSummaryItem {
  id: string
  class_id: string
  class_name: string
  student_name: string
  leave_type: string
  reason: string
  start_at: string
  end_at: string
}

export interface DashboardSummary {
  class_count: number
  student_count: number
  today_attendance_sessions: number
  pending_leaves: number
  exam_count: number
  pending_ai_review_count?: number
  today_schedules?: TodayScheduleItem[]
  recent_pending_leaves?: PendingLeaveSummaryItem[]
  caller_role?: string
}

export interface ClassMemberItem {
  id: string
  class_id: string
  user_id: string
  username: string
  display_name: string
  email: string
  role: 'homeroom_teacher' | 'subject_teacher' | 'viewer'
  can_approve_leave: boolean
  created_at: string
}

export interface AuditLogItem {
  id: string
  action: string
  entity_type: string
  entity_id: string | null
  actor_id: string | null
  actor_name: string
  details: Record<string, unknown> | null
  request_id: string | null
  created_at: string
}

export interface ClassItem {
  id: string
  workspace_id: string
  name: string
  grade_level: string | null
  enrollment_year: number | null
  seat_columns: number
  status: string
  version: number
}

export interface StudentItem {
  id: string
  class_id: string
  student_no: string | null
  name: string
  gender: string | null
  birth_date: string | null
  group_name: string | null
  is_special_attention: boolean
  special_tags?: string[]
  teacher_note: string | null
  status: string
  version: number
}

export interface GuardianItem {
  id: string
  student_id?: string
  name: string
  relation: string
  phone: string | null
  wechat: string | null
  address: string | null
  is_primary: boolean
}

export type AttendanceStatus = 'present' | 'absent' | 'late' | 'leave' | 'early_leave'

export interface AttendanceSessionItem {
  id: string
  class_id: string
  session_date: string
  period_label: string
  status: string
  submitted_at: string | null
  version: number
}

export interface AttendanceRecordItem {
  id: string
  student_id: string
  student_name: string
  student_no: string | null
  status: AttendanceStatus
  leave_request_id: string | null
  remark: string | null
  version: number
}

export interface AttendanceRecordEventItem {
  id: string
  previous_status?: string | null
  old_status?: string | null
  new_status?: string | null
  from_status?: string | null
  to_status?: string | null
  status?: string | null
  remark?: string | null
  actor_name?: string | null
  operator_name?: string | null
  reason?: string | null
  created_at: string
}

export interface HomeworkStatsData {
  total: number
  completed: number
  pending: number
  completion_rate: number
  total_students?: number
  submitted_count?: number
  missing_count?: number
}

export interface LeaveItem {
  id: string
  student_id: string
  student_name: string | null
  leave_type: string
  start_at: string
  end_at: string
  reason: string
  status: string
}

export interface PointRuleItem {
  id: string
  class_id: string | null
  name: string
  category: string
  default_delta: number
  is_active?: boolean
}

export interface PointRecordItem {
  id: string
  student_id: string
  student_name: string
  delta: number
  reason: string
  is_voided: boolean
  void_reason: string | null
  recorded_at: string
}

export interface LeaderboardItem {
  student_id: string
  student_name: string
  student_no: string | null
  total_points: number
}

export type RecitationStatus = 'pending' | 'passed' | 'needs_retry'

export interface RecitationTaskItem {
  id: string
  title: string
  subject: string
  content: string | null
}

export interface RecitationRecordItem {
  id: string
  student_id: string
  student_name: string
  student_no: string | null
  status: RecitationStatus
  remark: string | null
  completed_at: string | null
}

export interface ExamItem {
  id: string
  title: string
  subject: string
  exam_date: string
  full_score: number
  pass_score: number
  excellent_score: number
}

export interface ExamSummaryData {
  exam: { id: string; title: string; full_score: number }
  stats: {
    count: number
    average: number
    highest: number
    lowest: number
    pass_rate: number
    excellent_rate: number
  }
  items: { student_id: string; student_name: string; student_no: string | null; score: number; comment: string | null }[]
}

export interface StudentProfileData {
  student: StudentItem
  guardians: GuardianItem[]
  attendance_summary: Record<AttendanceStatus, number>
  leaves: { id: string; leave_type: string; status: string; reason: string; start_at: string; end_at: string }[]
  points_total: number
  point_records: { id: string; delta: number; reason: string; is_voided: boolean; created_at: string }[]
  score_trends: {
    exam_id: string
    exam_title: string
    exam_date: string | null
    score: number | null
    full_score: number
    is_absent: boolean
  }[]
  communications: { id: string; channel: string; content: string; outcome: string | null; communicated_at: string }[]
}

export const coreBusinessApi = {
  async getDashboardSummary(classId?: string, signal?: AbortSignal): Promise<DashboardSummary> {
    const r = await httpClient.get<ApiEnvelope<DashboardSummary>>('/dashboard/summary', {
      params: classId ? { class_id: classId } : undefined,
      ...(signal ? { signal } : {})
    })
    return r.data.data
  },
  async listClasses(signal?: AbortSignal): Promise<ClassItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: ClassItem[] }>>(
      '/classes',
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createClass(payload: { name: string; grade_level?: string; enrollment_year?: number }): Promise<ClassItem> {
    const r = await httpClient.post<ApiEnvelope<ClassItem>>('/classes', payload)
    return r.data.data
  },
  async updateClass(classId: string, payload: { name?: string; grade_level?: string | null }): Promise<ClassItem> {
    const r = await httpClient.patch<ApiEnvelope<ClassItem>>(`/classes/${classId}`, payload)
    return r.data.data
  },
  async archiveClass(classId: string): Promise<void> {
    await httpClient.delete(`/classes/${classId}`)
  },
  async listStudents(classId: string, signal?: AbortSignal): Promise<StudentItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: StudentItem[] }>>(
      `/classes/${classId}/students`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createStudent(
    classId: string,
    payload: {
      name: string
      student_no?: string
      gender?: string | null
      birth_date?: string | null
      group_name?: string
      is_special_attention?: boolean
      special_tags?: string[]
      teacher_note?: string
    }
  ): Promise<StudentItem> {
    const r = await httpClient.post<ApiEnvelope<StudentItem>>(`/classes/${classId}/students`, payload)
    return r.data.data
  },
  async updateStudent(
    studentId: string,
    payload: {
      name?: string
      student_no?: string | null
      gender?: string | null
      birth_date?: string | null
      class_id?: string
      group_name?: string | null
      is_special_attention?: boolean
      special_tags?: string[]
      teacher_note?: string | null
      status?: string
    }
  ): Promise<StudentItem> {
    const r = await httpClient.patch<ApiEnvelope<StudentItem>>(`/students/${studentId}`, payload)
    return r.data.data
  },
  async addGuardian(
    studentId: string,
    payload: { name: string; relation: string; phone?: string; wechat?: string; address?: string; is_primary?: boolean }
  ): Promise<GuardianItem> {
    const r = await httpClient.post<ApiEnvelope<GuardianItem>>(`/students/${studentId}/guardians`, payload)
    return r.data.data
  },
  async updateGuardian(
    guardianId: string,
    payload: { name?: string; relation?: string; phone?: string | null; wechat?: string | null; address?: string | null; is_primary?: boolean }
  ): Promise<GuardianItem> {
    const r = await httpClient.patch<ApiEnvelope<GuardianItem>>(`/guardians/${guardianId}`, payload)
    return r.data.data
  },
  async deleteGuardian(guardianId: string): Promise<void> {
    await httpClient.delete(`/guardians/${guardianId}`)
  },
  async deleteStudent(studentId: string): Promise<void> {
    await httpClient.delete(`/students/${studentId}`)
  },
  async getStudentProfile(studentId: string, signal?: AbortSignal): Promise<StudentProfileData> {
    const r = await httpClient.get<ApiEnvelope<StudentProfileData>>(
      `/students/${studentId}/profile`,
      signal ? { signal } : undefined
    )
    return r.data.data
  },
  async listAttendanceSessions(classId: string, signal?: AbortSignal): Promise<AttendanceSessionItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: AttendanceSessionItem[] }>>(
      `/classes/${classId}/attendance/sessions`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createAttendanceSession(
    classId: string,
    payload: { session_date: string; period_label: string }
  ): Promise<AttendanceSessionItem> {
    const r = await httpClient.post<ApiEnvelope<AttendanceSessionItem>>(
      `/classes/${classId}/attendance/sessions`,
      payload
    )
    return r.data.data
  },
  async listAttendanceRecords(sessionId: string, signal?: AbortSignal): Promise<AttendanceRecordItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: AttendanceRecordItem[] }>>(
      `/attendance/sessions/${sessionId}/records`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async saveAttendanceRecords(
    sessionId: string,
    records: { student_id: string; status: AttendanceStatus; remark?: string | null }[]
  ): Promise<void> {
    await httpClient.put(`/attendance/sessions/${sessionId}/records`, { records })
  },
  async submitAttendanceSession(sessionId: string): Promise<void> {
    await httpClient.post(`/attendance/sessions/${sessionId}/submit`)
  },
  async listAttendanceRecordEvents(recordId: string, signal?: AbortSignal): Promise<AttendanceRecordEventItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: AttendanceRecordEventItem[] }>>(
      `/attendance/records/${recordId}/events`,
      signal ? { signal } : undefined
    )
    return r.data.data.items || []
  },
  async listLeaves(classId: string, signal?: AbortSignal): Promise<LeaveItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: LeaveItem[] }>>(
      `/classes/${classId}/leaves`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createLeave(
    classId: string,
    payload: { student_id: string; leave_type: string; start_at: string; end_at: string; reason: string }
  ): Promise<LeaveItem> {
    const r = await httpClient.post<ApiEnvelope<LeaveItem>>(`/classes/${classId}/leaves`, payload)
    return r.data.data
  },
  async approveLeave(leaveId: string): Promise<void> {
    await httpClient.post(`/leaves/${leaveId}/approve`)
  },
  async rejectLeave(leaveId: string, reason = ''): Promise<void> {
    await httpClient.post(`/leaves/${leaveId}/reject`, { reason })
  },
  async returnLeave(leaveId: string): Promise<void> {
    await httpClient.post(`/leaves/${leaveId}/return`)
  },
  async listClassMembers(classId: string, signal?: AbortSignal): Promise<ClassMemberItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: ClassMemberItem[] }>>(
      `/classes/${classId}/members`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async assignClassMember(
    classId: string,
    payload: { user_id: string; role: 'homeroom_teacher' | 'subject_teacher' | 'viewer'; can_approve_leave?: boolean }
  ): Promise<void> {
    await httpClient.post(`/classes/${classId}/members`, payload)
  },
  async removeClassMember(classId: string, memberId: string): Promise<void> {
    await httpClient.delete(`/classes/${classId}/members/${memberId}`)
  },
  async listAuditLogs(
    params?: { page?: number; page_size?: number; action?: string; entity_type?: string },
    signal?: AbortSignal
  ): Promise<{
    items: AuditLogItem[]
    total: number
    page: number
    page_size: number
  }> {
    const r = await httpClient.get<
      ApiEnvelope<{ items: AuditLogItem[]; total: number; page: number; page_size: number }>
    >('/audit-logs', { params, ...(signal ? { signal } : {}) })
    return r.data.data
  },
  async remindHomework(homeworkId: string): Promise<{
    homework_id: string
    unsubmitted_count: number
    unsubmitted_students: { id: string; student_no: string; name: string }[]
    draft_notice: string
  }> {
    const r = await httpClient.post<
      ApiEnvelope<{
        homework_id: string
        unsubmitted_count: number
        unsubmitted_students: { id: string; student_no: string; name: string }[]
        draft_notice: string
      }>
    >(`/homeworks/${homeworkId}/remind`, {})
    return r.data.data
  },
  async listPointRules(classId?: string, includeInactive?: boolean, signal?: AbortSignal): Promise<PointRuleItem[]> {
    const params: Record<string, boolean> = {}
    if (includeInactive) params.include_inactive = true
    const r = await httpClient.get<ApiEnvelope<{ items: PointRuleItem[] }>>('/point-rules', {
      ...(Object.keys(params).length > 0 ? { params } : {}),
      ...(signal ? { signal } : {})
    })
    const items = r.data.data.items
    if (!classId) return items
    return items.filter((rule) => !rule.class_id || rule.class_id === classId)
  },
  async createPointRule(payload: {
    class_id?: string | null
    name: string
    category?: string
    default_delta: number
  }): Promise<{ id: string; name: string; default_delta: number }> {
    const r = await httpClient.post<ApiEnvelope<{ id: string; name: string; default_delta: number }>>(
      '/point-rules',
      payload
    )
    return r.data.data
  },
  async updatePointRule(
    ruleId: string,
    payload: { name?: string; default_delta?: number; is_active?: boolean }
  ): Promise<void> {
    await httpClient.patch(`/point-rules/${ruleId}`, payload)
  },
  async deletePointRule(ruleId: string): Promise<void> {
    await httpClient.delete(`/point-rules/${ruleId}`)
  },
  async batchAddPoints(
    classId: string,
    payload: { student_ids: string[]; rule_id?: string | null; delta: number; reason: string }
  ): Promise<{ created: number; ids?: string[] }> {
    const r = await httpClient.post<ApiEnvelope<{ created: number; ids?: string[] }>>(
      `/classes/${classId}/points/batch`,
      payload
    )
    return r.data.data || { created: 0 }
  },
  async listPoints(classId: string, signal?: AbortSignal): Promise<PointRecordItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: PointRecordItem[] }>>(
      `/classes/${classId}/points`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async addPoint(
    classId: string,
    payload: { student_id: string; delta: number; reason: string; rule_id?: string | null }
  ): Promise<void> {
    await httpClient.post(`/classes/${classId}/points`, payload)
  },
  async voidPoint(recordId: string, voidReason: string): Promise<void> {
    await httpClient.post(`/points/${recordId}/void`, { void_reason: voidReason })
  },
  async getLeaderboard(classId: string, signal?: AbortSignal): Promise<LeaderboardItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: LeaderboardItem[] }>>(
      `/classes/${classId}/points/leaderboard`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async listExams(classId: string, signal?: AbortSignal): Promise<ExamItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: ExamItem[] }>>(
      `/classes/${classId}/exams`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createExam(
    classId: string,
    payload: {
      title: string
      subject: string
      exam_date: string
      full_score?: number
      pass_score?: number
      excellent_score?: number
    }
  ): Promise<ExamItem> {
    const r = await httpClient.post<ApiEnvelope<ExamItem>>(`/classes/${classId}/exams`, payload)
    return r.data.data
  },
  async updateExam(
    examId: string,
    payload: {
      title?: string
      subject?: string
      exam_date?: string
      full_score?: number
      pass_score?: number
      excellent_score?: number
    }
  ): Promise<ExamItem> {
    const r = await httpClient.patch<ApiEnvelope<ExamItem>>(`/exams/${examId}`, payload)
    return r.data.data
  },
  async deleteExam(examId: string): Promise<void> {
    await httpClient.delete(`/exams/${examId}`)
  },
  async listRecitations(classId: string, signal?: AbortSignal): Promise<RecitationTaskItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: RecitationTaskItem[] }>>(
      `/classes/${classId}/recitations`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async createRecitation(
    classId: string,
    payload: { title: string; subject: string; content?: string | null }
  ): Promise<{ id: string; title: string }> {
    const r = await httpClient.post<ApiEnvelope<{ id: string; title: string }>>(`/classes/${classId}/recitations`, payload)
    return r.data.data
  },
  async listRecitationRecords(taskId: string, signal?: AbortSignal): Promise<RecitationRecordItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: RecitationRecordItem[] }>>(
      `/recitations/${taskId}/records`,
      signal ? { signal } : undefined
    )
    return r.data.data.items
  },
  async updateRecitationRecord(
    taskId: string,
    payload: { student_id: string; status: RecitationStatus; remark?: string | null }
  ): Promise<{ status: RecitationStatus }> {
    const r = await httpClient.put<ApiEnvelope<{ status: RecitationStatus }>>(`/recitations/${taskId}/record`, payload)
    return r.data.data
  },
  async saveExamScores(
    examId: string,
    scores: { student_id: string; score: number; comment?: string }[]
  ): Promise<void> {
    await httpClient.put(`/exams/${examId}/scores`, { scores })
  },
  async getExamSummary(examId: string, signal?: AbortSignal): Promise<ExamSummaryData> {
    const r = await httpClient.get<ApiEnvelope<ExamSummaryData>>(
      `/exams/${examId}/summary`,
      signal ? { signal } : undefined
    )
    return r.data.data
  },
  async listWrongQuestions(
    classId: string,
    params?: { exam_id?: string; student_id?: string },
    signal?: AbortSignal
  ): Promise<{
    total_wrong_entries: number
    items: {
      exam_id: string | null
      exam_title: string
      subject: string
      question_no: string
      full_score: number
      wrong_count: number
      avg_score: number
      score_rate: number
      standard_answer: string
      sample_reasons: string[]
      students: string[]
    }[]
  }> {
    const r = await httpClient.get<
      ApiEnvelope<{
        total_wrong_entries: number
        items: {
          exam_id: string | null
          exam_title: string
          subject: string
          question_no: string
          full_score: number
          wrong_count: number
          avg_score: number
          score_rate: number
          standard_answer: string
          sample_reasons: string[]
          students: string[]
        }[]
      }>
    >(`/classes/${classId}/wrong-questions`, { params, ...(signal ? { signal } : {}) })
    return r.data.data
  },
  async generateWrongQuestionPractice(
    classId: string,
    payload: { exam_id?: string; student_id?: string; question_nos?: string[]; title?: string; subject?: string }
  ): Promise<{ homework_id: string; title: string; question_count: number }> {
    const r = await httpClient.post<ApiEnvelope<{ homework_id: string; title: string; question_count: number }>>(
      `/classes/${classId}/wrong-questions/generate-practice`,
      payload
    )
    return r.data.data
  },
  async getHomeworkStats(homeworkId: string, signal?: AbortSignal): Promise<HomeworkStatsData> {
    const r = await httpClient.get<ApiEnvelope<HomeworkStatsData>>(
      `/homeworks/${homeworkId}/stats`,
      signal ? { signal } : undefined
    )
    return r.data.data
  },
  async updateHomework(
    homeworkId: string,
    payload: { title?: string; subject?: string; content?: string | null; status?: string; due_at?: string | null }
  ): Promise<void> {
    await httpClient.patch(`/homeworks/${homeworkId}`, payload)
  },
  async deleteHomework(homeworkId: string): Promise<void> {
    await httpClient.delete(`/homeworks/${homeworkId}`)
  },
  async updateFollowupStatus(followupId: string, status: 'done' | 'pending'): Promise<void> {
    await httpClient.patch(`/communications/followups/${followupId}`, { status })
  }
}
