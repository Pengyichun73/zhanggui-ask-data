<script setup lang="ts">
import { computed } from 'vue'
import type { CatalogAttribute, CatalogSku } from '../types'
import { specLabel } from '../types'
import { selection } from '../selection-store'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'

const props = defineProps<{
  sku: CatalogSku
  search: string
  priority?: CatalogAttribute[]
  previewImageTransition?: boolean
  previewImageSrc?: string
  entranceIndex?: number
  animateEntrance?: boolean
}>()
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
      text: !spec ? '缺少数据' : spec.evidence_conflict ? '来源冲突，需核对' : specLabel(spec),
      conflict: spec?.evidence_conflict,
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

defineEmits<{ ask: [skuId: string]; preview: [skuId: string, target: HTMLElement] }>()
</script>

<template>
  <article
    class="sku-card"
    :class="{ 'is-compared': compared, 'is-staggered': animateEntrance }"
    :style="animateEntrance ? { '--card-index': Math.min(entranceIndex ?? 0, 5) } : undefined"
    :data-sku="sku.sku_id"
  >
    <div class="card-stage">
      <ProductGallery
        :path="sku.image_path"
        :images="sku.images"
        :name="sku.name"
        :category-id="sku.category_id"
        :category-name="sku.category_name"
        :transition-image="previewImageTransition"
        :transition-image-src="previewImageSrc"
      />
      <span class="quick-preview-pill" aria-hidden="true">快速预览</span>
      <button
        type="button"
        class="card-preview-hit"
        :aria-label="`快速预览 ${sku.name}`"
        @click="$emit('preview', sku.sku_id, $event.currentTarget as HTMLElement)"
      ></button>
    </div>

    <div class="card-body">
      <div class="card-meta-row">
        <span class="card-brand">{{ sku.brand }}</span>
        <span class="card-model">{{ sku.model_code }}</span>
      </div>

      <h2 class="card-title">
        <button type="button" @click="$emit('preview', sku.sku_id, $event.currentTarget as HTMLElement)">{{ sku.name }}</button>
      </h2>

      <div class="card-semantic-tags">
        <span class="card-sem-pill">{{ sku.category_name }}</span>
        <span v-if="compared" class="card-sem-pill is-feature">✓ 已对比</span>
        <span
          v-for="tag in sku.semantic_tags?.slice(0, 3) ?? []"
          :key="tag.tag_key"
          :class="['card-sem-pill', `is-${tag.tag_group}`]"
        >
          {{ tag.display_label }}
        </span>
      </div>

      <dl class="spec-list">
        <div v-for="item in summary" :key="item.id" class="spec-row">
          <dt>{{ item.label }}</dt>
          <dd :class="{ 'is-unknown': item.unknown, 'has-conflict': item.conflict }" :title="item.text">{{ item.text }}</dd>
        </div>
      </dl>

      <div class="archive-info">
        <span>{{ sku.document_count > 0 ? `${sku.document_count} 份归档资料` : '仅基础参数' }}</span>
        <button type="button" @click="$emit('ask', sku.sku_id)">咨询此款</button>
      </div>
      <div v-if="completeness" class="completeness-bar" :title="`已核验 ${completeness.known} / ${completeness.total} 项适用参数`">
        <div class="completeness-head">
          <span>参数核验完整度</span>
          <strong class="tabular">{{ completeness.known }}/{{ completeness.total }}</strong>
        </div>
        <div class="completeness-track" aria-hidden="true">
          <span class="completeness-fill" :style="{ width: `${completeness.percent}%` }"></span>
        </div>
      </div>
    </div>

    <div class="card-footer">
      <SelectionButtons :sku-id="sku.sku_id" :detail-href="detailHref" />
      <a class="card-detail-link" :href="detailHref">
        <span>详情</span>
      </a>
    </div>
  </article>
</template>

<style scoped>
.sku-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel);
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  transition: border-color var(--duration-micro), box-shadow var(--duration-micro);
}
.sku-card:hover, .sku-card:focus-within { border-color: var(--color-border-strong); }
.sku-card.is-compared { border-color: var(--color-primary-border); }
.sku-card.is-staggered { animation: catalog-card-enter 340ms var(--ease-panel) both; animation-delay: calc(min(var(--card-index, 0), 5) * 50ms); }
@keyframes catalog-card-enter {
  from { opacity: 0; transform: translateY(14px); }
  to { opacity: 1; transform: translateY(0); }
}
.sku-card .card-stage {
  position: relative;
  height: auto;
  aspect-ratio: 4 / 3;
  background: var(--color-surface-subtle);
  border-radius: 11px 11px 0 0;
  overflow: hidden;
  isolation: isolate;
}
.is-compact .sku-card .card-stage { aspect-ratio: 16 / 10; }
.sku-card .card-stage > :deep(div), .sku-card .card-stage :deep(.card-visual) { height: 100%; width: 100%; aspect-ratio: auto; min-height: 0; }
.sku-card .card-stage :deep(img.card-photo) { object-fit: contain; padding: 8px; }
.sku-card .card-stage :deep(.card-photo-count) { top: 8px; bottom: auto; font-size: 12px; }
.quick-preview-pill { position: absolute; top: 8px; right: 8px; padding: 2px 8px; border-radius: 6px; background: var(--color-media-overlay); color: var(--color-media-ink); font-size: 12px; z-index: 2; }
.card-preview-hit { position: absolute; inset: 0; z-index: 3; width: 100%; height: 100%; }
.card-preview-hit:focus-visible { outline-offset: -4px; }
.sku-card .card-body { flex: 1; display: flex; flex-direction: column; gap: 8px; padding: 16px; }
.is-compact .sku-card .card-body { padding: 12px; }
.sku-card .card-meta-row, .completeness-head, .archive-info, .sku-card .spec-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 8px;
  font-size: var(--font-table);
  line-height: var(--line-table);
  color: var(--color-secondary);
}
.sku-card .card-model { font: 600 14px/22px var(--font-mono); color: var(--color-text); user-select: all; }
.sku-card .card-title { font-size: 16px; line-height: 24px; min-height: 48px; font-weight: 600; }
.card-title button { text-align: left; font: inherit; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.card-title button:hover, .archive-info button, .card-detail-link { color: var(--color-primary); }
.card-semantic-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.card-sem-pill { font-size: 12px; line-height: 20px; padding: 2px 6px; background: var(--color-surface-subtle); color: var(--color-secondary); border-radius: 4px; }
.card-sem-pill.is-feature { background: var(--color-selected); color: var(--color-primary); }
.card-sem-pill.is-scene { background: var(--color-success-bg); color: var(--color-success); }
.card-sem-pill.is-accessory { background: var(--color-warning-bg); color: var(--color-warning); }
.sku-card .spec-list { display: grid; margin: 0; }
.sku-card .spec-row { padding-block: 6px; border-bottom: 1px solid var(--color-border); }
.sku-card .spec-row dd { margin-left: auto; color: var(--color-text); text-align: right; font-weight: 500; font-variant-numeric: tabular-nums; white-space: normal; overflow-wrap: anywhere; }
.sku-card .spec-row .is-unknown { color: var(--color-text-muted); font-weight: 400; }
.sku-card .spec-row .has-conflict { color: var(--color-warning); }
.completeness-head, .archive-info { font-size: var(--font-auxiliary); }
.archive-info { margin-top: auto; align-items: center; }
.archive-info button { min-height: 34px; }
.completeness-track { height: 3px; margin-top: 4px; background: var(--color-border); }
.completeness-fill { display: block; height: 100%; background: var(--color-primary); }
.sku-card .card-footer { padding: 12px; border-top: 1px solid var(--color-border); display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.card-detail-link { display: inline-grid; place-items: center; min-height: 40px; min-width: 44px; font-size: 14px; }
@media (pointer: coarse) {
  .card-detail-link, .archive-info button { min-height: 44px; }
}
@media (prefers-reduced-motion: reduce) {
  .sku-card.is-staggered { animation: none; }
}
</style>
