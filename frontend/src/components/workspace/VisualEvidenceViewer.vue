<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation } from '../../types'
import { isArchivedDocumentId, knowledgeClient, type CitationVisualPreview } from '../../services/knowledge'
import Icon from '../Icon.vue'
import AnimatedGraphic from '../ui/AnimatedGraphic.vue'

const props = defineProps<{ citation: Citation; query?: string }>()

const currentPage = ref(props.citation.pageStart || 1)
const preview = ref<CitationVisualPreview | null>(null)
const loading = ref(false)
const imgFailed = ref(false)
const showBoxes = ref(true)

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

// Module-level short LRU cache to keep switching citations instantaneous
const previewCache = new Map<string, { data: CitationVisualPreview; cachedAt: number }>()
const CACHE_MAX = 40
const CACHE_TTL_MS = 60_000

function cacheKey(docId: string, revId: string | undefined, page: number, pageEnd: number | undefined, autoLocate: boolean, query: string, excerpt: string) {
  return `${docId}:${revId ?? ''}:${page}:${pageEnd ?? ''}:${autoLocate ? 1 : 0}:${query.slice(0, 32)}:${excerpt.slice(0, 64)}`
}

function isCacheFresh(entry: { data: CitationVisualPreview; cachedAt: number }): boolean {
  if (Date.now() - entry.cachedAt > CACHE_TTL_MS) return false
  const item = entry.data
  if (item.fallback_reason === 'PRIVATE_DOCUMENT_RESTRICTED') return false
  if (!item.expires_at) return true
  const expiresMs = Date.parse(item.expires_at)
  return Number.isFinite(expiresMs) && expiresMs - Date.now() > 30_000
}

async function fetchPreview(page: number, autoLocate = true) {
  const docId = props.citation.documentId
  imgFailed.value = false
  if (!isArchivedDocumentId(docId)) {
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

  const key = cacheKey(docId, props.citation.revisionId, page, props.citation.pageEnd, autoLocate, props.query || '', props.citation.text || '')
  const cached = previewCache.get(key)
  if (cached && isCacheFresh(cached)) {
    preview.value = cached.data
    currentPage.value = cached.data.page
    return
  } else if (cached) {
    previewCache.delete(key)
  }

  activeAbort?.abort()
  activeAbort = new AbortController()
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
      activeAbort.signal,
    )
    if (res.fallback_reason === 'PRIVATE_DOCUMENT_RESTRICTED') {
      previewCache.delete(key)
    } else {
      if (previewCache.size >= CACHE_MAX) {
        const oldest = previewCache.keys().next().value
        if (oldest) previewCache.delete(oldest)
      }
      previewCache.set(key, { data: res, cachedAt: Date.now() })
    }
    preview.value = res
    currentPage.value = res.page
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') return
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
    loading.value = false
  }
}

watch(
  () => [props.citation.documentId, props.citation.revisionId, props.citation.pageStart, props.citation.pageEnd, props.citation.id] as const,
  () => {
    currentPage.value = props.citation.pageStart || 1
    void fetchPreview(currentPage.value, true)
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  activeAbort?.abort()
})

const hasImage = computed(() =>
  Boolean(preview.value && preview.value.preview_mode !== 'excerpt_only' && preview.value.signed_page_url && !imgFailed.value),
)
const activeHighlights = computed(() => {
  if (!showBoxes.value) return []
  const remote = preview.value?.highlights ?? []
  if (remote.length) return remote
  return (props.citation.bboxes ?? []).filter(b => b.page === currentPage.value)
})
const modeLabel = computed(() => {
  if (!hasImage.value) return '受控摘录'
  return activeHighlights.value.length ? '原件框选' : '原件页图'
})
const modeTone = computed(() => {
  if (!hasImage.value) return 'neutral'
  return activeHighlights.value.length ? 'success' : 'info'
})

function boxStyle(bbox: [number, number, number, number]) {
  const [x1, y1, x2, y2] = bbox
  return {
    left: `${Math.max(0, Math.min(100, x1 * 100))}%`,
    top: `${Math.max(0, Math.min(100, y1 * 100))}%`,
    width: `${Math.max(1, Math.min(100, (x2 - x1) * 100))}%`,
    height: `${Math.max(1, Math.min(100, (y2 - y1) * 100))}%`,
  }
}

function goPage(next: number) {
  const max = Math.max(1, preview.value?.page_count ?? next)
  const clamped = Math.max(1, Math.min(max, next))
  if (clamped === currentPage.value) return
  currentPage.value = clamped
  resetView()
  void fetchPreview(clamped, false)
}

function resetView() {
  zoom.value = 1
  panX.value = 0
  panY.value = 0
}

function setZoom(next: number) {
  zoom.value = Math.max(0.5, Math.min(3, Math.round(next * 100) / 100))
  if (zoom.value <= 1) {
    panX.value = 0
    panY.value = 0
  }
}

function openLightbox() {
  if (!hasImage.value || !dialogRef.value) return
  resetView()
  if (!dialogRef.value.open) dialogRef.value.showModal()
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
  <div class="visual-evidence">
    <div class="visual-bar">
      <span :class="['badge', modeTone]">{{ modeLabel }}</span>
      <div class="visual-bar-controls">
        <template v-if="preview?.page_count && preview.page_count > 1">
          <button type="button" class="ve-mini-btn" :disabled="loading || currentPage <= 1" aria-label="上一页" @click="goPage(currentPage - 1)">‹</button>
          <span class="ve-page-text mono">P{{ currentPage }}/{{ preview.page_count }}</span>
          <button type="button" class="ve-mini-btn" :disabled="loading || currentPage >= preview.page_count" aria-label="下一页" @click="goPage(currentPage + 1)">›</button>
        </template>
        <button
          v-if="hasImage"
          type="button"
          :class="['ve-mini-btn', { 'is-active': showBoxes }]"
          title="切换高亮框选"
          @click="showBoxes = !showBoxes"
        >
          框选
        </button>
        <button
          v-if="hasImage"
          type="button"
          class="ve-mini-btn is-primary"
          title="全屏放大与滚轮缩放"
          @click="openLightbox"
        >
          放大 ↗
        </button>
      </div>
    </div>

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
      <div class="visual-stage">
        <img
          :src="preview.signed_page_url"
          :alt="`${citation.title} 第 ${currentPage} 页原件截图`"
          class="visual-img"
          @error="imgFailed = true"
        />
        <span
          v-for="(item, idx) in activeHighlights"
          :key="idx"
          class="bbox-overlay"
          :style="boxStyle(item.bbox)"
        >
          <em class="bbox-tag mono">#{{ idx + 1 }}</em>
        </span>
      </div>
      <span class="visual-zoom-hint">点击放大查看 · 支持滚轮缩放与拖拽</span>
    </button>

    <div v-else class="visual-fallback">
      <AnimatedGraphic name="doc-empty" :size="44" />
      <span>
        {{
          preview?.fallback_reason === 'PDF_NOT_AVAILABLE'
            ? '当前资料非 PDF 或原件未落盘，以下展示受控原文摘录。'
            : '当前仅展示受控原文摘录；管理员发布 PDF 后可自动渲染原件框选。'
        }}
      </span>
    </div>

    <dialog ref="dialogRef" class="ve-lightbox" @keydown="onDialogKeydown" @click.self="closeLightbox">
      <div class="ve-lightbox-shell">
        <header class="ve-lightbox-head">
          <div class="ve-lightbox-title">
            <strong>{{ citation.title }}</strong>
            <span class="badge" :class="modeTone">{{ modeLabel }}</span>
          </div>
          <div class="ve-lightbox-tools">
            <template v-if="preview?.page_count">
              <button type="button" class="ve-mini-btn" :disabled="currentPage <= 1" @click="goPage(currentPage - 1)">上一页</button>
              <span class="ve-page-text mono">第 {{ currentPage }} / {{ preview.page_count }} 页</span>
              <button type="button" class="ve-mini-btn" :disabled="currentPage >= preview.page_count" @click="goPage(currentPage + 1)">下一页</button>
            </template>
            <button type="button" class="ve-mini-btn" @click="setZoom(zoom - 0.25)">−</button>
            <span class="ve-page-text mono">{{ Math.round(zoom * 100) }}%</span>
            <button type="button" class="ve-mini-btn" @click="setZoom(zoom + 0.25)">+</button>
            <button type="button" class="ve-mini-btn" @click="resetView">复位</button>
            <button type="button" :class="['ve-mini-btn', { 'is-active': showBoxes }]" @click="showBoxes = !showBoxes">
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
            <div class="visual-stage">
              <img :src="preview.signed_page_url" :alt="`${citation.title} 第 ${currentPage} 页高清原件`" class="visual-img is-lightbox" draggable="false" />
              <span
                v-for="(item, idx) in activeHighlights"
                :key="idx"
                class="bbox-overlay"
                :style="boxStyle(item.bbox)"
              >
                <em class="bbox-tag mono">重点 #{{ idx + 1 }}</em>
              </span>
            </div>
          </div>
        </div>
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.visual-evidence {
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
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.ve-mini-btn {
  height: 24px;
  padding: 0 7px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 11px;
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
  font-size: 11px;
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
  font-size: 12px;
  color: var(--color-muted);
}

.visual-thumb-btn {
  position: relative;
  display: block;
  width: 100%;
  padding: 0;
  border-radius: 9px;
  border: 1px solid var(--color-border-strong);
  background: #f1f5f9;
  overflow: hidden;
  cursor: zoom-in;
  box-shadow: 0 2px 8px color-mix(in srgb, var(--color-shadow) 8%, transparent);
}
.visual-thumb-btn:hover {
  border-color: var(--color-primary);
}
.visual-stage {
  position: relative;
  width: 100%;
  display: block;
}
.visual-img {
  display: block;
  width: 100%;
  height: auto;
  user-select: none;
}
.visual-img.is-lightbox {
  max-height: 78dvh;
  width: auto;
  max-width: 90vw;
  border-radius: 4px;
  box-shadow: 0 18px 48px rgba(15, 23, 42, 0.35);
}

.bbox-overlay {
  position: absolute;
  border: 2px solid #f59e0b;
  background: rgba(245, 158, 11, 0.2);
  border-radius: 3px;
  pointer-events: none;
  box-shadow: 0 0 0 2px rgba(245, 158, 11, 0.18);
  animation: bbox-pulse 2.2s ease-in-out infinite;
}
@keyframes bbox-pulse {
  0%, 100% { box-shadow: 0 0 0 2px rgba(245, 158, 11, 0.18); }
  50% { box-shadow: 0 0 0 5px rgba(245, 158, 11, 0.08); }
}
.bbox-tag {
  position: absolute;
  top: -18px;
  left: -2px;
  padding: 0 5px;
  border-radius: 3px 3px 3px 0;
  background: #d97706;
  color: #fff;
  font-style: normal;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 16px;
  white-space: nowrap;
}

.visual-zoom-hint {
  position: absolute;
  left: 50%;
  bottom: 8px;
  transform: translateX(-50%);
  padding: 3px 10px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.72);
  color: #fff;
  font-size: 11px;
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
  font-size: 11.5px;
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
  background: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(4px);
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
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.42);
}
.ve-lightbox-head {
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
  background: #1e293b;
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

@media (prefers-reduced-motion: reduce) {
  .bbox-overlay { animation: none; }
}
</style>
