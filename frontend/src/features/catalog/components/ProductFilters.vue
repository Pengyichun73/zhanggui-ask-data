<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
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
const toolbar = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const sheet = ref<HTMLDialogElement>()
const narrow = ref(false)
const mobileSheetOpen = ref(false)
let observer: ResizeObserver | undefined
const hasAdvancedQuery = computed(() =>
  Boolean(
    props.query.brand ||
    (props.query.brands && props.query.brands.length) ||
    (props.query.doc_status && props.query.doc_status !== 'all') ||
    props.query.filters.length > 0 ||
    props.query.sort !== 'name_asc',
  ),
)
const advancedOpen = ref(hasAdvancedQuery.value)
const aiDraftOpen = ref(false)
watch(hasAdvancedQuery, val => {
  if (val) advancedOpen.value = true
})
function closeSheet() {
  if (!mobileSheetOpen.value) return
  mobileSheetOpen.value = false
  sheet.value?.close()
  trigger.value?.focus({ preventScroll: true })
}
function toggleFilters() {
  if (!narrow.value) {
    advancedOpen.value = !advancedOpen.value
    return
  }
  mobileSheetOpen.value = true
  sheet.value?.showModal()
}
function openRequirement() {
  aiDraftOpen.value = !advancedOpen.value && !narrow.value ? true : !aiDraftOpen.value
  if (!narrow.value) advancedOpen.value = true
}
function focusSearch(event: KeyboardEvent) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing || document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')) return
  if (event.target instanceof Element && event.target.closest('input, textarea, select, button, [contenteditable]:not([contenteditable="false"]), [role="combobox"]')) return
  event.preventDefault()
  searchInput.value?.focus()
}
onMounted(() => {
  window.addEventListener('keydown', focusSearch)
  observer = new ResizeObserver(entries => {
    const width = entries[0]?.contentRect.width
    if (!width) return
    const compact = width <= 768
    if (compact !== narrow.value) {
      closeSheet()
      narrow.value = compact
    }
  })
  if (toolbar.value) observer.observe(toolbar.value)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  sheet.value?.close()
  window.removeEventListener('keydown', focusSearch)
})
function filterState(query: CatalogQuery) {
  return JSON.stringify([query.q.trim(), query.domain, query.category_id, query.brand, [...(query.brands ?? [])].sort(), query.doc_status, query.sort,
    query.filters.map(item => [item.attribute_id, item.operator, item.value, item.unit])])
}
const unapplied = computed(() => filterState(draft.value) !== filterState(props.query))
function resetDraft() {
  draft.value = { ...props.query, filters: props.query.filters.map(item => ({ ...item })) }
  error.value = ''
}
watch(() => props.query, () => { resetDraft(); closeSheet() })
const attributes = computed(() => props.categories.find(item => item.id === draft.value.category_id)?.attributes.filter(item => item.filterable) ?? [])
const availableCategories = computed(() => {
  if (!draft.value.domain) return props.categories
  const ids = props.metadata?.domains.find(item => item.id === draft.value.domain)?.category_ids ?? []
  return props.categories.filter(item => ids.includes(item.id))
})
const statusLabels = { all: '全部资料状态', archived: '当前归档', kb_manual: '已确认发布手册', source_only: '仅厂商来源' }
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
  ...(props.query.domain ? [{ id: 'domain', label: `领域：${props.metadata?.domains.find(item => item.id === props.query.domain)?.name ?? '待核对'}` }] : []),
  ...(props.query.category_id ? [{ id: 'category_id', label: `类目：${props.categories.find(item => item.id === props.query.category_id)?.name ?? '待核对'}` }] : []),
  ...(props.query.brand ? [{ id: 'brand', label: `品牌：${props.query.brand}` }] : []),
  ...(props.query.brands ?? []).map((brand, index) => ({ id: `brand-${index}`, label: `品牌：${brand}` })),
  ...(props.query.sort !== 'name_asc' ? [{ id: 'sort', label: `排序：${sortOptions.find(option => option.value === props.query.sort)?.label ?? props.query.sort}` }] : []),
  ...(props.query.q ? [{ id: 'q', label: `关键词：${props.query.q}` }] : []),
  ...(props.query.doc_status && props.query.doc_status !== 'all' ? [{ id: 'doc_status', label: `资料：${statusLabels[props.query.doc_status]}` }] : []),
  ...props.query.filters.map((filter, index) => ({ id: `spec-${index}`, label: `${props.categories.flatMap(item => item.attributes).find(item => item.id === filter.attribute_id)?.label ?? '原规格'} ${filter.operator === 'eq' ? '=' : filter.operator === 'gte' ? '≥' : '≤'} ${typeof filter.value === 'boolean' ? filter.value ? '是' : '否' : filter.value}${filter.unit ?? ''}` })),
])
function removeChip(id: string) {
  const query = { ...props.query, filters: [...props.query.filters], offset: 0 }
  if (id === 'domain') Object.assign(query, { domain: null, category_id: null, brand: null, brands: [], filters: [] })
  else if (id === 'category_id') Object.assign(query, { category_id: null, brand: null, brands: [], filters: [] })
  else if (id === 'brand') query.brand = null
  else if (id.startsWith('brand-')) query.brands = (query.brands ?? []).filter((_, index) => index !== Number(id.slice(6)))
  else if (id === 'sort') query.sort = 'name_asc'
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
function filterIssue(filter: SpecFilter) {
  const item = meta(filter)
  if (!item) return '筛选属性已变化，请删除失效条件后重新选择。'
  if (filter.unit !== item.canonical_unit) return '规范单位已变化，请重新选择该属性。'
  if (item.value_type !== 'number' && filter.operator !== 'eq') return '文本和布尔属性只接受等值筛选。'
  if (item.value_type === 'number' && (typeof filter.value !== 'string' || !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(filter.value))) return '数值条件需要填写十进制数字。'
  return ''
}
const issues = computed(() => draft.value.filters.map(filterIssue))
watch(draft, () => { error.value = '' }, { deep: true })
function submit() {
  error.value = ''
  try {
    const problem = issues.value.find(Boolean)
    if (problem) throw new Error(problem)
    if (draft.value.domain && !props.metadata?.domains.some(item => item.id === draft.value.domain)) throw new Error('当前领域元信息不可读，请先重新读取。')
    if (draft.value.category_id && !availableCategories.value.some(item => item.id === draft.value.category_id)) throw new Error('细分类目不属于当前可读取领域。')
    const target = catalogHref({ ...draft.value, offset: 0 })
    window.location.hash = target.slice(1)
    closeSheet()
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '筛选条件无效。'
    if (narrow.value && !mobileSheetOpen.value) toggleFilters()
    else if (!narrow.value) advancedOpen.value = true
    void nextTick(() => toolbar.value?.parentElement?.querySelector<HTMLElement>('.filter-error')?.scrollIntoView({ block: 'nearest' }))
  }
}
</script>
<template>
  <div ref="toolbar" class="cft-main-row">
    <form class="cft-search-wrap" role="search" @submit.prevent="submit">
      <input ref="searchInput" v-model="draft.q" aria-label="商品关键词搜索" type="search" maxlength="200" placeholder="搜索型号、品牌或规格" />
      <button v-if="draft.q" type="button" class="search-clear-btn" aria-label="清空关键词" @click="draft.q = ''; submit()">×</button>
      <kbd v-else aria-hidden="true">/</kbd>
      <button type="submit" class="search-submit">搜索</button>
    </form>
    <button ref="trigger" type="button" class="cft-toggle-btn" :aria-expanded="narrow ? mobileSheetOpen : advancedOpen"
      :aria-haspopup="narrow ? 'dialog' : undefined" aria-controls="catalog-filters" @click="toggleFilters">
      {{ !narrow && advancedOpen ? '收起筛选' : '筛选' }}<template v-if="chips.length"> · {{ chips.length }}</template>
    </button>
    <button v-if="!narrow && metadataReady && requirementsEnabled" class="cft-toggle-btn" type="button"
      :aria-expanded="aiDraftOpen && advancedOpen" @click="openRequirement">AI 描述需求选型</button>
  </div>
  <div v-if="unapplied" class="unapplied-bar" role="status">
    <span>有未应用修改</span>
    <button type="button" class="text-link" @click="resetDraft">撤销修改</button>
  </div>
  <DomainStrip v-if="metadata" :metadata="metadata" :query="query" />

  <dialog ref="sheet" class="filter-sheet" aria-labelledby="filter-sheet-title" @cancel.prevent="closeSheet" @click.self="closeSheet"></dialog>
  <Teleport :to="sheet ?? 'body'" :disabled="!narrow || !sheet">
    <section v-show="narrow || advancedOpen" id="catalog-filters" class="filter-panel">
      <header v-if="narrow" class="mobile-sheet-head">
        <h2 id="filter-sheet-title">商品筛选</h2>
        <button type="button" class="text-link" autofocus @click="closeSheet">关闭</button>
      </header>
      <button v-if="narrow && metadataReady && requirementsEnabled" type="button" class="cft-toggle-btn"
        :aria-expanded="aiDraftOpen" @click="openRequirement">AI 描述需求选型</button>
      <RequirementDraft v-if="aiDraftOpen && metadataReady && requirementsEnabled" :query="query" :categories="requirementCategories" :metadata="metadata" @applied="closeSheet" />
      <form aria-label="商品多条件筛选" @submit.prevent="submit">
        <div class="select-group">
          <AppSelect
            :model-value="draft.category_id ?? ''"
            :options="categoryOptions"
            :disabled="!metadataReady"
            aria-label="按细分类目筛选"
            @update:model-value="value => { draft.category_id = value || null; changeCategory() }"
          />
          <AppSelect
            :model-value="draft.brand ?? ''"
            :options="brandOptions"
            :disabled="!metadataReady"
            aria-label="按品牌筛选"
            @update:model-value="value => { draft.brand = value || null; draft.brands = [] }"
          />
          <AppSelect
            :model-value="draft.doc_status ?? 'all'"
            :options="statusOptions"
            aria-label="按资料状态筛选"
            @update:model-value="value => draft.doc_status = value as CatalogQuery['doc_status']"
          />
          <AppSelect
            :model-value="draft.sort"
            :options="sortOptions"
            aria-label="排序方式"
            @update:model-value="value => draft.sort = value as CatalogQuery['sort']"
          />
        </div>
        <details class="spec-filters-fold" :open="draft.filters.length > 0">
          <summary>高级规格筛选 <span v-if="draft.filters.length" class="badge info">{{ draft.filters.length }} 项</span></summary>
          <p class="spec-filters-note">先选择具体类目；仅筛选资料已提供的规格，数值使用标注的规范单位。</p>
          <div v-for="(filter, index) in draft.filters" :key="index" class="spec-filter-row">
            <AppSelect
              :model-value="filter.attribute_id"
              :options="[...(!meta(filter) ? [{ value: filter.attribute_id, label: '原属性已不可用' }] : []), ...attributes.map(item => ({ value: item.id, label: `${item.label}${item.canonical_unit ? `（${item.canonical_unit}）` : ''}` }))]"
              :disabled="!metadataReady"
              aria-label="规格属性"
              @update:model-value="value => { filter.attribute_id = value; changeAttribute(filter) }"
            />
            <AppSelect
              :model-value="filter.operator"
              :options="[{ value: 'eq', label: '等于' }, ...(meta(filter)?.value_type === 'number' ? [{ value: 'gte', label: '大于等于' }, { value: 'lte', label: '小于等于' }] : [])]"
              aria-label="规格条件操作"
              @update:model-value="value => filter.operator = value as SpecFilter['operator']"
            />
            <AppSelect
              v-if="meta(filter)?.value_type === 'boolean'"
              :model-value="String(filter.value)"
              :options="[{ value: 'true', label: '是' }, { value: 'false', label: '否' }]"
              aria-label="布尔规格值"
              @update:model-value="value => filter.value = value === 'true'"
            />
            <input
              v-else
              v-model="filter.value"
              class="spec-value-input"
              :aria-label="`第${index + 1}项规格值`"
              :aria-invalid="!!issues[index]"
              :inputmode="meta(filter)?.value_type === 'number' ? 'decimal' : 'text'"
              maxlength="255"
              placeholder="填写资料中的值"
            />
            <button type="button" class="text-link" :aria-label="`移除第${index + 1}项规格条件`" @click="draft.filters.splice(index, 1)">移除</button>
            <p v-if="issues[index]" class="spec-issue">{{ issues[index] }}</p>
          </div>
          <button type="button" class="text-link add-spec-btn" :disabled="!attributes.length || draft.filters.length >= 10" @click="addFilter">+ 添加规格条件</button>
        </details>

        <p v-if="error" class="filter-error" role="alert">{{ error }}</p>
        <footer class="filter-actions">
          <span v-if="unapplied" role="status">有未应用修改</span>
          <button type="button" class="text-link" :disabled="!unapplied" @click="resetDraft">撤销修改</button>
          <button type="submit" class="filter-submit-btn">应用筛选</button>
        </footer>
      </form>
    </section>
  </Teleport>
  <TransitionGroup v-if="chips.length" name="filter-chip" tag="div" class="active-chips" role="group" aria-label="已生效筛选条件">
    <button v-for="chip in chips" :key="chip.id" type="button" class="chip-remove" :aria-label="`移除条件：${chip.label}`" @click="removeChip(chip.id)">
      {{ chip.label }} <span aria-hidden="true">×</span>
    </button>
    <a key="__reset__" class="text-link" href="#/catalog">重置全部筛选</a>
  </TransitionGroup>
</template>

<style scoped>
.cft-main-row, .cft-search-wrap, .active-chips, .unapplied-bar, .filter-actions, .mobile-sheet-head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.cft-search-wrap {
  flex: 1;
  gap: 0;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-control);
}
.cft-search-wrap:focus-within { outline: var(--focus-width) solid var(--focus-color); outline-offset: var(--focus-offset); }
.cft-search-wrap input { flex: 1; min-width: 0; padding: 8px 12px; border: 0; outline: 0; font-size: var(--font-table); }
.cft-search-wrap input::-webkit-search-cancel-button { appearance: none; }
.cft-search-wrap kbd { margin-right: 10px; color: var(--color-text-muted); }
.cft-toggle-btn, .search-submit, .filter-submit-btn, .chip-remove, .spec-value-input {
  padding: 7px 12px;
  min-height: 40px;
  border-radius: var(--radius-control);
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  color: var(--color-text);
  font-size: var(--font-table);
}
.search-submit, .filter-submit-btn { color: var(--color-on-primary); background: var(--color-primary); border-color: transparent; }
.search-submit { border-radius: 0 7px 7px 0; }
.search-submit:hover, .filter-submit-btn:hover { background: var(--color-primary-hover); }
.search-clear-btn { width: 36px; font-size: 18px; }
.cft-toggle-btn[aria-expanded="true"], .chip-remove { color: var(--color-primary); background: var(--color-selected); border-color: var(--color-primary-border); }
.chip-remove { white-space: normal; overflow-wrap: anywhere; min-width: 0; max-width: 100%; min-height: 34px; }
.active-chips, .unapplied-bar, .filter-actions { flex-wrap: wrap; }
.filter-chip-enter-active, .filter-chip-leave-active { transition: opacity var(--duration-micro) var(--ease-micro); }
.filter-chip-enter-from, .filter-chip-leave-to { opacity: 0; }
.text-link { min-height: 36px; display: inline-flex; align-items: center; color: var(--color-primary); padding: 4px 8px; font-size: var(--font-table); }
.text-link:hover { text-decoration: underline; }
.unapplied-bar, .filter-actions span { color: var(--color-warning); font-size: var(--font-auxiliary); }
.filter-panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 16px;
  background: var(--color-surface);
  border-radius: var(--radius-panel);
  border: 1px solid var(--color-border);
}
.select-group, .spec-filter-row { display: grid; gap: 8px; grid-template-columns: repeat(4, minmax(0, 1fr)); }
.spec-filter-row { grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 2fr) auto; margin-top: 12px; }
.spec-filters-fold { margin-top: 16px; }
.spec-filters-fold summary { cursor: pointer; font-weight: 600; font-size: var(--font-table); }
.spec-value-input { min-width: 0; width: 100%; }
.spec-filters-note, .spec-issue, .filter-error { grid-column: 1 / -1; font-size: var(--font-auxiliary); line-height: var(--line-auxiliary); color: var(--color-secondary); }
.spec-issue, .filter-error { color: var(--color-danger); }
.filter-actions { margin-top: 12px; justify-content: flex-end; }
.filter-actions span { margin-right: auto; }
.filter-sheet { margin: auto auto 0; width: min(100%, 720px); max-width: 100%; max-height: 94dvh; padding: 0; border: 0; border-radius: 16px 16px 0 0; overscroll-behavior: contain; overflow: auto; background: var(--color-surface); color: var(--color-text); }
.filter-sheet:not([open]) { display: none; }
.filter-sheet::backdrop { background: var(--color-scrim-mobile); }
.filter-sheet .filter-panel { border: 0; padding-block: 0; }
.filter-sheet .spec-value-input { font-size: 16px; }
.filter-sheet .select-group, .filter-sheet .spec-filter-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.filter-sheet .spec-issue { grid-column: 1 / -1; }
.mobile-sheet-head, .filter-sheet .filter-actions { position: sticky; z-index: 2; background: var(--color-surface); padding-block: 8px; }
.mobile-sheet-head { top: 0; justify-content: space-between; border-bottom: 1px solid var(--color-border); }
.filter-sheet .filter-actions { bottom: 0; padding-bottom: calc(8px + env(safe-area-inset-bottom, 0px)); border-top: 1px solid var(--color-border); }
@container catalog-results (max-width: 768px) {
  .cft-main-row { position: sticky; top: 0; z-index: 5; background: var(--color-canvas); padding-block: 4px; }
  .cft-search-wrap input, .spec-value-input { font-size: 16px; }
  .cft-search-wrap kbd { display: none; }
  .cft-toggle-btn, .search-submit { padding-inline: 8px; }
}
@media (pointer: coarse) {
  button, .text-link, .filter-panel :deep(.app-select__trigger) { min-height: 44px; min-width: 44px; }
  .filter-panel :deep(.app-select__trigger) { font-size: 14px; }
}
</style>
