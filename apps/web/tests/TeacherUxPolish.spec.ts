import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { httpClient } from '@/api/client/http'
import { coreBusinessApi } from '@/api/modules/coreBusiness'
import { setLocale } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import { localizeOcrError } from '@/utils/displayLabels'
import { getLastSubject, saveLastSubject } from '@/utils/lastSubject'
import PointsView from '@/views/points/PointsView.vue'
import GradingQueueTable from '@/components/business/ai/GradingQueueTable.vue'
import AiChatApplyDialogs from '@/components/business/ai/AiChatApplyDialogs.vue'
import DashboardView from '@/views/dashboard/DashboardView.vue'
import EvaluationView from '@/views/evaluation/EvaluationView.vue'
import AttendanceLeaveView from '@/views/attendance/AttendanceLeaveView.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ path: '/dashboard', query: {} })
}))

describe('Teacher UX Polish (W-UX-1 through W-UX-8)', () => {
  const store = new Map<string, string>()

  beforeEach(() => {
    store.clear()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v)
      },
      removeItem: (k: string) => {
        store.delete(k)
      }
    })
    setActivePinia(createPinia())
    setLocale('zh-CN')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('[W-UX-1] PointsView records points in 1 click from quick-award rule chip once student is selected', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      { id: 'c1', workspace_id: 'w1', name: '三年级1班', grade_level: '三年级', enrollment_year: 2026, seat_columns: 6, status: 'active', version: 1 }
    ]
    classroom.activeClassId = 'c1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([
      {
        id: 's1', class_id: 'c1', name: '张小明', student_no: '01', gender: 'male',
        birth_date: null, group_name: null, is_special_attention: false,
        status: 'active', teacher_note: null, version: 1
      }
    ])
    vi.spyOn(coreBusinessApi, 'listPoints').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'getLeaderboard').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listPointRules').mockResolvedValue([
      { id: 'r1', class_id: 'c1', name: '积极发言', category: 'general', default_delta: 2, is_active: true }
    ])
    const addSpy = vi.spyOn(coreBusinessApi, 'addPoint').mockResolvedValue(undefined)

    const wrapper = mount(PointsView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const vm = wrapper.vm as unknown as { form: { student_id: string } }
    vm.form.student_id = 's1'
    const chip = wrapper.find('.quick-rule-chip')
    expect(chip.exists()).toBe(true)
    await chip.trigger('click')
    await flushPromises()

    expect(addSpy).toHaveBeenCalledWith('c1', {
      student_id: 's1',
      rule_id: 'r1',
      delta: 2,
      reason: '积极发言'
    })
  })

  it('[W-UX-2] GradingQueueTable filters tasks by exam/homework title', async () => {
    const wrapper = mount(GradingQueueTable, {
      props: {
        tasks: [
          {
            id: 't1', class_id: 'c1', task_type: 'exam_grading', source_type: 'exam', status: 'review_required',
            triage_tier: 'green', model_name: 'qwen', student_name: '张三', exam_title: '期中测验',
            homework_title: null, total_score: 95, full_score: 100, low_confidence_count: 0,
            error_message: null, adopted_at: null, created_at: '2026-04-01T08:00:00Z'
          },
          {
            id: 't2', class_id: 'c1', task_type: 'exam_grading', source_type: 'exam', status: 'review_required',
            triage_tier: 'green', model_name: 'qwen', student_name: '李四', exam_title: '期末测验',
            homework_title: null, total_score: 90, full_score: 100, low_confidence_count: 0,
            error_message: null, adopted_at: null, created_at: '2026-04-01T09:00:00Z'
          }
        ],
        classes: [],
        activeClassId: 'c1',
        studentsByClass: {},
        fallbackStudents: [],
        batchAdopting: false,
        assigningTaskId: null,
        actingTaskId: null
      },
      global: { plugins: [ElementPlus] }
    })
    await flushPromises()
    const vm = wrapper.vm as unknown as { sourceFilter: string; filteredTasks: Array<{ id: string }> }
    expect(vm.filteredTasks).toHaveLength(2)
    vm.sourceFilter = '期中测验'
    await flushPromises()
    expect(vm.filteredTasks.map((x) => x.id)).toEqual(['t1'])
  })

  it('[W-UX-3] AttendanceLeaveView shows historical alert for past date and offers Start Today Roll Call CTA', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      { id: 'c1', workspace_id: 'w1', name: 'Class 1', grade_level: null, enrollment_year: null, seat_columns: 6, status: 'active', version: 1 }
    ]
    classroom.activeClassId = 'c1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listAttendanceSessions').mockResolvedValue([
      { id: 's-old', class_id: 'c1', session_date: '2020-01-01', period_label: '早读', status: 'submitted', submitted_at: null, version: 1 }
    ])
    vi.spyOn(coreBusinessApi, 'listAttendanceRecords').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listLeaves').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([])

    const wrapper = mount(AttendanceLeaveView, {
      global: { plugins: [ElementPlus], stubs: { AttendanceRecordHistoryPopover: true } }
    })
    await flushPromises()
    expect(wrapper.text()).toContain('开始今日点名')
    expect(wrapper.text()).toContain('2020-01-01')
  })

  it('[W-UX-4] AiChatApplyDialogs always opens editable preview dialog even when student is pre-selected and supports evaluation comment target', async () => {
    const postSpy = vi.spyOn(httpClient, 'post').mockResolvedValue({ data: { code: 'OK', data: {} } } as never)
    const wrapper = mount(AiChatApplyDialogs, {
      props: {
        activeConvId: 'conv-1',
        activeClassId: 'c1',
        students: [
          {
            id: 'stu-1', class_id: 'c1', name: '王小红', student_no: '02', gender: 'female',
            birth_date: null, group_name: null, is_special_attention: false,
            status: 'active', teacher_note: null, version: 1
          }
        ],
        selectedStudentId: 'stu-1'
      },
      global: { plugins: [ElementPlus] }
    })

    const vm = wrapper.vm as unknown as {
      triggerApplyStudentNote: (m: { id: string; role: string; content: string; provider_type: null; model_name: null }) => void
      noteDialogVisible: boolean
      noteDraft: { actionType: string; content: string; termLabel: string }
      confirmApplyStudentNote: () => void
    }

    vm.triggerApplyStudentNote({ id: 'm1', role: 'assistant', content: '表现优秀', provider_type: null, model_name: null })
    expect(postSpy).not.toHaveBeenCalled()
    expect(vm.noteDialogVisible).toBe(true)

    vm.noteDraft.actionType = 'update_evaluation_comment'
    vm.noteDraft.content = '本学期表现稳步提升。'
    vm.confirmApplyStudentNote()
    await flushPromises()

    expect(postSpy).toHaveBeenCalledWith(
      '/ai/conversations/conv-1/apply-action',
      expect.objectContaining({
        action_type: 'update_evaluation_comment',
        student_id: 'stu-1',
        content: '本学期表现稳步提升。'
      })
    )
  })

  it('[W-UX-4 & W-UX-5] DashboardView renders semantic button metric cards and prompts before rejecting leave', async () => {
    const classroom = useClassroomStore()
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'getDashboardSummary').mockResolvedValue({
      class_count: 2,
      student_count: 60,
      today_attendance_sessions: 1,
      pending_leaves: 1,
      exam_count: 3,
      pending_ai_review_count: 2,
      today_schedules: [],
      recent_pending_leaves: [],
      caller_role: 'owner'
    })
    const promptSpy = vi.spyOn(ElMessageBox, 'prompt').mockRejectedValue('cancel')
    const rejectSpy = vi.spyOn(coreBusinessApi, 'rejectLeave').mockResolvedValue(undefined)

    const wrapper = mount(DashboardView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    expect(wrapper.findAll('button.w02-metric-card')).toHaveLength(3)
    expect(wrapper.text()).toContain('教学工作概览')

    const vm = wrapper.vm as unknown as { onQuickRejectLeave: (id: string) => Promise<void> }
    await vm.onQuickRejectLeave('lv-1')
    expect(promptSpy).toHaveBeenCalled()
    expect(rejectSpy).not.toHaveBeenCalled()
  })

  it('[W-UX-5] EvaluationView normalizes legacy term labels and supports AI draft comment', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      { id: 'c1', workspace_id: 'w1', name: 'Class 1', grade_level: null, enrollment_year: null, seat_columns: 6, status: 'active', version: 1 }
    ]
    classroom.activeClassId = 'c1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([
      {
        id: 's1', class_id: 'c1', name: '陈明', student_no: '05', gender: 'male',
        birth_date: null, group_name: null, is_special_attention: false,
        status: 'active', teacher_note: null, version: 1
      }
    ])
    vi.spyOn(httpClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/evaluation-dimensions') {
        return { data: { code: 'OK', data: { items: [{ id: 'd1', name: '学业表现', weight: 1 }] } } } as never
      }
      return {
        data: {
          code: 'OK',
          data: {
            items: [
              {
                id: 'ev1',
                student_id: 's1',
                student_name: '陈明',
                student_no: '05',
                term_label: '2026-2027 第一学期',
                dimension_scores: { 学业表现: 95 },
                total_score: 95,
                final_grade: 'A',
                teacher_comment: '很棒',
                status: 'published'
              }
            ]
          }
        }
      } as never
    })
    vi.spyOn(httpClient, 'post').mockImplementation(async (url: string) => {
      if (url === '/ai/conversations') {
        return { data: { code: 'OK', data: { id: 'conv-eval' } } } as never
      }
      return { data: { code: 'OK', data: { reply: '陈明同学本学期勤奋好学，继续加油！' } } } as never
    })

    const wrapper = mount(EvaluationView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      availableTermOptions: Array<{ code: string; label: string }>
      evalForm: { student_id: string; teacher_comment: string }
      onAiDraftComment: () => Promise<void>
    }
    expect(vm.availableTermOptions.some((o) => o.code === '2026-2027 第一学期')).toBe(true)

    vm.evalForm.student_id = 's1'
    await vm.onAiDraftComment()
    await flushPromises()
    expect(vm.evalForm.teacher_comment).toBe('陈明同学本学期勤奋好学，继续加油！')
  })

  it('[W-UX-6 & W-UX-8] localizeOcrError sanitizes PADDLE_OCR_ENDPOINT in ZH/EN and lastSubject persists across calls', () => {
    setLocale('zh-CN')
    expect(localizeOcrError('PADDLE_OCR_ENDPOINT not set')).not.toContain('PADDLE_OCR_ENDPOINT')
    setLocale('en-US')
    expect(localizeOcrError('PADDLE_OCR_ENDPOINT not set')).not.toContain('PADDLE_OCR_ENDPOINT')

    saveLastSubject('语文')
    expect(getLastSubject()).toBe('语文')
  })
})
