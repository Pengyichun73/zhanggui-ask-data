<script setup lang="ts">
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import ProductGallery from './ProductGallery.vue'
import SpecificationTable from './SpecificationTable.vue'
import RelatedDocuments from './RelatedDocuments.vue'
import SelectionButtons from './SelectionButtons.vue'
import { readCatalogAccess } from '../../../services/catalog-management'

const props = defineProps<{ skuId: string; backHref: string }>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => props.skuId)
const documents = useCatalogRead(signal => catalogClient.documents(props.skuId, signal), () => props.skuId)
const access = useCatalogRead(readCatalogAccess, () => 'catalog-detail-access')
</script>
<template>
  <a class="detail-back tactile" :href="backHref">← 返回商品目录</a>
  <div v-if="detail.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在读取商品详情"></div>
  <section v-else-if="detail.error.value" class="catalog-read-state" role="status"><h1>{{ detail.error.value.status === 404 ? '未找到该商品' : '商品详情暂不可读取' }}</h1><p>{{ detail.error.value.message }}</p><button type="button" class="button secondary" @click="detail.refresh">重新读取</button></section>
  <template v-else-if="detail.data.value">
    <section class="detail-hero"><ProductGallery :path="detail.data.value.image_path" :images="detail.data.value.images" :name="detail.data.value.name" :category-id="detail.data.value.category_id" :category-name="detail.data.value.category_name" detail /><div class="detail-info"><div class="card-brand">{{ detail.data.value.category_name }} · {{ detail.data.value.brand }} · 厂商资料整理</div><h1>{{ detail.data.value.name }}</h1><p class="card-model">{{ detail.data.value.model_code }} · 目录版本 {{ detail.data.value.catalog_version }}</p><p class="detail-desc">{{ detail.data.value.description }}</p><p class="catalog-reading-note">{{ detail.data.value.source_note }}</p><a v-if="detail.data.value.source_url" :href="detail.data.value.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a><SelectionButtons :sku-id="skuId" /><a v-if="access.data.value?.can_manage" class="detail-back tactile" :href="`#/catalog/manage?sku_id=${encodeURIComponent(skuId)}`">维护此商品与图库</a></div></section>
    <SpecificationTable :specifications="detail.data.value.specifications" :sku-id="skuId" />
    <section v-if="documents.loading.value" class="catalog-read-skeleton" role="status" aria-label="正在读取资料元信息"></section>
    <section v-else-if="documents.error.value" class="catalog-read-state" role="status"><h2>资料元信息暂不可读</h2><p>{{ documents.error.value.message }}</p><button type="button" class="button secondary" @click="documents.refresh">重新读取资料</button></section>
    <RelatedDocuments v-else :documents="documents.data.value ?? []" />
    <section v-if="detail.data.value.legacy_links.length" class="section-card"><h2>历史商品对应说明</h2><p class="catalog-reading-note">以下仅为目录与历史 SKU 的对应记录，不授予客户或订单权限。</p><article v-for="link in detail.data.value.legacy_links" :key="`${link.source_system}:${link.source_sku_id}`" class="catalog-document-item"><span class="catalog-demo-label">{{ link.demo_mapping ? '演示映射 · 非实物核验' : '已登记映射，适用性仍须核对' }}</span><p>{{ link.basis }}</p></article></section>
  </template>
</template>
