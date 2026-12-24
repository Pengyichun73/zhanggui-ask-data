<script setup lang="ts">
import { computed } from 'vue'
import type { CatalogAttribute, CatalogSku } from '../types'
import { specLabel } from '../types'
import { selection } from '../selection-store'
import ProductGallery from './ProductGallery.vue'
import SelectionButtons from './SelectionButtons.vue'
const props = defineProps<{ sku: CatalogSku; search: string; priority?: CatalogAttribute[] }>()
const compared = computed(() => selection.compareIds.includes(props.sku.sku_id))
const detailHref = computed(() => `#/catalog/sku/${encodeURIComponent(props.sku.sku_id)}${props.search ? '?' + props.search : ''}`)
const summary = computed(() => {
  const specs = props.sku.specifications
  const priority = (props.priority ?? []).filter(attribute => attribute.category_id === props.sku.category_id)
  return [...priority, ...specs.filter(spec => !priority.some(attribute => attribute.id === spec.id))].slice(0, 3).map(attribute => {
    const spec = specs.find(item => item.id === attribute.id)
    return { id: attribute.id, label: attribute.label, text: spec ? specLabel(spec) : '未提供', unknown: !spec || spec.quality === 'unknown' }
  })
})
defineEmits<{ ask: [skuId: string]; preview: [skuId: string] }>()
</script>
<template>
  <article :class="['product-card', { 'is-compared': compared }]">
    <div class="card-stage">
      <ProductGallery :path="sku.image_path" :images="sku.images" :name="sku.name" :category-id="sku.category_id" :category-name="sku.category_name">
        <div class="stage-badges">
          <span class="stage-badge">{{ sku.category_name }}</span>
          <span :class="['stage-badge', { 'is-success': sku.document_count > 0 }]">{{ sku.document_count }} 份资料</span>
        </div>
      </ProductGallery>
      <button type="button" class="card-preview-hit" :aria-label="`快速预览 ${sku.name}`" @click="$emit('preview', sku.sku_id)"></button>
    </div>

    <div class="card-body">
      <div class="card-meta-row">
        <span class="card-brand">{{ sku.brand }}</span>
        <span class="card-model">{{ sku.model_code }}</span>
      </div>
      <h2 class="card-title">
        <button type="button" @click="$emit('preview', sku.sku_id)">{{ sku.name }}</button>
      </h2>
      <dl class="spec-list">
        <div v-for="item in summary" :key="item.id" class="spec-row">
          <dt>{{ item.label }}</dt>
          <dd :class="{ 'is-unknown': item.unknown }" :title="item.text">{{ item.text }}</dd>
        </div>
      </dl>
    </div>

    <div class="card-footer">
      <SelectionButtons :sku-id="sku.sku_id" :detail-href="detailHref" @ask="$emit('ask', sku.sku_id)" />
      <a class="card-detail-link" :href="detailHref">详情 →</a>
    </div>
  </article>
</template>
<style scoped>
.product-card {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: none;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.product-card:hover {
  border-color: #bfdbfe;
  box-shadow: none;
  transform: none;
}
.product-card.is-compared {
  border-color: #2563eb;
  background: #fcfdff;
}

.card-stage {
  position: relative;
  height: 132px;
  background:
    radial-gradient(rgba(37, 99, 235, 0.07) 1px, transparent 1px) 0 0 / 16px 16px,
    #f8fafc;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  overflow: hidden;
  cursor: pointer;
}
.card-stage :deep(.card-visual) {
  height: 132px;
  aspect-ratio: auto;
  background: transparent;
  border: 0;
  padding: 12px;
}
.card-stage :deep(.card-visual::after) {
  display: none;
}
.card-stage :deep(.card-photo) {
  width: 100%;
  height: 100%;
  object-fit: contain;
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
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.stage-badge.is-success {
  background: #f0fdf4;
  border-color: #bbf7d0;
  color: #15803d;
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
  outline: 2px solid #2563eb;
  outline-offset: -3px;
}

.card-body {
  flex: 1;
  padding: 14px 16px;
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
  color: #64748b;
  font-weight: 500;
}
.card-model {
  font-family: "SFMono-Regular", ui-monospace, Consolas, monospace;
  font-size: 11.5px;
  color: #475569;
  background: #f1f5f9;
  padding: 1px 6px;
  border-radius: 4px;
  font-variant-numeric: tabular-nums;
}
.card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.35;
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
  color: #2563eb;
}

.spec-list {
  margin: 0;
  display: grid;
  gap: 5px;
  padding: 4px 0 0;
  border: 0;
  background: transparent;
}
.spec-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  font-size: 12.5px;
  padding: 3px 0;
  border-bottom: 1px dashed rgba(15, 23, 42, 0.06);
}
.spec-row:last-child {
  border-bottom: 0;
}
.spec-row dt {
  color: #64748b;
  flex-shrink: 0;
}
.spec-row dd {
  margin: 0;
  color: #0f172a;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.spec-row dd.is-unknown {
  color: #94a3b8;
  font-weight: 400;
}

.card-footer {
  margin-top: auto;
  padding: 10px 16px 12px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  background: #f8fafc;
}
.card-detail-link {
  font-size: 12.5px;
  font-weight: 600;
  color: #2563eb;
  text-decoration: none;
  white-space: nowrap;
}
.card-detail-link:hover {
  color: #1d4ed8;
}
</style>
