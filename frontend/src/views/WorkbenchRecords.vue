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
const draft = ref(props.orderId ?? '')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const notice = ref('')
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

const recordCountHint = computed(() => {
  if (page.loading.value) return '正在读取记录…'
  if (!page.data.value) return ''
  if (props.kind === 'orders') return `当前展示 ${orderGroups.value.length} 笔订单`
  return `当前展示 ${page.data.value.items.length} 条记录`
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
    notice.value = `订单编号 ${id} 已复制。`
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
        <p class="view-subtitle">只读记录 · 按稳定编号顺序分页 · 翻页期间记录可能变化</p>
      </div>
      <div class="inline-actions">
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
      <details v-if="kind === 'users'" class="scope-note">
        <summary>数据口径说明</summary>
        <p>这里是交易库业务客户，不是网站登录账号。现有源表仅登记客户编号；不提供姓名、电话、地址或冻结状态。</p>
      </details>

      <details v-else-if="kind === 'express' || kind === 'logistics' || kind === 'orders'" class="scope-note">
        <summary>数据口径说明</summary>
        <p>物流属于订单关联，不能证明某件商品被分配到特定包裹；类别为空不代表运输异常。未登记实时快递轨迹。时间保留源库含义，不推断时区。</p>
      </details>

      <section v-if="kind !== 'logistics'" class="rec-panel filter-bar">
        <form class="filter-form" @submit.prevent="filter">
          <label class="filter-label" :for="`exact-id-${kind}`">
            完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号
          </label>
          <div class="input-box">
            <input
              :id="`exact-id-${kind}`"
              v-model="draft"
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
          <section class="v2-volume-grid" aria-label="当前页订单概览">
            <div class="v2-volume-card">
              <span>本页订单数</span>
              <strong>{{ orderVolume.totalOrders }}</strong>
            </div>
            <div class="v2-volume-card">
              <span>订单行明细</span>
              <strong>{{ orderVolume.totalLines }}</strong>
            </div>
            <div class="v2-volume-card">
              <span>已关联物流</span>
              <strong>{{ orderVolume.withLogistics }}</strong>
            </div>
            <div class="v2-volume-card">
              <span>已签收记录</span>
              <strong>{{ orderVolume.signed }}</strong>
            </div>
          </section>

          <div class="order-card-list">
            <article v-for="group in orderGroups" :key="group.id" class="order-card">
              <header class="order-card-head">
                <div class="order-head-left">
                  <span class="order-id-code">{{ group.id }}</span>
                  <button type="button" class="rec-btn rec-btn-sm" @click="copyOrder(group.id)">复制订单编号</button>
                  <span class="muted-small mono">{{ group.items[0]?.values[5] ?? '时间未登记' }}</span>
                </div>
                <span class="rec-badge" :class="orderStatusTone(group.items[0]?.values[4])">
                  {{ group.items[0]?.values[4] ?? '状态未登记' }}
                </span>
              </header>

              <ol class="order-progress" aria-label="订单履约信息节点">
                <li v-for="stage in fulfillmentStages(group)" :key="stage.label" :class="stage.state">
                  <span class="progress-dot" aria-hidden="true"></span>
                  <span>
                    <strong>{{ stage.label }}</strong>
                    <small>{{ stage.detail }}</small>
                  </span>
                </li>
              </ol>

              <div class="order-lines">
                <div v-for="item in group.items" :key="item.reference" class="order-line">
                  <strong>{{ item.values[2] ?? '商品名称未登记' }}</strong>
                  <div class="order-line-meta">
                    <span class="mono">订单行 {{ item.values[1] ?? '未登记' }}</span>
                    <span>数量 <strong>{{ item.values[3] ?? '未登记' }}</strong></span>
                  </div>
                </div>
              </div>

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
                      <strong class="mono">{{ entry.values[3] ?? '未登记' }}</strong>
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

      <div class="pagination-bar">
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
[hidden] {
  display: none !important;
}

.records-page {
  --rec-canvas: #f8fafc;
  --rec-surface: #ffffff;
  --rec-subtle: #f1f5f9;
  --rec-hover: #f8fafc;
  --rec-brand: #2563eb;
  --rec-brand-hover: #1d4ed8;
  --rec-brand-soft: #eff6ff;
  --rec-brand-border: #bfdbfe;
  --rec-text: #0f172a;
  --rec-text-secondary: #475569;
  --rec-text-muted: #64748b;
  --rec-border: rgba(15, 23, 42, 0.09);
  --rec-border-strong: #cbd5e1;
  --rec-success-bg: #ecfdf5;
  --rec-success-text: #047857;
  --rec-success-border: #a7f3d0;
  --rec-danger-bg: #fef2f2;
  --rec-danger-text: #b91c1c;
  --rec-danger-border: #fecaca;
  --rec-radius-lg: 12px;
  --rec-radius-md: 8px;
  --rec-radius-sm: 6px;
  --rec-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;

  max-width: 1220px;
  margin: 0 auto;
  padding: 20px 24px 48px;
  display: grid;
  gap: 16px;
  color: var(--rec-text);
  font-size: 14px;
  line-height: 1.5;
}

.rec-panel {
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-lg);
  box-shadow: none;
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
  display: inline-block;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--rec-brand);
  letter-spacing: 0.04em;
}

.view-header h1 {
  margin: 3px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: var(--rec-text);
}

.view-subtitle {
  margin: 0;
  font-size: 13.5px;
  color: var(--rec-text-secondary);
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
  box-shadow: none;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.rec-btn:hover:not(:disabled) {
  background: var(--rec-subtle);
  border-color: #94a3b8;
}

.rec-btn:focus-visible {
  outline: none;
  border-color: var(--rec-brand);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}

.rec-btn-primary {
  background: var(--rec-brand);
  border-color: var(--rec-brand);
  color: #ffffff;
}

.rec-btn-primary:hover:not(:disabled) {
  background: var(--rec-brand-hover);
  border-color: var(--rec-brand-hover);
}

.rec-btn-sm {
  height: 28px;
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
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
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
  border-radius: var(--rec-radius-md);
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  font-size: 12.5px;
  color: var(--rec-text-secondary);
}

.scope-note summary {
  cursor: pointer;
  font-weight: 600;
  color: var(--rec-text);
}

.scope-note p {
  margin: 6px 0 0;
}

/* Filter Bar & Single-layer Input Box */
.filter-bar {
  padding: 14px 16px;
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
  font-weight: 500;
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
  padding: 0 11px;
  min-width: 280px;
  flex: 0 1 360px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.input-box:focus-within {
  border-color: var(--rec-brand);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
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

/* Notice & Fallback States */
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
  padding: 14px 18px;
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-lg);
  display: grid;
  gap: 4px;
}

.v2-volume-card span {
  font-size: 12px;
  color: var(--rec-text-muted);
  font-weight: 500;
}

.v2-volume-card strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--rec-text);
  font-variant-numeric: tabular-nums;
}

.order-card-list {
  display: grid;
  gap: 14px;
}

.order-card {
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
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
}

.order-progress {
  list-style: none;
  margin: 0;
  padding: 12px 14px;
  background: var(--rec-canvas);
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-md);
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.order-progress li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 12.5px;
}

.progress-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  margin-top: 5px;
  flex-shrink: 0;
  background: #cbd5e1;
}

.order-progress li.complete .progress-dot {
  background: var(--rec-success-text);
}

.order-progress li.next .progress-dot {
  background: var(--rec-brand);
}

.order-progress li strong {
  display: block;
  color: var(--rec-text);
  font-size: 12.5px;
}

.order-progress li small {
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
  padding: 10px 13px;
  border: 1px solid var(--rec-border);
  border-radius: var(--rec-radius-md);
  background: var(--rec-surface);
  font-size: 13px;
}

.order-line strong {
  color: var(--rec-text);
  font-weight: 600;
}

.order-line-meta {
  display: flex;
  align-items: center;
  gap: 14px;
  color: var(--rec-text-secondary);
  font-size: 12.5px;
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

.order-card-foot p {
  margin: 0;
  font-size: 12.5px;
  color: var(--rec-text-secondary);
}

/* Inline Expanded Logistics */
.logistics-inline {
  padding: 13px 15px;
  border-radius: var(--rec-radius-md);
  background: var(--rec-brand-soft);
  border: 1px solid var(--rec-brand-border);
  display: grid;
  gap: 8px;
}

.logistics-entry {
  padding: 10px 12px;
  border-radius: var(--rec-radius-sm);
  background: var(--rec-surface);
  border: 1px solid var(--rec-border);
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  font-size: 12.5px;
}

.logistics-entry span {
  display: block;
  font-size: 11.5px;
  color: var(--rec-text-muted);
}

.logistics-entry strong {
  color: var(--rec-text);
  font-weight: 600;
}

.logistics-error {
  margin: 0;
  font-size: 12.5px;
  color: var(--rec-danger-text);
}

/* Generic Record Table */
.table-scroll {
  width: 100%;
  overflow-x: auto;
}

.records-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 640px;
  font-size: 13px;
}

.records-table thead th {
  text-align: left;
  padding: 11px 16px;
  background: var(--rec-canvas);
  color: var(--rec-text-secondary);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--rec-border);
  white-space: nowrap;
}

.records-table tbody td {
  padding: 12px 16px;
  border-bottom: 1px solid var(--rec-border);
  vertical-align: middle;
  color: var(--rec-text);
}

.records-table tbody tr:last-child td {
  border-bottom: 0;
}

.records-table tbody tr:hover {
  background: var(--rec-hover);
}

/* Pagination & Helpers */
.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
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
