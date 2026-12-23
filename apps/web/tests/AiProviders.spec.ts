import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { inferAiVendorKey, type ProviderPresetItem } from '@/api/modules/aiProviders'
import ProviderPresetSelector from '@/components/business/ai/ProviderPresetSelector.vue'

describe('AI Multi-Vendor Support', () => {
  it('infers all 6 canonical vendors from model names', () => {
    expect(inferAiVendorKey('claude-sonnet-5-5')).toBe('anthropic')
    expect(inferAiVendorKey('qwen-flash')).toBe('qwen')
    expect(inferAiVendorKey('gemini-3.8-flash')).toBe('gemini')
    expect(inferAiVendorKey('deepseek-flash')).toBe('deepseek')
    expect(inferAiVendorKey('gpt-5')).toBe('openai')
    expect(inferAiVendorKey('llama3.2-vision')).toBe('ollama')
  })

  it('renders vendor preset cards and emits selected preset', async () => {
    const presets: ProviderPresetItem[] = [
      {
        key: 'anthropic',
        label: 'Anthropic Claude',
        protocol: 'anthropic_messages',
        default_base_url: 'https://api.anthropic.com/v1',
        default_model: 'claude-sonnet-5-5',
        recommended_models: ['claude-sonnet-5-5'],
        requires_api_key: true,
        supports_vision: true,
        supports_thinking_control: true,
        hint: 'Anthropic native protocol',
        badge_color: '#D97706'
      },
      {
        key: 'qwen',
        label: '通义千问 Qwen',
        protocol: 'openai_compatible',
        default_base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        default_model: 'qwen-flash',
        recommended_models: ['qwen-flash'],
        requires_api_key: true,
        supports_vision: true,
        supports_thinking_control: true,
        hint: 'DashScope',
        badge_color: '#6366F1'
      }
    ]
    const wrapper = mount(ProviderPresetSelector, {
      props: { presets },
      global: { plugins: [ElementPlus] }
    })
    const buttons = wrapper.findAll('button.preset-card')
    expect(buttons).toHaveLength(2)
    await buttons[0].trigger('click')
    expect(wrapper.emitted('select')?.[0]?.[0]).toEqual(presets[0])
  })
})
