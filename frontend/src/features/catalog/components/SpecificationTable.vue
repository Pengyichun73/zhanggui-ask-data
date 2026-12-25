<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { specLabel, type CatalogSpecification } from '../types'
import { storefrontUi } from '../ui-actions'

const props = defineProps<{
  specifications: CatalogSpecification[]
  skuId?: string
  activeSpecId?: string | null
}>()

const emit = defineEmits<{
  'preview-evidence': [spec: CatalogSpecification]
}>()

const searchQuery = ref('')
const qualityFilter = ref<'known' | 'all'>('known')

const relevantSpecs = computed(() =>
  props.specifications.filter((item) => {
    if (item.quality === 'known') return true
    // Only keep non-known items if they have explicit evidence/source metadata;
    // hide unverified category-template placeholders (e.g. watch specs on a yoga mat).
    return Boolean(item.source_title || item.source_excerpt || item.source_url || item.raw_value)
  }),
)

const knownCount = computed(() => relevantSpecs.value.filter(item => item.quality === 'known').length)
const otherCount = computed(() => relevantSpecs.value.length - knownCount.value)

const filteredSpecs = computed(() => {
  const base = qualityFilter.value === 'known'
    ? relevantSpecs.value.filter(item => item.quality === 'known')
    : relevantSpecs.value
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return base
  return base.filter((item) => {
    const val = specLabel(item).toLowerCase()
    return (
      item.label.toLowerCase().includes(q) ||
      val.includes(q) ||
      (item.source_title?.toLowerCase().includes(q) ?? false) ||
      (item.source_excerpt?.toLowerCase().includes(q) ?? false)
    )
  })
})

function statusText(quality: CatalogSpecification['quality']): string {
  if (quality === 'known') return '已核验'
  if (quality === 'not_applicable') return '不适用'
  return '系列边界保护'
}

watch(() => [storefrontUi.highlightedSpec, props.skuId, props.specifications], async () => {
  const spec = props.specifications.find(item => storefrontUi.highlightedSpec === `${props.skuId}:${item.id}`)
  if (!spec) return
  if (spec.quality !== 'known') qualityFilter.value = 'all'
  await nextTick()
  const row = document.getElementById(`catalog-spec-${props.skuId}-${spec.id}`)
  row?.focus({ preventScroll: true })
  row?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}, { immediate: true })
</script>

<template>
  <section class="spec-card" aria-labelledby="spec-table-heading">
    <div class="spec-header">
      <div>
        <h2 id="spec-table-heading" class="spec-title">技术参数与双轨溯源</h2>
        <p class="spec-subtitle">按商品实际已核实与大模型抽取属性动态展示；每项参数均支持知识库原件定位与官网交叉核验。</p>
      </div>
      <div class="spec-tools">
        <div class="spec-filter-pills" role="tablist" aria-label="参数状态筛选">
          <button
            type="button"
            role="tab"
            :aria-selected="qualityFilter === 'known'"
            class="spec-pill"
            :class="{ 'is-active': qualityFilter === 'known' }"
            @click="qualityFilter = 'known'"
          >
            已核验 ({{ knownCount }})
          </button>
          <button
            v-if="otherCount > 0"
            type="button"
            role="tab"
            :aria-selected="qualityFilter === 'all'"
            class="spec-pill"
            :class="{ 'is-active': qualityFilter === 'all' }"
            @click="qualityFilter = 'all'"
          >
            全部 ({{ relevantSpecs.length }})
          </button>
        </div>
        <label class="spec-search-box">
          <input
            v-model="searchQuery"
            type="search"
            placeholder="筛选参数名、数值或出处…"
            aria-label="筛选技术参数"
          />
        </label>
      </div>
    </div>

    <div v-if="filteredSpecs.length" class="spec-table-wrap" tabindex="0" role="region" aria-label="商品规格及资料依据，可横向滚动">
      <table class="spec-grid-table">
        <thead>
          <tr>
            <th scope="col" class="col-param">技术参数</th>
            <th scope="col" class="col-value">资料给出的值</th>
            <th scope="col" class="col-source">来源与说明（双轨溯源）</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in filteredSpecs"
            :id="`catalog-spec-${skuId}-${item.id}`"
            :key="item.id"
            tabindex="-1"
            :class="{
              'is-highlighted': storefrontUi.highlightedSpec === `${skuId}:${item.id}` || activeSpecId === item.id,
              'is-muted': item.quality !== 'known'
            }"
          >
            <th scope="row" class="cell-param">
              <span class="param-name">{{ item.label }}</span>
              <span class="status-badge" :class="`is-${item.quality}`">{{ statusText(item.quality) }}</span>
            </th>
            <td class="cell-value">
              <span class="value-text">{{ specLabel(item) }}</span>
              <span v-if="item.raw_value && item.raw_value !== String(item.value ?? '')" class="raw-note">
                原文：{{ item.raw_value }}{{ item.raw_unit ? ` ${item.raw_unit}` : '' }}
              </span>
            </td>
            <td class="cell-source">
              <div v-if="item.source_title || item.source_excerpt || item.source_url" class="source-stack">
                <div class="source-actions">
                  <button
                    v-if="item.source_title || item.source_excerpt"
                    type="button"
                    class="kb-evidence-btn"
                    @click="emit('preview-evidence', item)"
                  >
                    <span class="kb-dot" aria-hidden="true"></span>
                    <span>
                      {{ item.page_start ? `知识库原件 · 第 ${item.page_start} 页` : '知识库摘录溯源' }}
                    </span>
                  </button>
                  <a
                    v-if="item.source_url"
                    :href="item.source_url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="official-link"
                  >
                    官网核验 ↗
                  </a>
                </div>
                <p v-if="item.source_excerpt" class="source-excerpt" :title="item.source_excerpt">
                  {{ item.source_excerpt }}
                </p>
                <p v-else-if="item.source_title" class="source-meta-title">
                  {{ item.source_title }}
                </p>
              </div>
              <span v-else class="source-empty">
                {{ item.quality === 'not_applicable' ? '该项不适用于此商品品类' : '受系列边界保护，未作推断' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="spec-empty-state">
      {{ searchQuery.trim() ? '未找到匹配的技术参数，请尝试其他关键词。' : '该商品暂未登记已核实规格属性。' }}
    </p>
  </section>
</template>

<style scoped>
.spec-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 22px;
}

.spec-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.spec-title {
  margin: 0 0 4px;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}

.spec-subtitle {
  margin: 0;
  font-size: 13px;
  color: #64748b;
  line-height: 1.5;
}

.spec-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.spec-filter-pills {
  display: inline-flex;
  background: #f1f5f9;
  padding: 3px;
  border-radius: 8px;
  gap: 2px;
}

.spec-pill {
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}

.spec-pill.is-active {
  background: #ffffff;
  color: #1e3a8a;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.spec-search-box {
  display: inline-flex;
  align-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  padding: 0 10px;
  height: 32px;
  min-width: 210px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.spec-search-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}

.spec-search-box input {
  width: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 12.5px;
  color: #0f172a;
}

.spec-table-wrap {
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.spec-grid-table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  font-size: 13.5px;
}

.spec-grid-table thead th {
  background: #f8fafc;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  padding: 11px 14px;
  border-bottom: 1px solid #e2e8f0;
  white-space: nowrap;
}

.col-param { width: 24%; min-width: 160px; }
.col-value { width: 26%; min-width: 170px; }
.col-source { width: 50%; min-width: 280px; }

.spec-grid-table tbody tr {
  border-bottom: 1px solid #f1f5f9;
  transition: background 0.14s ease;
}

.spec-grid-table tbody tr:last-child {
  border-bottom: 0;
}

.spec-grid-table tbody tr:nth-child(even) {
  background: #fafcff;
}

.spec-grid-table tbody tr:hover {
  background: #f1f5f9;
}

.spec-grid-table tbody tr.is-highlighted {
  background: #fef3c7;
  outline: 2px solid #f59e0b;
  outline-offset: -2px;
}

.spec-grid-table tbody tr.is-muted {
  opacity: 0.78;
}

.spec-grid-table tbody th,
.spec-grid-table tbody td {
  padding: 12px 14px;
  vertical-align: top;
}

.cell-param {
  font-weight: 500;
  color: #0f172a;
}

.param-name {
  display: block;
  margin-bottom: 5px;
  line-height: 1.4;
}

.status-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 6px;
}

.status-badge.is-known {
  color: #059669;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
}

.status-badge.is-unknown,
.status-badge.is-not_applicable {
  color: #64748b;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
}

.cell-value {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.value-text {
  display: block;
  font-weight: 600;
  color: #0f172a;
  line-height: 1.45;
}

.raw-note {
  display: block;
  margin-top: 4px;
  font-size: 11.5px;
  color: #64748b;
}

.source-stack {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.source-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.kb-evidence-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: #1e3a8a;
  font-size: 12px;
  font-weight: 600;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.kb-evidence-btn:hover {
  background: #dbeafe;
  border-color: #93c5fd;
}

.kb-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #f59e0b;
}

.official-link {
  font-size: 12px;
  font-weight: 500;
  color: #2563eb;
  text-decoration: none;
  padding: 3px 6px;
  border-radius: 6px;
}

.official-link:hover {
  background: #eff6ff;
  text-decoration: underline;
}

.source-excerpt {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.55;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.source-meta-title {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}

.source-empty {
  font-size: 12.5px;
  color: #64748b;
}

.spec-empty-state {
  margin: 0;
  padding: 20px;
  text-align: center;
  font-size: 13px;
  color: #64748b;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
}
</style>
