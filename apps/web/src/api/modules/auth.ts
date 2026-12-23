import { httpClient, type ApiEnvelope } from '@/api/client/http'

export interface UserProfile {
  id: string
  username: string
  email: string
  display_name: string
  is_active: boolean
  is_platform_admin?: boolean
  created_at: string
}

export interface WorkspaceSummary {
  id: string
  name: string
  slug: string
  role: string
}

export interface AuthTokenData {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  device_id: string
  user: UserProfile
  workspaces: WorkspaceSummary[]
}

export interface QrLoginCreateData {
  ticket: string
  poll_secret: string
  qr_content: string
  expires_in: number
  expires_at: string
}

export interface QrLoginPollData {
  status: 'pending' | 'scanned' | 'confirmed' | 'cancelled' | 'expired'
  expires_in?: number
  scanned_by_name?: string | null
  scanned_platform?: 'android' | 'ios' | 'web' | string | null
  token_pair?: AuthTokenData
}

function getWebDeviceInfo(): { device_identifier: string; device_name: string } {
  let id = ''
  try {
    id = localStorage.getItem('tc_web_device_id') || ''
    if (!id) {
      id = `web-${crypto.randomUUID?.() || Math.random().toString(36).slice(2, 12)}`
      localStorage.setItem('tc_web_device_id', id)
    }
  } catch {
    id = 'web-browser'
  }
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent : ''
  const browser = /Edg\//.test(ua)
    ? 'Edge'
    : /Chrome\//.test(ua)
      ? 'Chrome'
      : /Safari\//.test(ua)
        ? 'Safari'
        : /Firefox\//.test(ua)
          ? 'Firefox'
          : 'Web Browser'
  const os = /Mac OS X/.test(ua) ? 'macOS' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : 'Desktop'
  return { device_identifier: id, device_name: `${browser} on ${os}` }
}

export const authApi = {
  async login(usernameOrEmail: string, password: string): Promise<AuthTokenData> {
    const dev = getWebDeviceInfo()
    const resp = await httpClient.post<ApiEnvelope<AuthTokenData>>('/auth/login', {
      username_or_email: usernameOrEmail,
      password,
      device_identifier: dev.device_identifier,
      device_name: dev.device_name,
      platform: 'web'
    })
    return resp.data.data
  },
  async register(payload: {
    username: string
    email: string
    password: string
    display_name: string
  }): Promise<AuthTokenData> {
    const dev = getWebDeviceInfo()
    const resp = await httpClient.post<ApiEnvelope<AuthTokenData>>('/auth/register', {
      ...payload,
      device_identifier: dev.device_identifier,
      device_name: dev.device_name,
      platform: 'web'
    })
    return resp.data.data
  },
  async createQrLogin(signal?: AbortSignal): Promise<QrLoginCreateData> {
    const dev = getWebDeviceInfo()
    const resp = await httpClient.post<ApiEnvelope<QrLoginCreateData>>(
      '/auth/qr-login/create',
      {
        device_identifier: dev.device_identifier,
        device_name: dev.device_name
      },
      signal ? { signal } : undefined
    )
    return resp.data.data
  },
  async pollQrLogin(ticket: string, pollSecret: string, signal?: AbortSignal): Promise<QrLoginPollData> {
    const resp = await httpClient.get<ApiEnvelope<QrLoginPollData>>(`/auth/qr-login/${encodeURIComponent(ticket)}`, {
      params: { poll_secret: pollSecret },
      ...(signal ? { signal } : {})
    })
    return resp.data.data
  },
  async me(): Promise<{ user: UserProfile; workspaces: WorkspaceSummary[]; is_platform_admin?: boolean }> {
    const resp = await httpClient.get<
      ApiEnvelope<{ user: UserProfile; workspaces: WorkspaceSummary[]; is_platform_admin?: boolean }>
    >('/auth/me')
    const data = resp.data.data
    if (typeof data.is_platform_admin === 'boolean' && data.user && data.user.is_platform_admin === undefined) {
      return {
        ...data,
        user: { ...data.user, is_platform_admin: data.is_platform_admin }
      }
    }
    return data
  },
  async logout(): Promise<void> {
    await httpClient.post('/auth/logout', {})
  }
}
