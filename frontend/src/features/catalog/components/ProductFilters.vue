<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { CatalogCategory, CatalogMetadata, CatalogQuery, SpecFilter } from '../types'
import { catalogHref } from '../catalog-query'
import DomainStrip from './DomainStrip.vue'
import RequirementDraft from './RequirementDraft.vue'
import AppSelect from '../../../components/AppSelect.vue'

const props = defineProps<{ query: CatalogQuery; categories: CatalogCategory[]; metadataReady: boolean; metadata?: CatalogMetadata | null }>()
const requirementsEnabled = import.meta.env.VITE_CATALOG_COPILOT_ENABLED === 'true'
const requirementCategories = computed(() => {
  if (!props.query.domain) return props.categories
  const ids = props.metadata?.domains.find(domain => domain.id === props.query.domain)?.category_ids ?? []
  return props.categories.filter(category => ids.includes(category.id))
})
const draft = ref<CatalogQuery>({ ...props.query, filters: props.query.filters.map(item => ({ ...item })) })
const error = ref('')
const searchInput = ref<HTMLInputElement>()
function focusSearch(event: KeyboardEvent) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing || document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')) return
  if (event.target instanceof Element && event.target.closest('input, textarea, select, button, [contenteditable]:not([contenteditable="false"]), [role="combobox"]')) return
  event.preventDefault()
  searchInput.value?.focus()
}
onMounted(() => window.addEventListener('keydown', focusSearch))
onBeforeUnmount(() => window.removeEventListener('keydown', focusSearch))
function filterState(query: CatalogQuery) {
  return JSON.stringify([query.q.trim(), query.domain, query.category_id, query.brand, [...(query.brands ?? [])].sort(), query.doc_status, query.sort,
    query.filters.map(item => [item.attribute_id, item.operator, item.value, item.unit])])
}
const unapplied = computed(() => filterState(draft.value) !== filterState(props.query))
function resetDraft() {
  draft.value = { ...props.query, filters: props.query.filters.map(item => ({ ...item })) }
  error.value = ''
}
watch(() => props.query, value => { draft.value = { ...value, filters: value.filters.map(item => ({ ...item })) }; error.value = '' })
const attributes = computed(() => props.categories.find(item => item.id === draft.value.category_id)?.attributes.filter(item => item.filterable) ?? [])
const availableCategories = computed(() => {
  if (!draft.value.domain) return props.categories
  const ids = props.metadata?.domains.find(item => item.id === draft.value.domain)?.category_ids ?? []
  return props.categories.filter(item => ids.includes(item.id))
})
const statusLabels = { all: '全部资料', archived: '当前归档', kb_manual: '已确认发布', source_only: '仅来源' }
const categoryOptions = computed(() => [
  { value: '', label: '全部类目' },
  ...(draft.value.category_id && !availableCategories.value.some(item => item.id === draft.value.category_id) ? [{ value: draft.value.category_id, label: '所选类目待核对' }] : []),
  ...availableCategories.value.map(item => ({ value: item.id, label: item.name })),
])
const brandOptions = computed(() => [
  { value: '', label: '全部品牌' },
  ...(draft.value.brand && !props.metadata?.brands.includes(draft.value.brand) ? [{ value: draft.value.brand, label: `${draft.value.brand}（待核对）` }] : []),
  ...(props.metadata?.brands ?? []).map(item => ({ value: item, label: item })),
])
const statusOptions = Object.entries(statusLabels).map(([value, label]) => ({ value, label }))
const sortOptions = [
  { value: 'name_asc', label: '名称排序' }, { value: 'model_asc', label: '型号排序' },
  { value: 'brand_asc', label: '品牌排序' }, { value: 'completeness_desc', label: '已知规格占比' },
]
const chips = computed(() => [
  ...(props.query.domain ? [{ id: 'domain', label: props.metadata?.domains.find(item => item.id === props.query.domain)?.name ?? '领域待核对' }] : []),
  ...(props.query.category_id ? [{ id: 'category_id', label: props.categories.find(item => item.id === props.query.category_id)?.name ?? '类目待核对' }] : []),
  ...(props.query.brand ? [{ id: 'brand', label: props.query.brand }] : []),
  ...(props.query.brands ?? []).map((brand, index) => ({ id: `brand-${index}`, label: brand })),
  ...(props.query.q ? [{ id: 'q', label: `关键词：${props.query.q}` }] : []),
  ...(props.query.doc_status && props.query.doc_status !== 'all' ? [{ id: 'doc_status', label: statusLabels[props.query.doc_status] }] : []),
  ...props.query.filters.map((filter, index) => ({ id: `spec-${index}`, label: `${props.categories.flatMap(item => item.attributes).find(item => item.id === filter.attribute_id)?.label ?? '原规格'} ${filter.operator === 'eq' ? '=' : filter.operator === 'gte' ? '≥' : '≤'} ${typeof filter.value === 'boolean' ? filter.value ? '是' : '否' : filter.value}${filter.unit ?? ''}` })),
])
function removeChip(id: string) {
  const query = { ...props.query, filters: [...props.query.filters], offset: 0 }
  if (id === 'domain') Object.assign(query, { domain: null, category_id: null, brand: null, brands: [], filters: [] })
  else if (id === 'category_id') Object.assign(query, { category_id: null, brand: null, brands: [], filters: [] })
  else if (id === 'brand') query.brand = null
  else if (id.startsWith('brand-')) query.brands = (query.brands ?? []).filter((_, index) => index !== Number(id.slice(6)))
  else if (id === 'q') query.q = ''
  else if (id === 'doc_status') query.doc_status = 'all'
  else query.filters.splice(Number(id.slice(5)), 1)
  window.location.hash = catalogHref(query).slice(1)
}
function meta(filter: SpecFilter) { return attributes.value.find(item => item.id === filter.attribute_id) }
function changeCategory() { draft.value.filters = []; draft.value.brand = null; draft.value.brands = [] }
function changeAttribute(filter: SpecFilter) {
  const item = meta(filter)
  filter.operator = 'eq'
  filter.value = item?.value_type === 'boolean' ? true : ''
  filter.unit = item?.canonical_unit ?? null
}
function addFilter() {
  const first = attributes.value[0]
  if (!first || draft.value.filters.length >= 10) return
  const filter: SpecFilter = { attribute_id: first.id, operator: 'eq', value: '', unit: first.canonical_unit }
  changeAttribute(filter)
  draft.value.filters.push(filter)
}
function submit() {
  error.value = ''
  try {
    for (const filter of draft.value.filters) {
      const item = meta(filter)
      if (!item) throw new Error('筛选属性已变化，请删除失效条件后重新选择。')
      if (filter.unit !== item.canonical_unit) throw new Error('规范单位已变化，请重新选择该属性。')
      if (item.value_type !== 'number' && filter.operator !== 'eq') throw new Error('文本和布尔属性只接受等值筛选。')
      if (item.value_type === 'number' && (typeof filter.value !== 'string' || !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(filter.value))) throw new Error('数值条件需要填写十进制数字。')
    }
    if (draft.value.domain && !props.metadata?.domains.some(item => item.id === draft.value.domain)) throw new Error('当前领域元信息不可读，请先重新读取。')
    if (draft.value.category_id && !availableCategories.value.some(item => item.id === draft.value.category_id)) throw new Error('细分类目不属于当前可读取领域。')
    window.location.hash = catalogHref({ ...draft.value, offset: 0 }).slice(1)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '筛选条件无效。' }
}
</script>
<template>
  <RequirementDraft v-if="metadataReady && requirementsEnabled" :query="query" :categories="requirementCategories" :metadata="metadata" />
  <form class="faceted-panel" aria-label="商品搜索与筛选" @submit.prevent="submit">
    <div class="filter-top">
      <div class="catalog-searchbox"><svg class="catalog-search-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg><input ref="searchInput" v-model="draft.q" aria-label="商品、品牌或型号" type="search" maxlength="200" placeholder="搜索商品、品牌或型号" /><kbd>/</kbd><button v-if="draft.q" type="button" aria-label="清空关键词" @click="draft.q = ''; searchInput?.focus()">×</button></div>
      <button type="submit" class="btn-primary tactile">{{ unapplied ? '应用修改' : '搜索与筛选' }}</button>
    </div>
    <div class="catalog-filter-status" role="status">
      <span>{{ unapplied ? '有尚未应用的修改，列表仍按下方已生效条件展示。' : '筛选与当前列表一致。' }}</span>
      <button v-if="unapplied" type="button" class="catalog-text-button" @click="resetDraft">撤销未应用修改</button>
    </div>
    <DomainStrip v-if="metadata" :metadata="metadata" :query="query" />
    <div class="facet-controls">
      <label class="facet-field">细分类目<AppSelect :model-value="draft.category_id ?? ''" :options="categoryOptions" :disabled="!metadataReady" aria-label="细分类目" @update:model-value="value => { draft.category_id = value || null; changeCategory() }" /></label>
      <label class="facet-field">品牌厂商<AppSelect :model-value="draft.brand ?? ''" :options="brandOptions" :disabled="!metadataReady" aria-label="品牌厂商" @update:model-value="value => { draft.brand = value || null; draft.brands = [] }" /></label>
      <label class="facet-field">资料状态<AppSelect :model-value="draft.doc_status ?? 'all'" :options="statusOptions" aria-label="资料状态" @update:model-value="value => draft.doc_status = value as CatalogQuery['doc_status']" /></label>
      <label class="facet-field">排序<AppSelect :model-value="draft.sort" :options="sortOptions" aria-label="排序方式" @update:model-value="value => draft.sort = value as CatalogQuery['sort']" /></label>
    </div>
    <details class="catalog-spec-filters" :open="draft.filters.length > 0"><summary>规格筛选 <span v-if="draft.filters.length">· {{ draft.filters.length }} 项</span></summary>
      <p class="catalog-reading-note">先选择具体类目；仅筛选资料已提供的规格，数值使用标注的规范单位。</p>
      <div v-for="(filter, index) in draft.filters" :key="index" class="catalog-filter-row">
        <label><span class="sr-only">属性</span><AppSelect :model-value="filter.attribute_id" :options="[...(!meta(filter) ? [{ value: filter.attribute_id, label: '原属性已不可用' }] : []), ...attributes.map(item => ({ value: item.id, label: `${item.label}${item.canonical_unit ? `（${item.canonical_unit}）` : ''}` }))]" :disabled="!metadataReady" aria-label="规格属性" @update:model-value="value => { filter.attribute_id = value; changeAttribute(filter) }" /></label>
        <label><span class="sr-only">操作</span><AppSelect :model-value="filter.operator" :options="[{ value: 'eq', label: '等于' }, ...(meta(filter)?.value_type === 'number' ? [{ value: 'gte', label: '大于等于' }, { value: 'lte', label: '小于等于' }] : [])]" aria-label="规格条件操作" @update:model-value="value => filter.operator = value as SpecFilter['operator']" /></label>
        <label><span class="sr-only">规格值</span><AppSelect v-if="meta(filter)?.value_type === 'boolean'" :model-value="String(filter.value)" :options="[{ value: 'true', label: '是' }, { value: 'false', label: '否' }]" aria-label="布尔规格值" @update:model-value="value => filter.value = value === 'true'" /><input v-else v-model="filter.value" :inputmode="meta(filter)?.value_type === 'number' ? 'decimal' : 'text'" maxlength="255" placeholder="填写资料中的值" /></label>
        <button type="button" class="catalog-text-button" :aria-label="`移除第${index + 1}项规格条件`" @click="draft.filters.splice(index, 1)">移除</button>
      </div>
      <button type="button" class="catalog-text-button" :disabled="!attributes.length || draft.filters.length >= 10" @click="addFilter">添加规格条件</button>
    </details>
    <div class="facet-footer"><div class="active-chips" role="group" aria-label="已生效筛选条件"><span class="catalog-reading-note">已生效 {{ chips.length }} 项</span><span v-for="chip in chips" :key="chip.id" class="filter-chip">{{ chip.label }}<button type="button" :aria-label="`移除条件：${chip.label}`" @click="removeChip(chip.id)">×</button></span><a class="reset-link tactile" href="#/catalog">清空条件</a></div></div>
    <p class="catalog-reading-note facet-explanation">领域计数为未筛选的全库型号数；“已确认发布”不保证能回答所有问题，规格占比不代表技术优劣。</p>
    <p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p>
  </form>
</template>
