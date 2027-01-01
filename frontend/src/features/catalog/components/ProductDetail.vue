<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import ProductGallery from './ProductGallery.vue'
import SpecificationTable from './SpecificationTable.vue'
import RelatedDocuments from './RelatedDocuments.vue'
import SelectionButtons from './SelectionButtons.vue'
import EvidencePreviewModal from './EvidencePreviewModal.vue'
import type { PurchaseChoice } from '../../../services/commerce-operations'
import CheckoutAvailability from '../../../components/commerce/CheckoutAvailability.vue'
import SandboxOrderModal from './SandboxOrderModal.vue'
import { specLabel, type CatalogDocument, type CatalogSpecification } from '../types'
import { readCatalogAccess } from '../../../services/catalog-management'
import { catalogCopilotEnabled } from '../copilot-store'
import { preparePurchasedSupport } from '../../../platform'

const props = defineProps<{ skuId: string; backHref: string }>()
const emit = defineEmits<{ manual: [skuId: string, model: string, brand?: string] }>()

const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => `detail:${props.skuId}`, { cache: 'no-store' })
const documents = useCatalogRead(signal => catalogClient.documents(props.skuId, signal), () => `documents:${props.skuId}`, { cache: 'no-store' })
const access = useCatalogRead(readCatalogAccess, () => 'catalog-detail-access', { cache: 'no-store' })

const previewSpec = ref<CatalogSpecification | null>(null)
watch(() => detail.data.value, () => { previewSpec.value = null }, { flush: 'sync' })
const previewOpen = computed(() => previewSpec.value !== null)
const checkoutEntry = ref<InstanceType<typeof CheckoutAvailability>>()
const purchaseChoice = shallowRef<PurchaseChoice>()
function openCheckout(choice?: PurchaseChoice) {
  if (detail.data.value?.sku_id !== props.skuId) return
  purchaseChoice.value = choice
  orderModalOpen.value = true
}
const orderModalOpen = ref(false)

const highlightSpecs = computed(() => {
  const known = (detail.data.value?.specifications ?? []).filter(item => item.quality === 'known')
  const verified = known.filter(item => item.evidence_status === 'verified' && item.evidence_origin === 'published_document')
  const contextual = known.filter(item => !(item.evidence_status === 'verified' && item.evidence_origin === 'published_document'))
  return [...verified, ...contextual].slice(0, 4)
})

const completeness = computed(() => {
  const specs = detail.data.value?.specifications ?? []
  const applicable = specs.filter(item => item.quality !== 'not_applicable')
  if (!applicable.length) return null
  const known = applicable.filter(item => item.evidence_status === 'verified' && item.evidence_origin === 'published_document').length
  const contextual = applicable.filter(item => item.quality === 'known' && !(item.evidence_status === 'verified' && item.evidence_origin === 'published_document')).length
  return {
    known,
    contextual,
    total: applicable.length,
    unknown: applicable.length - known - contextual,
    percent: Math.round((known / applicable.length) * 100),
  }
})

function openSpecPreview(spec: CatalogSpecification) {
  previewSpec.value = spec
}

function selectSpecById(attributeId: string) {
  const matched = detail.data.value?.specifications.find(item => item.id === attributeId)
  if (matched) previewSpec.value = matched
}

function openDocumentPreview(doc: CatalogDocument) {
  const specs = detail.data.value?.specifications ?? []
  const matched = specs.find(item => item.quality === 'known' && item.evidence_origin === 'published_document' && item.evidence_link_id === doc.id)
  if (matched) previewSpec.value = matched
}
</script>

<template>
  <div class="detail-topbar">
    <a class="detail-back tactile" :href="backHref">← 返回商品目录</a>
    <a
      v-if="access.data.value?.can_manage"
      class="detail-manage-link tactile"
      :href="`#/catalog/manage?sku_id=${encodeURIComponent(skuId)}`"
    >
      维护此商品与图库
    </a>
  </div>

  <div v-if="detail.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在读取商品详情"></div>

  <section v-else-if="detail.error.value" class="catalog-read-state" role="status">
    <h1>{{ detail.error.value.status === 404 ? '未找到该商品' : '商品详情暂不可读取' }}</h1>
    <p>{{ detail.error.value.message }}</p>
    <button type="button" class="button secondary" @click="detail.refresh">重新读取</button>
  </section>

  <template v-else-if="detail.data.value">
    <section class="detail-hero-v2">
      <div class="hero-gallery-wrap">
        <ProductGallery
          :path="detail.data.value.image_path"
          :images="detail.data.value.images"
          :name="detail.data.value.name"
          :category-id="detail.data.value.category_id"
          :category-name="detail.data.value.category_name"
          detail
        />
      </div>

      <div class="hero-summary-pane">
        <div class="hero-kicker">
          <span class="kicker-chip">{{ detail.data.value.category_name }}</span>
          <span class="kicker-brand">{{ detail.data.value.brand }}</span>
          <span class="kicker-version">目录版本 v{{ detail.data.value.catalog_version }}</span>
        </div>

        <h1 class="hero-title">{{ detail.data.value.name }}</h1>
        <p class="hero-model">
          <code>{{ detail.data.value.model_code }}</code>
          <span v-if="detail.data.value.series">· {{ detail.data.value.series }} 系列</span>
        </p>

        <p class="detail-desc">{{ detail.data.value.description }}</p>

        <div v-if="detail.data.value.semantic_tags?.length" class="semantic-tag-strip" aria-label="受控语义标签">
          <span
            v-for="tag in detail.data.value.semantic_tags"
            :key="tag.tag_key"
            :class="['semantic-tag-pill', `is-${tag.tag_group}`]"
            :title="tag.source_excerpt || tag.display_label"
          >
            {{ tag.display_label }}
          </span>
        </div>

        <div v-if="highlightSpecs.length" class="quick-spec-grid">
          <button
            v-for="item in highlightSpecs"
            :key="item.id"
            type="button"
            class="quick-spec-pill"
            :disabled="!item.source_title"
            :aria-label="`${item.label}：${specLabel(item)}${item.source_title ? '，查看来源依据' : '，暂无来源依据'}`"
            @click="item.source_title ? openSpecPreview(item) : undefined"
          >
            <span class="pill-label">{{ item.label }}</span>
            <strong class="pill-value">{{ specLabel(item) }}</strong>
          </button>
        </div>

        <div v-if="completeness" class="hero-completeness">
          <div class="completeness-meta">
            <span>已发布资料 <strong>{{ completeness.known }}</strong> 项<span v-if="completeness.contextual"> · 目录参考 <strong>{{ completeness.contextual }}</strong> 项</span> · {{ completeness.unknown }} 项待核验</span>
            <strong>{{ completeness.percent }}%</strong>
          </div>
          <div class="completeness-bar-track" aria-hidden="true">
            <span class="completeness-bar-fill" :style="{ width: `${completeness.percent}%` }"></span>
          </div>
        </div>

        <p class="catalog-reading-note">{{ detail.data.value.source_note }}</p>

        <div class="hero-action-bar">
          <button v-if="catalogCopilotEnabled" class="button primary" type="button" @click="emit('manual', skuId, detail.data.value.model_code, detail.data.value.brand)">咨询该商品</button>
          <CheckoutAvailability ref="checkoutEntry" @open="openCheckout" />
          <SelectionButtons :sku-id="skuId" />
          <a
            v-if="detail.data.value.source_url"
            class="hero-ext-link"
            :href="detail.data.value.source_url"
            target="_blank"
            rel="noopener noreferrer"
          >
            厂商官方出处 ↗
          </a>
        </div>
      </div>
    </section>

    <SpecificationTable
      :specifications="detail.data.value.specifications"
      :sku-id="skuId"
      @preview="openSpecPreview"
    />

    <section class="section-card">
      <h2>资料与支持</h2>
      <p class="catalog-reading-note">{{ detail.data.value.brand }} · {{ detail.data.value.model_code }}</p>
      <div class="product-support-options">
        <div v-if="catalogCopilotEnabled">
          <h3>了解规格与用法</h3>
          <p>以当前型号的已登记资料为依据，查看手册说明和引用。</p>
          <button class="btn-secondary tactile" type="button" @click="emit('manual', skuId, detail.data.value.model_code, detail.data.value.brand)">咨询此型号手册</button>
        </div>
        <div>
          <h3>查询已购设备</h3>
          <p>新建独立会话，按本人授权订单核对设备与服务范围。</p>
          <button class="btn-secondary tactile" type="button" @click="preparePurchasedSupport(skuId, detail.data.value.model_code, detail.data.value.brand)">
            我已购买，查询订单服务
          </button>
        </div>
      </div>
      <p class="catalog-reading-note">
        点击后打开独立会话并预填只读问题，由你手动发送。订单仅按本人可访问范围查找；历史 SKU 映射可能是演示关系，不代表已核验实物型号。无匹配订单时可继续查看下方厂商资料。
      </p>
    </section>

    <section v-if="documents.loading.value" class="catalog-read-skeleton" role="status" aria-label="正在读取资料元信息"></section>
    <section v-else-if="documents.error.value" class="catalog-read-state" role="status">
      <h2>资料元信息暂不可读</h2>
      <p>{{ documents.error.value.message }}</p>
      <button type="button" class="button secondary" @click="documents.refresh">重新读取资料</button>
    </section>
    <RelatedDocuments
      v-else
      :documents="documents.data.value ?? []"
      :specifications="detail.data.value.specifications"
      @preview-document="openDocumentPreview"
    />

    <section v-if="detail.data.value.legacy_links.length" class="section-card">
      <h2>历史商品对应说明</h2>
      <p class="catalog-reading-note">以下仅为目录与历史 SKU 的对应记录，不授予客户或订单权限。</p>
      <article
        v-for="link in detail.data.value.legacy_links"
        :key="`${link.source_system}:${link.source_sku_id}`"
        class="catalog-document-item"
      >
        <span class="catalog-demo-label">{{ link.demo_mapping ? '演示映射 · 非实物核验' : '已登记映射，适用性仍须核对' }}</span>
        <p>{{ link.basis }}</p>
      </article>
    </section>

    <EvidencePreviewModal
      :open="previewOpen"
      :sku-id="skuId"
      :spec="previewSpec"
      :all-specs="detail.data.value.specifications"
      @close="previewSpec = null"
      @select-spec="selectSpecById"
      @consult-manual="previewSpec = null; emit('manual', skuId, detail.data.value.model_code, detail.data.value.brand)"
    />

  </template>
  <SandboxOrderModal
    :open="orderModalOpen"
    :purchase-choice="purchaseChoice"
    source-type="sku_detail"
    :items="detail.data.value ? [{
      skuId: detail.data.value.sku_id,
      name: detail.data.value.name,
      modelCode: detail.data.value.model_code,
      brand: detail.data.value.brand,
      quantity: 1,
    }] : []"
    @close="orderModalOpen = false; purchaseChoice = undefined"
    @closed="checkoutEntry?.focus()"
  />
</template>

<style scoped>
.detail-topbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.detail-manage-link { padding: 6px 12px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); color: var(--color-secondary); font-size: 12.5px; font-weight: 600; text-decoration: none; }
.detail-manage-link:hover { border-color: var(--color-primary-border); color: var(--color-primary-hover); }

.detail-hero-v2 {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 28px;
  padding: 26px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 18px;
  box-shadow: var(--shadow-card);
  margin-bottom: 18px;
}
.hero-gallery-wrap {
  min-width: 0;
  padding: 14px;
  border-radius: 12px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-surface-subtle);
  display: flex;
  align-items: center;
  justify-content: center;
}
.hero-summary-pane { min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.hero-kicker { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 12px; }
.kicker-chip { padding: 2px 9px; border-radius: 999px; background: var(--color-selected); color: var(--color-primary-hover); font-weight: 600; }
.kicker-brand { font-weight: 600; color: var(--color-secondary); }
.kicker-version { color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.hero-title { margin: 0; font-size: 24px; font-weight: 700; letter-spacing: -0.02em; color: var(--color-text); }
.hero-model { margin: 0; display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--color-secondary); }
.hero-model code { padding: 2px 8px; border-radius: 6px; background: var(--color-surface-subtle); color: var(--color-text); font-size: 12.5px; }
.detail-desc { margin: 0; font-size: 13.5px; line-height: 1.65; color: var(--color-secondary); }

.semantic-tag-strip { display: flex; flex-wrap: wrap; gap: 6px; }
.semantic-tag-pill { padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; border: 1px solid var(--color-border); background: var(--color-surface-subtle); color: var(--color-secondary); }
.semantic-tag-pill.is-feature { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.semantic-tag-pill.is-scene { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.semantic-tag-pill.is-accessory { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
.semantic-tag-pill.is-audience { background: var(--color-surface-subtle); border-color: var(--color-border-strong); color: var(--color-secondary); }

.quick-spec-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.quick-spec-pill { text-align: left; padding: 9px 12px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); display: flex; flex-direction: column; gap: 2px; cursor: pointer; }
.quick-spec-pill:hover { border-color: var(--color-primary-border); background: var(--color-selected); }
.quick-spec-pill:disabled { cursor: default; opacity: 0.78; }
.quick-spec-pill:disabled:hover { border-color: var(--color-border); background: var(--color-surface-subtle); }
.pill-label { font-size: 11px; color: var(--color-secondary); }
.pill-value { font-size: 13px; font-weight: 600; color: var(--color-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.hero-completeness { padding: 10px 12px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); display: flex; flex-direction: column; gap: 6px; }
.completeness-meta { display: flex; justify-content: space-between; font-size: 12px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.completeness-bar-track { height: 5px; border-radius: 999px; background: var(--color-border); overflow: hidden; }
.completeness-bar-fill { display: block; height: 100%; background: linear-gradient(90deg, var(--color-primary), var(--color-success)); border-radius: 999px; }

.hero-action-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding-top: 6px; }
.hero-ext-link { font-size: 13px; font-weight: 600; color: var(--color-primary); text-decoration: none; }
.hero-ext-link:hover { text-decoration: underline; }

.product-support-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr)); gap: var(--space-16, 16px); margin-block: var(--space-16, 16px); }
.product-support-options > div { min-width: 0; padding: var(--space-12, 12px); border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface-subtle); }
.product-support-options h3 { margin: 0 0 6px; font-size: 14px; color: var(--color-text); }
.product-support-options p { color: var(--color-secondary); font-size: 13px; line-height: 1.55; margin: 0 0 10px; }

@container catalog-canvas (min-width: 921px) {
  .hero-gallery-wrap { position: sticky; top: var(--space-16); align-self: start; }
}
@container catalog-canvas (max-width: 920px) {
  .detail-hero-v2 { grid-template-columns: minmax(0, 1fr); padding: 16px; gap: 16px; }
}
@container catalog-canvas (max-width: 560px) {
  .quick-spec-grid { grid-template-columns: minmax(0, 1fr); }
  .hero-gallery-wrap { padding: 8px; }
  .hero-action-bar, .hero-summary-pane { overflow-wrap: anywhere; }
}
</style>
