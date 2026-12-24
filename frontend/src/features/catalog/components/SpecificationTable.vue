<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { specLabel, type CatalogSpecification } from '../types'
import { storefrontUi } from '../ui-actions'
const props = defineProps<{ specifications: CatalogSpecification[]; skuId?: string }>()
const showAll = ref(false)
const knownSpecs = computed(() => props.specifications.filter(item => item.quality === 'known'))
const hiddenCount = computed(() => props.specifications.length - knownSpecs.value.length)
const visibleSpecs = computed(() => (showAll.value ? props.specifications : knownSpecs.value))

watch(() => [storefrontUi.highlightedSpec, props.skuId, props.specifications], async () => {
  const spec = props.specifications.find(item => storefrontUi.highlightedSpec === `${props.skuId}:${item.id}`)
  if (!spec) return
  if (spec.quality !== 'known') showAll.value = true
  await nextTick()
  const row = document.getElementById(`catalog-spec-${props.skuId}-${spec.id}`)
  row?.focus({ preventScroll: true })
  row?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}, { immediate: true })
</script>
<template>
  <section class="section-card">
    <div class="spec-section-head">
      <div>
        <h2>规格及依据</h2>
        <p class="catalog-reading-note">按商品实际已核实属性动态展示；未提供不等于不支持，资料差异不代表参数优劣。</p>
      </div>
      <button
        v-if="hiddenCount > 0"
        type="button"
        class="btn-secondary spec-toggle-btn"
        @click="showAll = !showAll"
      >
        {{ showAll ? '仅看已核实属性' : `查看其余 ${hiddenCount} 项未提供/不适用` }}
      </button>
    </div>
    <div v-if="visibleSpecs.length" class="table-wrap" tabindex="0" role="region" aria-label="商品规格及资料依据，可横向滚动">
      <table class="spec-table">
        <thead>
          <tr><th>技术参数</th><th>资料给出的值</th><th>来源与说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in visibleSpecs" :id="`catalog-spec-${skuId}-${item.id}`" :key="item.id" tabindex="-1" :class="{ 'is-highlighted': storefrontUi.highlightedSpec === `${skuId}:${item.id}` }">
            <th>{{ item.label }}</th>
            <td>{{ specLabel(item) }}</td>
            <td>
              <details v-if="item.source_title" class="excerpt-details">
                <summary>{{ item.source_title }}{{ item.page_start ? ` · PDF第${item.page_start}页` : '' }}</summary>
                <p>{{ item.source_excerpt }}</p>
                <a v-if="item.source_url" :href="item.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a>
              </details>
              <span v-else>{{ item.quality === 'not_applicable' ? '该项不适用' : '没有已登记的确定资料' }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="catalog-reading-note">该商品暂未登记已核实规格属性。</p>
  </section>
</template>
<style scoped>
.spec-section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.spec-toggle-btn {
  font-size: 12.5px;
  padding: 6px 12px;
  white-space: nowrap;
}
</style>
