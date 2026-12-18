<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CatalogCategory, CatalogMetadata, CatalogQuery, SpecFilter } from '../types'
import { catalogHref } from '../catalog-query'
import DomainStrip from './DomainStrip.vue'
import RequirementDraft from './RequirementDraft.vue'

const props = defineProps<{ query: CatalogQuery; categories: CatalogCategory[]; metadataReady: boolean; metadata?: CatalogMetadata | null }>()
const requirementsEnabled = import.meta.env.VITE_CATALOG_COPILOT_ENABLED === 'true'
const requirementCategories = computed(() => {
  if (!props.query.domain) return props.categories
  const ids = props.metadata?.domains.find(domain => domain.id === props.query.domain)?.category_ids ?? []
  return props.categories.filter(category => ids.includes(category.id))
})
const draft = ref<CatalogQuery>({ ...props.query, filters: props.query.filters.map(item => ({ ...item })) })
const error = ref('')
function filterState(query: CatalogQuery) {
  return JSON.stringify([query.q.trim(), query.domain, query.category_id, query.brand, query.doc_status, query.sort,
    query.filters.map(item => [item.attribute_id, item.operator, item.value, item.unit])])
}
const unapplied = computed(() => filterState(draft.value) !== filterState(props.query))
function resetDraft() {
  draft.value = { ...props.query, filters: props.query.filters.map(item => ({ ...item })) }
  error.value = ''
}
function searchKeyword() {
  window.location.hash = catalogHref({ ...props.query, q: draft.value.q.trim(), offset: 0 }).slice(1)
}
watch(() => props.query, value => { draft.value = { ...value, filters: value.filters.map(item => ({ ...item })) }; error.value = '' })
const attributes = computed(() => props.categories.find(item => item.id === draft.value.category_id)?.attributes.filter(item => item.filterable) ?? [])
const availableCategories = computed(() => {
  if (!draft.value.domain) return props.categories
  const ids = props.metadata?.domains.find(item => item.id === draft.value.domain)?.category_ids ?? []
  return props.categories.filter(item => ids.includes(item.id))
})
const statusLabels = { all: '全部资料', archived: '当前归档', kb_manual: '已确认发布', source_only: '仅来源' }
const chips = computed(() => [
  ...(props.query.domain ? [{ id: 'domain', label: props.metadata?.domains.find(item => item.id === props.query.domain)?.name ?? '领域待核对' }] : []),
  ...(props.query.category_id ? [{ id: 'category_id', label: props.categories.find(item => item.id === props.query.category_id)?.name ?? '类目待核对' }] : []),
  ...(props.query.brand ? [{ id: 'brand', label: props.query.brand }] : []),
  ...(props.query.q ? [{ id: 'q', label: `关键词：${props.query.q}` }] : []),
  ...(props.query.doc_status && props.query.doc_status !== 'all' ? [{ id: 'doc_status', label: statusLabels[props.query.doc_status] }] : []),
  ...props.query.filters.map((filter, index) => ({ id: `spec-${index}`, label: `${props.categories.flatMap(item => item.attributes).find(item => item.id === filter.attribute_id)?.label ?? '原规格'} ${filter.operator === 'eq' ? '=' : filter.operator === 'gte' ? '≥' : '≤'} ${typeof filter.value === 'boolean' ? filter.value ? '是' : '否' : filter.value}${filter.unit ?? ''}` })),
])
function removeChip(id: string) {
  const query = { ...props.query, filters: [...props.query.filters], offset: 0 }
  if (id === 'domain') Object.assign(query, { domain: null, category_id: null, brand: null, filters: [] })
  else if (id === 'category_id') Object.assign(query, { category_id: null, filters: [] })
  else if (id === 'brand') query.brand = null
  else if (id === 'q') query.q = ''
  else if (id === 'doc_status') query.doc_status = 'all'
  else query.filters.splice(Number(id.slice(5)), 1)
  window.location.hash = catalogHref(query).slice(1)
}
function meta(filter: SpecFilter) { return attributes.value.find(item => item.id === filter.attribute_id) }
function changeCategory() { draft.value.filters = [] }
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
  <form class="catalog-mobile-keyword" role="search" aria-label="货架商品搜索" @submit.prevent="searchKeyword">
    <input v-model="draft.q" type="search" class="admin-input" aria-label="商品、品牌或型号" maxlength="200" placeholder="搜索商品、品牌或型号" />
    <button class="btn-secondary tactile" type="submit">搜索</button>
  </form>
  <RequirementDraft v-if="metadataReady && requirementsEnabled" :query="query" :categories="requirementCategories" />
  <form class="faceted-panel" aria-label="商品搜索与筛选" @submit.prevent="submit">
    <div class="catalog-filter-status" role="status">
      <span>{{ unapplied ? '有尚未应用的修改，列表仍按下方已生效条件展示。' : '筛选与当前列表一致。' }}</span>
      <button v-if="unapplied" type="button" class="catalog-text-button" @click="resetDraft">撤销未应用修改</button>
    </div>
    <DomainStrip v-if="metadata" :metadata="metadata" :query="query" />
    <div class="facet-controls">
      <label class="facet-field">细分类目<select v-model="draft.category_id" class="facet-select" :disabled="!metadataReady" @change="changeCategory"><option :value="null">全部类目</option><option v-if="draft.category_id && !availableCategories.some(item => item.id === draft.category_id)" :value="draft.category_id">所选类目待核对</option><option v-for="category in availableCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
      <label class="facet-field">品牌厂商<select v-model="draft.brand" class="facet-select" :disabled="!metadataReady"><option :value="null">全部品牌</option><option v-if="draft.brand && !metadata?.brands.includes(draft.brand)" :value="draft.brand">{{ draft.brand }}（待核对）</option><option v-for="brand in metadata?.brands ?? []" :key="brand" :value="brand">{{ brand }}</option></select></label>
      <label class="facet-field">资料状态<select v-model="draft.doc_status" class="facet-select"><option value="all">全部资料</option><option value="archived">当前归档</option><option value="kb_manual">已确认发布</option><option value="source_only">仅来源</option></select></label>
      <label class="facet-field">排序<select v-model="draft.sort" class="facet-select"><option value="name_asc">名称排序</option><option value="model_asc">型号排序</option><option value="brand_asc">品牌排序</option><option value="completeness_desc">已知规格占比</option></select></label>
    </div>
    <details class="catalog-spec-filters" :open="draft.filters.length > 0"><summary><span class="catalog-desktop-keyword">关键词与</span>规格筛选 <span v-if="draft.filters.length">· {{ draft.filters.length }} 项</span></summary>
      <label class="facet-field catalog-desktop-keyword">关键词<input v-model="draft.q" class="admin-input" type="search" maxlength="200" placeholder="检索品牌、名称或型号，不调用模型" /></label>
      <p class="catalog-reading-note">先选择具体类目；仅筛选资料已提供的规格，数值使用标注的规范单位。</p>
      <div v-for="(filter, index) in draft.filters" :key="index" class="catalog-filter-row">
        <label><span class="sr-only">属性</span><select v-model="filter.attribute_id" :disabled="!metadataReady" @change="changeAttribute(filter)"><option v-if="!meta(filter)" :value="filter.attribute_id">原属性已不可用</option><option v-for="item in attributes" :key="item.id" :value="item.id">{{ item.label }}{{ item.canonical_unit ? `（${item.canonical_unit}）` : '' }}</option></select></label>
        <label><span class="sr-only">操作</span><select v-model="filter.operator"><option value="eq">等于</option><template v-if="meta(filter)?.value_type === 'number'"><option value="gte">大于等于</option><option value="lte">小于等于</option></template></select></label>
        <label><span class="sr-only">规格值</span><select v-if="meta(filter)?.value_type === 'boolean'" v-model="filter.value"><option :value="true">是</option><option :value="false">否</option></select><input v-else v-model="filter.value" :inputmode="meta(filter)?.value_type === 'number' ? 'decimal' : 'text'" maxlength="255" placeholder="填写资料中的值" /></label>
        <button type="button" class="catalog-text-button" :aria-label="`移除第${index + 1}项规格条件`" @click="draft.filters.splice(index, 1)">移除</button>
      </div>
      <button type="button" class="catalog-text-button" :disabled="!attributes.length || draft.filters.length >= 10" @click="addFilter">添加规格条件</button>
    </details>
    <div class="facet-footer"><div class="active-chips" role="group" aria-label="已生效筛选条件"><span class="catalog-reading-note">已生效 {{ chips.length }} 项</span><span v-for="chip in chips" :key="chip.id" class="filter-chip">{{ chip.label }}<button type="button" :aria-label="`移除条件：${chip.label}`" @click="removeChip(chip.id)">×</button></span><a class="reset-link tactile" href="#/catalog">清空条件</a></div><button type="submit" class="btn-primary tactile">{{ unapplied ? '应用修改' : '应用筛选' }}</button></div>
    <p class="catalog-reading-note facet-explanation">领域计数为未筛选的全库型号数；“已确认发布”不保证能回答所有问题，规格占比不代表技术优劣。</p>
    <p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p>
  </form>
</template>
