<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { orderHref } from '../services/order-targets'
import { PlatformApiError } from '../services/api'
import { listPersonalOrders, readOrder, type RealOrder } from '../services/order-reading'
import { onAccessInvalidated } from '../services/access-context'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readWorkbenchPage, type ReadKind } from '../services/admin'
import { readCatalogAccess } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import MetricRibbon from '../components/ui/MetricRibbon.vue'
import MotionDrawer from '../components/ui/MotionDrawer.vue'
import OrderFulfillmentTimeline from '../components/records/OrderFulfillmentTimeline.vue'
import SandboxOrdersPanel from '../components/commerce/SandboxOrdersPanel.vue'
import AdminFulfillmentPanel from '../components/commerce/AdminFulfillmentPanel.vue'
import Icon from '../components/Icon.vue'
import { prepareOrderLookup } from '../platform'
import {
  downloadRecordsCsv,
  readRecordsDensity,
  saveRecordsDensity,
  type TableDensity,
} from '../services/records-export'

const props = defineProps<{ kind: ReadKind; orderId?: string }>()
const admin = computed(() => !['orders', 'logistics'].includes(props.kind))
const permission = computed(() => ({ express: 'express.read', users: 'customers.read', products: 'catalog.read', orders: '', logistics: '' })[props.kind])
const access = useCatalogRead(readAdminAccess, () => admin.value ? 'records-access' : null, { cache: 'no-store' })
const catalogAccess = useCatalogRead(readCatalogAccess, () => admin.value ? 'records-catalog-access' : null, { cache: 'no-store' })
const allowed = computed(() => !admin.value || !!access.data.value?.permissions.includes(permission.value))
const draft = ref(props.orderId ?? '')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const tableDensity = ref<TableDensity>(readRecordsDensity())
watch(tableDensity, value => saveRecordsDensity(value))
type PageQuickFilter = 'all' | 'with_logistics' | 'signed' | 'unsigned'
const pageFilter = ref<PageQuickFilter>('all')
const notice = ref('')
const copiedOrderId = ref('')
const copiedCellKey = ref('')
const ledger = ref<HTMLElement>()
const demonstration = ref<HTMLElement>()
function goToSection(section?: HTMLElement) {
  section?.focus({ preventScroll: true })
  section?.scrollIntoView({ block: 'start', inline: 'nearest' })
}
const openingOrderId = ref('')
const drawerOrder = ref<OrderGroup | null>(null)
const drawerRecord = ref<ReadItem | null>(null)
let copyTimer: number | undefined
let cellCopyTimer: number | undefined

onBeforeUnmount(() => {
  if (copyTimer !== undefined) window.clearTimeout(copyTimer)
  if (cellCopyTimer !== undefined) window.clearTimeout(cellCopyTimer)
})

const page = useCatalogRead(async signal => {
  if (props.kind !== 'orders') {
    const value = await readWorkbenchPage(props.kind, cursor.value, exact.value, signal)
    return { ...value, orders: [] as OrderGroup[], total: undefined }
  }
  const query = new URLSearchParams({ limit: '30' })
  if (cursor.value) query.set('cursor', cursor.value)
  if (exact.value) query.set('exact', exact.value)
  const value = await listPersonalOrders(query, signal)
  const orders = value.items.map(renderOrder)
  return { orders, items: orders.flatMap(order => order.lines), total: value.total, next_cursor: value.next_cursor }
}, () => allowed.value ? JSON.stringify([props.kind, exact.value, cursor.value]) : null,
{ cache: 'no-store' })
const title = computed(() => ({
  express: '快递关联台账',
  users: '业务客户',
  products: '商品主数据',
  orders: '本人订单与物流',
  logistics: '本人订单关联物流',
})[props.kind])
const eyebrow = computed(() => ({
  express: '管理后台 · 快递台账',
  users: '管理后台 · 业务客户台账',
  products: '管理后台 · 商品主数据',
  orders: '本人订单',
  logistics: '本人订单 · 关联物流明细',
})[props.kind])

type ReadItem = { reference: string; values: (string | null)[] }
type OrderGroup = RealOrder & { id: string; summary: string; lines: ReadItem[] }
type FulfillmentStage = { label: string; state: 'complete' | 'pending' | 'next'; detail: string }

function renderOrder(order: RealOrder): OrderGroup {
  const summary = `订单关联物流 ${order.logistics_count} 条 / 已签收 ${order.signed_count} 条`
  const lines = order.items.map(line => ({
    reference: line.order_detail_id,
    values: [order.order_id, line.order_detail_id, line.sku_name, String(line.sku_count),
      order.order_status, order.create_time, summary],
  }))
  return { ...order, id: order.order_id, summary, lines }
}

const orderGroups = computed(() => page.data.value?.orders ?? [])
const orderVolume = computed(() => ({
  totalOrders: orderGroups.value.length,
  totalLines: page.data.value?.items.length ?? 0,
  withLogistics: orderGroups.value.filter(order => order.logistics_count > 0).length,
  signed: orderGroups.value.filter(order => order.signed_count > 0).length,
}))

const currentPageNumber = computed(() => trail.value.length + 1)

const quickFilterOptions = computed<{ value: PageQuickFilter; label: string; count: number }[]>(() => {
  if (props.kind === 'orders') {
    const all = orderGroups.value.length
    const withLogistics = orderGroups.value.filter(group => group.logistics_count > 0).length
    const signed = orderGroups.value.filter(group => group.signed_count > 0).length
    return [
      { value: 'all', label: '全部', count: all },
      { value: 'with_logistics', label: '已关联物流', count: withLogistics },
      { value: 'signed', label: '有签收记录', count: signed },
      { value: 'unsigned', label: '无签收记录', count: Math.max(0, all - signed) },
    ]
  }
  if (props.kind === 'express' || props.kind === 'logistics') {
    const rows = page.data.value?.items ?? []
    const signed = rows.filter(item => !!item.values[3]).length
    return [
      { value: 'all', label: '全部', count: rows.length },
      { value: 'signed', label: '已签收', count: signed },
      { value: 'unsigned', label: '未登记签收', count: Math.max(0, rows.length - signed) },
    ]
  }
  return []
})

const filteredOrderGroups = computed<OrderGroup[]>(() => {
  if (pageFilter.value === 'with_logistics') {
    return orderGroups.value.filter(group => group.logistics_count > 0)
  }
  if (pageFilter.value === 'signed') {
    return orderGroups.value.filter(group => group.signed_count > 0)
  }
  if (pageFilter.value === 'unsigned') {
    return orderGroups.value.filter(group => group.signed_count === 0)
  }
  return orderGroups.value
})

const filteredItems = computed<ReadItem[]>(() => {
  const rows = page.data.value?.items ?? []
  if (props.kind === 'express' || props.kind === 'logistics') {
    if (pageFilter.value === 'signed') return rows.filter(item => !!item.values[3])
    if (pageFilter.value === 'unsigned') return rows.filter(item => !item.values[3])
  }
  return rows
})

watch([() => props.kind, cursor, exact], () => {
  pageFilter.value = 'all'
  drawerOrder.value = null
  drawerRecord.value = null
})

const recordCountHint = computed(() => {
  if (page.loading.value) return '正在读取记录…'
  if (!page.data.value) return ''
  if (props.kind === 'orders') {
    return pageFilter.value === 'all'
      ? `本页 ${orderGroups.value.length} 笔订单`
      : `本页筛选 ${filteredOrderGroups.value.length} / ${orderGroups.value.length} 笔订单`
  }
  const total = page.data.value.items.length
  return pageFilter.value === 'all'
    ? `本页 ${total} 条记录`
    : `本页筛选 ${filteredItems.value.length} / ${total} 条记录`
})

function fulfillmentStages(group: OrderGroup): FulfillmentStage[] {
  const logisticsCount = group.logistics_count
  const signedCount = group.signed_count
  return [
    { label: '订单登记', state: group.order_status ? 'complete' : 'pending', detail: group.order_status },
    { label: '物流关联', state: logisticsCount > 0 ? 'complete' : 'pending', detail: logisticsCount > 0 ? `${logisticsCount} 条` : '未登记' },
    { label: '签收登记', state: signedCount > 0 ? 'complete' : 'pending', detail: signedCount > 0 ? `${signedCount} 条` : '未登记' },
  ]
}

const expanded = ref('')
const logistics = ref<Record<string, { loading: boolean; error: string; items: { reference: string; values: (string | null)[] }[] }>>({})

async function copyOrder(id: string) {
  try {
    await navigator.clipboard.writeText(id)
    copiedOrderId.value = id
    notice.value = `订单编号 ${id} 已复制。`
    if (copyTimer !== undefined) window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedOrderId.value = '' }, 1800)
  } catch {
    notice.value = '复制未完成，请手动选择订单编号。'
  }
}

async function copyCellValue(key: string, value: string, label: string) {
  try {
    await navigator.clipboard.writeText(value)
    copiedCellKey.value = key
    notice.value = `${label} ${value} 已复制。`
    if (cellCopyTimer !== undefined) window.clearTimeout(cellCopyTimer)
    cellCopyTimer = window.setTimeout(() => {
      if (copiedCellKey.value === key) copiedCellKey.value = ''
    }, 1800)
  } catch {
    notice.value = `复制未完成，请手动选择${label}。`
  }
}

function isCopyableColumn(index: number): boolean {
  if (props.kind === 'express' || props.kind === 'logistics') return index === 0 || index === 1
  return index === 0
}

const exportRows = computed(() => props.kind === 'orders'
  ? filteredOrderGroups.value.flatMap(group => group.lines)
  : filteredItems.value)

function exportCurrentCsv() {
  const cols = columns.value
  const rows = exportRows.value
  if (!rows.length) {
    notice.value = '当前视图没有可导出的记录。'
    return
  }
  downloadRecordsCsv(
    `zhanggui-${props.kind}-page-${currentPageNumber.value}.csv`,
    rows,
    cols.map((label, idx) => ({
      label,
      value: row => row.values[idx] ?? '',
    })),
  )
  notice.value = `已请求下载第 ${currentPageNumber.value} 页筛选结果，共 ${rows.length} 行。`
}

let details = new AbortController()
let retryingScope = false
function clearOrderState() {
  details.abort()
  details = new AbortController()
  expanded.value = ''
  openingOrderId.value = ''
  logistics.value = {}
  drawerOrder.value = drawerRecord.value = null
}
function recoverScope(error: unknown) {
  if (!(error instanceof PlatformApiError)) return false
  if (['CUSTOMER_SCOPE_CHANGED', 'READ_CURSOR_INVALID', 'INVALID_CURSOR'].includes(error.code)) {
    clearOrderState()
    const hadCursor = !!cursor.value
    cursor.value = null
    trail.value = []
    if (!retryingScope) {
      retryingScope = true
      notice.value = '授权或分页条件已变化，正在重读首页。'
      if (!hadCursor) void page.refresh()
    }
    return true
  }
  if ([401, 403, 404].includes(error.status)) {
    clearOrderState()
    trail.value = []
    cursor.value = null
    page.data.value = null
    page.error.value = error
    return true
  }
  return false
}
watch(page.error, error => { if (error) recoverScope(error) })
watch(page.data, value => {
  clearOrderState()
  if (value) retryingScope = false
}, { flush: 'sync' })
const release = onAccessInvalidated(() => {
  clearOrderState()
  cursor.value = null
  trail.value = []
  notice.value = draft.value = exact.value = ''
})
onBeforeUnmount(() => { details.abort(); release() })

async function loadLogistics(id: string) {
  if (logistics.value[id]?.loading) return
  const current = details
  logistics.value[id] = { loading: true, error: '', items: [] }
  try {
    const value = await readWorkbenchPage('logistics', null, id, AbortSignal.any([current.signal, AbortSignal.timeout(15_000)]))
    if (!current.signal.aborted) logistics.value[id] = { loading: false, error: '', items: value.items }
  } catch (failure) {
    if (current.signal.aborted || recoverScope(failure)) return
    logistics.value[id] = { loading: false, error: '物流暂不可读。', items: [] }
  }
}

let opening = 0
async function openOrderDrawer(group: OrderGroup) {
  if (openingOrderId.value === group.id) return
  drawerRecord.value = null
  openingOrderId.value = group.id
  const attempt = ++opening
  const current = details
  try {
    const order = await readOrder({ source: 'real', order_id: group.id }, current.signal)
    if (current.signal.aborted || attempt !== opening) return
    if (order.source !== 'real' || order.order_id !== group.id) {
      notice.value = '未能核对当前订单，请重新读取。'
      return
    }
    drawerOrder.value = renderOrder(order)
    void loadLogistics(group.id)
  } catch (failure) {
    if (current.signal.aborted || attempt !== opening || recoverScope(failure)) return
    notice.value = '真实订单详情暂不可用，请重新读取。'
  } finally {
    if (attempt === opening) openingOrderId.value = ''
  }
}

function openRecordDrawer(item: ReadItem) {
  drawerOrder.value = null
  drawerRecord.value = item
}

function closeDetailDrawer() {
  drawerOrder.value = null
  drawerRecord.value = null
}

function viewOrderLogistics(id: string) {
  closeDetailDrawer()
  window.location.hash = `/orders?source=real&view=logistics&order=${encodeURIComponent(id)}`
}

function toggleLogistics(id: string) {
  expanded.value = expanded.value === id ? '' : id
  if (expanded.value) void loadLogistics(id)
}

const columns = computed(() => ({
  express: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'],
  users: ['脱敏客户引用', '资料范围'],
  products: ['商品编号', '商品名称', '品牌', '型号', '目录版本'],
  orders: ['订单编号', '订单行编号', '商品名称', '数量', '订单状态', '创建时间（源库）', '订单物流汇总'],
  logistics: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'],
})[props.kind])

function isMonoColumn(index: number): boolean {
  if (index === 0) return true
  if (props.kind === 'express' || props.kind === 'logistics') return index === 1 || index === 2 || index === 3
  return false
}

function filter() {
  const input = draft.value.trim()
  if (input && !/^[A-Za-z0-9_-]{1,64}$/.test(input)) {
    notice.value = '请输入最多64位的完整编号，仅包含字母、数字、下划线或短横线。'
    return
  }
  notice.value = ''
  cursor.value = null
  trail.value = []
  if (exact.value === input) void page.refresh()
  else exact.value = input
}

function resetFilter() {
  draft.value = ''
  notice.value = ''
  cursor.value = null
  trail.value = []
  if (exact.value === '') void page.refresh()
  else exact.value = ''
}

function next() {
  if (page.data.value?.next_cursor) {
    trail.value.push(cursor.value)
    cursor.value = page.data.value.next_cursor
  }
}

function previous() {
  if (trail.value.length) cursor.value = trail.value.pop() ?? null
}

function restart() {
  cursor.value = null
  trail.value = []
  void page.refresh()
}
</script>

<template>
  <div :class="['records-page', `kind-${kind}`]">
    <AdminModuleNavigation
      v-if="admin && access.data.value"
      :permissions="access.data.value.permissions"
      :can-manage-catalog="catalogAccess.data.value?.can_manage"
      :current="`/admin/${kind}`"
    />

    <header class="view-header">
      <div>
        <span class="eyebrow">
          <Icon :name="kind === 'orders' || kind === 'logistics' ? 'headset' : 'list-checks'" :size="13" />
          <span>{{ eyebrow }}</span>
        </span>
        <h1>{{ title }}</h1>
        <p class="view-subtitle">{{ kind === 'orders' || kind === 'express' ? '真实记录与沙箱演示分别查询、分页。' : '只读记录' }} 翻页期间记录可能变化。</p>
      </div>
      <div class="inline-actions">
        <template v-if="kind === 'orders' || (kind === 'express' && allowed && !access.loading.value && !access.error.value)">
          <button type="button" class="rec-btn" @click="goToSection(ledger)">{{ kind === 'orders' ? '真实订单' : '快递台账' }}</button>
          <button type="button" class="rec-btn" @click="goToSection(demonstration)">{{ kind === 'orders' ? '演示订单与归档' : '沙箱履约' }}</button>
        </template>
        <a v-if="kind === 'logistics'" class="rec-btn" href="#/orders">
          <Icon name="arrow-left" :size="14" />
          <span>返回本人订单列表</span>
        </a>
        <a class="rec-btn" href="#/catalog">
          <Icon name="arrow-left" :size="14" />
          <span>返回商品目录</span>
        </a>
      </div>
    </header>

    <section v-if="admin && access.loading.value" class="rec-panel state-panel" role="status">
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前身份的只读台账权限范围。</p>
    </section>

    <WorkbenchEmptyState
      v-else-if="admin && access.error.value"
      tone="error"
      title="管理权限暂不可读"
      :description="access.error.value.message"
    >
        <button class="rec-btn" type="button" @click="access.refresh">重新读取权限</button>
    </WorkbenchEmptyState>

    <WorkbenchEmptyState
      v-else-if="!allowed"
      tone="warning"
      :title="access.data.value?.enabled ? '当前身份没有此读取权限' : '管理后台尚未开放'"
      description="登录身份不会自动获得管理权限，刷新权限前不会保留上一批记录。"
    >
        <button class="rec-btn" type="button" @click="access.refresh">重新读取权限</button>
    </WorkbenchEmptyState>

    <template v-else>
      <details v-if="kind === 'users'" class="scope-note">
        <summary>
          <Icon name="file-text" :size="14" />
          <span>数据口径说明</span>
        </summary>
        <p>这里是交易库业务客户，不是网站登录账号。现有源表仅登记客户编号；不提供姓名、电话、地址或冻结状态。</p>
      </details>

      <details v-else-if="kind === 'express' || kind === 'logistics' || kind === 'orders'" class="scope-note">
        <summary>
          <Icon name="file-text" :size="14" />
          <span>数据口径说明</span>
        </summary>
        <p>物流记录按订单关联，无法据此判断单件商品所属包裹。平台沙箱与历史业务明细分别读取，编号前缀不能证明订单来源。</p>
      </details>

      <section ref="ledger" class="records-ledger" tabindex="-1" aria-labelledby="ledger-title">
        <header class="ledger-head">
          <h2 id="ledger-title">{{ kind === 'orders' ? '真实订单' : kind === 'logistics' ? '真实订单物流' : title }}</h2>
          <span class="rec-badge neutral">只读</span>
          <span v-if="kind === 'orders' && page.data.value && !page.loading.value && !page.error.value">
            当前查询共 {{ page.data.value.total }} 笔
          </span>
        </header>
      <section class="rec-panel filter-bar">
        <p v-if="kind === 'logistics' && exact" class="mono">订单编号 {{ exact }}</p>
        <form v-if="kind !== 'logistics'" class="filter-form" @submit.prevent="filter">
          <label class="filter-label" :for="`exact-id-${kind}`">
            完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号
          </label>
          <div class="input-box">
            <Icon name="search" :size="14" class="input-icon" />
            <input
              :id="`exact-id-${kind}`"
              v-model="draft"
              type="text"
              :maxlength="kind === 'orders' || kind === 'express' ? 50 : 64"
              autocomplete="off"
              placeholder="输入完整编号精确查询，留空读取全部"
            />
            <button
              v-if="draft"
              type="button"
              class="input-clear"
              aria-label="清空输入"
              @click="draft = ''"
            >
              <Icon name="x" :size="12" />
            </button>
          </div>
          <button class="rec-btn rec-btn-primary" type="submit">查询</button>
          <button class="rec-btn" type="button" @click="resetFilter">重置</button>
        </form>
        <div class="filter-meta">
          <span v-if="exact && kind !== 'logistics'" class="rec-badge info mono">编号：{{ exact }}</span>
          <span v-if="recordCountHint" class="count-pill mono">{{ recordCountHint }}</span>
          <template v-if="page.data.value && !page.loading.value && !page.error.value">
            <span class="muted-small">CSV 仅含本页筛选后的{{ kind === 'orders' ? '真实订单行' : '记录' }}，共 {{ exportRows.length }} 行</span>
            <button type="button" class="rec-btn rec-btn-sm" :disabled="!exportRows.length" @click="exportCurrentCsv">
              导出本页 CSV
            </button>
          </template>
        </div>
        <div v-if="quickFilterOptions.length && page.data.value" class="quick-filter-strip" role="group" aria-label="本页状态快捷筛选">
          <span class="quick-filter-title">本页筛选</span>
          <button
            v-for="option in quickFilterOptions"
            :key="option.value"
            type="button"
            :class="['quick-filter-pill', { 'is-active': pageFilter === option.value }]"
            :aria-pressed="pageFilter === option.value"
            @click="pageFilter = option.value"
          >
            <span>{{ option.label }}</span>
            <em class="mono">{{ option.count }}</em>
          </button>
        </div>
      </section>

      <div v-if="notice" class="rec-notice" role="alert">
        <span>{{ notice }}</span>
        <button type="button" class="rec-btn rec-btn-sm" @click="notice = ''">关闭</button>
      </div>

      <section v-if="page.loading.value" class="rec-skeleton" role="status" aria-label="正在读取记录">
        <div v-if="kind === 'orders'" class="skeleton-orders">
          <div v-for="n in 2" :key="n" class="rec-panel sk-order-card">
            <div class="sk-order-head">
              <span class="sk-line sk-w36"></span>
              <span class="sk-line sk-w16"></span>
            </div>
            <div class="sk-order-progress">
              <span v-for="s in 3" :key="s" class="sk-line sk-step"></span>
            </div>
            <div class="sk-order-lines">
              <span class="sk-line sk-w70"></span>
              <span class="sk-line sk-w56"></span>
            </div>
          </div>
        </div>
        <div v-else class="rec-panel sk-table-card">
          <table class="records-table is-skeleton" :class="{ 'is-compact': tableDensity === 'compact' }">
            <thead>
              <tr>
                <th v-for="c in 4" :key="c" scope="col"><span class="sk-line sk-head"></span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="n in 5" :key="n">
                <td><span class="sk-line sk-w70"></span></td>
                <td><span class="sk-line sk-w100"></span></td>
                <td><span class="sk-line sk-w70"></span></td>
                <td><span class="sk-line sk-w56"></span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <WorkbenchEmptyState
        v-else-if="page.error.value"
        tone="error"
        :title="page.error.value.code === 'PERSONAL_ORDERS_UNAVAILABLE' ? '真实订单暂不可用' : '记录暂不可读'"
        :description="page.error.value.message"
      >
          <button class="rec-btn" type="button" @click="page.refresh">重读本页</button>
          <button class="rec-btn" type="button" @click="restart">返回第一页</button>
      </WorkbenchEmptyState>

      <template v-else-if="page.data.value">
        <div v-if="kind === 'orders' && orderGroups.length" class="orders-view">
          <p class="muted-small">本页真实订单概览 · 按筛选前的整页统计</p>
          <MetricRibbon
            aria-label="本页真实订单概览，筛选前"
            :items="[
              { label: '本页订单数', value: orderVolume.totalOrders, sub: `第 ${currentPageNumber} 页汇总` },
              { label: '订单行明细', value: orderVolume.totalLines, sub: '包含商品条目' },
              { label: '已关联物流', value: orderVolume.withLogistics, sub: '可展开核对单号', tone: 'info' },
              { label: '有签收的订单', value: orderVolume.signed, sub: '以源库签收时间为准', tone: 'success' },
            ]"
          />

          <div class="order-card-list">
            <article
              v-for="group in filteredOrderGroups"
              :key="group.id"
              class="order-card"
            >
              <header class="order-card-head">
                <div class="order-head-left">
                  <span class="rec-badge neutral">真实</span>
                  <a class="order-id-code" :href="'#' + orderHref({ source: 'real', order_id: group.id })">{{ group.id }}</a>
                  <button type="button" :class="['rec-btn', 'rec-btn-sm', { 'is-copied': copiedOrderId === group.id }]" @click="copyOrder(group.id)">
                    <Icon :name="copiedOrderId === group.id ? 'check' : 'file-text'" :size="12" />
                    <span>{{ copiedOrderId === group.id ? '已复制编号' : '复制订单编号' }}</span>
                  </button>
                  <span class="order-time muted-small mono">创建时间（源库） {{ group.create_time ?? '时间未登记' }}</span>
                </div>
                <span class="rec-badge info">
                  <span class="badge-dot" aria-hidden="true"></span>
                  <span>{{ group.order_status ?? '状态未登记' }}</span>
                </span>
              </header>

              <ol class="order-progress" aria-label="订单履约信息节点">
                <li v-for="stage in fulfillmentStages(group)" :key="stage.label" :class="stage.state">
                  <span class="progress-node" aria-hidden="true">
                    <Icon v-if="stage.state === 'complete'" name="check" :size="11" />
                    <span v-else class="progress-dot"></span>
                  </span>
                  <span class="progress-copy">
                    <strong>{{ stage.label }}</strong>
                    <small>{{ stage.detail }}</small>
                  </span>
                </li>
              </ol>

              <p v-if="!group.lines.length">暂无可核实的订单明细。</p>
              <div class="order-lines">
                <div v-for="item in group.lines" :key="item.reference" class="order-line">
                  <strong class="order-line-name">{{ item.values[2] ?? '商品名称未登记' }}</strong>
                  <div class="order-line-meta">
                    <span class="line-chip mono">行号 {{ item.values[1] ?? '未登记' }}</span>
                    <span class="qty-chip">数量 <strong>{{ item.values[3] ?? '未登记' }}</strong></span>
                  </div>
                </div>
              </div>

              <footer class="order-card-foot">
                <p class="logistics-summary-text">{{ group.summary ?? '物流汇总未登记' }}</p>
                <div class="inline-actions">
                  <button type="button" class="rec-btn rec-btn-sm" :aria-busy="openingOrderId === group.id" :aria-label="'查看真实订单 ' + group.id + ' 的履约详情'" @click="openOrderDrawer(group)">
                    {{ openingOrderId === group.id ? '读取详情中…' : '订单与履约详情' }}
                  </button>
                  <button type="button" class="rec-btn rec-btn-sm" :aria-expanded="expanded === group.id" @click="toggleLogistics(group.id)">
                    {{ expanded === group.id ? '收起物流明细' : '展开物流明细' }}
                  </button>
                  <a class="rec-btn rec-btn-sm" :href="`#/orders?source=real&view=logistics&order=${encodeURIComponent(group.id)}`">查看独立物流页</a>
                  <button type="button" class="rec-btn rec-btn-primary rec-btn-sm" @click="prepareOrderLookup(group.id)">
                    <Icon name="headset" :size="13" />
                    <span>带入工作台查询</span>
                  </button>
                </div>
              </footer>

              <section v-if="expanded === group.id" class="logistics-inline">
                <p v-if="logistics[group.id]?.loading" class="muted-small" role="status">正在读取物流…</p>
                <p v-else-if="logistics[group.id]?.error" class="logistics-error" role="alert">
                  {{ logistics[group.id]?.error }}
                  <button type="button" class="rec-btn" @click="loadLogistics(group.id)">重读物流</button>
                </p>
                <template v-else-if="(logistics[group.id]?.items ?? []).length">
                  <div v-for="entry in logistics[group.id]?.items ?? []" :key="entry.reference" class="logistics-entry">
                    <div>
                      <span>物流编号</span>
                      <strong class="mono">{{ entry.values[1] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>物流类别</span>
                      <strong>{{ entry.values[4] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>创建时间（源库）</span>
                      <strong class="mono">{{ entry.values[2] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>签收时间（源库）</span>
                      <strong :class="['mono', entry.values[3] ? 'is-signed' : 'is-empty']">
                        {{ entry.values[3] ?? '未登记' }}
                      </strong>
                    </div>
                  </div>
                  <span class="muted-small">未登记实时快递轨迹；时间保留源库含义。</span>
                </template>
                <p v-else class="muted-small">当前订单没有关联物流记录。</p>
              </section>
            </article>
            <WorkbenchEmptyState
              v-if="!filteredOrderGroups.length"
              icon="list-checks"
              title="本页筛选下暂无匹配订单"
              description="该筛选仅作用于当前已加载页，可切换回「全部」查看本页完整订单。"
            >
              <button type="button" class="rec-btn rec-btn-sm" @click="pageFilter = 'all'">查看本页全部</button>
            </WorkbenchEmptyState>
          </div>
        </div>

        <section
          v-else-if="page.data.value.items.length"
          class="rec-panel table-card"
        >
          <div class="table-card-head">
            <h3>本页明细</h3>
            <div class="table-head-controls">
              <div class="density-switch" role="group" aria-label="表格行密度">
                <button type="button" :class="{ active: tableDensity === 'standard' }" :aria-pressed="tableDensity === 'standard'" @click="tableDensity = 'standard'">标准</button>
                <button type="button" :class="{ active: tableDensity === 'compact' }" :aria-pressed="tableDensity === 'compact'" @click="tableDensity = 'compact'">紧凑</button>
              </div>
              <span class="count-pill mono">第 {{ currentPageNumber }} 页 · {{ filteredItems.length }} 条</span>
            </div>
          </div>
          <div
            class="table-scroll"
            tabindex="0"
            role="region"
            :aria-label="`${title}，可横向滚动`"
          >
            <table class="records-table" :class="{ 'is-compact': tableDensity === 'compact' }">
              <thead>
                <tr>
                  <th v-for="column in columns" :key="column" scope="col" :class="{ numeric: column === '数量' }">{{ column }}</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="item in filteredItems"
                  :key="item.reference"
                  class="record-row-clickable"
                  @click="openRecordDrawer(item)"
                >
                  <td v-for="(cell, index) in item.values" :data-label="columns[index]" :key="index" :class="{ mono: isMonoColumn(index), numeric: columns[index] === '数量' }">
                    <span v-if="cell === null || cell === ''" class="empty-val">未登记</span>
                    <span
                      v-else-if="(kind === 'express' || kind === 'logistics') && index === 3"
                      class="rec-badge success mono"
                    >
                      {{ cell }}
                    </span>
                    <span v-else-if="isCopyableColumn(index)" class="copy-cell-wrap">
                      <span class="cell-ellipsis" :title="cell.length > 20 ? cell : undefined">{{ cell }}</span>
                      <button
                        type="button"
                        :class="['cell-copy-btn', { 'is-copied': copiedCellKey === `${item.reference}:${index}` }]"
                        :aria-label="`复制${columns[index]}`"
                        @click.stop="copyCellValue(`${item.reference}:${index}`, cell, columns[index] ?? '编号')"
                      >
                        {{ copiedCellKey === `${item.reference}:${index}` ? '✓' : '复制' }}
                      </button>
                    </span>
                    <span v-else class="cell-ellipsis" :title="cell.length > 20 ? cell : undefined">{{ cell }}</span>
                  </td>
                  <td class="product-actions-cell" @click.stop>
                    <button type="button" class="action-pill" @click="openRecordDrawer(item)">详情</button>
                    <template v-if="kind === 'products'">
                      <a class="action-pill" :href="`#/catalog/sku/${encodeURIComponent(item.reference)}`">
                        前台 ↗
                      </a>
                      <a v-if="catalogAccess.data.value?.can_manage" class="action-pill is-edit" :href="`#/catalog/manage?sku_id=${encodeURIComponent(item.reference)}`">
                        维护
                      </a>
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="!filteredItems.length" class="table-filter-empty">
            <WorkbenchEmptyState
              icon="list-checks"
              title="本页筛选下暂无匹配记录"
              description="该筛选仅作用于当前已加载页，可点击下方按钮恢复查看本页全部记录。"
            >
              <button type="button" class="rec-btn rec-btn-sm" @click="pageFilter = 'all'">查看本页全部</button>
            </WorkbenchEmptyState>
          </div>
        </section>

        <WorkbenchEmptyState
          v-else
          icon="list-checks"
          title="当前范围暂无记录"
          :description="kind === 'orders' ? '可能尚未授权业务客户或没有匹配订单；不会自动读取默认演示客户。' : '可以调整完整编号条件或返回第一页。'"
        />
      </template>

      <footer class="rec-panel pagination-bar">
        <div class="inline-actions">
          <button type="button" class="rec-btn rec-btn-sm" :disabled="!trail.length || page.loading.value" @click="previous">
            上一页
          </button>
          <span class="page-indicator mono">第 {{ currentPageNumber }} 页</span>
          <button
            type="button"
            class="rec-btn rec-btn-sm"
            :disabled="!page.data.value?.next_cursor || page.loading.value"
            @click="next"
          >
            下一页
          </button>
        </div>
        <button type="button" class="rec-btn rec-btn-sm" :disabled="page.loading.value" @click="restart">
          重读第一页
        </button>
      </footer>
      </section>

      <div v-if="kind === 'orders' || kind === 'express'" ref="demonstration" class="records-demo" tabindex="-1">
        <SandboxOrdersPanel v-if="kind === 'orders'" :initial-exact="orderId" />
        <AdminFulfillmentPanel v-else />
      </div>

      <MotionDrawer
        :open="!!drawerOrder || !!drawerRecord"
        labelled-by="record-detail-drawer-title"
        side="right"
        @close="closeDetailDrawer"
      >
        <section class="record-drawer-body">
          <header class="record-drawer-head">
            <div>
              <span class="drawer-eyebrow">{{ drawerOrder ? '真实订单 · 只读' : eyebrow }}</span>
              <h2 id="record-detail-drawer-title" class="mono">
                {{ drawerOrder ? drawerOrder.id : drawerRecord?.values[0] || drawerRecord?.reference || '记录详情' }}
              </h2>
            </div>
            <button type="button" class="rec-btn rec-btn-sm" aria-label="关闭详情抽屉" @click="closeDetailDrawer">
              <Icon name="x" :size="14" />
            </button>
          </header>

          <div v-if="drawerOrder" class="record-drawer-content">
            <p class="muted-small">创建时间（源库） {{ drawerOrder.create_time ?? '未登记' }}</p>
            <OrderFulfillmentTimeline
              :order-id="drawerOrder.id"
              :stages="fulfillmentStages(drawerOrder)"
              :line-count="drawerOrder.lines.length"
              :summary-text="drawerOrder.summary ?? undefined"
              @view-logistics="viewOrderLogistics"
              @ask-support="id => { closeDetailDrawer(); prepareOrderLookup(id) }"
            />
            <div class="drawer-section">
              <h3>订单行明细（{{ drawerOrder.lines.length }}）</h3>
              <div v-for="line in drawerOrder.lines" :key="line.reference" class="drawer-line-card">
                <strong>{{ line.values[2] ?? '商品名称未登记' }}</strong>
                <div class="drawer-line-meta mono">
                  <span>行号 {{ line.values[1] ?? '未登记' }}</span>
                  <span>数量 {{ line.values[3] ?? '未登记' }}</span>
                  <span>{{ line.values[4] ?? '状态未登记' }}</span>
                </div>
              </div>
            </div>
            <div class="drawer-section">
              <h3>关联物流记录</h3>
              <p v-if="logistics[drawerOrder.id]?.loading" class="muted-small" role="status">正在读取物流…</p>
              <p v-else-if="logistics[drawerOrder.id]?.error" class="logistics-error" role="alert">
                {{ logistics[drawerOrder.id]?.error }}
                <button type="button" class="rec-btn" @click="loadLogistics(drawerOrder.id)">重读物流</button>
              </p>
              <template v-else-if="(logistics[drawerOrder.id]?.items ?? []).length">
                <div v-for="entry in logistics[drawerOrder.id]?.items ?? []" :key="entry.reference" class="drawer-kv-card">
                  <div><span>物流编号</span><strong class="mono">{{ entry.values[1] ?? '未登记' }}</strong></div>
                  <div><span>物流类别</span><strong>{{ entry.values[4] ?? '未登记' }}</strong></div>
                  <div><span>创建时间（源库）</span><strong class="mono">{{ entry.values[2] ?? '未登记' }}</strong></div>
                  <div><span>签收时间（源库）</span><strong class="mono">{{ entry.values[3] ?? '未登记' }}</strong></div>
                </div>
              </template>
              <p v-else class="muted-small">当前订单没有关联物流记录。</p>
            </div>
          </div>

          <div v-else-if="drawerRecord" class="record-drawer-content">
            <dl class="drawer-kv-list">
              <div v-for="(column, index) in columns" :key="column" class="drawer-kv-row">
                <dt>{{ column }}</dt>
                <dd :class="{ mono: isMonoColumn(index) }">
                  <template v-if="drawerRecord.values[index] !== null && drawerRecord.values[index] !== ''">
                    <span>{{ drawerRecord.values[index] }}</span>
                    <button
                      v-if="isCopyableColumn(index)"
                      type="button"
                      class="cell-copy-btn"
                      @click="copyCellValue(`drawer:${index}`, drawerRecord.values[index]!, column)"
                    >
                      {{ copiedCellKey === `drawer:${index}` ? '已复制 ✓' : '复制' }}
                    </button>
                  </template>
                  <span v-else class="empty-val">未登记</span>
                </dd>
              </div>
            </dl>
            <div v-if="kind === 'products'" class="inline-actions">
              <a class="rec-btn rec-btn-primary rec-btn-sm" :href="`#/catalog/sku/${encodeURIComponent(drawerRecord.reference)}`" @click="closeDetailDrawer">
                打开前台详情 ↗
              </a>
              <a v-if="catalogAccess.data.value?.can_manage" class="rec-btn rec-btn-sm" :href="`#/catalog/manage?sku_id=${encodeURIComponent(drawerRecord.reference)}`" @click="closeDetailDrawer">
                前往商品维护
              </a>
            </div>
          </div>
        </section>
      </MotionDrawer>
    </template>
  </div>
</template>

<style scoped>
[hidden] {
  display: none !important;
}

.quick-filter-strip {
  flex-basis: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--color-border);
}
.quick-filter-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text-muted);
  margin-right: 2px;
}
.quick-filter-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro), color var(--duration-micro) var(--ease-micro);
}
.quick-filter-pill em {
  font-style: normal;
  font-size: 13px;
  opacity: 0.78;
}
.quick-filter-pill:hover {
  border-color: var(--color-primary-border);
  color: var(--color-text);
}
.quick-filter-pill.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.record-row-clickable {
  cursor: pointer;
}
.copy-cell-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
}
.cell-copy-btn {
  height: 22px;
  padding: 0 6px;
  border-radius: 5px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  font-family: var(--font-sans);
  cursor: pointer;
  opacity: 1;
  transition: opacity var(--duration-micro) var(--ease-micro), border-color var(--duration-micro) var(--ease-micro), color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro);
}
.record-row-clickable:hover .cell-copy-btn,
.cell-copy-btn:focus-visible,
.cell-copy-btn.is-copied {
  opacity: 1;
}
.cell-copy-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.cell-copy-btn.is-copied {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
.table-filter-empty {
  padding: 16px;
}
.record-drawer-body {
  width: 100%;
  overflow-wrap: anywhere;
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--color-surface);
  color: var(--color-text);
}
.record-drawer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.drawer-eyebrow {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text-muted);
  margin-bottom: 3px;
}
.record-drawer-head h2 {
  margin: 0;
  font-size: 16px;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.record-drawer-content {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px 24px;
  min-height: 0;
  grid-template-columns: minmax(0, 1fr);
  display: grid;
  align-content: start;
  gap: 16px;
}
.drawer-section {
  display: grid;
  gap: 8px;
}
.drawer-section h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-secondary);
}
.drawer-line-card,
.drawer-kv-card {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  display: grid;
  gap: 6px;
  font-size: 14px;
}
.drawer-line-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
  color: var(--color-secondary);
}
.drawer-kv-card > div {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}
.drawer-kv-card span {
  color: var(--color-text-muted);
}
.drawer-kv-list {
  margin: 0;
  display: grid;
  gap: 8px;
}
.drawer-kv-row {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  display: grid;
  gap: 4px;
}
.drawer-kv-row dt {
  font-size: 13px;
  color: var(--color-text-muted);
}
.drawer-kv-row dd {
  margin: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  color: var(--color-text);
  overflow-wrap: anywhere;
}

.records-page {
  container: records / inline-size;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  --rec-canvas: var(--color-canvas);
  --rec-surface: var(--color-surface);
  --rec-subtle: var(--color-surface-subtle);
  --rec-hover: var(--color-row-hover);
  --rec-brand: var(--color-primary);
  --rec-brand-hover: var(--color-primary-hover);
  --rec-brand-soft: var(--color-selected);
  --rec-brand-border: var(--color-primary-border);
  --rec-text: var(--color-text);
  --rec-text-secondary: var(--color-secondary);
  --rec-text-muted: var(--color-text-muted);
  --rec-border: var(--color-border);
  --rec-border-strong: var(--color-border-strong);
  --rec-success-bg: var(--color-success-bg);
  --rec-success-text: var(--color-success);
  --rec-success-border: var(--color-success-border);
  --rec-danger-bg: var(--color-danger-bg);
  --rec-danger-text: var(--color-danger);
  --rec-danger-border: var(--color-danger-border);
  --rec-radius-lg: 12px;
  --rec-radius-md: 8px;
  --rec-radius-sm: 6px;
  --rec-mono: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);

  max-width: 1220px;
  margin: 0 auto;
  padding: 20px 24px 48px;
  display: grid;
  gap: 16px;
  color: var(--rec-text);
  font-size: 14px;
  line-height: 1.5;
}

.records-ledger, .records-demo {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 16px;
  scroll-margin-top: 12px;
}
.ledger-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.ledger-head h2 { margin: 0; font-size: 18px; }
.records-demo {
  padding: 16px;
  border: 1px solid var(--rec-border);
  background: var(--rec-subtle);
  border-radius: 12px;
}
.product-actions-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.action-pill.is-edit {
  border-color: var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
}
.action-pill.is-edit:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-selected);
}
.rec-panel {
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-lg);
}

/* Header */
.view-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--rec-brand);
}

.view-header h1 {
  margin: 4px 0 4px;
  font-size: clamp(22px, 3cqi, 26px);
  font-weight: 650;
  color: var(--rec-text);
}

.view-subtitle {
  margin: 0;
  font-size: 13px;
  color: var(--rec-text-muted);
}

/* Buttons & Badges */
.rec-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--rec-radius-md);
  border: 1px solid var(--rec-border-strong);
  background: var(--rec-surface);
  color: var(--rec-text);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}

.rec-btn:hover:not(:disabled) {
  background: var(--rec-subtle);
  border-color: var(--color-secondary);
}

.rec-btn:focus-visible {
  outline: var(--focus-width) solid var(--focus-color);
  outline-offset: var(--focus-offset);
}

.rec-btn-primary {
  background: var(--rec-brand);
  border-color: var(--rec-brand);
  color: var(--color-on-primary);
  font-weight: 600;
}

.rec-btn-primary:hover:not(:disabled) {
  background: var(--rec-brand-hover);
  border-color: var(--rec-brand-hover);
}

.rec-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 13px;
  border-radius: var(--rec-radius-sm);
}

.rec-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.rec-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: normal;
}

.badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.rec-badge.info {
  background: var(--rec-brand-soft);
  color: var(--rec-brand);
  border-color: var(--rec-brand-border);
}

.rec-badge.success {
  background: var(--rec-success-bg);
  color: var(--rec-success-text);
  border-color: var(--rec-success-border);
}

.rec-badge.neutral {
  background: var(--rec-subtle);
  color: var(--rec-text-secondary);
  border-color: var(--rec-border);
}

/* Scope Note */
.scope-note {
  padding: 11px 15px;
  border-radius: 10px;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-left: 3px solid var(--rec-brand);
  font-size: 14px;
  color: var(--rec-text-secondary);
}

.scope-note summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  font-weight: 600;
  color: var(--rec-text);
  list-style: none;
}

.scope-note summary::-webkit-details-marker {
  display: none;
}

.scope-note p {
  margin: 7px 0 0;
  line-height: 1.6;
}

/* Filter Bar */
.filter-bar {
  padding: 13px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.filter-form {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  flex: 1 1 580px;
  min-width: 0;
}

.filter-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--rec-text-secondary);
  white-space: nowrap;
}

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border-strong);
  border-radius: var(--rec-radius-md);
  padding: 0 10px;
  min-width: min(280px, 100%);
  flex: 0 1 360px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.input-box:focus-within {
  border-color: var(--rec-brand);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}

.input-icon {
  color: var(--color-secondary);
  flex-shrink: 0;
}

.input-box input {
  min-width: 0;
  width: 100%;
  border: 0 !important;
  outline: none !important;
  box-shadow: none !important;
  background: transparent;
  font-family: var(--rec-mono);
  font-size: 13px;
  color: var(--rec-text);
  padding: 7px 0;
}

.input-clear {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--rec-subtle);
  color: var(--rec-text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
}

.input-clear:hover {
  color: var(--rec-text);
}

.filter-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.count-pill {
  font-size: 13px;
  font-weight: 600;
  color: var(--rec-text-muted);
  background: var(--rec-subtle);
  padding: 3px 10px;
  border-radius: 999px;
}

/* Notice & Skeleton */
.rec-notice {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-radius: var(--rec-radius-md);
  background: var(--rec-brand-soft);
  border: 1px solid var(--rec-brand-border);
  color: var(--rec-brand);
  font-size: 13px;
  font-weight: 500;
}

.rec-skeleton {
  display: grid;
  gap: 12px;
}
.skeleton-orders {
  display: grid;
  gap: 14px;
}
.sk-order-card {
  min-height: 224px;
  padding: 18px 20px;
  display: grid;
  gap: 14px;
  align-content: start;
}
.sk-order-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.sk-order-progress {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  padding: 10px 0;
}
.sk-order-lines {
  display: grid;
  gap: 10px;
}
.sk-table-card {
  overflow-x: auto;
  padding: 0;
}
.sk-line {
  height: 14px;
  border-radius: 6px;
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}
.sk-step { height: 32px; }
.sk-head { display: inline-block; width: 64px; height: 12px; vertical-align: middle; }
.records-table.is-skeleton .sk-line { display: inline-block; vertical-align: middle; }
.records-table.is-compact.is-skeleton .sk-line { height: 12px; }
.sk-w16 { width: 16%; }
.sk-w20 { width: 20%; }
.sk-w24 { width: 24%; }
.sk-w36 { width: 36%; }
.sk-w56 { width: 56%; }
.sk-w70 { width: 70%; }
.sk-w100 { width: 100%; }

.state-panel {
  padding: 36px 24px;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
}

.state-panel h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--rec-text);
}

.state-panel p {
  margin: 0;
  font-size: 13px;
  color: var(--rec-text-secondary);
  max-width: 520px;
}

.state-danger {
  border-color: var(--rec-danger-border);
  background: var(--rec-danger-bg);
}

.state-danger h2,
.state-danger p {
  color: var(--rec-danger-text);
}

.state-actions {
  margin-top: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
}

/* Orders View */
.orders-view {
  display: grid;
  gap: 16px;
}

.order-card-list {
  display: grid;
  gap: 14px;
}

.order-card {
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-left: 3px solid var(--rec-brand);
  border-radius: var(--rec-radius-lg);
  padding: 18px 20px;
  display: grid;
  gap: 14px;
}

.order-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--rec-border);
}

.order-head-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.order-id-code {
  font-family: var(--rec-mono);
  font-size: 14px;
  font-weight: 700;
  color: var(--rec-text);
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--rec-canvas);
  border: 1px solid var(--rec-border);
}

.order-progress {
  position: relative;
  list-style: none;
  margin: 0;
  padding: 16px 18px;
  background: var(--rec-canvas);
  border: 1px solid var(--rec-border);
  border-radius: 12px;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  overflow: hidden;
}

.order-progress li {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
  font-size: 14px;
}

.order-progress li:not(:last-child)::after {
  content: '';
  position: absolute;
  top: 11px;
  left: calc(50% + 14px);
  right: calc(-50% + 14px);
  height: 3px;
  border-radius: 999px;
  background: var(--color-border-strong);
  overflow: hidden;
}

.progress-node {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border-strong);
  display: grid;
  place-items: center;
}
.order-progress li.complete .progress-node {
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  color: var(--color-success);
}
.progress-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--color-secondary); }
.progress-copy strong {
  display: block;
  color: var(--rec-text);
  font-size: 14px;
}

.progress-copy small {
  display: block;
  color: var(--rec-text-muted);
  font-size: 13px;
}

.order-lines {
  display: grid;
  gap: 8px;
}

.order-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 11px 14px;
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-md);
  background: var(--rec-surface);
  font-size: 13px;
}

.order-line-name {
  color: var(--rec-text);
  font-weight: 600;
}

.order-line-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.line-chip {
  font-size: 13px;
  color: var(--rec-text-muted);
  background: var(--rec-subtle);
  padding: 2px 8px;
  border-radius: 5px;
}

.qty-chip {
  font-size: 13px;
  color: var(--rec-text-secondary);
  background: var(--rec-brand-soft);
  border: 1px solid var(--rec-brand-border);
  padding: 2px 8px;
  border-radius: 5px;
}

.qty-chip strong {
  color: var(--rec-brand);
  font-variant-numeric: tabular-nums;
}

.order-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--rec-border);
}

.logistics-summary-text {
  margin: 0;
  font-size: 14px;
  color: var(--rec-text-secondary);
}

/* Inline Expanded Logistics */
.logistics-inline {
  padding: 14px 16px;
  border-radius: 10px;
  background: var(--rec-brand-soft);
  border: 1px solid var(--rec-brand-border);
  display: grid;
  gap: 10px;
}

.logistics-entry {
  padding: 11px 13px;
  border-radius: 8px;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  font-size: 14px;
}

.logistics-entry span {
  display: block;
  font-size: 13px;
  color: var(--rec-text-muted);
  margin-bottom: 2px;
}

.logistics-entry strong {
  color: var(--rec-text);
  font-weight: 600;
}

.logistics-entry strong.is-signed {
  color: var(--rec-success-text);
}

.logistics-entry strong.is-empty {
  color: var(--color-secondary);
  font-weight: 500;
}

.logistics-error {
  margin: 0;
  font-size: 14px;
  color: var(--rec-danger-text);
}

/* Generic Record Table */
.table-card {
  overflow: hidden;
}

.table-card-head {
  flex-wrap: wrap;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--rec-border);
  background: var(--rec-canvas);
}

.table-card-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--rec-text);
}

.table-head-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.density-switch {
  display: inline-flex;
  padding: 2px;
  border-radius: 999px;
  border: 1px solid var(--rec-border-strong);
  background: var(--rec-surface);
}

.density-switch button {
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--rec-text-secondary);
  font-size: 13px;
  font-weight: 500;
  padding: 3px 9px;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile);
}

.density-switch button.active {
  background: var(--rec-brand-soft);
  color: var(--rec-brand);
  font-weight: 600;
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
  overflow-y: visible;
  touch-action: pan-x pan-y;
}

.records-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}

.records-table thead th {
  text-align: left;
  padding: 11px 16px;
  background: var(--color-table-header);
  color: var(--rec-text-secondary);
  font-weight: 600;
  font-size: 13px;
  border-bottom: 1px solid var(--rec-border);
  white-space: nowrap;
  transition: padding 0.16s var(--ease-panel);
}

.records-table tbody td {
  padding: 12px 16px;
  border-bottom: 1px solid var(--rec-border);
  vertical-align: middle;
  color: var(--rec-text);
  transition: padding 0.16s var(--ease-panel);
}

.records-table.is-compact {
  font-size: 14px;
}

.records-table.is-compact thead th {
  padding: 7px 12px;
}

.records-table.is-compact tbody td {
  padding: 6px 12px;
}

.cell-ellipsis {
  display: inline-block;
  max-width: 280px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

.records-table tbody tr:last-child td {
  border-bottom: 0;
}

.records-table tbody tr:hover td {
  background: var(--rec-hover);
}

.empty-val {
  color: var(--color-secondary);
  font-size: 13px;
}

.action-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: var(--rec-radius-sm);
  border: 1px solid var(--rec-brand-border);
  background: var(--rec-brand-soft);
  color: var(--rec-brand);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}

.action-pill:hover {
  background: var(--rec-brand);
  color: var(--color-on-primary);
}

/* Pagination & Helpers */
.pagination-bar {
  padding: 11px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.page-indicator {
  font-size: 13px;
  color: var(--rec-text-muted);
  padding: 0 4px;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.mono {
  font-family: var(--rec-mono);
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.muted-small {
  font-size: 13px;
  color: var(--rec-text-muted);
  margin: 0;
}

@media (max-width: 768px) {
  .records-page { padding: 16px 16px 36px; }
  .record-drawer-head, .record-drawer-content { padding: 12px 16px; }
  .record-drawer-body { height: auto; max-height: calc(92dvh - 24px - env(safe-area-inset-bottom)); }
  .drawer-kv-card > div { display: grid; gap: 4px; }
}
@container records (max-width: 760px) {
  .order-card, .records-demo, .filter-bar { padding: 12px; }
  .filter-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .input-box, .filter-label { grid-column: 1 / -1; min-width: 0; }
  .input-box input { font-size: 16px; }
  .order-time, .order-progress, .line-chip, .sk-order-progress { display: none; }
  .order-head-left { display: contents; }
  .order-head-left .rec-btn { order: 1; }
  .order-card-head, .order-card-foot { gap: 8px; }
  .order-line { padding: 8px 0; border: 0; gap: 6px; }
  .order-line-name { flex: 1 1 120px; }
  .order-card-foot .inline-actions { display: grid; width: 100%; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); }
  .logistics-entry { grid-template-columns: minmax(0, 1fr); }
  .records-table:not(.is-skeleton), .records-table tbody { display: block; }
  .records-table:not(.is-skeleton) thead { display: none; }
  .record-row-clickable { display: grid; grid-template-columns: minmax(0, 1fr); padding: 12px 16px; gap: 8px; }
  .record-row-clickable + tr { border-top: 1px solid var(--rec-border); }
  .records-table.is-compact .record-row-clickable { gap: 4px; padding-block: 8px; }
  .records-table tbody .record-row-clickable td { display: flex; flex-wrap: wrap; align-items: center; padding: 0; gap: 6px; border: 0; }
  .records-table .record-row-clickable td[data-label]::before { content: attr(data-label); font: 13px/20px var(--font-sans); color: var(--rec-text-muted); }
  .records-table .record-row-clickable td:nth-child(n+3):not(.product-actions-cell),
  .kind-products .records-table .record-row-clickable td:nth-child(3) { display: none; }
  .kind-products .records-table .record-row-clickable td:nth-child(4) { display: flex; }
  .cell-ellipsis { max-width: 100%; white-space: normal; }
}
@media (pointer: coarse), (max-width: 768px) {
  .rec-btn, .input-clear, .quick-filter-pill, .density-switch button, .cell-copy-btn, .action-pill { min-height: 44px; min-width: 44px; }
}
</style>
