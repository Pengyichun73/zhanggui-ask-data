<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { auth, authRequest, notifyAccountChange, readLogin, readTurnstileConfig, verifyEntry } from '../services/auth'
import LoginPreview from '../components/LoginPreview.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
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
const capsLock = ref(false)
const busy = ref(false)
const newPwdLenOk = computed(() => newPassword.value.length >= 12)
const newPwdMatchOk = computed(() => confirmation.value.length > 0 && newPassword.value === confirmation.value)

function onPasswordKeyup(event: KeyboardEvent) {
  if (typeof event.getModifierState === 'function') {
    capsLock.value = event.getModifierState('CapsLock')
  }
}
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
      window.location.hash = '/catalog'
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
          <img class="mobile-brand-logo" src="/zhanggui-icon.png" width="30" height="30" alt="" />
          <span class="mobile-brand-name">掌柜智元</span>
        </a>

        <span class="auth-eyebrow">掌柜智元 · 统一服务入口</span>
        <div class="auth-title-row">
          <h1 id="login-title" class="auth-title">{{ changing ? '设置你的专属密码' : '登录工作台' }}</h1>
          <StatusBadge v-if="changing" tone="warning" dot>首次登录或管理员重置后需修改密码</StatusBadge>
        </div>
        <p class="auth-desc">
          {{ changing ? '首次登录需更新密码，修改完成后旧会话将退出，请使用新密码重新登录。' : '使用应用账号，访问商品目录、知识库与经营数据分析。' }}
        </p>

        <p v-if="!auth.checked" class="auth-status-note" role="status">正在读取登录配置…</p>

        <div v-else-if="auth.error" class="auth-error-state">
          <div class="alert-banner" role="alert">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="alert-icon"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>
            <span>{{ auth.error }}</span>
          </div>
          <button type="button" class="retry-link" @click="readLogin">重新读取登录状态</button>
        </div>

        <form v-else class="auth-form" @submit.prevent="submit">
          <div v-if="changing" class="account-chip">
            <strong>{{ auth.user?.display_name }}</strong>
            <span>{{ auth.user?.username }}</span>
          </div>

          <div v-if="!changing" class="field">
            <label class="field-label" for="login-username">账号</label>
            <div class="input-box">
              <span class="input-icon" aria-hidden="true">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
              </span>
              <input
                id="login-username"
                v-model="username"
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
            <div class="field-header">
              <label class="field-label" for="login-password">{{ changing ? '当前密码' : '密码' }}</label>
              <span v-if="capsLock" class="caps-hint" role="status">已开启大写锁定</span>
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
                @keyup="onPasswordKeyup"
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
              <label class="field-label" for="login-new-password">新密码（至少 12 位）</label>
              <div class="input-box">
                <span class="input-icon" aria-hidden="true">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>
                </span>
                <input
                  id="login-new-password"
                  v-model="newPassword"
                  required
                  type="password"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="128"
                  :disabled="busy"
                  placeholder="请输入至少 12 位新密码"
                  @keyup="onPasswordKeyup"
                />
              </div>
              <div class="pwd-rules" aria-live="polite">
                <span class="pwd-rule" :class="newPwdLenOk ? 'is-ok' : newPassword.length ? 'is-bad' : ''">
                  {{ newPwdLenOk ? '✓' : '○' }} 长度 ≥ 12 位（当前 {{ newPassword.length }} 位）
                </span>
                <span class="pwd-rule" :class="newPwdMatchOk ? 'is-ok' : confirmation.length ? 'is-bad' : ''">
                  {{ newPwdMatchOk ? '✓' : '○' }} 两次输入一致
                </span>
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
                  type="password"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="128"
                  :disabled="busy"
                  placeholder="请再次输入新密码"
                  @keyup="onPasswordKeyup"
                />
              </div>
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
              <span role="status" aria-live="polite">{{ checking ? '正在读取安全核验配置…' : verificationText }}</span>
              <span class="turnstile-tag">Cloudflare Turnstile</span>
            </div>
            <div ref="slot" class="turnstile-mount" />
            <button
              v-if="verification === 'failed' || verification === 'expired'"
              type="button"
              class="retry-link"
              :disabled="busy"
              @click="retryVerification"
            >重新发起核验</button>
          </section>

          <div v-if="error" class="alert-banner" role="alert">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="alert-icon"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>
            <span>{{ error }}</span>
          </div>

          <button
            type="submit"
            class="submit-btn"
            :disabled="busy || (!changing && (checking || (enabled && !token)))"
          >
            {{ busy ? '正在处理…' : changing ? '修改密码并重新登录' : enabled && !token ? '请先完成上方安全核验' : '登录工作台' }}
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
  color-scheme: light;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: clamp(20px, 3.5vw, 40px) clamp(16px, 3vw, 32px);
  box-sizing: border-box;
  color: #0f172a;
  background:
    radial-gradient(rgba(148, 163, 184, 0.24) 1px, transparent 1px) 0 0 / 22px 22px,
    #f8fafc;
  font-family: var(--font-sans);
}

.login-frame {
  width: min(100%, 1180px);
  min-height: 668px;
  display: grid;
  grid-template-columns: minmax(0, 1.38fr) minmax(380px, 444px);
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.11);
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

.auth-pane {
  min-width: 0;
  background: #ffffff;
  padding: 40px 36px 28px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 9px;
  margin-bottom: 24px;
  color: #0f172a;
  text-decoration: none;
}
.mobile-brand-logo {
  display: block;
  width: 30px;
  height: 30px;
  border-radius: 8px;
}
.mobile-brand-name {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.auth-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  letter-spacing: 0.02em;
}
.auth-title {
  margin: 8px 0 6px;
  font-size: 24px;
  line-height: 1.3;
  letter-spacing: -0.025em;
  font-weight: 700;
  color: #0f172a;
}
.auth-desc {
  margin: 0 0 24px;
  font-size: 13px;
  line-height: 1.6;
  color: #64748b;
}

.auth-status-note {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}
.auth-error-state {
  display: grid;
  gap: 12px;
}

.auth-form {
  display: grid;
  gap: 16px;
}

.account-chip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  font-size: 13px;
}
.account-chip strong {
  color: #0f172a;
}
.account-chip span {
  color: #64748b;
  font-family: var(--font-mono);
  font-size: 12px;
}

.field {
  display: grid;
  gap: 6px;
}
.field-label {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 42px;
  padding: 0 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:hover {
  border-color: #94a3b8;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-icon {
  color: #94a3b8;
  flex-shrink: 0;
  display: grid;
  place-items: center;
}
.input-box:focus-within .input-icon {
  color: #2563eb;
}
.input-box input {
  width: 100%;
  min-width: 0;
  height: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  color: #0f172a;
  font-size: 14px;
}
.input-box input:focus,
.input-box input:focus-visible {
  outline: none;
  border: 0;
  box-shadow: none;
}
.input-box input::placeholder {
  color: #94a3b8;
}
.pwd-toggle {
  border: 0;
  background: transparent;
  color: #64748b;
  padding: 4px;
  border-radius: 6px;
  cursor: pointer;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.pwd-toggle:hover {
  color: #0f172a;
  background: #f1f5f9;
}

.turnstile-card {
  padding: 12px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  display: grid;
  gap: 10px;
  min-width: 0;
  transition: background-color 160ms ease, border-color 160ms ease;
}
.turnstile-card[data-state='passed'] {
  background: #f0fdf4;
  border-color: #bbf7d0;
}
.turnstile-card[data-state='expired'],
.turnstile-card[data-state='failed'] {
  background: #fffbeb;
  border-color: #fde68a;
}
.turnstile-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 500;
  color: #475569;
}
.turnstile-card[data-state='passed'] .turnstile-head {
  color: #15803d;
}
.turnstile-card[data-state='expired'] .turnstile-head,
.turnstile-card[data-state='failed'] .turnstile-head {
  color: #92400e;
}
.turnstile-tag {
  font-size: 11px;
  color: #64748b;
  white-space: nowrap;
}
.turnstile-mount {
  min-width: 0;
}

.retry-link {
  justify-self: start;
  border: 0;
  background: none;
  padding: 0;
  color: #2563eb;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.retry-link:hover {
  text-decoration: underline;
}

.alert-banner {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid #fecaca;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12.5px;
  line-height: 1.55;
}
.alert-icon {
  flex-shrink: 0;
  margin-top: 2px;
}

.submit-btn {
  height: 42px;
  border-radius: 8px;
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, opacity 140ms ease;
}
.submit-btn:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.submit-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.auth-footer {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #64748b;
}
.auth-footer small {
  font-size: 11px;
  color: #94a3b8;
}

button:focus-visible,
a:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.field-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.caps-hint {
  font-size: 11px;
  font-weight: 600;
  color: #b45309;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 999px;
  padding: 1px 8px;
  line-height: 1.5;
}
.pwd-rules {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-top: 2px;
}
.pwd-rule {
  font-size: 11.5px;
  color: #64748b;
  transition: color 120ms ease;
}
.pwd-rule.is-ok {
  color: #15803d;
  font-weight: 600;
}
.pwd-rule.is-bad {
  color: #b91c1c;
}

@media (max-width: 960px) {
  .login-frame {
    grid-template-columns: 1fr;
    max-width: 460px;
    min-height: auto;
  }
  .mobile-brand {
    display: inline-flex;
  }
  .auth-pane {
    padding: 32px 26px 24px;
  }
}
@media (max-width: 420px) {
  .auth-pane {
    padding: 26px 18px 20px;
  }
}
</style>
