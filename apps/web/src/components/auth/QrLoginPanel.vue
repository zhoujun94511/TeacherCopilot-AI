<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import QRCode from 'qrcode'
import { CircleCheckFilled, RefreshRight } from '@element-plus/icons-vue'
import { authApi, type AuthTokenData } from '@/api/modules/auth'
import { useI18n } from '@/i18n'
import { useFeedbackStore } from '@/stores/feedback'

const emit = defineEmits<{
  authenticated: [tokenPair: AuthTokenData]
}>()

const { t } = useI18n()
const feedback = useFeedbackStore()

type QrStatus = 'loading' | 'pending' | 'scanned' | 'expired' | 'cancelled' | 'error'

const status = ref<QrStatus>('loading')
const qrDataUrl = ref('')
const ticket = ref('')
const pollSecret = ref('')
const remainingSeconds = ref(120)
const scannedByName = ref('')
const scannedPlatform = ref('')

const POLL_BASE_MS = 1800
const POLL_MAX_BACKOFF_MS = 15000
let pollTimer: number | null = null
let countdownTimer: number | null = null
let activeRequestId = 0
let pollDelayMs = POLL_BASE_MS
let requestAbort: AbortController | null = null

function abortActiveRequest() {
  if (requestAbort) {
    requestAbort.abort()
    requestAbort = null
  }
}

function clearTimers() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
  if (countdownTimer !== null) {
    window.clearInterval(countdownTimer)
    countdownTimer = null
  }
}

const isLoading = computed(() => status.value === 'loading')

const platformLabel = computed(() => {
  const p = scannedPlatform.value.toLowerCase()
  if (p === 'ios') return 'iOS'
  if (p === 'android') return 'Android'
  return p || 'Mobile'
})

function scheduleNextPoll(reqId: number) {
  if (reqId !== activeRequestId) return
  if (status.value !== 'pending' && status.value !== 'scanned') return
  pollTimer = window.setTimeout(async () => {
    pollTimer = null
    if (reqId !== activeRequestId || !ticket.value || !pollSecret.value) return
    if (typeof document !== 'undefined' && document.hidden) {
      scheduleNextPoll(reqId)
      return
    }
    abortActiveRequest()
    const controller = new AbortController()
    requestAbort = controller
    try {
      const res = await authApi.pollQrLogin(ticket.value, pollSecret.value, controller.signal)
      if (reqId !== activeRequestId) return
      pollDelayMs = POLL_BASE_MS
      if (typeof res.expires_in === 'number' && res.expires_in >= 0) {
        remainingSeconds.value = res.expires_in
      }
      if (res.status === 'scanned') {
        status.value = 'scanned'
        scannedByName.value = res.scanned_by_name || ''
        scannedPlatform.value = res.scanned_platform || ''
      } else if (res.status === 'confirmed' && res.token_pair) {
        activeRequestId += 1
        clearTimers()
        emit('authenticated', res.token_pair)
        return
      } else if (res.status === 'cancelled') {
        activeRequestId += 1
        status.value = 'cancelled'
        clearTimers()
        return
      } else if (res.status === 'expired') {
        activeRequestId += 1
        status.value = 'expired'
        clearTimers()
        return
      }
    } catch {
      if (reqId !== activeRequestId || controller.signal.aborted) return
      pollDelayMs = Math.min(POLL_MAX_BACKOFF_MS, pollDelayMs * 2)
    } finally {
      if (requestAbort === controller) {
        requestAbort = null
      }
      scheduleNextPoll(reqId)
    }
  }, pollDelayMs)
}

async function initQr() {
  if (status.value === 'loading' && activeRequestId > 0) return
  clearTimers()
  abortActiveRequest()
  const reqId = ++activeRequestId
  pollDelayMs = POLL_BASE_MS
  status.value = 'loading'
  scannedByName.value = ''
  scannedPlatform.value = ''
  const controller = new AbortController()
  requestAbort = controller
  try {
    const data = await authApi.createQrLogin(controller.signal)
    if (reqId !== activeRequestId) return
    ticket.value = data.ticket
    pollSecret.value = data.poll_secret
    remainingSeconds.value = data.expires_in
    qrDataUrl.value = await QRCode.toDataURL(data.qr_content, {
      width: 212,
      margin: 2,
      errorCorrectionLevel: 'M',
      color: { dark: '#0f172a', light: '#ffffff' }
    })
    if (reqId !== activeRequestId) return
    status.value = 'pending'

    countdownTimer = window.setInterval(() => {
      if (remainingSeconds.value > 0) {
        remainingSeconds.value -= 1
      } else if (status.value === 'pending' || status.value === 'scanned') {
        activeRequestId += 1
        status.value = 'expired'
        clearTimers()
        abortActiveRequest()
      }
    }, 1000)

    scheduleNextPoll(reqId)
  } catch {
    if (reqId !== activeRequestId || controller.signal.aborted) return
    status.value = 'error'
    feedback.error(t('auth.qrLoadError'))
  } finally {
    if (requestAbort === controller) {
      requestAbort = null
    }
  }
}

onMounted(() => {
  void initQr()
})

onUnmounted(() => {
  activeRequestId += 1
  clearTimers()
  abortActiveRequest()
})
</script>

<template>
  <div class="qr-panel">
    <div class="qr-box">
      <img v-if="qrDataUrl" :src="qrDataUrl" alt="QR Login" class="qr-img" :class="{ dimmed: status !== 'pending' }" />
      <div v-else class="qr-placeholder">
        <span class="qr-placeholder-text">{{ t('auth.qrLoading') }}</span>
      </div>

      <div v-if="status === 'scanned'" class="qr-overlay scanned">
        <el-icon class="overlay-icon success"><CircleCheckFilled /></el-icon>
        <p class="overlay-title">{{ t('auth.qrScannedTitle') }}</p>
        <p v-if="scannedByName" class="overlay-sub">
          {{ t('auth.qrScannedBy', { name: scannedByName, platform: platformLabel }) }}
        </p>
      </div>

      <div v-else-if="status === 'expired' || status === 'cancelled' || status === 'error'" class="qr-overlay expired">
        <p class="overlay-title">
          {{ status === 'cancelled' ? t('auth.qrCancelled') : status === 'error' ? t('auth.qrLoadError') : t('auth.qrExpired') }}
        </p>
        <el-button type="primary" size="small" :icon="RefreshRight" :disabled="isLoading" @click="initQr">
          {{ t('auth.qrRefresh') }}
        </el-button>
      </div>
    </div>

    <p class="qr-tip">{{ t('auth.qrSubtitle') }}</p>

    <div class="qr-meta">
      <span v-if="status === 'pending' || status === 'scanned'" class="qr-countdown">
        {{ t('auth.qrCountdown', { seconds: remainingSeconds }) }}
      </span>
      <el-button link type="primary" size="small" :icon="RefreshRight" :disabled="isLoading" @click="initQr">
        {{ t('auth.qrRefresh') }}
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.qr-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 6px 0;
}

.qr-box {
  position: relative;
  width: 212px;
  height: 212px;
  border-radius: 14px;
  padding: 8px;
  background: #ffffff;
  border: 1px solid var(--tc-border-default);
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
  display: grid;
  place-items: center;
  overflow: hidden;
}

.qr-img {
  width: 100%;
  height: 100%;
  display: block;
  border-radius: 8px;
  transition: filter 0.2s ease, opacity 0.2s ease;
}

.qr-img.dimmed {
  filter: blur(4px);
  opacity: 0.25;
}

.qr-placeholder {
  display: grid;
  place-items: center;
  text-align: center;
  padding: 16px;
}

.qr-placeholder-text {
  font-size: 12px;
  color: var(--tc-text-secondary);
}

.qr-overlay {
  position: absolute;
  inset: 0;
  background: rgba(255, 255, 255, 0.9);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 16px;
  text-align: center;
}

.overlay-icon.success {
  font-size: 34px;
  color: #16a34a;
}

.overlay-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.overlay-sub {
  margin: 0;
  font-size: 12px;
  color: #475569;
}

.qr-tip {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--tc-text-secondary);
  text-align: center;
}

.qr-meta {
  display: flex;
  align-items: center;
  gap: 12px;
}

.qr-countdown {
  font-size: 12px;
  color: var(--tc-text-secondary);
  font-variant-numeric: tabular-nums;
}
</style>
