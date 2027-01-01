<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { specLabel } from '../types'
import { addSelection, loadSelection, selection, toggleComparison } from '../selection-store'
import { recordRecentEntity } from '../../../services/workspace-hub'
import ProductGallery from './ProductGallery.vue'
import type { PurchaseChoice } from '../../../services/commerce-operations'
import CheckoutAvailability from '../../../components/commerce/CheckoutAvailability.vue'
import SandboxOrderModal, { type SandboxOrderDraftItem } from './SandboxOrderModal.vue'

const props = defineProps<{
  skuId: string
  detailHref: string
  hasPrev?: boolean
  hasNext?: boolean
  positionLabel?: string
  transitionImage?: boolean
  transitionImageSrc?: string
}>()
const emit = defineEmits<{
  close: [options?: { transition?: boolean }]
  ask: [skuId: string]
  step: [delta: -1 | 1]
}>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => `detail:${props.skuId}`)
const isCompared = computed(() => selection.compareIds.includes(props.skuId))
const isSelected = computed(() => selection.items.some(item => item.skuId === props.skuId))
const addingSelection = ref(false)
const selectionError = ref('')
const head = ref<HTMLElement>()
const closeButton = ref<HTMLButtonElement>()
const body = ref<HTMLElement>()
const direction = ref<-1 | 1>(1)
const checkoutEntry = ref<InstanceType<typeof CheckoutAvailability>>()
const purchaseChoice = shallowRef<PurchaseChoice>()
function openCheckout(choice?: PurchaseChoice) {
  if (detail.data.value?.sku_id !== props.skuId) return
  purchaseChoice.value = choice
  sandboxOrderOpen.value = true
}
const sandboxOrderOpen = ref(false)

const sandboxDraftItems = computed<SandboxOrderDraftItem[]>(() => {
  const item = detail.data.value
  if (!item) return []
  return [{
    skuId: item.sku_id,
    name: item.name,
    modelCode: item.model_code,
    brand: item.brand,
    quantity: 1,
  }]
})

watch(() => props.skuId, () => {
  const previousFocus = document.activeElement
  void nextTick(() => {
    if (body.value) body.value.scrollTop = 0
    if (!head.value?.contains(previousFocus) || previousFocus?.matches(':disabled')) closeButton.value?.focus({ preventScroll: true })
  })
  selectionError.value = ''
  sandboxOrderOpen.value = false
  purchaseChoice.value = undefined
})
watch(() => detail.data.value, item => {
  if (!item) return
  recordRecentEntity({
    kind: 'sku',
    id: item.sku_id,
    label: `${item.brand} ${item.model_code} · ${item.name}`,
    path: `/catalog/sku/${encodeURIComponent(item.sku_id)}`,
    subtitle: item.category_name,
  })
})

const completeness = computed(() => {
  const specs = detail.data.value?.specifications ?? []
  const applicable = specs.filter(item => item.quality !== 'not_applicable')
  if (!applicable.length) return null
  const known = applicable.filter(item => item.quality === 'known' && item.evidence_status === 'verified').length
  return {
    known,
    total: applicable.length,
    percent: Math.round((known / applicable.length) * 100),
  }
})

const previewSpecs = computed(() => {
  const specs = detail.data.value?.specifications ?? []
  if (!specs.length) return []
  const known = specs.filter(item => item.quality === 'known')
  const unknown = specs.filter(item => item.quality === 'unknown')
  return known.length ? [...known, ...unknown].slice(0, 8) : specs.slice(0, 6)
})

function step(delta: -1 | 1) {
  if (sandboxOrderOpen.value || selection.compareOverflow.open || addingSelection.value || !(delta < 0 ? props.hasPrev : props.hasNext)) return
  direction.value = delta
  emit('step', delta)
}

function switchModel(event: KeyboardEvent) {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return
  if (event.target instanceof Element && event.target.closest('button, a[href], input, textarea, select, [contenteditable], [role="combobox"], [role="listbox"], .detail-gallery')) return
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
  event.preventDefault()
  event.stopPropagation()
  step(event.key === 'ArrowLeft' ? -1 : 1)
}
onMounted(() => loadSelection())

async function handleAddSelection() {
  if (addingSelection.value || !detail.data.value || isSelected.value || selection.persistence === 'conflict') return
  addingSelection.value = true
  selectionError.value = ''
  try {
    await addSelection(detail.data.value)
  } catch (failure) {
    selectionError.value = failure instanceof Error ? failure.message : '选型清单暂不可写入，请稍后重试。'
  } finally {
    addingSelection.value = false
  }
}

function handleAsk() {
  emit('ask', props.skuId)
}
</script>
<template>
  <section class="quick-preview-dialog" :inert="sandboxOrderOpen" @keydown="switchModel">
    <header ref="head" class="modal-head">
      <div class="modal-head-copy">
        <span v-if="detail.data.value" class="modal-eyebrow">
          {{ detail.data.value.brand }} · {{ detail.data.value.category_name }}
        </span>
        <strong id="catalog-preview-heading" class="modal-title" aria-live="polite">
          <template v-if="detail.data.value">
            <span>{{ detail.data.value.name }}</span>
            <code class="modal-model-code">{{ detail.data.value.model_code }}</code>
          </template>
          <template v-else>商品快速预览</template>
        </strong>
      </div>
      <div class="modal-head-controls">
        <div v-if="positionLabel" class="preview-stepper" role="group" aria-label="切换本页相邻型号（快捷键 左/右方向键）">
          <button
            type="button"
            class="stepper-btn"
            :disabled="!hasPrev || addingSelection"
            aria-label="上一款型号（左方向键）"
            title="上一款（←）"
            @click="step(-1)"
          >
            ‹ 上一款
          </button>
          <span class="stepper-pos" aria-live="polite">{{ positionLabel }}</span>
          <button
            type="button"
            class="stepper-btn"
            :disabled="!hasNext || addingSelection"
            aria-label="下一款型号（右方向键）"
            title="下一款（→）"
            @click="step(1)"
          >
            下一款 ›
          </button>
          <kbd class="stepper-kbd" aria-hidden="true">← / →</kbd>
        </div>
        <button ref="closeButton" type="button" class="modal-close-btn" autofocus aria-label="关闭商品预览" @click="emit('close')">✕</button>
      </div>
    </header>

    <div ref="body" class="modal-body" :class="{ 'is-split': !!detail.data.value || detail.loading.value }">
      <div v-if="detail.loading.value" class="preview-skeleton" role="status" aria-label="正在读取商品详情">
        <div class="preview-sk-stage shimmer"></div>
        <div class="preview-sk-info">
          <div class="preview-sk-line is-short shimmer"></div>
          <div class="preview-sk-line shimmer"></div>
          <div class="preview-sk-grid">
            <div v-for="slot in 6" :key="slot" class="preview-sk-cell shimmer"></div>
          </div>
        </div>
      </div>
      <section v-else-if="detail.error.value" class="catalog-read-state preview-state-box" role="alert">
        <p>{{ detail.error.value.message }}</p>
        <button class="modal-btn-outline" type="button" @click="detail.refresh">重新读取</button>
      </section>
      <div v-else-if="detail.data.value" :key="skuId" class="preview-split" :class="{ 'step-back': direction < 0 }">
        <div class="preview-stage-col">
          <div class="modal-gallery">
            <ProductGallery
              :path="detail.data.value.image_path"
              :images="detail.data.value.images"
              :name="detail.data.value.name"
              :category-id="detail.data.value.category_id"
              :category-name="detail.data.value.category_name"
              :transition-image="transitionImage"
              :transition-image-src="transitionImageSrc"
              detail
            />
          </div>
        </div>

        <div class="preview-info-col">
          <div class="modal-badges">
            <span :class="['preview-doc-pill', { 'is-success': detail.data.value.document_count > 0 }]">
              {{ detail.data.value.document_count > 0 ? `${detail.data.value.document_count} 份归档资料` : '仅基础参数' }}
            </span>
            <span
              v-for="tag in detail.data.value.semantic_tags ?? []"
              :key="tag.tag_key"
              :class="['modal-sem-pill', `is-${tag.tag_group}`]"
              :title="tag.source_excerpt || tag.display_label"
            >
              {{ tag.display_label }}
            </span>
          </div>

          <p v-if="detail.data.value.description" class="modal-desc">{{ detail.data.value.description }}</p>

          <div v-if="completeness" class="preview-completeness" :title="`已核验 ${completeness.known} / ${completeness.total} 项适用参数`">
            <div class="preview-completeness-head">
              <span>参数核验完整度</span>
              <strong>{{ completeness.known }} / {{ completeness.total }}（{{ completeness.percent }}%）</strong>
            </div>
            <div class="preview-completeness-track" aria-hidden="true">
              <span class="preview-completeness-fill" :style="{ width: `${completeness.percent}%` }"></span>
            </div>
          </div>

          <section class="preview-specs-section" aria-label="核心规格参数">
            <div class="preview-section-head">
              <h3>核心参数</h3>
              <span class="preview-section-hint">未知参数以资料未确认为准</span>
            </div>
            <dl v-if="previewSpecs.length" class="preview-spec-grid">
              <div v-for="item in previewSpecs" :key="item.id" class="preview-spec-cell">
                <dt>{{ item.label }}</dt>
                <dd :class="{ 'is-unknown': item.quality === 'unknown' }" :title="specLabel(item)">
                  {{ item.evidence_conflict ? '来源冲突，需核对' : specLabel(item) }}
                </dd>
              </div>
            </dl>
            <p v-else class="modal-desc">暂未登记规格，请查看完整详情和关联资料。</p>
          </section>

        </div>
      </div>
    </div>

    <footer class="modal-foot">
      <div class="modal-foot-secondary">
        <a class="modal-detail-link" :href="detailHref" @click="emit('close', { transition: false })">详情与文档</a>
        <button v-if="detail.data.value" type="button" class="modal-btn-outline" @click="handleAsk">问 AI 助手</button>
        <CheckoutAvailability v-if="detail.data.value" :key="skuId" ref="checkoutEntry" @open="openCheckout" />
      </div>
      <p v-if="selectionError" class="preview-selection-error" role="alert">{{ selectionError }}</p>
      <p v-else-if="selection.persistence === 'unavailable' || selection.persistence === 'conflict'" class="preview-selection-error" role="status">
        {{ selection.persistence === 'unavailable' ? '本机存储不可用，清单仅在本页内存中保留。' : selection.notice }}
      </p>
      <div class="modal-foot-actions">
        <button
          type="button"
          :class="['modal-btn-outline', { 'is-picked': isSelected }]"
          :disabled="addingSelection || !detail.data.value || isSelected || selection.persistence === 'conflict'"
          @click="handleAddSelection"
        >
          {{ addingSelection ? '加入中…' : isSelected ? '✓ 已在选型' : '加入选型' }}
        </button>
        <button type="button" class="modal-btn-primary" :aria-pressed="isCompared" @click="toggleComparison(skuId)">
          {{ isCompared ? '✓ 移出对比' : '+ 加入对比' }}
        </button>
      </div>
    </footer>
  </section>
  <SandboxOrderModal
    :key="skuId"
    :open="sandboxOrderOpen"
    :purchase-choice="purchaseChoice"
    source-type="sku_detail"
    :items="sandboxDraftItems"
    @close="sandboxOrderOpen = false; purchaseChoice = undefined"
    @closed="checkoutEntry?.focus()"
  />
</template>
<style scoped>
.quick-preview-dialog {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  grid-template-columns: minmax(0, 1fr);
  flex: 1;
  overflow-wrap: anywhere;
  height: 100%;
  min-height: 0;
  color: var(--color-text);
  background: var(--color-surface);
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 20px;
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface);
}
.modal-head-copy {
  min-width: 0;
  display: grid;
  gap: 2px;
  max-height: 15dvh;
  overflow: auto;
}
.modal-eyebrow {
  font-size: var(--font-auxiliary);
  font-weight: 600;
  color: var(--color-text-muted);
  letter-spacing: 0.02em;
}
.modal-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 16px;
  font-weight: 700;
  color: var(--color-text);
  line-height: 1.3;
}
.modal-model-code {
  font-family: var(--font-mono);
  font-size: var(--font-table);
  font-weight: 500;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  padding: 2px 7px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.modal-head-controls {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.preview-stepper {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.stepper-kbd {
  margin: 0 4px 0 2px;
  padding: 2px 6px;
  border-radius: 5px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text-muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
  line-height: 1.3;
}
.stepper-btn {
  height: 28px;
  padding: 0 9px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.stepper-btn:hover:not(:disabled) {
  background: var(--color-surface);
  color: var(--color-primary);
}
.stepper-btn:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}
.stepper-pos {
  padding: 0 6px;
  font-size: var(--font-auxiliary);
  font-weight: 600;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.modal-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.modal-close-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}

.modal-body {
  min-height: 0;
  overflow-y: auto;
  padding: 18px 20px;
}
.modal-body.is-split {
  padding: 0;
  overflow: hidden;
}
.preview-state-box {
  margin: 0;
}
.preview-split {
  display: grid;
  grid-template-columns: minmax(0, 48%) minmax(0, 52%);
  height: 100%;
  min-height: 0;
}
.preview-stage-col {
  padding: 20px;
  background: var(--color-surface-subtle);
  border-right: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  justify-content: safe center;
  min-width: 0;
  overflow-y: auto;
}
.modal-gallery {
  width: 100%;
}
.preview-stage-col :deep(.gallery-stage) {
  aspect-ratio: 4 / 3;
  border-radius: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
}
.preview-stage-col :deep(.gallery-slide .detail-blueprint) {
  width: 100%;
  height: 100%;
  aspect-ratio: auto;
  border: 0;
  border-radius: 0;
  padding: 14px;
  background: transparent;
}
.preview-stage-col :deep(.gallery-slide img),
.preview-stage-col :deep(.detail-blueprint img.card-photo) {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.preview-stage-col :deep(.detail-blueprint.is-blueprint) {
  width: 100%;
  aspect-ratio: 4 / 3;
  border-radius: 12px;
  border: 1px solid var(--color-border);
  padding: 24px 20px 32px;
}
.preview-stage-col :deep(.gallery-thumbs) {
  justify-content: flex-start;
  padding-top: 2px;
}
.preview-stage-col :deep(.gallery-thumb) {
  width: 58px;
  height: 44px;
  border-radius: 8px;
  border: 1.5px solid var(--color-border);
  background: var(--color-surface);
}
.preview-stage-col :deep(.gallery-thumb.is-active) {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px var(--color-primary-halo);
}
.preview-stage-col :deep(.catalog-reading-note) {
  margin: 4px 0 0;
  font-size: var(--font-auxiliary);
  color: var(--color-text-muted);
}

.preview-info-col {
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.modal-badges {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.preview-doc-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: var(--font-auxiliary);
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.preview-doc-pill.is-success {
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  color: var(--color-success);
}
.modal-sem-pill {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: var(--font-auxiliary);
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.modal-sem-pill.is-feature { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.modal-sem-pill.is-scene { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.modal-sem-pill.is-accessory { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
.modal-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--color-secondary);
}

.preview-completeness {
  display: grid;
  gap: 5px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.preview-completeness-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  color: var(--color-secondary);
}
.preview-completeness-head strong {
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
.preview-completeness-track {
  height: 3px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-border-strong) 60%, transparent);
  overflow: hidden;
}
.preview-completeness-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--color-primary), var(--color-success));
}

.preview-specs-section {
  display: grid;
  gap: 8px;
}
.preview-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.preview-section-head h3 {
  margin: 0;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--color-text);
}
.preview-section-hint {
  font-size: 11px;
  color: var(--color-text-muted);
}
.preview-spec-grid {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.preview-spec-cell {
  display: grid;
  gap: 4px;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: color-mix(in srgb, var(--color-surface) 60%, var(--color-surface-subtle));
  min-width: 0;
}
.preview-spec-cell dt {
  font-size: var(--font-auxiliary);
  color: var(--color-text-muted);
  line-height: 1.3;
}
.preview-spec-cell dd {
  margin: 0;
  font-size: var(--font-table);
  font-weight: 600;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.preview-spec-cell dd.is-unknown {
  color: var(--color-text-muted);
  font-weight: 400;
}
.preview-selection-error {
  margin: 0;
  font-size: 12px;
  color: var(--color-danger);
}

.preview-skeleton {
  display: grid;
  grid-template-columns: minmax(0, 48%) minmax(0, 52%);
  height: 100%;
  min-height: 360px;
}
.preview-sk-stage {
  margin: 20px;
  border-radius: 12px;
  min-height: 260px;
}
.preview-sk-info {
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.preview-sk-line {
  height: 14px;
  border-radius: 6px;
}
.preview-sk-line.is-short {
  width: 44%;
}
.preview-sk-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 6px;
}
.preview-sk-cell {
  height: 54px;
  border-radius: 10px;
}
.shimmer {
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}

.modal-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 20px;
  border-top: 1px solid var(--color-border);
  background: var(--color-surface);
}
.modal-detail-link {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-primary);
  text-decoration: none;
}
.modal-detail-link:hover {
  color: var(--color-primary-hover);
}
.modal-foot-secondary, .modal-foot-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.modal-foot-secondary { min-width: 0; }
.modal-foot-actions {
  margin-left: auto;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.modal-btn-outline,
.modal-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  padding: 0 13px;
  border-radius: 8px;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.modal-btn-outline {
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-weight: 500;
}
.modal-btn-outline:hover:not(:disabled) {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.modal-btn-outline.is-picked {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.modal-btn-outline:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.modal-btn-primary {
  border: 1px solid var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
  box-shadow: var(--shadow-btn-primary);
}
.modal-btn-primary:hover {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}

@media (prefers-reduced-motion: no-preference) {
  .preview-split { animation: preview-swap 200ms var(--ease-panel); }
  .preview-split.step-back { --step-offset: -16px; }
  .preview-split:focus-within { animation: none; }
}
@keyframes preview-swap {
  from { opacity: 0; transform: translateX(var(--step-offset, 16px)); }
  to { opacity: 1; transform: translateX(0); }
}
@media (max-width: 900px) {
  .modal-body.is-split {
    overflow-y: auto;
  }
  .preview-split,
  .preview-skeleton {
    grid-template-columns: 1fr;
    height: auto;
  }
  .preview-stage-col {
    border-right: 0;
    border-bottom: 1px solid var(--color-border);
    padding: 16px;
  }
  .preview-info-col {
    padding: 16px;
    overflow: visible;
  }
}

@media (max-width: 768px) {
  .modal-head { padding: 8px 12px; flex-wrap: wrap; gap: 4px; }
  .modal-head-copy { width: 100%; }
  .modal-head-controls { width: 100%; justify-content: space-between; gap: 4px; }
  .modal-close-btn { margin-left: auto; min-width: 44px; min-height: 44px; }
  .stepper-kbd { display: none; }
  .preview-stepper .stepper-btn { min-height: 44px; padding: 0 6px; font-size: 13px; }
  .preview-spec-grid, .preview-sk-grid { grid-template-columns: 1fr; }
  .modal-foot { padding: 8px 12px; gap: 8px; }
  .modal-foot-secondary { width: 100%; order: 2; }
  .modal-foot-actions { width: 100%; flex-wrap: nowrap; }
  .modal-foot-actions { order: 1; }
  .modal-foot-actions > button { flex: 1; min-height: 44px; }
}
@media (max-height: 480px) {
  .modal-head { flex-wrap: nowrap; padding-block: 4px; }
  .modal-head-copy { width: auto; }
  .modal-head-controls { width: auto; }
  .modal-head-copy { max-height: 48px; }
  .modal-foot { padding-block: 4px; max-height: 30dvh; overflow: auto; }
}
</style>
