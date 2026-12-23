import { httpClient, type ApiEnvelope } from '@/api/client/http'

export type AiVendorKey =
  | 'anthropic'
  | 'qwen'
  | 'gemini'
  | 'deepseek'
  | 'openai'
  | 'ollama'
  | 'openai_compatible'
  | 'dify'

export interface ProviderPresetItem {
  key: AiVendorKey
  label: string
  protocol: string
  default_base_url: string
  default_model: string
  recommended_models: string[]
  requires_api_key: boolean
  supports_vision: boolean
  supports_thinking_control: boolean
  hint: string
  badge_color: string
}

export interface ProviderItem {
  id: string
  name: string
  provider_type: AiVendorKey
  base_url: string
  model_name: string
  api_key_set: boolean
  api_key_masked: string
  capabilities: Record<string, boolean>
  default_params: {
    temperature?: number
    stream?: boolean
    thinking_mode?: 'default' | 'limited' | 'suppress'
  }
  is_active: boolean
  is_default: boolean
}

export interface ProviderPayload {
  name: string
  provider_type: AiVendorKey
  base_url: string
  api_key?: string
  model_name: string
  default_params?: {
    temperature: number
    stream: boolean
    thinking_mode: 'default' | 'limited' | 'suppress'
  }
  is_default?: boolean
}

/** Infer canonical vendor key from model name or provider string. */
export function inferAiVendorKey(modelOrProvider?: string | null): AiVendorKey {
  const raw = String(modelOrProvider || '').trim().toLowerCase().replace(/_/g, '-')
  if (!raw) return 'openai_compatible'
  if (
    raw === 'anthropic' ||
    raw === 'qwen' ||
    raw === 'gemini' ||
    raw === 'deepseek' ||
    raw === 'openai' ||
    raw === 'ollama'
  ) {
    return raw
  }
  if (raw.includes('claude') || raw.includes('anthropic')) return 'anthropic'
  if (raw.includes('qwen') || raw.includes('tongyi') || raw.includes('通义')) return 'qwen'
  if (raw.includes('gemini')) return 'gemini'
  if (raw.includes('deepseek') || raw.includes('deep-seek')) return 'deepseek'
  if (/\bgpt[-_]?\d|chatgpt|^o[1349](-|$)/.test(raw) || raw.includes('openai')) return 'openai'
  if (raw.includes('ollama') || raw.includes('llama') || raw.includes('mistral')) return 'ollama'
  return 'openai_compatible'
}

export interface AiSkillItem {
  id: string
  name: string
  description: string
  category: string
  has_schema: boolean
}

export interface AsrStatusData {
  available: boolean
  engine?: string
  endpoint_configured?: boolean
  supported_formats?: string[]
  max_bytes?: number
}

export interface ProviderTestResult {
  ready: boolean
  message?: string
  status_code?: number | null
  latency_ms?: number | null
  resolved_endpoint?: string
  protocol?: string
  auth_header?: string
}

export const aiProvidersApi = {
  async listPresets(): Promise<ProviderPresetItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: ProviderPresetItem[] }>>('/ai/presets')
    return r.data.data.items
  },
  async listProviders(): Promise<ProviderItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: ProviderItem[] }>>('/ai/providers')
    return r.data.data.items
  },
  async createProvider(payload: ProviderPayload): Promise<ProviderItem> {
    const r = await httpClient.post<ApiEnvelope<ProviderItem>>('/ai/providers', payload)
    return r.data.data
  },
  async updateProvider(id: string, payload: Partial<ProviderPayload>): Promise<void> {
    await httpClient.put(`/ai/providers/${id}`, payload)
  },
  async activateProvider(id: string): Promise<void> {
    await httpClient.post(`/ai/providers/${id}/activate`, {})
  },
  async deleteProvider(id: string): Promise<void> {
    await httpClient.delete(`/ai/providers/${id}`)
  },
  async testProvider(id: string): Promise<ProviderTestResult> {
    const r = await httpClient.post<ApiEnvelope<ProviderTestResult>>(`/ai/providers/${id}/test`, {})
    return r.data.data
  },
  async listSkills(): Promise<AiSkillItem[]> {
    const r = await httpClient.get<ApiEnvelope<{ items: AiSkillItem[] }>>('/ai/skills')
    return r.data.data.items || []
  },
  async getAsrStatus(): Promise<AsrStatusData> {
    const r = await httpClient.get<ApiEnvelope<AsrStatusData>>('/ai/asr/status')
    return r.data.data
  }
}
