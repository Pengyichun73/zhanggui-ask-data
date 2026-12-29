<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { auth, authRequest, notifyAccountChange, readLogin, readTurnstileConfig, verifyEntry } from '../services/auth'
import LoginPreview from '../components/LoginPreview.vue'
import { catalogEnabled } from '../features/catalog/features'
import { catalogRoute } from '../services/navigation'
import { currentTheme, selectTheme, themes } from '../services/theme'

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
const isDarkTheme = computed(() => currentTheme.value === 'dark' || currentTheme.value === 'emerald')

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
      theme: isDarkTheme.value ? 'dark' : 'light',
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
watch(isDarkTheme, () => {
  if (disposed || changing.value || rendering || widget === undefined || token.value) return
  window.turnstile?.remove(widget)
  widget = undefined
  void renderTurnstileWidget()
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
    <div class="login-ambient" aria-hidden="true">
      <span class="ambient-grid"></span>
      <span class="ambient-orb ambient-orb-primary"></span>
      <span class="ambient-orb ambient-orb-secondary"></span>
      <span class="ambient-beam"></span>
    </div>

    <section class="login-frame" aria-labelledby="login-title">
      <LoginPreview />

      <section class="auth-pane">
        <div class="auth-inner">
          <div class="auth-topbar">
            <a class="mobile-brand" href="#/login">
              <span class="mobile-brand-mark">
                <img class="mobile-brand-logo" src="/zhanggui-icon.png" width="28" height="28" alt="" />
              </span>
              <span class="mobile-brand-text">
                <span class="mobile-brand-name">掌柜智元</span>
                <span class="mobile-brand-sub">WORKSPACE</span>
              </span>
            </a>
            <div class="theme-switcher" role="group" aria-label="切换界面配色">
              <button
                v-for="theme in themes"
                :key="theme.id"
                type="button"
                class="theme-dot-btn"
                :class="{ 'is-active': currentTheme === theme.id }"
                :aria-pressed="currentTheme === theme.id"
                :title="theme.label"
                :aria-label="`切换到${theme.label}主题`"
                @click="selectTheme(theme.id)"
              >
                <span class="theme-swatch" :style="{ background: theme.themeColor }"></span>
                <span class="theme-dot-label">{{ theme.label.slice(0, 2) }}</span>
              </button>
            </div>
          </div>

          <div class="auth-header">
            <div class="auth-badge-row">
              <span class="auth-eyebrow">
                <span class="eyebrow-dot" aria-hidden="true"></span>
                <span>掌柜智元 · 统一服务入口</span>
              </span>
              <span v-if="changing" class="auth-state-pill">首次登录安全加固</span>
            </div>
            <h1 id="login-title" class="auth-title">{{ changing ? '设置你的专属密码' : '登录工作台' }}</h1>
            <p class="auth-desc">
              {{ changing
                ? '首次登录或重置后需更新密码，完成后旧会话将自动退出，请使用新密码重新登录。'
                : '使用应用账号，访问商品目录、双轨溯源知识库与经营数据分析。' }}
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
                :autofocus="!changing"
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
                :autofocus="changing"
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

          <button type="submit" :class="['submit-btn', 'btn-loading-wrap', { 'is-loading': busy }]" :disabled="submitDisabled" :aria-busy="busy || undefined">
            <span class="btn-loading-label">
              <span>
                {{
                  changing
                    ? '修改密码并重新登录'
                    : enabled && !token
                      ? '请先完成上方安全核验'
                      : '登录工作台'
                }}
              </span>
              <svg
                v-if="!busy && !(enabled && !token && !changing)"
                class="submit-arrow"
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M5 12h14" />
                <path d="m12 5 7 7-7 7" />
              </svg>
            </span>
            <span v-if="busy" class="btn-loading-overlay" aria-hidden="true">
              <span class="spinner is-light"></span>
              <span>正在处理…</span>
            </span>
          </button>
        </form>

        <footer class="auth-footer">
          <div class="auth-footer-main">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
            <span>不开放自助注册。账号开通、停用或密码重置请联系项目超级管理员。</span>
          </div>
          <small>公网受邀验证与应用账号权限相互独立。</small>
        </footer>
        </div>
      </section>
    </section>
  </main>
</template>

<style scoped>
.login-shell {
  --auth-bg: var(--color-canvas);
  --auth-surface: var(--color-surface);
  --auth-subtle: var(--color-surface-subtle);
  --auth-border: var(--color-border-strong);
  --auth-ink: var(--color-text);
  --auth-muted: var(--color-secondary);
  --auth-faint: var(--color-text-muted);
  --auth-accent: var(--color-primary);
  --auth-accent-hover: var(--color-primary-hover);
  --auth-ring: var(--color-primary-halo);

  position: relative;
  isolation: isolate;
  overflow-x: clip;
  min-height: 100dvh;
  display: flex;
  flex-direction: column;
  padding: clamp(16px, 3vh, 36px) clamp(14px, 3vw, 32px);
  box-sizing: border-box;
  color: var(--auth-ink);
  background: var(--auth-bg);
  font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
}

.login-ambient {
  position: fixed;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  overflow: hidden;
}
.ambient-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(to right, color-mix(in srgb, var(--color-border-strong) 34%, transparent) 1px, transparent 1px),
    linear-gradient(to bottom, color-mix(in srgb, var(--color-border-strong) 34%, transparent) 1px, transparent 1px);
  background-size: 48px 48px;
  mask-image: radial-gradient(ellipse 82% 76% at 50% 44%, #000 32%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 82% 76% at 50% 44%, #000 32%, transparent 100%);
  opacity: 0.42;
}
.ambient-orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(88px);
  opacity: 0.65;
}
.ambient-orb-primary {
  width: 580px;
  height: 580px;
  top: -220px;
  left: -140px;
  background: radial-gradient(circle, color-mix(in srgb, var(--color-primary) 22%, transparent) 0%, transparent 68%);
}
.ambient-orb-secondary {
  width: 520px;
  height: 520px;
  right: -140px;
  bottom: -200px;
  background: radial-gradient(circle, color-mix(in srgb, var(--color-info) 16%, transparent) 0%, transparent 70%);
}
.ambient-beam {
  position: absolute;
  top: 0;
  left: 50%;
  transform: translateX(-50%);
  width: min(92vw, 960px);
  height: 1px;
  background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--color-primary) 42%, transparent), transparent);
  opacity: 0.75;
}

.login-frame {
  margin: auto;
  width: min(100%, 1180px);
  display: grid;
  grid-template-columns: minmax(0, 1.26fr) minmax(400px, 456px);
  background: var(--color-surface-glass, var(--auth-surface));
  border: 1px solid var(--color-border);
  border-radius: 24px;
  overflow: clip;
  box-shadow:
    0 28px 72px -24px color-mix(in srgb, var(--color-shadow) 22%, transparent),
    0 6px 20px -6px color-mix(in srgb, var(--color-shadow) 10%, transparent),
    var(--rim-light);
  -webkit-backdrop-filter: blur(18px) saturate(1.08);
  backdrop-filter: blur(18px) saturate(1.08);
  animation: login-frame-enter 380ms var(--ease-panel) both;
}
@keyframes login-frame-enter {
  from { opacity: 0; transform: translateY(12px) scale(0.99); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

.auth-pane {
  min-width: 0;
  padding: clamp(24px, 3.4vw, 42px) clamp(22px, 3.4vw, 42px);
  display: flex;
  flex-direction: column;
  justify-content: center;
  background: color-mix(in srgb, var(--color-surface-glass, var(--auth-surface)) 94%, transparent);
  position: relative;
  box-shadow: inset 1px 0 0 color-mix(in srgb, var(--color-text) 4%, transparent);
}
.auth-inner {
  width: 100%;
  max-width: 376px;
  margin-inline: auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.auth-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  min-height: 32px;
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 10px;
  text-decoration: none;
  color: var(--auth-ink);
  flex-shrink: 0;
}
.mobile-brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-card), var(--rim-light);
  position: relative;
}
.mobile-brand-mark::after {
  content: '';
  position: absolute;
  inset: -4px;
  border-radius: 13px;
  border: 1px solid color-mix(in srgb, var(--color-primary) 24%, transparent);
  opacity: 0.7;
  pointer-events: none;
}
.mobile-brand-logo {
  display: block;
  border-radius: 7px;
}
.mobile-brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}
.mobile-brand-name {
  font-weight: 700;
  font-size: 15px;
  letter-spacing: -0.02em;
}
.mobile-brand-sub {
  font-family: var(--font-mono);
  font-size: 9.5px;
  letter-spacing: 0.08em;
  color: var(--color-text-muted);
}

.theme-switcher {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--color-border);
  background: color-mix(in srgb, var(--color-surface-glass, var(--color-surface-subtle)) 86%, transparent);
  box-shadow: inset 0 1px 0 color-mix(in srgb, var(--color-text) 6%, transparent);
  backdrop-filter: blur(10px);
  max-width: 100%;
}
.theme-dot-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 6px;
  border: 1px solid transparent;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--color-text-muted);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
  transition:
    background-color var(--duration-release) var(--ease-tactile),
    border-color var(--duration-release) var(--ease-tactile),
    color var(--duration-release) var(--ease-tactile),
    transform var(--duration-release) var(--ease-tactile);
}
.theme-dot-btn:hover {
  color: var(--color-text);
  background: color-mix(in srgb, var(--color-surface) 70%, transparent);
}
.theme-dot-btn.is-active {
  padding: 0 9px 0 6px;
  background: var(--color-surface);
  border-color: var(--color-border-strong);
  color: var(--color-text);
  font-weight: 600;
  box-shadow: var(--shadow-card);
}
.theme-dot-btn:active { transform: scale(var(--press-scale-sm)); }
.theme-dot-btn:focus-visible { outline: var(--focus-width) solid var(--focus-color); outline-offset: 2px; }
.theme-swatch {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  border: 1px solid var(--color-border-strong);
  flex-shrink: 0;
}
.theme-dot-label {
  display: none;
  line-height: 1;
}
.theme-dot-btn.is-active .theme-dot-label { display: inline; }

.auth-header { display: flex; flex-direction: column; gap: 8px; }
.auth-badge-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.auth-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  border-radius: var(--radius-pill);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--auth-accent);
  letter-spacing: 0.02em;
}
.eyebrow-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
  box-shadow: 0 0 0 3px var(--color-primary-halo);
}
.auth-state-pill { padding: 2px 8px; border-radius: 999px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); font-size: 11px; font-weight: 600; }
.auth-title { margin: 2px 0 0; font-size: clamp(23px, 2.2vw, 27px); line-height: 1.24; font-weight: 700; letter-spacing: -0.03em; color: var(--auth-ink); }
.auth-desc { margin: 0; font-size: 13.5px; line-height: 1.62; color: var(--auth-muted); text-wrap: pretty; }

.auth-loading-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--color-border);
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
  min-height: 44px;
  border: 1px solid var(--color-border-strong);
  border-radius: 11px;
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  transition:
    border-color var(--duration-micro) var(--ease-micro),
    box-shadow var(--duration-micro) var(--ease-micro),
    background-color var(--duration-micro) var(--ease-micro);
}
.input-box:hover:not(:focus-within) {
  border-color: color-mix(in srgb, var(--color-secondary) 48%, var(--color-border-strong));
}
.input-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3.5px var(--auth-ring), var(--shadow-card);
}
.input-icon {
  display: grid;
  place-items: center;
  padding-left: 12px;
  color: var(--color-text-muted);
  flex-shrink: 0;
  transition: color var(--duration-micro) var(--ease-micro);
}
.input-box:focus-within .input-icon {
  color: var(--color-primary);
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  padding: 11px 12px;
  font-size: 14px;
  line-height: 1.4;
  color: var(--auth-ink);
}
.input-box input::placeholder { color: var(--color-placeholder); }
.input-box input:disabled { opacity: 0.6; cursor: not-allowed; }

.pwd-toggle {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  margin-right: 4px;
  flex-shrink: 0;
  border: 0;
  background: transparent;
  color: var(--color-text-muted);
  cursor: pointer;
  border-radius: 8px;
  transition:
    color var(--duration-micro) var(--ease-micro),
    background-color var(--duration-micro) var(--ease-micro),
    transform var(--duration-press) var(--ease-tactile);
}
.pwd-toggle:hover {
  color: var(--auth-ink);
  background: var(--color-surface-subtle);
}
.pwd-toggle:active { transform: scale(var(--press-scale-sm)); }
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
  gap: 6px;
  font-size: 11.5px;
  color: var(--color-secondary);
}
.pwd-checklist li {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  transition: color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro), border-color var(--duration-micro) var(--ease-micro);
}
.pwd-checklist li::before { content: '○'; color: var(--color-text-muted); font-size: 10px; }
.pwd-checklist li.ok {
  color: var(--color-success);
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  font-weight: 500;
}
.pwd-checklist li.ok::before { content: '✓'; color: var(--color-success); font-weight: 700; }

.turnstile-card {
  padding: 12px 14px;
  border-radius: 13px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile);
}
.turnstile-card[data-state='passed'] { border-color: var(--color-success-border); background: var(--color-success-bg); }
.turnstile-card[data-state='failed'],
.turnstile-card[data-state='expired'] { border-color: var(--color-danger-border); background: var(--color-danger-bg); }
.turnstile-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: var(--color-secondary); }
.turnstile-status { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; }
.status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--color-secondary); }
.turnstile-card[data-state='loading'] .status-dot,
.turnstile-card[data-state='pending'] .status-dot {
  background: var(--color-primary);
  box-shadow: 0 0 0 3px var(--color-primary-halo);
  animation: turnstile-pulse 1.4s ease-in-out infinite;
}
.turnstile-card[data-state='passed'] .status-dot { background: var(--color-success); }
.turnstile-card[data-state='failed'] .status-dot,
.turnstile-card[data-state='expired'] .status-dot { background: var(--color-danger); }
.turnstile-tag {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-text-muted);
  font-family: var(--font-mono, monospace);
}
.turnstile-mount {
  min-height: 65px;
  border-radius: 9px;
  position: relative;
}
.turnstile-card[data-state='loading'] .turnstile-mount:empty {
  background: linear-gradient(100deg, color-mix(in srgb, var(--color-surface) 76%, transparent) 25%, color-mix(in srgb, var(--color-primary) 8%, var(--color-surface)) 38%, color-mix(in srgb, var(--color-surface) 76%, transparent) 56%);
  background-size: 220% 100%;
  animation: turnstile-sheen 1.5s ease-in-out infinite;
}
@keyframes turnstile-pulse {
  0%, 100% { opacity: 0.55; transform: scale(0.9); }
  50% { opacity: 1; transform: scale(1); }
}
@keyframes turnstile-sheen {
  from { background-position: 120% 0; }
  to { background-position: -40% 0; }
}
.turnstile-mount {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
}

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
  animation: alert-enter var(--duration-panel) var(--ease-panel) both;
}
@keyframes alert-enter {
  from { opacity: 0; transform: translateY(-4px); }
  to { opacity: 1; transform: translateY(0); }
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
  min-height: 46px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 12px 18px;
  border: 0;
  border-radius: 11px;
  background: var(--auth-accent);
  background-image: var(--btn-sheen);
  color: var(--color-on-primary);
  box-shadow: var(--shadow-btn-primary);
  font-size: 14.5px;
  font-weight: 600;
  letter-spacing: 0.01em;
  cursor: pointer;
  position: relative;
  overflow: hidden;
  isolation: isolate;
  will-change: transform;
  transition: background-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile), opacity var(--duration-micro) var(--ease-tactile);
}
.submit-btn .btn-loading-label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-width: 0;
}
.submit-arrow {
  flex-shrink: 0;
  transition: transform var(--duration-release) var(--ease-tactile);
}
.submit-btn:hover:not(:disabled):not([aria-disabled='true']):not([aria-busy='true']) {
  background-color: var(--auth-accent-hover);
  box-shadow: var(--shadow-btn-primary-hover);
  transform: translateY(-1px);
}
.submit-btn:hover:not(:disabled):not([aria-disabled='true']):not([aria-busy='true']) .submit-arrow {
  transform: translateX(3px);
}
.submit-btn:active:not(:disabled):not([aria-disabled='true']):not([aria-busy='true']) {
  transition-duration: var(--duration-press);
  box-shadow: var(--shadow-btn-primary-active);
  transform: scale(var(--press-scale)) translateY(0.5px);
}
.submit-btn:disabled { opacity: 0.52; cursor: not-allowed; box-shadow: none; }
.submit-btn:focus-visible { outline: var(--focus-width) solid var(--focus-color); outline-offset: var(--focus-offset); }

.spinner {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 2px solid var(--color-border-strong);
  border-top-color: var(--color-primary);
  animation: spin 0.75s linear infinite;
}
.spinner.is-light { border-color: color-mix(in srgb, var(--color-on-primary) 32%, transparent); border-top-color: var(--color-on-primary); }
@keyframes spin { to { transform: rotate(360deg); } }

.auth-footer {
  margin-top: 4px;
  padding-top: 16px;
  border-top: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--auth-faint);
}
.auth-footer-main {
  display: flex;
  align-items: flex-start;
  gap: 7px;
}
.auth-footer-main svg {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--color-text-muted);
}
.auth-footer small {
  padding-left: 21px;
  font-size: 11.5px;
  color: var(--color-text-muted);
}

@media (max-width: 1040px) {
  .login-frame { grid-template-columns: 1fr; max-width: 472px; }
  .login-frame :deep(.preview-pane) { display: none; }
  .auth-inner { max-width: none; }
  .mobile-brand { display: inline-flex; }
}

@media (max-width: 520px) {
  .login-shell {
    padding: 14px 12px calc(16px + env(safe-area-inset-bottom, 0px));
  }
  .login-frame {
    border-radius: 18px;
  }
  .auth-pane {
    padding: 22px 16px 20px;
  }
  .auth-topbar {
    align-items: flex-start;
  }
  .theme-switcher {
    margin-left: auto;
    max-width: calc(100% - 150px);
    overflow-x: auto;
    scrollbar-width: none;
  }
  .theme-switcher::-webkit-scrollbar {
    display: none;
  }
  .theme-dot-btn {
    min-width: 28px;
  }
  .auth-inner {
    gap: 16px;
  }
  .turnstile-card {
    padding: 10px 10px;
  }
  .input-box input {
    font-size: 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .login-frame,
  .alert-banner { animation: none; }
  .submit-btn:hover:not(:disabled),
  .submit-btn:hover:not(:disabled) .submit-arrow { transform: none; }
  .turnstile-card[data-state='loading'] .status-dot,
  .turnstile-card[data-state='loading'] .turnstile-mount:empty,
  .btn-loading-overlay { animation: none; }
}
</style>
