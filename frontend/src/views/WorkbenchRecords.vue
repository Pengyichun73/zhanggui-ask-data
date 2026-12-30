<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readWorkbenchPage, type ReadKind } from '../services/admin'
import { readCatalogAccess } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import CountUpNumber from '../components/ui/CountUpNumber.vue'
import SandboxOrdersPanel from '../components/commerce/SandboxOrdersPanel.vue'
import AdminFulfillmentPanel from '../components/commerce/AdminFulfillmentPanel.vue'
import Icon from '../components/Icon.vue'
import { prepareOrderLookup } from '../platform'

const props = defineProps<{ kind: ReadKind; orderId?: string }>()
const admin = computed(() => !['orders', 'logistics'].includes(props.kind))
const permission = computed(() => ({ express: 'express.read', users: 'customers.read', products: 'catalog.read', orders: '', logistics: '' })[props.kind])
const access = useCatalogRead(readAdminAccess, () => admin.value ? 'records-access' : null)
const catalogAccess = useCatalogRead(readCatalogAccess, () => admin.value ? 'records-catalog-access' : null)
const allowed = computed(() => !admin.value || !!access.data.value?.permissions.includes(permission.value))
const draft = ref(props.orderId ?? '')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const tableDensity = ref<'standard' | 'compact'>('standard')
const notice = ref('')
const copiedOrderId = ref('')
const sandboxOrderIds = ref<Set<string>>(new Set())
let copyTimer: number | undefined

function onSandboxLoaded(ids: string[]) {
  sandboxOrderIds.value = new Set(ids)
}

onBeforeUnmount(() => {
  if (copyTimer !== undefined) window.clearTimeout(copyTimer)
})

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
  express: '管理后台 · 快递台账',
  users: '管理后台 · 业务客户台账',
  products: '管理后台 · 商品主数据',
  orders: '本人订单 · 只读视图',
  logistics: '本人订单 · 关联物流明细',
})[props.kind])

type ReadItem = { reference: string; values: (string | null)[] }
type OrderGroup = { id: string; items: ReadItem[] }
type FulfillmentStage = { label: string; state: 'complete' | 'pending' | 'next'; detail: string }

const orderGroups = computed<OrderGroup[]>(() => {
  const groups: OrderGroup[] = []
  for (const item of page.data.value?.items ?? []) {
    const id = item.values[0] ?? item.reference
    if (sandboxOrderIds.value.has(id)) continue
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

const currentPageNumber = computed(() => trail.value.length + 1)

const recordCountHint = computed(() => {
  if (page.loading.value) return '正在读取记录…'
  if (!page.data.value) return ''
  if (props.kind === 'orders') return `本页 ${orderGroups.value.length} 笔订单`
  return `本页 ${page.data.value.items.length} 条记录`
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
    copiedOrderId.value = id
    notice.value = `订单编号 ${id} 已复制。`
    if (copyTimer !== undefined) window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedOrderId.value = '' }, 1800)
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
  <main :class="['records-page', `kind-${kind}`]">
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
        <p class="view-subtitle">只读记录 · 按稳定编号顺序分页 · 翻页期间记录可能变化</p>
      </div>
      <div class="inline-actions">
        <span class="rec-badge success">
          <span class="badge-dot" aria-hidden="true"></span>
          <span>只读视图</span>
        </span>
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
        <p>物流属于订单关联，不能证明某件商品被分配到特定包裹；类别为空不代表运输异常。SIM- 前缀为沙箱演示订单（含模拟物流轨迹），历史订单保留源库含义。</p>
      </details>

      <SandboxOrdersPanel v-if="kind === 'orders'" @loaded-ids="onSandboxLoaded" @changed="page.refresh" />
      <AdminFulfillmentPanel v-else-if="kind === 'express'" @changed="page.refresh" />

      <section v-if="kind !== 'logistics'" class="rec-panel filter-bar">
        <form class="filter-form" @submit.prevent="filter">
          <label class="filter-label" :for="`exact-id-${kind}`">
            完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号
          </label>
          <div class="input-box">
            <Icon name="search" :size="14" class="input-icon" />
            <input
              :id="`exact-id-${kind}`"
              v-model="draft"
              type="text"
              maxlength="64"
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
          <span v-if="exact" class="rec-badge info mono">编号：{{ exact }}</span>
          <span v-if="recordCountHint" class="count-pill mono">{{ recordCountHint }}</span>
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
              <span v-for="s in 4" :key="s" class="sk-line sk-step"></span>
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
        title="记录暂不可读"
        :description="page.error.value.message"
      >
          <button class="rec-btn" type="button" @click="page.refresh">重读本页</button>
          <button class="rec-btn" type="button" @click="restart">返回第一页</button>
      </WorkbenchEmptyState>

      <template v-else-if="page.data.value">
        <div v-if="kind === 'orders' && orderGroups.length" class="orders-view">
          <section class="v2-volume-grid" aria-label="当前页订单概览">
            <div class="v2-volume-card atelier-card">
              <span class="vol-label">本页订单数</span>
              <strong><CountUpNumber :value="orderVolume.totalOrders" /></strong>
              <span class="vol-sub">第 {{ currentPageNumber }} 页汇总</span>
            </div>
            <div class="v2-volume-card atelier-card">
              <span class="vol-label">订单行明细</span>
              <strong><CountUpNumber :value="orderVolume.totalLines" /></strong>
              <span class="vol-sub">包含商品条目</span>
            </div>
            <div class="v2-volume-card atelier-card">
              <span class="vol-label">已关联物流</span>
              <strong class="is-info"><CountUpNumber :value="orderVolume.withLogistics" /></strong>
              <span class="vol-sub">可展开核对单号</span>
            </div>
            <div class="v2-volume-card atelier-card">
              <span class="vol-label">已签收记录</span>
              <strong class="is-success"><CountUpNumber :value="orderVolume.signed" /></strong>
              <span class="vol-sub">以源库签收时间为准</span>
            </div>
          </section>

          <div class="order-card-list">
            <article
              v-for="group in orderGroups"
              :key="group.id"
              :class="['order-card', `tone-${orderStatusTone(group.items[0]?.values[4])}`]"
            >
              <header class="order-card-head">
                <div class="order-head-left">
                  <span class="order-id-code">{{ group.id }}</span>
                  <button type="button" :class="['rec-btn', 'rec-btn-sm', { 'is-copied': copiedOrderId === group.id }]" @click="copyOrder(group.id)">
                    <Icon :name="copiedOrderId === group.id ? 'check' : 'file-text'" :size="12" />
                    <span>{{ copiedOrderId === group.id ? '已复制编号' : '复制订单编号' }}</span>
                  </button>
                  <span class="muted-small mono">{{ group.items[0]?.values[5] ?? '时间未登记' }}</span>
                </div>
                <span class="rec-badge" :class="orderStatusTone(group.items[0]?.values[4])">
                  <span class="badge-dot" aria-hidden="true"></span>
                  <span>{{ group.items[0]?.values[4] ?? '状态未登记' }}</span>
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

              <div class="order-lines">
                <div v-for="item in group.items" :key="item.reference" class="order-line">
                  <strong class="order-line-name">{{ item.values[2] ?? '商品名称未登记' }}</strong>
                  <div class="order-line-meta">
                    <span class="line-chip mono">行号 {{ item.values[1] ?? '未登记' }}</span>
                    <span class="qty-chip">数量 <strong>{{ item.values[3] ?? '未登记' }}</strong></span>
                  </div>
                </div>
              </div>

              <footer class="order-card-foot">
                <p class="logistics-summary-text">{{ group.items[0]?.values[6] ?? '物流汇总未登记' }}</p>
                <div class="inline-actions">
                  <button type="button" class="rec-btn rec-btn-sm" @click="toggleLogistics(group.id)">
                    {{ expanded === group.id ? '收起物流明细' : '展开物流明细' }}
                  </button>
                  <a class="rec-btn rec-btn-sm" :href="`#/orders?order=${encodeURIComponent(group.id)}`">查看独立物流页</a>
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
          </div>
        </div>

        <section
          v-else-if="page.data.value.items.length"
          class="rec-panel table-card"
        >
          <div class="table-card-head">
            <h2>{{ title }}明细</h2>
            <div class="table-head-controls">
              <div class="density-switch" role="group" aria-label="表格行密度">
                <button type="button" :class="{ active: tableDensity === 'standard' }" :aria-pressed="tableDensity === 'standard'" @click="tableDensity = 'standard'">标准</button>
                <button type="button" :class="{ active: tableDensity === 'compact' }" :aria-pressed="tableDensity === 'compact'" @click="tableDensity = 'compact'">紧凑</button>
              </div>
              <span class="count-pill mono">第 {{ currentPageNumber }} 页 · {{ page.data.value.items.length }} 条</span>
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
                  <th v-if="kind === 'products'" scope="col">详情</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in page.data.value.items" :key="item.reference">
                  <td v-for="(cell, index) in item.values" :key="index" :class="{ mono: isMonoColumn(index), numeric: columns[index] === '数量' }">
                    <span v-if="cell === null || cell === ''" class="empty-val">未登记</span>
                    <span
                      v-else-if="(kind === 'express' || kind === 'logistics') && index === 3"
                      class="rec-badge success mono"
                    >
                      {{ cell }}
                    </span>
                    <span v-else class="cell-ellipsis" :title="cell.length > 20 ? cell : undefined">{{ cell }}</span>
                  </td>
                  <td v-if="kind === 'products'" class="product-actions-cell">
                    <a class="action-pill" :href="`#/catalog/sku/${encodeURIComponent(item.reference)}`">
                      查看前台 ↗
                    </a>
                    <a class="action-pill is-edit" :href="`#/catalog/manage?sku_id=${encodeURIComponent(item.reference)}`">
                      去维护
                    </a>
                  </td>
                </tr>
              </tbody>
            </table>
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
    </template>
  </main>
</template>

<style scoped>
[hidden] {
  display: none !important;
}

.records-page {
  --rec-accent: var(--color-link);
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
  --rec-text-muted: var(--color-muted);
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

.records-page.kind-express { --rec-accent: #0284c7; }
.records-page.kind-users { --rec-accent: #4f46e5; }
.records-page.kind-products { --rec-accent: var(--color-primary); }
.records-page.kind-orders,
.records-page.kind-logistics { --rec-accent: #059669; }
.records-page .view-header {
  padding: 20px 24px;
  border: 1px solid var(--color-border);
  border-left: 4px solid var(--rec-accent);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: 0 2px 10px -2px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.04);
}
.records-page .table-scroll {
  overflow-x: auto;
  overflow-y: visible;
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
  font-size: 12px;
  font-weight: 600;
  color: var(--rec-brand);
}

.view-header h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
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
  font-size: 12px;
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
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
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
  font-size: 12.5px;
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
  flex: 1;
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
  min-width: 280px;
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
  font-size: 12px;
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
  grid-template-columns: repeat(4, minmax(0, 1fr));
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

.v2-volume-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.v2-volume-card {
  padding: 15px 18px;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-lg);
  display: grid;
  gap: 3px;
}

.vol-label {
  font-size: 12px;
  color: var(--rec-text-muted);
  font-weight: 500;
}

.v2-volume-card strong {
  font-size: 24px;
  font-weight: 700;
  color: var(--rec-text);
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.v2-volume-card strong.is-info { color: var(--rec-brand); }
.v2-volume-card strong.is-success { color: var(--rec-success-text); }

.vol-sub {
  font-size: 11.5px;
  color: var(--color-secondary);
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

.order-card.tone-success {
  border-left-color: var(--color-success);
}

.order-card.tone-neutral {
  border-left-color: var(--color-secondary);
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
  grid-template-columns: repeat(4, minmax(0, 1fr));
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
  font-size: 12.5px;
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

.order-progress li.complete:not(:last-child)::after {
  background: linear-gradient(
    90deg,
    #10b981 0%,
    #34d399 28%,
    var(--color-info) 50%,
    #34d399 72%,
    #10b981 100%
  );
  background-size: 200% 100%;
  box-shadow: 0 0 8px rgba(16, 185, 129, 0.28);
  animation: logistics-flow-ltr 2.2s linear infinite;
}

.order-progress li.next:not(:last-child)::after {
  background: repeating-linear-gradient(
    90deg,
    color-mix(in srgb, var(--rec-brand) 68%, transparent) 0 8px,
    transparent 8px 16px
  );
  background-size: 16px 100%;
  animation: logistics-dash-ltr 0.95s linear infinite;
}

.progress-node {
  position: relative;
  z-index: 1;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--color-border);
  color: var(--color-on-primary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.order-progress li.complete .progress-node {
  background: #059669;
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16);
}

.order-progress li.next .progress-node {
  background: var(--rec-brand-soft);
  border: 2px solid var(--rec-brand);
  animation: logistics-pulse 1.9s ease-out infinite;
}

/* Strictly left-to-right flow: on 200% width background, 200% -> 0% shifts pixels from -2W to 0 (+2W rightward) */
@keyframes logistics-flow-ltr {
  0% { background-position: 200% 50%; }
  100% { background-position: 0% 50%; }
}

/* Strictly left-to-right dash advance: pixel offset 0 -> +16px moves rightward */
@keyframes logistics-dash-ltr {
  0% { background-position: 0 0; }
  100% { background-position: 16px 0; }
}

@keyframes logistics-pulse {
  0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-link) calc(0.42 * 100%), transparent); }
  70% { box-shadow: 0 0 0 8px color-mix(in srgb, var(--color-link) calc(0 * 100%), transparent); }
  100% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-link) calc(0 * 100%), transparent); }
}

@media (prefers-reduced-motion: reduce) {
  .order-progress li.complete:not(:last-child)::after,
  .order-progress li.next:not(:last-child)::after,
  .order-progress li.next .progress-node {
    animation: none;
  }
}

.progress-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-secondary);
}

.order-progress li.next .progress-dot {
  background: var(--rec-brand);
}

.progress-copy strong {
  display: block;
  color: var(--rec-text);
  font-size: 12.5px;
}

.progress-copy small {
  display: block;
  color: var(--rec-text-muted);
  font-size: 11.5px;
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
  font-size: 11.5px;
  color: var(--rec-text-muted);
  background: var(--rec-subtle);
  padding: 2px 8px;
  border-radius: 5px;
}

.qty-chip {
  font-size: 12px;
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
  font-size: 12.5px;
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
  font-size: 12.5px;
}

.logistics-entry span {
  display: block;
  font-size: 11.5px;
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
  font-size: 12.5px;
  color: var(--rec-danger-text);
}

/* Generic Record Table */
.table-card {
  overflow: hidden;
}

.table-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--rec-border);
  background: var(--rec-canvas);
}

.table-card-head h2 {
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
  font-size: 11.5px;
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
  font-size: 13px;
}

.records-table thead th {
  text-align: left;
  padding: 11px 16px;
  background: var(--color-table-header);
  color: var(--rec-text-secondary);
  font-weight: 600;
  font-size: 12px;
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
  font-size: 12.5px;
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
  font-size: 12px;
}

.action-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: var(--rec-radius-sm);
  border: 1px solid var(--rec-brand-border);
  background: var(--rec-brand-soft);
  color: var(--rec-brand);
  font-size: 12px;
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
  font-size: 12px;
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
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

.muted-small {
  font-size: 12px;
  color: var(--rec-text-muted);
  margin: 0;
}

@media (max-width: 960px) {
  .v2-volume-grid,
  .order-progress,
  .logistics-entry {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .records-page {
    padding: 14px 14px 36px;
  }

  .input-box {
    min-width: 100%;
    flex: 1 1 100%;
  }

  .order-progress,
  .logistics-entry {
    grid-template-columns: 1fr;
  }
}
</style>
