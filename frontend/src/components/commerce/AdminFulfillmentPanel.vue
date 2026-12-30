<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { commerceClient, type SandboxOrderDetail } from '../../services/commerce'

const emit = defineEmits<{ changed: [] }>()

const loading = ref(false)
const busyId = ref('')
const statusFilter = ref('')
const error = ref('')
const notice = ref('')
const orders = ref<SandboxOrderDetail[]>([])
const cleaning = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await commerceClient.listOrders('all', statusFilter.value || undefined)
    orders.value = res.items
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '读取沙箱履约列表失败。'
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())

async function run(orderId: string, fn: () => Promise<SandboxOrderDetail>, ok: string) {
  if (busyId.value) return
  busyId.value = orderId
  error.value = ''
  notice.value = ''
  try {
    const updated = await fn()
    const idx = orders.value.findIndex(o => o.order_id === updated.order_id)
    if (idx >= 0) orders.value.splice(idx, 1, updated)
    notice.value = ok
    emit('changed')
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '操作失败。'
  } finally {
    busyId.value = ''
  }
}

async function cleanupAll() {
  if (cleaning.value || !window.confirm('确认清理全部 SIM- 沙箱演示订单？历史基准订单与验收数据不会被触碰。')) return
  cleaning.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await commerceClient.cleanupSandboxOrders()
    notice.value = `已安全清理 ${res.deleted_orders} 笔沙箱演示订单。`
    await load()
    emit('changed')
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '清理失败。'
  } finally {
    cleaning.value = false
  }
}
</script>

<template>
  <section class="adm-sbx-panel" aria-label="沙箱订单发货与售后审核台">
    <header class="adm-sbx-head">
      <div>
        <span class="adm-sbx-eyebrow">ADMIN SANDBOX FULFILLMENT · 发货与售后审核台</span>
        <h2>沙箱演示订单管控（仅限 SIM- 前缀）</h2>
      </div>
      <div class="adm-sbx-tools">
        <select v-model="statusFilter" @change="load">
          <option value="">全部状态</option>
          <option value="待发货">待发货</option>
          <option value="已发货">运输中</option>
          <option value="anomaly">异常滞留</option>
          <option value="售后中">售后中</option>
          <option value="已完成">已完成</option>
        </select>
        <button type="button" class="adm-btn" :disabled="loading" @click="load">刷新</button>
        <button type="button" class="adm-btn is-danger" :disabled="cleaning || !orders.length" @click="cleanupAll">
          {{ cleaning ? '清理中…' : '清理全部沙箱演示单' }}
        </button>
      </div>
    </header>

    <p v-if="notice" class="adm-msg is-ok" role="status">{{ notice }}</p>
    <p v-if="error" class="adm-msg is-err" role="alert">{{ error }}</p>

    <div v-if="!orders.length && !loading" class="adm-empty">当前筛选下暂无沙箱演示订单。</div>
    <div v-else class="adm-list">
      <article v-for="order in orders" :key="order.order_id" class="adm-row">
        <div class="adm-row-main">
          <strong>{{ order.order_id }}</strong>
          <span class="adm-tag">{{ order.order_status }}</span>
          <span class="adm-tag is-stage">{{ order.stage_label }}</span>
          <span v-if="order.anomaly_code" class="adm-tag is-err">异常滞留</span>
          <span class="adm-sub">¥{{ order.total_amount.toFixed(2) }} · {{ order.carrier_name || '顺丰' }} · {{ order.destination_city }}</span>
        </div>
        <div class="adm-row-actions">
          <button
            v-if="order.capabilities.can_advance"
            type="button"
            class="adm-btn is-primary"
            :disabled="busyId === order.order_id"
            @click="run(order.order_id, () => commerceClient.advanceLogistics(order.order_id, order.carrier_name), '已推进物流节点。')"
          >
            {{ order.stage_index === 0 ? '模拟发货' : '推进节点' }}
          </button>
          <button
            v-if="order.capabilities.can_toggle_anomaly"
            type="button"
            class="adm-btn"
            :disabled="busyId === order.order_id"
            @click="run(order.order_id, () => commerceClient.toggleAnomaly(order.order_id, !order.anomaly_code), order.anomaly_code ? '已解除异常。' : '已注入延迟异常。')"
          >
            {{ order.anomaly_code ? '解除异常' : '注入异常' }}
          </button>
        </div>

        <div v-if="order.postsales.length" class="adm-ps-list">
          <div v-for="ps in order.postsales" :key="ps.postsale_id" class="adm-ps-item">
            <span>{{ ps.postsale_id }} · {{ ps.postsale_type }} · <strong>{{ ps.postsale_status }}</strong> · {{ ps.postsale_reason }}</span>
            <div class="adm-ps-btns">
              <button
                v-if="ps.postsale_status === '审核中'"
                type="button"
                class="adm-btn is-primary"
                :disabled="busyId === order.order_id"
                @click="run(order.order_id, () => commerceClient.reviewPostsale(ps.postsale_id, 'approve'), '售后已通过并生成逆向物流。')"
              >
                审核通过
              </button>
              <button
                v-if="ps.postsale_status === '审核中'"
                type="button"
                class="adm-btn is-danger"
                :disabled="busyId === order.order_id"
                @click="run(order.order_id, () => commerceClient.reviewPostsale(ps.postsale_id, 'reject'), '已驳回售后申请。')"
              >
                驳回
              </button>
              <button
                v-if="['退款中', '退货中', '换退货'].includes(ps.postsale_status)"
                type="button"
                class="adm-btn is-primary"
                :disabled="busyId === order.order_id"
                @click="run(order.order_id, () => commerceClient.reviewPostsale(ps.postsale_id, 'complete'), '售后已完结。')"
              >
                标记完结
              </button>
            </div>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.adm-sbx-panel {
  display: grid;
  gap: 12px;
  padding: 16px 18px;
  border-radius: 16px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  margin-bottom: 16px;
}
.adm-sbx-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
.adm-sbx-eyebrow { display: block; font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; color: var(--color-primary); margin-bottom: 2px; }
.adm-sbx-head h2 { margin: 0; font-size: 16px; color: var(--color-text); }
.adm-sbx-tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.adm-sbx-tools select { height: 32px; padding: 0 8px; border-radius: 8px; border: 1px solid var(--color-border-strong); background: var(--color-surface); font-size: 12px; }
.adm-msg { margin: 0; padding: 7px 11px; border-radius: 8px; font-size: 12.5px; }
.adm-msg.is-ok { background: var(--color-success-bg); color: var(--color-success); }
.adm-msg.is-err { background: var(--color-danger-bg); color: var(--color-danger); }
.adm-empty { font-size: 13px; color: var(--color-secondary); }
.adm-list { display: grid; gap: 8px; }
.adm-row { display: grid; gap: 8px; padding: 11px 13px; border-radius: 10px; border: 1px solid var(--color-border); background: var(--color-surface-subtle); }
.adm-row-main { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 13px; }
.adm-tag { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; background: var(--color-selected); color: var(--color-primary-hover); }
.adm-tag.is-stage { background: var(--color-surface); border: 1px solid var(--color-border); color: var(--color-secondary); }
.adm-tag.is-err { background: var(--color-danger-bg); color: var(--color-danger); }
.adm-sub { font-size: 12px; color: var(--color-secondary); }
.adm-row-actions, .adm-ps-btns { display: flex; flex-wrap: wrap; gap: 6px; }
.adm-ps-list { display: grid; gap: 6px; padding-top: 6px; border-top: 1px solid var(--color-border); }
.adm-ps-item { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: var(--color-text); }
.adm-btn { padding: 5px 10px; border-radius: 8px; border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-secondary); font-size: 12px; font-weight: 600; cursor: pointer; }
.adm-btn.is-primary { background: var(--color-primary-hover); border-color: var(--color-primary-hover); color: var(--color-on-primary); }
.adm-btn.is-danger { background: var(--color-danger-bg); border-color: var(--color-danger-border); color: var(--color-danger); }
.adm-btn:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
