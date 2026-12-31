<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { PlatformApiError } from '../../services/api'
import { onAccessInvalidated } from '../../services/access-context'
import { auth, loginCheck } from '../../services/auth'
import { orderHref } from '../../services/order-targets'
import { reconnectDelay } from '../../services/reconnect'
import type { SandboxOrderDetail } from '../../services/commerce'
import type { OrderScope } from '../../services/commerce-access'
import {
  canRetry, closeIfUnprocessed, finishOperation, observeOperations, pendingOperations,
  readOperation, retireRound, retryOperation, submitting, type OperationRef, type OperationResult,
} from '../../services/commerce-operations'
import MotionModal from '../ui/MotionModal.vue'

const props = defineProps<{ scope: OrderScope; round?: string; orderId?: string; creationOnly?: boolean }>()
const emit = defineEmits<{ changed: []; expired: [] }>()
const pending = ref<OperationRef[]>([])
const active = ref<OperationRef>()
const busy = ref(false)
const canClose = ref(false)
const confirming = ref(false)
const conflict = ref(false)
const message = ref('')
const result = ref('')
const latest = ref<SandboxOrderDetail>()
const revision = ref(0)
const retryable = computed(() => {
  void revision.value
  return !conflict.value && active.value && canRetry(active.value)
})
let request: AbortController | undefined
let unobserve: (() => void) | undefined

function dismiss() {
  request?.abort()
  request = undefined
  busy.value = confirming.value = canClose.value = conflict.value = false
  message.value = ''
  active.value = undefined
}

function sync() {
  revision.value++
  pending.value = pendingOperations(props.scope, props.round).filter(item =>
    (!props.creationOnly || item.action === 'create') && (!props.orderId || item.order_id === props.orderId))
  const current = active.value
  if (current && !pending.value.some(item => item.idempotency_key === current.idempotency_key
    && item.round_id === current.round_id && item.action === current.action && item.order_id === current.order_id
    && item.order_detail_id === current.order_detail_id && item.postsale_id === current.postsale_id)) dismiss()
}
function reset() {
  dismiss()
  pending.value = []
  result.value = ''
  latest.value = undefined
}
const unsubscribe = onAccessInvalidated(reset)
onMounted(() => { unobserve = observeOperations(sync); sync() })
onBeforeUnmount(() => { dismiss(); unsubscribe(); unobserve?.() })
watch([() => props.scope, () => props.orderId, () => props.creationOnly,
  () => auth.user?.id, () => loginCheck.refreshing], () => {
  reset()
  sync()
})
watch(() => props.round, (round, previous) => {
  if (previous || (latest.value && latest.value.round_id !== round)) reset()
  sync()
})

function resolved(ref: OperationRef, value: OperationResult) {
  if (value.outcome === 'succeeded') {
    latest.value = value.order
    result.value = `原操作已成功。订单 ${value.order.order_id} 当前为「${value.order.order_status}」。请核对订单和本机清单。`
  } else if (value.outcome === 'rejected') {
    result.value = `原操作已被拒绝。${value.error.message} 请重新读取并确认，原报价仅供参考。`
  } else if (value.outcome === 'closed') {
    result.value = '原请求已关闭，迟到的提交不会执行。请重新读取并确认。'
  } else return false
  dismiss()
  finishOperation(ref, value.outcome === 'succeeded')
  if (value.outcome !== 'succeeded') emit('changed')
  return true
}

async function check(ref: OperationRef, mode: 'read' | 'close' | 'retry' = 'read') {
  if (busy.value || submitting(ref)) return
  if (mode === 'close' && (!canClose.value || !confirming.value || canRetry(ref))) return
  if (active.value?.idempotency_key !== ref.idempotency_key || active.value?.round_id !== ref.round_id) conflict.value = false
  active.value = ref
  canClose.value = confirming.value = false
  result.value = ''
  latest.value = undefined
  busy.value = true
  const current = request = new AbortController()
  message.value = mode === 'retry' ? '正在按原请求重试…' : '正在核对原操作…'
  try {
    for (let attempt = 0; attempt < 4; attempt++) {
      if (attempt) await reconnectDelay(attempt - 1, current.signal)
      let uncertain = false
      try {
        const value = attempt || mode === 'read' ? await readOperation(ref, current.signal)
          : mode === 'close' ? await closeIfUnprocessed(ref, current.signal) : await retryOperation(ref, current.signal)
        if (current.signal.aborted || resolved(ref, value)) return
        message.value = '仍在处理，稍后再核对。'
      } catch (failure) {
        if (current.signal.aborted) return
        if (failure instanceof PlatformApiError) {
          if (failure.code === 'ROUND_CHANGED') {
            result.value = '原演示轮次已结束，不再重试。'
            dismiss()
            retireRound(ref.round_id)
            emit('expired')
            return
          }
          if (failure.code === 'IDEMPOTENCY_CONFLICT') {
            conflict.value = true
            message.value = '提交内容与原操作不一致，请先核对原结果。'
            return
          }
          if ([401, 403, 422].includes(failure.status)) {
            conflict.value = true
            message.value = failure.message
            return
          }
          if (failure.code === 'OPERATION_IN_PROGRESS') message.value = '仍在处理，稍后再核对。'
          else if (failure.status === 404) {
            message.value = '暂未查到可确认的结果，原请求仍可能在途。'
            uncertain = true
          } else message.value = '暂未确认是否成功，请先核对原操作。'
        } else message.value = '暂未确认是否成功，请先核对原操作。'
      }
      if (attempt === 3 && uncertain && !conflict.value && !canRetry(ref)) canClose.value = true
    }
  } catch (failure) {
    if (!current.signal.aborted) message.value = '核对中断，请继续核对原操作。'
  } finally {
    if (request === current) busy.value = false
  }
}
</script>

<template>
  <section v-if="pending.length || result" class="recovery" aria-label="原操作核对">
    <p v-if="result" role="status">{{ result }}</p>
    <details v-if="latest">
      <summary>查看核对时的订单明细</summary>
      <a v-if="scope === 'mine'" :href="'#' + orderHref({ source: 'sandbox', order_id: latest.order_id, round_id: latest.round_id })">查看原订单</a>
      <ul>
        <li v-for="line in latest.items" :key="line.order_detail_id">
          {{ line.name || line.catalog_sku_id }} × {{ line.quantity }} · ¥{{ line.subtotal.toFixed(2) }}
        </li>
      </ul>
    </details>
    <div v-for="(item, index) in pending" :key="item.round_id + ':' + item.idempotency_key" class="pending">
      <span>{{ item.action === 'create' ? '上一次下单尚未核实' : '有操作待核对' }} · 第 {{ index + 1 }} 笔</span>
      <button type="button" class="button secondary" :disabled="busy || submitting(item)" @click="check(item)">
        {{ submitting(item) ? '正在提交，请勿重复操作' : item.action === 'create' ? '核对上次下单' : '核对原操作' }}
      </button>
    </div>
    <div v-if="active" class="pending" @keydown.esc="dismiss">
      <p role="status">{{ message }}</p>
      <button v-if="!busy" type="button" class="button secondary" @click="check(active)">继续核对</button>
      <button v-if="!busy && retryable" type="button" class="button secondary" @click="check(active, 'retry')">按原请求重试</button>
      <button v-else-if="!busy && canClose" type="button" class="button secondary" @click="confirming = true">停止等待并核对结果</button>
      <button type="button" class="button secondary" @click="dismiss">收起</button>
    </div>
    <MotionModal :open="confirming" labelled-by="stop-waiting" @close="confirming = false">
      <section v-if="active" class="confirm-panel">
        <h2 id="stop-waiting">停止等待并核对结果</h2>
        <p>系统会先核对这次提交。已生效的操作会保留，尚未受理的请求将停止执行。此操作不会取消订单或退款。</p>
        <button type="button" autofocus class="button secondary" @click="confirming = false">继续等待</button>
        <button type="button" class="button secondary" @click="check(active, 'close')">停止等待并核对结果</button>
      </section>
    </MotionModal>
  </section>
</template>

<style scoped>
.recovery { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--color-border); border-radius: 12px; }
.pending { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.recovery button { min-height: 44px; }
.recovery p { margin: 0; overflow-wrap: anywhere; }
</style>
