<script setup lang="ts">
import { computed, ref } from 'vue'
import { auth, authRequest, notifyAccountChange, readLogin } from '../services/auth'
import WorkbenchThemeMenu from '../components/workspace/WorkbenchThemeMenu.vue'
import { catalogEnabled } from '../features/catalog/features'
import { catalogRoute } from '../services/navigation'

const username = ref('')
const password = ref('')
const newPassword = ref('')
const confirmation = ref('')
const busy = ref(false)
const error = ref('')
const changing = computed(() => !!auth.user?.must_change_password)
async function submit() {
  if (busy.value) return
  error.value = ''
  if (changing.value && newPassword.value !== confirmation.value) { error.value = '两次新密码不一致。'; return }
  busy.value = true
  try {
    if (changing.value) await authRequest('/auth/password', { method: 'POST', body: JSON.stringify({ old_password: password.value, new_password: newPassword.value }) })
    else await authRequest('/auth/login', { method: 'POST', body: JSON.stringify({ username: username.value, password: password.value }) })
    notifyAccountChange()
    if (!window.location.hash || window.location.hash === '#/login') window.location.hash = catalogEnabled ? catalogRoute : '/workspace'
    window.location.reload()
  } catch (value) { error.value = value instanceof Error ? value.message : '登录未完成，请稍后重试。' }
  finally { password.value = ''; newPassword.value = ''; confirmation.value = ''; busy.value = false }
}
</script>

<template>
  <main class="login-shell">
    <div class="login-theme"><WorkbenchThemeMenu /></div>
    <section class="panel login-card" aria-labelledby="login-title">
      <a class="login-brand" href="#/login"><img src="/zhanggui-icon.png" width="40" height="40" alt="" /><strong>掌柜智元</strong></a>
      <h1 id="login-title">{{ changing ? '设置你的专属密码' : '登录工作台' }}</h1>
      <p class="muted">{{ changing ? '当前为初始或重置密码。修改后所有旧会话将退出，请使用新密码重新登录。' : '使用应用账号登录，业务权限由管理员分配。公网受邀验证与此账号登录相互独立。' }}</p>
      <p v-if="!auth.checked" role="status">正在读取登录配置…</p>
      <template v-else-if="auth.error"><p role="alert">{{ auth.error }}</p><button class="button secondary" @click="readLogin">重新读取登录状态</button></template>
      <form v-else @submit.prevent="submit">
        <label v-if="!changing">账号<input v-model="username" required autocomplete="username" maxlength="64" :disabled="busy" /></label>
        <p v-else>当前账号：{{ auth.user?.display_name }}（{{ auth.user?.username }}）</p>
        <label>{{ changing ? '当前密码' : '密码' }}<input v-model="password" required type="password" autocomplete="current-password" maxlength="128" :disabled="busy" /></label>
        <template v-if="changing"><label>新密码<input v-model="newPassword" required type="password" autocomplete="new-password" minlength="12" maxlength="128" :disabled="busy" /></label><label>再次输入新密码<input v-model="confirmation" required type="password" autocomplete="new-password" minlength="12" maxlength="128" :disabled="busy" /></label></template>
        <p v-if="error" role="alert">{{ error }}</p>
        <button class="button primary" :disabled="busy">{{ busy ? '提交中…' : changing ? '修改密码并重新登录' : '登录' }}</button>
      </form>
      <p class="small muted">不开放自助注册。账号开通、停用或密码重置请联系项目超级管理员。</p>
    </section>
  </main>
</template>

<style scoped>
.login-shell { min-height: 100dvh; display: grid; place-items: center; background: var(--bg-subtle); color: var(--ink-primary); padding: 24px; box-sizing: border-box; }
.login-theme { position: absolute; right: 20px; top: 16px; }
.login-card { width: min(100%, 460px); padding: clamp(20px, 5vw, 40px); box-sizing: border-box; }
.login-brand { display: flex; align-items: center; gap: 12px; color: inherit; text-decoration: none; }
h1 { margin-top: 28px; font-size: 26px; }
p { line-height: 1.7; margin-block: 16px; }
form, label { display: grid; gap: 10px; }
form { gap: 18px; }
input { min-width: 0; padding: 12px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-surface); color: var(--ink-primary); font: inherit; }
input:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
[role='alert'] { border-left: 3px solid var(--accent); padding-left: 12px; }
</style>
