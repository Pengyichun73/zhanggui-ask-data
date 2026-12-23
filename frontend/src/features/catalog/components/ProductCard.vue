<script setup lang="ts">
import { computed } from 'vue'
import type { CatalogAttribute, CatalogSku } from '../types'
import { specLabel } from '../types'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'
const props = defineProps<{ sku: CatalogSku; search: string; priority?: CatalogAttribute[] }>()
const summary = computed(() => {
  const specs = props.sku.specifications
  const priority = (props.priority ?? []).filter(attribute => attribute.category_id === props.sku.category_id)
  return [...priority, ...specs.filter(spec => !priority.some(attribute => attribute.id === spec.id))].slice(0, 3).map(attribute => {
    const spec = specs.find(item => item.id === attribute.id)
    return { id: attribute.id, label: attribute.label, text: spec ? specLabel(spec) : '未提供', unknown: !spec || spec.quality === 'unknown' }
  })
})
defineEmits<{ ask: [skuId: string]; preview: [skuId: string] }>()
</script>
<template>
  <article class="product-card">
    <div class="card-stage"><ProductGallery :path="sku.image_path" :images="sku.images" :name="sku.name" :category-id="sku.category_id" :category-name="sku.category_name"><span class="card-cat-tag">{{ sku.category_name }}</span><span class="card-doc-badge is-kb">{{ sku.document_count }} 份资料</span></ProductGallery><button type="button" class="card-preview-hit" :aria-label="`快速预览 ${sku.name}`" @click="$emit('preview', sku.sku_id)"></button></div>
    <div class="card-body">
      <div class="card-head">
        <div class="card-meta-row"><span class="card-brand">{{ sku.brand }}</span><span class="card-model">{{ sku.model_code }}</span></div>
        <h2 class="card-title"><button type="button" @click="$emit('preview', sku.sku_id)">{{ sku.name }}</button></h2>
      </div>
      <dl class="spec-list"><div v-for="item in summary" :key="item.id" class="spec-row"><dt>{{ item.label }}</dt><dd :class="['spec-val', { 'spec-unknown': item.unknown }]" :title="item.text">{{ item.text }}</dd></div></dl>
      <div class="card-footer-actions">
        <SelectionButtons :sku-id="sku.sku_id" :detail-href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`" @ask="$emit('ask', sku.sku_id)" />
        <a class="card-detail-link" :href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`">详情 →</a>
      </div>
    </div>
  </article>
</template>
