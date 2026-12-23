import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { clearAesSession } from '@/utils/aesTransport'

export interface AesWhitelistConfig {
  enabled: boolean
  enforce_required: boolean
  whitelist_paths: string[]
  encrypted_paths: string[]
  immutable_whitelist_paths?: string[]
  mandatory_encrypted_paths?: string[]
}

export interface AesWhitelistUpdatePayload {
  whitelist_paths: string[]
  encrypted_paths: string[]
  enforce_required: boolean
}

export const securityApi = {
  async getAesWhitelist(): Promise<AesWhitelistConfig> {
    const resp = await httpClient.get<ApiEnvelope<AesWhitelistConfig>>('/security/aes-whitelist')
    return resp.data.data
  },
  async updateAesWhitelist(payload: AesWhitelistUpdatePayload): Promise<AesWhitelistConfig> {
    const resp = await httpClient.put<ApiEnvelope<AesWhitelistConfig>>('/security/aes-whitelist', payload)
    clearAesSession()
    return resp.data.data
  }
}
