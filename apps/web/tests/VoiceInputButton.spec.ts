import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ElementPlus from 'element-plus'
import VoiceInputButton from '@/components/common/VoiceInputButton.vue'
import { setLocale } from '@/i18n'

describe('VoiceInputButton', () => {
  it('emits transcript from browser SpeechRecognition when available', async () => {
    setLocale('zh-CN')
    setActivePinia(createPinia())
    const callbacks: { onResult?: (ev: { results: Array<{ 0: { transcript: string } }> }) => void } = {}

    class MockSpeechRecognition {
      lang = ''
      continuous = false
      interimResults = false
      onresult: ((ev: { results: Array<{ 0: { transcript: string } }> }) => void) | null = null
      onerror: ((ev: { error?: string }) => void) | null = null
      onend: (() => void) | null = null
      start() {
        callbacks.onResult = this.onresult ?? undefined
      }
      stop() {
        this.onend?.()
      }
    }

    vi.stubGlobal('SpeechRecognition', MockSpeechRecognition)
    const wrapper = mount(VoiceInputButton, {
      global: { plugins: [ElementPlus] }
    })

    await wrapper.find('button').trigger('click')
    expect(wrapper.text()).toContain('聆听中')

    callbacks.onResult?.({ results: [{ 0: { transcript: '帮我写一份期中复习教案' } }] })
    expect(wrapper.emitted('transcript')?.[0]).toEqual(['帮我写一份期中复习教案'])

    vi.unstubAllGlobals()
  })
})
