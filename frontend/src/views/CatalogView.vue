<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import WorkspaceLayout from '../layouts/WorkspaceLayout.vue'
import { catalogClient } from '../services/catalog'
import { catalogHref, catalogId, catalogParams, parseCatalogQuery } from '../features/catalog/catalog-query'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import ProductFilters from '../features/catalog/components/ProductFilters.vue'
import ProductCard from '../features/catalog/components/ProductCard.vue'
import ProductDetail from '../features/catalog/components/ProductDetail.vue'
import CatalogCopilot from '../features/catalog/components/CatalogCopilot.vue'
import { catalogContext } from '../features/catalog/context-store'
import { storefrontUi } from '../features/catalog/ui-actions'
import ProductComparison from '../features/catalog/components/ProductComparison.vue'
import SelectionList from '../features/catalog/components/SelectionList.vue'
import SelectionPlanDetail from '../features/catalog/components/SelectionPlanDetail.vue'
import { planId } from '../features/catalog/selection-plans'
import CatalogPagination from '../features/catalog/components/CatalogPagination.vue'
import CatalogAdminView from './CatalogAdminView.vue'
import { comparisonHref, loadSelection, parseComparisonIds, selection } from '../features/catalog/selection-store'
import { prioritized, requirementsForQuery } from '../features/catalog/requirement-selection'
import '../features/catalog/catalog.css'
import '../features/catalog/selection.css'
import '../features/catalog/management.css'

const props = defineProps<{ hashRoute: string }>()
const workspace = ref<InstanceType<typeof WorkspaceLayout>>()
const assistant = ref<InstanceType<typeof CatalogCopilot>>()
let questionSku: string | undefined
function openModelManual() {
  catalogContext.follow()
  assistant.value?.backFromSource()
  workspace.value?.revealCopilot()
}
let consultComparison: string | undefined
function askSelection(ids: string[]) {
  consultComparison = comparisonHref(ids).slice(1)
  window.location.hash = consultComparison
}
function askProduct(skuId: string) { questionSku = skuId; window.location.hash = `/catalog/sku/${encodeURIComponent(skuId)}${search.value ? '?' + search.value : ''}` }
onMounted(() => loadSelection())
watch(() => storefrontUi.navigationVersion, () => workspace.value?.revealMain())
const route = computed(() => {
  const separator = props.hashRoute.indexOf('?')
  const path = separator < 0 ? props.hashRoute : props.hashRoute.slice(0, separator)
  const search = separator < 0 ? '' : props.hashRoute.slice(separator + 1)
  try {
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
  if (value.kind === 'comparison') selection.compareIds = [...value.ids]
  if (value.kind === 'comparison' && value.ids.length >= 2) catalogContext.navigateComparison(value.ids)
  else catalogContext.navigate(value.kind === 'plan' ? null : value.id, value.query)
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
const search = computed(() => route.value.query ? catalogParams(route.value.query).toString() : '')
function pageLink(offset: number) { return route.value.query ? catalogHref({ ...route.value.query, offset }) : '#/catalog' }
</script>
<template>
  <WorkspaceLayout ref="workspace">
    <template #copilot="{ close }"><CatalogCopilot ref="assistant" @close="close" /></template>
    <p v-if="selection.notice" class="catalog-reading-note" role="status">{{ selection.notice }}</p>
    <section v-if="route.error" class="catalog-read-state" role="status"><h1>目录地址待核对</h1><p>{{ route.error }}</p><a class="button secondary" href="#/catalog">清空地址条件</a></section>
    <CatalogAdminView v-else-if="route.kind === 'management'" :key="route.id ?? 'create'" :sku-id="route.id" />
    <ProductComparison v-else-if="route.kind === 'comparison'" :ids="route.ids" />
    <SelectionList v-else-if="route.kind === 'selection'" @consult="askSelection" />
    <SelectionPlanDetail v-else-if="route.kind === 'plan' && route.id" :key="route.id" :id="route.id" />
    <ProductDetail v-else-if="route.id" :key="route.id" :sku-id="route.id" :back-href="`#/catalog${search ? '?' + search : ''}`" @manual="openModelManual" />
    <template v-else-if="route.query">
      <div class="view-header"><div><h1>多领域智能选型货架</h1><p class="view-subtitle">按业务领域、细分类目与厂商资料筛选 · 未登记的参数保持未知</p></div><span class="deterministic-pill">确定性查询<template v-if="categories.data.value"> · {{ categories.data.value.total }} 款型号</template></span></div>
      <div v-if="categories.error.value" class="catalog-read-state" role="status"><p>筛选元信息暂不可读：{{ categories.error.value.message }}</p><button type="button" class="button secondary" @click="categories.refresh">重新读取类目</button></div>
      <ProductFilters :query="route.query" :categories="categories.data.value?.items ?? []" :metadata="categories.data.value" :metadata-ready="categories.data.value !== null" />
      <div v-if="page.loading.value" class="catalog-loading-grid" role="status" aria-label="正在读取商品目录"><div v-for="number in 4" :key="number" class="catalog-read-skeleton"></div></div>
      <section v-else-if="page.error.value" class="catalog-read-state" role="status"><h2>{{ page.error.value.code === 'CATALOG_SCHEMA_UNAVAILABLE' ? '商品目录尚未准备' : '商品目录暂不可读取' }}</h2><p>{{ page.error.value.message }}</p><p class="catalog-reading-note">不会使用布局演示数据替代失败的请求。</p><button type="button" class="button secondary" @click="page.refresh">重新读取</button></section>
      <template v-else-if="page.data.value">
        <div class="catalog-result-heading"><span>共 {{ page.data.value.total }} 个目录型号</span><button type="button" class="catalog-text-button" @click="page.refresh">刷新结果</button></div>
        <div v-if="page.data.value.items.length" class="product-grid"><ProductCard v-for="sku in page.data.value.items" :key="sku.sku_id" :sku="sku" :search="search" :priority="summaryAttributes" @ask="askProduct" /></div>
        <section v-else class="catalog-read-state"><h2>{{ page.data.value.total && route.query.offset >= page.data.value.total ? '当前页没有结果' : '没有符合当前条件的商品' }}</h2><p>未知规格不会被当作确定值匹配；可以清空条件或调整范围。</p><a v-if="route.query.offset > 0" class="button secondary" :href="pageLink(0)">返回第一页并保留筛选</a><a class="catalog-text-button" href="#/catalog">清空筛选</a></section>
        <CatalogPagination :query="route.query" :total="page.data.value.total" :returned="page.data.value.items.length" />
      </template>
    </template>
  </WorkspaceLayout>
</template>
