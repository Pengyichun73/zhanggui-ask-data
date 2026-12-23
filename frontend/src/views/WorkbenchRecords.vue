<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readWorkbenchPage, type ReadKind } from '../services/admin'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import { prepareOrderLookup } from '../platform'

const props = defineProps<{ kind: ReadKind; orderId?: string }>()
const admin = computed(() => !['orders', 'logistics'].includes(props.kind))
const permission = computed(() => ({ express: 'express.read', users: 'customers.read', products: 'catalog.read', orders: '', logistics: '' })[props.kind])
const access = useCatalogRead(readAdminAccess, () => admin.value ? 'records-access' : null)
const allowed = computed(() => !admin.value || !!access.data.value?.permissions.includes(permission.value))
const draft = ref('')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const notice = ref('')
const page = useCatalogRead(signal => readWorkbenchPage(props.kind, cursor.value, exact.value, signal), () => allowed.value ? JSON.stringify([props.kind, exact.value, cursor.value]) : null)
const title = computed(() => ({ express: '快递关联台账', users: '业务客户', products: '商品主数据', orders: '本人订单与物流', logistics: '本人订单关联物流' })[props.kind])
type ReadItem = { reference: string; values: (string | null)[] }
type OrderGroup = { id: string; items: ReadItem[] }
type FulfillmentStage = { label: string; state: 'complete' | 'pending' | 'next'; detail: string }
const orderGroups = computed<OrderGroup[]>(() => {
  const groups: OrderGroup[] = []
  for (const item of page.data.value?.items ?? []) {
    const id = item.values[0] ?? item.reference
    const group = groups.find(value => value.id === id)
    if (group) group.items.push(item)
    else groups.push({ id, items: [item] })
  }
  return groups
})
const orderVolume = computed(() => {
  const totalOrders = orderGroups.value.length
  const totalLines = page.data.value?.items.length ?? 0
  let withLogistics = 0
  let signed = 0
  for (const g of orderGroups.value) {
    const s = g.items[0]?.values[6] ?? ''
    if (countFromSummary(s, '物流') > 0) withLogistics++
    if (countFromSummary(s, '已签收') > 0) signed++
  }
  return { totalOrders, totalLines, withLogistics, signed }
})
function countFromSummary(summary: string | null | undefined, label: string): number {
  const match = summary?.match(new RegExp(`${label}\\s+(\\d+)`))
  const value = match ? Number(match[1]) : 0
  return Number.isSafeInteger(value) && value >= 0 ? value : 0
}
function fulfillmentStages(group: OrderGroup): FulfillmentStage[] {
  const first = group.items[0]
  const summary = first?.values[6] ?? ''
  const logisticsCount = countFromSummary(summary, '物流')
  const signedCount = countFromSummary(summary, '已签收')
  return [
    { label: '订单登记', state: first?.values[4] ? 'complete' : 'pending', detail: first?.values[4] ?? '未登记' },
    { label: '物流关联', state: logisticsCount > 0 ? 'complete' : 'pending', detail: logisticsCount > 0 ? `${logisticsCount} 条` : '未登记' },
    { label: '签收登记', state: signedCount > 0 ? 'complete' : 'pending', detail: signedCount > 0 ? `${signedCount} 条` : '未登记' },
    { label: '售后核对', state: 'next', detail: '进入工作台核对' },
  ]
}
const expanded = ref('')
const logistics = ref<Record<string, { loading: boolean; error: string; items: { reference: string; values: (string | null)[] }[] }>>({})
async function copyOrder(id: string) { try { await navigator.clipboard.writeText(id); notice.value = `订单编号 ${id} 已复制。` } catch { notice.value = '复制未完成，请手动选择订单编号。' } }
async function toggleLogistics(id: string) {
  expanded.value = expanded.value === id ? '' : id
  if (!expanded.value || logistics.value[id]) return
  logistics.value[id] = { loading: true, error: '', items: [] }
  try { const value = await readWorkbenchPage('logistics', null, id, AbortSignal.timeout(15_000)); logistics.value[id] = { loading: false, error: '', items: value.items } }
  catch (failure) { logistics.value[id] = { loading: false, error: failure instanceof Error ? failure.message : '物流暂不可读', items: [] } }
}
const columns = computed(() => ({ express: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'], users: ['脱敏客户引用', '资料范围'], products: ['商品编号', '商品名称', '品牌', '型号', '目录版本'], orders: ['订单编号', '订单行编号', '商品名称', '数量', '订单状态', '创建时间（源库）', '订单物流汇总'], logistics: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'] })[props.kind])
function filter() {
  const input = draft.value.trim()
  if (input && !/^[A-Za-z0-9_-]{1,64}$/.test(input)) { notice.value = '请输入最多64位的完整编号，仅包含字母、数字、下划线或短横线。'; return }
  notice.value = ''; cursor.value = null; trail.value = []
  if (exact.value === input) void page.refresh()
  else exact.value = input
}
function next() { if (page.data.value?.next_cursor) { trail.value.push(cursor.value); cursor.value = page.data.value.next_cursor } }
function previous() { if (trail.value.length) cursor.value = trail.value.pop() ?? null }
function restart() { cursor.value = null; trail.value = []; void page.refresh() }
</script>

<template>
  <div class="view-header"><div><h1>{{ title }}</h1><p class="view-subtitle">只读记录 · 按稳定编号顺序分页 · 翻页期间记录可能变化</p></div><a class="button secondary" :href="admin ? '#/admin' : '#/catalog'">{{ admin ? '返回管理后台' : '返回货架' }}</a></div>
  <p v-if="admin && access.loading.value" class="catalog-read-state" role="status">正在读取管理权限…</p>
  <section v-else-if="admin && access.error.value" class="catalog-read-state" role="alert"><p>{{ access.error.value.message }}</p><button class="button secondary" type="button" @click="access.refresh">重新读取权限</button></section>
  <section v-else-if="!allowed" class="catalog-read-state"><h2>{{ access.data.value?.enabled ? '当前身份没有此读取权限' : '管理后台尚未开放' }}</h2><p>登录身份不会自动获得管理权限，刷新权限前不会保留上一批记录。</p><button class="button secondary" type="button" @click="access.refresh">重新读取权限</button></section>
  <template v-else>
    <AdminModuleNavigation v-if="admin && access.data.value" :permissions="access.data.value.permissions" :current="`/admin/${kind}`" />
    <p v-if="kind === 'users'" class="catalog-reading-note">这里是交易库业务客户，不是网站登录账号。现有源表仅登记客户编号；不提供姓名、电话、地址或冻结状态。</p>
    <details v-else-if="kind === 'express' || kind === 'logistics' || kind === 'orders'" class="catalog-reading-note"><summary>数据口径说明</summary><p>物流属于订单关联，不能证明某件商品被分配到特定包裹；类别为空不代表运输异常。未登记实时快递轨迹。时间保留源库含义，不推断时区。</p></details>
    <form v-if="kind !== 'logistics'" class="workbench-record-filter" @submit.prevent="filter"><label>完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号<input v-model="draft" maxlength="64" autocomplete="off" placeholder="留空读取全部授权范围" /></label><button class="button secondary" type="submit">查询</button></form>
    <p v-if="notice" role="alert">{{ notice }}</p>
    <a v-if="kind === 'logistics'" href="#/orders">返回本人订单列表</a>
    <section v-if="page.loading.value" class="catalog-read-state" role="status">正在读取记录…</section>
    <section v-else-if="page.error.value" class="catalog-read-state" role="alert"><h2>记录暂不可读</h2><p>{{ page.error.value.message }}</p><button class="button secondary" type="button" @click="page.refresh">重读本页</button><button class="button secondary" type="button" @click="restart">返回第一页</button></section>
    <template v-else-if="page.data.value">
      <section v-if="kind === 'orders' && orderGroups.length" class="v2-volume-grid records-volume" aria-label="当前页订单概览">
        <div class="v2-volume-card"><span>本页订单数</span><strong>{{ orderVolume.totalOrders }}</strong></div>
        <div class="v2-volume-card"><span>订单行明细</span><strong>{{ orderVolume.totalLines }}</strong></div>
        <div class="v2-volume-card"><span>已关联物流</span><strong>{{ orderVolume.withLogistics }}</strong></div>
        <div class="v2-volume-card"><span>已签收记录</span><strong>{{ orderVolume.signed }}</strong></div>
      </section>
      <div v-if="kind === 'orders' && page.data.value.items.length" class="order-card-list">
        <article v-for="group in orderGroups" :key="group.id" class="order-card">
          <header><code>{{ group.id }}</code><button type="button" class="button secondary" @click="copyOrder(group.id)">复制订单编号</button><span>{{ group.items[0]?.values[5] ?? '时间未登记' }}</span><span class="badge">{{ group.items[0]?.values[4] ?? '状态未登记' }}</span></header>
          <ol class="order-progress" aria-label="订单履约信息节点">
            <li v-for="stage in fulfillmentStages(group)" :key="stage.label" :class="stage.state"><span class="order-progress-dot" aria-hidden="true"></span><span><strong>{{ stage.label }}</strong><small>{{ stage.detail }}</small></span></li>
          </ol>
          <div v-for="item in group.items" :key="item.reference" class="order-line"><strong>{{ item.values[2] ?? '商品名称未登记' }}</strong><span>订单行 {{ item.values[1] ?? '未登记' }}</span><b>数量 {{ item.values[3] ?? '未登记' }}</b></div>
          <footer><p>{{ group.items[0]?.values[6] ?? '物流汇总未登记' }}</p><div class="order-card-actions"><button type="button" class="button secondary" @click="toggleLogistics(group.id)">展开物流明细</button><a :href="`#/orders?order=${encodeURIComponent(group.id)}`">查看独立物流页</a><button type="button" class="button primary" @click="prepareOrderLookup(group.id)">带入工作台查询</button></div></footer>
          <section v-if="expanded === group.id" class="logistics-inline"><p v-if="logistics[group.id]?.loading" role="status">正在读取物流…</p><p v-else-if="logistics[group.id]?.error" role="alert">{{ logistics[group.id]?.error }}</p><article v-for="entry in logistics[group.id]?.items ?? []" :key="entry.reference"><p>物流编号 {{ entry.values[1] ?? '未登记' }}</p><p>类别 {{ entry.values[4] ?? '未登记' }}</p><p>创建 {{ entry.values[2] ?? '未登记' }}</p><p>签收 {{ entry.values[3] ?? '未登记' }}</p><small>未登记实时快递轨迹。</small></article><p v-if="logistics[group.id] && !logistics[group.id].loading && !logistics[group.id].items.length">当前订单没有关联物流记录。</p></section>
        </article>
      </div>
      <div v-else-if="page.data.value.items.length" class="panel table-scroll" tabindex="0" role="region" :aria-label="`${title}，可横向滚动`"><table><thead><tr><th v-for="column in columns" :key="column" scope="col">{{ column }}</th><th v-if="kind === 'products'" scope="col">详情</th></tr></thead><tbody><tr v-for="item in page.data.value.items" :key="item.reference"><td v-for="(cell, index) in item.values" :key="index">{{ cell ?? '未登记' }}</td><td v-if="kind === 'products'"><a :href="`#/catalog/sku/${encodeURIComponent(item.reference)}`">查看商品资料</a></td></tr></tbody></table></div>
      <section v-else class="catalog-read-state"><h2>当前范围暂无记录</h2><p>{{ kind === 'orders' ? '可能尚未授权业务客户或没有匹配订单；不会自动读取默认演示客户。' : '可以调整完整编号条件或返回第一页。' }}</p></section>
    </template>
    <div class="gallery-controls"><button type="button" :disabled="!trail.length || page.loading.value" @click="previous">上一页</button><button type="button" :disabled="!page.data.value?.next_cursor || page.loading.value" @click="next">下一页</button><button type="button" :disabled="page.loading.value" @click="restart">重读第一页</button></div>
  </template>
</template>
