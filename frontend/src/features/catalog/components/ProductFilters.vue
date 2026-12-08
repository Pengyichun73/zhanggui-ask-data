<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CatalogCategory, CatalogQuery, SpecFilter } from '../types'
import { catalogHref } from '../catalog-query'

const props = defineProps<{ query: CatalogQuery; categories: CatalogCategory[]; metadataReady: boolean }>()
const draft = ref<CatalogQuery>({ ...props.query, filters: props.query.filters.map(item => ({ ...item })) })
const error = ref('')
watch(() => props.query, value => { draft.value = { ...value, filters: value.filters.map(item => ({ ...item })) }; error.value = '' })
const attributes = computed(() => props.categories.find(item => item.id === draft.value.category_id)?.attributes.filter(item => item.filterable) ?? [])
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
    window.location.hash = catalogHref({ ...draft.value, offset: 0 }).slice(1)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '筛选条件无效。' }
}
</script>
<template>
  <form class="catalog-filters" aria-label="商品搜索与筛选" @submit.prevent="submit">
    <div class="catalog-filter-fields">
      <label>类目<select v-model="draft.category_id" :disabled="!metadataReady" @change="changeCategory"><option :value="null">全部类目</option><option v-if="draft.category_id && !categories.some(item => item.id === draft.category_id)" :value="draft.category_id">所选类目待核对</option><option v-for="category in categories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
      <label>关键词<input v-model="draft.q" type="search" maxlength="200" placeholder="输入品牌或型号" /></label>
      <label>排序<select v-model="draft.sort"><option value="name_asc">名称排序</option><option value="model_asc">型号排序</option></select></label>
    </div>
    <details class="catalog-spec-filters" :open="draft.filters.length > 0"><summary>规格筛选 <span v-if="draft.filters.length">· {{ draft.filters.length }} 项</span></summary>
      <p class="catalog-reading-note">先选择具体类目；仅筛选资料已提供的规格，数值使用标注的规范单位。</p>
      <div v-for="(filter, index) in draft.filters" :key="index" class="catalog-filter-row">
        <label><span class="sr-only">属性</span><select v-model="filter.attribute_id" :disabled="!metadataReady" @change="changeAttribute(filter)"><option v-if="!meta(filter)" :value="filter.attribute_id">原属性已不可用</option><option v-for="item in attributes" :key="item.id" :value="item.id">{{ item.label }}{{ item.canonical_unit ? `（${item.canonical_unit}）` : '' }}</option></select></label>
        <label><span class="sr-only">操作</span><select v-model="filter.operator"><option value="eq">等于</option><template v-if="meta(filter)?.value_type === 'number'"><option value="gte">大于等于</option><option value="lte">小于等于</option></template></select></label>
        <label><span class="sr-only">规格值</span><select v-if="meta(filter)?.value_type === 'boolean'" v-model="filter.value"><option :value="true">是</option><option :value="false">否</option></select><input v-else v-model="filter.value" :inputmode="meta(filter)?.value_type === 'number' ? 'decimal' : 'text'" maxlength="255" placeholder="填写资料中的值" /></label>
        <button type="button" class="catalog-text-button" :aria-label="`移除第${index + 1}项规格条件`" @click="draft.filters.splice(index, 1)">移除</button>
      </div>
      <button type="button" class="catalog-text-button" :disabled="!attributes.length || draft.filters.length >= 10" @click="addFilter">添加规格条件</button>
    </details>
    <div class="catalog-filter-actions"><button type="submit" class="button primary">应用筛选</button><a class="catalog-text-button" href="#/catalog">清空条件</a><label>每页<select v-model="draft.limit"><option v-if="![20, 50, 100].includes(draft.limit)" :value="draft.limit">{{ draft.limit }}</option><option :value="20">20</option><option :value="50">50</option><option :value="100">100</option></select></label></div>
    <p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p>
  </form>
</template>
