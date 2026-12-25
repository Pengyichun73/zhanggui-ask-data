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

const heroStageTab = ref<'photo' | 'arch' | 'manual'>('photo')
const evidenceOpen = ref(false)
const activeSpec = ref<CatalogSpecification | null>(null)
const activeDoc = ref<CatalogDocument | null>(null)

const knownSpecs = computed(() =>
  (detail.data.value?.specifications ?? []).filter(item => item.quality === 'known')
)

const keySpecCards = computed(() => knownSpecs.value.slice(0, 4))

const docCount = computed(() => documents.data.value?.length ?? detail.data.value?.document_count ?? 0)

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

function openPrimaryDoc() {
  const firstSpec = knownSpecs.value.find(s => s.source_title || s.source_excerpt) ?? knownSpecs.value[0] ?? null
  activeSpec.value = firstSpec
  activeDoc.value = documents.data.value?.[0] ?? (firstSpec ? findDocForSpec(firstSpec) : null)
  evidenceOpen.value = true
}

function openDocEvidence(doc: CatalogDocument, page?: number) {
  activeDoc.value = doc
  const matched = page
    ? knownSpecs.value.find(s => s.page_start === page)
    : knownSpecs.value.find(
        s => (doc.sha256 && s.source_document_sha256 === doc.sha256) || s.source_title === doc.title
      )
  activeSpec.value = matched ?? knownSpecs.value[0] ?? null
  evidenceOpen.value = true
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
  <div class="detail-shell">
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
      <!-- Top Breadcrumb Bar -->
      <nav class="pd-topbar" aria-label="商品导航">
        <div class="pd-crumbs">
          <a class="pd-back-btn" :href="backHref">← 商品目录</a>
          <span class="pd-sep">/</span>
          <span class="pd-cat">{{ detail.data.value.category_name }}</span>
          <span class="pd-sep">/</span>
          <span class="pd-model">{{ detail.data.value.name }}</span>
          <span class="pd-ver-pill">v{{ detail.data.value.catalog_version }} 目录基线</span>
        </div>
        <div class="pd-top-actions">
          <a
            v-if="access.data.value?.can_manage"
            class="pd-manage-btn"
            :href="`#/catalog/manage?sku_id=${encodeURIComponent(skuId)}`"
          >
            维护商品
          </a>
        </div>
      </nav>

      <!-- Unified 12-Col Hero Card -->
      <section class="pd-hero-card">
        <div class="pd-hero-grid">
          <!-- Left 5 cols: Fixed-height visual stage -->
          <div class="pd-hero-left">
            <div class="pd-stage">
              <template v-if="heroStageTab === 'photo'">
                <ProductGallery
                  :path="detail.data.value.image_path"
                  :images="detail.data.value.images"
                  :name="detail.data.value.name"
                  :category-id="detail.data.value.category_id"
                  :category-name="detail.data.value.category_name"
                  detail
                />
              </template>
              <template v-else-if="heroStageTab === 'arch'">
                <div class="pd-arch-card">
                  <div class="pd-arch-head">
                    <span class="pd-arch-kicker">HARDWARE ARCHITECTURE</span>
                    <span class="pd-arch-sku">{{ detail.data.value.model_code }}</span>
                  </div>
                  <div class="pd-arch-grid">
                    <div v-for="spec in keySpecCards" :key="spec.id" class="pd-arch-item">
                      <span class="pd-arch-lbl">{{ spec.label }}</span>
                      <strong class="pd-arch-val">{{ specLabel(spec) }}</strong>
                    </div>
                  </div>
                  <div class="pd-arch-foot">
                    <span>所有卡片数据均来自已核实资料</span>
                    <span>已核验 {{ knownSpecs.length }} 项</span>
                  </div>
                </div>
              </template>
              <template v-else>
                <div class="pd-manual-stage">
                  <div class="pd-manual-icon" aria-hidden="true">PDF</div>
                  <h3>{{ documents.data.value?.[0]?.title || detail.data.value.source_title }}</h3>
                  <p>支持按页码与高亮锚点弹窗预览已核实规格原文。</p>
                  <button type="button" class="pd-indigo-btn-sm" @click="openPrimaryDoc">
                    立即打开高亮预览弹窗
                  </button>
                </div>
              </template>
            </div>

            <div class="pd-stage-footer">
              <div class="pd-stage-tabs" role="tablist" aria-label="视图切换">
                <button
                  type="button"
                  role="tab"
                  :aria-selected="heroStageTab === 'photo'"
                  class="pd-stage-tab"
                  :class="{ 'is-active': heroStageTab === 'photo' }"
                  @click="heroStageTab = 'photo'"
                >
                  机身外观
                </button>
                <button
                  type="button"
                  role="tab"
                  :aria-selected="heroStageTab === 'arch'"
                  class="pd-stage-tab"
                  :class="{ 'is-active': heroStageTab === 'arch' }"
                  @click="heroStageTab = 'arch'"
                >
                  核心架构卡
                </button>
                <button
                  type="button"
                  role="tab"
                  :aria-selected="heroStageTab === 'manual'"
                  class="pd-stage-tab"
                  :class="{ 'is-active': heroStageTab === 'manual' }"
                  @click="heroStageTab = 'manual'"
                >
                  手册原件入口
                </button>
              </div>
              <span class="pd-stage-hint">固定高度视图 · 切换无抖动</span>
            </div>
          </div>

          <!-- Right 7 cols: Identity, Highlights, Actions -->
          <div class="pd-hero-right">
            <div class="pd-identity">
              <div class="pd-badges">
                <span class="pd-brand-badge">{{ detail.data.value.brand }}</span>
                <span class="pd-cat-badge">
                  {{ detail.data.value.category_name }}<template v-if="detail.data.value.series"> · {{ detail.data.value.series }}</template>
                </span>
                <span class="pd-kb-badge">
                  已关联 {{ docCount }} 份本地知识库资料
                </span>
              </div>

              <h1 class="pd-title">{{ detail.data.value.name }}</h1>
              <p class="pd-sku-line">
                SKU: {{ skuId }} &nbsp;·&nbsp; 型号代码: {{ detail.data.value.model_code }}
                <template v-if="detail.data.value.variant_label"> &nbsp;·&nbsp; {{ detail.data.value.variant_label }}</template>
              </p>

              <p v-if="detail.data.value.description" class="pd-desc">
                {{ detail.data.value.description }}
              </p>

              <!-- 4-Col Key Spec Highlight Grid -->
              <div v-if="keySpecCards.length" class="pd-key-grid">
                <button
                  v-for="spec in keySpecCards"
                  :key="spec.id"
                  type="button"
                  class="pd-key-card"
                  @click="openSpecEvidence(spec)"
                >
                  <span class="pd-key-lbl">{{ spec.label }}</span>
                  <span class="pd-key-val">{{ specLabel(spec) }}</span>
                  <span class="pd-key-pg">
                    {{ spec.page_start ? `知识库 · P${spec.page_start}` : '点击溯源' }}
                  </span>
                </button>
              </div>
            </div>

            <!-- Action Bar + Boundary Info -->
            <div class="pd-actions-wrap">
              <div class="pd-actions-row">
                <button type="button" class="pd-primary-cta" @click="openPrimaryDoc">
                  预览本地知识库手册（高亮溯源）
                </button>
                <SelectionButtons :sku-id="skuId" />
                <a
                  v-if="detail.data.value.source_url"
                  :href="detail.data.value.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="pd-official-btn"
                >
                  厂商官网支持页 ↗
                </a>
              </div>
              <div v-if="detail.data.value.source_note" class="pd-boundary-box">
                <span class="pd-boundary-dot" aria-hidden="true">i</span>
                <span>{{ detail.data.value.source_note }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Upgraded Specification Table -->
      <SpecificationTable
        :specifications="detail.data.value.specifications"
        :sku-id="skuId"
        :active-spec-id="activeSpec?.id ?? null"
        @preview-evidence="openSpecEvidence"
      />

      <!-- Bottom 12-Col Grid: Related Docs (7) + AI Support (5) -->
      <div class="pd-bottom-grid">
        <div class="pd-bottom-docs">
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

        <aside class="pd-bottom-support">
          <section class="pd-support-card">
            <div>
              <h2 class="pd-support-title">资料与支持</h2>
              <p class="pd-support-sub">{{ detail.data.value.brand }} · {{ detail.data.value.model_code }} 专属 AI 助手与订单服务入口</p>

              <div class="pd-support-list">
                <div v-if="catalogCopilotEnabled" class="pd-support-item">
                  <div class="pd-support-item-head">
                    <h3>了解规格与用法</h3>
                    <span class="pd-support-tag">基于本地手册</span>
                  </div>
                  <p>以当前型号已登记知识库资料为依据，快速提问规格、扩展或用法并附原文引用。</p>
                  <button type="button" class="pd-dark-btn" @click="emit('manual')">
                    咨询此型号手册
                  </button>
                </div>

                <div class="pd-support-item">
                  <h3>查询已购商品</h3>
                  <p>新建独立会话，按本人授权订单核对具体子型号配置与售后服务范围。</p>
                  <button
                    type="button"
                    class="pd-light-btn"
                    @click="preparePurchasedSupport(skuId, detail.data.value.model_code)"
                  >
                    我已购买，查询订单服务
                  </button>
                </div>
              </div>
            </div>
            <p class="pd-support-foot">
              点击后将打开独立会话并预填只读问题，由你手动发送；订单仅按本人授权范围查找。
            </p>
          </section>
        </aside>
      </div>

      <!-- Legacy Links -->
      <section v-if="detail.data.value.legacy_links.length" class="pd-legacy-card">
        <h2>历史商品对应说明</h2>
        <p class="pd-legacy-note">以下仅为目录与历史 SKU 的对应记录，不授予客户或订单权限。</p>
        <div class="pd-legacy-list">
          <article v-for="link in detail.data.value.legacy_links" :key="`${link.source_system}:${link.source_sku_id}`" class="pd-legacy-item">
            <span class="pd-legacy-badge">{{ link.demo_mapping ? '演示映射 · 非实物核验' : '已登记映射，适用性仍须核对' }}</span>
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
.detail-shell {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.pd-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 10px 16px;
}

.pd-crumbs {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
}

.pd-back-btn {
  color: #475569;
  font-weight: 500;
  text-decoration: none;
  padding: 4px 8px;
  border-radius: 8px;
}

.pd-back-btn:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.pd-sep { color: #cbd5e1; }
.pd-cat { color: #64748b; font-size: 12px; }
.pd-model { color: #0f172a; font-weight: 600; }

.pd-ver-pill {
  font-size: 11px;
  font-weight: 500;
  color: #4338ca;
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  padding: 2px 8px;
  border-radius: 9999px;
}

.pd-manage-btn {
  font-size: 12px;
  font-weight: 500;
  color: #334155;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  padding: 6px 12px;
  border-radius: 8px;
  text-decoration: none;
}

.pd-manage-btn:hover { background: #f8fafc; }

/* Unified 12-Col Hero Card */
.pd-hero-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  overflow: hidden;
}

.pd-hero-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
}

.pd-hero-left {
  grid-column: span 5;
  background: #f8fafc;
  border-right: 1px solid #e2e8f0;
  padding: 20px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
}

.pd-stage {
  height: 340px;
  width: 100%;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.pd-arch-card {
  width: 100%;
  height: 100%;
  padding: 20px;
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 55%, #1e1b4b 100%);
  color: #ffffff;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}

.pd-arch-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.pd-arch-kicker {
  font-size: 11px;
  font-weight: 600;
  color: #67e8f9;
  letter-spacing: 0.05em;
}

.pd-arch-sku {
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #94a3b8;
}

.pd-arch-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.pd-arch-item {
  padding: 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.12);
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.pd-arch-lbl { font-size: 11px; color: #cbd5e1; }
.pd-arch-val { font-size: 13px; font-weight: 700; color: #ffffff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.pd-arch-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: #94a3b8;
}

.pd-manual-stage {
  width: 100%;
  height: 100%;
  padding: 24px;
  background: linear-gradient(180deg, #eef2ff 0%, #ffffff 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
}

.pd-manual-icon {
  width: 52px;
  height: 52px;
  border-radius: 14px;
  background: #e0e7ff;
  color: #4338ca;
  font-size: 14px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}

.pd-manual-stage h3 { margin: 0; font-size: 14px; font-weight: 700; color: #0f172a; }
.pd-manual-stage p { margin: 0; font-size: 12px; color: #64748b; max-width: 260px; }

.pd-indigo-btn-sm {
  border: 0;
  background: #4f46e5;
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  padding: 8px 16px;
  border-radius: 10px;
  cursor: pointer;
}

.pd-indigo-btn-sm:hover { background: #4338ca; }

.pd-stage-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.pd-stage-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pd-stage-tab {
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 8px;
  cursor: pointer;
}

.pd-stage-tab.is-active {
  background: #eef2ff;
  border-color: #6366f1;
  color: #4338ca;
  font-weight: 600;
}

.pd-stage-hint {
  font-size: 11px;
  color: #94a3b8;
}

/* Right 7 Cols */
.pd-hero-right {
  grid-column: span 7;
  padding: 24px 28px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 18px;
}

.pd-identity {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pd-badges {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.pd-brand-badge {
  font-size: 12px;
  font-weight: 600;
  background: #0f172a;
  color: #ffffff;
  padding: 2px 10px;
  border-radius: 9999px;
}

.pd-cat-badge {
  font-size: 12px;
  font-weight: 500;
  background: #f1f5f9;
  color: #334155;
  padding: 2px 10px;
  border-radius: 9999px;
}

.pd-kb-badge {
  font-size: 12px;
  font-weight: 500;
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
  padding: 2px 10px;
  border-radius: 9999px;
}

.pd-title {
  margin: 0;
  font-size: 26px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.02em;
  line-height: 1.25;
}

.pd-sku-line {
  margin: 0;
  font-size: 13px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #64748b;
}

.pd-desc {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
  line-height: 1.65;
}

.pd-key-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  padding-top: 4px;
}

.pd-key-card {
  text-align: left;
  padding: 11px 12px;
  border-radius: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 3px;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.pd-key-card:hover {
  background: #eef2ff;
  border-color: #a5b4fc;
}

.pd-key-lbl { font-size: 11px; color: #64748b; }
.pd-key-val {
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pd-key-pg { font-size: 11px; font-weight: 500; color: #4f46e5; }

.pd-actions-wrap {
  padding-top: 14px;
  border-top: 1px solid #f1f5f9;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pd-actions-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.pd-primary-cta {
  border: 0;
  background: #4f46e5;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 600;
  padding: 10px 16px;
  border-radius: 12px;
  cursor: pointer;
}

.pd-primary-cta:hover { background: #4338ca; }

.pd-official-btn {
  font-size: 13px;
  font-weight: 500;
  color: #475569;
  text-decoration: none;
  padding: 9px 12px;
  border-radius: 12px;
  border: 1px solid transparent;
}

.pd-official-btn:hover {
  color: #4338ca;
  background: #eef2ff;
  border-color: #c7d2fe;
}

.pd-boundary-box {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 12px;
  color: #64748b;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 12px;
  padding: 9px 12px;
  line-height: 1.5;
}

.pd-boundary-dot {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #d97706;
  color: #ffffff;
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-top: 1px;
}

/* Bottom 12-Col Grid */
.pd-bottom-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 20px;
  align-items: start;
}

.pd-bottom-docs { grid-column: span 7; min-width: 0; }
.pd-bottom-support { grid-column: span 5; min-width: 0; }

.pd-support-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 22px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
}

.pd-support-title { margin: 0; font-size: 16px; font-weight: 700; color: #0f172a; }
.pd-support-sub { margin: 4px 0 0; font-size: 12px; color: #64748b; }

.pd-support-list {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pd-support-item {
  padding: 14px;
  border-radius: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.pd-support-item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.pd-support-item h3 { margin: 0; font-size: 13.5px; font-weight: 600; color: #0f172a; }
.pd-support-tag {
  font-size: 11px;
  font-weight: 500;
  color: #4f46e5;
  background: #eef2ff;
  padding: 2px 8px;
  border-radius: 9999px;
}

.pd-support-item p { margin: 6px 0 10px; font-size: 12px; color: #475569; line-height: 1.55; }

.pd-dark-btn {
  width: 100%;
  border: 0;
  background: #0f172a;
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 600;
  padding: 9px 12px;
  border-radius: 10px;
  cursor: pointer;
}

.pd-dark-btn:hover { background: #1e293b; }

.pd-light-btn {
  width: 100%;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #1e293b;
  font-size: 12.5px;
  font-weight: 600;
  padding: 9px 12px;
  border-radius: 10px;
  cursor: pointer;
}

.pd-light-btn:hover { background: #f1f5f9; }

.pd-support-foot { margin: 0; font-size: 11.5px; color: #94a3b8; line-height: 1.5; }

/* Legacy */
.pd-legacy-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 16px;
  padding: 20px 22px;
}
.pd-legacy-card h2 { margin: 0 0 4px; font-size: 15px; color: #0f172a; }
.pd-legacy-note { margin: 0 0 12px; font-size: 12.5px; color: #64748b; }
.pd-legacy-list { display: flex; flex-direction: column; gap: 8px; }
.pd-legacy-item { padding: 10px 14px; border: 1px solid #e2e8f0; border-radius: 10px; background: #f8fafc; }
.pd-legacy-badge { display: inline-block; font-size: 11px; font-weight: 600; color: #92400e; background: #fffbeb; border: 1px solid #fde68a; padding: 1px 7px; border-radius: 6px; margin-bottom: 4px; }
.pd-legacy-item p { margin: 0; font-size: 12.5px; color: #475569; }

/* 404 Modal */
.missing-modal-backdrop { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.35); display: flex; align-items: center; justify-content: center; padding: 20px; z-index: 80; }
.missing-modal-card { width: min(100%, 420px); background: #fff; border: 1px solid rgba(15, 23, 42, 0.12); border-radius: 12px; padding: 20px 22px; }
.missing-modal-card h2 { margin: 0 0 8px; font-size: 16px; color: #0f172a; }
.missing-modal-card p { margin: 0 0 16px; font-size: 13.5px; color: #475569; line-height: 1.55; }
.missing-modal-actions { display: flex; justify-content: flex-end; gap: 10px; }

@media (max-width: 1024px) {
  .pd-hero-left,
  .pd-hero-right,
  .pd-bottom-docs,
  .pd-bottom-support {
    grid-column: span 12;
  }
  .pd-hero-left {
    border-right: 0;
    border-bottom: 1px solid #e2e8f0;
  }
  .pd-key-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
