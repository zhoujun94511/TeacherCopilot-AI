<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import AiChatComposer from '@/components/business/ai/AiChatComposer.vue'
import AiConversationSidebar, { type AiConversationSummary } from '@/components/business/ai/AiConversationSidebar.vue'
import AiChatMessageCard, { type ChatMessageItem } from '@/components/business/ai/AiChatMessageCard.vue'
import AiChatApplyDialogs from '@/components/business/ai/AiChatApplyDialogs.vue'
import {
  ensureFreshSessionStatus,
  httpClient,
  refreshSessionOnUnauthorized,
  tokenStorage,
  type ApiEnvelope
} from '@/api/client/http'
import { aiProvidersApi, type AiSkillItem, type ProviderItem } from '@/api/modules/aiProviders'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { triggerBlobDownload } from '@/utils/fileDownload'
import { sanitizePromptText, type CompressedImageItem } from '@/utils/imageCompressor'
import { createSseChatParser, extractSseErrorMessage, type SseChatEvent } from '@/utils/sseParser'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'
import { useClassroomStore } from '@/stores/classroom'

type ConversationItem = AiConversationSummary

const props = defineProps<{
  providers: ProviderItem[]
  initialConversationId?: string
}>()

const emit = defineEmits<{
  (e: 'consumed-conversation-id', conversationId: string): void
  (e: 'open-providers'): void
}>()

const { t } = useI18n()
const auth = useAuthStore()
const feedback = useFeedbackStore()
const classroom = useClassroomStore()

const fallbackSkillLabels = computed<Record<string, string>>(() => ({
  'lesson-planning': t('pages.ai_chat_lesson_plan'),
  'grade-analysis': t('pages.ai_chat_grade_analysis'),
  'homework-analysis': t('pages.ai_chat_homework_analysis'),
  'attendance-summary': t('pages.ai_chat_attendance_summary'),
  'class-meeting': t('pages.ai_chat_class_meeting'),
  'exam-generator': t('pages.ai_chat_exam_generator'),
  'parent-message': t('pages.ai_chat_parent_message'),
  'semester-comments': t('pages.ai_chat_term_comments'),
  'student-analysis': t('pages.ai_chat_student_analysis'),
  'weekly-report': t('pages.ai_chat_weekly_report')
}))

const dynamicSkills = ref<AiSkillItem[]>([])

const skills = computed(() => {
  if (dynamicSkills.value.length > 0) {
    return dynamicSkills.value.map((s) => ({
      key: s.id,
      label: fallbackSkillLabels.value[s.id] || s.name || s.id,
      description: s.description
    }))
  }
  return Object.entries(fallbackSkillLabels.value).map(([key, label]) => ({
    key,
    label,
    description: ''
  }))
})

const students = ref<StudentItem[]>([])
const selectedStudentId = ref('')
const selectedSkill = ref('lesson-planning')
const selectedProviderId = ref('')
const conversations = ref<ConversationItem[]>([])
const activeConvId = ref('')
const busyConvId = ref<string | null>(null)
const consumedInitialConvId = ref('')
const messages = ref<ChatMessageItem[]>([])
const promptText = ref('')
const sending = ref(false)
const uploadingImage = ref(false)
const savingResourceId = ref<string | null>(null)
const applyDialogsRef = ref<InstanceType<typeof AiChatApplyDialogs> | null>(null)
const composerRef = ref<InstanceType<typeof AiChatComposer> | null>(null)
const attachedImage = ref<{ fileId: string; filename: string } | null>(null)
const feedRef = ref<HTMLElement | null>(null)

let streamAbort: AbortController | null = null
let activeStreamSeq = 0
let messageLoadSeq = 0
let convLoadSeq = 0
let stuLoadSeq = 0
let uploadSeq = 0
let uploadAbort: AbortController | null = null
let isUnmounted = false
let scrollRafId: number | null = null

function extractFirstHeading(content: string, fallback: string): string {
  const firstLine = content
    .split('\n')
    .map((s) => s.replace(/^#+\s*/, '').trim())
    .find(Boolean)
  return (firstLine || fallback).slice(0, 60)
}

async function copyMessage(m: ChatMessageItem) {
  if (!m.content) return
  try {
    await navigator.clipboard.writeText(m.content)
    feedback.success(t('aligned.copied'))
  } catch {
    feedback.warning(t('aligned.copyFailed'))
  }
}

async function saveAsLessonResource(m: ChatMessageItem) {
  if (!m.content.trim() || savingResourceId.value) return
  savingResourceId.value = m.id
  const title = extractFirstHeading(m.content, t('pages.ai_chat_ai_lesson_plan_draft'))
  const content = m.content.slice(0, 100000)
  try {
    if (activeConvId.value && classroom.activeClassId) {
      try {
        await httpClient.post(`/ai/conversations/${activeConvId.value}/apply-action`, {
          action_type: 'create_resource',
          class_id: classroom.activeClassId,
          title,
          content
        })
        feedback.success(t('aligned.resourceSaved', { title }))
        return
      } catch (err: unknown) {
        const status = (err as { response?: { status?: number } })?.response?.status
        if (status !== 404 && status !== 405 && status !== 501) {
          throw err
        }
        // fallback to direct /resources endpoint only when apply-action is unsupported (404/405/501)
      }
    }
    await httpClient.post('/resources', {
      category: '教案',
      title,
      class_id: classroom.activeClassId || null,
      tags: ['AI'],
      content
    })
    feedback.success(t('aligned.resourceSaved', { title }))
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.ai_chat_failed_to_save_lesson'))
  } finally {
    savingResourceId.value = null
  }
}

function exportMarkdown(m: ChatMessageItem) {
  const blob = new Blob([m.content], { type: 'text/markdown;charset=utf-8' })
  const firstHeading = (m.content.split('\n').find((l) => l.trim().length > 0) || selectedSkill.value)
    .replace(/^[#\s*>-]+/, '')
    .trim()
    .slice(0, 28)
  const prefix = firstHeading || selectedSkill.value || 'ai-note'
  triggerBlobDownload(blob, `${prefix}-${new Date().toISOString().slice(0, 10)}.md`)
  feedback.success(t('pages.ai_chat_markdown_exported'))
}

function scrollFeedToBottom() {
  void nextTick(() => {
    if (feedRef.value) feedRef.value.scrollTop = feedRef.value.scrollHeight
  })
}

function scheduleScrollFeedToBottom() {
  if (scrollRafId !== null) return
  scrollRafId = requestAnimationFrame(() => {
    scrollRafId = null
    scrollFeedToBottom()
  })
}

function clearAttachedImage(resetCompressor = true) {
  uploadSeq += 1
  if (uploadAbort) {
    uploadAbort.abort()
    uploadAbort = null
  }
  uploadingImage.value = false
  attachedImage.value = null
  if (resetCompressor) composerRef.value?.clearCompressor(false)
}

async function onCompressedImageSelected(items: CompressedImageItem[]) {
  const item = items[0]
  if (!item) return
  const seq = ++uploadSeq
  if (uploadAbort) uploadAbort.abort()
  const localAbort = new AbortController()
  uploadAbort = localAbort
  uploadingImage.value = true
  try {
    const fd = new FormData()
    fd.append('file', item.file)
    const resp = await httpClient.post<ApiEnvelope<{ id: string; original_filename?: string }>>(
      '/files/upload',
      fd,
      { signal: localAbort.signal }
    )
    if (seq !== uploadSeq || isUnmounted) return
    const fileId = resp.data?.data?.id
    if (!fileId) throw new Error('missing file id')
    attachedImage.value = { fileId, filename: resp.data.data.original_filename || item.file.name }
  } catch (err: unknown) {
    if (seq !== uploadSeq || isUnmounted || localAbort.signal.aborted || axios.isCancel(err)) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    clearAttachedImage(true)
    feedback.error(msg || t('pages.ai_chat_image_upload_failed_please'))
  } finally {
    if (uploadAbort === localAbort) uploadAbort = null
    if (seq === uploadSeq) uploadingImage.value = false
  }
}

function onCompressorError(message: string) {
  feedback.warning(message)
}

function stopStream(notify = false) {
  const wasActive = sending.value || Boolean(streamAbort)
  activeStreamSeq += 1
  if (streamAbort) {
    streamAbort.abort()
    streamAbort = null
  }
  sending.value = false
  if (notify && wasActive && !isUnmounted) feedback.info(t('pages.ai_chat_stopped'))
}

function consumeInitialConversationId(cid: string) {
  consumedInitialConvId.value = cid
  emit('consumed-conversation-id', cid)
}

function startNewChat() {
  if (props.initialConversationId && props.initialConversationId !== consumedInitialConvId.value) {
    consumeInitialConversationId(props.initialConversationId)
  }
  stopStream(false)
  clearAttachedImage()
  messageLoadSeq += 1
  activeConvId.value = ''
  messages.value = []
}

function selectConversation(conv: ConversationItem) {
  if (props.initialConversationId && props.initialConversationId !== consumedInitialConvId.value) {
    consumeInitialConversationId(props.initialConversationId)
  }
  stopStream(false)
  activeConvId.value = conv.id
  selectedSkill.value = conv.skill_name || 'lesson-planning'
  void loadMessages(conv.id)
}

async function renameConversation(conv: ConversationItem) {
  if (busyConvId.value) return
  let nextTitle = ''
  try {
    const res = await ElMessageBox.prompt(t('ux.renameConvPrompt'), t('ux.renameConv'), {
      inputValue: conv.title || '',
      confirmButtonText: t('common.confirm'),
      cancelButtonText: t('common.cancel'),
      inputValidator: (val: string) => {
        if (!val || !val.trim()) return t('ux.convTitleRequired')
        return true
      }
    })
    nextTitle = (res.value || '').trim()
  } catch {
    return
  }
  if (!nextTitle || nextTitle === conv.title) return
  busyConvId.value = conv.id
  try {
    await httpClient.patch(`/ai/conversations/${conv.id}`, { title: nextTitle })
    const target = conversations.value.find((item) => item.id === conv.id)
    if (target) target.title = nextTitle
    feedback.success(t('ux.convRenamed'))
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    busyConvId.value = null
  }
}

async function deleteConversation(conv: ConversationItem) {
  if (busyConvId.value) return
  const displayTitle = conv.title || t('pages.ai_chat_untitled_chat')
  try {
    await ElMessageBox.confirm(
      t('ux.deleteConvConfirmBody', { title: displayTitle }),
      t('ux.deleteConvConfirmTitle'),
      {
        type: 'warning',
        confirmButtonText: t('common.confirm'),
        cancelButtonText: t('common.cancel')
      }
    )
  } catch {
    return
  }
  busyConvId.value = conv.id
  try {
    await httpClient.delete(`/ai/conversations/${conv.id}`)
    const removedIdx = conversations.value.findIndex((item) => item.id === conv.id)
    if (removedIdx !== -1) conversations.value.splice(removedIdx, 1)
    if (activeConvId.value === conv.id) {
      stopStream(false)
      clearAttachedImage()
      messageLoadSeq += 1
      const fallbackConv = conversations.value[removedIdx] || conversations.value[removedIdx - 1] || null
      if (fallbackConv) {
        activeConvId.value = fallbackConv.id
        selectedSkill.value = fallbackConv.skill_name || 'lesson-planning'
        void loadMessages(fallbackConv.id)
      } else {
        activeConvId.value = ''
        messages.value = []
      }
    }
    feedback.success(t('ux.convDeleted'))
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    busyConvId.value = null
  }
}

async function loadSkills() {
  try {
    const items = await aiProvidersApi.listSkills()
    if (!isUnmounted && items.length > 0) dynamicSkills.value = items
  } catch {
    // fallback list remains active
  }
}

async function loadClassStudents(classId: string) {
  const seq = ++stuLoadSeq
  if (!classId) {
    students.value = []
    selectedStudentId.value = ''
    return
  }
  try {
    const list = await coreBusinessApi.listStudents(classId)
    if (seq !== stuLoadSeq || classroom.activeClassId !== classId) return
    students.value = list
    if (selectedStudentId.value && !list.some((s) => s.id === selectedStudentId.value)) {
      selectedStudentId.value = ''
    }
  } catch {
    if (seq === stuLoadSeq) students.value = []
  }
}

async function loadConversations(autoSelect = false) {
  const seq = ++convLoadSeq
  try {
    const r = await httpClient.get<ApiEnvelope<{ items: ConversationItem[] }>>('/ai/conversations')
    if (seq !== convLoadSeq) return
    conversations.value = r.data.data.items
    const requestedId = props.initialConversationId
    if (requestedId && requestedId !== consumedInitialConvId.value) {
      consumeInitialConversationId(requestedId)
      const matched = conversations.value.find((c) => c.id === requestedId)
      activeConvId.value = requestedId
      if (matched?.skill_name) selectedSkill.value = matched.skill_name
      await loadMessages(requestedId)
      return
    }
    if (autoSelect && conversations.value.length > 0 && !activeConvId.value) {
      const first = conversations.value[0]
      activeConvId.value = first.id
      selectedSkill.value = first.skill_name || 'lesson-planning'
      await loadMessages(activeConvId.value)
    }
  } catch {
    // handled centrally
  }
}

async function loadMessages(convId: string) {
  if (!convId) return
  const seq = ++messageLoadSeq
  try {
    const r = await httpClient.get<ApiEnvelope<{ items: ChatMessageItem[] }>>(`/ai/conversations/${convId}/messages`)
    if (seq !== messageLoadSeq) return
    messages.value = r.data.data.items
    scrollFeedToBottom()
  } catch {
    // ignore transient load failure
  }
}

async function onSend() {
  if (sending.value || uploadingImage.value) return
  if (props.providers.length === 0) {
    feedback.warning(t('ux.noModelConfiguredDesc'))
    emit('open-providers')
    return
  }
  const { sanitized: prompt, strippedCount } = sanitizePromptText(promptText.value)
  if (strippedCount > 0) {
    promptText.value = prompt
    feedback.warning(t('imageCompressor.base64Stripped'))
  }
  const currentImg = attachedImage.value
  if (!prompt && !currentImg) {
    feedback.warning(t('pages.ai_chat_enter_a_prompt_or'))
    return
  }
  const myStreamSeq = ++activeStreamSeq
  sending.value = true
  let localAbort: AbortController | null = null
  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null
  let streamFinishedCleanly = false
  try {
    let targetConvId = activeConvId.value
    let createdNewConv = false
    if (!targetConvId) {
      const created = await httpClient.post<ApiEnvelope<ConversationItem>>('/ai/conversations', {
        skill_name: selectedSkill.value,
        title: (prompt || currentImg?.filename || t('pages.ai_chat_image_analysis')).slice(0, 24),
        class_id: classroom.activeClassId || null
      })
      if (myStreamSeq !== activeStreamSeq) return
      const createdConv = created.data.data
      targetConvId = createdConv.id
      activeConvId.value = targetConvId
      createdNewConv = true
      if (!conversations.value.some((c) => c.id === createdConv.id)) {
        conversations.value.unshift(createdConv)
      }
    }

    const sessionStatus = await ensureFreshSessionStatus()
    if (myStreamSeq !== activeStreamSeq) return
    if (sessionStatus === 'transient') {
      feedback.warning(t('pages.network_temporarily_unavailable'))
      return
    }
    if (sessionStatus !== 'ok') return
    const displayContent = currentImg
      ? `${prompt || t('pages.ai_chat_please_analyze_this_image')}\n[${t('pages.ai_chat_image')}: ${currentImg.filename}]`
      : prompt
    promptText.value = ''
    clearAttachedImage()
    messages.value.push({
      id: `local-user-${Date.now()}`,
      role: 'user',
      content: displayContent,
      provider_type: null,
      model_name: null
    })
    const draftMsg = reactive<ChatMessageItem>({
      id: `local-ai-${Date.now()}`,
      role: 'assistant',
      content: '',
      provider_type: null,
      model_name: 'streaming'
    })
    messages.value.push(draftMsg)
    scrollFeedToBottom()

    localAbort = new AbortController()
    streamAbort = localAbort
    const locale = typeof window !== 'undefined' ? window.localStorage?.getItem('tc_locale') || 'zh-CN' : 'zh-CN'
    const apiBase = import.meta.env.VITE_API_BASE_URL || '/api/v1'
    const streamBody = JSON.stringify({
      prompt,
      provider_id: selectedProviderId.value || null,
      image_file_id: currentImg?.fileId || null,
      class_id: classroom.activeClassId || null,
      student_id: selectedStudentId.value || null,
      skill_name: selectedSkill.value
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
      return fetch(`${apiBase}/ai/conversations/${targetConvId}/chat/stream`, {
        method: 'POST',
        headers,
        body: streamBody,
        signal: localAbort!.signal
      })
    }

    const initialToken = tokenStorage.getAccess()
    let resp = await openStream(initialToken)
    if (resp.status === 401 && myStreamSeq === activeStreamSeq && !localAbort.signal.aborted) {
      const refreshedToken = await refreshSessionOnUnauthorized(initialToken || undefined)
      if (refreshedToken && myStreamSeq === activeStreamSeq && !localAbort.signal.aborted) {
        resp = await openStream(refreshedToken)
      }
    }

    if (!resp.ok || !resp.body) {
      throw new Error(await extractSseErrorMessage(resp, t('pages.ai_chat_ai_request_failed')))
    }

    reader = resp.body.getReader()
    const sseParser = createSseChatParser(t('pages.ai_chat_ai_request_failed'))
    const handleSseEvent = (evt: SseChatEvent) => {
      if (myStreamSeq !== activeStreamSeq) return
      if (evt.type === 'error') throw new Error(evt.message || t('pages.ai_chat_ai_request_failed'))
      if (evt.type === 'delta' && evt.text) {
        draftMsg.content += evt.text
        scheduleScrollFeedToBottom()
      } else if (evt.type === 'replace' && evt.text) {
        draftMsg.content = evt.text
        scheduleScrollFeedToBottom()
      } else if (evt.type === 'done') {
        if (evt.modelName) draftMsg.model_name = evt.modelName
        if (evt.repetitionHalted) feedback.warning(t('pages.ai_chat_repetition_halted'))
      }
    }
    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        streamFinishedCleanly = true
        break
      }
      if (myStreamSeq !== activeStreamSeq) break
      if (value) sseParser.push(value, handleSseEvent)
    }
    if (streamFinishedCleanly && myStreamSeq === activeStreamSeq) sseParser.flush(handleSseEvent)
    if (myStreamSeq === activeStreamSeq && targetConvId) {
      await loadMessages(targetConvId)
      if (!createdNewConv) {
        const idx = conversations.value.findIndex((c) => c.id === targetConvId)
        if (idx > 0) {
          const [moved] = conversations.value.splice(idx, 1)
          conversations.value.unshift(moved)
        }
      }
    }
  } catch (err: unknown) {
    localAbort?.abort()
    void reader?.cancel().catch(() => {})
    if (myStreamSeq === activeStreamSeq) {
      const idx = messages.value.findIndex((m) => m.model_name === 'streaming' && !m.content)
      if (idx !== -1) messages.value.splice(idx, 1)
    }
    if ((err as { name?: string })?.name === 'AbortError') {
      if (!isUnmounted && myStreamSeq === activeStreamSeq) feedback.info(t('pages.ai_chat_stopped'))
    } else if (!isUnmounted && myStreamSeq === activeStreamSeq) {
      const msg = (err as { message?: string })?.message
      feedback.error(msg || t('pages.ai_chat_ai_request_failed'))
    }
  } finally {
    if (!streamFinishedCleanly) {
      localAbort?.abort()
      void reader?.cancel().catch(() => {})
    }
    if (streamAbort === localAbort || (streamAbort && streamAbort.signal.aborted)) streamAbort = null
    if (myStreamSeq === activeStreamSeq) {
      streamAbort = null
      sending.value = false
    }
  }
}

const starterKeys = ['lesson', 'exam', 'comment', 'notice', 'homeroom', 'homework'] as const
const starterPrompts = computed(() =>
  starterKeys.map((k) => ({
    title: t(`ai.starter.${k}.title`),
    desc: t(`ai.starter.${k}.desc`),
    prompt: t(`ai.starter.${k}.prompt`)
  }))
)

function onVoiceTranscript(text: string) {
  promptText.value = promptText.value.trim() ? `${promptText.value.trim()} ${text}` : text
}

onMounted(() => {
  void loadSkills()
  if (auth.activeWorkspaceId) void loadConversations(true)
  if (classroom.activeClassId) void loadClassStudents(classroom.activeClassId)
})

onBeforeUnmount(() => {
  isUnmounted = true
  if (scrollRafId !== null) {
    cancelAnimationFrame(scrollRafId)
    scrollRafId = null
  }
  stopStream(false)
  clearAttachedImage()
})

watch(
  () => props.initialConversationId,
  (cid) => {
    if (!cid) {
      consumedInitialConvId.value = ''
      return
    }
    if (cid !== consumedInitialConvId.value) {
      consumeInitialConversationId(cid)
      if (cid !== activeConvId.value) {
        stopStream(false)
        activeConvId.value = cid
        const matched = conversations.value.find((c) => c.id === cid)
        if (matched?.skill_name) selectedSkill.value = matched.skill_name
        void loadMessages(cid)
        if (!matched) void loadConversations(false)
      }
    }
  }
)

watch(
  () => classroom.activeClassId,
  (cid) => {
    clearAttachedImage()
    selectedStudentId.value = ''
    void loadClassStudents(cid)
  }
)

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    selectedProviderId.value = ''
    convLoadSeq += 1
    conversations.value = []
    startNewChat()
    if (wsId) void loadConversations(true)
  }
)
</script>

<template>
  <div class="w21-shell">
    <AiConversationSidebar
      :conversations="conversations"
      :active-conv-id="activeConvId"
      :busy-conv-id="busyConvId"
      @new-chat="startNewChat"
      @refresh="loadConversations(false)"
      @select="selectConversation"
      @rename="renameConversation"
      @delete="deleteConversation"
    />

    <div class="w21-main">
      <div class="w21-ctx-bar">
        <div class="w21-ctx-controls">
          <el-select v-model="selectedSkill" size="small" filterable style="width: 175px">
            <el-option v-for="s in skills" :key="s.key" :value="s.key" :label="s.label" />
          </el-select>
          <el-select
            v-if="classroom.activeClassId"
            v-model="selectedStudentId"
            size="small"
            clearable
            filterable
            :placeholder="t('aligned.studentContextPlaceholder')"
            style="width: 170px"
          >
            <el-option v-for="stu in students" :key="stu.id" :value="stu.id" :label="`${stu.name} (${stu.student_no || '-'})`" />
          </el-select>
          <el-select v-model="selectedProviderId" size="small" clearable :placeholder="t('pages.ai_chat_default_model')" style="width: 200px">
            <el-option v-for="p in providers" :key="p.id" :value="p.id" :label="`${p.name} (${p.model_name})`" />
          </el-select>
        </div>
        <span class="w21-privacy-note">{{ t('pages.ai_chat_student_pii_auto_redacted') }}</span>
      </div>

      <div ref="feedRef" class="w21-feed">
        <el-alert
          v-if="providers.length === 0"
          type="warning"
          show-icon
          :closable="false"
          style="margin-bottom: 10px"
        >
          <template #title>
            <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap">
              <span>{{ t('ux.noModelConfiguredTitle') }} — {{ t('ux.noModelConfiguredDesc') }}</span>
              <el-button size="small" type="primary" plain @click="emit('open-providers')">
                {{ t('ux.goConfigureModel') }}
              </el-button>
            </div>
          </template>
        </el-alert>

        <section v-if="messages.length === 0" class="w21-welcome">
          <div class="w21-welcome-head">
            <strong>{{ t('pages.ai_chat_hello_i_am_your') }}</strong>
            <span>{{ t('pages.ai_chat_i_can_help_with') }}</span>
          </div>
          <div class="w21-starter-grid">
            <button
              v-for="(item, idx) in starterPrompts"
              :key="idx"
              type="button"
              class="w21-starter-card"
              @click="promptText = item.prompt; onSend()"
            >
              <strong>{{ item.title }}</strong>
              <span>{{ item.desc }}</span>
            </button>
          </div>
        </section>

        <AiChatMessageCard
          v-for="m in messages"
          :key="m.id"
          :message="m"
          :sending="sending"
          :has-active-conv="Boolean(activeConvId)"
          :has-active-class="Boolean(classroom.activeClassId)"
          :saving-resource-id="savingResourceId"
          :saving-homework-id="applyDialogsRef?.savingHomeworkId ?? null"
          :saving-note-id="applyDialogsRef?.savingNoteId ?? null"
          @copy="copyMessage"
          @save-resource="saveAsLessonResource"
          @save-homework="(msg) => applyDialogsRef?.openSaveHomework(msg)"
          @apply-student-note="(msg) => applyDialogsRef?.triggerApplyStudentNote(msg)"
          @export-md="exportMarkdown"
        />
      </div>

      <AiChatComposer
        ref="composerRef"
        v-model="promptText"
        :sending="sending"
        :uploading-image="uploadingImage"
        :has-attached-image="Boolean(attachedImage)"
        @select-image="onCompressedImageSelected"
        @clear-image="clearAttachedImage(false)"
        @image-error="onCompressorError"
        @voice-transcript="onVoiceTranscript"
        @send="onSend"
        @stop="stopStream(true)"
      />
    </div>

    <AiChatApplyDialogs
      ref="applyDialogsRef"
      :active-conv-id="activeConvId"
      :active-class-id="classroom.activeClassId"
      :students="students"
      :selected-student-id="selectedStudentId"
    />
  </div>
</template>

<style scoped src="./AiChatPanel.css"></style>
