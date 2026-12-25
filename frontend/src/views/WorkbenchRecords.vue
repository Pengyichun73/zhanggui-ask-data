<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readWorkbenchPage, type ReadKind } from '../services/admin'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import { prepareOrderLookup } from '../platform'
import { PAGE_SIZE } from '../services/pagination'

const props = defineProps<{ kind: ReadKind; orderId?: string }>()
const admin = computed(() => !['orders', 'logistics'].includes(props.kind))
const permission = computed(() => ({ express: 'express.read', users: 'customers.read', products: 'catalog.read', orders: '', logistics: '' })[props.kind])
const access = useCatalogRead(readAdminAccess, () => admin.value ? 'records-access' : null)
const allowed = computed(() => !admin.value || !!access.data.value?.permissions.includes(permission.value))
const draft = ref(props.orderId ?? '')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const currentPage = computed(() => trail.value.length + 1)
const notice = ref('')
const orderFilter = ref<'all' | 'lines' | 'logistics' | 'signed'>('all')
const copiedId = ref('')
let copyTimer: number | undefined

const page = useCatalogRead(
  signal => readWorkbenchPage(props.kind, cursor.value, exact.value, signal),
  () => allowed.value ? JSON.stringify([props.kind, exact.value, cursor.value]) : null,
)
const title = computed(() => ({
  express: '快递关联台账',
  users: '业务客户',
  products: '商品主数据',
  orders: '本人订单与物流',
  logistics: '本人订单关联物流',
})[props.kind])
const eyebrow = computed(() => ({
  express: 'ADMIN WORKBENCH · EXPRESS LEDGER',
  users: 'ADMIN WORKBENCH · CUSTOMER REFERENCES',
  products: 'ADMIN WORKBENCH · PRODUCT MASTER',
  orders: 'SELF-SERVICE ORDERS · READ ONLY',
  logistics: 'SELF-SERVICE ORDERS · LOGISTICS LEDGER',
})[props.kind])

type ReadItem = { reference: string; values: (string | null)[] }
type OrderGroup = { id: string; items: ReadItem[] }
type FulfillmentStage = { label: string; state: 'complete' | 'pending' | 'next'; detail: string; step: number }

function countFromSummary(summary: string | null | undefined, label: string): number {
  const match = summary?.match(new RegExp(`${label}\\s+(\\d+)`))
  const value = match ? Number(match[1]) : 0
  return Number.isSafeInteger(value) && value >= 0 ? value : 0
}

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
  const withLogisticsPct = totalOrders ? Math.round((withLogistics / totalOrders) * 100) : 0
  const signedPct = totalOrders ? Math.round((signed / totalOrders) * 100) : 0
  return { totalOrders, totalLines, withLogistics, signed, withLogisticsPct, signedPct }
})

const filteredOrderGroups = computed<OrderGroup[]>(() => {
  if (orderFilter.value === 'all' || orderFilter.value === 'lines') return orderGroups.value
  return orderGroups.value.filter(group => {
    const summary = group.items[0]?.values[6] ?? ''
    if (orderFilter.value === 'logistics') return countFromSummary(summary, '物流') > 0
    if (orderFilter.value === 'signed') return countFromSummary(summary, '已签收') > 0
    return true
  })
})

const recordCountHint = computed(() => {
  if (page.loading.value) return '正在读取记录…'
  if (!page.data.value) return ''
  if (props.kind === 'orders') return `当前展示 ${filteredOrderGroups.value.length} 笔订单`
  return `当前展示 ${page.data.value.items.length} 条记录`
})

const orderPage = ref(1)
const orderPageSize = ref(PAGE_SIZE)
const orderTotalPages = computed(() => Math.max(1, Math.ceil(filteredOrderGroups.value.length / orderPageSize.value)))
const pagedOrderGroups = computed(() => {
  const safe = Math.min(orderPage.value, orderTotalPages.value)
  const start = (safe - 1) * orderPageSize.value
  return filteredOrderGroups.value.slice(start, start + orderPageSize.value)
})
watch([orderFilter, orderPageSize, () => filteredOrderGroups.value.length], () => {
  if (orderPage.value > orderTotalPages.value) orderPage.value = 1
})

function fulfillmentStages(group: OrderGroup): { stages: FulfillmentStage[]; fillPct: number } {
  const first = group.items[0]
  const summary = first?.values[6] ?? ''
  const logisticsCount = countFromSummary(summary, '物流')
  const signedCount = countFromSummary(summary, '已签收')
  const s1 = Boolean(first?.values[4])
  const s2 = logisticsCount > 0
  const s3 = signedCount > 0
  const completedCount = (s1 ? 1 : 0) + (s2 ? 1 : 0) + (s3 ? 1 : 0)
  const fillPct = completedCount === 3 ? 100 : completedCount === 2 ? 66 : completedCount === 1 ? 33 : 0
  const stages: FulfillmentStage[] = [
    { step: 1, label: '订单登记', state: s1 ? 'complete' : 'next', detail: first?.values[4] ?? '未登记' },
    { step: 2, label: '物流关联', state: s2 ? 'complete' : s1 ? 'next' : 'pending', detail: s2 ? `${logisticsCount} 条` : '待登记' },
    { step: 3, label: '签收登记', state: s3 ? 'complete' : s2 ? 'next' : 'pending', detail: s3 ? `${signedCount} 条` : '待签收' },
    { step: 4, label: '售后核对', state: s3 ? 'next' : 'pending', detail: '进入工作台核对' },
  ]
  return { stages, fillPct }
}

function orderStatusTone(status: string | null | undefined): 'success' | 'info' | 'neutral' {
  if (!status) return 'neutral'
  if (status.includes('签收') || status.includes('完成')) return 'success'
  return 'info'
}

const expanded = ref('')
const logistics = ref<Record<string, { loading: boolean; error: string; items: { reference: string; values: (string | null)[] }[] }>>({})

async function copyOrder(id: string) {
  try {
    await navigator.clipboard.writeText(id)
    copiedId.value = id
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => {
      if (copiedId.value === id) copiedId.value = ''
    }, 1500)
  } catch {
    notice.value = '复制未完成，请手动选择订单编号。'
  }
}

async function toggleLogistics(id: string) {
  expanded.value = expanded.value === id ? '' : id
  if (!expanded.value || logistics.value[id]) return
  logistics.value[id] = { loading: true, error: '', items: [] }
  try {
    const value = await readWorkbenchPage('logistics', null, id, AbortSignal.timeout(15_000))
    logistics.value[id] = { loading: false, error: '', items: value.items }
  } catch (failure) {
    logistics.value[id] = { loading: false, error: failure instanceof Error ? failure.message : '物流暂不可读', items: [] }
  }
}

const columns = computed(() => ({
  express: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'],
  users: ['脱敏客户引用', '资料范围'],
  products: ['商品编号', '商品名称', '品牌', '型号', '目录版本'],
  orders: ['订单编号', '订单行编号', '商品名称', '数量', '订单状态', '创建时间（源库）', '订单物流汇总'],
  logistics: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'],
})[props.kind])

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
  orderFilter.value = 'all'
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
  orderFilter.value = 'all'
  cursor.value = null
  trail.value = []
  void page.refresh()
}

watch(() => [props.kind, props.orderId], () => {
  draft.value = props.orderId ?? ''
  exact.value = props.orderId ?? ''
  cursor.value = null
  trail.value = []
  orderPage.value = 1
  orderFilter.value = 'all'
  expanded.value = ''
  notice.value = ''
}, { flush: 'sync' })

onBeforeUnmount(() => {
  window.clearTimeout(copyTimer)
})
</script>

<template>
  <main class="records-page">
    <AdminModuleNavigation
      v-if="admin && access.data.value"
      :permissions="access.data.value.permissions"
      :current="`/admin/${kind}`"
    />

    <header class="view-header">
      <div>
        <span class="eyebrow">{{ eyebrow }}</span>
        <h1>{{ title }}</h1>
        <p class="view-subtitle">
          {{ kind === 'orders' ? '只读记录 · 点击概览卡片快速筛选履约状态 · 物流明细按需懒加载' : '只读记录 · 按稳定编号顺序分页 · 翻页期间记录可能变化' }}
        </p>
      </div>
      <div class="inline-actions">
        <button type="button" class="rec-btn" :disabled="page.loading.value" @click="page.refresh">
          <span v-if="page.loading.value" class="spinner" aria-hidden="true"></span>
          <span>{{ page.loading.value ? '读取中…' : '刷新本页' }}</span>
        </button>
        <a v-if="kind === 'logistics'" class="rec-btn" href="#/orders">返回本人订单列表</a>
        <a class="rec-btn" :href="admin ? '#/admin' : '#/catalog'">{{ admin ? '返回管理后台' : '返回货架' }}</a>
      </div>
    </header>

    <section v-if="admin && access.loading.value" class="rec-panel state-panel" role="status">
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前身份的只读台账权限范围。</p>
    </section>

    <section v-else-if="admin && access.error.value" class="rec-panel state-panel state-danger" role="alert">
      <h2>管理权限暂不可读</h2>
      <p>{{ access.error.value.message }}</p>
      <div class="state-actions">
        <button class="rec-btn" type="button" @click="access.refresh">重新读取权限</button>
      </div>
    </section>

    <section v-else-if="!allowed" class="rec-panel state-panel">
      <h2>{{ access.data.value?.enabled ? '当前身份没有此读取权限' : '管理后台尚未开放' }}</h2>
      <p>登录身份不会自动获得管理权限，刷新权限前不会保留上一批记录。</p>
      <div class="state-actions">
        <button class="rec-btn" type="button" @click="access.refresh">重新读取权限</button>
      </div>
    </section>

    <template v-else>
      <details v-if="kind === 'users'" class="scope-fold">
        <summary>
          <span>数据口径说明</span>
          <span class="rec-badge neutral">点击展开</span>
        </summary>
        <p>这里是交易库业务客户，不是网站登录账号。现有源表仅登记客户编号；不提供姓名、电话、地址或冻结状态。</p>
      </details>

      <details v-else-if="kind === 'express' || kind === 'logistics' || kind === 'orders'" class="scope-fold">
        <summary>
          <span>数据口径说明（源库只读边界）</span>
          <span class="rec-badge neutral">点击展开</span>
        </summary>
        <p>物流属于订单关联，不能证明某件商品被分配到特定包裹；类别为空不代表运输异常。未登记实时快递轨迹。时间保留源库含义，不推断时区。</p>
      </details>

      <section v-if="kind === 'orders' && orderGroups.length" class="orders-kpi-grid" aria-label="订单履约概览与快速筛选">
        <button
          type="button"
          :class="['kpi-filter-card', { 'is-selected': orderFilter === 'all' }]"
          @click="orderFilter = 'all'"
        >
          <div class="kpi-head">
            <span>本页订单数</span>
            <span class="rec-badge info">全部</span>
          </div>
          <div class="kpi-val">{{ orderVolume.totalOrders }}</div>
          <div class="kpi-bar-track"><div class="kpi-bar-fill" style="width: 100%"></div></div>
        </button>

        <button
          type="button"
          :class="['kpi-filter-card', { 'is-selected': orderFilter === 'lines' }]"
          @click="orderFilter = 'lines'"
        >
          <div class="kpi-head">
            <span>订单行明细</span>
            <span>含多件商品</span>
          </div>
          <div class="kpi-val">{{ orderVolume.totalLines }}</div>
          <div class="kpi-bar-track"><div class="kpi-bar-fill" style="width: 100%"></div></div>
        </button>

        <button
          type="button"
          :class="['kpi-filter-card', { 'is-selected': orderFilter === 'logistics' }]"
          @click="orderFilter = 'logistics'"
        >
          <div class="kpi-head">
            <span>已关联物流</span>
            <span class="mono">{{ orderVolume.withLogisticsPct }}%</span>
          </div>
          <div class="kpi-val">{{ orderVolume.withLogistics }}</div>
          <div class="kpi-bar-track"><div class="kpi-bar-fill" :style="{ width: `${orderVolume.withLogisticsPct}%` }"></div></div>
        </button>

        <button
          type="button"
          :class="['kpi-filter-card', { 'is-selected': orderFilter === 'signed' }]"
          @click="orderFilter = 'signed'"
        >
          <div class="kpi-head">
            <span>已签收记录</span>
            <span class="mono kpi-green-text">{{ orderVolume.signedPct }}%</span>
          </div>
          <div class="kpi-val">{{ orderVolume.signed }}</div>
          <div class="kpi-bar-track"><div class="kpi-bar-fill is-green" :style="{ width: `${orderVolume.signedPct}%` }"></div></div>
        </button>
      </section>

      <section v-if="kind !== 'logistics'" class="rec-panel filter-bar">
        <form class="filter-form" @submit.prevent="filter">
          <label class="filter-label" :for="`exact-id-${kind}`">
            完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号
          </label>
          <div class="input-box">
            <input
              :id="`exact-id-${kind}`"
              v-model="draft"
              class="mono"
              type="text"
              maxlength="64"
              autocomplete="off"
              placeholder="留空读取全部授权范围"
            />
          </div>
          <button class="rec-btn rec-btn-primary" type="submit">查询</button>
          <button class="rec-btn" type="button" @click="resetFilter">重置</button>
        </form>
        <span v-if="recordCountHint" class="muted-small mono">{{ recordCountHint }}</span>
      </section>

      <div v-if="notice" class="rec-notice" role="alert">
        <span>{{ notice }}</span>
        <button type="button" class="rec-btn rec-btn-sm" @click="notice = ''">关闭</button>
      </div>

      <section v-if="page.loading.value" class="rec-panel state-panel" role="status">
        <h2>正在读取记录…</h2>
        <p>正在按稳定编号顺序拉取当前页只读记录。</p>
      </section>

      <section v-else-if="page.error.value" class="rec-panel state-panel state-danger" role="alert">
        <h2>记录暂不可读</h2>
        <p>{{ page.error.value.message }}</p>
        <div class="state-actions">
          <button class="rec-btn" type="button" @click="page.refresh">重读本页</button>
          <button class="rec-btn" type="button" @click="restart">返回第一页</button>
        </div>
      </section>

      <template v-else-if="page.data.value">
        <div v-if="kind === 'orders' && orderGroups.length" class="orders-view">
          <div v-if="filteredOrderGroups.length" class="order-card-list">
            <article v-for="group in pagedOrderGroups" :key="group.id" class="order-card">
              <header class="order-card-head">
                <div class="order-head-left">
                  <span class="order-id-code">{{ group.id }}</span>
                  <button
                    type="button"
                    :class="['rec-btn', 'rec-btn-sm', { 'btn-success': copiedId === group.id }]"
                    @click="copyOrder(group.id)"
                  >
                    {{ copiedId === group.id ? '已复制 ✓' : '复制订单编号' }}
                  </button>
                  <span class="muted-small mono">{{ group.items[0]?.values[5] ?? '时间未登记' }}</span>
                </div>
                <span class="rec-badge" :class="orderStatusTone(group.items[0]?.values[4])">
                  {{ group.items[0]?.values[4] ?? '状态未登记' }}
                </span>
              </header>

              <div class="stepper-wrap" aria-label="订单履约信息节点">
                <div class="stepper-rail">
                  <div class="stepper-rail-fill" :style="{ width: `${fulfillmentStages(group).fillPct}%` }"></div>
                </div>
                <ol class="stepper-list">
                  <li
                    v-for="stage in fulfillmentStages(group).stages"
                    :key="stage.label"
                    :class="['stepper-node', `is-${stage.state}`]"
                  >
                    <span class="stepper-dot" aria-hidden="true">{{ stage.state === 'complete' ? '✓' : stage.step }}</span>
                    <div class="stepper-text">
                      <strong>{{ stage.label }}</strong>
                      <small>{{ stage.detail }}</small>
                    </div>
                  </li>
                </ol>
              </div>

              <div class="order-lines">
                <div v-for="item in group.items" :key="item.reference" class="order-line">
                  <strong>{{ item.values[2] ?? '商品名称未登记' }}</strong>
                  <div class="order-line-meta">
                    <span class="mono">订单行 {{ item.values[1] ?? '未登记' }}</span>
                    <span>数量 <strong>{{ item.values[3] ?? '未登记' }}</strong></span>
                  </div>
                </div>
              </div>

              <section v-if="expanded === group.id" class="logistics-drawer">
                <template v-if="logistics[group.id]?.loading">
                  <div class="logistics-loading-head" role="status">
                    <span class="spinner" aria-hidden="true"></span>
                    <span>正在从源库读取关联物流明细…</span>
                  </div>
                  <div class="skeleton-line" style="width: 72%"></div>
                  <div class="skeleton-line" style="width: 48%"></div>
                </template>
                <p v-else-if="logistics[group.id]?.error" class="logistics-error" role="alert">
                  {{ logistics[group.id]?.error }}
                </p>
                <template v-else-if="(logistics[group.id]?.items ?? []).length">
                  <div class="logistics-drawer-head">
                    <strong>关联物流明细（源库只读）</strong>
                    <span class="rec-badge info">{{ logistics[group.id]?.items.length }} 条记录</span>
                  </div>
                  <div v-for="entry in logistics[group.id]?.items ?? []" :key="entry.reference" class="logistics-card">
                    <div>
                      <span>物流编号</span>
                      <strong class="mono">{{ entry.values[1] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>创建时间（源库）</span>
                      <strong class="mono">{{ entry.values[2] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>签收时间（源库）</span>
                      <strong class="mono">{{ entry.values[3] ?? '未登记' }}</strong>
                    </div>
                    <div>
                      <span>物流类别</span>
                      <strong>{{ entry.values[4] ?? '未登记' }}</strong>
                    </div>
                  </div>
                  <span class="muted-small">未登记实时快递轨迹；时间保留源库含义。</span>
                </template>
                <p v-else class="muted-small">当前订单暂未在源库登记关联物流记录。</p>
              </section>

              <footer class="order-card-foot">
                <p>{{ group.items[0]?.values[6] ?? '物流汇总未登记' }}</p>
                <div class="inline-actions">
                  <button type="button" class="rec-btn rec-btn-sm" @click="toggleLogistics(group.id)">
                    {{ expanded === group.id ? '收起物流明细' : '展开物流明细' }}
                  </button>
                  <a class="rec-btn rec-btn-sm" :href="`#/orders?order=${encodeURIComponent(group.id)}`">查看独立物流页</a>
                  <button type="button" class="rec-btn rec-btn-primary rec-btn-sm" @click="prepareOrderLookup(group.id)">
                    带入工作台查询
                  </button>
                </div>
              </footer>
            </article>
            <nav class="orders-pagination" aria-label="本人订单分页">
              <span class="muted-small">本批共 {{ filteredOrderGroups.length }} 笔订单 · 第 {{ orderPage }} / {{ orderTotalPages }} 页</span>
              <div class="orders-page-controls">
                <select v-model.number="orderPageSize" class="orders-page-size" aria-label="每页订单数">
                  <option :value="PAGE_SIZE">{{ PAGE_SIZE }} 笔/页</option>
                </select>
                <button type="button" class="rec-btn rec-btn-sm" :disabled="orderPage <= 1" @click="orderPage -= 1">上一页</button>
                <button type="button" class="rec-btn rec-btn-sm" :disabled="orderPage >= orderTotalPages" @click="orderPage += 1">下一页</button>
              </div>
            </nav>
          </div>
          <section v-else class="rec-panel state-panel">
            <h2>当前筛选范围暂无匹配订单</h2>
            <p>可点击「重置」或切换到「本页订单数（全部）」查看当前页全部授权订单。</p>
            <div class="state-actions">
              <button type="button" class="rec-btn" @click="orderFilter = 'all'">查看本页全部订单</button>
            </div>
          </section>
        </div>

        <section
          v-else-if="page.data.value.items.length"
          class="rec-panel table-scroll"
          tabindex="0"
          role="region"
          :aria-label="`${title}，可横向滚动`"
        >
          <table class="records-table">
            <thead>
              <tr>
                <th v-for="column in columns" :key="column" scope="col">{{ column }}</th>
                <th v-if="kind === 'products'" scope="col">详情</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in page.data.value.items" :key="item.reference">
                <td v-for="(cell, index) in item.values" :key="index" :class="{ mono: index === 0 }">
                  {{ cell ?? '未登记' }}
                </td>
                <td v-if="kind === 'products'">
                  <a class="rec-btn rec-btn-sm" :href="`#/catalog/sku/${encodeURIComponent(item.reference)}`">
                    查看商品资料 →
                  </a>
                </td>
              </tr>
            </tbody>
          </table>
        </section>

        <section v-else class="rec-panel state-panel">
          <h2>当前范围暂无记录</h2>
          <p>{{ kind === 'orders' ? '可能尚未授权业务客户或没有匹配订单；不会自动读取默认演示客户。' : '可以调整完整编号条件或返回第一页。' }}</p>
        </section>
      </template>

      <div class="rec-panel pagination-bar">
        <span class="muted-small" aria-live="polite">
          第 {{ currentPage }} 页 · 每页 {{ PAGE_SIZE }} 条
          <template v-if="page.data.value?.items.length"> · 第 {{ (currentPage - 1) * PAGE_SIZE + 1 }}–{{ (currentPage - 1) * PAGE_SIZE + page.data.value.items.length }} 条</template>
        </span>
        <div class="inline-actions">
          <button type="button" class="rec-btn rec-btn-sm" :disabled="!trail.length || page.loading.value" @click="previous">
            上一页
          </button>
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
      </div>
    </template>
  </main>
</template>

<style scoped>
[hidden] { display: none !important; }

.records-page {
  max-width: 1320px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 18px;
}

.view-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #2563eb;
  margin-bottom: 4px;
}
.view-header h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.view-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: #475569;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.rec-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.rec-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, transform 90ms ease;
}
.rec-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #94a3b8;
}
.rec-btn:active:not(:disabled) {
  transform: scale(0.98);
}
.rec-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.rec-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.rec-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.rec-btn.btn-success {
  background: #f0fdf4;
  border-color: #bbf7d0;
  color: #15803d;
  font-weight: 600;
}
.rec-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
}

.rec-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.rec-badge.success {
  background: #f0fdf4;
  color: #15803d;
  border-color: #bbf7d0;
}
.rec-badge.info {
  background: #eff6ff;
  color: #1d4ed8;
  border-color: #bfdbfe;
}
.rec-badge.neutral {
  background: #f1f5f9;
  color: #475569;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
}

.scope-fold {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  padding: 11px 16px;
}
.scope-fold summary {
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
  display: flex;
  align-items: center;
  justify-content: space-between;
  list-style: none;
}
.scope-fold summary::-webkit-details-marker { display: none; }
.scope-fold p {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.6;
}

/* Interactive KPI Filter Grid */
.orders-kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.kpi-filter-card {
  text-align: left;
  padding: 15px 18px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  cursor: pointer;
  display: grid;
  gap: 6px;
  font-family: inherit;
  transition: border-color 160ms ease, background-color 160ms ease, transform 120ms ease;
}
.kpi-filter-card:hover {
  border-color: #bfdbfe;
  transform: translateY(-1px);
}
.kpi-filter-card.is-selected {
  background: #eff6ff;
  border-color: #2563eb;
}
.kpi-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}
.kpi-green-text {
  color: #15803d;
}
.kpi-val {
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}
.kpi-bar-track {
  height: 4px;
  border-radius: 999px;
  background: #f1f5f9;
  overflow: hidden;
  margin-top: 2px;
}
.kpi-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: #2563eb;
  transition: width 420ms cubic-bezier(0.16, 1, 0.3, 1);
}
.kpi-bar-fill.is-green {
  background: #16a34a;
}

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
  flex: 1;
}
.filter-label {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
  white-space: nowrap;
}
.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 11px;
  height: 36px;
  min-width: 240px;
  flex: 0 1 360px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.rec-notice {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  font-size: 13px;
}

.state-panel {
  padding: 32px 24px;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
}
.state-panel h2 {
  margin: 0;
  font-size: 16px;
  color: #0f172a;
}
.state-panel p {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}
.state-danger {
  border-color: #fecaca;
  background: #fef2f2;
}
.state-danger h2,
.state-danger p {
  color: #b91c1c;
}
.state-actions {
  display: flex;
  gap: 8px;
  margin-top: 6px;
  flex-wrap: wrap;
}

.orders-view,
.order-card-list {
  display: grid;
  gap: 14px;
}

.order-card {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  padding: 18px 20px;
  display: grid;
  gap: 16px;
  transition: border-color 160ms ease;
}
.order-card:hover {
  border-color: #bfdbfe;
}
.order-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.order-head-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.order-id-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 14.5px;
  font-weight: 700;
  color: #0f172a;
}

/* Connected 4-Stage Fulfillment Progress Stepper */
.stepper-wrap {
  position: relative;
  padding: 16px 18px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.stepper-rail {
  position: absolute;
  top: 29px;
  left: 31px;
  right: calc(25% - 13px);
  height: 2px;
  background: #e2e8f0;
  z-index: 0;
  border-radius: 999px;
  overflow: hidden;
}
.stepper-rail-fill {
  height: 100%;
  background: linear-gradient(90deg, #16a34a 0%, #2563eb 100%);
  transition: width 450ms cubic-bezier(0.16, 1, 0.3, 1);
}
.stepper-list {
  position: relative;
  z-index: 1;
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.stepper-node {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.stepper-dot {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 11.5px;
  font-weight: 700;
  background: #ffffff;
  border: 2px solid #cbd5e1;
  color: #64748b;
  flex-shrink: 0;
  transition: all 220ms cubic-bezier(0.16, 1, 0.3, 1);
}
.stepper-node.is-complete .stepper-dot {
  background: #16a34a;
  border-color: #16a34a;
  color: #ffffff;
}
.stepper-node.is-next .stepper-dot {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  animation: pulseRing 2.1s infinite;
}
.stepper-text {
  display: grid;
  gap: 2px;
}
.stepper-text strong {
  font-size: 12.5px;
  color: #0f172a;
}
.stepper-text small {
  font-size: 11.5px;
  color: #64748b;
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
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #ffffff;
  font-size: 13px;
  transition: background-color 120ms ease;
}
.order-line:hover {
  background: #f8fafc;
}
.order-line-meta {
  display: flex;
  gap: 14px;
  font-size: 12.5px;
  color: #475569;
}

.order-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
}
.order-card-foot p {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
}

/* Inline Logistics Drawer + Skeleton */
.logistics-drawer {
  padding: 14px 16px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  display: grid;
  gap: 10px;
}
.logistics-loading-head {
  font-size: 12px;
  color: #1d4ed8;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
}
.logistics-drawer-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.logistics-drawer-head strong {
  font-size: 12.5px;
  color: #1d4ed8;
}
.logistics-card {
  padding: 12px 14px;
  border-radius: 6px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  font-size: 12.5px;
}
.logistics-card span {
  display: block;
  font-size: 11px;
  color: #64748b;
  margin-bottom: 2px;
}
.logistics-card strong {
  color: #0f172a;
  font-weight: 600;
}
.logistics-error {
  margin: 0;
  font-size: 12.5px;
  color: #b91c1c;
}

/* Table View */
.table-scroll {
  overflow-x: auto;
}
.records-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.records-table th {
  text-align: left;
  padding: 11px 14px;
  background: #f1f5f9;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  white-space: nowrap;
}
.records-table td {
  padding: 11px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.06);
  color: #0f172a;
}
.records-table tbody tr:last-child td {
  border-bottom: 0;
}
.records-table tbody tr:hover td {
  background: #f8fafc;
}

.pagination-bar {
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

/* Shimmer & Spinner */
@keyframes shimmer {
  0% { background-position: -240px 0; }
  100% { background-position: 240px 0; }
}
.skeleton-line {
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 480px 100%;
  animation: shimmer 1.2s infinite linear;
}
@keyframes spin {
  to { transform: rotate(360deg); }
}
.spinner {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.7s linear infinite;
  display: inline-block;
}
@keyframes pulseRing {
  0% { box-shadow: 0 0 0 0 rgba(37, 99, 235, 0.35); }
  70% { box-shadow: 0 0 0 7px rgba(37, 99, 235, 0); }
  100% { box-shadow: 0 0 0 0 rgba(37, 99, 235, 0); }
}

@media (max-width: 1020px) {
  .orders-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  .logistics-card { grid-template-columns: 1fr; }
  .stepper-rail { display: none; }
  .stepper-list { grid-template-columns: 1fr; }
  .stepper-node { flex-direction: row; align-items: center; }
  .input-box { min-width: 0; flex: 1 1 200px; }
}
.orders-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 16px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 10px;
}
.orders-page-controls {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.orders-page-size {
  height: 30px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #ffffff;
  color: #0f172a;
  font-size: 12.5px;
}
</style>
