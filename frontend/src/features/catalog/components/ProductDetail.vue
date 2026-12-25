<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { clearCatalogReadCache, useCatalogRead } from '../useCatalogRead'
import { specLabel, type CatalogDocument, type CatalogSpecification } from '../types'
import ProductGallery from './ProductGallery.vue'
import SpecificationTable from './SpecificationTable.vue'
import RelatedDocuments from './RelatedDocuments.vue'
import SelectionButtons from './SelectionButtons.vue'
import EvidencePreviewModal from './EvidencePreviewModal.vue'
import { readCatalogAccess } from '../../../services/catalog-management'
import { catalogCopilotEnabled } from '../copilot-store'
import { preparePurchasedSupport } from '../../../platform'

const props = defineProps<{ skuId: string; backHref: string }>()
const emit = defineEmits<{ manual: [] }>()

const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => props.skuId)
const documents = useCatalogRead(signal => catalogClient.documents(props.skuId, signal), () => props.skuId)
const access = useCatalogRead(readCatalogAccess, () => 'catalog-detail-access')

const evidenceOpen = ref(false)
const activeSpec = ref<CatalogSpecification | null>(null)
const activeDoc = ref<CatalogDocument | null>(null)

const knownSpecs = computed(() =>
  (detail.data.value?.specifications ?? []).filter(item => item.quality === 'known')
)

const protectedCount = computed(() =>
  (detail.data.value?.specifications ?? []).filter(item => item.quality === 'unknown').length
)

const keySpecCapsules = computed(() => knownSpecs.value.slice(0, 6))

function findDocForSpec(spec: CatalogSpecification): CatalogDocument | null {
  const docs = documents.data.value ?? []
  if (!docs.length) return null
  return (
    docs.find(d => (spec.source_document_sha256 && d.sha256 === spec.source_document_sha256)) ??
    docs.find(d => (spec.document_id && d.document_id === spec.document_id)) ??
    docs.find(d => (spec.source_title && d.title === spec.source_title)) ??
    docs[0] ??
    null
  )
}

function openSpecEvidence(spec: CatalogSpecification) {
  activeSpec.value = spec
  activeDoc.value = findDocForSpec(spec)
  evidenceOpen.value = true
}

function openDocEvidence(doc: CatalogDocument) {
  activeDoc.value = doc
  const matched = knownSpecs.value.find(
    s => (doc.sha256 && s.source_document_sha256 === doc.sha256) || s.source_title === doc.title
  )
  activeSpec.value = matched ?? knownSpecs.value[0] ?? null
  evidenceOpen.value = true
}

function scrollToDocs() {
  document.getElementById('related-documents')?.scrollIntoView({
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    block: 'start'
  })
}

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
  <div class="detail-page">
    <div v-if="detail.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在读取商品详情"></div>

    <div
      v-else-if="detail.error.value && detail.error.value.status === 404"
      class="missing-modal-backdrop"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="missing-sku-title"
    >
      <div class="missing-modal-card">
        <h2 id="missing-sku-title">该商品已下架或不存在</h2>
        <p>{{ detail.error.value.message || '当前商品可能已被管理员下架或编号已变更，已自动清理本地目录缓存。' }}</p>
        <div class="missing-modal-actions">
          <button type="button" class="btn-primary" @click="handleMissingBack">返回商品目录并刷新</button>
        </div>
      </div>
    </div>

    <section v-else-if="detail.error.value" class="catalog-read-state" role="status">
      <h1>商品详情暂不可读取</h1>
      <p>{{ detail.error.value.message }}</p>
      <button type="button" class="button secondary" @click="detail.refresh">重新读取</button>
    </section>

    <template v-else-if="detail.data.value">
      <!-- Top Breadcrumb & Context Bar -->
      <nav class="detail-topbar" aria-label="商品位置与快捷操作">
        <div class="topbar-crumbs">
          <a class="crumb-back" :href="backHref">← 返回商品目录</a>
          <span class="crumb-sep" aria-hidden="true">/</span>
          <span class="crumb-cat">{{ detail.data.value.category_name }}</span>
          <span class="crumb-sep" aria-hidden="true">/</span>
          <span class="crumb-model">{{ detail.data.value.model_code }}</span>
          <span class="version-pill">v{{ detail.data.value.catalog_version }}</span>
        </div>
        <div class="topbar-actions">
          <SelectionButtons :sku-id="skuId" />
          <button
            v-if="catalogCopilotEnabled"
            type="button"
            class="topbar-ai-btn"
            @click="emit('manual')"
          >
            问 AI 核验
          </button>
          <a
            v-if="access.data.value?.can_manage"
            class="topbar-manage-link"
            :href="`#/catalog/manage?sku_id=${encodeURIComponent(skuId)}`"
          >
            维护商品
          </a>
        </div>
      </nav>

      <!-- 12-Col Hero Grid -->
      <section class="hero-grid">
        <div class="hero-gallery-col">
          <div class="hero-gallery-box">
            <ProductGallery
              :path="detail.data.value.image_path"
              :images="detail.data.value.images"
              :name="detail.data.value.name"
              :category-id="detail.data.value.category_id"
              :category-name="detail.data.value.category_name"
              detail
            />
          </div>
        </div>

        <div class="hero-summary-col">
          <div class="summary-card">
            <div class="summary-eyebrow">
              <span class="brand-pill">{{ detail.data.value.brand }}</span>
              <span class="cat-pill">{{ detail.data.value.category_name }}</span>
              <span v-if="detail.data.value.series" class="series-pill">{{ detail.data.value.series }}</span>
            </div>

            <h1 class="summary-title">{{ detail.data.value.name }}</h1>
            <p class="summary-model-line">
              型号标识：<span class="mono">{{ detail.data.value.model_code }}</span>
              <template v-if="detail.data.value.variant_label"> · {{ detail.data.value.variant_label }}</template>
            </p>

            <p v-if="detail.data.value.description" class="summary-desc">
              {{ detail.data.value.description }}
            </p>

            <!-- Key Spec Capsules -->
            <div v-if="keySpecCapsules.length" class="key-specs-grid">
              <button
                v-for="spec in keySpecCapsules"
                :key="spec.id"
                type="button"
                class="key-spec-capsule"
                @click="openSpecEvidence(spec)"
              >
                <span class="capsule-label">{{ spec.label }}</span>
                <span class="capsule-val">{{ specLabel(spec) }}</span>
              </button>
            </div>

            <!-- Completeness Strip -->
            <div class="completeness-bar">
              <div class="completeness-text">
                <span class="comp-ok">已核验 {{ knownSpecs.length }} 项</span>
                <span v-if="protectedCount > 0" class="comp-sep">·</span>
                <span v-if="protectedCount > 0" class="comp-muted">{{ protectedCount }} 项受系列边界保护</span>
              </div>
              <div class="completeness-actions">
                <button type="button" class="anchor-link-btn" @click="scrollToDocs">
                  查看关联手册 ({{ documents.data.value?.length ?? detail.data.value.document_count }}) ↓
                </button>
                <a
                  v-if="detail.data.value.source_url"
                  :href="detail.data.value.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="official-ext-link"
                >
                  厂商出处 ↗
                </a>
              </div>
            </div>

            <p v-if="detail.data.value.source_note" class="summary-source-note">
              {{ detail.data.value.source_note }}
            </p>
          </div>
        </div>
      </section>

      <!-- Core Specification & Dual-Track Evidence Table -->
      <SpecificationTable
        :specifications="detail.data.value.specifications"
        :sku-id="skuId"
        @preview-evidence="openSpecEvidence"
      />

      <!-- Bottom 2-Col: Related Documents + AI & Order Support -->
      <div class="bottom-grid">
        <div class="bottom-docs-col">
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
            @preview-doc="openDocEvidence"
          />
        </div>

        <aside class="bottom-support-col">
          <section class="support-card">
            <h2 class="support-title">资料核验与已购支持</h2>
            <p class="support-sub">{{ detail.data.value.brand }} · <span class="mono">{{ detail.data.value.model_code }}</span></p>

            <div class="support-options">
              <div v-if="catalogCopilotEnabled" class="support-box">
                <h3>了解规格与用法</h3>
                <p>以当前型号的已登记资料为依据，查看手册说明和引用。</p>
                <button class="support-btn-primary" type="button" @click="emit('manual')">咨询此型号手册</button>
              </div>
              <div class="support-box">
                <h3>查询已购商品</h3>
                <p>新建独立会话，按本人授权订单核对商品与服务范围。</p>
                <button
                  class="support-btn-secondary"
                  type="button"
                  @click="preparePurchasedSupport(skuId, detail.data.value.model_code)"
                >
                  我已购买，查询订单服务
                </button>
              </div>
            </div>

            <p class="support-footnote">
              点击后打开独立会话并预填只读问题，由你手动发送。订单仅按本人可访问范围查找；无匹配订单时可继续查看左侧技术资料。
            </p>
          </section>
        </aside>
      </div>

      <!-- Legacy Links -->
      <section v-if="detail.data.value.legacy_links.length" class="legacy-card">
        <h2>历史商品对应说明</h2>
        <p class="legacy-note">以下仅为目录与历史 SKU 的对应记录，不授予客户或订单权限。</p>
        <div class="legacy-list">
          <article v-for="link in detail.data.value.legacy_links" :key="`${link.source_system}:${link.source_sku_id}`" class="legacy-item">
            <span class="legacy-badge">{{ link.demo_mapping ? '演示映射 · 非实物核验' : '已登记映射，适用性仍须核对' }}</span>
            <p>{{ link.basis }}</p>
          </article>
        </div>
      </section>

      <!-- Dual-Track Evidence Preview Modal -->
      <EvidencePreviewModal
        :open="evidenceOpen"
        :sku-id="skuId"
        :spec="activeSpec"
        :document="activeDoc"
        :all-specs="detail.data.value.specifications"
        :sku-name="detail.data.value.name"
        :model-code="detail.data.value.model_code"
        @close="evidenceOpen = false"
        @select-spec="activeSpec = $event"
        @ask-manual="emit('manual')"
      />
    </template>
  </div>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

/* Topbar */
.detail-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 10px 16px;
}

.topbar-crumbs {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
}

.crumb-back {
  color: #1e3a8a;
  font-weight: 600;
  text-decoration: none;
}

.crumb-back:hover {
  text-decoration: underline;
}

.crumb-sep {
  color: #cbd5e1;
}

.crumb-cat {
  color: #64748b;
}

.crumb-model {
  color: #0f172a;
  font-weight: 600;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.version-pill {
  font-size: 11px;
  font-weight: 600;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #475569;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  padding: 1px 7px;
  border-radius: 6px;
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.topbar-ai-btn {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 8px;
  cursor: pointer;
}

.topbar-ai-btn:hover {
  background: #1d4ed8;
}

.topbar-manage-link {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 12.5px;
  font-weight: 500;
  padding: 6px 12px;
  border-radius: 8px;
  text-decoration: none;
}

.topbar-manage-link:hover {
  background: #f8fafc;
}

/* 12-Col Hero */
.hero-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 18px;
  align-items: stretch;
}

.hero-gallery-col {
  grid-column: span 5;
  min-width: 0;
}

.hero-gallery-box {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 14px;
  height: 100%;
  min-height: 340px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.hero-summary-col {
  grid-column: span 7;
  min-width: 0;
}

.summary-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 22px 24px;
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.summary-eyebrow {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.brand-pill {
  font-size: 11.5px;
  font-weight: 600;
  color: #1e3a8a;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  padding: 2px 9px;
  border-radius: 6px;
}

.cat-pill,
.series-pill {
  font-size: 11.5px;
  font-weight: 500;
  color: #475569;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  padding: 2px 9px;
  border-radius: 6px;
}

.summary-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.3;
}

.summary-model-line {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}

.summary-desc {
  margin: 0;
  font-size: 13.5px;
  color: #334155;
  line-height: 1.65;
}

.key-specs-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px;
  margin-top: 2px;
}

.key-spec-capsule {
  text-align: left;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  border-radius: 8px;
  padding: 8px 11px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.key-spec-capsule:hover {
  border-color: #93c5fd;
  background: #eff6ff;
}

.capsule-label {
  font-size: 11.5px;
  color: #64748b;
}

.capsule-val {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.completeness-bar {
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid #f1f5f9;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.completeness-text {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}

.comp-ok {
  color: #059669;
  font-weight: 600;
}

.comp-sep,
.comp-muted {
  color: #64748b;
}

.completeness-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.anchor-link-btn {
  border: 0;
  background: transparent;
  color: #1e3a8a;
  font-size: 12.5px;
  font-weight: 600;
  padding: 0;
  cursor: pointer;
}

.anchor-link-btn:hover {
  text-decoration: underline;
}

.official-ext-link {
  font-size: 12.5px;
  color: #2563eb;
  text-decoration: none;
  font-weight: 500;
}

.official-ext-link:hover {
  text-decoration: underline;
}

.summary-source-note {
  margin: 0;
  font-size: 12px;
  color: #64748b;
  line-height: 1.5;
}

/* Bottom 2-Col */
.bottom-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 18px;
  align-items: start;
}

.bottom-docs-col {
  grid-column: span 7;
  min-width: 0;
}

.bottom-support-col {
  grid-column: span 5;
  min-width: 0;
}

.support-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.support-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}

.support-sub {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}

.support-options {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.support-box {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
}

.support-box h3 {
  margin: 0 0 4px;
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
}

.support-box p {
  margin: 0 0 10px;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.5;
}

.support-btn-primary {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 600;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
}

.support-btn-primary:hover {
  background: #1d4ed8;
}

.support-btn-secondary {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 12.5px;
  font-weight: 500;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
}

.support-btn-secondary:hover {
  background: #f1f5f9;
}

.support-footnote {
  margin: 0;
  font-size: 12px;
  color: #64748b;
  line-height: 1.5;
}

/* Legacy Links */
.legacy-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 18px 22px;
}

.legacy-card h2 {
  margin: 0 0 4px;
  font-size: 15px;
  color: #0f172a;
}

.legacy-note {
  margin: 0 0 12px;
  font-size: 12.5px;
  color: #64748b;
}

.legacy-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.legacy-item {
  padding: 10px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.legacy-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  color: #92400e;
  background: #fffbeb;
  border: 1px solid #fde68a;
  padding: 1px 7px;
  border-radius: 6px;
  margin-bottom: 4px;
}

.legacy-item p {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
}

/* 404 Modal */
.missing-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  z-index: 80;
}

.missing-modal-card {
  width: min(100%, 420px);
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.12);
  border-radius: 12px;
  padding: 20px 22px;
}

.missing-modal-card h2 {
  margin: 0 0 8px;
  font-size: 16px;
  color: #0f172a;
}

.missing-modal-card p {
  margin: 0 0 16px;
  font-size: 13.5px;
  color: #475569;
  line-height: 1.55;
}

.missing-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

@media (max-width: 960px) {
  .hero-gallery-col,
  .hero-summary-col,
  .bottom-docs-col,
  .bottom-support-col {
    grid-column: span 12;
  }
  .hero-gallery-box {
    min-height: 260px;
  }
}
</style>
