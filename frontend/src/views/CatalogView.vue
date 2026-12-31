<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AppShell from '../layouts/AppShell.vue'
import { catalogClient } from '../services/catalog'
import { catalogHref, catalogId, catalogParams, parseCatalogQuery } from '../features/catalog/catalog-query'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import ProductFilters from '../features/catalog/components/ProductFilters.vue'
import ProductCard from '../features/catalog/components/ProductCard.vue'
import MotionModal from '../components/ui/MotionModal.vue'
import CountUpNumber from '../components/ui/CountUpNumber.vue'
import ProductQuickPreview from '../features/catalog/components/ProductQuickPreview.vue'
import ProductDetail from '../features/catalog/components/ProductDetail.vue'
import CatalogCopilot from '../features/catalog/components/CatalogCopilot.vue'
import { catalogContext } from '../features/catalog/context-store'
import { storefrontUi } from '../features/catalog/ui-actions'
import { planId } from '../features/catalog/selection-plans'
import CatalogPagination from '../features/catalog/components/CatalogPagination.vue'
import { comparisonHref, loadSelection, parseComparisonIds, selection } from '../features/catalog/selection-store'
import { prioritized, requirementsForQuery } from '../features/catalog/requirement-selection'
import { prepareCatalogManual } from '../platform'
import '../features/catalog/catalog.css'
import '../features/catalog/selection.css'
import '../features/catalog/management.css'

const ProductComparison = defineAsyncComponent(() => import('../features/catalog/components/ProductComparison.vue'))
const CompareOverflowModal = defineAsyncComponent(() => import('../features/catalog/components/CompareOverflowModal.vue'))
const SelectionList = defineAsyncComponent(() => import('../features/catalog/components/SelectionList.vue'))
const SelectionPlanDetail = defineAsyncComponent(() => import('../features/catalog/components/SelectionPlanDetail.vue'))
const CatalogAdminView = defineAsyncComponent(() => import('./CatalogAdminView.vue'))
const AccountAdminView = defineAsyncComponent(() => import('./AccountAdminView.vue'))
const AdminOverview = defineAsyncComponent(() => import('./AdminOverview.vue'))
const AdminProposals = defineAsyncComponent(() => import('./AdminProposals.vue'))
const WorkbenchRecords = defineAsyncComponent(() => import('./WorkbenchRecords.vue'))

const props = defineProps<{ hashRoute: string }>()
const workspace = ref<InstanceType<typeof AppShell>>()
const assistant = ref<InstanceType<typeof CatalogCopilot>>()
const previewId = ref<string | null>(null)
const dockPulse = ref(false)
let dockPulseTimer: ReturnType<typeof setTimeout> | undefined

watch(
  () => selection.compareIds.join(','),
  (next, prev) => {
    if (!next || next === prev) return
    dockPulse.value = false
    if (dockPulseTimer) clearTimeout(dockPulseTimer)
    requestAnimationFrame(() => {
      dockPulse.value = true
      dockPulseTimer = setTimeout(() => {
        dockPulse.value = false
      }, 260)
    })
  },
)
onBeforeUnmount(() => {
  if (dockPulseTimer) clearTimeout(dockPulseTimer)
})
const modelLabels = ref<Record<string, string>>({})
const gridDensity = ref<'comfortable' | 'compact'>('comfortable')

let questionSku: string | undefined
function openModelManual(skuId: string, model: string, brand?: string) {
  prepareCatalogManual(skuId, model, brand)
  catalogContext.follow()
  assistant.value?.backFromSource()
  workspace.value?.revealCopilot()
}
let consultComparison: string | undefined
function askSelection(ids: string[]) {
  consultComparison = comparisonHref(ids).slice(1)
  window.location.hash = consultComparison
}
function askProduct(skuId: string) {
  questionSku = skuId
  window.location.hash = `/catalog/sku/${encodeURIComponent(skuId)}${search.value ? '?' + search.value : ''}`
}

onMounted(() => loadSelection())
watch(() => storefrontUi.navigationVersion, () => workspace.value?.revealMain())

const route = computed(() => {
  const separator = props.hashRoute.indexOf('?')
  const path = separator < 0 ? props.hashRoute : props.hashRoute.slice(0, separator)
  const search = separator < 0 ? '' : props.hashRoute.slice(separator + 1)
  try {
    if (path === '/admin/proposals') {
      if (search) throw new Error('商品提案地址不接受查询参数。')
      return { kind: 'proposals', query: null, id: null, ids: [], error: '' }
    }
    if (path === '/orders') {
      const params = new URLSearchParams(search)
      const order = params.get('order')
      if ([...params.keys()].some(key => key !== 'order') || params.getAll('order').length > 1 || order !== null && !/^[A-Za-z0-9_-]{1,50}$/.test(order)) throw new Error('本人订单地址无效。')
      return { kind: 'orders', query: null, id: order, ids: [], error: '' }
    }
    if (path === '/admin/accounts') {
      if (search) throw new Error('账号管理地址不能携带查询参数。')
      return { kind: 'accounts', query: null, id: null, ids: [], error: '' }
    }
    if (path === '/account') {
      if (search) throw new Error('账号中心地址不能携带查询参数。')
      return { kind: 'accounts', query: null, id: null, ids: [], error: '' }
    }
    if (['/admin/express', '/admin/users', '/admin/products'].includes(path)) {
      if (search) throw new Error('管理列表地址不接受查询参数。')
      return { kind: path.slice('/admin/'.length), query: null, id: null, ids: [], error: '' }
    }
    if (path === '/admin') {
      if (search) throw new Error('管理后台地址不接受查询参数。')
      return { kind: 'administration', query: null, id: null, ids: [], error: '' }
    }
    if (path === '/catalog/manage') {
      const params = new URLSearchParams(search)
      const id = params.get('sku_id')
      if ([...params.keys()].some(key => key !== 'sku_id') || params.getAll('sku_id').length > 1 || id !== null && !catalogId.test(id)) throw new Error('商品管理地址无效。')
      return { kind: 'management', query: null, id, ids: [], error: '' }
    }
    if (path === '/catalog/compare') return { kind: 'comparison', query: parseCatalogQuery(new URLSearchParams()), id: null, ids: parseComparisonIds(new URLSearchParams(search)), error: '' }
    if (path === '/catalog/selection') {
      if (search) {
        const params = new URLSearchParams(search)
        const id = params.get('plan')
        if (params.size !== 1 || !id || !planId.test(id)) throw new Error('选型方案地址无效。')
        return { kind: 'plan', query: null, id, ids: [], error: '' }
      }
      return { kind: 'selection', query: null, id: null, ids: [], error: '' }
    }
    const query = parseCatalogQuery(new URLSearchParams(search))
    const id = path.startsWith('/catalog/sku/') ? decodeURIComponent(path.slice('/catalog/sku/'.length)) : null
    if (id !== null && !catalogId.test(id) || id === null && path !== '/catalog') throw new Error('商品目录地址无效。')
    return { kind: id ? 'product' : 'catalog', query, id, ids: [], error: '' }
  } catch (failure) { return { kind: 'invalid', query: null, id: null, ids: [], error: failure instanceof Error ? failure.message : '目录地址无效。' } }
})

const listKey = computed(() => route.value.kind === 'catalog' && route.value.query ? catalogParams(route.value.query).toString() : null)
watch(route, value => {
  previewId.value = null
  if (value.kind === 'comparison') selection.compareIds = [...value.ids]
  if (value.kind === 'comparison' && value.ids.length >= 2) catalogContext.navigateComparison(value.ids)
  else if (value.kind === 'comparison' && value.ids.length === 1) catalogContext.navigate(value.ids[0] ?? null, value.query)
  else catalogContext.navigate(value.kind === 'product' || value.kind === 'management' ? value.id : null, value.query)
  if ((questionSku && value.kind === 'product' && value.id === questionSku) || (value.kind === 'comparison' && consultComparison === props.hashRoute)) {
    questionSku = undefined
    catalogContext.follow()
    void nextTick(() => { assistant.value?.backFromSource(); workspace.value?.revealCopilot() })
  }
  consultComparison = undefined
}, { immediate: true })

const categories = useCatalogRead(signal => catalogClient.metadata(route.value.query?.domain, signal), () => listKey.value === null ? null : `categories:${route.value.query?.domain ?? ''}`)
const summaryIds = computed(() => {
  const record = route.value.query && requirementsForQuery(route.value.query)
  if (!record) return []
  return [...new Set(prioritized(record.items).flatMap(item => item.priority !== 'review' && item.condition ? [item.condition.attribute_id] : []))].slice(0, 3)
})
const summaryAttributes = computed(() => {
  const attributes = categories.data.value?.items.find(category => category.id === route.value.query?.category_id)?.attributes ?? []
  return summaryIds.value.flatMap(id => attributes.filter(attribute => attribute.id === id))
})
const page = useCatalogRead(signal => catalogClient.list(route.value.query!, signal, summaryIds.value), () => listKey.value === null ? null : JSON.stringify([listKey.value, summaryIds.value]))
watch(() => page.data.value, value => {
  const labels: Record<string, string> = {}
  for (const id of selection.compareIds) if (modelLabels.value[id]) labels[id] = modelLabels.value[id]!
  for (const item of value?.items ?? []) labels[item.sku_id] = item.model_code
  modelLabels.value = labels
})
const search = computed(() => route.value.query ? catalogParams(route.value.query).toString() : '')
function pageLink(offset: number) { return route.value.query ? catalogHref({ ...route.value.query, offset }) : '#/catalog' }

const previewItems = computed(() => page.data.value?.items ?? [])
const previewIndex = computed(() => previewId.value ? previewItems.value.findIndex(item => item.sku_id === previewId.value) : -1)
const hasPrevPreview = computed(() => previewIndex.value > 0)
const hasNextPreview = computed(() => previewIndex.value >= 0 && previewIndex.value < previewItems.value.length - 1)
const previewPositionLabel = computed(() => previewIndex.value >= 0 && previewItems.value.length > 1 ? `${previewIndex.value + 1} / ${previewItems.value.length}` : '')
function stepPreview(delta: -1 | 1) {
  const target = previewItems.value[previewIndex.value + delta]
  if (target) previewId.value = target.sku_id
}
</script>

<template>
  <AppShell ref="workspace" :variant="['management', 'administration', 'express', 'users', 'products', 'proposals'].includes(route.kind) || route.kind === 'accounts' && props.hashRoute.split('?')[0] === '/admin/accounts' ? 'admin' : 'catalog'" :content-width="['catalog', 'comparison', 'management', 'administration', 'accounts', 'express', 'users', 'products', 'orders', 'proposals'].includes(route.kind) ? 'fluid' : 'standard'">
    <template #copilot="{ close }">
      <section v-if="['administration', 'accounts', 'express', 'users', 'products', 'orders', 'proposals'].includes(route.kind)" class="catalog-management-form">
        <h2 id="catalog-copilot-heading">{{ route.kind === 'orders' ? '订单只读视图' : '受控商品提案' }}</h2>
        <p>台账不送入模型。商品标签提案需要独立权限、功能开关和人工确认；订单、客户和物流写入尚未开放。</p>
        <button class="button secondary" type="button" @click="close">收起助手</button>
      </section>
      <CatalogCopilot v-else ref="assistant" @close="close" />
    </template>

    <p v-if="selection.notice" class="catalog-reading-note" role="status">{{ selection.notice }}</p>
    <section v-if="route.error" class="catalog-read-state" role="status">
      <h1>目录地址待核对</h1>
      <p>{{ route.error }}</p>
      <a class="button secondary" href="#/catalog">清空地址条件</a>
    </section>

    <AccountAdminView v-else-if="route.kind === 'accounts'" :administration="props.hashRoute.split('?')[0] === '/admin/accounts'" />
    <CatalogAdminView v-else-if="route.kind === 'management'" :key="route.id ?? 'create'" :sku-id="route.id" />
    <AdminOverview v-else-if="route.kind === 'administration'" />
    <AdminProposals v-else-if="route.kind === 'proposals'" />
    <WorkbenchRecords v-else-if="route.kind === 'express' || route.kind === 'users' || route.kind === 'products'" :key="route.kind" :kind="route.kind" />
    <WorkbenchRecords v-else-if="route.kind === 'orders'" :key="route.id ?? 'orders'" :kind="route.id ? 'logistics' : 'orders'" :order-id="route.id ?? undefined" />
    <ProductComparison v-else-if="route.kind === 'comparison'" :ids="route.ids" />
    <SelectionList v-else-if="route.kind === 'selection'" @consult="askSelection" />
    <SelectionPlanDetail v-else-if="route.kind === 'plan' && route.id" :key="route.id" :id="route.id" />
    <ProductDetail v-else-if="route.id" :key="route.id" :sku-id="route.id" :back-href="`#/catalog${search ? '?' + search : ''}`" @manual="openModelManual" />

    <template v-else-if="route.query">
      <div class="catalog-page-main" :class="{ 'has-compare-dock': selection.compareIds.length > 0 }">
        <header class="catalog-hero-header">
          <div class="hero-copy">
            <h1>商品目录</h1>
            <p>查找商品、核对规格，再咨询使用问题或比较差异。未登记的参数会明确标注。</p>
          </div>
          <div class="hero-metrics">
            <div class="hero-stat-pill">
              <span class="stat-dot" aria-hidden="true"></span>
              <span>确定性查询</span>
              <strong v-if="categories.data.value"><CountUpNumber :value="categories.data.value.total" /> 款型号</strong>
            </div>
          </div>
        </header>

        <div v-if="categories.error.value" class="catalog-read-state" role="status">
          <p>筛选元信息暂不可读：{{ categories.error.value.message }}</p>
          <button type="button" class="button secondary" @click="categories.refresh">重新读取类目</button>
        </div>

        <ProductFilters
          :query="route.query"
          :categories="categories.data.value?.items ?? []"
          :metadata="categories.data.value"
          :metadata-ready="categories.data.value !== null"
        />

        <div
          v-if="page.loading.value"
          class="catalog-loading-grid"
          :class="{ 'is-compact': gridDensity === 'compact' }"
          role="status"
          aria-label="正在读取商品目录"
        >
          <div v-for="number in 6" :key="number" class="skeleton-card">
            <div class="sk-stage shimmer"></div>
            <div class="sk-body">
              <div class="sk-line sk-short shimmer"></div>
              <div class="sk-line sk-title shimmer"></div>
              <div class="sk-line shimmer"></div>
              <div class="sk-line shimmer"></div>
              <div class="sk-line sk-spec shimmer"></div>
            </div>
            <div class="sk-footer">
              <div class="sk-btn shimmer"></div>
              <div class="sk-btn sk-btn-wide shimmer"></div>
            </div>
          </div>
        </div>

        <section v-else-if="page.error.value" class="catalog-read-state" role="status">
          <h2>{{ page.error.value.code === 'CATALOG_SCHEMA_UNAVAILABLE' ? '商品目录尚未准备' : '商品目录暂不可读取' }}</h2>
          <p>{{ page.error.value.message }}</p>
          <p class="catalog-reading-note">不会使用布局演示数据替代失败的请求。</p>
          <button type="button" class="button secondary" @click="page.refresh">重新读取</button>
        </section>

        <template v-else-if="page.data.value">
          <div class="result-bar">
            <div class="result-summary">
              <span>共匹配</span>
              <strong>{{ page.data.value.total }}</strong>
              <span>个目录型号</span>
            </div>
            <div class="result-bar-actions">
              <div class="density-switch" role="group" aria-label="切换卡片排列密度">
                <button
                  type="button"
                  :class="{ active: gridDensity === 'comfortable' }"
                  :aria-pressed="gridDensity === 'comfortable'"
                  @click="gridDensity = 'comfortable'"
                >
                  舒适 3 列
                </button>
                <button
                  type="button"
                  :class="{ active: gridDensity === 'compact' }"
                  :aria-pressed="gridDensity === 'compact'"
                  @click="gridDensity = 'compact'"
                >
                  紧凑 4 列
                </button>
              </div>
              <button type="button" class="text-link" @click="page.refresh">刷新结果</button>
              <a class="text-link" href="#/catalog">重置全部筛选</a>
            </div>
          </div>

          <section
            v-if="page.data.value.items.length"
            class="catalog-product-grid"
            :class="{ 'is-compact': gridDensity === 'compact' }"
            aria-label="商品目录列表"
          >
            <ProductCard
              v-for="sku in page.data.value.items"
              :key="sku.sku_id"
              :sku="sku"
              :search="search"
              :priority="summaryAttributes"
              @ask="askProduct"
              @preview="previewId = $event"
            />
          </section>

          <section v-else class="catalog-empty-card">
            <div class="empty-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/><path d="M8 11h6"/></svg>
            </div>
            <h2>{{ page.data.value.total && route.query.offset >= page.data.value.total ? '当前页没有结果' : '没有符合当前条件的商品型号' }}</h2>
            <p>未知规格不会被当作确定值匹配；可清空或放宽筛选范围。</p>
            <div class="empty-actions">
              <a v-if="route.query.offset > 0" class="button secondary" :href="pageLink(0)">返回第一页并保留筛选</a>
              <a class="button secondary" href="#/catalog">清空筛选</a>
            </div>
          </section>

          <CatalogPagination :query="route.query" :total="page.data.value.total" :returned="page.data.value.items.length" />
        </template>

        <Transition name="compare-dock">
          <aside v-if="selection.compareIds.length" class="compare-dock" :class="{ 'is-pulsing': dockPulse }" aria-label="已选对比型号">
            <span class="dock-count">已选对比 {{ selection.compareIds.length }}/4</span>
            <TransitionGroup name="dock-chip" tag="div" class="dock-chips">
              <button
                v-for="id in selection.compareIds"
                :key="id"
                type="button"
                class="dock-chip"
                :aria-label="`移出对比：${modelLabels[id] ?? id}`"
                @click="selection.compareIds = selection.compareIds.filter(value => value !== id)"
              >
                <span>{{ modelLabels[id] ?? id }}</span>
                <span class="dock-chip-x" aria-hidden="true">×</span>
              </button>
            </TransitionGroup>
            <div class="dock-actions">
              <button class="dock-clear" type="button" @click="selection.compareIds = []">清空</button>
              <a class="dock-primary" :href="comparisonHref()">{{ selection.compareIds.length >= 2 ? '立即对比 →' : '查看单品对比 →' }}</a>
            </div>
          </aside>
        </Transition>

        <MotionModal :open="!!previewId" size="preview" labelled-by="catalog-preview-heading" @close="previewId = null">
          <ProductQuickPreview
            v-if="previewId"
            :key="previewId"
            :sku-id="previewId"
            :detail-href="`#/catalog/sku/${encodeURIComponent(previewId)}${search ? '?' + search : ''}`"
            :has-prev="hasPrevPreview"
            :has-next="hasNextPreview"
            :position-label="previewPositionLabel"
            @close="previewId = null"
            @ask="askProduct"
            @step="stepPreview"
          />
        </MotionModal>
      </div>
    </template>
  </AppShell>
  <CompareOverflowModal />
</template>

<style scoped>
.catalog-page-main {
  max-width: 1280px;
  width: 100%;
  margin: 0 auto;
  padding: 8px 4px 32px;
  display: grid;
  gap: 18px;
}
.catalog-page-main.has-compare-dock {
  padding-bottom: 104px;
}

.catalog-hero-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 18px 22px;
  border-radius: 16px;
  border: 1px solid var(--color-border);
  background:
    radial-gradient(circle at 94% 16%, color-mix(in srgb, var(--color-primary) 6%, transparent), transparent 44%),
    var(--color-surface);
  box-shadow: var(--shadow-card);
}
.hero-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.hero-eyebrow {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--color-primary);
  text-transform: uppercase;
}
.catalog-hero-header h1 {
  margin: 0;
  font-size: 23px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text);
}
.catalog-hero-header p {
  margin: 0;
  font-size: 13px;
  color: var(--color-secondary);
}
.hero-stat-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 13px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  font-size: 12.5px;
  color: var(--color-secondary);
}
.hero-stat-pill strong {
  color: var(--color-primary);
  font-variant-numeric: tabular-nums;
}
.stat-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-success);
  box-shadow: 0 0 0 3px var(--color-success-bg);
}

.result-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  font-size: 13px;
  color: var(--color-secondary);
}
.result-summary {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
}
.result-summary strong {
  font-size: 15px;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
.result-bar-actions {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.density-switch {
  display: inline-flex;
  padding: 2px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: visible;
  background: var(--color-surface-subtle);
}
.density-switch button {
  border: 0;
  background: transparent;
  padding: 4px 11px;
  border-radius: 7px;
  font-size: 12px;
  color: var(--color-secondary);
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.density-switch button:hover:not(.active):not(:disabled) {
  background: var(--color-surface-hover);
  color: var(--color-text);
}
.density-switch button.active {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: var(--shadow-btn-secondary);
}
.text-link {
  border: 0;
  background: none;
  padding: 3px 6px;
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
}
.text-link:hover {
  color: var(--color-primary);
}

.catalog-product-grid,
.catalog-loading-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.catalog-product-grid.is-compact,
.catalog-loading-grid.is-compact {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.skeleton-card {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-height: 368px;
}
.sk-stage { height: 176px; }
.sk-body { padding: 15px 16px 14px; display: flex; flex-direction: column; gap: 10px; }
.sk-line { height: 12px; border-radius: 6px; }
.sk-short { width: 42%; }
.sk-title { height: 18px; width: 78%; }
.sk-spec { width: 64%; }
.sk-footer {
  min-height: 52px;
  padding: 10px 14px 12px;
  margin-top: auto;
  border-top: 1px solid var(--color-surface-subtle);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sk-btn { height: 28px; width: 68px; border-radius: 8px; }
.sk-btn-wide { width: 88px; }
.shimmer {
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}

.catalog-empty-card {
  background: var(--color-surface);
  border: 1px dashed var(--color-border-strong);
  border-radius: 16px;
  padding: 44px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.empty-icon {
  width: 48px;
  height: 48px;
  border-radius: 14px;
  display: grid;
  place-items: center;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.catalog-empty-card h2 {
  margin: 0;
  font-size: 16px;
  color: var(--color-text);
}
.catalog-empty-card p {
  margin: 0;
  font-size: 13px;
  color: var(--color-secondary);
}
.empty-actions {
  display: flex;
  gap: 10px;
  margin-top: 6px;
}

.compare-dock-enter-active, .compare-dock-leave-active {
  transition: translate var(--duration-panel) var(--ease-panel), opacity var(--duration-micro);
}
.compare-dock-enter-from, .compare-dock-leave-to { translate: 0 12px; opacity: 0; }
.compare-dock {
  position: fixed;
  left: 50%;
  bottom: calc(20px + env(safe-area-inset-bottom));
  transform: translateX(-50%);
  z-index: 45;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  width: max-content;
  max-width: calc(100vw - 24px);
  padding: 10px 14px 10px 16px;
  border-radius: var(--radius-panel);
  border: 1px solid var(--color-primary-border);
  background: var(--color-surface-glass);
  color: var(--color-text);
  backdrop-filter: blur(12px);
  box-shadow: var(--shadow-floating), var(--rim-light);
  transition: transform 0.24s var(--ease-panel), box-shadow 0.24s var(--ease-panel);
}
.compare-dock.is-pulsing {
  transform: translateX(-50%) scale(1.024);
  box-shadow: var(--shadow-floating), 0 0 0 2px color-mix(in srgb, var(--color-primary) 24%, transparent);
}
.dock-chip-enter-active,
.dock-chip-leave-active {
  transition: transform 0.22s var(--ease-panel), opacity 0.18s var(--ease-panel);
}
.dock-chip-move {
  transition: transform 0.22s var(--ease-panel);
}
.dock-chip-enter-from,
.dock-chip-leave-to {
  opacity: 0;
  transform: scale(0.84);
}
@media (prefers-reduced-motion: reduce) {
  .compare-dock,
  .compare-dock.is-pulsing,
  .dock-chip-enter-active,
  .dock-chip-leave-active,
  .dock-chip-move {
    transition: none;
  }
  .compare-dock.is-pulsing {
    transform: translateX(-50%);
  }
}
.dock-count {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.dock-chips {
  min-width: 0;
  overflow-x: auto;
  display: flex;
  align-items: center;
  gap: 6px;
  overscroll-behavior-x: contain;
  -webkit-overflow-scrolling: touch;
  mask-image: linear-gradient(to right, #000 0, #000 calc(100% - 18px), transparent 100%);
  -webkit-mask-image: linear-gradient(to right, #000 0, #000 calc(100% - 18px), transparent 100%);
  padding-right: 16px;
}
@media (max-width: 768px) {
  .compare-dock,
  .compare-dock.is-pulsing {
    left: 10px;
    right: 10px;
    bottom: calc(10px + env(safe-area-inset-bottom));
    transform: none;
    width: auto;
    max-width: none;
    padding: 10px 12px;
    gap: 8px;
    flex-direction: column;
    align-items: stretch;
  }
  .dock-chips {
    width: 100%;
  }
  .dock-actions {
    width: 100%;
    display: flex;
    justify-content: flex-end;
    gap: 8px;
  }
  .dock-actions > * {
    flex: 1 1 auto;
    justify-content: center;
  }
}
.dock-chip {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--color-primary) 35%, transparent);
  background: var(--color-selected);
  color: var(--color-text);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.dock-chip > span:first-child {
  max-width: min(160px, 52vw);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dock-chip:hover {
  background: var(--color-primary-halo);
}
.dock-chip-x {
  opacity: 0.75;
}
.dock-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.dock-clear {
  border: 0;
  background: none;
  padding: 4px 8px;
  color: var(--color-secondary);
  font-size: 12px;
  cursor: pointer;
}
.dock-clear:hover {
  color: var(--color-text);
}
.dock-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  padding: 0 14px;
  border-radius: 999px;
  border: 0;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 12.5px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
}
.dock-primary:hover:not(:disabled) {
  background: var(--color-primary-hover);
}
.dock-primary:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

@media (max-width: 1180px) {
  .catalog-product-grid.is-compact,
  .catalog-loading-grid.is-compact {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 1020px) {
  .catalog-product-grid,
  .catalog-loading-grid,
  .catalog-product-grid.is-compact,
  .catalog-loading-grid.is-compact {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .density-switch {
    display: none;
  }
}
@media (max-width: 680px) {
  .catalog-product-grid,
  .catalog-loading-grid,
  .catalog-product-grid.is-compact,
  .catalog-loading-grid.is-compact {
    grid-template-columns: 1fr;
  }
  .compare-dock {
    width: auto;
    border-radius: 16px;
    left: 12px;
    right: 12px;
    transform: none;
    max-width: none;
    max-height: 40dvh;
    overflow: auto;
    justify-content: space-between;
  }
  .dock-chips { order: 2; width: 100%; }
  .dock-chip, .dock-actions > * { min-height: 44px; }
}
</style>
