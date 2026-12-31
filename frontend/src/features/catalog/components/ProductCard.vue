<script setup lang="ts">
import { computed } from 'vue'
import type { CatalogAttribute, CatalogSku } from '../types'
import { specLabel } from '../types'
import { selection } from '../selection-store'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'
import AnimatedGraphic from '../../../components/ui/AnimatedGraphic.vue'

const props = defineProps<{ sku: CatalogSku; search: string; priority?: CatalogAttribute[] }>()
const compared = computed(() => selection.compareIds.includes(props.sku.sku_id))
const detailHref = computed(() => `#/catalog/sku/${encodeURIComponent(props.sku.sku_id)}${props.search ? '?' + props.search : ''}`)

const summary = computed(() => {
  const specs = props.sku.specifications
  const priority = (props.priority ?? []).filter(attribute => attribute.category_id === props.sku.category_id)
  return [...priority, ...specs.filter(spec => !priority.some(attribute => attribute.id === spec.id))].slice(0, 3).map(attribute => {
    const spec = specs.find(item => item.id === attribute.id)
    return {
      id: attribute.id,
      label: attribute.label,
      text: spec ? specLabel(spec) : '暂无可核实数据',
      unknown: !spec || spec.quality === 'unknown',
    }
  })
})

const completeness = computed(() => {
  const applicable = props.sku.specifications.filter(item => item.quality !== 'not_applicable')
  if (!applicable.length) return null
  const known = applicable.filter(item => item.quality === 'known' && item.evidence_status === 'verified').length
  return {
    known,
    total: applicable.length,
    percent: Math.round((known / applicable.length) * 100),
  }
})

defineEmits<{ ask: [skuId: string]; preview: [skuId: string] }>()
</script>

<template>
  <article :class="['product-card', { 'is-compared': compared }]">
    <AnimatedGraphic name="card-glow" />
    <div class="card-stage">
      <ProductGallery
        :path="sku.image_path"
        :images="sku.images"
        :name="sku.name"
        :category-id="sku.category_id"
        :category-name="sku.category_name"
      >
        <div class="stage-badges">
          <span class="stage-badge">{{ sku.category_name }}</span>
          <span :class="['stage-badge', { 'is-success': sku.document_count > 0 }]">
            {{ sku.document_count > 0 ? `${sku.document_count} 份归档资料` : '仅基础参数' }}
          </span>
        </div>
      </ProductGallery>

      <span v-if="compared" class="compared-ribbon">已加入对比</span>
      <span class="quick-preview-pill" aria-hidden="true">快速预览 ↗</span>
      <button
        type="button"
        class="card-preview-hit"
        :aria-label="`快速预览 ${sku.name}`"
        @click="$emit('preview', sku.sku_id)"
      ></button>
    </div>

    <div class="card-body">
      <div class="card-meta-row">
        <span class="card-brand">{{ sku.brand }}</span>
        <span class="card-model">{{ sku.model_code }}</span>
      </div>

      <h2 class="card-title">
        <button type="button" @click="$emit('preview', sku.sku_id)">{{ sku.name }}</button>
      </h2>

      <div v-if="sku.semantic_tags?.length" class="card-semantic-tags">
        <span
          v-for="tag in sku.semantic_tags.slice(0, 3)"
          :key="tag.tag_key"
          :class="['card-sem-pill', `is-${tag.tag_group}`]"
        >
          {{ tag.display_label }}
        </span>
      </div>

      <dl class="spec-list">
        <div v-for="item in summary" :key="item.id" class="spec-row">
          <dt>{{ item.label }}</dt>
          <dd :class="{ 'is-unknown': item.unknown }" :title="item.text">{{ item.text }}</dd>
        </div>
      </dl>

      <div v-if="completeness" class="completeness-bar" :title="`已发布资料 ${completeness.known} / ${completeness.total} 项适用参数`">
        <div class="completeness-head">
          <span>参数核验完整度</span>
          <strong>{{ completeness.known }}/{{ completeness.total }}</strong>
        </div>
        <div class="completeness-track" aria-hidden="true">
          <span class="completeness-fill" :style="{ width: `${completeness.percent}%` }"></span>
        </div>
      </div>
    </div>

    <div class="card-footer">
      <SelectionButtons :sku-id="sku.sku_id" :detail-href="detailHref" @ask="$emit('ask', sku.sku_id)" />
      <a class="card-detail-link" :href="detailHref">
        <span>详情</span>
        <span class="detail-arrow" aria-hidden="true">→</span>
      </a>
    </div>
  </article>
</template>

<style scoped>
.product-card {
  position: relative;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: var(--shadow-card);
  transition: border-color 200ms ease, box-shadow 220ms cubic-bezier(0.16, 1, 0.3, 1), transform 220ms cubic-bezier(0.16, 1, 0.3, 1);
}
.product-card:hover {
  border-color: var(--color-border-strong);
  box-shadow: var(--shadow-card-hover);
  transform: translateY(-3px);
}
.product-card:hover :deep(.ag-card-glow),
.product-card:focus-within :deep(.ag-card-glow) {
  opacity: 0.9;
}
.product-card.is-compared {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px var(--color-primary-halo), var(--shadow-card-hover);
  background: var(--color-surface);
}

.card-stage {
  position: relative;
  aspect-ratio: 4 / 3;
  height: auto;
  min-height: 188px;
  background: linear-gradient(
    180deg,
    color-mix(in srgb, var(--color-surface) 78%, var(--color-surface-subtle)) 0%,
    var(--color-surface-subtle) 100%
  );
  border-bottom: 1px solid var(--color-border);
  overflow: hidden;
  cursor: pointer;
}
.card-stage > :deep(div),
.card-stage :deep(.card-visual) {
  height: 100%;
  min-height: 100%;
  aspect-ratio: 4 / 3;
  background: transparent;
  border: 0;
  padding: 20px;
}
.card-stage > :deep(div) {
  padding: 0;
}
.card-stage :deep(.card-visual.is-blueprint) {
  background-color: var(--color-surface-subtle);
  background-image:
    radial-gradient(color-mix(in srgb, var(--blueprint-stroke) 18%, transparent) 1px, transparent 1px),
    linear-gradient(180deg, color-mix(in srgb, var(--color-surface) 74%, var(--color-surface-subtle)) 0%, var(--color-surface-subtle) 100%);
  background-size: 16px 16px, 100% 100%;
  padding: 22px 20px 30px;
}
.card-stage :deep(.card-visual::after) {
  display: none;
}
.card-stage :deep(.card-photo) {
  width: 100%;
  height: 100%;
  object-fit: contain;
  transition: transform 320ms cubic-bezier(0.16, 1, 0.3, 1);
}
.product-card:hover .card-stage :deep(.card-photo) {
  transform: scale(1.035);
}
.product-card:hover .card-stage :deep(.is-blueprint svg.schematic) {
  color: var(--color-primary);
  transform: scale(1.03);
}
.product-card.is-compared :deep(.card-photo-count) {
  left: 88px;
}

.stage-badges {
  position: absolute;
  top: 10px;
  left: 10px;
  right: 10px;
  z-index: 2;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  pointer-events: none;
}
.stage-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-media-overlay);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  color: var(--color-secondary);
  white-space: nowrap;
}
.stage-badge.is-success {
  background: color-mix(in srgb, var(--color-success-bg) 94%, transparent);
  border-color: var(--color-success-border);
  color: var(--color-success);
}

.compared-ribbon {
  position: absolute;
  bottom: 10px;
  left: 10px;
  z-index: 2;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 11px;
  font-weight: 600;
  pointer-events: none;
}

.quick-preview-pill {
  position: absolute;
  bottom: 10px;
  right: 10px;
  z-index: 2;
  padding: 4px 11px;
  border-radius: 999px;
  background: var(--color-media-overlay);
  color: var(--color-media-ink);
  border: 1px solid var(--color-border-strong);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  box-shadow: var(--shadow-btn-secondary);
  font-size: 11px;
  font-weight: 600;
  opacity: 0;
  transform: translateY(4px);
  transition: opacity 160ms ease, transform 160ms ease;
  pointer-events: none;
}
.product-card:hover .quick-preview-pill,
.product-card:focus-within .quick-preview-pill {
  opacity: 1;
  transform: translateY(0);
}

.card-preview-hit {
  position: absolute;
  inset: 0;
  z-index: 3;
  width: 100%;
  height: 100%;
  border: 0;
  background: transparent;
  cursor: pointer;
}
.card-preview-hit:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: -3px;
}

.card-body {
  flex: 1;
  padding: 15px 16px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-meta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11.5px;
}
.card-brand {
  color: var(--color-secondary);
  font-weight: 600;
}
.card-model {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  padding: 2px 7px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.card-title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: var(--color-text);
  line-height: 1.38;
}
.card-title button {
  border: 0;
  background: none;
  padding: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.card-title button:hover {
  color: var(--color-primary);
}

.spec-list {
  margin: 0;
  display: grid;
  gap: 2px;
  padding-top: 4px;
  border-top: 1px solid color-mix(in srgb, var(--color-border) 85%, transparent);
}
.spec-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  font-size: 12.5px;
  padding: 5px 0;
  border-bottom: 1px solid color-mix(in srgb, var(--color-border) 70%, transparent);
}
.spec-row:last-child {
  border-bottom: 0;
}
.spec-row dt {
  color: var(--color-secondary);
  flex-shrink: 0;
}
.spec-row dd {
  margin: 0;
  color: var(--color-text);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.spec-row dd.is-unknown {
  color: var(--color-text-muted);
  font-weight: 400;
}

.completeness-bar {
  margin-top: auto;
  padding-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.completeness-head {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--color-secondary);
}
.completeness-head strong {
  color: var(--color-secondary);
  font-variant-numeric: tabular-nums;
}
.completeness-track {
  height: 3px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-border-strong) 55%, transparent);
  overflow: hidden;
}
.completeness-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--color-primary), var(--color-success));
}

.card-footer {
  padding: 11px 16px 13px;
  border-top: 1px solid var(--color-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  background: var(--color-surface);
}
.card-detail-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 8px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-primary);
  background: transparent;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 150ms ease, color 150ms ease;
}
.card-detail-link:hover {
  background: var(--color-selected);
  color: var(--color-primary-hover);
}
.detail-arrow {
  transition: transform 150ms ease;
}
.card-detail-link:hover .detail-arrow {
  transform: translateX(2px);
}
.card-semantic-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: -2px;
}
.card-sem-pill {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.card-sem-pill.is-feature { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.card-sem-pill.is-scene { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.card-sem-pill.is-accessory { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
</style>
