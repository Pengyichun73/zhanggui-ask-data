<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { commerceClient, type SandboxOrderDetail } from '../../services/commerce'
import { prepareOrderLookup } from '../../platform'

const emit = defineEmits<{
  loadedIds: [ids: string[]]
  changed: []
}>()

const loading = ref(false)
const busyId = ref('')
const error = ref('')
const notice = ref('')
const orders = ref<SandboxOrderDetail[]>([])
const expandedNodes = ref<Record<string, boolean>>({})
const postsaleOpen = ref<Record<string, boolean>>({})
const postsaleType = ref<Record<string, '退款' | '退货' | '换货'>>({})
const postsaleReason = ref<Record<string, string>>({})
const anomalyReason = ref('干线枢纽分拣积压，预计延迟 12–24 小时')

const stageNames = ['待发货', '已揽收', '干线中转', '派送中', '已签收']
const sourceLabels: Record<string, string> = {
  sku_detail: '来自商品详情',
  selection_list: '来自选型清单',
  selection_plan: '来自选型方案',
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await commerceClient.listOrders('mine')
    orders.value = res.items
    emit('loadedIds', res.items.map(o => o.order_id))
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '读取沙箱演示订单失败。'
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())

function replaceOrder(updated: SandboxOrderDetail) {
  const idx = orders.value.findIndex(o => o.order_id === updated.order_id)
  if (idx >= 0) orders.value.splice(idx, 1, updated)
  else orders.value.unshift(updated)
  emit('loadedIds', orders.value.map(o => o.order_id))
  emit('changed')
}

async function runAction(orderId: string, fn: () => Promise<SandboxOrderDetail>, okText: string) {
  if (busyId.value) return
  busyId.value = orderId
  error.value = ''
  notice.value = ''
  try {
    const updated = await fn()
    replaceOrder(updated)
    notice.value = okText
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '操作未完成，请稍后重试。'
  } finally {
    busyId.value = ''
  }
}

async function submitPostsale(order: SandboxOrderDetail) {
  const reason = (postsaleReason.value[order.order_id] ?? '').trim()
  if (reason.length < 2) {
    error.value = '请填写不少于 2 个字的售后原因。'
    return
  }
  const type = postsaleType.value[order.order_id] ?? '退货'
  await runAction(
    order.order_id,
    () => commerceClient.createPostsale(order.order_id, { postsale_type: type, reason }),
    `已提交模拟${type}售后申请，订单已进入「售后中」。`,
  )
  postsaleOpen.value = { ...postsaleOpen.value, [order.order_id]: false }
  postsaleReason.value = { ...postsaleReason.value, [order.order_id]: '' }
}

function askAi(order: SandboxOrderDetail) {
  if (order.anomaly_code) {
    prepareOrderLookup(
      order.order_id,
      `查询订单 ${order.order_id} 为什么物流异常延迟，并结合当前状态说明后续处理建议`,
    )
    return
  }
  if (order.order_status === '已签收' || order.order_status === '已完成') {
    prepareOrderLookup(
      order.order_id,
      `查询订单 ${order.order_id} 的已购商品原厂手册注意事项与售后退换资格`,
    )
    return
  }
  prepareOrderLookup(order.order_id)
}

const totalActive = computed(() => orders.value.length)
</script>

<template>
  <section v-if="loading || totalActive > 0 || error" class="sbx-panel" aria-label="沙箱演示订单与模拟物流">
    <header class="sbx-head">
      <div>
        <span class="sbx-eyebrow">SANDBOX FULFILLMENT · 全链路演示闭环</span>
        <h2>沙箱演示订单与模拟物流（{{ totalActive }}）</h2>
      </div>
      <button type="button" class="sbx-btn" :disabled="loading" @click="load">刷新演示单</button>
    </header>

    <p v-if="notice" class="sbx-msg is-ok" role="status">{{ notice }}</p>
    <p v-if="error" class="sbx-msg is-err" role="alert">{{ error }}</p>
    <div v-if="loading && !orders.length" class="sbx-loading">正在加载本人沙箱演示订单…</div>

    <div v-if="orders.length" class="sbx-list">
      <article v-for="order in orders" :key="order.order_id" class="sbx-card">
        <div class="sbx-card-top">
          <div class="sbx-id-group">
            <span class="sbx-pill-demo">沙箱演示</span>
            <strong class="sbx-order-id">{{ order.order_id }}</strong>
            <span class="sbx-source-tag">{{ sourceLabels[order.source_type] ?? order.source_type }}</span>
            <a
              v-if="order.source_plan_id"
              class="sbx-plan-link"
              :href="`#/catalog/selection?plan=${encodeURIComponent(order.source_plan_id)}`"
            >
              查看来源方案 ↗
            </a>
          </div>
          <div class="sbx-status-group">
            <span class="sbx-amount">¥{{ order.total_amount.toFixed(2) }} <small>演示价</small></span>
            <span :class="['sbx-status', order.anomaly_code ? 'is-danger' : order.order_status === '已完成' || order.order_status === '已签收' ? 'is-ok' : 'is-info']">
              {{ order.order_status }}
            </span>
          </div>
        </div>

        <div v-if="order.anomaly_code" class="sbx-anomaly-bar" role="alert">
          <strong>⚠ 模拟物流异常（干线中转滞留）：</strong>{{ order.anomaly_note }}
        </div>

        <ol class="sbx-stepper" aria-label="5 阶段模拟物流进度">
          <li
            v-for="(label, idx) in stageNames"
            :key="label"
            :class="[
              idx < order.stage_index ? 'is-done' : idx === order.stage_index ? (order.anomaly_code ? 'is-anomaly' : 'is-active') : 'is-pending',
            ]"
          >
            <span class="step-dot">{{ idx < order.stage_index ? '✓' : idx + 1 }}</span>
            <span class="step-label">{{ label }}</span>
          </li>
        </ol>

        <div class="sbx-items">
          <div v-for="item in order.items" :key="item.catalog_sku_id" class="sbx-item-chip">
            <a :href="`#/catalog/sku/${encodeURIComponent(item.catalog_sku_id)}`">{{ item.brand }} {{ item.model_code }}</a>
            <span>× {{ item.quantity }}</span>
            <small v-if="item.evidence_fingerprint">指纹 {{ item.evidence_fingerprint.slice(0, 10) }}</small>
          </div>
        </div>

        <p class="sbx-meta">
          承运商：<strong>{{ order.carrier_name || '顺丰' }}</strong>
          <template v-if="order.logistics_id"> · 运单号：<code>{{ order.logistics_id }}</code></template>
          · 收货：{{ order.receiver_summary }}
        </p>

        <div class="sbx-actions">
          <button
            v-if="order.capabilities.can_pay"
            type="button"
            class="sbx-btn is-primary"
            :disabled="busyId === order.order_id"
            @click="runAction(order.order_id, () => commerceClient.payOrder(order.order_id), '已完成模拟支付，订单进入待发货。')"
          >
            一键模拟支付
          </button>
          <button
            v-if="order.capabilities.can_advance"
            type="button"
            class="sbx-btn is-primary"
            :disabled="busyId === order.order_id"
            @click="runAction(order.order_id, () => commerceClient.advanceLogistics(order.order_id, order.carrier_name), '已推进至下一模拟物流节点。')"
          >
            {{ order.stage_index === 0 ? '演示模拟发货' : '推进下一物流节点' }}
          </button>
          <button
            v-if="order.capabilities.can_toggle_anomaly"
            type="button"
            :class="['sbx-btn', order.anomaly_code ? 'is-ok' : 'is-warn']"
            :disabled="busyId === order.order_id"
            @click="runAction(
              order.order_id,
              () => commerceClient.toggleAnomaly(order.order_id, !order.anomaly_code, anomalyReason),
              order.anomaly_code ? '已解除物流延迟异常。' : '已注入干线中转延迟异常，可点击问 AI 演示客服诊断。',
            )"
          >
            {{ order.anomaly_code ? '解除异常' : '注入中转延迟异常' }}
          </button>
          <button
            v-if="order.capabilities.can_confirm_receipt"
            type="button"
            class="sbx-btn"
            :disabled="busyId === order.order_id"
            @click="runAction(order.order_id, () => commerceClient.confirmReceipt(order.order_id), order.order_status === '已发货' ? '已确认签收。' : '已标记订单完成。')"
          >
            {{ order.order_status === '已发货' ? '确认签收' : '标记完成' }}
          </button>
          <button
            v-if="order.capabilities.can_cancel"
            type="button"
            class="sbx-btn"
            :disabled="busyId === order.order_id"
            @click="runAction(order.order_id, () => commerceClient.cancelOrder(order.order_id), '已取消沙箱订单并回补演示库存。')"
          >
            取消订单
          </button>
          <button
            v-if="order.capabilities.can_apply_postsale"
            type="button"
            class="sbx-btn"
            @click="postsaleOpen = { ...postsaleOpen, [order.order_id]: !postsaleOpen[order.order_id] }"
          >
            申请模拟售后
          </button>
          <button type="button" class="sbx-btn is-ai" @click="askAi(order)">
            {{ order.anomaly_code ? '问 AI：为什么延迟了？' : '带入 AI 查单/手册/售后' }}
          </button>
          <button
            type="button"
            class="sbx-btn"
            @click="expandedNodes = { ...expandedNodes, [order.order_id]: !expandedNodes[order.order_id] }"
          >
            {{ expandedNodes[order.order_id] ? '收起轨迹' : `完整轨迹 (${order.nodes.length})` }}
          </button>
        </div>

        <form v-if="postsaleOpen[order.order_id]" class="sbx-postsale-form" @submit.prevent="submitPostsale(order)">
          <select
            :value="postsaleType[order.order_id] ?? '退货'"
            @change="postsaleType = { ...postsaleType, [order.order_id]: ($event.target as HTMLSelectElement).value as '退款' | '退货' | '换货' }"
          >
            <option value="退货">退货</option>
            <option value="退款">退款</option>
            <option value="换货">换货</option>
          </select>
          <input
            type="text"
            placeholder="输入售后原因（例如：包装轻微破损，申请换货）"
            :value="postsaleReason[order.order_id] ?? ''"
            @input="postsaleReason = { ...postsaleReason, [order.order_id]: ($event.target as HTMLInputElement).value }"
          />
          <button type="submit" class="sbx-btn is-primary" :disabled="busyId === order.order_id">提交售后申请</button>
        </form>

        <div v-if="order.postsales.length" class="sbx-postsales">
          <div v-for="ps in order.postsales" :key="ps.postsale_id" class="sbx-ps-row">
            <strong>{{ ps.postsale_type }} · {{ ps.postsale_status }}</strong>
            <span>{{ ps.postsale_reason }}</span>
            <code v-if="ps.return_logistics_id">逆向单 {{ ps.return_logistics_id }}</code>
          </div>
        </div>

        <ol v-if="expandedNodes[order.order_id]" class="sbx-timeline">
          <li v-for="(node, idx) in [...order.nodes].reverse()" :key="idx" :class="{ 'is-anomaly': node.anomaly }">
            <span class="tl-time">{{ node.time }}</span>
            <strong>{{ node.title }} · {{ node.location }}</strong>
            <p>{{ node.detail }}</p>
          </li>
        </ol>
      </article>
    </div>
  </section>
</template>

<style scoped>
.sbx-panel {
  display: grid;
  gap: 12px;
  padding: 16px 18px;
  border-radius: 16px;
  border: 1px solid var(--color-primary-border);
  background: linear-gradient(180deg, color-mix(in srgb, var(--color-selected) 55%, var(--color-surface)) 0%, var(--color-surface) 100%);
  margin-bottom: 16px;
}
.sbx-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
.sbx-eyebrow { display: block; font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; color: var(--color-primary); margin-bottom: 2px; }
.sbx-head h2 { margin: 0; font-size: 17px; color: var(--color-text); }
.sbx-msg { margin: 0; padding: 8px 12px; border-radius: 9px; font-size: 12.5px; }
.sbx-msg.is-ok { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }
.sbx-msg.is-err { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.sbx-loading { font-size: 13px; color: var(--color-secondary); }
.sbx-list { display: grid; gap: 12px; }
.sbx-card {
  display: grid;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 14px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
}
.sbx-card-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
.sbx-id-group, .sbx-status-group { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.sbx-pill-demo {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary-hover);
  font-size: 11px;
  font-weight: 700;
}
.sbx-order-id { font-family: var(--font-mono); font-size: 14px; color: var(--color-text); }
.sbx-source-tag { font-size: 11.5px; color: var(--color-secondary); }
.sbx-plan-link { font-size: 11.5px; color: var(--color-primary); text-decoration: none; font-weight: 600; }
.sbx-amount { font-size: 14px; font-weight: 700; color: var(--color-text); font-variant-numeric: tabular-nums; }
.sbx-amount small { font-size: 11px; font-weight: 500; color: var(--color-secondary); }
.sbx-status { padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
.sbx-status.is-ok { background: var(--color-success-bg); color: var(--color-success); }
.sbx-status.is-info { background: var(--color-selected); color: var(--color-primary-hover); }
.sbx-status.is-danger { background: var(--color-danger-bg); color: var(--color-danger); }
.sbx-anomaly-bar {
  padding: 8px 12px;
  border-radius: 9px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12.5px;
}
.sbx-stepper {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}
.sbx-stepper li {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  font-size: 12px;
  color: var(--color-secondary);
}
.sbx-stepper li.is-done { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); font-weight: 600; }
.sbx-stepper li.is-active { background: var(--color-selected); border-color: var(--color-primary); color: var(--color-primary-hover); font-weight: 700; }
.sbx-stepper li.is-anomaly {
  background: var(--color-danger-bg);
  border-color: var(--color-danger);
  color: var(--color-danger);
  font-weight: 700;
  animation: sbx-anomaly-pulse 1.8s ease-in-out infinite;
}
@keyframes sbx-anomaly-pulse {
  0%, 100% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-danger) 28%, transparent); }
  50% { box-shadow: 0 0 0 5px color-mix(in srgb, var(--color-danger) 0%, transparent); }
}
@media (prefers-reduced-motion: reduce) {
  .sbx-stepper li.is-anomaly { animation: none; }
}
.step-dot {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--color-surface);
  display: inline-grid;
  place-items: center;
  font-size: 11px;
  flex: none;
}
.sbx-items { display: flex; flex-wrap: wrap; gap: 6px; }
.sbx-item-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  font-size: 12px;
}
.sbx-item-chip a { color: var(--color-primary); text-decoration: none; font-weight: 600; }
.sbx-item-chip small { font-family: var(--font-mono); color: var(--color-secondary); font-size: 10.5px; }
.sbx-meta { margin: 0; font-size: 12px; color: var(--color-secondary); }
.sbx-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.sbx-btn {
  padding: 6px 11px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.sbx-btn:hover:not(:disabled) { border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.sbx-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.sbx-btn.is-primary { background: var(--color-primary-hover); border-color: var(--color-primary-hover); color: var(--color-on-primary); }
.sbx-btn.is-warn { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
.sbx-btn.is-ok { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.sbx-btn.is-ai { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.sbx-postsale-form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.sbx-postsale-form select,
.sbx-postsale-form input {
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  font-size: 12.5px;
}
.sbx-postsale-form input { flex: 1 1 220px; }
.sbx-postsales { display: grid; gap: 6px; }
.sbx-ps-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  font-size: 12px;
  color: var(--color-warning);
}
.sbx-timeline {
  margin: 0;
  padding: 10px 12px 10px 26px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 8px;
  font-size: 12px;
}
.sbx-timeline li.is-anomaly strong { color: var(--color-danger); }
.tl-time { display: block; font-family: var(--font-mono); font-size: 11px; color: var(--color-secondary); }
.sbx-timeline p { margin: 2px 0 0; color: var(--color-secondary); }
@media (max-width: 720px) {
  .sbx-stepper { grid-template-columns: 1fr 1fr; }
}
</style>
