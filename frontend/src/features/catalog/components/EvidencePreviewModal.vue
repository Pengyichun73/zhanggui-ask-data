<script setup lang="ts">
import { prefersReducedMotion } from '../../../services/motion'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import MotionModal from '../../../components/ui/MotionModal.vue'
import type { CatalogEvidencePreviewResponse, CatalogSpecification } from '../types'
import { fetchEvidencePreview } from '../../../services/catalog'

const props = defineProps<{
  open: boolean
  skuId: string
  spec: CatalogSpecification | null
  allSpecs: CatalogSpecification[]
}>()

const emit = defineEmits<{
  close: []
  selectSpec: [attributeId: string]
  consultManual: []
}>()

const loading = ref(false)
const data = ref<CatalogEvidencePreviewResponse | null>(null)
const currentPage = ref<number>(1)
const viewMode = ref<'layout' | 'ocr'>('layout')
const showHighlight = ref(true)
const zoom = ref<number>(100)
const imageFailed = ref(false)
const canvasWrap = ref<HTMLElement>()
const lightboxRoot = ref<HTMLElement>()
const lightboxCloseButton = ref<HTMLButtonElement>()
let lightboxOpener: HTMLElement | undefined
let abortController: AbortController | null = null

const lightbox = ref<{ open: boolean; src: string; caption: string; isMainPage: boolean; zoom: number }>({
  open: false,
  src: '',
  caption: '',
  isMainPage: false,
  zoom: 150,
})

function openLightbox(src: string, caption: string, isMainPage = false) {
  lightboxOpener = document.activeElement instanceof HTMLElement ? document.activeElement : undefined
  lightbox.value = { open: true, src, caption, isMainPage, zoom: isMainPage ? 150 : 175 }
  void nextTick(() => lightboxCloseButton.value?.focus({ preventScroll: true }))
}
function closeLightbox() {
  lightbox.value.open = false
  void nextTick(() => {
    if (lightboxOpener?.isConnected && lightboxOpener.getClientRects().length) lightboxOpener.focus({ preventScroll: true })
    lightboxOpener = undefined
  })
}
function handleModalClose() {
  if (lightbox.value.open) {
    closeLightbox()
    return
  }
  emit('close')
}

function handleLightboxKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    closeLightbox()
    return
  }
  if (event.key !== 'Tab') return
  const controls = Array.from(lightboxRoot.value?.querySelectorAll<HTMLElement>('button:not(:disabled), [tabindex="0"]') ?? [])
  const first = controls[0]
  const last = controls.at(-1)
  if (!first || !last) return
  event.stopPropagation()
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus({ preventScroll: true })
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus({ preventScroll: true })
  }
}

const activeHighlights = computed(() =>
  (data.value?.highlights ?? []).filter(item => item.page === currentPage.value),
)

const isVisualAvailable = computed(() =>
  Boolean(data.value?.original_available && data.value?.render?.signed_url && !imageFailed.value),
)

const tierInfo = computed(() => {
  const tier = data.value?.evidence_tier
  if (isVisualAvailable.value || tier === 'published_original') {
    return { label: data.value?.evidence_tier_label ?? '已归档原件页图', cls: 'is-original' }
  }
  if (tier === 'description_excerpt') {
    return { label: data.value?.evidence_tier_label ?? '商品简介原文依据', cls: 'is-excerpt' }
  }
  return { label: data.value?.evidence_tier_label ?? '目录登记来源', cls: 'is-catalog' }
})

const highlightedDescription = computed(() => {
  const ctx = data.value?.product_description_context
  if (!ctx?.full_text) return null
  const text = ctx.full_text
  if (
    typeof ctx.match_start === 'number' &&
    typeof ctx.match_end === 'number' &&
    ctx.match_start >= 0 &&
    ctx.match_end > ctx.match_start &&
    ctx.match_end <= text.length
  ) {
    return {
      before: text.slice(0, ctx.match_start),
      hit: text.slice(ctx.match_start, ctx.match_end),
      after: text.slice(ctx.match_end),
    }
  }
  return { before: text, hit: '', after: '' }
})

import { onAccessInvalidated } from '../../../services/access-context'
const failure = ref('')
function clearEvidence() {
  abortController?.abort()
  data.value = null
  failure.value = ''
  if (props.open) emit('close')
}
const unsubscribe = onAccessInvalidated(clearEvidence)
window.addEventListener('zhanggui:knowledge-changed', clearEvidence)
document.addEventListener('visibilitychange', clearEvidence)
async function loadPreview(spec: CatalogSpecification, page?: number) {
  abortController?.abort()
  const active = new AbortController()
  abortController = active
  failure.value = ''
  data.value = null
  loading.value = true
  imageFailed.value = false
  try {
    const result = await fetchEvidencePreview(props.skuId, spec, props.allSpecs, page, active.signal)
    if (active.signal.aborted) return
    data.value = result
    currentPage.value = result.document.current_page ?? spec.page_start ?? 1
    viewMode.value = result.original_available && result.render ? 'layout' : 'ocr'
    await nextTick()
    scrollHighlightIntoView()
  } catch (error) {
    if (!active.signal.aborted && active === abortController) {
      failure.value = error instanceof Error ? error.message : '资料暂不可用。'
      imageFailed.value = true
    }
  } finally {
    if (active === abortController) loading.value = false
  }
}

function scrollHighlightIntoView() {
  const firstBox = canvasWrap.value?.querySelector<HTMLElement>('.evidence-bbox')
  firstBox?.scrollIntoView({ block: 'center', inline: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
}

function changePage(delta: number) {
  if (!props.spec || !data.value) return
  const maxPage = data.value.document.page_count ?? Math.max(currentPage.value + 1, 1)
  const next = Math.min(Math.max(1, currentPage.value + delta), maxPage)
  if (next !== currentPage.value) void loadPreview(props.spec, next)
}

watch(
  () => [props.open, props.spec?.id, props.skuId, props.spec?.evidence_link_id] as const,
  ([isOpen, specId]) => {
    if (isOpen && props.spec && specId) {
      zoom.value = 100
      showHighlight.value = true
      void loadPreview(props.spec, props.spec.page_start ?? 1)
    } else if (!isOpen) {
      abortController?.abort()
      data.value = null
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('zhanggui:knowledge-changed', clearEvidence)
  document.removeEventListener('visibilitychange', clearEvidence)
  unsubscribe(); abortController?.abort()
})
</script>

<template>
  <Teleport to="body">
    <MotionModal :open="open" wide labelled-by="evidence-modal-title" @close="handleModalClose">
      <div class="evidence-modal-shell">
        <header class="evidence-modal-header">
          <div class="evidence-header-meta">
            <span :class="['evidence-pill', tierInfo.cls]">
              {{ tierInfo.label }}
            </span>
            <h2 id="evidence-modal-title">{{ data?.document.title ?? '来源核验' }}</h2>
            <code v-if="data?.document.sha256_short" class="evidence-sha">SHA {{ data.document.sha256_short }}</code>
            <code v-if="data?.document.revision_short" class="evidence-sha">Rev {{ data.document.revision_short }}</code>
          </div>
          <div class="evidence-toolbar">
            <div v-if="isVisualAvailable" class="evidence-seg">
              <button type="button" :class="{ active: viewMode === 'layout' }" @click="viewMode = 'layout'">原件版面</button>
              <button type="button" :class="{ active: viewMode === 'ocr' }" @click="viewMode = 'ocr'">文本核验</button>
            </div>
            <div v-if="isVisualAvailable && viewMode === 'layout'" class="evidence-zoom">
              <button type="button" aria-label="缩小" @click="zoom = Math.max(75, zoom - 25)">−</button>
              <button type="button" class="zoom-preset" :class="{ active: zoom === 100 }" @click="zoom = 100">{{ zoom }}%</button>
              <button type="button" aria-label="放大" @click="zoom = Math.min(225, zoom + 25)">+</button>
            </div>
            <button
              v-if="isVisualAvailable && viewMode === 'layout' && data?.render"
              type="button"
              class="evidence-expand-btn"
              @click="openLightbox(data.render.signed_url, `${data.document.title} · 第 ${currentPage} 页`, true)"
            >
              全屏高清放大 ↗
            </button>
            <label v-if="isVisualAvailable && activeHighlights.length" class="evidence-toggle">
              <input v-model="showHighlight" type="checkbox" />
              <span>框选高亮</span>
            </label>
            <button type="button" class="evidence-close" aria-label="关闭预览弹窗" @click="emit('close')">✕</button>
          </div>
        </header>

        <p v-if="failure" class="evidence-loading" role="alert">{{ failure }}</p>
        <div v-else class="evidence-modal-body">
          <section ref="canvasWrap" class="evidence-stage">
            <div v-if="loading" class="evidence-loading" role="status">
              <span class="ev-spinner" aria-hidden="true"></span>
              <span>正在读取受控原件页与溯源坐标…</span>
            </div>

            <template v-else-if="isVisualAvailable && viewMode === 'layout' && data?.render">
              <div class="evidence-page-bar">
                <div class="page-nav-group">
                  <button type="button" :disabled="currentPage <= 1" @click="changePage(-1)">← 上一页</button>
                  <span class="evidence-page-num" role="status" :aria-current="currentPage === spec?.page_start ? 'page' : undefined">
                    第 {{ currentPage }} 页<small v-if="data.document.page_count"> / {{ data.document.page_count }}</small>
                  </span>
                  <button
                    type="button"
                    :disabled="!!data.document.page_count && currentPage >= data.document.page_count"
                    @click="changePage(1)"
                  >
                    下一页 →
                  </button>
                </div>
                <span v-if="activeHighlights.length" class="evidence-status-chip is-hit">
                  已命中 {{ activeHighlights.length }} 处原文坐标框选
                </span>
                <span v-else-if="data.anchor_mode === 'page_text'" class="evidence-status-chip">
                  已定位至目标页（点击图片可全屏放大）
                </span>
              </div>

              <div class="evidence-paper-desk">
                <div class="evidence-canvas-frame" :style="{ width: `${zoom}%` }">
                  <img
                    :src="data.render.signed_url"
                    :alt="`${data.document.title} 第 ${currentPage} 页`"
                    class="evidence-page-image is-zoomable"
                    title="点击全屏高清放大查看"
                    @click="openLightbox(data.render.signed_url, `${data.document.title} · 第 ${currentPage} 页`, true)"
                    @error="imageFailed = true"
                  />
                  <template v-if="showHighlight">
                    <div
                      v-for="box in activeHighlights"
                      :key="box.anchor_id"
                      class="evidence-bbox"
                      :style="{
                        left: `${box.bbox[0] * 100}%`,
                        top: `${box.bbox[1] * 100}%`,
                        width: `${(box.bbox[2] - box.bbox[0]) * 100}%`,
                        height: `${(box.bbox[3] - box.bbox[1]) * 100}%`,
                      }"
                    >
                      <span class="evidence-bbox-tag">{{ box.label }}</span>
                    </div>
                  </template>
                </div>
              </div>
            </template>

            <div v-else class="evidence-excerpt-card">
              <div class="evidence-degrade-head">
                <span :class="['evidence-pill', tierInfo.cls]">{{ tierInfo.label }}</span>
                <h3>{{ data?.original_available ? '文档文本核验视图' : '结构化原文依据视图' }}</h3>
                <p>
                  <template v-if="data?.original_available">
                    当前处于纯文本核验模式，可随时切换回上方「原件版面」查看高清水印页图与坐标框选。
                  </template>
                  <template v-else-if="data?.evidence_tier === 'description_excerpt'">
                    该参数直接提炼自商品登记简介原文，下方已为你标出精确命中句段；如需进一步核验可发起 AI 问答。
                  </template>
                  <template v-else>
                    当前文档暂未开放原件页图直连（受公私文档隔离或归档状态限制），以下为系统已登记的可回溯原文摘录与指纹。
                  </template>
                </p>
              </div>

              <div class="evidence-excerpt-box">
                <div class="evidence-excerpt-meta">
                  <span>定位页码：<strong>{{ data?.document.page_start ? `第 ${data.document.page_start} 页` : '简介 / 目录摘要' }}</strong></span>
                  <span v-if="data?.document.sha256_short" class="mono">指纹 {{ data.document.sha256_short }}</span>
                </div>
                <mark class="evidence-text-mark">{{ data?.ocr_text_fallback || '暂无可展示的原文摘录。' }}</mark>
              </div>

              <div v-if="highlightedDescription" class="evidence-context-card">
                <span class="context-card-label">商品简介上下文定位</span>
                <p class="context-card-text">
                  {{ highlightedDescription.before }}<mark v-if="highlightedDescription.hit" class="context-hit">{{ highlightedDescription.hit }}</mark>{{ highlightedDescription.after }}
                </p>
              </div>

              <div class="evidence-degrade-actions">
                <a
                  v-if="data?.document.official_url"
                  class="evidence-btn-primary"
                  :href="(data?.document.official_url) ?? '#'"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  前往厂商官网核验 ↗
                </a>
                <button type="button" class="evidence-btn-secondary" @click="emit('consultManual')">
                  带入 AI 工作台深度核验 →
                </button>
              </div>
            </div>
          </section>

          <aside v-if="data" class="evidence-inspector">
            <div class="inspector-hero-card">
              <div class="inspector-hero-top">
                <span class="inspector-label">当前核验参数</span>
                <span :class="['inspector-tier-dot', tierInfo.cls]">{{ tierInfo.label }}</span>
              </div>
              <h3>{{ data?.attribute_label ?? spec?.label }}</h3>
              <p class="inspector-value">{{ data?.extracted_value || '—' }}</p>
              <div class="inspector-meta-row">
                <code v-if="data?.document.revision_short || spec?.revision_short" class="inspector-chip">
                  修订 {{ data?.document.revision_short || spec?.revision_short }}
                </code>
                <code v-if="skuId" class="inspector-chip">{{ skuId }}</code>
                <code v-if="data?.document.page_start" class="inspector-chip">P.{{ data.document.page_start }}</code>
              </div>
            </div>

            <div class="inspector-block">
              <span class="inspector-label">原文摘录依据</span>
              <blockquote class="inspector-quote">
                <mark class="evidence-text-mark is-compact">{{ data?.ocr_text_fallback || '暂无摘录' }}</mark>
              </blockquote>

              <div v-if="data?.figures?.length" class="inspector-figures">
                <figure
                  v-for="image in data.figures"
                  :key="image.signed_url"
                  class="inspector-fig-card"
                >
                  <button
                    type="button"
                    class="inspector-fig-trigger"
                    :aria-label="`放大查看：${image.caption}`"
                    @click="openLightbox(image.signed_url, `第 ${image.page} 页 · ${image.caption}`, false)"
                  >
                    <img loading="lazy" :src="image.signed_url" :alt="image.caption" />
                    <span class="inspector-fig-zoom-hint">点击高清放大</span>
                  </button>
                  <figcaption>
                    <span class="fig-page-badge">P.{{ image.page }}</span>
                    <span>{{ image.caption }}</span>
                  </figcaption>
                </figure>
              </div>

              <div v-if="data?.table_preview?.length" class="inspector-table-wrap">
                <table class="inspector-table" aria-label="原文表格摘要">
                  <tbody>
                    <tr v-for="(row, index) in data.table_preview" :key="index">
                      <td v-for="(cell, column) in row" :key="column">{{ cell }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="inspector-actions-row">
                <button type="button" class="inspector-ai-btn" @click="emit('consultManual')">
                  AI 手册问答核验 →
                </button>
                <a
                  v-if="data?.document.official_url"
                  class="inspector-ext-link"
                  :href="(data?.document.official_url) ?? '#'"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  官方出处 ↗
                </a>
              </div>
            </div>

            <div v-if="data?.sibling_specs_in_doc.length" class="inspector-block">
              <span class="inspector-label">同手册关联参数（{{ data.sibling_specs_in_doc.length }} 项 · 点击切换）</span>
              <ul class="inspector-siblings">
                <li v-for="sib in data.sibling_specs_in_doc" :key="sib.attribute_id">
                  <button
                    type="button"
                    :class="{ 'is-active': sib.attribute_id === (data.attribute_id || spec?.id) }"
                    @click="emit('selectSpec', sib.attribute_id)"
                  >
                    <span>{{ sib.label }}</span>
                    <small>{{ sib.page ? `P.${sib.page}` : '摘录' }}</small>
                  </button>
                </li>
              </ul>
            </div>
          </aside>
        </div>

        <!-- Built-in HD Lightbox rendered inside native <dialog> Top Layer -->
        <div
          v-if="lightbox.open"
          ref="lightboxRoot"
          class="evidence-lightbox"
          role="dialog"
          aria-modal="true"
          aria-labelledby="evidence-lightbox-title"
          tabindex="-1"
          @click.self="closeLightbox"
          @keydown="handleLightboxKeydown"
        >
          <div class="lightbox-bar">
            <strong id="evidence-lightbox-title" class="lightbox-title">{{ lightbox.caption }}</strong>
            <div class="lightbox-controls">
              <button type="button" :class="{ active: lightbox.zoom === 100 }" @click="lightbox.zoom = 100">100%</button>
              <button type="button" :class="{ active: lightbox.zoom === 150 }" @click="lightbox.zoom = 150">150%</button>
              <button type="button" :class="{ active: lightbox.zoom === 200 }" @click="lightbox.zoom = 200">200%</button>
              <button type="button" @click="lightbox.zoom = Math.max(75, lightbox.zoom - 25)">−</button>
              <span class="lightbox-zoom-val">{{ lightbox.zoom }}%</span>
              <button type="button" @click="lightbox.zoom = Math.min(300, lightbox.zoom + 25)">+</button>
              <button ref="lightboxCloseButton" type="button" class="lightbox-close" aria-label="退出放大" @click="closeLightbox">✕ 关闭</button>
            </div>
          </div>
          <div class="lightbox-stage" @click.self="closeLightbox">
            <div class="lightbox-frame" :style="{ width: `${lightbox.zoom}%` }">
              <img :src="lightbox.src" :alt="lightbox.caption" />
              <template v-if="lightbox.isMainPage && showHighlight">
                <div
                  v-for="box in activeHighlights"
                  :key="`lb-${box.anchor_id}`"
                  class="evidence-bbox"
                  :style="{
                    left: `${box.bbox[0] * 100}%`,
                    top: `${box.bbox[1] * 100}%`,
                    width: `${(box.bbox[2] - box.bbox[0]) * 100}%`,
                    height: `${(box.bbox[3] - box.bbox[1]) * 100}%`,
                  }"
                >
                  <span class="evidence-bbox-tag">{{ box.label }}</span>
                </div>
              </template>
            </div>
          </div>
        </div>
      </div>
    </MotionModal>
  </Teleport>
</template>

<style scoped>
.evidence-modal-shell {
  width: 100%;
  height: min(92dvh, 880px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 16px;
}

.evidence-modal-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 18px;
  border-bottom: 1px solid var(--color-border);
  background: color-mix(in srgb, var(--color-surface) 82%, var(--color-surface-subtle));
  backdrop-filter: blur(12px);
}
.evidence-header-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-width: 0; }
.evidence-header-meta h2 { margin: 0; font-size: 15px; font-weight: 700; color: var(--color-text); }

.evidence-pill {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  white-space: nowrap;
}
.evidence-pill.is-original { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.evidence-pill.is-excerpt { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.evidence-pill.is-catalog { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }

.evidence-sha {
  font-size: 11.5px;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  padding: 2px 7px;
  border-radius: 6px;
  font-family: var(--font-mono);
}

.evidence-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.evidence-seg, .evidence-zoom {
  display: inline-flex;
  align-items: center;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  overflow: hidden;
}
.evidence-seg button, .evidence-zoom button {
  border: 0;
  background: transparent;
  padding: 5px 10px;
  font-size: 12px;
  color: var(--color-secondary);
  cursor: pointer;
}
.evidence-seg button:hover:not(.active), .evidence-zoom button:hover { background: var(--color-surface-subtle); color: var(--color-text); }
.evidence-seg button.active { background: var(--color-primary-hover); color: var(--color-on-primary); font-weight: 600; }
.evidence-zoom .zoom-preset { font-variant-numeric: tabular-nums; font-weight: 600; color: var(--color-text); min-width: 48px; }
.evidence-expand-btn {
  padding: 5px 11px;
  border: 1px solid var(--color-primary-border);
  border-radius: 8px;
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.evidence-toggle { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--color-secondary); cursor: pointer; }
.evidence-close {
  width: 30px;
  height: 30px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  cursor: pointer;
  color: var(--color-secondary);
}
.evidence-close:hover { background: var(--color-surface-subtle); color: var(--color-text); }

.evidence-modal-body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 368px; }

.evidence-stage {
  overflow: auto;
  padding: 18px 20px;
  background:
    radial-gradient(circle at 50% 0%, color-mix(in srgb, var(--color-primary) 5%, transparent), transparent 55%),
    var(--color-surface-subtle);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
}
.evidence-loading {
  margin: auto;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 12px 18px;
  border-radius: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  font-size: 13px;
  color: var(--color-secondary);
  box-shadow: 0 8px 24px -14px color-mix(in srgb, var(--color-shadow) 16%, transparent);
}
.ev-spinner {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 2px solid var(--color-border-strong);
  border-top-color: var(--color-primary);
  animation: ev-spin 0.8s linear infinite;
}

.evidence-page-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--color-surface) 90%, transparent);
  border: 1px solid var(--color-border);
  backdrop-filter: blur(8px);
}
.page-nav-group { display: inline-flex; align-items: center; gap: 8px; }
.page-nav-group button {
  padding: 4px 10px;
  border: 1px solid var(--color-border-strong);
  border-radius: 7px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.page-nav-group button:disabled { opacity: 0.42; cursor: not-allowed; }
.evidence-page-num { font-size: 13px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--color-text); }
.evidence-page-num small { font-weight: 500; color: var(--color-secondary); }
.evidence-status-chip {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.evidence-status-chip.is-hit {
  background: var(--color-warning-bg);
  color: var(--color-warning);
  border-color: var(--color-warning-border);
  font-weight: 600;
}

.evidence-paper-desk {
  width: 100%;
  display: flex;
  justify-content: safe center;
  padding-bottom: 16px;
}
.evidence-canvas-frame {
  flex: none;
  position: relative;
  background: var(--color-surface);
  border: 1px solid color-mix(in srgb, var(--color-border-strong) 80%, transparent);
  border-radius: 10px;
  box-shadow:
    0 18px 40px -20px color-mix(in srgb, var(--color-shadow) 28%, transparent),
    0 4px 12px -4px color-mix(in srgb, var(--color-shadow) 8%, transparent);
  transition: width 0.16s ease;
}
.evidence-page-image { display: block; width: 100%; height: auto; border-radius: 10px; }
.evidence-page-image.is-zoomable { cursor: zoom-in; }

.evidence-bbox {
  position: absolute;
  border: 2px solid var(--color-warning);
  background: color-mix(in srgb, var(--color-warning) 18%, transparent);
  border-radius: 5px;
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-warning) 16%, transparent);
  pointer-events: none;
  animation: evidence-pulse 2s ease-out 2;
}
.evidence-bbox-tag {
  position: absolute;
  top: -25px;
  left: -2px;
  white-space: nowrap;
  padding: 2px 8px;
  border-radius: 5px;
  background: var(--color-warning);
  color: var(--color-warning-bg);
  font-size: 11px;
  font-weight: 700;
  box-shadow: 0 4px 10px -4px color-mix(in srgb, var(--color-warning) 55%, transparent);
}

.evidence-excerpt-card {
  width: min(680px, 100%);
  margin: auto;
  padding: 22px 24px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  box-shadow: 0 12px 28px -16px color-mix(in srgb, var(--color-shadow) 14%, transparent);
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.evidence-degrade-head { display: grid; gap: 6px; justify-items: start; }
.evidence-degrade-head h3 { margin: 2px 0 0; font-size: 16px; font-weight: 700; color: var(--color-text); }
.evidence-degrade-head p { margin: 0; font-size: 13px; color: var(--color-secondary); line-height: 1.6; }

.evidence-excerpt-box {
  padding: 14px 16px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 8px;
}
.evidence-excerpt-meta { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; font-size: 12px; color: var(--color-secondary); }
.evidence-text-mark {
  display: block;
  padding: 9px 12px;
  border-radius: 8px;
  background: var(--color-warning-bg);
  border-left: 3px solid var(--color-warning);
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.65;
}
.evidence-text-mark.is-compact { font-size: 13px; padding: 7px 10px; }

.evidence-context-card {
  padding: 13px 15px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  gap: 6px;
}
.context-card-label { font-size: 11.5px; font-weight: 700; color: var(--color-secondary); }
.context-card-text { margin: 0; font-size: 13px; line-height: 1.7; color: var(--color-secondary); }
.context-hit { padding: 1px 4px; border-radius: 4px; background: var(--color-warning-bg); color: var(--color-warning); font-weight: 600; }

.evidence-degrade-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.evidence-btn-primary {
  padding: 8px 15px;
  border-radius: 9px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
}
.evidence-btn-secondary {
  padding: 8px 15px;
  border-radius: 9px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.evidence-inspector {
  overflow: auto;
  padding: 16px;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.inspector-hero-card {
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--color-primary-border);
  background: linear-gradient(180deg, color-mix(in srgb, var(--color-selected) 68%, var(--color-surface)) 0%, var(--color-surface) 100%);
  display: grid;
  gap: 6px;
}
.inspector-hero-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.inspector-label { display: block; font-size: 11px; font-weight: 700; color: var(--color-secondary); letter-spacing: 0.04em; }
.inspector-tier-dot { font-size: 11px; font-weight: 700; }
.inspector-tier-dot.is-original { color: var(--color-success); }
.inspector-tier-dot.is-excerpt { color: var(--color-primary); }
.inspector-tier-dot.is-catalog { color: var(--color-warning); }
.inspector-hero-card h3 { margin: 0; font-size: 14.5px; font-weight: 700; color: var(--color-text); }
.inspector-value { margin: 0; font-size: 18px; font-weight: 800; color: var(--color-primary-hover); font-variant-numeric: tabular-nums; }
.inspector-meta-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 4px; }
.inspector-chip {
  font-size: 11px;
  color: var(--color-secondary);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  padding: 2px 7px;
  font-family: var(--font-mono);
}

.inspector-block { display: grid; gap: 10px; }
.inspector-quote { margin: 0; }
.inspector-figures { display: grid; gap: 10px; }
.inspector-fig-card { margin: 0; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); overflow: hidden; }
.inspector-fig-trigger { position: relative; display: block; width: 100%; padding: 6px; border: 0; background: var(--color-surface); cursor: zoom-in; }
.inspector-fig-trigger img { display: block; width: 100%; height: auto; border-radius: 6px; border: 1px solid var(--color-border); }
.inspector-fig-zoom-hint { position: absolute; right: 10px; bottom: 10px; padding: 3px 8px; border-radius: 999px; background: var(--color-media-overlay); color: var(--color-media-ink); font-size: 11px; font-weight: 600; }
.inspector-fig-card figcaption { display: flex; align-items: center; gap: 6px; padding: 7px 10px; font-size: 12px; color: var(--color-secondary); }
.fig-page-badge { font-size: 10.5px; font-weight: 700; color: var(--color-warning); background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); border-radius: 4px; padding: 1px 5px; flex-shrink: 0; }

.inspector-table-wrap { overflow: auto; border: 1px solid var(--color-border); border-radius: 8px; }
.inspector-table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.inspector-table td { padding: 6px 8px; border-bottom: 1px solid var(--color-border); }
.inspector-table tr:first-child td { background: var(--color-surface-subtle); font-weight: 600; }

.inspector-actions-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.inspector-ai-btn {
  padding: 7px 12px;
  border-radius: 8px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.inspector-ext-link { font-size: 12.5px; font-weight: 600; color: var(--color-primary); text-decoration: none; }

.inspector-siblings { list-style: none; padding: 0; margin: 0; display: grid; gap: 6px; }
.inspector-siblings button {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 7px 10px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  font-size: 12.5px;
  color: var(--color-text);
  cursor: pointer;
}
.inspector-siblings button:hover,
.inspector-siblings button.is-active {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-weight: 600;
}
.inspector-siblings small { font-variant-numeric: tabular-nums; color: var(--color-secondary); }

.evidence-lightbox { position: fixed; inset: 0; z-index: 9999; display: flex; flex-direction: column; background: var(--color-canvas); }
.lightbox-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 18px; background: var(--color-surface); border-bottom: 1px solid var(--color-border); color: var(--color-text); overflow-wrap: anywhere; max-height: 50dvh; overflow-y: auto; }
.lightbox-title { font-size: 13.5px; font-weight: 600; }
.lightbox-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.lightbox-controls button { padding: 5px 10px; border: 1px solid var(--color-border-strong); border-radius: 6px; background: var(--color-surface-subtle); color: var(--color-text); font-size: 12px; cursor: pointer; }
.lightbox-controls button.active { background: var(--color-primary); color: var(--color-on-primary); border-color: var(--color-primary); }
.lightbox-zoom-val { font-size: 12px; font-variant-numeric: tabular-nums; min-width: 42px; text-align: center; }
.lightbox-controls .lightbox-close { background: var(--color-danger-bg); color: var(--color-danger); border-color: var(--color-danger-border); }
.lightbox-stage { flex: 1; overflow: auto; padding: 24px; display: flex; justify-content: safe center; align-items: flex-start; }
.lightbox-frame { position: relative; max-width: none; background: var(--color-surface); border-radius: 8px; box-shadow: 0 18px 48px color-mix(in srgb, var(--color-shadow) 45%, transparent); flex-shrink: 0; }
.lightbox-frame img { display: block; width: 100%; height: auto; border-radius: 8px; }
.mono { font-family: var(--font-mono); }

@keyframes ev-spin { to { transform: rotate(360deg); } }
@keyframes evidence-pulse {
  0%, 100% { box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-warning) 16%, transparent); }
  50% { box-shadow: 0 0 0 9px color-mix(in srgb, var(--color-warning) 28%, transparent); }
}
@media (prefers-reduced-motion: reduce) {
  .ev-spinner, .evidence-bbox { animation: none; }
}
@media (max-width: 860px) {
  .evidence-modal-body { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto; }
  .evidence-inspector { border-left: 0; border-top: 1px solid var(--color-border); max-height: min(260px, 36dvh); }
  .lightbox-controls button, .evidence-close { min-width: 44px; min-height: 44px; }
  .lightbox-stage { padding: 12px; }
}
</style>
