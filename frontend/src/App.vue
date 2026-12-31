<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted } from 'vue'
import { MotionConfig } from 'motion-v'
import { auth, dropAccess, loginCheck, readLogin } from './services/auth'
import { installButtonFeedback } from './services/button-feedback'
import LoginView from './views/LoginView.vue'

const Workspace = defineAsyncComponent(() => import('./WorkspaceApp.vue'))
const permitted = computed(() => {
  if (!auth.checked || auth.error || auth.enabled && (!auth.user || auth.user.must_change_password)) return false
  return true
})
function accountChanged(event: StorageEvent) {
  if (event.key !== 'zhanggui.auth.changed') return
  dropAccess()
  window.location.reload()
}
function loginRequired() {
  if (!permitted.value) return
  dropAccess()
  void readLogin()
}
function resume() {
  if (!document.hidden && permitted.value && !loginCheck.refreshing) void readLogin(true)
}
function restorePage(event: PageTransitionEvent) { if (event.persisted) resume() }
let cleanupButtonFeedback: (() => void) | undefined
onMounted(() => {
  void readLogin()
  cleanupButtonFeedback = installButtonFeedback()
  window.addEventListener('zhanggui:login-required', loginRequired)
  document.addEventListener('visibilitychange', resume)
  window.addEventListener('pageshow', restorePage)
  window.addEventListener('storage', accountChanged)
})
onBeforeUnmount(() => {
  cleanupButtonFeedback?.()
  window.removeEventListener('zhanggui:login-required', loginRequired)
  document.removeEventListener('visibilitychange', resume)
  window.removeEventListener('pageshow', restorePage)
  window.removeEventListener('storage', accountChanged)
})
</script>

<template>
  <MotionConfig reduced-motion="user">
    <div v-if="permitted" :style="{ display: loginCheck.refreshing ? 'none' : 'contents' }">
      <Workspace />
    </div>
    <LoginView v-else />
    <p v-if="loginCheck.refreshing" role="status">正在核对登录状态…</p>
  </MotionConfig>
</template>
