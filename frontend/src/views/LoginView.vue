<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { auth, authRequest, notifyAccountChange, readLogin, readTurnstileConfig, verifyEntry } from '../services/auth'
import LoginPreview from '../components/LoginPreview.vue'
import { catalogEnabled } from '../features/catalog/features'
import { catalogRoute } from '../services/navigation'

interface TurnstileApi {
  render(container: HTMLElement, options: Record<string, unknown>): string
  reset(id: string): void
  remove(id: string): void
}
declare global {
  interface Window {
    turnstile?: TurnstileApi
  }
}

const username = ref('')
const password = ref('')
const newPassword = ref('')
const confirmation = ref('')
const visible = ref(false)
const newPasswordVisible = ref(false)
const capsLockOn = ref(false)
const busy = ref(false)
const error = ref('')
const checking = ref(true)
const enabled = ref(false)
const token = ref('')
const verification = ref<'loading' | 'pending' | 'passed' | 'expired' | 'failed'>('loading')
const slot = ref<HTMLElement>()
const turnstileConfig = ref<{ enabled: boolean; siteKey: string; action: 'login' } | null>(null)
const changing = computed(() => !!auth.user?.must_change_password)

const verificationText = computed(
  () =>
    ({
      loading: '正在加载安全核验…',
      pending: '请完成安全核验',
      passed: '安全核验已通过',
      expired: '核验已过期，请重试',
      failed: '核验加载失败，请重试',
    })[verification.value],
)

const passwordChecks = computed(() => ({
  length: newPassword.value.length >= 12,
  matched: confirmation.value.length > 0 && newPassword.value === confirmation.value,
  distinct: newPassword.value.length > 0 && newPassword.value !== password.value,
}))

const passwordStrength = computed(() => {
  const value = newPassword.value
  if (!value) return { level: 0, label: '未输入', tone: 'neutral' }
  let score = 0
  if (value.length >= 12) score += 1
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score += 1
  if (/\d/.test(value) && /[^A-Za-z0-9]/.test(value)) score += 1
  if (score <= 1) return { level: 1, label: '较弱', tone: 'weak' }
  if (score === 2) return { level: 2, label: '中等', tone: 'medium' }
  return { level: 3, label: '强', tone: 'strong' }
})

const submitDisabled = computed(() => {
  if (busy.value) return true
  if (changing.value) {
    return !password.value || !passwordChecks.value.length || !passwordChecks.value.matched
  }
  return checking.value || (enabled.value && !token.value)
})

function updateCapsLock(event: KeyboardEvent) {
  capsLockOn.value = event.getModifierState?.('CapsLock') ?? false
}

let widget: string | undefined
let disposed = false
let rendering = false
let expiry: ReturnType<typeof setTimeout> | undefined
let sdk: HTMLScriptElement | undefined
let sdkTimeout: ReturnType<typeof setTimeout> | undefined
let cancelSdk: (() => void) | undefined

function clearToken() {
  token.value = ''
  if (expiry) clearTimeout(expiry)
}
function resetVerification() {
  clearToken()
  verification.value = 'pending'
  if (widget !== undefined) window.turnstile?.reset(widget)
}

async function ensureTurnstileSdk() {
  if (window.turnstile) return
  await new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-zg-turnstile="1"]')
    if (existing) {
      if (window.turnstile) {
        resolve()
        return
      }
      const onLoad = () => {
        if (sdkTimeout) clearTimeout(sdkTimeout)
        resolve()
      }
      const onError = () => {
        if (sdkTimeout) clearTimeout(sdkTimeout)
        reject(new Error('SDK unavailable'))
      }
      existing.addEventListener('load', onLoad, { once: true })
      existing.addEventListener('error', onError, { once: true })
      cancelSdk = () => reject(new Error('Disposed'))
      sdkTimeout = setTimeout(() => reject(new Error('SDK timeout')), 15000)
      return
    }
    sdk = document.createElement('script')
    sdk.dataset.zgTurnstile = '1'
    sdk.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
    sdk.async = true
    sdk.onload = () => {
      if (sdkTimeout) clearTimeout(sdkTimeout)
      resolve()
    }
    sdk.onerror = () => {
      if (sdkTimeout) clearTimeout(sdkTimeout)
      reject(new Error('SDK unavailable'))
    }
    cancelSdk = () => reject(new Error('Disposed'))
    sdkTimeout = setTimeout(() => reject(new Error('SDK timeout')), 15000)
    document.head.appendChild(sdk)
  })
}

async function renderTurnstileWidget() {
  if (disposed || changing.value || rendering || widget !== undefined) return
  const configuration = turnstileConfig.value
  if (!configuration || !slot.value) return
  rendering = true
  verification.value = 'loading'
  try {
    await ensureTurnstileSdk()
    if (disposed || changing.value || !slot.value || !window.turnstile) return
    if (widget !== undefined) window.turnstile.remove(widget)
    widget = window.turnstile.render(slot.value, {
      sitekey: configuration.siteKey,
      action: 'login',
      theme: 'light',
      size: 'flexible',
      callback: (value: string) => {
        if (disposed) return
        clearToken()
        token.value = value
        verification.value = 'passed'
        expiry = setTimeout(() => {
          clearToken()
          password.value = ''
          verification.value = 'expired'
        }, 290000)
      },
      'expired-callback': () => {
        clearToken()
        password.value = ''
        verification.value = 'expired'
      },
      'error-callback': () => {
        clearToken()
        password.value = ''
        verification.value = 'failed'
      },
    })
    verification.value = 'pending'
  } catch {
    if (!disposed) verification.value = 'failed'
  } finally {
    rendering = false
  }
}

async function mountVerification() {
  if (changing.value || disposed) {
    checking.value = false
    return
  }
  checking.value = true
  const configuration = await readTurnstileConfig()
  if (disposed) return
  turnstileConfig.value = configuration
  enabled.value = !!configuration
  checking.value = false
  if (!configuration || changing.value) return
  await nextTick()
  await renderTurnstileWidget()
}

function retryVerification() {
  password.value = ''
  if (widget !== undefined) resetVerification()
  else void mountVerification()
}

watch(slot, el => {
  if (el && turnstileConfig.value && !changing.value && widget === undefined) {
    void renderTurnstileWidget()
  }
})
watch(changing, value => {
  clearToken()
  if (widget !== undefined) {
    window.turnstile?.remove(widget)
    widget = undefined
  }
  if (!value) void mountVerification()
})

onMounted(() => {
  void mountVerification()
})
onScopeDispose(() => {
  disposed = true
  clearToken()
  cancelSdk?.()
  if (sdkTimeout) clearTimeout(sdkTimeout)
  if (widget !== undefined) window.turnstile?.remove(widget)
  if (sdk) {
    sdk.onload = null
    sdk.onerror = null
    sdk.remove()
  }
})

async function submit() {
  if (busy.value || (!changing.value && (checking.value || (enabled.value && !token.value)))) return
  error.value = ''
  if (changing.value && (newPassword.value.length < 12 || newPassword.value !== confirmation.value)) {
    error.value = '新密码至少 12 位，且两次输入必须一致。'
    return
  }
  busy.value = true
  const wasChanging = changing.value
  try {
    if (wasChanging) {
      await authRequest('/auth/password', {
        method: 'POST',
        body: JSON.stringify({ old_password: password.value, new_password: newPassword.value }),
      })
      auth.user = null
      window.location.hash = '/login'
    } else {
      if (enabled.value) {
        const value = token.value
        clearToken()
        await verifyEntry(value)
      }
      await authRequest('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: username.value, password: password.value }),
      })
      await readLogin()
      if (auth.error || !auth.user) throw new Error(auth.error || '登录状态尚未确认，请重新登录。')
      if (!auth.user.must_change_password) window.location.hash = catalogEnabled ? catalogRoute : '/workspace'
    }
    notifyAccountChange()
    if (wasChanging || (auth.user && !auth.user.must_change_password)) window.location.reload()
  } catch (value) {
    error.value = value instanceof Error ? value.message : '登录未完成，请稍后重试。'
    if (enabled.value && !wasChanging) resetVerification()
  } finally {
    password.value = ''
    newPassword.value = ''
    confirmation.value = ''
    busy.value = false
  }
}
</script>

<template>
  <main class="login-shell">
    <section class="login-frame" aria-labelledby="login-title">
      <LoginPreview />

      <section class="auth-pane">
        <a class="mobile-brand" href="#/login">
          <img class="mobile-brand-logo" src="/zhanggui-icon.png" width="32" height="32" alt="" />
          <span class="mobile-brand-name">掌柜智元</span>
        </a>

        <div class="auth-header">
          <div class="auth-badge-row">
            <span class="auth-eyebrow">掌柜智元 · 统一服务入口</span>
            <span v-if="changing" class="auth-state-pill">首次登录安全加固</span>
          </div>
          <h1 id="login-title" class="auth-title">{{ changing ? '设置你的专属密码' : '登录工作台' }}</h1>
          <p class="auth-desc">
            {{
              changing
                ? '首次登录或重置后需更新密码，完成后旧会话将自动退出，请使用新密码重新登录。'
                : '使用应用账号，访问商品目录、双轨溯源知识库与经营数据分析。'
            }}
          </p>
        </div>

        <div v-if="!auth.checked" class="auth-loading-card" role="status">
          <span class="spinner" aria-hidden="true"></span>
          <span>正在读取登录配置…</span>
        </div>

        <div v-else-if="auth.error" class="auth-error-state">
          <div class="alert-banner" role="alert">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="alert-icon"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>
            <span>{{ auth.error }}</span>
          </div>
          <button type="button" class="retry-link" @click="readLogin">重新读取登录状态</button>
        </div>

        <form v-else class="auth-form" @submit.prevent="submit">
          <div v-if="changing" class="account-chip">
            <span class="account-avatar" aria-hidden="true">{{ (auth.user?.display_name || auth.user?.username || 'U').slice(0, 1).toUpperCase() }}</span>
            <div class="account-meta">
              <strong>{{ auth.user?.display_name }}</strong>
              <span>{{ auth.user?.username }}</span>
            </div>
          </div>

          <div v-if="!changing" class="field">
            <label class="field-label" for="login-username">账号</label>
            <div class="input-box">
              <span class="input-icon" aria-hidden="true">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
              </span>
              <input
                id="login-username"
                v-model.trim="username"
                name="username"
                type="text"
                required
                autocomplete="username"
                maxlength="64"
                :disabled="busy"
                placeholder="请输入应用账号"
              />
            </div>
          </div>

          <div class="field">
            <div class="field-label-row">
              <label class="field-label" for="login-password">{{ changing ? '当前密码' : '密码' }}</label>
              <span v-if="capsLockOn" class="caps-warning" role="status">Caps Lock 已开启</span>
            </div>
            <div class="input-box">
              <span class="input-icon" aria-hidden="true">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
              </span>
              <input
                id="login-password"
                v-model="password"
                name="password"
                required
                :type="visible ? 'text' : 'password'"
                autocomplete="current-password"
                maxlength="128"
                :disabled="busy"
                placeholder="请输入密码"
                @keyup="updateCapsLock"
                @keydown="updateCapsLock"
              />
              <button
                type="button"
                class="pwd-toggle"
                :aria-pressed="visible"
                aria-label="切换密码可见性"
                @click="visible = !visible"
              >
                <svg v-if="!visible" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/></svg>
              </button>
            </div>
          </div>

          <template v-if="changing">
            <div class="field">
              <div class="field-label-row">
                <label class="field-label" for="login-new-password">新密码（至少 12 位）</label>
                <span v-if="newPassword" class="strength-label" :class="`tone-${passwordStrength.tone}`">
                  强度：{{ passwordStrength.label }}
                </span>
              </div>
              <div class="input-box">
                <span class="input-icon" aria-hidden="true">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>
                </span>
                <input
                  id="login-new-password"
                  v-model="newPassword"
                  required
                  :type="newPasswordVisible ? 'text' : 'password'"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="128"
                  :disabled="busy"
                  placeholder="请输入至少 12 位新密码"
                />
                <button
                  type="button"
                  class="pwd-toggle"
                  :aria-pressed="newPasswordVisible"
                  aria-label="切换新密码可见性"
                  @click="newPasswordVisible = !newPasswordVisible"
                >
                  <svg v-if="!newPasswordVisible" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>
                  <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/></svg>
                </button>
              </div>
              <div class="strength-bars" aria-hidden="true">
                <span :class="{ active: passwordStrength.level >= 1, [`tone-${passwordStrength.tone}`]: passwordStrength.level >= 1 }"></span>
                <span :class="{ active: passwordStrength.level >= 2, [`tone-${passwordStrength.tone}`]: passwordStrength.level >= 2 }"></span>
                <span :class="{ active: passwordStrength.level >= 3, [`tone-${passwordStrength.tone}`]: passwordStrength.level >= 3 }"></span>
              </div>
            </div>

            <div class="field">
              <label class="field-label" for="login-confirm-password">确认新密码</label>
              <div class="input-box">
                <span class="input-icon" aria-hidden="true">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>
                </span>
                <input
                  id="login-confirm-password"
                  v-model="confirmation"
                  required
                  :type="newPasswordVisible ? 'text' : 'password'"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="128"
                  :disabled="busy"
                  placeholder="请再次输入新密码"
                />
              </div>
              <ul class="pwd-checklist" aria-label="密码规则核对">
                <li :class="{ ok: passwordChecks.length }">至少 12 位字符</li>
                <li :class="{ ok: passwordChecks.matched }">两次输入一致</li>
                <li :class="{ ok: passwordChecks.distinct }">与当前密码不同</li>
              </ul>
            </div>
          </template>

          <section
            v-if="!changing && (enabled || checking)"
            class="turnstile-card"
            :data-state="checking ? 'loading' : verification"
            aria-label="登录安全核验"
            :aria-busy="checking || verification === 'loading'"
          >
            <div class="turnstile-head">
              <span class="turnstile-status" role="status" aria-live="polite">
                <span class="status-dot" aria-hidden="true"></span>
                {{ checking ? '正在读取安全核验配置…' : verificationText }}
              </span>
              <span class="turnstile-tag">Turnstile</span>
            </div>
            <div ref="slot" class="turnstile-mount" />
            <button
              v-if="verification === 'failed' || verification === 'expired'"
              type="button"
              class="retry-link"
              :disabled="busy"
              @click="retryVerification"
            >
              重新发起核验
            </button>
          </section>

          <div v-if="error" class="alert-banner" role="alert">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="alert-icon"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>
            <span>{{ error }}</span>
          </div>

          <button type="submit" class="submit-btn" :disabled="submitDisabled">
            <span v-if="busy" class="spinner is-light" aria-hidden="true"></span>
            <span>
              {{
                busy
                  ? '正在处理…'
                  : changing
                    ? '修改密码并重新登录'
                    : enabled && !token
                      ? '请先完成上方安全核验'
                      : '登录工作台'
              }}
            </span>
          </button>
        </form>

        <footer class="auth-footer">
          <span>不开放自助注册。账号开通、停用或密码重置请联系项目超级管理员。</span>
          <small>公网受邀验证与应用账号权限相互独立。</small>
        </footer>
      </section>
    </section>
  </main>
</template>

<style scoped>
.login-shell {
  --auth-bg: var(--color-surface-subtle);
  --auth-surface: var(--color-surface);
  --auth-subtle: var(--color-surface-subtle);
  --auth-border: color-mix(in srgb, var(--color-shadow) 10%, transparent);
  --auth-ink: var(--color-text);
  --auth-muted: var(--color-secondary);
  --auth-faint: var(--color-secondary);
  --auth-accent: var(--color-primary);
  --auth-accent-hover: var(--color-primary-hover);
  --auth-ring: color-mix(in srgb, var(--color-primary) 18%, transparent);

  color-scheme: light;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: clamp(20px, 3.5vw, 40px) clamp(16px, 3vw, 32px);
  box-sizing: border-box;
  color: var(--auth-ink);
  background:
    radial-gradient(circle at 12% 10%, color-mix(in srgb, var(--color-primary) 6%, transparent), transparent 36%),
    radial-gradient(circle at 88% 88%, color-mix(in srgb, var(--color-warning) 6%, transparent), transparent 34%),
    radial-gradient(color-mix(in srgb, var(--color-secondary) 22%, transparent) 1px, transparent 1px) 0 0 / 22px 22px,
    var(--auth-bg);
  font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
}

.login-frame {
  width: min(100%, 1088px);
  display: grid;
  grid-template-columns: minmax(0, 1.22fr) minmax(380px, 444px);
  background: var(--auth-surface);
  border: 1px solid var(--auth-border);
  border-radius: 18px;
  overflow: hidden;
  box-shadow: 0 20px 50px var(--color-border), 0 2px 8px color-mix(in srgb, var(--color-shadow) 3%, transparent);
}

.auth-pane {
  min-width: 0;
  padding: clamp(28px, 4vw, 44px) clamp(24px, 3.5vw, 40px);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 20px;
  border-left: 1px solid var(--auth-border);
  background: var(--auth-surface);
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 10px;
  text-decoration: none;
  color: var(--auth-ink);
  font-weight: 700;
  font-size: 16px;
}
.mobile-brand-logo { border-radius: 8px; }

.auth-header { display: flex; flex-direction: column; gap: 6px; }
.auth-badge-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.auth-eyebrow { font-size: 12px; font-weight: 600; color: var(--auth-accent); letter-spacing: 0.04em; }
.auth-state-pill { padding: 2px 8px; border-radius: 999px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); font-size: 11px; font-weight: 600; }
.auth-title { margin: 0; font-size: 24px; font-weight: 700; letter-spacing: -0.02em; color: var(--auth-ink); }
.auth-desc { margin: 0; font-size: 13.5px; line-height: 1.6; color: var(--auth-muted); }

.auth-loading-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--auth-subtle);
  color: var(--auth-muted);
  font-size: 13px;
}

.auth-form { display: flex; flex-direction: column; gap: 16px; }

.account-chip {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.account-avatar {
  width: 34px;
  height: 34px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-weight: 700;
  font-size: 14px;
}
.account-meta { display: flex; flex-direction: column; line-height: 1.35; }
.account-meta strong { font-size: 13.5px; color: var(--auth-ink); }
.account-meta span { font-size: 12px; color: var(--auth-faint); font-family: var(--font-mono, monospace); }

.field { display: flex; flex-direction: column; gap: 6px; }
.field-label-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.field-label { font-size: 13px; font-weight: 600; color: var(--color-text); }
.caps-warning { font-size: 11px; font-weight: 600; color: var(--color-warning); background: var(--color-warning-bg); padding: 1px 7px; border-radius: 999px; border: 1px solid var(--color-warning-border); }

.input-box {
  position: relative;
  display: flex;
  align-items: center;
  border: 1px solid var(--color-border-strong);
  border-radius: 10px;
  background: var(--color-surface);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.input-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px var(--auth-ring);
}
.input-icon {
  display: grid;
  place-items: center;
  padding-left: 12px;
  color: var(--color-secondary);
  flex-shrink: 0;
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  padding: 11px 12px;
  font-size: 14px;
  color: var(--auth-ink);
}
.input-box input::placeholder { color: var(--color-secondary); }
.input-box input:disabled { opacity: 0.6; cursor: not-allowed; }

.pwd-toggle {
  display: grid;
  place-items: center;
  padding: 8px 11px;
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  cursor: pointer;
  border-radius: 0 9px 9px 0;
}
.pwd-toggle:hover { color: var(--auth-ink); }
.pwd-toggle:focus-visible { outline: 2px solid var(--color-primary); outline-offset: -2px; }

.strength-label { font-size: 11.5px; font-weight: 600; }
.strength-label.tone-weak { color: var(--color-danger); }
.strength-label.tone-medium { color: var(--color-warning); }
.strength-label.tone-strong { color: var(--color-success); }
.strength-bars { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 2px; }
.strength-bars span { height: 4px; border-radius: 999px; background: var(--color-border); transition: background-color 0.2s ease; }
.strength-bars span.tone-weak { background: var(--color-danger); }
.strength-bars span.tone-medium { background: var(--color-warning); }
.strength-bars span.tone-strong { background: var(--color-success); }

.pwd-checklist {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  font-size: 12px;
  color: var(--color-secondary);
}
.pwd-checklist li::before { content: '○ '; color: var(--color-secondary); }
.pwd-checklist li.ok { color: var(--color-success); font-weight: 500; }
.pwd-checklist li.ok::before { content: '✓ '; color: var(--color-success); font-weight: 700; }

.turnstile-card {
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.turnstile-card[data-state='passed'] { border-color: var(--color-success-border); background: var(--color-success-bg); }
.turnstile-card[data-state='failed'],
.turnstile-card[data-state='expired'] { border-color: var(--color-danger-border); background: var(--color-danger-bg); }
.turnstile-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: var(--color-secondary); }
.turnstile-status { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; }
.status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--color-secondary); }
.turnstile-card[data-state='passed'] .status-dot { background: var(--color-success); }
.turnstile-card[data-state='failed'] .status-dot,
.turnstile-card[data-state='expired'] .status-dot { background: var(--color-danger); }
.turnstile-tag { font-size: 11px; color: var(--color-secondary); font-family: var(--font-mono, monospace); }
.turnstile-mount { min-height: 65px; }

.alert-banner {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
  font-size: 13px;
  line-height: 1.5;
}
.alert-icon { flex-shrink: 0; margin-top: 2px; }

.retry-link {
  align-self: flex-start;
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--color-primary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.retry-link:hover { text-decoration: underline; }

.submit-btn {
  width: 100%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 12px 18px;
  border: 0;
  border-radius: 10px;
  background: var(--auth-accent);
  color: var(--color-on-primary);
  font-size: 14.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, transform 0.12s ease, opacity 0.15s ease;
}
.submit-btn:hover:not(:disabled) { background: var(--auth-accent-hover); transform: translateY(-1px); }
.submit-btn:active:not(:disabled) { transform: translateY(0); }
.submit-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.submit-btn:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }

.spinner {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 2px solid var(--color-border-strong);
  border-top-color: var(--color-primary);
  animation: spin 0.75s linear infinite;
}
.spinner.is-light { border-color: color-mix(in srgb, var(--color-surface) 35%, transparent); border-top-color: var(--color-surface); }
@keyframes spin { to { transform: rotate(360deg); } }

.auth-footer {
  margin-top: 4px;
  padding-top: 16px;
  border-top: 1px solid var(--color-surface-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--auth-faint);
}
.auth-footer small { font-size: 11.5px; color: var(--color-secondary); }

@media (max-width: 900px) {
  .login-frame { grid-template-columns: 1fr; max-width: 460px; }
  .auth-pane { border-left: 0; }
  .mobile-brand { display: inline-flex; }
}
</style>
