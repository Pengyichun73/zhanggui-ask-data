<script setup lang="ts">
import type { CatalogSku } from '../types'
import { specLabel } from '../types'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'
defineProps<{ sku: CatalogSku; search: string }>()
</script>
<template>
  <article class="catalog-product-card">
    <ProductGallery :path="sku.image_path" :images="sku.images" :name="sku.name" :category-id="sku.category_id" :category-name="sku.category_name" />
    <span class="catalog-demo-label">厂商资料整理</span><h2><a :href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`">{{ sku.name }}</a></h2>
    <p class="catalog-product-model">{{ sku.brand }} · {{ sku.model_code }}</p>
    <dl class="catalog-card-specs"><div v-for="specification in sku.specifications.slice(0, 3)" :key="specification.id"><dt>{{ specification.label }}</dt><dd>{{ specLabel(specification) }}</dd></div></dl>
    <div class="catalog-card-bottom"><span>{{ sku.document_count }} 项资料元信息</span><a :href="`#/catalog/sku/${encodeURIComponent(sku.sku_id)}${search ? '?' + search : ''}`" :aria-label="`查看${sku.name}详情`">查看详情</a></div>
    <SelectionButtons :sku-id="sku.sku_id" />
  </article>
</template>
