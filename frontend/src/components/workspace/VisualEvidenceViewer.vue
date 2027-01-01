<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation } from '../../types'
import { isArchivedDocumentId, knowledgeClient, KnowledgeClientError, type CitationVisualPreview } from '../../services/knowledge'
import { pageMarks } from '../../services/evidence'
import EvidenceControls from './EvidenceControls.vue'
import EvidenceCanvas from './EvidenceCanvas.vue'
import Icon from '../Icon.vue'
import AnimatedGraphic from '../ui/AnimatedGraphic.vue'

const props = defineProps<{ citation: Citation; query?: string }>()

const currentPage = ref(props.citation.pageStart || 1)
const preview = ref<CitationVisualPreview | null>(null)
const loading = ref(false)
const imgFailed = ref(false)
const showBoxes = ref(true)
const denied = ref(false)
const hit = ref(0)
const canvas = ref<InstanceType<typeof EvidenceCanvas>>()
let renewed = false
let touched = false

const evidenceRoot = ref<HTMLElement>()
const enlargeButton = ref<HTMLButtonElement>()
let openedFrom: HTMLElement | null = null
const dialogRef = ref<HTMLDialogElement | null>(null)
const zoom = ref(1)
const panX = ref(0)
const panY = ref(0)
const dragging = ref(false)
let dragStartX = 0
let dragStartY = 0
let dragOriginX = 0
let dragOriginY = 0
let activeAbort: AbortController | undefined

import { onAccessInvalidated } from '../../services/access-context'

function clearPreview(keepDialog = false) {
  activeAbort?.abort()
  activeAbort = undefined
  preview.value = null
  loading.value = false
  if (!keepDialog) dialogRef.value?.close()
  zoom.value = 1
  panX.value = panY.value = 0
}
function invalidate() {
  denied.value = true
  clearPreview()
}
const unsubscribe = onAccessInvalidated(invalidate)
function rejectAccess() {
  invalidate()
  window.dispatchEvent(new Event('zhanggui:knowledge-changed'))
}

async function fetchPreview(page: number, autoLocate = true, renewing = false) {
  if (denied.value) return
  if (!renewing) {
    hit.value = 0
    touched = false
    renewed = false
  }
  clearPreview(renewing || !autoLocate)
  const docId = props.citation.documentId
  imgFailed.value = false
  if (!isArchivedDocumentId(docId) || !props.citation.originRunId || !props.citation.revisionId
    || !isArchivedDocumentId(props.citation.revisionId) || !props.citation.pageStart
    || !Number.isSafeInteger(props.citation.pageStart) || props.citation.pageStart < 1
    || (props.citation.pageEnd != null && (!Number.isSafeInteger(props.citation.pageEnd) || props.citation.pageEnd < props.citation.pageStart))
    || !props.citation.id || props.citation.id.length > 128 || props.citation.originRunId.length > 128) {
    preview.value = {
      document_id: docId,
      revision_id: props.citation.revisionId ?? null,
      page,
      page_count: null,
      preview_mode: 'excerpt_only',
      signed_page_url: null,
      expires_at: null,
      page_dimensions: null,
      highlights: [],
      fallback_reason: 'UNARCHIVED_REFERENCE',
    }
    return
  }

  const controller = new AbortController()
  activeAbort = controller
  loading.value = true
  try {
    const res = await knowledgeClient.getCitationPreview(
      docId,
      {
        revision_id: props.citation.revisionId ?? null,
        run_id: props.citation.originRunId ?? null,
        page,
        page_end: props.citation.pageEnd ?? null,
        auto_locate: autoLocate,
        query: props.query || null,
        document_title: props.citation.title || null,
        excerpt: props.citation.text || null,
        citation_id: props.citation.id || null,
      },
      controller.signal,
    )
    if (controller.signal.aborted || activeAbort !== controller) return
    if (res.fallback_reason === 'PRIVATE_DOCUMENT_RESTRICTED') {
      rejectAccess()
      return
    }
    preview.value = res
    currentPage.value = res.page
    if (hit.value >= highlights.value.length) hit.value = 0
  } catch (err) {
    if (controller.signal.aborted || activeAbort !== controller) return
    if (err instanceof KnowledgeClientError && err.code === 'PREVIEW_MISMATCH') {
      invalidate()
      return
    }
    if (err instanceof KnowledgeClientError && [401, 403, 404, 409].includes(err.status ?? 0)) {
      rejectAccess()
      return
    }
    preview.value = {
      document_id: docId,
      revision_id: props.citation.revisionId ?? null,
      page,
      page_count: null,
      preview_mode: 'excerpt_only',
      signed_page_url: null,
      expires_at: null,
      page_dimensions: null,
      highlights: [],
      fallback_reason: 'REQUEST_FAILED',
    }
  } finally {
    if (controller === activeAbort) {
      loading.value = false
      if (!preview.value?.signed_page_url || preview.value.preview_mode === 'excerpt_only') closeLightbox()
    }
  }
}

watch(
  () => [props.citation.originRunId, props.citation.documentId, props.citation.revisionId, props.citation.pageStart, props.citation.pageEnd, props.citation.id, props.citation.text, props.query] as const,
  () => {
    denied.value = false
    currentPage.value = props.citation.pageStart || 1
    void fetchPreview(currentPage.value, true)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  unsubscribe()
  clearPreview()
})

const hasImage = computed(() =>
  Boolean(preview.value && preview.value.preview_mode !== 'excerpt_only' && preview.value.signed_page_url && !imgFailed.value),
)
const isFigure = computed(() => preview.value?.page_source === 'minio_figure')
const highlights = computed(() => {
  const result = preview.value
  if (!hasImage.value || result?.page_source !== 'pdf_render' || result.preview_mode !== 'bbox') return []
  const start = props.citation.pageStart
  if (!start || currentPage.value < start || currentPage.value > (props.citation.pageEnd ?? start)) return []
  const dims = result.page_dimensions
  if (!dims || !Number.isFinite(dims.width) || !Number.isFinite(dims.height) || !(dims.width > 0 && dims.height > 0)) return []
  return pageMarks(result.highlights, currentPage.value)
})
const precise = computed(() => {
  const text = props.citation.text.trim()
  return preview.value?.match_strategy === 'full_excerpt' && currentPage.value === props.citation.pageStart
    && (props.citation.pageEnd ?? currentPage.value) === currentPage.value && !!text
    && !!highlights.value.length && highlights.value.every(mark => mark.text === text)
})
const modeLabel = computed(() => {
  if (denied.value) return '无法访问'
  if (loading.value) return '正在读取'
  if (!hasImage.value) return '仅有摘录'
  if (isFigure.value) return `第 ${currentPage.value} 页图示`
  if (!highlights.value.length) return `仅定位到第 ${currentPage.value} 页`
  return precise.value ? '原文定位' : '相关位置，需核对上下文'
})
const modeTone = computed(() => !hasImage.value ? 'neutral' : precise.value ? 'success' : 'info')

function imageError(event: Event) {
  const result = preview.value
  if (!result || (event.target as HTMLImageElement).getAttribute('src') !== result.signed_page_url) return
  if (!renewed && result.expires_at && Date.parse(result.expires_at) <= Date.now()) {
    renewed = true
    void fetchPreview(currentPage.value, currentPage.value === props.citation.pageStart, true)
    return
  }
  imgFailed.value = true
  closeLightbox()
}
function focusHit(index: number) {
  const mark = highlights.value[index]
  if (!mark) return
  hit.value = index
  const image = canvas.value?.image
  if (!dialogRef.value?.open || !image?.naturalWidth) return
  const [x1, y1, x2, y2] = mark.bbox
  setZoom(Math.max(zoom.value, 1.5))
  panX.value = (1 - x1 - x2) * image.clientWidth * zoom.value / 2
  panY.value = (1 - y1 - y2) * image.clientHeight * zoom.value / 2
}
function fitWidth() {
  const width = canvas.value?.image?.clientWidth
  if (width && dialogRef.value) {
    resetView()
    setZoom(dialogRef.value.clientWidth / width)
  }
}

function goPage(next: number) {
  if (loading.value || !preview.value?.page_count) return
  const max = Math.max(1, preview.value?.page_count ?? next)
  const clamped = Math.max(1, Math.min(max, next))
  if (clamped === currentPage.value) return
  currentPage.value = clamped
  resetView()
  void fetchPreview(clamped, false)
}

function resetView() {
  touched = true
  zoom.value = 1
  panX.value = 0
  panY.value = 0
}

function setZoom(next: number) {
  touched = true
  zoom.value = Math.max(0.5, Math.min(3, Math.round(next * 100) / 100))
  if (zoom.value <= 1) {
    panX.value = 0
    panY.value = 0
  }
}

function openLightbox() {
  if (!hasImage.value || !dialogRef.value) return
  resetView()
  if (!dialogRef.value.open) {
    openedFrom = document.activeElement instanceof HTMLElement ? document.activeElement : null
    touched = false
    dialogRef.value.showModal()
    focusHit(hit.value)
  }
}

function restoreViewerFocus() {
  if (document.activeElement === document.body || dialogRef.value?.contains(document.activeElement)) {
    const target = openedFrom?.isConnected ? openedFrom : enlargeButton.value ?? evidenceRoot.value
    target?.focus({ preventScroll: true })
  }
  openedFrom = null
}

function closeLightbox() {
  if (dialogRef.value?.open) dialogRef.value.close()
}

function onWheel(event: WheelEvent) {
  event.preventDefault()
  const step = event.deltaY < 0 ? 0.15 : -0.15
  setZoom(zoom.value + step)
}

function onPointerDown(event: PointerEvent) {
  if (event.button !== 0 || zoom.value <= 1) return
  touched = true
  dragging.value = true
  dragStartX = event.clientX
  dragStartY = event.clientY
  dragOriginX = panX.value
  dragOriginY = panY.value
  ;(event.currentTarget as HTMLElement | null)?.setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent) {
  if (!dragging.value) return
  panX.value = dragOriginX + (event.clientX - dragStartX)
  panY.value = dragOriginY + (event.clientY - dragStartY)
}

function onPointerUp(event: PointerEvent) {
  if (!dragging.value) return
  dragging.value = false
  try {
    ;(event.currentTarget as HTMLElement | null)?.releasePointerCapture(event.pointerId)
  } catch {
    // ignore
  }
}

function onDoubleClick() {
  if (zoom.value > 1.05) resetView()
  else setZoom(1.85)
}

function onDialogKeydown(event: KeyboardEvent) {
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    goPage(currentPage.value - 1)
  } else if (event.key === 'ArrowRight') {
    event.preventDefault()
    goPage(currentPage.value + 1)
  } else if (event.key === '+' || event.key === '=') {
    event.preventDefault()
    setZoom(zoom.value + 0.2)
  } else if (event.key === '-') {
    event.preventDefault()
    setZoom(zoom.value - 0.2)
  }
}
</script>

<template>
  <div ref="evidenceRoot" class="visual-evidence" tabindex="-1">
    <div class="visual-bar">
      <span :class="['badge', modeTone]">{{ modeLabel }}</span>
      <div class="visual-bar-controls">
        <template v-if="preview?.page_count && preview.page_count > 1">
          <button type="button" class="ve-mini-btn" :disabled="loading || currentPage <= 1" aria-label="上一页" @click="goPage(currentPage - 1)">‹</button>
          <span class="ve-page-text mono">P{{ currentPage }}/{{ preview.page_count }}</span>
          <button type="button" class="ve-mini-btn" :disabled="loading || currentPage >= preview.page_count" aria-label="下一页" @click="goPage(currentPage + 1)">›</button>
        </template>
        <button
          v-if="highlights.length"
          type="button"
          :class="['ve-mini-btn', { 'is-active': showBoxes }]"
          :aria-pressed="showBoxes"
          title="切换高亮框选"
          @click="showBoxes = !showBoxes"
        >
          框选
        </button>
        <button
          v-if="hasImage"
          type="button"
          ref="enlargeButton"
          class="ve-mini-btn is-primary"
          title="全屏放大与滚轮缩放"
          @click="openLightbox"
        >
          放大 ↗
        </button>
      </div>
    </div>

    <button v-if="currentPage !== citation.pageStart && citation.pageStart && !denied" type="button" class="ve-mini-btn"
      :disabled="loading" @click="currentPage = citation.pageStart; fetchPreview(currentPage, false)">返回引用起始页</button>
    <div v-if="loading" class="visual-skeleton" role="status">
      <AnimatedGraphic name="doc-scan" :size="48" />
      <span>正在渲染原件第 {{ currentPage }} 页…</span>
    </div>

    <button
      v-else-if="hasImage && preview?.signed_page_url"
      type="button"
      class="visual-thumb-btn"
      aria-label="点击全屏放大原件截图并缩放"
      @click="openLightbox"
    >
      <EvidenceCanvas :src="preview.signed_page_url" :alt="citation.title + ' · ' + modeLabel" :page="currentPage"
        :marks="highlights" :active="hit" :related="!precise" :hidden-marks="!showBoxes" @failed="imageError" />
      <span class="visual-zoom-hint">点击放大查看 · 支持滚轮缩放与拖拽</span>
    </button>

    <div v-else-if="!denied" class="visual-fallback">
      <button v-if="imgFailed || preview?.fallback_reason === 'REQUEST_FAILED'" type="button" class="ve-mini-btn"
        @click="fetchPreview(currentPage, currentPage === citation.pageStart)">重新读取</button>
      <AnimatedGraphic name="doc-empty" :size="44" />
      <span>
        {{
          preview?.fallback_reason === 'PDF_NOT_AVAILABLE'
            ? '当前资料非 PDF 或原件未落盘，以下展示受控原文摘录。'
            : '当前无法核对或读取原件页图。'
        }}
      </span>
    </div>

    <EvidenceControls v-if="highlights.length" :marks="highlights" :hit="hit" @select="focusHit" />

    <dialog ref="dialogRef" class="ve-lightbox" :aria-label="citation.title + ' · 原件页图'" @close="restoreViewerFocus" @keydown="onDialogKeydown" @click.self="closeLightbox">
      <div class="ve-lightbox-shell">
        <header class="ve-lightbox-head">
          <div class="ve-lightbox-title">
            <strong>{{ citation.title }}</strong>
            <span class="badge" :class="modeTone">{{ modeLabel }}</span>
          </div>
          <div class="ve-lightbox-tools">
            <button v-if="citation.pageStart && currentPage !== citation.pageStart" type="button" class="ve-mini-btn"
              :disabled="loading" @click="goPage(citation.pageStart)">返回引用页</button>
            <span v-if="loading" role="status">正在读取第 {{ currentPage }} 页…</span>
            <template v-if="preview?.page_count">
              <button type="button" class="ve-mini-btn" :disabled="currentPage <= 1" @click="goPage(currentPage - 1)">上一页</button>
              <span class="ve-page-text mono">第 {{ currentPage }} / {{ preview.page_count }} 页</span>
              <button type="button" class="ve-mini-btn" :disabled="currentPage >= preview.page_count" @click="goPage(currentPage + 1)">下一页</button>
            </template>
            <EvidenceControls :zoom="Math.round(zoom * 100)" :min="50" @zoom="setZoom($event / 100)" />
            <button type="button" class="ve-mini-btn" @click="resetView">复位</button>
            <button type="button" class="ve-mini-btn" @click="fitWidth">适宽</button>
            <button v-if="highlights.length" type="button" :aria-pressed="showBoxes" :class="['ve-mini-btn', { 'is-active': showBoxes }]" @click="showBoxes = !showBoxes">
              {{ showBoxes ? '隐藏框选' : '显示框选' }}
            </button>
            <button type="button" class="ve-close-btn" aria-label="关闭大图预览" @click="closeLightbox">
              <Icon name="x" :size="16" />
            </button>
          </div>
        </header>

        <div
          :class="['ve-lightbox-canvas', { 'is-zoomed': zoom > 1, 'is-dragging': dragging }]"
          @wheel="onWheel"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
          @dblclick="onDoubleClick"
        >
          <div
            v-if="hasImage && preview?.signed_page_url"
            class="ve-transform-layer"
            :style="{ transform: `translate(${panX}px, ${panY}px) scale(${zoom})` }"
          >
            <EvidenceCanvas ref="canvas" fit :src="preview.signed_page_url" :alt="citation.title + ' · ' + modeLabel"
              :page="currentPage" :marks="highlights" :active="hit" :hidden-marks="!showBoxes"
              :related="!precise" @loaded="!touched && focusHit(hit)" @failed="imageError" />
          </div>
        </div>
        <EvidenceControls v-if="highlights.length" :marks="highlights" :hit="hit" @select="focusHit" />
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.visual-evidence {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  display: grid;
  gap: 7px;
}
.visual-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
}
.visual-bar-controls {
  flex-wrap: wrap;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.ve-mini-btn {
  min-height: 34px;
  padding: 0 7px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.ve-mini-btn:hover:not(:disabled) {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  background: var(--color-selected);
}
.ve-mini-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.ve-mini-btn.is-active {
  background: var(--color-warning-bg);
  border-color: var(--color-warning-border);
  color: var(--color-warning);
}
.ve-mini-btn.is-primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.ve-mini-btn.is-primary:hover {
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
}
.ve-page-text {
  font-size: 13px;
  color: var(--color-secondary);
  padding: 0 2px;
}

.visual-skeleton {
  height: 180px;
  border-radius: 9px;
  border: 1px dashed var(--color-border-strong);
  background: var(--color-surface-subtle);
  display: grid;
  place-items: center;
  font-size: 13px;
  color: var(--color-muted);
}

.visual-thumb-btn {
  position: relative;
  display: block;
  width: 100%;
  padding: 0;
  border-radius: 9px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  overflow: hidden;
  cursor: zoom-in;
  box-shadow: 0 2px 8px color-mix(in srgb, var(--color-shadow) 8%, transparent);
}
.visual-thumb-btn:hover {
  border-color: var(--color-primary);
}
.visual-zoom-hint {
  position: absolute;
  left: 50%;
  bottom: 8px;
  transform: translateX(-50%);
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--color-media-overlay);
  color: var(--color-media-ink);
  font-size: 13px;
  white-space: nowrap;
  opacity: 0;
  transition: opacity 150ms ease;
  pointer-events: none;
}
.visual-thumb-btn:hover .visual-zoom-hint {
  opacity: 1;
}

.visual-fallback {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 9px 11px;
  border-radius: 8px;
  background: var(--color-surface-subtle);
  border: 1px dashed var(--color-border-strong);
  font-size: 13px;
  color: var(--color-muted);
  line-height: 1.45;
}

/* Lightbox Dialog */
.ve-lightbox {
  padding: 0;
  border: 0;
  background: transparent;
  width: min(94vw, 1280px);
  max-width: 94vw;
  height: min(92dvh, 920px);
  max-height: 92dvh;
  overflow: visible;
}
.ve-lightbox::backdrop {
  background: var(--color-scrim);
}
.ve-lightbox-shell {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  border-radius: 14px;
  overflow: hidden;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  box-shadow: 0 24px 64px color-mix(in srgb, var(--color-shadow) 42%, transparent);
}
.ve-lightbox-head {
  max-height: 50dvh;
  overflow-y: auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface);
  flex-wrap: wrap;
}
.ve-lightbox-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  color: var(--color-text);
  min-width: 0;
}
.ve-lightbox-title strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 38vw;
}
.ve-lightbox-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.ve-close-btn {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  cursor: pointer;
}
.ve-close-btn:hover {
  background: var(--color-danger-bg);
  color: var(--color-danger);
  border-color: var(--color-danger-border);
}
.ve-lightbox-canvas {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--color-canvas);
  display: grid;
  place-items: center;
  touch-action: none;
}
.ve-lightbox-canvas.is-zoomed { cursor: grab; }
.ve-lightbox-canvas.is-dragging { cursor: grabbing; }
.ve-transform-layer {
  transform-origin: center center;
  transition: transform 80ms ease-out;
}
.ve-lightbox-canvas.is-dragging .ve-transform-layer {
  transition: none;
}
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }

@media (pointer: coarse), (max-width: 768px) {
  .ve-mini-btn, .ve-close-btn { min-width: 44px; min-height: 44px; }
  .ve-lightbox-head { gap: 6px; padding: 8px; max-height: 48dvh; overflow-y: auto; }
  .ve-lightbox-title { max-width: calc(100% - 54px); }
  .ve-lightbox-title strong { max-width: 58vw; }
  .ve-lightbox-tools { padding-right: 48px; }
  .ve-close-btn { position: absolute; top: 8px; right: 8px; z-index: 1; }
}
@media (prefers-reduced-motion: reduce) {
  .ve-transform-layer { transition: none; }
}
</style>
