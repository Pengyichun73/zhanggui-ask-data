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
const mobileSheetOpen = ref(false)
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
function onWindowKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && mobileSheetOpen.value) {
    mobileSheetOpen.value = false
    return
  }
  focusSearch(event)
}
function focusSearch(event: KeyboardEvent) {
  if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.isComposing || document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')) return
  if (event.target instanceof Element && event.target.closest('input, textarea, select, button, [contenteditable]:not([contenteditable="false"]), [role="combobox"]')) return
  event.preventDefault()
  searchInput.value?.focus()
}
onMounted(() => window.addEventListener('keydown', onWindowKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onWindowKeydown))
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
    mobileSheetOpen.value = false
    window.location.hash = catalogHref({ ...draft.value, offset: 0 }).slice(1)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '筛选条件无效。' }
}
</script>
<template>
  <div class="catalog-filter-toolbar">
    <div class="cft-main-row">
      <div class="cft-search-wrap">
        <svg class="search-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <circle cx="11" cy="11" r="8" />
          <path d="m21 21-4.3-4.3" />
        </svg>
        <input
          v-model="draft.q"
          aria-label="商品关键词快速搜索"
          type="search"
          maxlength="200"
          placeholder="搜索型号、品牌或规格…"
          @keydown.enter.prevent="submit"
        />
        <button v-if="draft.q" type="button" class="search-clear-btn" aria-label="清空关键词" @click="draft.q = ''; submit()">×</button>
      </div>
      <div class="cft-actions">
        <button
          v-if="metadataReady && requirementsEnabled"
          type="button"
          :class="['cft-toggle-btn', { 'is-active': aiDraftOpen }]"
          :aria-expanded="aiDraftOpen"
          @click="aiDraftOpen = !aiDraftOpen"
        >
          AI 描述需求选型
        </button>
        <button
          type="button"
          :class="['cft-toggle-btn', { 'is-active': advancedOpen }]"
          :aria-expanded="advancedOpen"
          @click="advancedOpen = !advancedOpen"
        >
          {{ advancedOpen ? '收起筛选' : '更多筛选' }}<template v-if="chips.length"> · {{ chips.length }}</template>
        </button>
      </div>
    </div>
    <Transition name="cft-slide">
      <div v-if="aiDraftOpen && metadataReady && requirementsEnabled" class="cft-ai-drawer">
        <RequirementDraft :query="query" :categories="requirementCategories" :metadata="metadata" />
      </div>
    </Transition>
  </div>
  <div class="mobile-filter-bar">
    <div class="search-box mobile-search-box">
      <svg class="search-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
        <circle cx="11" cy="11" r="8" />
        <path d="m21 21-4.3-4.3" />
      </svg>
      <input
        v-model="draft.q"
        aria-label="移动端商品关键词搜索"
        type="search"
        maxlength="200"
        placeholder="搜索型号、品牌或规格…"
        @keydown.enter.prevent="submit"
      />
      <button v-if="draft.q" type="button" class="search-clear-btn" aria-label="清空关键词" @click="draft.q = ''; submit()">×</button>
    </div>
    <button
      type="button"
      class="mobile-sheet-trigger"
      :aria-expanded="mobileSheetOpen"
      @click="mobileSheetOpen = true"
    >
      <span>筛选</span>
      <span v-if="chips.length" class="mobile-chip-count">{{ chips.length }}</span>
    </button>
  </div>

  <div v-if="mobileSheetOpen" class="mobile-filter-backdrop" @click="mobileSheetOpen = false"></div>
  <form v-show="advancedOpen || mobileSheetOpen" class="filter-panel" :class="{ 'is-mobile-open': mobileSheetOpen }" aria-label="商品多条件筛选" @submit.prevent="submit">
    <div class="mobile-sheet-head">
      <div class="mobile-sheet-handle" aria-hidden="true"></div>
      <div class="mobile-sheet-title-row">
        <strong>多条件筛选</strong>
        <button type="button" class="mobile-sheet-close" aria-label="关闭筛选抽屉" @click="mobileSheetOpen = false">完成</button>
      </div>
    </div>
    <DomainStrip v-if="metadata" :metadata="metadata" :query="query" />

    <div class="filter-row">
      <div class="search-box">
        <svg class="search-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <circle cx="11" cy="11" r="8" />
          <path d="m21 21-4.3-4.3" />
        </svg>
        <input
          ref="searchInput"
          v-model="draft.q"
          aria-label="商品、品牌或型号"
          type="search"
          maxlength="200"
          placeholder="搜索型号、品牌或关键规格（按 / 聚焦）"
        />
        <button v-if="draft.q" type="button" class="search-clear-btn" aria-label="清空关键词" @click="draft.q = ''; searchInput?.focus()">×</button>
        <span v-else class="kbd-hint">/</span>
      </div>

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
        <button type="submit" class="filter-submit-btn">{{ unapplied ? '应用修改' : '筛选' }}</button>
      </div>
    </div>

    <div v-if="unapplied" class="unapplied-bar" role="status">
      <span>筛选条件已修改，点击“应用修改”更新列表。</span>
      <button type="button" class="text-link" @click="resetDraft">撤销修改</button>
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
          :inputmode="meta(filter)?.value_type === 'number' ? 'decimal' : 'text'"
          maxlength="255"
          placeholder="填写资料中的值"
        />
        <button type="button" class="text-link" :aria-label="`移除第${index + 1}项规格条件`" @click="draft.filters.splice(index, 1)">移除</button>
      </div>
      <button type="button" class="text-link add-spec-btn" :disabled="!attributes.length || draft.filters.length >= 10" @click="addFilter">+ 添加规格条件</button>
    </details>

    <TransitionGroup v-if="chips.length" name="filter-chip" tag="div" class="active-chips" role="group" aria-label="已生效筛选条件">
      <button v-for="chip in chips" :key="chip.id" type="button" class="chip-remove" :aria-label="`移除条件：${chip.label}`" @click="removeChip(chip.id)">
        {{ chip.label }} <span aria-hidden="true">×</span>
      </button>
      <a key="__reset__" class="text-link reset-all-link" href="#/catalog">重置全部筛选</a>
    </TransitionGroup>

    <Transition name="slide-fade">
      <p v-if="error" class="filter-error form-error-hint" role="alert">{{ error }}</p>
    </Transition>
  </form>
</template>
<style scoped>
.catalog-filter-toolbar {
  display: grid;
  gap: 10px;
  margin-bottom: 12px;
}
.cft-main-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.cft-search-wrap {
  position: relative;
  flex: 1 1 260px;
  min-width: 0;
  display: flex;
  align-items: center;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 12px;
  padding: 0 12px;
  height: 42px;
  box-shadow: var(--shadow-card);
}
.cft-search-wrap:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px var(--color-primary-halo);
}
.cft-search-wrap input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  padding: 0 8px;
  font-size: 14px;
  color: var(--color-text);
  outline: none;
}
.cft-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cft-toggle-btn {
  height: 42px;
  padding: 0 15px;
  border-radius: 12px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 160ms ease;
}
.cft-toggle-btn:hover {
  border-color: var(--color-primary);
  color: var(--color-text);
}
.cft-toggle-btn.is-active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.cft-ai-drawer {
  padding-top: 2px;
}
.cft-slide-enter-active,
.cft-slide-leave-active {
  transition: opacity 200ms ease, transform 220ms cubic-bezier(0.16, 1, 0.3, 1);
}
.cft-slide-enter-from,
.cft-slide-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
.filter-panel {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  padding: 14px 16px;
  display: grid;
  gap: 12px;
  box-shadow: none;
}
.mobile-filter-bar,
.mobile-filter-backdrop,
.mobile-sheet-head {
  display: none;
}
@media (max-width: 768px) {
  .mobile-filter-bar {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
  }
  .mobile-search-box {
    flex: 1 1 auto;
    min-width: 0;
  }
  .mobile-sheet-trigger {
    flex: 0 0 auto;
    height: 36px;
    padding: 0 12px;
    border-radius: 8px;
    border: 1px solid var(--color-border-strong);
    background: var(--color-surface);
    color: var(--color-text);
    font-size: 13px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    white-space: nowrap;
  }
  .mobile-chip-count {
    min-width: 18px;
    height: 18px;
    padding: 0 5px;
    border-radius: 999px;
    background: var(--color-primary);
    color: var(--color-on-primary);
    font-size: 11px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .mobile-filter-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 68;
    background: var(--color-scrim, rgba(15, 23, 42, 0.42));
    backdrop-filter: blur(4px);
    -webkit-backdrop-filter: blur(4px);
    overscroll-behavior: contain;
  }
  .filter-panel {
    display: none;
  }
  .filter-panel.is-mobile-open {
    display: grid;
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 70;
    max-height: 85dvh;
    overflow-y: auto;
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
    border-radius: 16px 16px 0 0;
    border-bottom: 0;
    padding: 8px 16px calc(16px + env(safe-area-inset-bottom));
    box-shadow: 0 -12px 32px rgba(15, 23, 42, 0.18);
  }
  .mobile-sheet-head {
    display: grid;
    gap: 8px;
    position: sticky;
    top: 0;
    background: var(--color-surface);
    padding-bottom: 8px;
    border-bottom: 1px solid var(--color-border);
    z-index: 2;
  }
  .mobile-sheet-handle {
    width: 38px;
    height: 4px;
    border-radius: 999px;
    background: var(--color-border-strong);
    margin: 2px auto 0;
  }
  .mobile-sheet-title-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 14px;
    color: var(--color-text);
  }
  .mobile-sheet-close {
    border: 0;
    background: transparent;
    color: var(--color-primary);
    font-size: 13px;
    font-weight: 600;
    padding: 4px 6px;
    cursor: pointer;
  }
  .filter-panel.is-mobile-open .select-group {
    display: grid;
    grid-template-columns: 1fr;
    gap: 8px;
    width: 100%;
  }
  .filter-panel.is-mobile-open .filter-submit-btn {
    width: 100%;
    height: 40px;
  }
}

.filter-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.search-box {
  flex: 1 1 240px;
  min-width: 220px;
  height: 36px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.search-box:hover {
  border-color: var(--color-secondary);
}
.search-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.search-icon {
  flex-shrink: 0;
}
.search-box input {
  width: 100%;
  min-width: 0;
  height: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  color: var(--color-text);
  font-size: 13px;
}
.search-box input:focus,
.search-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.search-box input::placeholder {
  color: var(--color-secondary);
}
.kbd-hint {
  font-family: "SFMono-Regular", ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: var(--color-secondary);
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  flex-shrink: 0;
}
.search-clear-btn {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 15px;
  line-height: 1;
  display: grid;
  place-items: center;
  cursor: pointer;
}
.search-clear-btn:hover {
  background: var(--color-selected);
  color: var(--color-primary);
}

.select-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.select-group :deep(.app-select) {
  min-width: 124px;
}
.select-group :deep(.app-select__trigger) {
  height: 36px;
  min-height: 36px;
  padding: 0 10px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  box-shadow: none;
}
.select-group :deep(.app-select__trigger:hover:not(:disabled)) {
  border-color: var(--color-secondary);
}
.select-group :deep(.app-select.is-open .app-select__trigger),
.select-group :deep(.app-select__trigger:focus-visible) {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
  outline: none;
}

.filter-submit-btn {
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.filter-submit-btn:hover {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}

.unapplied-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 12px;
  border-radius: 8px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary-hover);
  font-size: 12.5px;
}

.spec-filters-fold {
  border-top: 1px solid color-mix(in srgb, var(--color-shadow) 6%, transparent);
  padding-top: 10px;
}
.spec-filters-fold summary {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-secondary);
  cursor: pointer;
  user-select: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.spec-filters-fold summary:hover {
  color: var(--color-text);
}
.spec-filters-note {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--color-secondary);
}
.spec-filter-row {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(100px, 1fr) minmax(0, 2fr) auto;
  gap: 8px;
  align-items: center;
  margin-top: 10px;
}
.spec-value-input {
  height: 36px;
  min-width: 0;
  padding: 0 10px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  outline: none;
}
.spec-value-input:focus {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.add-spec-btn {
  margin-top: 8px;
  color: var(--color-primary);
  font-weight: 500;
}
.add-spec-btn:disabled {
  color: var(--color-secondary);
  cursor: not-allowed;
}

.active-chips {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.filter-chip-enter-active,
.filter-chip-leave-active {
  transition: opacity var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.filter-chip-move {
  transition: transform var(--duration-panel) var(--ease-tactile);
}
.filter-chip-enter-from,
.filter-chip-leave-to {
  opacity: 0;
  transform: scale(0.92) translateY(2px);
}
.filter-chip-leave-active {
  position: absolute;
  pointer-events: none;
}
@media (prefers-reduced-motion: reduce) {
  .filter-chip-enter-active,
  .filter-chip-leave-active,
  .filter-chip-move {
    transition: none;
  }
}
.chip-remove {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.chip-remove:hover {
  background: var(--color-selected);
}
.text-link {
  border: 0;
  background: none;
  padding: 2px 6px;
  color: var(--color-secondary);
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
}
.text-link:hover {
  color: var(--color-primary);
}
.reset-all-link {
  margin-left: auto;
}
.filter-error {
  margin: 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12.5px;
}

@media (max-width: 680px) {
  .select-group {
    width: 100%;
  }
  .select-group :deep(.app-select) {
    flex: 1 1 140px;
  }
  .filter-submit-btn {
    width: 100%;
  }
  .spec-filter-row {
    grid-template-columns: 1fr 1fr;
  }
  .spec-filter-row > :first-child {
    grid-column: 1 / -1;
  }
}
</style>
