<script setup lang="ts">
import { onScopeDispose, ref, watch } from 'vue'
import OrderFulfillment from './OrderFulfillment.vue'
import OperationRecovery from './OperationRecovery.vue'
import { orderHref } from '../../services/order-targets'
import { observeRound, retireRound } from '../../services/commerce-operations'
import { listPlatformOrders } from '../../services/order-reading'
import type { OrderScope } from '../../services/commerce-access'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { onAccessInvalidated } from '../../services/access-context'

const props = withDefaults(defineProps<{ scope?: OrderScope; initialExact?: string }>(), { scope: 'mine' })
const emit = defineEmits<{ changed: []; round: [value: string] }>()
const round = ref<string>()
const source = ref('')
const status = ref('')
const draft = ref(props.initialExact ?? '')
const exact = ref(draft.value)
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const message = ref('')
const { data, error, loading, refresh } = useCatalogRead(signal => {
  const query = new URLSearchParams({ scope: props.scope, limit: '30' })
  if (exact.value) query.set('exact', exact.value)
  if (source.value) query.set('source', source.value)
  if (status.value) query.set('status', status.value)
  if (cursor.value) query.set('cursor', cursor.value)
  return listPlatformOrders(query, signal)
}, () => JSON.stringify([props.scope, source.value, status.value, exact.value, cursor.value]), { cache: 'no-store' })

watch(data, value => {
  if (!value) return
  if (round.value && value.round_id !== round.value) retireRound(round.value)
  round.value = value.round_id
  observeRound(value.round_id)
  emit('round', value.round_id)
})
function recovered() {
  void refresh()
  emit('changed')
}
window.addEventListener('zhanggui:round-changed', first)
onScopeDispose(() => window.removeEventListener('zhanggui:round-changed', first))
window.addEventListener('zhanggui:commerce-changed', recovered)
onScopeDispose(() => window.removeEventListener('zhanggui:commerce-changed', recovered))
function expired() {
  round.value = undefined
  if (!cursor.value) void refresh()
  first()
}
function first() {
  cursor.value = null
  trail.value = []
}
function filter() {
  const value = draft.value.trim()
  if (value && !/^[A-Za-z0-9_-]{1,50}$/.test(value)) {
    message.value = '请输入完整订单编号。'
    return
  }
  message.value = ''
  if (value === exact.value && !cursor.value) void refresh()
  exact.value = value
  first()
}
function next() {
  if (!data.value?.next_cursor) return
  trail.value.push(cursor.value)
  cursor.value = data.value.next_cursor
}
watch([source, status, () => props.scope], first, { flush: 'sync' })
watch(error, failure => {
  if (!failure) return
  if (failure.code === 'ROUND_CHANGED' && round.value) {
    retireRound(round.value)
    round.value = undefined
  }
  if (['INVALID_CURSOR', 'ROUND_CHANGED'].includes(failure.code) && cursor.value) {
    message.value = '演示轮次或分页条件已变化，已返回平台首页。'
    first()
  } else if ([401, 403, 404].includes(failure.status)) first()
})
onScopeDispose(onAccessInvalidated(() => {
  first()
  round.value = undefined
  draft.value = exact.value = message.value = ''
}))
</script>

<template>
  <section class="platform-orders" aria-label="平台沙箱订单">
    <header>
      <h2>{{ scope === 'all' ? '沙箱履约' : '沙箱演示' }}</h2>
      <button type="button" class="button secondary" :disabled="loading" @click="refresh">刷新</button>
    </header>
    <p>仅显示当前轮次和已核实的归档。本人可进入详情办理，后台操作按当前权限和订单状态开放。</p>
    <OperationRecovery v-if="scope === 'mine' || (round && !error)" :round="round" :scope="scope"
      @changed="recovered" @expired="expired" />
    <form @submit.prevent="filter">
      <select v-model="source" aria-label="平台来源">
        <option value="">全部平台记录</option>
        <option value="sandbox">当前演示</option>
        <option value="archive">历史归档</option>
      </select>
      <select v-model="status" aria-label="平台订单状态">
        <option value="">全部状态</option>
        <option v-for="state in ['待支付', '待发货', '已发货', '已签收', '已完成', '已取消']" :key="state">{{ state }}</option>
        <option value="anomaly">物流异常</option>
      </select>
      <input v-model="draft" maxlength="50" aria-label="完整平台订单编号" placeholder="完整平台订单编号" />
      <button class="button secondary" type="submit">查询</button>
    </form>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="loading" role="status">正在读取沙箱订单…</p>
    <p v-else-if="error" role="alert">
      {{ error.status === 503 ? '平台沙箱暂不可用。' : error.message }}
      <button type="button" class="button secondary" @click="refresh">重新读取</button>
    </p>
    <template v-else-if="data">
      <p role="status">平台共 {{ data.total }} 笔 · 本页 {{ data.items.length }} 笔</p>
      <p v-if="!data.items.length">当前范围没有匹配的平台订单。</p>
      <article v-for="order in data.items" :key="[order.source, data.round_id, order.order_id].join('/')">
        <header>
          <a v-if="scope === 'mine'" :href="'#' + orderHref(order.source === 'archive'
            ? { source: 'archive', order_id: order.order_id }
            : { source: 'sandbox', order_id: order.order_id, round_id: order.round_id })">{{ order.order_id }}</a>
          <strong v-else>{{ order.order_id }}</strong>
          <span>{{ order.source === 'archive' ? '只读归档' : '当前沙箱' }} · {{ order.order_status ?? '状态未知' }}</span>
        </header>
        <p>{{ order.create_time ? new Date(order.create_time).toLocaleString('zh-CN') : '创建时间未知' }}
          · {{ typeof order.total_amount === 'number' ? '¥' + order.total_amount.toFixed(2) : '金额未知' }}</p>
        <p v-if="order.source === 'archive'">{{ order.read_only_reason }}
          <span v-if="order.missing_fields.length">未核实项为 {{ order.missing_fields.join('、') }}</span>
        </p>
        <ul v-if="order.items.length">
          <li v-for="(item, index) in order.items" :key="item.order_detail_id ?? index">
            {{ item.name || item.catalog_sku_id || '商品信息未知' }} × {{ item.quantity ?? '数量未知' }}
          </li>
        </ul>
        <p v-else>暂无可核实的明细。</p>
        <OrderFulfillment v-if="order.source === 'sandbox' && scope === 'all'" :order="order" scope="all" />
        <template v-else-if="order.source === 'sandbox'">
          <p v-for="parcel in order.packages" :key="parcel.logistics_id">
            {{ parcel.carrier_name }} · {{ parcel.logistics_id }} {{ parcel.anomaly_code ? '物流异常' : '' }}
          </p>
        </template>
        <template v-if="order.source === 'archive' || scope === 'mine'">
          <p v-for="(claim, index) in order.postsales" :key="claim.postsale_id ?? index">
            {{ claim.postsale_type || '售后' }} · {{ claim.postsale_status || '进度未知' }}
          </p>
        </template>
      </article>
      <header>
        <button type="button" class="button secondary" :disabled="!trail.length" @click="cursor = trail.pop() ?? null">上一页</button>
        <span>平台第 {{ trail.length + 1 }} 页</span>
        <button type="button" class="button secondary" :disabled="!data.next_cursor" @click="next">下一页</button>
      </header>
    </template>
  </section>
</template>

<style scoped>
.platform-orders { display: grid; gap: 12px; margin-block: 16px; }
.platform-orders input, .platform-orders select { min-width: 0; max-width: 100%; min-height: 44px; color: inherit; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 8px; padding-inline: 10px; }
.platform-orders form, .platform-orders header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
.platform-orders article { border: 1px solid var(--border, currentColor); border-radius: 12px; padding: 16px; overflow-wrap: anywhere; }
.platform-orders button { min-height: 44px; justify-self: start; }
.platform-orders p { margin: 0; }
</style>
