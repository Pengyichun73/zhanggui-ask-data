<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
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
import { comparisonHref, loadSelection, parseComparisonIds, selection } from '../features/catalog/selection-store'
import '../features/catalog/catalog.css'
import '../features/catalog/selection.css'

const props = defineProps<{ hashRoute: string }>()
const workspace = ref<InstanceType<typeof WorkspaceLayout>>()
onMounted(() => loadSelection())
watch(() => storefrontUi.navigationVersion, () => workspace.value?.revealMain())
const route = computed(() => {
  const separator = props.hashRoute.indexOf('?')
  const path = separator < 0 ? props.hashRoute : props.hashRoute.slice(0, separator)
  const search = separator < 0 ? '' : props.hashRoute.slice(separator + 1)
  try {
    if (path === '/catalog/compare') return { kind: 'comparison', query: parseCatalogQuery(new URLSearchParams()), id: null, ids: parseComparisonIds(new URLSearchParams(search)), error: '' }
    if (path === '/catalog/selection') {
      if (search) throw new Error('选型清单地址不接受额外参数。')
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
  else catalogContext.navigate(value.id, value.query)
}, { immediate: true })
const categories = useCatalogRead(signal => catalogClient.categories(signal), () => listKey.value === null ? null : 'categories')
const page = useCatalogRead(signal => catalogClient.list(route.value.query!, signal), () => listKey.value)
const search = computed(() => route.value.query ? catalogParams(route.value.query).toString() : '')
function pageLink(offset: number) { return route.value.query ? catalogHref({ ...route.value.query, offset }) : '#/catalog' }
</script>
<template>
  <WorkspaceLayout ref="workspace">
    <template #copilot="{ close }"><CatalogCopilot @close="close" /></template>
    <nav class="selection-navigation" aria-label="选型流程"><a href="#/catalog" :aria-current="route.kind === 'catalog' ? 'page' : undefined">商品目录</a><a :href="comparisonHref()" :aria-current="route.kind === 'comparison' ? 'page' : undefined">规格对比（{{ selection.compareIds.length }} / 4）</a><a href="#/catalog/selection" :aria-current="route.kind === 'selection' ? 'page' : undefined">本机清单（{{ selection.items.length }}）</a></nav>
    <p v-if="selection.notice" class="catalog-reading-note" role="status">{{ selection.notice }}</p>
    <section v-if="route.error" class="catalog-read-state" role="status"><h1>目录地址待核对</h1><p>{{ route.error }}</p><a class="button secondary" href="#/catalog">清空地址条件</a></section>
    <ProductComparison v-else-if="route.kind === 'comparison'" :ids="route.ids" />
    <SelectionList v-else-if="route.kind === 'selection'" />
    <ProductDetail v-else-if="route.id" :sku-id="route.id" :back-href="`#/catalog${search ? '?' + search : ''}`" />
    <template v-else-if="route.query">
      <div class="catalog-heading"><div><span class="catalog-demo-label">独立商品目录 · 只读</span><h1>商品目录</h1><p>按厂商资料浏览规格，不依赖模型完成搜索与筛选。</p></div><a class="catalog-text-button" href="#/catalog-preview">查看 M1 布局样例</a></div>
      <div v-if="categories.error.value" class="catalog-read-state" role="status"><p>筛选元信息暂不可读：{{ categories.error.value.message }}</p><button type="button" class="button secondary" @click="categories.refresh">重新读取类目</button></div>
      <ProductFilters :query="route.query" :categories="categories.data.value ?? []" :metadata-ready="categories.data.value !== null" />
      <div v-if="page.loading.value" class="catalog-loading-grid" role="status" aria-label="正在读取商品目录"><div v-for="number in 4" :key="number" class="catalog-read-skeleton"></div></div>
      <section v-else-if="page.error.value" class="catalog-read-state" role="status"><h2>{{ page.error.value.code === 'CATALOG_SCHEMA_UNAVAILABLE' ? '商品目录尚未准备' : '商品目录暂不可读取' }}</h2><p>{{ page.error.value.message }}</p><p class="catalog-reading-note">不会使用布局演示数据替代失败的请求。</p><button type="button" class="button secondary" @click="page.refresh">重新读取</button></section>
      <template v-else-if="page.data.value">
        <div class="catalog-result-heading"><span>共 {{ page.data.value.total }} 个目录型号</span><button type="button" class="catalog-text-button" @click="page.refresh">刷新结果</button></div>
        <div v-if="page.data.value.items.length" class="catalog-grid"><ProductCard v-for="sku in page.data.value.items" :key="sku.sku_id" :sku="sku" :search="search" /></div>
        <section v-else class="catalog-read-state"><h2>{{ page.data.value.total && route.query.offset >= page.data.value.total ? '当前页没有结果' : '没有符合当前条件的商品' }}</h2><p>未知规格不会被当作确定值匹配；可以清空条件或调整范围。</p><a v-if="route.query.offset > 0" class="button secondary" :href="pageLink(0)">返回第一页并保留筛选</a><a class="catalog-text-button" href="#/catalog">清空筛选</a></section>
        <nav v-if="route.query.offset === 0 || route.query.offset < page.data.value.total" class="catalog-pagination" aria-label="目录分页"><a v-if="route.query.offset > 0" :href="pageLink(Math.max(0, route.query.offset - route.query.limit))">上一页</a><span v-else aria-disabled="true">上一页</span><span>{{ Math.floor(route.query.offset / route.query.limit) + 1 }} / {{ Math.max(1, Math.ceil(page.data.value.total / route.query.limit)) }}</span><a v-if="route.query.offset + route.query.limit < page.data.value.total" :href="pageLink(route.query.offset + route.query.limit)">下一页</a><span v-else aria-disabled="true">下一页</span></nav>
      </template>
    </template>
  </WorkspaceLayout>
</template>
