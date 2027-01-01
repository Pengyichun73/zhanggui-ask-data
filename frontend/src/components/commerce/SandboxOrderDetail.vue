<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import OrderFulfillment from './OrderFulfillment.vue'
import OperationRecovery from './OperationRecovery.vue'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { PlatformApiError } from '../../services/api'
import { readOrder, type OrderTarget } from '../../services/order-reading'
import { sendSandboxOrderCommand, type SandboxOrderDetail } from '../../services/commerce'
import { observeRound, startOperation } from '../../services/commerce-operations'

const props = defineProps<{ target: Extract<OrderTarget, { source: 'sandbox' }> }>()
const message = ref('')
const busy = ref(false)
const confirming = ref(false)
const action = ref<'pay' | 'cancel'>()
const loadedAt = ref(0)
const serverTime = ref('')
const now = ref(Date.now())
const { data, error, loading, refresh } = useCatalogRead(
  signal => readOrder(props.target, signal),
  () => JSON.stringify(props.target),
  { cache: 'no-store' },
)
const order = computed(() => data.value?.source === 'sandbox' ? data.value as SandboxOrderDetail : undefined)
const remainingMs = computed(() => {
  if (order.value?.order_status !== '待支付' || !order.value.expires_at || !serverTime.value || !loadedAt.value) return null
  return Date.parse(order.value.expires_at) - (Date.parse(serverTime.value) + now.value - loadedAt.value)
})
const expiryReached = computed(() => remainingMs.value !== null && remainingMs.value <= 0)
const cancelText = computed(() => order.value?.order_status === '待支付'
  ? '取消后释放锁定库存，无需退款。'
  : '确认取消并模拟退款 ¥' + order.value?.total_amount.toFixed(2) + '？将回补 ' + order.value?.items.reduce((sum, line) => sum + line.quantity, 0) + ' 件库存。')

watch(data, value => {
  confirming.value = false
  if (!value || value.source !== 'sandbox') return
  observeRound(value.round_id)
  loadedAt.value = Date.now()
  serverTime.value = value.server_time
})
const timer = window.setInterval(() => { now.value = Date.now() }, 1000)
const refreshOnCommerceChanged = () => { void refresh() }
const reconcile = () => {
  if (!document.hidden && order.value?.order_status === '待支付') {
    confirming.value = false
    void refresh()
  }
}
watch(expiryReached, reached => { if (reached) reconcile() })
document.addEventListener('visibilitychange', reconcile)
window.addEventListener('online', reconcile)
window.addEventListener('zhanggui:commerce-changed', refreshOnCommerceChanged)
onScopeDispose(() => {
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange', reconcile)
  window.removeEventListener('online', reconcile)
  window.removeEventListener('zhanggui:commerce-changed', refreshOnCommerceChanged)
})

function askCancel() {
  if (!order.value?.capabilities.can_cancel || busy.value || expiryReached.value) return
  action.value = 'cancel'
  confirming.value = true
}

async function run(command: 'pay' | 'cancel') {
  const current = order.value
  if (!current || busy.value || !current.capabilities[command === 'pay' ? 'can_pay' : 'can_cancel']
    || expiryReached.value) {
    if (expiryReached.value) confirming.value = false
    return
  }
  confirming.value = false
  busy.value = true
  message.value = ''
  const controller = new AbortController()
  try {
    const result = await startOperation(
      { round_id: current.round_id, action: command, order_id: current.order_id },
      { round_id: current.round_id, expected_version: current.version },
      (body, signal) => sendSandboxOrderCommand(current.order_id, command, body, signal),
      controller.signal,
      { warn: notice => { message.value = notice } },
    )
    if (result.outcome === 'succeeded') {
      message.value = command === 'pay' ? '模拟支付已提交，请以最新订单状态为准。' : '取消请求已提交，请以最新订单状态为准。'
    } else if (result.outcome === 'rejected') {
      message.value = result.error.message
    } else {
      message.value = '原操作尚未完成，请先核对原操作。'
    }
    await refresh()
  } catch (failure) {
    message.value = failure instanceof PlatformApiError ? failure.message : '暂未确认操作结果，请先核对原操作。'
    if (failure instanceof PlatformApiError && failure.code === 'ROUND_CHANGED') await refresh()
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="sandbox-order-detail" aria-label="沙箱订单详情">
    <a href="#/orders">返回我的订单</a>
    <OperationRecovery :scope="'mine'" :round="target.round_id" :order-id="target.order_id" @changed="refresh" @expired="refresh" />
    <p v-if="loading" role="status">正在读取订单详情…</p>
    <section v-else-if="error" role="alert">
      <p>{{ error.status === 404 ? '记录不存在或当前账号不可访问。' : error.message }}</p>
      <button type="button" class="button secondary" @click="refresh">重新读取</button>
    </section>
    <article v-else-if="order">
      <header>
        <div>
          <span class="eyebrow">当前沙箱 · {{ order.order_id }}</span>
          <h1>订单详情</h1>
        </div>
        <strong>{{ order.order_status }}</strong>
      </header>
      <p>成交金额 ¥{{ order.total_amount.toFixed(2) }} · 第 {{ order.version }} 版</p>
      <p v-if="order.expires_at && order.order_status === '待支付'">
        截止 {{ new Date(order.expires_at).toLocaleString('zh-CN') }}
        <span v-if="expiryReached"> · 正在核对支付状态，请刷新订单</span>
        <span v-else-if="remainingMs !== null"> · 剩余约 {{ Math.ceil(remainingMs / 60000) }} 分钟</span>
        <button v-if="expiryReached" type="button" class="button secondary" @click="refresh">刷新订单</button>
      </p>
      <p v-if="order.cancel_reason === 'expired'" class="notice">订单已到期取消，锁定库存已释放。</p>
      <p v-else-if="order.cancel_reason === 'user'" class="notice">订单已主动取消。</p>
      <dl class="summary">
        <div><dt>虚拟收货</dt><dd>{{ order.receiver_summary || '已脱敏' }}</dd></div>
        <div><dt>承运商</dt><dd>{{ order.carrier_name }}</dd></div>
      </dl>
      <ul class="lines">
        <li v-for="item in order.items" :key="item.order_detail_id">
          <span>{{ item.name || item.catalog_sku_id }} · {{ item.model_code || '型号未知' }}</span>
          <span>{{ item.quantity }} 件 · ¥{{ item.subtotal.toFixed(2) }}</span>
        </li>
      </ul>
      <section v-if="order.capabilities.can_pay || order.capabilities.can_cancel" class="actions" aria-label="订单操作">
        <button v-if="order.capabilities.can_pay" type="button" class="button primary"
          :disabled="busy || expiryReached" @click="run('pay')">{{ busy ? '正在处理…' : `模拟支付 ¥${order.total_amount.toFixed(2)}` }}</button>
        <button v-if="order.capabilities.can_cancel" type="button" class="button secondary"
          :disabled="busy || expiryReached" @click="askCancel">取消订单</button>
      </section>
      <section v-if="confirming && action === 'cancel'" class="confirm-panel">
        <p>{{ cancelText }}</p>
        <button type="button" class="button secondary" @click="confirming = false">保留订单</button>
        <button type="button" class="button primary" @click="run('cancel')">
          {{ order.order_status === '待支付' ? '确认取消' : '确认取消并模拟退款' }}
        </button>
      </section>
      <OrderFulfillment :key="order.order_id" :order="order" scope="mine" />
      <p v-if="message" role="status">{{ message }}</p>
    </article>
  </section>
</template>

<style scoped>
.sandbox-order-detail { display: grid; grid-template-columns: minmax(0, 1fr); align-content: start; gap: 16px; min-width: 0; overflow-wrap: anywhere; }
.sandbox-order-detail article, .sandbox-order-detail > a, .confirm-panel { border: 1px solid var(--color-border); border-radius: 12px; padding: 16px; }
.sandbox-order-detail article { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; background: var(--color-surface); }
.sandbox-order-detail header, .actions, .summary > div, .lines li { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.sandbox-order-detail h1, .sandbox-order-detail p { margin: 0; }
.eyebrow { color: var(--color-primary); font-size: 12px; font-weight: 650; }
.summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 0; }
.summary > div { align-items: flex-start; padding: 10px; background: var(--color-surface-subtle); border-radius: 8px; }
.summary dt { color: var(--color-secondary); font-size: 12px; }
.summary dd { margin: 0; text-align: right; }
.lines { list-style: none; padding: 0; margin: 0; border: 1px solid var(--color-border); border-radius: 10px; }
.lines li { padding: 12px; }
.lines li + li { border-top: 1px solid var(--color-border); }
.notice { color: var(--color-danger); }
.confirm-panel { display: grid; gap: 10px; background: var(--color-surface-subtle); }
.confirm-panel p { margin: 0; }
.actions .button { min-height: 44px; }
@container catalog-canvas (max-width: 560px) {
  .summary, .confirm-panel { grid-template-columns: minmax(0, 1fr); }
  .actions .button, .confirm-panel .button { width: 100%; white-space: normal; min-height: 44px; height: auto; }
}
</style>
