<script setup lang="ts">
import { nextTick, watch } from 'vue'
import { specLabel, type CatalogSpecification } from '../types'
import { storefrontUi } from '../ui-actions'

const props = defineProps<{
  specifications: CatalogSpecification[]
  skuId?: string
}>()

const emit = defineEmits<{
  preview: [spec: CatalogSpecification]
}>()

watch(
  () => [storefrontUi.highlightedSpec, props.skuId, props.specifications],
  async () => {
    const spec = props.specifications.find(item => storefrontUi.highlightedSpec === `${props.skuId}:${item.id}`)
    if (!spec) return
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

function qualityText(quality: CatalogSpecification['quality']) {
  if (quality === 'known') return '已核验'
  if (quality === 'unknown') return '待核验'
  return '不适用'
}
</script>

<template>
  <section class="section-card spec-card">
    <div class="spec-card-head">
      <h2>规格及依据</h2>
      <p class="catalog-reading-note">暂无可核实数据不等于不支持；有来源时可在站内查看原始资料依据。</p>
    </div>

    <div
      v-if="specifications.length"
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
            <th>来源与说明（双轨溯源）</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in specifications"
            :id="`catalog-spec-${skuId}-${item.id}`"
            :key="item.id"
            tabindex="-1"
            :class="{ 'is-highlighted': storefrontUi.highlightedSpec === `${skuId}:${item.id}` }"
          >
            <th scope="row">
              <div class="spec-attr-cell">
                <span>{{ item.label }}</span>
                <span class="spec-quality-badge" :class="`is-${item.quality}`">{{ qualityText(item.quality) }}</span>
              </div>
            </th>
            <td class="spec-val-cell">{{ specLabel(item) }}</td>
            <td>
              <div v-if="item.source_title || item.source_url" class="dual-provenance-cell">
                <button
                  v-if="item.source_title"
                  type="button"
                  class="provenance-primary-btn"
                  @click="emit('preview', item)"
                >
                  <span>{{ item.evidence_preview_available === false ? '摘录与指纹' : '知识库原件' }}</span>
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
    <p v-else class="catalog-reading-note">该类目尚未登记规格属性。</p>
  </section>
</template>

<style scoped>
.spec-card-head { margin-bottom: 12px; }
.spec-card-head h2 { margin: 0 0 4px; font-size: 17px; font-weight: 700; color: #0f172a; }
.spec-table-v2 { width: 100%; border-collapse: collapse; font-size: 13.5px; }
.spec-table-v2 thead th { text-align: left; padding: 11px 16px; background: #f8fafc; color: #475569; font-weight: 600; border-bottom: 1px solid #e2e8f0; }
.spec-table-v2 tbody th, .spec-table-v2 tbody td { padding: 14px 16px; vertical-align: top; border-bottom: 1px solid #f1f5f9; text-align: left; }
.spec-table-v2 tbody tr:hover { background: #f8fafc; }
.spec-table-v2 tbody tr.is-highlighted { background: #eff6ff; outline: 2px solid #93c5fd; outline-offset: -2px; }
.spec-attr-cell { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-weight: 600; color: #0f172a; }
.spec-quality-badge { padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.spec-quality-badge.is-known { background: #ecfdf5; color: #047857; }
.spec-quality-badge.is-unknown { background: #f1f5f9; color: #475569; }
.spec-quality-badge.is-not_applicable { background: #f8fafc; color: #94a3b8; }
.spec-val-cell { font-variant-numeric: tabular-nums; font-weight: 500; color: #0f172a; }
.dual-provenance-cell { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.provenance-primary-btn { display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px; border: 1px solid #bfdbfe; border-radius: 8px; background: #eff6ff; color: #1e3a8a; font-size: 12px; font-weight: 600; cursor: pointer; }
.provenance-primary-btn:hover { background: #dbeafe; border-color: #93c5fd; }
.provenance-primary-btn small { padding: 1px 6px; border-radius: 999px; background: #ffffff; color: #2563eb; font-variant-numeric: tabular-nums; }
.provenance-ext-link { font-size: 12px; font-weight: 500; color: #475569; text-decoration: none; }
.provenance-ext-link:hover { color: #2563eb; text-decoration: underline; }
.provenance-excerpt-preview { flex-basis: 100%; margin: 2px 0 0; font-size: 12px; color: #64748b; display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; }
.spec-empty-source { font-size: 13px; color: #94a3b8; }
</style>