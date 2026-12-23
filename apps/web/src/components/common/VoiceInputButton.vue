<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Microphone } from '@element-plus/icons-vue'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { aiProvidersApi } from '@/api/modules/aiProviders'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'

const props = withDefaults(
  defineProps<{
    disabled?: boolean
    size?: 'small' | 'default' | 'large'
  }>(),
  { disabled: false, size: 'default' }
)

const emit = defineEmits<{
  (e: 'transcript', text: string): void
}>()

interface BrowserSpeechRecognition {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((ev: { results: ArrayLike<{ 0: { transcript: string }; isFinal?: boolean }> }) => void) | null
  onerror: ((ev: { error?: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
}

const feedback = useFeedbackStore()
const { locale, t } = useI18n()

const MAX_VOICE_SECONDS = 60
const recording = ref(false)
const transcribing = ref(false)
const asrAvailable = ref<boolean | null>(null)
const hasBrowserSpeech = computed(() => typeof window !== 'undefined' && Boolean(getSpeechCtor()))
const isVoiceUnavailable = computed(() => asrAvailable.value === false && !hasBrowserSpeech.value)
const buttonDisabled = computed(() => props.disabled || isVoiceUnavailable.value)
const buttonTooltip = computed(() => {
  if (isVoiceUnavailable.value) return t('aligned.asrUnavailableTooltip')
  return recording.value ? t('pages.voice_input_stop_voice_input_2') : t('pages.voice_input_voice_input')
})

let asrStatusChecked = false
async function checkAsrStatus(): Promise<boolean | null> {
  if (asrStatusChecked) return asrAvailable.value
  asrStatusChecked = true
  try {
    const status = await aiProvidersApi.getAsrStatus()
    if (!isUnmounted) {
      asrAvailable.value = Boolean(status?.available)
    }
    return asrAvailable.value
  } catch {
    return null
  }
}

onMounted(() => {
  void checkAsrStatus()
})
let speechRec: BrowserSpeechRecognition | null = null
let mediaRecorder: MediaRecorder | null = null
let mediaStream: MediaStream | null = null
let audioChunks: Blob[] = []
let recordingStartedAt = 0
let maxDurationTimer: ReturnType<typeof setTimeout> | null = null

function clearMaxDurationTimer() {
  if (maxDurationTimer) {
    clearTimeout(maxDurationTimer)
    maxDurationTimer = null
  }
}

function getSpeechCtor(): (new () => BrowserSpeechRecognition) | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => BrowserSpeechRecognition
    webkitSpeechRecognition?: new () => BrowserSpeechRecognition
  }
  return w.SpeechRecognition || w.webkitSpeechRecognition || null
}

function stopMediaStream() {
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop())
    mediaStream = null
  }
}

async function uploadToServerAsr(blob: Blob) {
  transcribing.value = true
  try {
    const ext = blob.type.includes('mp4') ? 'm4a' : 'webm'
    const fd = new FormData()
    fd.append('file', blob, `voice_${Date.now()}.${ext}`)
    fd.append('language', locale.value.startsWith('en') ? 'en' : 'zh')
    const resp = await httpClient.post<ApiEnvelope<{ text: string }>>('/ai/asr/transcribe', fd, {
      timeout: 60000
    })
    if (isUnmounted) return
    const text = (resp.data?.data?.text || '').trim()
    if (text) {
      emit('transcript', text)
    } else {
      feedback.info(t('pages.voice_input_no_clear_speech_detected'))
    }
  } catch (err: unknown) {
    if (isUnmounted) return
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.warning(msg || t('pages.voice_input_speech_recognition_service_unava'))
  } finally {
    transcribing.value = false
  }
}

let startingRecorder = false
let isUnmounted = false

async function startServerRecorder() {
  if (startingRecorder || recording.value) return
  if (asrAvailable.value === null) {
    await checkAsrStatus()
  }
  if (asrAvailable.value === false) {
    if (getSpeechCtor()) {
      startBrowserSpeech()
      return
    }
    feedback.warning(t('aligned.asrUnavailableTooltip'))
    return
  }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    const isInsecureHttp = window.location.protocol === 'http:' && !['localhost', '127.0.0.1'].includes(window.location.hostname)
    feedback.warning(
      isInsecureHttp
        ? t('pages.voice_input_browser_blocks_microphone_on')
        : t('pages.voice_input_microphone_recording_not_support')
    )
    return
  }
  startingRecorder = true
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    if (isUnmounted) {
      stream.getTracks().forEach((tr) => tr.stop())
      return
    }
    mediaStream = stream
    audioChunks = []
    const preferredMime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(
      (mt) => typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(mt)
    )
    mediaRecorder = preferredMime ? new MediaRecorder(mediaStream, { mimeType: preferredMime }) : new MediaRecorder(mediaStream)
    mediaRecorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) audioChunks.push(ev.data)
    }
    mediaRecorder.onstop = () => {
      clearMaxDurationTimer()
      const elapsedMs = Date.now() - recordingStartedAt
      const mimeType = mediaRecorder?.mimeType || preferredMime || 'audio/webm'
      const blob = new Blob(audioChunks, { type: mimeType })
      stopMediaStream()
      recording.value = false
      if (elapsedMs < 450 || blob.size < 1024) {
        feedback.info(t('pages.voice_input_no_clear_speech_detected'))
        return
      }
      void uploadToServerAsr(blob)
    }
    recordingStartedAt = Date.now()
    mediaRecorder.start(250)
    recording.value = true
    clearMaxDurationTimer()
    maxDurationTimer = setTimeout(() => {
      if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        feedback.info(t('pages.voice_input_max_duration_reached'))
        mediaRecorder.stop()
      }
    }, MAX_VOICE_SECONDS * 1000)
  } catch {
    stopMediaStream()
    feedback.warning(t('pages.voice_input_microphone_permission_denied'))
  } finally {
    startingRecorder = false
  }
}

function startBrowserSpeech(): boolean {
  const SpeechCtor = getSpeechCtor()
  if (!SpeechCtor) return false
  try {
    const rec = new SpeechCtor()
    rec.lang = locale.value.startsWith('en') ? 'en-US' : 'zh-CN'
    rec.continuous = false
    rec.interimResults = false
    rec.onresult = (ev) => {
      const parts: string[] = []
      for (let i = 0; i < ev.results.length; i += 1) {
        const txt = ev.results[i]?.[0]?.transcript?.trim()
        if (txt) parts.push(txt)
      }
      if (parts.length > 0) {
        emit('transcript', parts.join(' '))
      }
    }
    rec.onerror = () => {
      recording.value = false
      speechRec = null
      if (asrAvailable.value !== false) {
        void startServerRecorder()
      }
    }
    rec.onend = () => {
      recording.value = false
      speechRec = null
    }
    speechRec = rec
    recording.value = true
    rec.start()
    return true
  } catch {
    speechRec = null
    recording.value = false
    return false
  }
}

function toggleVoice() {
  if (buttonDisabled.value || transcribing.value) return

  if (recording.value) {
    clearMaxDurationTimer()
    if (speechRec) {
      speechRec.stop()
      speechRec = null
    }
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
      mediaRecorder.stop()
    }
    recording.value = false
    return
  }

  // Prefer self-hosted faster-whisper ASR via MediaRecorder when available
  if (
    asrAvailable.value !== false &&
    typeof navigator.mediaDevices?.getUserMedia === 'function' &&
    typeof MediaRecorder !== 'undefined'
  ) {
    void startServerRecorder()
    return
  }

  if (startBrowserSpeech()) return

  void startServerRecorder()
}

onBeforeUnmount(() => {
  isUnmounted = true
  clearMaxDurationTimer()
  if (speechRec) {
    try {
      speechRec.stop()
    } catch {
      // ignore
    }
    speechRec = null
  }
  if (mediaRecorder) {
    mediaRecorder.onstop = null
    if (mediaRecorder.state !== 'inactive') {
      mediaRecorder.stop()
    }
  }
  stopMediaStream()
})
</script>

<template>
  <el-button
    :type="recording ? 'danger' : 'default'"
    :size="size"
    :plain="!recording"
    :loading="transcribing"
    :disabled="buttonDisabled"
    :icon="Microphone"
    :aria-label="recording ? t('pages.voice_input_stop_voice_input') : t('pages.voice_input_voice_input')"
    :title="buttonTooltip"
    class="voice-btn"
    @click="toggleVoice"
  >
    {{ recording ? t('pages.voice_input_listening') : t('pages.voice_input_voice') }}
  </el-button>
</template>

<style scoped>
.voice-btn {
  flex-shrink: 0;
}
</style>
