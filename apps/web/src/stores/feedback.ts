import { defineStore } from 'pinia'
import { ref } from 'vue'

export type FeedbackType = 'success' | 'warning' | 'danger' | 'info'

export interface FeedbackToast {
  id: number
  type: FeedbackType
  title?: string
  message: string
  timeout: number
  actionLabel?: string
  onAction?: () => void
}

export interface FeedbackOptions {
  title?: string
  timeout?: number
  actionLabel?: string
  onAction?: () => void
}

let nextId = 1

export const useFeedbackStore = defineStore('feedback', () => {
  const toasts = ref<FeedbackToast[]>([])

  function push(type: FeedbackType, message: string, options: FeedbackOptions = {}) {
    // Deduplicate identical active toast messages
    const existing = toasts.value.find((t) => t.type === type && t.message === message)
    if (existing) return existing.id

    const id = nextId++
    toasts.value.push({
      id,
      type,
      title: options.title,
      message,
      timeout: options.timeout ?? (type === 'danger' ? 5000 : 3500),
      actionLabel: options.actionLabel,
      onAction: options.onAction
    })
    if (toasts.value.length > 4) {
      toasts.value.shift()
    }
    return id
  }

  function remove(id: number) {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }

  return {
    toasts,
    push,
    remove,
    success: (msg: string, opts?: FeedbackOptions) => push('success', msg, opts),
    warning: (msg: string, opts?: FeedbackOptions) => push('warning', msg, opts),
    error: (msg: string, opts?: FeedbackOptions) => push('danger', msg, opts),
    info: (msg: string, opts?: FeedbackOptions) => push('info', msg, opts)
  }
})
