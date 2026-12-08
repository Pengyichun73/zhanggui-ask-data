<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../useCatalogRead'
import { readSelectionDetails } from '../selection-export'
import { compareSpecifications } from '../comparison'
import { comparisonHref, selection } from '../selection-store'
import SelectionButtons from './SelectionButtons.vue'
const props = defineProps<{ ids: string[] }>()
const onlyDifferences = ref(false)
const read = useCatalogRead(signal => readSelectionDetails(props.ids, signal), () => props.ids.length >= 2 ? props.ids.join(',') : null)
const comparison = computed(() => compareSpecifications(read.data.value ?? []))
const rows = computed(() => comparison.value.rows.filter(row => !onlyDifferences.value || row.status !== 'same'))
function remove(id: string) {
  const ids = props.ids.filter(value => value !== id)
  selection.compareIds = ids
  window.location.hash = comparisonHref(ids).slice(1)
}
</script>
<template>
  <div class="catalog-heading"><div><span class="catalog-demo-label">确定性规格对比 · 非交易</span><h1>规格对比</h1><p>最多4个同类型号；差异不代表更优，未知不等于不支持。</p></div><a class="catalog-text-button" href="#/catalog">返回目录选择型号</a></div>
  <section v-if="ids.length < 2" class="catalog-read-state"><h2>还需要同类型号</h2><p>请选择2至4条同类目录记录；不会用占位商品补齐。</p><a href="#/catalog">返回目录</a></section>
  <div v-else-if="read.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在并行读取所选型号"></div>
  <section v-else-if="read.error.value" class="catalog-read-state" role="alert"><h2>对比资料暂不可读取</h2><p>{{ read.error.value.message }}</p><button type="button" class="button secondary" @click="read.refresh">重新读取</button></section>
  <template v-else-if="read.data.value">
    <section v-if="comparison.reason" class="catalog-read-state"><h2>暂不能生成规格对比</h2><p>{{ comparison.reason }}</p></section>
    <div class="selection-models"><article v-for="item in read.data.value" :key="item.sku_id"><a :href="`#/catalog/sku/${item.sku_id}`">{{ item.brand }} · {{ item.model_code }}</a><p>目录版本 {{ item.catalog_version }}</p><SelectionButtons :sku-id="item.sku_id" /><button type="button" class="catalog-text-button" @click="remove(item.sku_id)">从本次对比移除</button></article></div>
    <template v-if="comparison.rows.length">
      <div class="catalog-result-heading"><label><input v-model="onlyDifferences" type="checkbox" />仅看不同及未确认项</label><button type="button" class="catalog-text-button" @click="read.refresh">重新读取当前目录</button></div>
      <div class="selection-comparison-scroll" role="region" aria-label="商品规格对比表，可横向滚动" tabindex="0"><table><caption class="sr-only">仅使用厂商资料整理的同类规格，不给出优劣或兼容性保证</caption><thead><tr><th scope="col">规格与状态</th><th v-for="item in read.data.value" :key="item.sku_id" scope="col">{{ item.model_code }}</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><th scope="row">{{ row.label }}<small :class="['comparison-status', row.status]">{{ row.statusLabel }}</small></th><td v-for="(value, index) in row.values" :key="index"><span>{{ value.text }}</span><details v-if="value.spec?.source_title"><summary>资料依据</summary><p>{{ value.spec.source_title }}<span v-if="value.spec.page_start"> · PDF第{{ value.spec.page_start }}<template v-if="value.spec.page_end && value.spec.page_end !== value.spec.page_start">–{{ value.spec.page_end }}</template>页</span></p><blockquote>{{ value.spec.source_excerpt }}</blockquote><a v-if="value.spec.source_url" :href="value.spec.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a></details><small v-else>暂无确定来源</small></td></tr></tbody></table></div>
      <p v-if="!rows.length" class="catalog-reading-note">当前没有不同或未确认的规格；这不代表产品完全等同或可以互换。</p>
      <div class="comparison-mobile"><section v-for="row in rows" :key="row.id" class="comparison-mobile-row"><h2>{{ row.label }}</h2><span :class="['comparison-status', row.status]">{{ row.statusLabel }}</span><article v-for="(value, index) in row.values" :key="index"><h3>{{ read.data.value[index]?.model_code }}</h3><p>{{ value.text }}</p><details v-if="value.spec?.source_title"><summary>资料依据</summary><p>{{ value.spec.source_title }}<span v-if="value.spec.page_start"> · PDF第{{ value.spec.page_start }}页</span></p><blockquote>{{ value.spec.source_excerpt }}</blockquote><a v-if="value.spec.source_url" :href="value.spec.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a></details><small v-else>暂无确定来源</small></article></section></div>
    </template>
  </template>
</template>
