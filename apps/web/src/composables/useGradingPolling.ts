import { onBeforeUnmount, onMounted, watch, type Ref } from 'vue'

export interface UseGradingPollingOptions {
  active: Ref<boolean>
  hasInFlightTasks: Ref<boolean>
  refresh: (force?: boolean) => Promise<boolean>
  baseMs?: number
  maxMs?: number
}

export function useGradingPolling(options: UseGradingPollingOptions) {
  const baseMs = options.baseMs ?? 4000
  const maxMs = options.maxMs ?? 30000
  let pollTimer: ReturnType<typeof setTimeout> | null = null
  let pollDelayMs = baseMs
  let pollInFlight = false
  let isUnmounted = false

  function clearPollTimer() {
    if (pollTimer !== null) {
      clearTimeout(pollTimer)
      pollTimer = null
    }
  }

  function shouldPollNow(): boolean {
    if (isUnmounted || !options.active.value || !options.hasInFlightTasks.value) return false
    if (typeof document !== 'undefined' && document.hidden) return false
    return true
  }

  function scheduleNextPoll() {
    clearPollTimer()
    if (!shouldPollNow() || pollInFlight) return
    pollTimer = setTimeout(async () => {
      pollTimer = null
      if (!shouldPollNow() || pollInFlight) return
      pollInFlight = true
      try {
        const ok = await options.refresh(false)
        pollDelayMs = ok ? baseMs : Math.min(maxMs, pollDelayMs * 2)
      } catch {
        pollDelayMs = Math.min(maxMs, pollDelayMs * 2)
      } finally {
        pollInFlight = false
        scheduleNextPoll()
      }
    }, pollDelayMs)
  }

  function resetPollBackoff() {
    pollDelayMs = baseMs
    if (shouldPollNow()) {
      scheduleNextPoll()
    }
  }

  function handleVisibilityChange() {
    if (typeof document !== 'undefined' && document.hidden) {
      clearPollTimer()
    } else {
      pollDelayMs = baseMs
      scheduleNextPoll()
    }
  }

  watch(
    [options.active, options.hasInFlightTasks],
    ([active, hasInFlight]) => {
      if (!active || !hasInFlight) {
        clearPollTimer()
        if (!hasInFlight) pollDelayMs = baseMs
        return
      }
      pollDelayMs = baseMs
      scheduleNextPoll()
    },
    { immediate: true }
  )

  onMounted(() => {
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
    }
    scheduleNextPoll()
  })

  onBeforeUnmount(() => {
    isUnmounted = true
    clearPollTimer()
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  })

  return {
    clearPollTimer,
    scheduleNextPoll,
    resetPollBackoff
  }
}
