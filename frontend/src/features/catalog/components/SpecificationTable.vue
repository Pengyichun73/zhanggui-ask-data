<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { specLabel, type CatalogSpecification } from '../types'
import { storefrontUi } from '../ui-actions'

const props = defineProps<{
  specifications: CatalogSpecification[]
  skuId?: string
}>()

const emit = defineEmits<{
  preview: [spec: CatalogSpecification]
}>()

const showAll = ref(false)
const knownSpecifications = computed(() => props.specifications.filter(item => item.quality === 'known'))
const unknownSpecifications = computed(() => props.specifications.filter(item => item.quality === 'unknown'))
const notApplicableSpecifications = computed(() => props.specifications.filter(item => item.quality === 'not_applicable'))
const primarySpecifications = computed(() => knownSpecifications.value.slice(0, 6))
const visibleSpecifications = computed(() => showAll.value ? props.specifications : primarySpecifications.value)

function originText(item: CatalogSpecification) {
  if (item.evidence_origin === 'published_document') return '已发布资料'
  if (item.evidence_origin === 'catalog_source') return '目录来源'
  if (item.evidence_origin === 'description_excerpt') return '目录摘要'
  return item.quality === 'not_applicable' ? '不适用' : '待补充'
}

function evidenceText(item: CatalogSpecification) {
  if (item.evidence_origin === 'published_document') return '当前商品已关联并使用已发布修订。'
  if (item.evidence_origin === 'catalog_source') return '该值来自商品目录登记来源，可作为选型参考。'
  if (item.evidence_origin === 'description_excerpt') return '该值来自商品简介连续摘录，不等同于已核验手册规格。'
  return item.quality === 'not_applicable' ? '该参数不适用于当前商品。' : '当前没有足够依据确认该参数。'
}

watch(
  () => [storefrontUi.highlightedSpec, props.skuId, props.specifications],
  async () => {
    const spec = props.specifications.find(item => storefrontUi.highlightedSpec === `${props.skuId}:${item.id}`)
    if (!spec) return
    if (!primarySpecifications.value.some(item => item.id === spec.id)) showAll.value = true
    await nextTick()
    const row = document.getElementById(`catalog-spec-${props.skuId}-${spec.id}`)
    row?.focus({ preventScroll: true })
    row?.scrollIntoView({
      block: 'nearest',
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    })
  },
  { immediate: true },
)

function qualityText(item: CatalogSpecification) {
  if (item.quality === 'known') {
    return item.evidence_origin === 'description_excerpt' ? '语义摘要' : '已核验'
  }
  if (item.quality === 'unknown') return '待核验'
  return '不适用'
}

function qualityClass(item: CatalogSpecification) {
  if (item.quality === 'known' && item.evidence_origin === 'description_excerpt') return 'is-excerpt'
  return `is-${item.quality}`
}
</script>

<template>
  <section class="section-card spec-card">
    <div class="spec-card-head">
      <h2>规格及依据</h2>
      <p class="catalog-reading-note">首屏突出当前商品已有依据的规格，待补充属性集中收起。目录摘要可供参考，但不等同于已核验手册。</p>
    </div>

    <div v-if="knownSpecifications.length" class="spec-summary-row" aria-label="规格概览">
      <span class="spec-summary-item is-verified">已核验 {{ knownSpecifications.length }} 项</span>
      <span v-if="unknownSpecifications.length" class="spec-summary-item">待补充 {{ unknownSpecifications.length }} 项</span>
      <span v-if="notApplicableSpecifications.length" class="spec-summary-item is-muted">不适用 {{ notApplicableSpecifications.length }} 项</span>
      <button v-if="showAll" type="button" class="spec-toggle" @click="showAll = false">收起其他参数</button>
      <button v-else-if="specifications.length > primarySpecifications.length" type="button" class="spec-toggle" @click="showAll = true">查看全部参数（共 {{ specifications.length }} 项）</button>
    </div>

    <div
      v-if="visibleSpecifications.length"
      class="table-wrap"
      tabindex="0"
      role="region"
      aria-label="商品规格及资料依据，可横向滚动"
    >
      <table class="spec-table spec-table-v2">
        <thead>
          <tr>
            <th>技术参数</th>
            <th>当前商品值</th>
            <th>证据来源</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in visibleSpecifications"
            :id="`catalog-spec-${skuId}-${item.id}`"
            :key="item.id"
            tabindex="-1"
            :class="{ 'is-highlighted': storefrontUi.highlightedSpec === `${skuId}:${item.id}` }"
          >
            <th scope="row">
              <div class="spec-attr-cell">
                <span>{{ item.label }}</span>
                <span class="spec-quality-badge" :class="qualityClass(item)">{{ qualityText(item) }}</span>
              </div>
            </th>
            <td class="spec-val-cell">{{ specLabel(item) }}</td>
            <td>
              <div v-if="item.quality === 'known' && (item.source_title || item.source_url || item.evidence_origin)" class="dual-provenance-cell">
                <div class="provenance-origin">
                  <span class="provenance-origin-label">{{ originText(item) }}</span>
                  <span class="provenance-origin-detail">{{ evidenceText(item) }}</span>
                </div>
                <button
                  v-if="item.source_title && item.evidence_origin === 'published_document'"
                  type="button"
                  class="provenance-primary-btn"
                  @click="emit('preview', item)"
                >
                  <span>{{ item.evidence_preview_available === false ? '查看受控摘录' : '查看证据' }}</span>
                  <small v-if="item.page_start">第 {{ item.page_start }} 页</small>
                </button>
                <a
                  v-if="item.source_url"
                  class="provenance-ext-link"
                  :href="item.source_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  官网核验 ↗
                </a>
                <p v-if="item.source_excerpt" class="provenance-excerpt-preview" :title="item.source_excerpt">
                  {{ item.source_excerpt }}
                </p>
              </div>
              <span v-else class="spec-empty-source">
                {{ item.quality === 'not_applicable' ? '该商品不适用' : '暂无可核实数据' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="unknownSpecifications.length" class="spec-collapsed-note">
      <span>待补充属性已集中收起，当前商品暂无足够依据确认这些参数。</span>
      <button v-if="!showAll" type="button" class="spec-toggle" @click="showAll = true">查看待补充属性（{{ unknownSpecifications.length }}）</button>
    </div>
    <p v-if="!specifications.length" class="catalog-reading-note">该类目尚未登记规格属性。</p>
  </section>
</template>

<style scoped>
.spec-card-head { margin-bottom: 12px; }
.spec-summary-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.spec-summary-item { padding: 4px 9px; border-radius: 999px; background: var(--color-surface-subtle); color: var(--color-secondary); font-size: 12px; }
.spec-summary-item.is-verified { background: var(--color-success-bg); color: var(--color-success); }
.spec-summary-item.is-muted { color: var(--color-secondary); }
.spec-toggle { border: 0; padding: 4px 8px; background: transparent; color: var(--color-primary); font-size: 12px; font-weight: 600; cursor: pointer; }
.spec-toggle:hover { text-decoration: underline; }
.spec-collapsed-note { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 12px; padding: 11px 13px; border: 1px solid var(--color-border); border-radius: 10px; color: var(--color-secondary); font-size: 12.5px; }
.spec-card-head h2 { margin: 0 0 4px; font-size: 17px; font-weight: 700; color: var(--color-text); }
.spec-table-v2 { width: 100%; border-collapse: collapse; font-size: 13.5px; }
.spec-table-v2 thead th { text-align: left; padding: 11px 16px; background: var(--color-table-header); color: var(--color-secondary); font-weight: 600; border-bottom: 1px solid var(--color-border); }
.spec-table-v2 tbody th, .spec-table-v2 tbody td { padding: 14px 16px; vertical-align: top; border-bottom: 1px solid var(--color-surface-subtle); text-align: left; }
.spec-table-v2 tbody tr:hover { background: var(--color-row-hover); }
.spec-table-v2 tbody tr.is-highlighted { background: var(--color-selected); outline: 2px solid var(--color-primary-border); outline-offset: -2px; }
.spec-attr-cell { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-weight: 600; color: var(--color-text); }
.spec-quality-badge { padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.spec-quality-badge.is-known { background: var(--color-success-bg); color: var(--color-success); }
.spec-quality-badge.is-excerpt { background: var(--color-info-bg); color: var(--color-info); border: 1px solid var(--color-info-border); }
.spec-quality-badge.is-unknown { background: var(--color-surface-subtle); color: var(--color-secondary); }
.spec-quality-badge.is-not_applicable { background: var(--color-surface-subtle); color: var(--color-secondary); }
.spec-val-cell { font-variant-numeric: tabular-nums; font-weight: 500; color: var(--color-text); }
.dual-provenance-cell { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.provenance-origin { flex: 1 1 100%; display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; }
.provenance-origin-label { color: var(--color-primary-hover); font-size: 12px; font-weight: 700; }
.provenance-origin-detail { color: var(--color-secondary); font-size: 12px; }
.provenance-primary-btn { display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px; border: 1px solid var(--color-primary-border); border-radius: 8px; background: var(--color-selected); color: var(--color-primary-hover); font-size: 12px; font-weight: 600; cursor: pointer; }
.provenance-primary-btn:hover { background: var(--color-selected); border-color: var(--color-primary-border); }
.provenance-primary-btn small { padding: 1px 6px; border-radius: 999px; background: var(--color-surface); color: var(--color-primary); font-variant-numeric: tabular-nums; }
.provenance-ext-link { font-size: 12px; font-weight: 500; color: var(--color-secondary); text-decoration: none; }
.provenance-ext-link:hover { color: var(--color-primary); text-decoration: underline; }
.provenance-excerpt-preview { flex-basis: 100%; margin: 2px 0 0; font-size: 12px; color: var(--color-secondary); display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
.spec-empty-source { font-size: 13px; color: var(--color-secondary); }
</style>
