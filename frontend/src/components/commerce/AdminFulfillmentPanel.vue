<script setup lang="ts">
import { computed, onScopeDispose, ref } from 'vue'
import SandboxOrdersPanel from './SandboxOrdersPanel.vue'
import { auth } from '../../services/auth'
import { captureAccess, isCurrentAccess, onAccessInvalidated } from '../../services/access-context'
import { scopedStorageKey } from '../../services/storage-scope'
import { PlatformApiError } from '../../services/api'
import { resetSandboxRound, type RoundReceipt } from '../../services/commerce'
import { retireRound } from '../../services/commerce-operations'

const emit = defineEmits<{ changed: [] }>()
const canReset = computed(() => auth.user?.roles.includes('super_admin'))
const storage = () => scopedStorageKey('zhanggui.commerce.reset.v1')
const round = ref('')
const confirming = ref('')
const busy = ref(false)
const notice = ref('')
const receipt = ref<RoundReceipt>()
type Pending = { previous: string; key: string }
const pending = ref<Pending>()

function readRound(value: string) {
  round.value = value
  if (confirming.value !== value) confirming.value = ''
  if (!canReset.value || pending.value) return
  try {
    const data = JSON.parse(localStorage.getItem(storage()) || 'null')
    if (/^[A-Za-z0-9_-]{1,36}$/.test(data?.previous ?? '') && /^[a-f0-9-]{36}$/.test(data?.key ?? ''))
      pending.value = { previous: data.previous, key: data.key }
  } catch { /* 无本地存储时只保留本页原请求 */ }
}
function forget() {
  const key = pending.value?.key
  try {
    if (JSON.parse(localStorage.getItem(storage()) || 'null')?.key === key) localStorage.removeItem(storage())
  } catch { /* 下次只按原键核对 */ }
  pending.value = undefined
}
function invalidate() {
  round.value = confirming.value = notice.value = ''
  receipt.value = pending.value = undefined
}
onScopeDispose(onAccessInvalidated(invalidate))
function onRetired(event: Event) {
  if (round.value === (event as CustomEvent<string>).detail) round.value = confirming.value = ''
}
window.addEventListener('zhanggui:round-changed', onRetired)
onScopeDispose(() => window.removeEventListener('zhanggui:round-changed', onRetired))

async function reset() {
  if (!canReset.value || busy.value) return
  if (!pending.value) {
    if (!round.value || confirming.value !== round.value) return
    pending.value = { previous: round.value, key: crypto.randomUUID() }
    try { localStorage.setItem(storage(), JSON.stringify(pending.value)) } catch { /* 保留本页原键 */ }
  }
  const original = pending.value
  const epoch = captureAccess()
  confirming.value = notice.value = ''
  receipt.value = undefined
  busy.value = true
  try {
    const data = await resetSandboxRound(original.previous, original.key)
    if (!isCurrentAccess(epoch)) return
    receipt.value = data
    forget()
    retireRound(original.previous)
    if (data.replayed) window.dispatchEvent(new Event('zhanggui:commerce-changed'))
  } catch (error) {
    if (!isCurrentAccess(epoch)) return
    notice.value = error instanceof PlatformApiError ? error.message : '切换结果未确认，请按原请求核对。'
    if (error instanceof PlatformApiError && error.code === 'ROUND_CHANGED') {
      forget()
      retireRound(original.previous)
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section v-if="canReset && (round || pending || receipt || notice || busy)" class="round" aria-label="演示轮次管理">
    <strong>演示轮次管理</strong>
    <span v-if="round">当前轮次 {{ round }}</span>
    <button v-if="pending" class="button secondary" type="button" :disabled="busy" @click="reset">{{ busy ? '正在核对切换…' : '按原键重试并核对切换' }}</button>
    <template v-else-if="confirming">
      <p>将结束 {{ confirming }}。所有用户的当前演示订单和未决操作都将失效，每款库存重置为 999 件。保留审计，归档及真实订单不变。</p>
      <button class="button secondary" type="button" @click="confirming = ''">返回</button>
      <button class="button primary" type="button" @click="reset">确认开启新一轮</button>
    </template>
    <button v-else-if="round" type="button" class="button secondary" @click="confirming = round">开启新一轮演示</button>
    <p v-if="receipt" role="status">{{ receipt.replayed ? '已核对原切换' : '切换已生效' }} ·
      {{ receipt.previous_round_id }} → {{ receipt.round_id }} · {{ new Date(receipt.server_time).toLocaleString('zh-CN') }}</p>
    <p v-if="notice" role="alert">{{ notice }}</p>
  </section>
  <SandboxOrdersPanel scope="all" @round="readRound" @changed="emit('changed')" />
</template>

<style scoped>
.round { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding: 12px; border: 1px solid var(--color-border-strong); border-radius: 10px; background: var(--color-surface); overflow-wrap: anywhere; }
.round p { flex-basis: 100%; margin: 0; }
.round button { min-height: 44px; white-space: normal; }
.round [role=alert] { color: var(--color-danger); }
.round [role=status] { color: var(--color-success); }
@container records (max-width: 520px) {
  .round button { width: 100%; }
}
</style>
