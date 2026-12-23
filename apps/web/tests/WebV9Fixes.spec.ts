import { randomBytes } from 'node:crypto'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import axios from 'axios'
import ElementPlus from 'element-plus'
import {
  ensureFreshSession,
  httpClient,
  resetUnauthorizedNotice,
  TOKEN_STORAGE_KEYS,
  tokenStorage
} from '@/api/client/http'
import { aiProvidersApi } from '@/api/modules/aiProviders'
import { authApi } from '@/api/modules/auth'
import { coreBusinessApi } from '@/api/modules/coreBusiness'
import { setLocale } from '@/i18n'
import { isPublicSharePath, shouldRedirectToLoginOnUnauthorized, useAuthStore } from '@/stores/auth'
import { useClassroomStore } from '@/stores/classroom'
import { useFeedbackStore } from '@/stores/feedback'
import {
  AES_ALGORITHM,
  AES_HEADER_ACCEPT,
  AES_HEADER_ENCRYPTED,
  AES_HEADER_KEY_ID,
  AES_VERSION,
  bytesToBase64,
  clearAesSession,
  DEFAULT_ENCRYPTED_PATHS,
  encryptPayload,
  shouldRequestEncryptedResponse,
  type AesSessionState,
  type AesTransportPolicy
} from '@/utils/aesTransport'
import { extractSseErrorMessage } from '@/utils/sseParser'
import AiAssistantView from '@/views/ai-assistant/AiAssistantView.vue'
import AttendanceLeaveView from '@/views/attendance/AttendanceLeaveView.vue'
import AiChatPanel from '@/components/business/ai/AiChatPanel.vue'
import GlobalAiDrawer from '@/components/business/ai/GlobalAiDrawer.vue'
import NotificationBell from '@/components/common/NotificationBell.vue'
import SettingsView from '@/views/settings/SettingsView.vue'
import HomeworkTabPanel from '@/components/business/teaching/HomeworkTabPanel.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ path: '/dashboard', query: {} })
}))

function makeExpiredJwt(): string {
  const payload = btoa(JSON.stringify({ exp: 1 }))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`
}

describe('Web v9 remediation fixes (WEB-P1-1..6, WEB-P2-1..8)', () => {
  const store = new Map<string, string>()

  beforeEach(() => {
    store.clear()
    clearAesSession(true)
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
    clearAesSession(true)
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    resetUnauthorizedNotice()
  })

  it('[WEB-P1-1] AiAssistantView.onTest shows error toast when ready=false and success with latency when ready=true', async () => {
    vi.spyOn(aiProvidersApi, 'listPresets').mockResolvedValue([])
    vi.spyOn(aiProvidersApi, 'listProviders').mockResolvedValue([])
    vi.spyOn(httpClient, 'get').mockResolvedValue({ data: { code: 'OK', data: { items: [] } } } as never)

    const testSpy = vi.spyOn(aiProvidersApi, 'testProvider')
    const wrapper = mount(AiAssistantView, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AiChatPanel: true,
          GradingStudioPanel: true,
          GradingReviewDrawer: true,
          ProviderPresetSelector: true,
          ProviderConfigDialog: true,
          ProviderListPanel: true
        }
      }
    })
    await flushPromises()

    const feedback = useFeedbackStore()
    const vm = wrapper.vm as unknown as { onTest: (id: string) => Promise<void> }

    testSpy.mockResolvedValueOnce({
      ready: false,
      status_code: 401,
      latency_ms: 120,
      message: 'Authentication failed (HTTP 401): invalid API key'
    })
    await vm.onTest('prov-1')
    expect(feedback.toasts.at(-1)?.type).toBe('danger')
    expect(feedback.toasts.at(-1)?.message).toContain('Authentication failed')

    testSpy.mockResolvedValueOnce({
      ready: true,
      status_code: 200,
      latency_ms: 42,
      protocol: 'openai_compatible',
      auth_header: 'Bearer',
      resolved_endpoint: 'https://api.example.com/v1/chat/completions'
    })
    await vm.onTest('prov-1')
    expect(feedback.toasts.at(-1)?.type).toBe('success')
    expect(feedback.toasts.at(-1)?.message).toContain('42ms')
  })

  it('[WEB-P1-2] AttendanceLeaveView.onApproveLeave reloads active session attendance records', async () => {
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
    vi.spyOn(coreBusinessApi, 'listAttendanceSessions').mockResolvedValue([
      {
        id: 'sess-1',
        class_id: 'cls-1',
        session_date: '2026-04-01',
        period_label: 'Period 1',
        status: 'open',
        submitted_at: null,
        version: 1
      }
    ])
    vi.spyOn(coreBusinessApi, 'listLeaves').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'approveLeave').mockResolvedValue(undefined)
    const listRecordsSpy = vi
      .spyOn(coreBusinessApi, 'listAttendanceRecords')
      .mockResolvedValueOnce([
        {
          id: 'rec-1',
          student_id: 'stu-1',
          student_name: 'Alice',
          student_no: '01',
          status: 'present',
          remark: '',
          leave_request_id: null,
          version: 1
        }
      ])
      .mockResolvedValueOnce([
        {
          id: 'rec-1',
          student_id: 'stu-1',
          student_name: 'Alice',
          student_no: '01',
          status: 'leave',
          remark: 'Sick',
          leave_request_id: 'lv-1',
          version: 2
        }
      ])

    const wrapper = mount(AttendanceLeaveView, {
      global: {
        plugins: [ElementPlus],
        stubs: { AttendanceRecordHistoryPopover: true }
      }
    })
    await flushPromises()
    expect(listRecordsSpy).toHaveBeenCalledTimes(1)

    const vm = wrapper.vm as unknown as {
      records: Array<{ status: string }>
      onApproveLeave: (id: string) => Promise<void>
    }
    expect(vm.records[0].status).toBe('present')

    await vm.onApproveLeave('lv-1')
    await flushPromises()
    expect(listRecordsSpy).toHaveBeenCalledTimes(2)
    expect(vm.records[0].status).toBe('leave')
  })

  it('[WEB-P1-3] Single-flight token refresh syncs reactive auth.accessToken and auth.isAuthenticated', async () => {
    const auth = useAuthStore()
    expect(auth.isAuthenticated).toBe(false)

    tokenStorage.setSession(makeExpiredJwt(), 'valid-refresh', 'ws-1')
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: { enabled: false, enforce_required: false, whitelist_paths: [], encrypted_paths: [] }
          }
        }
      }
      return {
        data: {
          code: 'OK',
          message: 'ok',
          request_id: 'r-sync',
          data: {
            access_token: 'refreshed-reactive-access',
            refresh_token: 'refreshed-reactive-refresh',
            workspaces: [{ id: 'ws-1' }]
          }
        }
      }
    })

    const ok = await ensureFreshSession()
    expect(ok).toBe(true)
    expect(auth.accessToken).toBe('refreshed-reactive-access')
    expect(auth.isAuthenticated).toBe(true)
  })

  it('[WEB-P1-4] Multi-tab storage events sync token updates, workspace switches, and logout redirects', async () => {
    tokenStorage.setSession('tab-token-1', 'tab-refresh-1', 'ws-1')
    const auth = useAuthStore()
    const classroom = useClassroomStore()
    classroom.classes = [
      {
        id: 'cls-a',
        workspace_id: 'ws-1',
        name: 'Class A',
        grade_level: null,
        enrollment_year: null,
        seat_columns: 6,
        status: 'active',
        version: 1
      }
    ]
    classroom.activeClassId = 'cls-a'

    const fetchClassesSpy = vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    const meApiSpy = vi.spyOn(authApi, 'me').mockResolvedValue({
      user: {
        id: 'u-1',
        username: 'teacher',
        email: 't@example.com',
        display_name: 'Teacher',
        is_active: true,
        created_at: '2026-01-01T00:00:00Z'
      },
      workspaces: [
        { id: 'ws-1', name: 'WS 1', slug: 'ws-1', role: 'owner' },
        { id: 'ws-2', name: 'WS 2', slug: 'ws-2', role: 'owner' }
      ]
    })
    const onLoggedOut = vi.fn()

    const cleanup = auth.setupStorageSync(onLoggedOut)
    try {
      // 1. Token updated in another tab
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEYS.access,
          oldValue: 'tab-token-1',
          newValue: 'tab-token-2'
        })
      )
      expect(auth.accessToken).toBe('tab-token-2')
      expect(auth.isAuthenticated).toBe(true)

      // 2. Workspace switched in another tab -> resets classroom store and reloads
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEYS.workspace,
          oldValue: 'ws-1',
          newValue: 'ws-2'
        })
      )
      expect(auth.activeWorkspaceId).toBe('ws-2')
      expect(classroom.classes).toEqual([])
      expect(classroom.activeClassId).toBe('')
      expect(meApiSpy).toHaveBeenCalled()
      expect(fetchClassesSpy).toHaveBeenCalled()

      // 3. Access token removed in another tab -> clears session & triggers redirect callback
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEYS.access,
          oldValue: 'tab-token-2',
          newValue: null
        })
      )
      expect(auth.isAuthenticated).toBe(false)
      expect(auth.activeWorkspaceId).toBe('')
      expect(onLoggedOut).toHaveBeenCalledTimes(1)
    } finally {
      cleanup()
    }
  })

  it('[WEB-P1-6] extractSseErrorMessage parses JSON, plain text, HTML, and opaque AES envelopes gracefully', async () => {
    const jsonResp = new Response(JSON.stringify({ message: 'Quota exceeded' }), { status: 429 })
    expect(await extractSseErrorMessage(jsonResp, 'Stream failed')).toBe('Quota exceeded')

    const textResp = new Response('Upstream gateway error', { status: 502 })
    expect(await extractSseErrorMessage(textResp, 'Stream failed')).toBe('Upstream gateway error')

    const htmlResp = new Response('<html><body>502 Bad Gateway</body></html>', { status: 502 })
    expect(await extractSseErrorMessage(htmlResp, 'Stream failed')).toBe('Stream failed (HTTP 502)')

    const aesResp = new Response(
      JSON.stringify({ alg: 'AES-256-GCM', v: 'aes-256-gcm-v1', iv: 'AAAA', ct: 'BBBB' }),
      { status: 400 }
    )
    expect(await extractSseErrorMessage(aesResp, 'Stream failed')).toBe('Stream failed (HTTP 400)')
  })

  it('[WEB-P2-1] AiChatPanel.saveAsLessonResource keeps >8000 chars and does not duplicate on 500 error', async () => {
    const classroom = useClassroomStore()
    classroom.activeClassId = 'cls-1'
    const auth = useAuthStore()
    auth.activeWorkspaceId = 'ws-1'

    vi.spyOn(httpClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/ai/conversations') {
        return { data: { code: 'OK', data: { items: [{ id: 'conv-1', skill_name: 'lesson-planning', title: 'Plan' }] } } } as never
      }
      return { data: { code: 'OK', data: { items: [] } } } as never
    })
    const postSpy = vi.spyOn(httpClient, 'post')

    const wrapper = mount(AiChatPanel, {
      props: { providers: [] },
      global: {
        plugins: [ElementPlus],
        stubs: {
          VoiceInputButton: true,
          ImageUploadCompressor: { template: '<div />', methods: { clear() {} } },
          AiChatApplyDialogs: true
        }
      }
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      saveAsLessonResource: (m: { id: string; role: 'assistant'; content: string; provider_type: null; model_name: null }) => Promise<void>
    }
    const longContent = '# Unit Plan\n' + 'A'.repeat(12000)

    // 500 error on apply-action must NOT fallback to POST /resources
    postSpy.mockRejectedValueOnce({ response: { status: 500, data: { message: 'Server busy' } } })
    await vm.saveAsLessonResource({
      id: 'm1',
      role: 'assistant',
      content: longContent,
      provider_type: null,
      model_name: null
    })
    expect(postSpy).toHaveBeenCalledTimes(1)
    expect(postSpy.mock.calls[0][0]).toBe('/ai/conversations/conv-1/apply-action')
    expect((postSpy.mock.calls[0][1] as { content: string }).content.length).toBe(longContent.length)

    // 404 on apply-action SHOULD fallback to POST /resources with full content
    postSpy.mockRejectedValueOnce({ response: { status: 404 } })
    postSpy.mockResolvedValueOnce({ data: { code: 'OK', data: {} } } as never)
    await vm.saveAsLessonResource({
      id: 'm2',
      role: 'assistant',
      content: longContent,
      provider_type: null,
      model_name: null
    })
    expect(postSpy).toHaveBeenCalledTimes(3)
    expect(postSpy.mock.calls[2][0]).toBe('/resources')
  })

  it('[WEB-P2-2] NotificationBell uses server unread_count and enables markAllRead when server count > 0', async () => {
    tokenStorage.setSession('tok-1', 'ref-1', 'ws-1')
    const auth = useAuthStore()
    auth.activeWorkspaceId = 'ws-1'

    vi.spyOn(httpClient, 'get').mockResolvedValue({
      data: {
        code: 'OK',
        data: {
          unread_count: 120,
          items: [
            { id: 'n-1', category: 'ai', title: 'Done', body: 'ok', is_read: true, created_at: '2026-04-01T00:00:00Z' }
          ]
        }
      }
    } as never)
    const postSpy = vi.spyOn(httpClient, 'post').mockResolvedValue({ data: { code: 'OK', data: {} } } as never)

    const wrapper = mount(NotificationBell, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          'el-popover': { template: '<div><slot name="reference" /><slot /></div>' }
        }
      }
    })
    await flushPromises()

    expect(wrapper.find('.bell-badge').text()).toBe('99+')
    const markAllBtn = wrapper.find('.mark-all-btn')
    expect(markAllBtn.exists()).toBe(true)
    await markAllBtn.trigger('click')
    await flushPromises()
    expect(postSpy).toHaveBeenCalledWith('/notifications/read-all')
    expect(wrapper.find('.bell-badge').exists()).toBe(false)
  })

  it('[WEB-P2-4] GlobalAiDrawer keeps inputText and pushes no user bubble when session refresh is transient', async () => {
    tokenStorage.setSession(makeExpiredJwt(), 'valid-refresh', 'ws-1')
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: { enabled: false, enforce_required: false, whitelist_paths: [], encrypted_paths: [] }
          }
        }
      }
      return Promise.reject({ response: { status: 503, data: { message: 'Unavailable' } } })
    })

    const wrapper = mount(GlobalAiDrawer, {
      props: { modelValue: true },
      global: {
        plugins: [ElementPlus],
        stubs: {
          'el-drawer': { template: '<div><slot /></div>' }
        }
      }
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      inputText: string
      messages: Array<{ role: string; content: string }>
      sendPrompt: () => Promise<void>
    }
    vm.inputText = 'Draft my lesson plan'
    await vm.sendPrompt()
    await flushPromises()

    expect(vm.inputText).toBe('Draft my lesson plan')
    expect(vm.messages).toHaveLength(0)
  })

  it('[WEB-P2-5 & WEB-P2-7] SettingsView gates AesWhitelistPanel by is_platform_admin and fetchMe resets classroom on workspace fallback', async () => {
    tokenStorage.setSession('valid-token', 'valid-refresh', 'ws-stale')
    const auth = useAuthStore()
    const classroom = useClassroomStore()
    classroom.classes = [
      {
        id: 'cls-old',
        workspace_id: 'ws-stale',
        name: 'Stale Class',
        grade_level: null,
        enrollment_year: null,
        seat_columns: 6,
        status: 'active',
        version: 1
      }
    ]
    classroom.activeClassId = 'cls-old'

    vi.spyOn(authApi, 'me').mockResolvedValue({
      user: {
        id: 'u-owner',
        username: 'owner1',
        email: 'owner@example.com',
        display_name: 'Owner',
        is_active: true,
        is_platform_admin: false,
        created_at: '2026-01-01T00:00:00Z'
      },
      workspaces: [{ id: 'ws-valid', name: 'Valid WS', slug: 'ws-valid', role: 'owner' }]
    })

    await auth.fetchMe()
    expect(auth.activeWorkspaceId).toBe('ws-valid')
    expect(classroom.classes).toEqual([])
    expect(classroom.activeClassId).toBe('')

    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(httpClient, 'get').mockImplementation(async (url: string) => {
      if (url.endsWith('/members')) {
        return { data: { code: 'OK', data: { items: [], caller_role: 'owner' } } } as never
      }
      return { data: { code: 'OK', data: { items: [] } } } as never
    })

    const wrapper = mount(SettingsView, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          AesWhitelistPanel: { template: '<div class="aes-whitelist-stub" />' }
        }
      }
    })
    await flushPromises()
    // Normal workspace owner must NOT mount AesWhitelistPanel
    expect(wrapper.find('.aes-whitelist-stub').exists()).toBe(false)

    // Platform admin MUST mount AesWhitelistPanel
    auth.user = { ...auth.user!, is_platform_admin: true }
    await flushPromises()
    expect(wrapper.find('.aes-whitelist-stub').exists()).toBe(true)
  })

  it('[WEB-P2-8] HomeworkTabPanel localizes backend "open" status as Published with success tag', async () => {
    vi.spyOn(coreBusinessApi, 'getHomeworkStats').mockResolvedValue({
      total: 10,
      completed: 6,
      pending: 4,
      completion_rate: 60
    })

    const wrapper = mount(HomeworkTabPanel, {
      props: {
        classId: 'cls-1',
        homeworks: [
          {
            id: 'hw-open',
            title: 'Open Homework',
            subject: '数学',
            status: 'open',
            has_answer_ref: false
          }
        ],
        students: []
      },
      global: { plugins: [ElementPlus] }
    })
    await flushPromises()

    const statusTags = wrapper.findAll('.el-tag--success')
    expect(statusTags.some((el) => el.text().trim() === 'Published')).toBe(true)
    expect(wrapper.text()).not.toContain('open')
  })

  it('[WEB-R10-P0] DELETE requests on encrypted_paths attach AES response headers and decrypt AES-wrapped responses', async () => {
    tokenStorage.setSession('valid-access', 'valid-refresh', 'ws-1')
    const policy: AesTransportPolicy = {
      enabled: true,
      enforceRequired: true,
      whitelistPaths: ['/api/v1/health'],
      encryptedPaths: [...DEFAULT_ENCRYPTED_PATHS]
    }
    expect(shouldRequestEncryptedResponse('/ai/providers/prov-1', 'DELETE', policy)).toBe(true)
    expect(shouldRequestEncryptedResponse('/guardians/g-1', 'DELETE', policy)).toBe(true)
    expect(shouldRequestEncryptedResponse('/ai/providers/prov-1', 'DELETE', policy, '/api/v1', 'blob')).toBe(false)
    expect(shouldRequestEncryptedResponse('/guardians/g-1', 'DELETE', policy, '/api/v1', 'arraybuffer')).toBe(false)
    expect(shouldRequestEncryptedResponse('/health', 'DELETE', policy)).toBe(false)

    const keyBytes = new Uint8Array(randomBytes(32))
    vi.spyOn(axios, 'post').mockImplementation(async (url) => {
      if (String(url).includes('/security/handshake')) {
        return {
          data: {
            code: 'OK',
            message: 'ok',
            data: {
              enabled: true,
              algorithm: AES_ALGORITHM,
              version: AES_VERSION,
              key_id: 'kid-del-1',
              mode: 'compat',
              session_key: bytesToBase64(keyBytes),
              expires_in: 3600,
              enforce_required: true,
              whitelist_paths: [],
              encrypted_paths: [...DEFAULT_ENCRYPTED_PATHS]
            }
          }
        }
      }
      throw new Error(`Unexpected raw axios.post to ${String(url)}`)
    })

    const mockSession: AesSessionState = {
      enabled: true,
      enforceRequired: true,
      whitelistPaths: [],
      encryptedPaths: [...DEFAULT_ENCRYPTED_PATHS],
      keyId: 'kid-del-1',
      mode: 'compat',
      keyBytes,
      cryptoKey: null,
      expiresAt: Date.now() + 60_000
    }
    const encryptedResp = await encryptPayload({ code: 'OK', message: 'deleted', data: { deleted: true } }, mockSession)
    const seenHeaders: Array<{ url: string; accept?: string; keyId?: string; encrypted?: string }> = []
    const adapter = vi.fn(async (config) => {
      const headers = config.headers as Record<string, string | undefined>
      seenHeaders.push({
        url: String(config.url),
        accept: headers[AES_HEADER_ACCEPT],
        keyId: headers[AES_HEADER_KEY_ID],
        encrypted: headers[AES_HEADER_ENCRYPTED]
      })
      return {
        data: encryptedResp,
        status: 200,
        statusText: 'OK',
        headers: { [AES_HEADER_ENCRYPTED]: AES_VERSION, [AES_HEADER_KEY_ID]: 'kid-del-1' },
        config
      }
    })

    const res1 = await httpClient.delete('/ai/providers/prov-1', { adapter })
    const res2 = await httpClient.delete('/guardians/g-1', { adapter })
    expect(res1.data).toEqual({ code: 'OK', message: 'deleted', data: { deleted: true } })
    expect(res2.data).toEqual({ code: 'OK', message: 'deleted', data: { deleted: true } })
    expect(seenHeaders).toEqual([
      { url: '/ai/providers/prov-1', accept: AES_VERSION, keyId: 'kid-del-1', encrypted: undefined },
      { url: '/guardians/g-1', accept: AES_VERSION, keyId: 'kid-del-1', encrypted: undefined }
    ])
  })

  it('[WEB-R10-P1] AttendanceLeaveView preserves unsaved roll-call edits on leave approval and skips reload on leave return', async () => {
    const classroom = useClassroomStore()
    classroom.classes = [
      { id: 'cls-1', workspace_id: 'ws-1', name: 'Class 1', grade_level: null, enrollment_year: null, seat_columns: 6, status: 'active', version: 1 }
    ]
    classroom.activeClassId = 'cls-1'
    vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'listAttendanceSessions').mockResolvedValue([
      { id: 'sess-1', class_id: 'cls-1', session_date: '2026-04-01', period_label: 'Period 1', status: 'open', submitted_at: null, version: 1 }
    ])
    vi.spyOn(coreBusinessApi, 'listLeaves').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'listStudents').mockResolvedValue([])
    vi.spyOn(coreBusinessApi, 'approveLeave').mockResolvedValue(undefined)
    vi.spyOn(coreBusinessApi, 'returnLeave').mockResolvedValue(undefined)

    const listRecordsSpy = vi
      .spyOn(coreBusinessApi, 'listAttendanceRecords')
      .mockResolvedValueOnce([
        { id: 'rec-1', student_id: 'stu-1', student_name: 'Alice', student_no: '01', status: 'present', remark: '', leave_request_id: null, version: 1 },
        { id: 'rec-2', student_id: 'stu-2', student_name: 'Bob', student_no: '02', status: 'present', remark: '', leave_request_id: null, version: 1 }
      ])
      .mockResolvedValueOnce([
        { id: 'rec-1', student_id: 'stu-1', student_name: 'Alice', student_no: '01', status: 'leave', remark: 'Sick', leave_request_id: 'lv-1', version: 2 },
        { id: 'rec-2', student_id: 'stu-2', student_name: 'Bob', student_no: '02', status: 'present', remark: '', leave_request_id: null, version: 1 }
      ])

    const wrapper = mount(AttendanceLeaveView, {
      global: { plugins: [ElementPlus], stubs: { AttendanceRecordHistoryPopover: true } }
    })
    await flushPromises()

    const vm = wrapper.vm as unknown as {
      records: Array<{ student_id: string; status: string; remark: string }>
      onApproveLeave: (id: string) => Promise<void>
      onReturnLeave: (id: string) => Promise<void>
    }
    vm.records[1].status = 'late'
    vm.records[1].remark = 'Traffic delay'

    await vm.onApproveLeave('lv-1')
    await flushPromises()
    expect(listRecordsSpy).toHaveBeenCalledTimes(2)
    expect(vm.records[0].status).toBe('leave')
    expect(vm.records[1].status).toBe('late')
    expect(vm.records[1].remark).toBe('Traffic delay')

    await vm.onReturnLeave('lv-1')
    await flushPromises()
    expect(listRecordsSpy).toHaveBeenCalledTimes(2)
    expect(vm.records[1].status).toBe('late')
    expect(vm.records[1].remark).toBe('Traffic delay')
  })

  it('[WEB-R10-P2] Guards /share/report/:token against unauthorized redirect and cross-tab auth background fetches', () => {
    expect(isPublicSharePath('/share/report/tok-abc')).toBe(true)
    expect(shouldRedirectToLoginOnUnauthorized('/share/report/tok-abc')).toBe(false)
    expect(shouldRedirectToLoginOnUnauthorized('/login')).toBe(false)
    expect(shouldRedirectToLoginOnUnauthorized('/dashboard')).toBe(true)

    tokenStorage.setSession('share-tab-tok-1', 'share-tab-ref-1', 'ws-1')
    const auth = useAuthStore()
    const classroom = useClassroomStore()
    const meSpy = vi.spyOn(authApi, 'me').mockResolvedValue({
      user: { id: 'u-1', username: 'teacher', email: 't@example.com', display_name: 'Teacher', is_active: true, created_at: '2026-01-01T00:00:00Z' },
      workspaces: [{ id: 'ws-2', name: 'WS 2', slug: 'ws-2', role: 'owner' }]
    })
    const classesSpy = vi.spyOn(classroom, 'fetchClasses').mockResolvedValue(undefined)

    const prevPath = window.location.pathname
    window.history.pushState({}, '', '/share/report/tok-abc')
    const cleanup = auth.setupStorageSync()
    try {
      window.dispatchEvent(new StorageEvent('storage', { key: TOKEN_STORAGE_KEYS.access, oldValue: 'share-tab-tok-1', newValue: 'share-tab-tok-2' }))
      window.dispatchEvent(new StorageEvent('storage', { key: TOKEN_STORAGE_KEYS.workspace, oldValue: 'ws-1', newValue: 'ws-2' }))
      expect(auth.accessToken).toBe('share-tab-tok-2')
      expect(auth.activeWorkspaceId).toBe('ws-2')
      expect(meSpy).not.toHaveBeenCalled()
      expect(classesSpy).not.toHaveBeenCalled()
    } finally {
      cleanup()
      window.history.pushState({}, '', prevPath || '/')
    }
  })
})
