<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted } from 'vue'
import { MotionConfig } from 'motion-v'
import { auth, readLogin } from './services/auth'
import { setStorageAccount } from './services/storage-scope'
import LoginView from './views/LoginView.vue'

const Workspace = defineAsyncComponent(() => import('./WorkspaceApp.vue'))
const permitted = computed(() => {
  if (!auth.checked || auth.error || auth.enabled && (!auth.user || auth.user.must_change_password)) return false
  setStorageAccount(auth.enabled ? auth.user!.id : '')
  return true
})
function accountChanged(event: StorageEvent) { if (event.key === 'zhanggui.auth.changed') window.location.reload() }
onMounted(() => { void readLogin(); window.addEventListener('zhanggui:login-required', accountChanged as EventListener); window.addEventListener('storage', accountChanged) })
onBeforeUnmount(() => { window.removeEventListener('zhanggui:login-required', accountChanged as EventListener); window.removeEventListener('storage', accountChanged) })
</script>

<template>
  <MotionConfig reduced-motion="user">
    <Workspace v-if="permitted" />
    <LoginView v-else />
  </MotionConfig>
</template>
