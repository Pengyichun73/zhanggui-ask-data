<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { parseOrderLocation } from '../services/order-targets'
import { parseProposalTarget, proposalRoute } from '../services/navigation'
import OrderLocator from '../components/commerce/OrderLocator.vue'
import AppShell from '../layouts/AppShell.vue'
import { catalogClient } from '../services/catalog'
import { catalogHref, catalogId, catalogParams, parseCatalogQuery } from '../features/catalog/catalog-query'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import ProductFilters from '../features/catalog/components/ProductFilters.vue'
import ProductCard from '../features/catalog/components/ProductCard.vue'
import MotionModal from '../components/ui/MotionModal.vue'
import ProductQuickPreview from '../features/catalog/components/ProductQuickPreview.vue'
import ProductDetail from '../features/catalog/components/ProductDetail.vue'
import CatalogCopilot from '../features/catalog/components/CatalogCopilot.vue'
import { catalogTarget } from '../features/catalog/copilot-store'
import { catalogContext } from '../features/catalog/context-store'
import { storefrontUi } from '../features/catalog/ui-actions'
import { planId } from '../features/catalog/selection-plans'
import CatalogPagination from '../features/catalog/components/CatalogPagination.vue'
import { comparisonHref, loadSelection, parseComparisonIds, rememberCompareLabels, selection } from '../features/catalog/selection-store'
import { recordRecentEntity } from '../services/workspace-hub'
import { prioritized, requirementsForQuery } from '../features/catalog/requirement-selection'
import { prepareCatalogManual } from '../platform'
import { prefersReducedMotion, runSharedElementTransition } from '../services/motion'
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
const previewTransitionSku = ref<string | null>(null)
const previewTransitionSrc = ref<string | null>(null)
const catalogHeader = ref<HTMLElement>()
const gridDensity = ref<'comfortable' | 'compact'>('comfortable')
const initialEntryKey = ref<string | null>(null)
let hasCapturedInitialEntry = false
let initialEntryTimer: number | undefined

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

watch(catalogTarget, target => {
  if (target) void nextTick(() => workspace.value?.revealCopilot())
}, { immediate: true, flush: 'sync' })
onMounted(() => loadSelection())
watch(() => storefrontUi.navigationVersion, () => workspace.value?.revealMain())

const orderLocation = computed(() => parseOrderLocation(props.hashRoute))
const route = computed(() => {
  const separator = props.hashRoute.indexOf('?')
  const path = separator < 0 ? props.hashRoute : props.hashRoute.slice(0, separator)
  const search = separator < 0 ? '' : props.hashRoute.slice(separator + 1)
  try {
    if (path === proposalRoute) {
      return { kind: 'proposals', proposal: parseProposalTarget(search), query: null, id: null, ids: [], error: '' }
    }
    if (path === '/orders') {
      const location = orderLocation.value
      return { kind: 'orders', query: null, id: location.kind === 'logistics' ? location.order : null, ids: [], error: '' }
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
watch(listKey, (next, previous) => {
  if (previous === null || next === null) return
  void nextTick(() => {
    const main = catalogHeader.value?.closest('main')
    if (main) main.scrollTop = 0
  })
})
watch(route, value => {
  previewId.value = null
  previewTransitionSku.value = null
  previewTransitionSrc.value = null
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
const page = useCatalogRead(
  signal => catalogClient.list(route.value.query!, signal, summaryIds.value),
  () => listKey.value === null ? null : JSON.stringify([listKey.value, summaryIds.value]),
  { keepPreviousData: true },
)
watch(() => page.data.value, value => {
  if (!value || hasCapturedInitialEntry) return
  hasCapturedInitialEntry = true
  initialEntryKey.value = listKey.value
  initialEntryTimer = window.setTimeout(() => {
    initialEntryKey.value = null
    initialEntryTimer = undefined
  }, 720)
})
watch(() => page.data.value, value => {
  const labels: Record<string, string> = {}
  for (const item of value?.items ?? []) labels[item.sku_id] = item.model_code || item.name
  rememberCompareLabels(labels)
})
watch(previewId, id => {
  if (!id) return
  const match = page.data.value?.items.find(item => item.sku_id === id)
  if (match) {
    recordRecentEntity({
      kind: 'sku',
      id: match.sku_id,
      label: `${match.brand} ${match.model_code} · ${match.name}`,
      path: `/catalog/sku/${encodeURIComponent(match.sku_id)}`,
      subtitle: match.category_name,
    })
  }
})
onBeforeUnmount(() => window.clearTimeout(initialEntryTimer))
const search = computed(() => route.value.query ? catalogParams(route.value.query).toString() : '')
function pageLink(offset: number) { return route.value.query ? catalogHref({ ...route.value.query, offset }) : '#/catalog' }

let previewTrigger: HTMLElement | undefined
function visibleReadyPreviewImage(target: HTMLElement): HTMLImageElement | undefined {
  const card = target.closest<HTMLElement>('.sku-card')
  const image = card?.querySelector<HTMLImageElement>('img.card-photo.is-ready')
  if (!image || !image.complete || image.naturalWidth <= 0) return undefined
  const rect = image.getBoundingClientRect()
  return rect.width > 0 && rect.height > 0 ? image : undefined
}

function showPreview(id: string, target: HTMLElement) {
  previewTrigger = target
  const source = prefersReducedMotion() ? undefined : visibleReadyPreviewImage(target)
  previewTransitionSku.value = source ? id : null
  previewTransitionSrc.value = source?.currentSrc || source?.src || null
  if (!source) {
    previewId.value = id
    return
  }
  void nextTick(async () => {
    if (previewId.value || previewTransitionSku.value !== id) return
    await runSharedElementTransition(() => {
      if (route.value.kind === 'catalog' && previewTransitionSku.value === id) previewId.value = id
    })
  })
}

function canReturnToPreviewImage(): boolean {
  if (!previewId.value || previewTransitionSku.value !== previewId.value || !previewTransitionSrc.value) return false
  if (!previewTrigger?.isConnected || !previewTrigger.getClientRects().length) return false
  const source = visibleReadyPreviewImage(previewTrigger)
  if (!source || source.currentSrc !== previewTransitionSrc.value) return false
  const image = document.querySelector<HTMLImageElement>('dialog[open] .modal-gallery img.card-photo.is-ready')
  return !!image && image.complete && image.naturalWidth > 0 && image.currentSrc === previewTransitionSrc.value
}

function clearPreviewTransition() {
  previewTransitionSku.value = null
  previewTransitionSrc.value = null
}

function closePreview(options?: { transition?: boolean }) {
  const shouldTransition = options?.transition !== false && !prefersReducedMotion() && canReturnToPreviewImage()
  if (!shouldTransition) {
    previewId.value = null
    void nextTick(clearPreviewTransition)
    return
  }
  void runSharedElementTransition(() => { previewId.value = null }).finally(() => {
    if (!previewId.value) clearPreviewTransition()
  })
}
function restorePreviewFocus() {
  if (previewId.value || route.value.kind !== 'catalog' || document.querySelector('dialog[open]')) return
  const target = previewTrigger?.isConnected ? previewTrigger : catalogHeader.value
  target?.focus({ preventScroll: true })
  previewTrigger = undefined
}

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
  <AppShell ref="workspace" :assistant-available="['catalog', 'product', 'comparison', 'selection', 'plan'].includes(route.kind)" :variant="['management', 'administration', 'express', 'users', 'products', 'proposals'].includes(route.kind) || route.kind === 'accounts' && props.hashRoute.split('?')[0] === '/admin/accounts' ? 'admin' : 'catalog'" :content-width="['catalog', 'comparison', 'management', 'administration', 'accounts', 'express', 'users', 'products', 'orders', 'proposals'].includes(route.kind) ? 'fluid' : 'standard'">
    <template #copilot="{ close }">
      <CatalogCopilot ref="assistant" @close="close" />
    </template>

    <p v-if="selection.notice && !['management', 'administration', 'accounts', 'express', 'users', 'products', 'orders', 'proposals'].includes(route.kind)" class="catalog-reading-note" role="status">{{ selection.notice }}</p>
    <section v-if="route.error" class="catalog-read-state" role="status">
      <h1>访问地址待核对</h1>
      <p>{{ route.error }}</p>
      <a v-if="props.hashRoute.split('?')[0] === proposalRoute" class="button secondary" :href="'#' + proposalRoute">返回商品提案</a>
      <a v-else class="button secondary" href="#/catalog">清空地址条件</a>
    </section>

    <AccountAdminView v-else-if="route.kind === 'accounts'" :administration="props.hashRoute.split('?')[0] === '/admin/accounts'" />
    <CatalogAdminView v-else-if="route.kind === 'management'" :key="route.id ?? 'create'" :sku-id="route.id" />
    <AdminOverview v-else-if="route.kind === 'administration'" />
    <AdminProposals v-else-if="route.kind === 'proposals' && route.proposal" :target="route.proposal" />
    <WorkbenchRecords v-else-if="route.kind === 'express' || route.kind === 'users' || route.kind === 'products'" :key="route.kind" :kind="route.kind" />
    <OrderLocator v-else-if="route.kind === 'orders' && !['list', 'logistics'].includes(orderLocation.kind)"
      :key="props.hashRoute" :location="orderLocation" />
    <WorkbenchRecords v-else-if="route.kind === 'orders'" :key="props.hashRoute"
      :kind="orderLocation.kind === 'logistics' ? 'logistics' : 'orders'" :order-id="route.id ?? undefined" />
    <ProductComparison v-else-if="route.kind === 'comparison'" :ids="route.ids" />
    <SelectionList v-else-if="route.kind === 'selection'" @consult="askSelection" />
    <SelectionPlanDetail v-else-if="route.kind === 'plan' && route.id" :key="route.id" :id="route.id" />
    <ProductDetail v-else-if="route.id" :key="route.id" :sku-id="route.id" :back-href="`#/catalog${search ? '?' + search : ''}`" @manual="openModelManual" />

    <template v-else-if="route.query">
      <div class="catalog-page-main">
        <header ref="catalogHeader" class="catalog-hero-header" tabindex="-1">
          <div class="result-summary">
            <h1>商品目录</h1>
            <span v-if="page.data.value" aria-live="polite">匹配 <strong>{{ page.data.value.total }}</strong> 款</span>
            <span v-if="page.data.value && page.loading.value" class="result-updating" role="status">更新中…</span>
          </div>
          <div class="result-bar-actions">
            <div class="density-switch" role="group" aria-label="切换卡片排列密度">
              <button type="button" :aria-pressed="gridDensity === 'comfortable'" @click="gridDensity = 'comfortable'">常规</button>
              <button type="button" :aria-pressed="gridDensity === 'compact'" @click="gridDensity = 'compact'">紧凑</button>
            </div>
            <button v-if="page.data.value" type="button" class="text-link" :disabled="page.loading.value" @click="page.refresh">刷新结果</button>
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
          v-if="page.loading.value && !page.data.value"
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
          <div v-if="page.loading.value" class="catalog-refresh-bar" role="status" aria-label="正在更新筛选结果">
            <span class="catalog-refresh-bar__fill"></span>
          </div>
          <section
            v-if="page.data.value.items.length"
            class="catalog-product-grid"
            :class="{ 'is-compact': gridDensity === 'compact', 'is-refreshing': page.loading.value }"
            :aria-busy="page.loading.value"
            :inert="page.loading.value"
            aria-label="商品目录列表"
          >
            <ProductCard
              v-for="(sku, index) in page.data.value.items"
              :key="sku.sku_id"
              :sku="sku"
              :search="search"
              :priority="summaryAttributes"
              :preview-image-transition="!previewId && previewTransitionSku === sku.sku_id"
              :preview-image-src="previewTransitionSrc ?? undefined"
              :entrance-index="index"
              :animate-entrance="initialEntryKey === listKey"
              @ask="askProduct"
              @preview="showPreview"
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

          <CatalogPagination v-if="!page.loading.value" :query="route.query" :total="page.data.value.total" :returned="page.data.value.items.length" />
        </template>

        <MotionModal :open="!!previewId" size="preview" labelled-by="catalog-preview-heading" @close="closePreview" @closed="restorePreviewFocus">
          <ProductQuickPreview
            v-if="previewId"
            :sku-id="previewId"
            :detail-href="`#/catalog/sku/${encodeURIComponent(previewId)}${search ? '?' + search : ''}`"
            :has-prev="hasPrevPreview"
            :has-next="hasNextPreview"
            :position-label="previewPositionLabel"
            :transition-image="previewTransitionSku === previewId"
            :transition-image-src="previewTransitionSrc ?? undefined"
            @close="closePreview"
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
  container: catalog-results / inline-size;
  width: 100%;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  gap: 16px;
}
.catalog-hero-header, .result-summary, .result-bar-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  min-width: 0;
}
.catalog-hero-header { justify-content: space-between; }
.result-summary { color: var(--color-secondary); font-size: var(--font-table); align-items: baseline; }
.result-summary strong { color: var(--color-text); font-weight: 600; }
.density-switch {
  display: flex;
  padding: 3px;
  gap: 4px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  background: var(--color-surface);
}
.density-switch button, .text-link {
  min-height: 34px;
  padding: 4px 12px;
  border-radius: var(--radius-small);
  font-size: var(--font-table);
  color: var(--color-secondary);
}
.density-switch button:hover, .text-link:hover { background: var(--color-surface-subtle); }
.density-switch button[aria-pressed="true"] { background: var(--color-selected); color: var(--color-primary); font-weight: 600; }
.text-link { color: var(--color-primary); }
@media (pointer: coarse) {
  .density-switch button, .text-link { min-height: 44px; }
}

.catalog-product-grid, .catalog-loading-grid {
  display: grid;
  grid-template-columns: repeat(var(--columns, 1), minmax(0, 1fr));
  gap: 16px;
}
.is-compact { gap: 12px; }
@container catalog-results (min-width: 492px) {
  .is-compact { --columns: 2; }
}
@container catalog-results (min-width: 568px) {
  .catalog-page-main > :is(.catalog-product-grid, .catalog-loading-grid):not(.is-compact) { --columns: 2; }
}
@container catalog-results (min-width: 744px) {
  .is-compact { --columns: 3; }
}
@container catalog-results (min-width: 872px) {
  .catalog-page-main > :is(.catalog-product-grid, .catalog-loading-grid):not(.is-compact) { --columns: 3; }
}
@container catalog-results (min-width: 996px) {
  .is-compact { --columns: 4; }
}

.skeleton-card {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-height: 368px;
}
.sk-stage { width: 100%; aspect-ratio: 4 / 3; }
.is-compact .sk-stage { aspect-ratio: 16 / 10; }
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
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 6px;
}

.catalog-refresh-bar {
  position: relative;
  height: 3px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
  margin-bottom: -4px;
}
.catalog-refresh-bar__fill {
  position: absolute;
  inset: 0 auto 0 0;
  width: 36%;
  border-radius: inherit;
  background: var(--color-primary);
  animation: catalog-refresh-slide 1.1s var(--ease-panel) infinite;
}
@keyframes catalog-refresh-slide {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(340%); }
}
.result-updating {
  margin-left: 6px;
  font-size: var(--font-auxiliary);
  color: var(--color-primary);
  font-weight: 500;
}
.catalog-product-grid {
  transition: opacity var(--duration-micro) var(--ease-micro);
}
.catalog-product-grid.is-refreshing {
  opacity: 0.8;
  pointer-events: none;
}
@media (prefers-reduced-motion: reduce) {
  .catalog-refresh-bar__fill {
    animation: none;
    width: 100%;
    opacity: 0.45;
  }
}

</style>
