<script setup lang="ts">
import { computed, onScopeDispose } from 'vue'
import OperationRecovery from './OperationRecovery.vue'
import SandboxOrderDetail from './SandboxOrderDetail.vue'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { listPersonalOrders, listPlatformOrders, readOrder, type OrderTarget, type PlatformOrderRow, type RealOrder } from '../../services/order-reading'
import { orderHref, orderTarget, type OrderLocation } from '../../services/order-targets'
import { PlatformApiError } from '../../services/api'

const props = defineProps<{ location: OrderLocation }>()
const labels = { archive: '历史归档', sandbox: '当前沙箱', real: '真实订单' }
const interactiveTarget = computed(() => props.location.kind === 'target' && props.location.target.source === 'sandbox'
  ? props.location.target : null)
type Entry = { order: RealOrder | PlatformOrderRow; target: OrderTarget }
const { data, error, loading, refresh } = useCatalogRead(async signal => {
  const location = props.location
  const entries: Entry[] = []
  const missing: string[] = []
  let target: OrderTarget | undefined
  if (location.kind === 'target') target = location.target
  if (location.kind === 'legacy') {
    const exact = location.order
    const sourceSignal = () => AbortSignal.any([signal, AbortSignal.timeout(8_000)])
    const results = await Promise.allSettled([
      listPlatformOrders(new URLSearchParams({ scope: 'mine', exact, limit: '2' }), sourceSignal()),
      listPersonalOrders(new URLSearchParams({ exact, limit: '1' }), sourceSignal()),
    ])
    signal.throwIfAborted()
    for (const [index, result] of results.entries()) {
      if (result.status === 'rejected') {
        if (result.reason instanceof PlatformApiError && result.reason.status === 401) throw result.reason
        missing.push(index === 0 ? '平台订单' : '真实订单')
        continue
      }
      const page = result.value
      const candidates: Entry[] = []
      for (const order of page.items) {
        const candidate = orderTarget(order)
        if (candidate) candidates.push({ order, target: candidate })
      }
      if (page.total !== candidates.length || page.next_cursor) missing.push(index === 0 ? '平台订单' : '真实订单')
      entries.push(...candidates)
    }
    if (entries.length === 1 && !missing.length) target = entries[0]?.target
  }
  // 已明确的目标只读该来源。旧链接只有在两边均完整且唯一时才读取详情。
  const detail = target && !interactiveTarget.value ? await readOrder(target, signal) : null
  return { entries, missing, detail }
}, () => props.location.kind === 'invalid' ? null : JSON.stringify(props.location), { cache: 'no-store' })
window.addEventListener('zhanggui:commerce-changed', refresh)
onScopeDispose(() => window.removeEventListener('zhanggui:commerce-changed', refresh))
</script>

<template>
  <section class="order-locator" aria-label="订单定位">
    <a href="#/orders">返回我的订单</a>
    <h1>订单核对</h1>
    <SandboxOrderDetail v-if="interactiveTarget" :target="interactiveTarget" />
    <template v-else>
    <OperationRecovery v-if="location.kind === 'target' && location.target.source === 'sandbox' && !error"
      scope="mine" :round="location.target.round_id" :order-id="location.target.order_id" @changed="refresh" @expired="refresh" />
    <p v-if="location.kind === 'invalid'" role="alert">地址无效，请返回订单列表。</p>
    <p v-else-if="loading" role="status">正在核对订单来源与访问权限…</p>
    <div v-else-if="error" role="alert">
      <p>{{ error.status === 404 ? '记录不存在或当前账号不可访问。' : error.message }}</p>
      <button type="button" class="button secondary" @click="refresh">重新核对</button>
    </div>
    <article v-else-if="data?.detail">
      <h2>{{ labels[data.detail.source] }} · {{ data.detail.order_id }}</h2>
      <p>{{ data.detail.order_status || '状态未知' }} · {{ data.detail.create_time ? new Date(data.detail.create_time).toLocaleString('zh-CN') : '时间未知' }}</p>
      <p v-if="data.detail.source === 'archive'">{{ data.detail.read_only_reason }}
        <span v-if="data.detail.missing_fields.length">未核实项为 {{ data.detail.missing_fields.join('、') }}</span>
      </p>
      <template v-if="data.detail.source === 'real'">
        <p v-for="item in data.detail.items" :key="item.order_detail_id">{{ item.sku_name }} × {{ item.sku_count }}</p>
        <a :href="'#/orders?source=real&view=logistics&order=' + data.detail.order_id">查看关联物流</a>
      </template>
      <template v-else>
        <p v-if="typeof data.detail.total_amount === 'number'">成交金额 ¥{{ data.detail.total_amount.toFixed(2) }}</p>
        <p v-for="(item, i) in data.detail.items" :key="item.order_detail_id ?? i">{{ item.name || item.catalog_sku_id || '商品未知' }} × {{ item.quantity ?? '数量未知' }}</p>
        <p v-for="(claim, i) in data.detail.postsales" :key="claim.postsale_id ?? i">{{ claim.postsale_type || '售后' }} · {{ claim.postsale_status || '进度未知' }}</p>
      </template>
      <p v-if="!data.detail.items.length">暂无可核实的明细。</p>
    </article>
    <template v-else-if="data">
      <div v-if="data.missing.length" role="alert">
        <p>{{ data.missing.join('、') }}暂不可用，尚不能确认全部来源。</p>
        <button type="button" class="button secondary" @click="refresh">重新核对</button>
      </div>
      <p v-else-if="!data.entries.length">记录不存在或当前账号不可访问。</p>
      <p v-if="data.entries.length">请选择要查看的订单来源。</p>
      <a v-for="entry in data.entries" :key="orderHref(entry.target)" :href="'#' + orderHref(entry.target)">
        {{ labels[entry.target.source] }} · {{ entry.target.order_id }} · {{ entry.order.order_status || '状态未知' }} ·
        {{ entry.order.create_time ? new Date(entry.order.create_time).toLocaleString('zh-CN') : '时间未知' }}
      </a>
    </template>
    </template>
  </section>
</template>

<style scoped>
.order-locator { display: grid; grid-template-columns: minmax(0, 1fr); align-content: start; gap: 16px; width: min(100%, 840px); margin-inline: auto; overflow-wrap: anywhere; }
.order-locator article, .order-locator > a { border-radius: 12px; border: 1px solid var(--color-border); padding: 16px; }
.order-locator a { color: inherit; min-height: 44px; }
</style>
