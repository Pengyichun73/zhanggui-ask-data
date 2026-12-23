<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../useCatalogRead'
import { readSelectionDetails } from '../selection-export'
import { compareSpecifications } from '../comparison'
import { comparisonHref, selection } from '../selection-store'
import SelectionButtons from './SelectionButtons.vue'
import RequirementComparison from './RequirementComparison.vue'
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
  <div class="view-header"><div><h1>规格对比</h1><p class="view-subtitle">最多4个同类型号；差异不代表更优，未知不等于不支持。</p></div><a class="btn-secondary tactile" href="#/catalog">返回目录选择型号</a></div>
  <section v-if="ids.length < 2" class="catalog-read-state"><h2>还需要同类型号</h2><p>请选择2至4条同类目录记录；不会用占位商品补齐。</p><a href="#/catalog">返回目录</a></section>
  <div v-else-if="read.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在并行读取所选型号"></div>
  <section v-else-if="read.error.value" class="catalog-read-state" role="alert"><h2>对比资料暂不可读取</h2><p>{{ read.error.value.message }}</p><button type="button" class="button secondary" @click="read.refresh">重新读取</button></section>
  <template v-else-if="read.data.value">
    <section v-if="comparison.reason" class="catalog-read-state"><h2>暂不能生成规格对比</h2><p>{{ comparison.reason }}</p></section>
    <div class="selection-models"><article v-for="item in read.data.value" :key="item.sku_id"><a :href="`#/catalog/sku/${item.sku_id}`">{{ item.brand }} · {{ item.model_code }}</a><p>目录版本 {{ item.catalog_version }}</p><SelectionButtons :sku-id="item.sku_id" /><button type="button" class="catalog-text-button" @click="remove(item.sku_id)">从本次对比移除</button></article></div>
    <RequirementComparison :models="read.data.value" />
    <template v-if="comparison.rows.length">
      <p class="catalog-reading-note" role="status">当前对比 {{ read.data.value.length }} 个型号，展示 {{ rows.length }} / {{ comparison.rows.length }} 项规格。{{ onlyDifferences ? '已隐藏相同项；不同不代表更优。' : '包含相同、不同及待核对项。' }}窄屏可在表格内横向滚动。</p>
      <section class="section-card"><div class="compare-toolbar"><button type="button" class="toggle-chip tactile" :aria-pressed="onlyDifferences" @click="onlyDifferences = !onlyDifferences">仅看不同及未确认项</button><button type="button" class="btn-secondary tactile" @click="read.refresh">重新读取当前目录</button></div>
      <div class="table-wrap" role="region" aria-label="商品规格对比表，可横向滚动" tabindex="0"><table class="spec-table compare-table"><caption class="sr-only">仅使用厂商资料整理的同类规格，不给出优劣或兼容性保证</caption><thead><tr><th scope="col">规格与状态</th><th v-for="item in read.data.value" :key="item.sku_id" scope="col">{{ item.model_code }}</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id" :class="{ 'is-diff': row.status !== 'same' }"><th scope="row">{{ row.label }}<small :class="['comparison-status', row.status]">{{ row.statusLabel }}</small></th><td v-for="(value, index) in row.values" :key="index"><span>{{ value.text }}</span><details v-if="value.spec?.source_title" class="excerpt-details"><summary>资料依据</summary><p>{{ value.spec.source_title }}<span v-if="value.spec.page_start"> · PDF第{{ value.spec.page_start }}<template v-if="value.spec.page_end && value.spec.page_end !== value.spec.page_start">–{{ value.spec.page_end }}</template>页</span></p><blockquote>{{ value.spec.source_excerpt }}</blockquote><a v-if="value.spec.source_url" :href="value.spec.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a></details><small v-else>暂无确定来源</small></td></tr></tbody></table></div>
      <p v-if="!rows.length" class="catalog-reading-note">当前没有不同或未确认的规格；这不代表产品完全等同或可以互换。</p>
      <p class="compare-legend">不同项包含未知或不可比状态，不代表优劣；来源可展开核对。</p></section>
    </template>
  </template>
</template>

<style scoped>
.compare-table th:first-child { position: sticky; left: 0; z-index: 1; background: #ffffff; border-right: 1px solid rgba(15, 23, 42, 0.09); }
.compare-table thead th:first-child { background: #f1f5f9; }
.compare-table tbody tr.is-diff th:first-child,
.compare-table tbody tr.is-diff td { background: #eff6ff; }
.compare-table tbody th:first-child { max-width: 190px; }
.compare-table .comparison-status { display: inline-block; margin-top: 4px; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; background: #f1f5f9; color: #475569; }
.compare-table .comparison-status.different { background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; }
.compare-table .comparison-status.incomplete,
.compare-table .comparison-status.incomparable { background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }
</style>
