import { reactive } from 'vue'

export interface AppUser { id: string; username: string; display_name: string; active: boolean; must_change_password: boolean; roles: string[]; permissions: string[]; avatar_preset: string; avatar_url: string | null }
export const auth = reactive({ checked: false, enabled: true, user: null as AppUser | null, error: '' })
const base = ((import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? '').replace(/\/$/, '')

export interface TurnstileConfig { enabled: boolean; siteKey: string; action: 'login' }
export async function readTurnstileConfig(): Promise<TurnstileConfig | null> {
  try {
    const response = await fetch('/__access/turnstile-config', { credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(5000) })
    if (!response.ok) return null
    const body = await response.json()
    return body.enabled === true && typeof body.siteKey === 'string' && /^[A-Za-z0-9_-]{10,}$/.test(body.siteKey) && body.action === 'login' ? body : null
  } catch { return null }
}
export async function verifyEntry(token: string) {
  const response = await fetch('/__access/verify', { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, action: 'login' }), signal: AbortSignal.timeout(15000) })
  const body = await response.json().catch(() => null)
  if (!response.ok || body?.verified !== true) throw new Error('安全核验未完成或已过期，请重新核验后登录。')
}

export async function authRequest<Result>(path: string, init: RequestInit = {}): Promise<Result> {
  const response = await fetch(`${base}/api/v1${path}`, { ...init, credentials: 'same-origin', cache: 'no-store', redirect: 'manual',
    headers: { 'Content-Type': 'application/json', ...init.headers }, signal: AbortSignal.timeout(20000) })
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) {
    if (body?.error?.code === 'ENTRY_VERIFICATION_REQUIRED') { auth.user = null; window.location.hash = '/login' }
    throw new Error(body?.error?.message ?? '请求未完成，请重新核对登录与服务状态。')
  }
  return body as Result
}

export async function readLogin() {
  auth.error = ''; auth.checked = false
  try {
    const status = await authRequest<{ enabled: boolean }>('/auth/status')
    if (typeof status.enabled !== 'boolean') throw new Error('登录配置响应不符合协议。')
    auth.enabled = status.enabled
    auth.user = null
    if (status.enabled) {
      const response = await fetch(`${base}/api/v1/auth/me`, { credentials: 'same-origin', cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(10000) })
      const body = await response.json().catch(() => null)
      if (response.status === 401) auth.user = null
      else if (!response.ok || !body?.user) throw new Error(body?.error?.message ?? '当前用户状态暂不可读取。')
      else auth.user = body.user
    }
  } catch (error) { auth.error = error instanceof Error ? error.message : '登录服务暂不可用。' }
  finally { auth.checked = true }
}

export function notifyAccountChange() { try { localStorage.setItem('zhanggui.auth.changed', crypto.randomUUID()) } catch {} }

export async function logout() {
  await authRequest('/auth/logout', { method: 'POST' })
  notifyAccountChange(); window.location.hash = '/login'; window.location.reload()
}
