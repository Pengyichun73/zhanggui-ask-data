<script setup lang="ts">
import { watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { clearCatalogReadCache, useCatalogRead } from '../useCatalogRead'
import ProductGallery from './ProductGallery.vue'
import SpecificationTable from './SpecificationTable.vue'
import RelatedDocuments from './RelatedDocuments.vue'
import SelectionButtons from './SelectionButtons.vue'
import { readCatalogAccess } from '../../../services/catalog-management'
import { catalogCopilotEnabled } from '../copilot-store'
import { preparePurchasedSupport } from '../../../platform'

const props = defineProps<{ skuId: string; backHref: string }>()
defineEmits<{ manual: [] }>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => props.skuId)
const documents = useCatalogRead(signal => catalogClient.documents(props.skuId, signal), () => props.skuId)
const access = useCatalogRead(readCatalogAccess, () => 'catalog-detail-access')

function handleMissingBack() {
  clearCatalogReadCache()
  window.location.hash = props.backHref.replace(/^#/, '') || '/catalog'
}

watch(() => detail.error.value, (err) => {
  if (err && err.status === 404) {
    clearCatalogReadCache()
  }
})
</script>
<template>
  <a class="detail-back tactile" :href="backHref">← 返回商品目录</a>
  <div v-if="detail.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在读取商品详情"></div>
  <div v-else-if="detail.error.value && detail.error.value.status === 404" class="missing-modal-backdrop" role="alertdialog" aria-modal="true" aria-labelledby="missing-sku-title">
    <div class="missing-modal-card">
      <h2 id="missing-sku-title">该商品已下架或不存在</h2>
      <p>{{ detail.error.value.message || '当前商品可能已被管理员下架或编号已变更，已自动清理本地目录缓存。' }}</p>
      <div class="missing-modal-actions">
        <button type="button" class="btn-primary" @click="handleMissingBack">返回商品目录并刷新</button>
      </div>
    </div>
  </div>
  <section v-else-if="detail.error.value" class="catalog-read-state" role="status"><h1>商品详情暂不可读取</h1><p>{{ detail.error.value.message }}</p><button type="button" class="button secondary" @click="detail.refresh">重新读取</button></section>
  <template v-else-if="detail.data.value">
    <section class="detail-hero"><ProductGallery :path="detail.data.value.image_path" :images="detail.data.value.images" :name="detail.data.value.name" :category-id="detail.data.value.category_id" :category-name="detail.data.value.category_name" detail /><div class="detail-info"><div class="card-brand">{{ detail.data.value.category_name }} · {{ detail.data.value.brand }} · 厂商资料整理</div><h1>{{ detail.data.value.name }}</h1><p class="card-model">{{ detail.data.value.model_code }} · 目录版本 {{ detail.data.value.catalog_version }}</p><p class="detail-desc">{{ detail.data.value.description }}</p><p class="catalog-reading-note">{{ detail.data.value.source_note }}</p><a v-if="detail.data.value.source_url" :href="detail.data.value.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a><SelectionButtons :sku-id="skuId" /><a v-if="access.data.value?.can_manage" class="detail-back tactile" :href="`#/catalog/manage?sku_id=${encodeURIComponent(skuId)}`">维护此商品与图库</a></div></section>
    <SpecificationTable :specifications="detail.data.value.specifications" :sku-id="skuId" />
    <section class="section-card"><h2>资料与支持</h2><p>{{ detail.data.value.brand }} · {{ detail.data.value.model_code }}</p>
      <div class="product-support-options">
        <div v-if="catalogCopilotEnabled"><h3>了解规格与用法</h3><p>以当前型号的已登记资料为依据，查看手册说明和引用。</p><button class="btn-secondary tactile" type="button" @click="$emit('manual')">咨询此型号手册</button></div>
        <div><h3>查询已购商品</h3><p>新建独立会话，按本人授权订单核对商品与服务范围。</p><button class="btn-secondary tactile" type="button" @click="preparePurchasedSupport(skuId, detail.data.value.model_code)">我已购买，查询订单服务</button></div>
      </div>
      <p class="catalog-reading-note">点击后打开独立会话并预填只读问题，由你手动发送。订单仅按本人可访问范围查找；历史 SKU 映射可能是演示关系，不代表已核验实物型号。无匹配订单时可继续查看下方厂商资料。</p>
    </section>
    <section v-if="documents.loading.value" class="catalog-read-skeleton" role="status" aria-label="正在读取资料元信息"></section>
    <section v-else-if="documents.error.value" class="catalog-read-state" role="status"><h2>资料元信息暂不可读</h2><p>{{ documents.error.value.message }}</p><button type="button" class="button secondary" @click="documents.refresh">重新读取资料</button></section>
    <RelatedDocuments v-else :documents="documents.data.value ?? []" />
    <section v-if="detail.data.value.legacy_links.length" class="section-card"><h2>历史商品对应说明</h2><p class="catalog-reading-note">以下仅为目录与历史 SKU 的对应记录，不授予客户或订单权限。</p><article v-for="link in detail.data.value.legacy_links" :key="`${link.source_system}:${link.source_sku_id}`" class="catalog-document-item"><span class="catalog-demo-label">{{ link.demo_mapping ? '演示映射 · 非实物核验' : '已登记映射，适用性仍须核对' }}</span><p>{{ link.basis }}</p></article></section>
  </template>
</template>

<style scoped>
.product-support-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: var(--space-16); margin-block: var(--space-16); }
.product-support-options > div { min-width: 0; padding: var(--space-12); border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); }
.product-support-options h3 { font-size: var(--font-table); color: var(--ink-primary); }
.product-support-options p { color: var(--ink-secondary); font-size: var(--font-auxiliary); line-height: var(--line-body); margin-block: var(--space-8); }
.missing-modal-backdrop { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.35); display: flex; align-items: center; justify-content: center; padding: 20px; z-index: 80; }
.missing-modal-card { width: min(100%, 420px); background: #fff; border: 1px solid rgba(15, 23, 42, 0.12); border-radius: 12px; padding: 20px 22px; }
.missing-modal-card h2 { margin: 0 0 8px; font-size: 16px; color: #0f172a; }
.missing-modal-card p { margin: 0 0 16px; font-size: 13.5px; color: #475569; line-height: 1.55; }
.missing-modal-actions { display: flex; justify-content: flex-end; gap: 10px; }
</style>
