import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ElementPlus from 'element-plus'
import { httpClient } from '@/api/client/http'
import { coreBusinessApi } from '@/api/modules/coreBusiness'
import { setLocale } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import HomeworkTabPanel from '@/components/business/teaching/HomeworkTabPanel.vue'
import SeatingChartPanel, { type SeatSlot } from '@/components/business/classes/SeatingChartPanel.vue'
import AttendanceRecordHistoryPopover from '@/components/business/attendance/AttendanceRecordHistoryPopover.vue'
import GradingQueueTable from '@/components/business/ai/GradingQueueTable.vue'
import GradingReviewDrawer from '@/components/business/ai/GradingReviewDrawer.vue'
import AiChatPanel from '@/components/business/ai/AiChatPanel.vue'
import PointsView from '@/views/points/PointsView.vue'
import GradesView from '@/views/grades/GradesView.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ query: {} })
}))

describe('Web regression fixes (P0-1 through P2-12)', () => {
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
    setLocale('en-US')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('[P0-1] HomeworkTabPanel renders completed/total from backend stats contract without undefined', async () => {
    vi.spyOn(coreBusinessApi, 'getHomeworkStats').mockResolvedValue({
      total: 32,
      completed: 24,
      pending: 8,
      completion_rate: 75
    })

    const wrapper = mount(HomeworkTabPanel, {
      props: {
        classId: 'cls-1',
        homeworks: [
          {
            id: 'hw-1',
            title: 'Algebra Sheet 1',
            subject: '数学',
            status: 'published',
            has_answer_ref: false
          }
        ],
        students: []
      },
      global: { plugins: [ElementPlus] }
    })

    await flushPromises()
    expect(wrapper.text()).toContain('24/32 (75%)')
    expect(wrapper.text()).not.toContain('undefined')
  })

  it('[P0-2] SeatingChartPanel resets selection & undo snapshot on class switch without OOB crash', async () => {
    const seatsA: SeatSlot[] = [
      { row: 0, col: 0, student_id: 's1', student_name: 'Alice' },
      { row: 0, col: 1, student_id: 's2', student_name: 'Bob' },
      { row: 0, col: 2, student_id: 's3', student_name: 'Cara' }
    ]
    const seatsB: SeatSlot[] = [{ row: 0, col: 0, student_id: 's9', student_name: 'Zoe' }]

    const wrapper = mount(SeatingChartPanel, {
      props: {
        classId: 'cls-a',
        className: 'Class A',
        students: [],
        seats: seatsA,
        seatColumns: 3,
        saving: false
      },
      global: { plugins: [ElementPlus] }
    })

    // Swap first two seats to create an undo snapshot, then select index 2
    const cells = wrapper.findAll('.seat-cell')
    await cells[0].trigger('click')
    await cells[1].trigger('click')
    await cells[2].trigger('click')
    expect(wrapper.find('.swap-banner').exists()).toBe(true)

    // Switch to smaller class B — must not crash and must clear selection & undo
    await wrapper.setProps({ classId: 'cls-b', className: 'Class B', seats: seatsB })
    await flushPromises()
    expect(wrapper.find('.swap-banner').exists()).toBe(false)
    const undoBtn = wrapper.findAll('button').find((b) => b.text().includes('Undo'))
    expect(undoBtn?.attributes('disabled')).toBeDefined()
  })

  it('[P1-3] AttendanceRecordHistoryPopover renders previous_status -> new_status transitions', async () => {
    vi.spyOn(coreBusinessApi, 'listAttendanceRecordEvents').mockResolvedValue([
      {
        id: 'ev-1',
        previous_status: 'absent',
        new_status: 'late',
        actor_name: 'Ms. Chen',
        created_at: '2026-04-01T08:15:00Z'
      }
    ])

    const wrapper = mount(AttendanceRecordHistoryPopover, {
      props: { recordId: 'rec-1' },
      global: {
        plugins: [ElementPlus],
        stubs: {
          'el-popover': {
            emits: ['show'],
            template: '<div><slot name="reference" /><slot /></div>',
            mounted() {
              this.$emit('show')
            }
          }
        }
      }
    })

    await flushPromises()
    expect(wrapper.text()).toContain('Absent → Late')
  })

  it('[P1-6 & P2-11] GradingQueueTable & GradingReviewDrawer show homework_title and saveDraft updates score + emits saved', async () => {
    const queueWrapper = mount(GradingQueueTable, {
      props: {
        tasks: [
          {
            id: 't-hw',
            class_id: 'cls-1',
            task_type: 'homework_grading',
            source_type: 'homework',
            status: 'review_required',
            model_name: 'gpt-4o',
            student_name: 'Alice',
            exam_title: null,
            homework_title: 'Chapter 3 Worksheet',
            total_score: 88,
            full_score: 100,
            low_confidence_count: 0,
            error_message: null,
            adopted_at: null,
            created_at: '2026-04-01T09:00:00Z'
          }
        ],
        classes: [],
        activeClassId: 'cls-1',
        studentsByClass: {},
        fallbackStudents: [],
        batchAdopting: false,
        assigningTaskId: null,
        actingTaskId: null
      },
      global: { plugins: [ElementPlus] }
    })
    await flushPromises()
    expect(queueWrapper.text()).toContain('Chapter 3 Worksheet')

    vi.spyOn(httpClient, 'get').mockResolvedValue({
      data: {
        code: 'OK',
        message: 'ok',
        data: {
          id: 't-hw',
          status: 'review_required',
          task_type: 'homework_grading',
          source_type: 'homework',
          model_name: 'gpt-4o',
          student_name: 'Alice',
          exam_title: null,
          homework_title: 'Chapter 3 Worksheet',
          file_id: null,
          answer_key: null,
          error_message: null,
          result: {
            total_score: 80,
            full_score: 100,
            overall_comment: 'Good',
            low_confidence_count: 0,
            partial_salvaged: false,
            raw_ai_output: {
              questions: [{ no: '1', score: 92, full_score: 100, confidence: 90, comment: 'Updated' }]
            },
            teacher_edited_output: null
          },
          logs: []
        }
      }
    } as never)
    const putSpy = vi.spyOn(httpClient, 'put').mockResolvedValue({ data: { code: 'OK', data: {} } } as never)

    const drawerWrapper = mount(GradingReviewDrawer, {
      props: { modelValue: false, taskId: 't-hw' },
      global: {
        plugins: [ElementPlus],
        stubs: {
          'el-drawer': {
            props: ['modelValue', 'title'],
            template: '<div class="drawer-stub"><h1>{{ title }}</h1><slot /></div>'
          }
        }
      }
    })
    await drawerWrapper.setProps({ modelValue: true })
    await flushPromises()

    expect(drawerWrapper.text()).toContain('Chapter 3 Worksheet')
    const saveDraftBtn = drawerWrapper.findAll('button').find((b) => b.text().includes('Save Draft'))
    expect(saveDraftBtn).toBeTruthy()
    await saveDraftBtn!.trigger('click')
    await flushPromises()

    expect(putSpy).toHaveBeenCalledWith(
      '/ai/tasks/t-hw/review',
      expect.objectContaining({ total_score: 92 })
    )
    expect(drawerWrapper.emitted('saved')).toHaveLength(1)
    expect(drawerWrapper.find('.score-val').text()).toBe('92')
  })

  it('[P1-7] AiChatPanel consumes initialConversationId once and does not re-hijack on refresh or new chat', async () => {
    const auth = useAuthStore()
    auth.activeWorkspaceId = 'ws-1'

    vi.spyOn(httpClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/ai/skills') {
        return { data: { code: 'OK', data: { items: [] } } } as never
      }
      if (url === '/ai/conversations') {
        return {
          data: {
            code: 'OK',
            data: {
              items: [
                { id: 'conv-1', skill_name: 'lesson-planning', title: 'First Chat' },
                { id: 'conv-2', skill_name: 'grade-analysis', title: 'Second Chat' }
              ]
            }
          }
        } as never
      }
      if (url.endsWith('/messages')) {
        return { data: { code: 'OK', data: { items: [] } } } as never
      }
      return { data: { code: 'OK', data: { items: [] } } } as never
    })

    const wrapper = mount(AiChatPanel, {
      props: {
        providers: [],
        initialConversationId: 'conv-2'
      },
      global: {
        plugins: [ElementPlus],
        stubs: {
          VoiceInputButton: true,
          ImageUploadCompressor: {
            template: '<div />',
            methods: { clear() {} }
          },
          AiChatApplyDialogs: true
        }
      }
    })

    await flushPromises()
    expect(wrapper.emitted('consumed-conversation-id')).toEqual([['conv-2']])

    // Click New Chat — active conversation clears and stays cleared even after Refresh
    await wrapper.find('.w21-new-btn').trigger('click')
    await flushPromises()
    expect(wrapper.find('.w21-conv-item.active').exists()).toBe(false)

    // Trigger Refresh button inside history head
    await wrapper.find('.w21-history-head button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.w21-conv-item.active').exists()).toBe(false)

    // Switch workspace — still does not re-apply stale conv-2
    auth.activeWorkspaceId = 'ws-2'
    await flushPromises()
    expect(wrapper.find('.w21-conv-item.active').exists()).toBe(true)
    expect(wrapper.find('.w21-conv-item.active').text()).toContain('First Chat')
  })

  it('[P1-4 & P2-9] PointsView requests include_inactive rules and keeps inactive rules out of quick-award', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      {
        id: 'cls-1',
        workspace_id: 'ws-1',
        name: 'Class 1',
        grade_level: null,
        enrollment_year: null,
        seat_columns: 6,
        status: 'active',
        version: 1
      }
    ]
    classroom.activeClassId = 'cls-1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listPoints').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'getLeaderboard').mockResolvedValue([])
    const rulesSpy = vi.spyOn(coreBusinessApi, 'listPointRules').mockResolvedValue([
      { id: 'r-1', class_id: 'cls-1', name: 'Active Rule', category: 'general', default_delta: 2, is_active: true },
      { id: 'r-2', class_id: 'cls-1', name: 'Paused Rule', category: 'general', default_delta: -1, is_active: false }
    ])

    const wrapper = mount(PointsView, {
      global: { plugins: [ElementPlus] }
    })
    await flushPromises()

    expect(rulesSpy).toHaveBeenCalledWith('cls-1', true)
    expect(wrapper.text()).toContain('Paused Rule')
    expect(wrapper.text()).toContain('Activate')
  })

  it('[P2-12] GradesView preserves 0 pass/excellent thresholds when creating an exam', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      {
        id: 'cls-1',
        workspace_id: 'ws-1',
        name: 'Class 1',
        grade_level: null,
        enrollment_year: null,
        seat_columns: 6,
        status: 'active',
        version: 1
      }
    ]
    classroom.activeClassId = 'cls-1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listExams').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listWrongQuestions').mockResolvedValue({ total_wrong_entries: 0, items: [] })
    const createSpy = vi.spyOn(coreBusinessApi, 'createExam').mockResolvedValue({
      id: 'ex-1',
      title: 'Zero Threshold Quiz',
      subject: '数学',
      exam_date: '2026-04-01',
      full_score: 100,
      pass_score: 0,
      excellent_score: 0
    })

    const wrapper = mount(GradesView, {
      global: {
        plugins: [ElementPlus],
        stubs: { WrongQuestionsPanel: true, SimpleBarChart: true }
      }
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      form: { title: string; pass_score: number; excellent_score: number }
      onCreateExam: () => Promise<void>
    }
    vm.form.title = 'Zero Threshold Quiz'
    vm.form.pass_score = 0
    vm.form.excellent_score = 0
    await vm.onCreateExam()
    await flushPromises()

    expect(createSpy).toHaveBeenCalledWith(
      'cls-1',
      expect.objectContaining({
        title: 'Zero Threshold Quiz',
        pass_score: 0,
        excellent_score: 0
      })
    )
  })
})
