<script setup lang="ts">
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { auth, authRequest, notifyAccountChange, readLogin, readTurnstileConfig, verifyEntry } from '../services/auth'
import LoginPreview from '../components/LoginPreview.vue'
import { catalogEnabled } from '../features/catalog/features'
import { catalogRoute } from '../services/navigation'

interface TurnstileApi { render(container: HTMLElement, options: Record<string, unknown>): string; reset(id: string): void; remove(id: string): void }
declare global { interface Window { turnstile?: TurnstileApi } }
const username = ref(''), password = ref(''), newPassword = ref(''), confirmation = ref('')
const visible = ref(false), busy = ref(false), error = ref(''), checking = ref(true), enabled = ref(false), token = ref('')
const verification = ref<'loading' | 'pending' | 'passed' | 'expired' | 'failed'>('loading')
const slot = ref<HTMLElement>()
const turnstileConfig = ref<{ enabled: boolean; siteKey: string; action: 'login' } | null>(null)
const changing = computed(() => !!auth.user?.must_change_password)
const verificationText = computed(() => ({ loading: '正在加载安全核验…', pending: '请完成安全核验', passed: '安全核验已通过', expired: '核验已过期，请重试', failed: '核验加载失败，请重试' })[verification.value])
let widget: string | undefined
let disposed = false
let rendering = false
let expiry: ReturnType<typeof setTimeout> | undefined
let sdk: HTMLScriptElement | undefined
let sdkTimeout: ReturnType<typeof setTimeout> | undefined
let cancelSdk: (() => void) | undefined
function clearToken() { token.value = ''; if (expiry) clearTimeout(expiry) }
function resetVerification() {
  clearToken(); verification.value = 'pending'
  if (widget !== undefined) window.turnstile?.reset(widget)
}
async function ensureTurnstileSdk() {
  if (window.turnstile) return
  await new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-zg-turnstile="1"]')
    if (existing) {
      if (window.turnstile) { resolve(); return }
      const onLoad = () => { if (sdkTimeout) clearTimeout(sdkTimeout); resolve() }
      const onError = () => { if (sdkTimeout) clearTimeout(sdkTimeout); reject(new Error('SDK unavailable')) }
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
    sdk.onload = () => { if (sdkTimeout) clearTimeout(sdkTimeout); resolve() }
    sdk.onerror = () => { if (sdkTimeout) clearTimeout(sdkTimeout); reject(new Error('SDK unavailable')) }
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
      sitekey: configuration.siteKey, action: 'login', theme: 'light', size: 'flexible',
      callback: (value: string) => {
        if (disposed) return
        clearToken(); token.value = value; verification.value = 'passed'
        expiry = setTimeout(() => { clearToken(); password.value = ''; verification.value = 'expired' }, 290000)
      },
      'expired-callback': () => { clearToken(); password.value = ''; verification.value = 'expired' },
      'error-callback': () => { clearToken(); password.value = ''; verification.value = 'failed' },
    })
    verification.value = 'pending'
  } catch { if (!disposed) verification.value = 'failed' }
  finally { rendering = false }
}
async function mountVerification() {
  if (changing.value || disposed) { checking.value = false; return }
  checking.value = true
  const configuration = await readTurnstileConfig()
  if (disposed) return
  turnstileConfig.value = configuration
  enabled.value = !!configuration; checking.value = false
  if (!configuration || changing.value) return
  await nextTick()
  await renderTurnstileWidget()
}
function retryVerification() { password.value = ''; if (widget !== undefined) resetVerification(); else void mountVerification() }
watch(slot, (el) => {
  if (el && turnstileConfig.value && !changing.value && widget === undefined) {
    void renderTurnstileWidget()
  }
})
watch(changing, (value) => {
  clearToken()
  if (widget !== undefined) { window.turnstile?.remove(widget); widget = undefined }
  if (!value) void mountVerification()
})
onMounted(() => { void mountVerification() })
onScopeDispose(() => {
  disposed = true; clearToken(); cancelSdk?.()
  if (sdkTimeout) clearTimeout(sdkTimeout)
  if (widget !== undefined) window.turnstile?.remove(widget)
  if (sdk) { sdk.onload = null; sdk.onerror = null; sdk.remove() }
})
async function submit() {
  if (busy.value || (!changing.value && (checking.value || enabled.value && !token.value))) return
  error.value = ''
  if (changing.value && (newPassword.value.length < 12 || newPassword.value !== confirmation.value)) { error.value = '新密码至少 12 位，且两次输入必须一致。'; return }
  busy.value = true
  const wasChanging = changing.value
  try {
    if (wasChanging) {
      await authRequest('/auth/password', { method: 'POST', body: JSON.stringify({ old_password: password.value, new_password: newPassword.value }) })
      auth.user = null; window.location.hash = '/login'
    } else {
      if (enabled.value) { const value = token.value; clearToken(); await verifyEntry(value) }
      await authRequest('/auth/login', { method: 'POST', body: JSON.stringify({ username: username.value, password: password.value }) })
      await readLogin()
      if (auth.error || !auth.user) throw new Error(auth.error || '登录状态尚未确认，请重新登录。')
      if (!auth.user.must_change_password) window.location.hash = catalogEnabled ? catalogRoute : '/workspace'
    }
    notifyAccountChange()
    if (wasChanging || auth.user && !auth.user.must_change_password) window.location.reload()
  } catch (value) {
    error.value = value instanceof Error ? value.message : '登录未完成，请稍后重试。'
    if (enabled.value && !wasChanging) resetVerification()
  } finally { password.value = ''; newPassword.value = ''; confirmation.value = ''; busy.value = false }
}
</script>

<template>
  <main class="login-shell">
    <section class="login-frame" aria-labelledby="login-title">
      <LoginPreview />
      <section class="auth-pane">
        <a class="mobile-brand" href="#/login"><img src="/zhanggui-icon.png" width="32" height="32" alt="" />掌柜智元</a>
        <div class="auth-heading"><span>掌柜智元 · 统一服务入口</span><h1 id="login-title">{{ changing ? '设置你的专属密码' : '登录工作台' }}</h1><p>{{ changing ? '修改密码后旧会话将退出，请使用新密码重新登录。' : '使用应用账号，连接商品、知识与经营数据。' }}</p></div>
        <p v-if="!auth.checked" role="status">正在读取登录配置…</p>
        <template v-else-if="auth.error"><p role="alert">{{ auth.error }}</p><button type="button" class="retry" @click="readLogin">重新读取登录状态</button></template>
        <form v-else @submit.prevent="submit">
          <label v-if="!changing" for="login-username">账号<input id="login-username" v-model="username" name="username" required autocomplete="username" maxlength="64" :disabled="busy" placeholder="请输入账号" /></label>
          <div v-else class="account-chip"><strong>{{ auth.user?.display_name }}</strong><span>{{ auth.user?.username }}</span></div>
          <label for="login-password">{{ changing ? '当前密码' : '密码' }}<span class="password-field"><input id="login-password" v-model="password" name="password" required :type="visible ? 'text' : 'password'" autocomplete="current-password" maxlength="128" :disabled="busy" placeholder="请输入密码" /><button type="button" :aria-pressed="visible" aria-label="切换密码可见性" @click="visible = !visible">{{ visible ? '隐藏' : '显示' }}</button></span></label>
          <section v-if="!changing && (enabled || checking)" class="turnstile-slot" :data-state="verification" aria-label="登录安全核验" :aria-busy="checking || verification === 'loading'">
            <p role="status" aria-live="polite">{{ checking ? '正在读取安全核验配置…' : verificationText }}</p><div ref="slot" />
            <button v-if="verification === 'failed' || verification === 'expired'" type="button" class="retry" :disabled="busy" @click="retryVerification">重新核验</button>
          </section>
          <template v-if="changing"><label for="login-new-password">新密码<input id="login-new-password" v-model="newPassword" required type="password" autocomplete="new-password" minlength="12" maxlength="128" :disabled="busy" placeholder="至少 12 位" /></label><label for="login-confirm-password">再次输入新密码<input id="login-confirm-password" v-model="confirmation" required type="password" autocomplete="new-password" minlength="12" maxlength="128" :disabled="busy" /></label></template>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <button class="login-submit" :disabled="busy || !changing && (checking || enabled && !token)">{{ busy ? '正在处理…' : changing ? '修改密码并重新登录' : enabled && !token ? '请先完成上方安全核验' : '登录工作台' }}</button>
        </form>
        <p class="account-help">不开放自助注册。账号开通、停用或密码重置请联系项目超级管理员。</p><p class="auth-footnote">公网受邀验证与应用账号权限相互独立。</p>
      </section>
    </section>
  </main>
</template>

<style scoped>
.login-shell { color-scheme: light; min-height: 100dvh; display: grid; place-items: center; padding: clamp(18px,3.4vw,40px); box-sizing: border-box; color: #0f172a; background: radial-gradient(ellipse at 15% 12%,#dbeafe66,transparent 50%),radial-gradient(ellipse at 90% 85%,#cffafe55,transparent 45%),radial-gradient(#94a3b829 .8px,transparent .8px) 0 0/24px 24px,#f4f7fb; font-family: 'PingFang SC','Microsoft YaHei',sans-serif; }
.login-frame { width: min(100%,1100px); display: grid; grid-template-columns: minmax(0,1.26fr) minmax(390px,448px); border: 1px solid #0f172a14; border-radius: 24px; overflow: hidden; background: #fff; box-shadow: 0 2px 5px #0f172a04,0 20px 50px #1e3a8a0c,0 50px 100px #0f172a08,inset 0 1px #fff; }
.auth-pane { padding: 58px 38px 32px; align-self: center; min-width: 0; background: #fff; } .auth-heading>span { font-size: 12px; color: #64748b; letter-spacing: .08em; } .auth-heading h1 { margin: 14px 0 12px; font-size: 28px; line-height: 1.3; letter-spacing: -.04em; color: #0f172a; } .auth-heading p { font-size: 13px; line-height: 1.8; color: #64748b; margin: 0 0 28px; }
form,label { display: grid; gap: 9px; } form { gap: 20px; } label { font-size: 13px; font-weight: 600; color: #334155; }
input { box-sizing: border-box; width: 100%; min-width: 0; height: 44px; padding: 0 13px; border: 1px solid #cbd5e1; border-radius: 10px; background: #f8fafc; color: #0f172a; font: inherit; font-weight: 400; } input:focus { outline: none; background: #fff; border-color: #2563eb; box-shadow: 0 0 0 3px #2563eb15; } input::placeholder { color: #94a3b8; }
.password-field { position: relative; } .password-field input { padding-right: 60px; } .password-field button { position: absolute; right: 10px; top: 0; height: 44px; padding: 0 4px; background: none; border: 0; color: #64748b; font-size: 12px; cursor: pointer; }
.turnstile-slot { margin-top: -9px; padding: 10px; border-radius: 10px; border: 1px solid #e2e8f0; background: #f8fafc; min-width: 0; } .turnstile-slot p { font-size: 12px; color: #475569; margin: 0 0 6px; } .turnstile-slot[data-state='passed'] { background: #f0fdf4; border-color: #bbf7d0; } .turnstile-slot[data-state='expired'],.turnstile-slot[data-state='failed'] { background: #fffbeb; border-color: #fde68a; }
.login-submit { height: 45px; border: 1px solid #1d4ed8; border-radius: 10px; background: linear-gradient(#2563eb,#1d4ed8); box-shadow: inset 0 1px #ffffff40,0 6px 16px #2563eb26; color: #fff; font: inherit; font-size: 14px; font-weight: 600; cursor: pointer; } .login-submit:hover { background: #1d4ed8; } .login-submit:disabled { opacity: .55; cursor: not-allowed; box-shadow: none; }
.account-help { border-top: 1px solid #e2e8f0; padding-top: 22px; margin: 28px 0 0; font-size: 12px; color: #64748b; line-height: 1.9; } .auth-footnote { color: #94a3b8; font-size: 11px; margin-top: 24px; } .form-error,[role='alert'] { color: #b91c1c; font-size: 13px; line-height: 1.7; margin: 0; } .retry { background: none; border: 0; padding: 4px 0; color: #2563eb; cursor: pointer; font: inherit; font-size: 12px; } .account-chip { display: flex; gap: 10px; align-items: center; padding: 12px; border-radius: 10px; background: #eff6ff; font-size: 13px; } .account-chip span { color: #64748b; } .mobile-brand { display: none; } button:focus-visible,a:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; }
@media(max-width:920px) { .login-frame { display: block; max-width: 460px; } .auth-pane { padding: 32px 28px; } .mobile-brand { display: flex; gap: 10px; align-items: center; color: #0f172a; text-decoration: none; font-weight: 700; margin-bottom: 32px; } } @media(max-width:400px) { .auth-pane { padding: 28px 18px; } }
</style>
