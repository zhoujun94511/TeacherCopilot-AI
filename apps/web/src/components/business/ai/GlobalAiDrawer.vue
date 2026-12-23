<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { useRoute, useRouter } from 'vue-router'
import { Close, Cpu, FullScreen } from '@element-plus/icons-vue'
import {
  ensureFreshSessionStatus,
  httpClient,
  refreshSessionOnUnauthorized,
  tokenStorage,
  type ApiEnvelope
} from '@/api/client/http'
import { aiProvidersApi } from '@/api/modules/aiProviders'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'
import { sanitizePromptText } from '@/utils/imageCompressor'
import { createSseChatParser, extractSseErrorMessage, type SseChatEvent } from '@/utils/sseParser'
import { renderSafeMarkdown } from '@/utils/markdown'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [val: boolean] }>()

const route = useRoute()
const router = useRouter()
const classroom = useClassroomStore()
const auth = useAuthStore()
const feedback = useFeedbackStore()
const { t } = useI18n()

interface QuickMsg {
  role: 'user' | 'assistant'
  content: string
  model?: string
}

const inputText = ref('')
const sending = ref(false)
const conversationId = ref<string | null>(null)
const messages = ref<QuickMsg[]>([])
const activeModelName = ref<string | null>(null)
const displayModelName = computed(() => activeModelName.value || t('display.autoModel'))
const bodyRef = ref<HTMLElement | null>(null)

function scrollToBottom() {
  void nextTick(() => {
    if (bodyRef.value) {
      bodyRef.value.scrollTop = bodyRef.value.scrollHeight
    }
  })
}

const activeClassName = computed(
  () => classroom.classes.find((c) => c.id === classroom.activeClassId)?.name || t('pages.global_ai_all_classes')
)

const currentPageContext = computed(() => {
  const path = route.path
  if (path.startsWith('/grades')) return t('pages.global_ai_gradebook')
  if (path.startsWith('/attendance')) return t('pages.global_ai_attendance_leaves')
  if (path.startsWith('/classes')) return t('pages.global_ai_student_roster')
  if (path.startsWith('/points') || path.startsWith('/evaluation')) return t('pages.global_ai_points_evaluation')
  if (path.startsWith('/teaching')) return t('pages.global_ai_homework_notices')
  if (path.startsWith('/schedule-seats')) return t('pages.global_ai_schedule_seating')
  return t('pages.global_ai_dashboard')
})

const contextualSkillName = computed(() => {
  const path = route.path
  if (path.startsWith('/grades')) return 'grade-analysis'
  if (path.startsWith('/attendance')) return 'attendance-summary'
  if (path.startsWith('/teaching')) return 'homework-analysis'
  if (path.startsWith('/evaluation') || path.startsWith('/points')) return 'semester-comments'
  if (path.startsWith('/classes')) return 'student-analysis'
  return 'lesson-planning'
})

const composerPrompts = computed(() => {
  const path = route.path
  if (path.startsWith('/grades')) {
    return [t('ai.drawer.grades1'), t('ai.drawer.grades2'), t('ai.drawer.grades3')]
  }
  if (path.startsWith('/attendance')) {
    return [t('ai.drawer.attendance1'), t('ai.drawer.attendance2')]
  }
  return [t('ai.drawer.default1'), t('ai.drawer.default2'), t('ai.drawer.default3')]
})

let sessionSeq = 0
let modelSeq = 0
let loadedModelWorkspaceId = ''
let sendAbort: AbortController | null = null

function abortActiveSend() {
  if (sendAbort) {
    sendAbort.abort()
    sendAbort = null
  }
}

async function loadActiveModel(force = false) {
  const wsId = auth.activeWorkspaceId
  if (!wsId) {
    loadedModelWorkspaceId = ''
    activeModelName.value = null
    return
  }
  if (!force && loadedModelWorkspaceId === wsId) return
  const seq = ++modelSeq
  try {
    const list = await aiProvidersApi.listProviders()
    if (seq !== modelSeq || auth.activeWorkspaceId !== wsId) return
    const def = list.find((p) => p.is_default) || list[0]
    activeModelName.value = def?.model_name || null
    loadedModelWorkspaceId = wsId
  } catch {
    // keep default badge
  }
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    sessionSeq += 1
    modelSeq += 1
    loadedModelWorkspaceId = ''
    abortActiveSend()
    conversationId.value = null
    messages.value = []
    activeModelName.value = null
    sending.value = false
    if (props.modelValue && wsId) {
      void loadActiveModel(true)
    }
  }
)

watch(
  () => classroom.activeClassId,
  () => {
    sessionSeq += 1
    abortActiveSend()
    conversationId.value = null
    messages.value = []
    sending.value = false
  }
)

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      void loadActiveModel()
    }
  }
)

onMounted(() => {
  if (props.modelValue) void loadActiveModel()
})

onBeforeUnmount(() => {
  sessionSeq += 1
  modelSeq += 1
  abortActiveSend()
})

async function sendPrompt(customPrompt?: string) {
  const { sanitized: prompt, strippedCount } = sanitizePromptText(customPrompt ?? inputText.value)
  if (strippedCount > 0) {
    feedback.warning(t('imageCompressor.base64Stripped'))
  }
  if (!prompt || sending.value) return
  abortActiveSend()
  const controller = new AbortController()
  sendAbort = controller
  const seq = sessionSeq
  const targetClassId = classroom.activeClassId || null
  const isFromComposer = customPrompt === undefined
  sending.value = true
  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null
  let streamFinished = false
  let draftMsg: QuickMsg | null = null
  try {
    const sessionStatus = await ensureFreshSessionStatus()
    if (seq !== sessionSeq || controller.signal.aborted) return
    if (sessionStatus === 'transient') {
      feedback.warning(t('pages.network_temporarily_unavailable'))
      return
    }
    if (sessionStatus !== 'ok') return

    let cid = conversationId.value
    const activeSkill = contextualSkillName.value
    if (!cid) {
      const created = await httpClient.post<ApiEnvelope<{ id: string }>>(
        '/ai/conversations',
        {
          skill_name: activeSkill,
          title: prompt.slice(0, 32),
          class_id: targetClassId
        },
        { signal: controller.signal }
      )
      if (seq !== sessionSeq || controller.signal.aborted) return
      cid = created.data.data.id
      conversationId.value = cid
    }

    if (isFromComposer) {
      inputText.value = ''
    }
    messages.value.push({ role: 'user', content: prompt })
    draftMsg = reactive<QuickMsg>({
      role: 'assistant',
      content: '',
      model: displayModelName.value
    })
    messages.value.push(draftMsg)
    scrollToBottom()

    const locale = typeof window !== 'undefined' ? window.localStorage?.getItem('tc_locale') || 'zh-CN' : 'zh-CN'
    const apiBase = import.meta.env.VITE_API_BASE_URL || '/api/v1'
    const streamBody = JSON.stringify({
      prompt,
      provider_id: null,
      class_id: targetClassId,
      skill_name: activeSkill
    })

    const openStream = (accessToken: string | null) => {
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        'Accept-Language': locale
      }
      const wsId = tokenStorage.getWorkspaceId()
      if (accessToken) headers.Authorization = `Bearer ${accessToken}`
      if (wsId) headers['X-Workspace-Id'] = wsId
      return fetch(`${apiBase}/ai/conversations/${cid}/chat/stream`, {
        method: 'POST',
        headers,
        body: streamBody,
        signal: controller.signal
      })
    }

    const initialToken = tokenStorage.getAccess()
    let resp = await openStream(initialToken)
    if (resp.status === 401 && seq === sessionSeq && !controller.signal.aborted) {
      const refreshedToken = await refreshSessionOnUnauthorized(initialToken || undefined)
      if (refreshedToken && seq === sessionSeq && !controller.signal.aborted) {
        resp = await openStream(refreshedToken)
      }
    }

    if (!resp.ok || !resp.body) {
      throw new Error(await extractSseErrorMessage(resp, t('pages.global_ai_ai_request_failed_check')))
    }

    reader = resp.body.getReader()
    const sseParser = createSseChatParser(t('pages.global_ai_ai_request_failed_check'))
    const handleEvent = (evt: SseChatEvent) => {
      if (seq !== sessionSeq || !draftMsg) return
      if (evt.type === 'error') {
        throw new Error(evt.message || t('pages.global_ai_ai_request_failed_check'))
      }
      if (evt.type === 'delta' && evt.text) {
        draftMsg.content += evt.text
        scrollToBottom()
      } else if (evt.type === 'replace' && evt.text) {
        draftMsg.content = evt.text
        scrollToBottom()
      } else if (evt.type === 'done') {
        if (evt.modelName) draftMsg.model = evt.modelName
        if (evt.repetitionHalted) {
          feedback.warning(t('pages.ai_chat_repetition_halted'))
        }
      }
    }

    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        streamFinished = true
        break
      }
      if (seq !== sessionSeq) break
      if (value) sseParser.push(value, handleEvent)
    }
    if (streamFinished && seq === sessionSeq) {
      sseParser.flush(handleEvent)
      if (draftMsg && !draftMsg.content.trim()) {
        draftMsg.content = t('pages.global_ai_reply_generated_open_full')
      }
    }
  } catch (err: unknown) {
    if (seq !== sessionSeq || controller.signal.aborted || axios.isCancel(err) || (err as { name?: string })?.name === 'AbortError') {
      return
    }
    const msg =
      (err as { response?: { data?: { message?: string } }; message?: string })?.response?.data?.message ||
      (err as { message?: string })?.message ||
      t('pages.global_ai_ai_request_failed_check')
    if (draftMsg && !draftMsg.content.trim()) {
      draftMsg.content = msg
    } else {
      messages.value.push({ role: 'assistant', content: msg, model: displayModelName.value })
    }
    feedback.warning(msg)
  } finally {
    if (!streamFinished) {
      void reader?.cancel().catch(() => {})
    }
    if (sendAbort === controller) {
      sendAbort = null
    }
    if (seq === sessionSeq) {
      sending.value = false
    }
  }
}

async function copyReply(content: string) {
  if (!content) return
  try {
    await navigator.clipboard.writeText(content)
    feedback.success(t('aligned.copied'))
  } catch {
    feedback.warning(t('aligned.copyFailed'))
  }
}

function openFullCopilot() {
  emit('update:modelValue', false)
  const query: Record<string, string> = { tab: 'chat' }
  if (conversationId.value) {
    query.conversationId = conversationId.value
  }
  void router.push({ path: '/ai-assistant', query })
}
</script>

<template>
  <el-drawer
    :model-value="props.modelValue"
    :size="440"
    :with-header="false"
    class="stitch-w22-drawer"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <aside class="w22-shell" :aria-label="t('pages.global_ai_global_ai_quick_drawer')">
      <!-- Stitch W22 Header -->
      <header class="w22-header">
        <div class="w22-brand">
          <div class="w22-icon-box">
            <el-icon :size="18"><Cpu /></el-icon>
          </div>
          <div class="w22-titles">
            <span class="w22-title">{{ t('pages.global_ai_ai_quick_assistant') }}</span>
            <span class="w22-context">
              {{ t('pages.global_ai_context') }}{{ currentPageContext }} · {{ activeClassName }}
            </span>
          </div>
        </div>
        <div class="w22-actions">
          <button
            type="button"
            class="w22-icon-btn"
            :title="t('pages.global_ai_open_in_full_chat')"
            :aria-label="t('pages.global_ai_open_in_full_chat')"
            @click="openFullCopilot"
          >
            <el-icon :size="16"><FullScreen /></el-icon>
          </button>
          <button
            type="button"
            class="w22-icon-btn"
            :title="t('pages.global_ai_close_drawer')"
            :aria-label="t('pages.global_ai_close_drawer')"
            @click="emit('update:modelValue', false)"
          >
            <el-icon :size="16"><Close /></el-icon>
          </button>
        </div>
      </header>

      <!-- Stitch W22 Body -->
      <div ref="bodyRef" class="w22-body">
        <div class="w22-ctx-strip">
          <span>{{ t('pages.global_ai_linked_to_current_page') }}</span>
          <span class="w22-model-tag">{{ displayModelName }}</span>
        </div>

        <!-- Default Stitch Structured Card when empty -->
        <div v-if="messages.length === 0" class="w22-ai-card">
          <span class="w22-ai-meta">
            {{ t('pages.global_ai_ai_copilot') }}{{ currentPageContext }} ({{ activeClassName }})
          </span>
          <p class="w22-ai-lead">
            {{ t('pages.global_ai_generate_analysis_lesson_plans') }}
          </p>
          <div class="w22-card-actions">
            <button type="button" class="w22-outline-btn" @click="openFullCopilot">
              {{ t('pages.global_ai_full_chat') }}
            </button>
          </div>
        </div>

        <!-- Conversation Thread -->
        <template v-for="(m, idx) in messages" :key="idx">
          <div v-if="m.role === 'user'" class="w22-user-row">
            <div class="w22-user-bubble">{{ m.content }}</div>
          </div>
          <div v-else class="w22-ai-card">
            <span class="w22-ai-meta">
              {{ t('pages.global_ai_ai_copilot_2') }} · {{ m.model || displayModelName }}
            </span>
            <div class="w22-ai-content tc-md" v-html="renderSafeMarkdown(m.content || (sending ? '...' : ''))" />
            <div v-if="m.content && !sending" class="w22-card-actions">
              <button type="button" class="w22-tonal-btn" @click="copyReply(m.content)">
                {{ t('aligned.copy') }}
              </button>
              <button type="button" class="w22-outline-btn" @click="openFullCopilot">
                {{ t('aligned.openFullChat') }}
              </button>
            </div>
          </div>
        </template>
      </div>

      <!-- Stitch W22 Bottom Composer (chips sit right above input!) -->
      <footer class="w22-footer">
        <div class="w22-chip-row">
          <button
            v-for="q in composerPrompts"
            :key="q"
            type="button"
            class="w22-chip"
            :disabled="sending"
            @click="sendPrompt(q)"
          >
            {{ q }}
          </button>
        </div>
        <form class="w22-composer" @submit.prevent="sendPrompt()">
          <input
            v-model="inputText"
            type="text"
            class="w22-input"
            :disabled="sending"
            :placeholder="t('pages.global_ai_ask_about', { p0: currentPageContext })"
          />
          <button type="submit" class="w22-send-btn" :disabled="sending || !inputText.trim()">
            {{ sending ? t('pages.global_ai_sending') : t('pages.ai_chat_send') }}
          </button>
        </form>
      </footer>
    </aside>
  </el-drawer>
</template>

<style scoped>
:deep(.el-drawer__body) {
  padding: 0 !important;
}
.w22-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--tc-surface-card);
  color: var(--tc-text-primary);
}
.w22-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 20px;
  border-bottom: 1px solid var(--tc-border-default);
}
.w22-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.w22-icon-box {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: var(--tc-brand-primary-container, #dde1ff);
  color: var(--tc-brand-on-primary-container, #001453);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.w22-titles {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.w22-title {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--tc-text-primary);
}
.w22-context {
  font-size: 11px;
  color: var(--tc-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.w22-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.w22-icon-btn {
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--tc-text-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.w22-icon-btn:hover {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
}
.w22-body {
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.w22-ctx-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 10px;
  border-radius: 6px;
  background: var(--tc-surface-bg);
  font-size: 11px;
  color: var(--tc-text-secondary);
}
.w22-model-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.w22-user-row {
  display: flex;
  justify-content: flex-end;
}
.w22-user-bubble {
  max-width: 85%;
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--tc-brand-primary);
  color: #ffffff;
  font-size: 13px;
  line-height: 1.55;
  white-space: pre-wrap;
}
.w22-ai-card {
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-card);
  border-radius: 8px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.w22-ai-meta {
  font-size: 11px;
  font-weight: 600;
  color: var(--tc-brand-primary);
}
.w22-ai-lead,
.w22-ai-content {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--tc-text-primary);
}
.w22-ai-content :deep(.md-p) {
  margin: 0 0 6px;
}
.w22-ai-content :deep(.md-p:last-child) {
  margin-bottom: 0;
}
.w22-ai-content :deep(.md-h) {
  margin: 8px 0 4px;
  font-size: 13.5px;
  font-weight: 700;
}
.w22-ai-content :deep(.md-list) {
  margin: 4px 0 6px;
  padding-left: 18px;
}
.w22-ai-content :deep(.md-pre) {
  margin: 6px 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--tc-surface-subtle);
  overflow-x: auto;
  font-size: 12px;
}
.w22-ai-content :deep(.md-inline-code) {
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--tc-surface-subtle);
  font-size: 12px;
}
.w22-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 4px;
}
.w22-tonal-btn {
  border: none;
  border-radius: 6px;
  padding: 5px 10px;
  font-size: 12px;
  font-weight: 600;
  background: var(--tc-brand-primary-container, #dde1ff);
  color: var(--tc-brand-on-primary-container, #001453);
  cursor: pointer;
}
.w22-outline-btn {
  border: 1px solid var(--tc-border-default);
  border-radius: 6px;
  padding: 5px 10px;
  font-size: 12px;
  font-weight: 500;
  background: transparent;
  color: var(--tc-text-primary);
  cursor: pointer;
}
.w22-tonal-btn:hover:not(:disabled),
.w22-outline-btn:hover {
  opacity: 0.85;
}
.w22-footer {
  padding: 12px 16px 14px;
  border-top: 1px solid var(--tc-border-default);
  display: flex;
  flex-direction: column;
  gap: 10px;
  background: var(--tc-surface-card);
}
.w22-chip-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.w22-chip {
  width: 100%;
  text-align: left;
  border: 1px solid var(--tc-border-default);
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 12px;
  line-height: 1.4;
  font-weight: 500;
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
  cursor: pointer;
}
.w22-chip:hover:not(:disabled) {
  background: var(--tc-brand-soft);
  color: var(--tc-brand-primary);
}
.w22-composer {
  display: flex;
  align-items: center;
  gap: 8px;
}
.w22-input {
  flex: 1;
  height: 36px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-bg);
  color: var(--tc-text-primary);
  font-size: 13px;
  outline: none;
}
.w22-input:focus {
  border-color: var(--tc-brand-primary);
}
.w22-send-btn {
  height: 36px;
  padding: 0 16px;
  border: none;
  border-radius: 6px;
  background: var(--tc-brand-primary);
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.w22-send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
