<script setup lang="ts">
import type { CatalogSku } from '../types'
import { specLabel } from '../types'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'
defineProps<{ sku: CatalogSku; search: string }>()
defineEmits<{ ask: [skuId: string] }>()
</script>
<template>
  <article class="product-card">
    <ProductGallery :path="sku.image_path" :images="sku.images" :name="sku.name" :category-id="sku.category_id" :category-name="sku.category_name"><span class="card-cat-tag">{{ sku.category_name }}</span><span class="card-doc-badge is-kb">{{ sku.document_count }} 项资料</span></ProductGallery>
    <div class="card-body"><div class="card-head"><div class="card-brand">{{ sku.brand }} · 厂商资料整理</div><h2 class="card-title"><a :href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`">{{ sku.name }}</a></h2><div class="card-model">{{ sku.model_code }}</div></div>
      <dl class="spec-list"><div v-for="specification in sku.specifications.slice(0, 3)" :key="specification.id" class="spec-row"><dt>{{ specification.label }}</dt><dd :class="['spec-val', { 'spec-unknown': specification.quality === 'unknown' }]" :title="specLabel(specification)">{{ specLabel(specification) }}</dd></div></dl>
      <SelectionButtons :sku-id="sku.sku_id" :detail-href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`" @ask="$emit('ask', sku.sku_id)" />
    </div>
  </article>
</template>
