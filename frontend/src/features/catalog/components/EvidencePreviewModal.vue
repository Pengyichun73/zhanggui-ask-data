<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { specLabel, type CatalogDocument, type CatalogEvidencePreviewResponse, type CatalogSpecification } from '../types'
import { catalogClient } from '../../../services/catalog'
import { resolveBaseUrl } from '../../../services/analytics'

const props = defineProps<{
  open: boolean
  skuId?: string
  spec: CatalogSpecification | null
  document: CatalogDocument | null
  allSpecs: CatalogSpecification[]
  skuName: string
  modelCode: string
}>()

const emit = defineEmits<{
  close: []
  'select-spec': [spec: CatalogSpecification]
  'ask-manual': []
}>()

type ZoomMode = 'fit' | '75' | '100' | '125'
type ViewMode = 'layout' | 'ocr'

const zoom = ref<ZoomMode>('100')
const viewMode = ref<ViewMode>('layout')
const showHighlight = ref(true)
const currentPage = ref(1)
const copiedSha = ref(false)
const canvasRef = ref<HTMLElement | null>(null)
const serverPreview = ref<CatalogEvidencePreviewResponse | null>(null)
let previewAbort: AbortController | null = null

async function fetchServerPreview(pageOverride?: number) {
  if (!props.open || !props.skuId) return
  previewAbort?.abort()
  previewAbort = new AbortController()
  try {
    serverPreview.value = await catalogClient.evidencePreview(
      props.skuId,
      {
        attribute_id: props.spec?.id ?? null,
        document_id: props.document?.document_id ?? props.document?.id ?? null,
        page: pageOverride ?? props.spec?.page_start ?? null,
      },
      previewAbort.signal,
    )
  } catch {
    serverPreview.value = null
  }
}

const docTitle = computed(() =>
  props.document?.title || props.spec?.source_title || '关联技术手册'
)

const docSha256 = computed(() =>
  props.document?.sha256 || props.spec?.source_document_sha256 || null
)

const shortSha256 = computed(() =>
  docSha256.value ? `${docSha256.value.slice(0, 12)}…${docSha256.value.slice(-6)}` : null
)

const officialUrl = computed(() =>
  props.spec?.source_url || props.document?.source_url || null
)

const relatedSpecs = computed(() => {
  const docId = props.document?.document_id || props.document?.id || props.spec?.document_id
  const docTitleMatch = props.document?.title || props.spec?.source_title
  const docSha = docSha256.value
  return props.allSpecs.filter((item) => {
    if (item.quality !== 'known') return false
    if (!item.source_title && !item.source_excerpt) return false
    if (docSha && item.source_document_sha256 && item.source_document_sha256 === docSha) return true
    if (docId && item.document_id && item.document_id === docId) return true
    if (docTitleMatch && item.source_title === docTitleMatch) return true
    return !props.document
  })
})

const availablePages = computed(() => {
  const pages = new Set<number>()
  if (props.spec?.page_start) {
    const start = props.spec.page_start
    const end = props.spec.page_end && props.spec.page_end >= start ? props.spec.page_end : start
    for (let p = start; p <= Math.min(end, start + 20); p += 1) pages.add(p)
  }
  for (const s of relatedSpecs.value) {
    if (s.page_start) pages.add(s.page_start)
  }
  if (!pages.size) pages.add(1)
  return [...pages].sort((a, b) => a - b)
})

const totalPages = computed(() => {
  const maxListed = availablePages.value[availablePages.value.length - 1] ?? 1
  return Math.max(props.document?.page_count ?? 0, maxListed)
})

const previewImageUrl = computed(() => {
  if (serverPreview.value?.render?.signed_url) {
    return `${resolveBaseUrl()}${serverPreview.value.render.signed_url}`
  }
  return props.spec?.preview_image_url || props.document?.preview_url || null
})

const isOriginalAvailable = computed(() =>
  Boolean((serverPreview.value?.original_available || props.document?.original_available) && previewImageUrl.value)
)

const activeBbox = computed<[number, number, number, number] | null>(() => {
  const fromServer = serverPreview.value?.highlights?.[0]?.bbox
  if (fromServer && fromServer.length === 4) return fromServer
  if (props.spec?.bbox && props.spec.bbox.length === 4) return props.spec.bbox
  return null
})

const activeMode = computed<'A' | 'B' | 'C'>(() => {
  if (!isOriginalAvailable.value) return 'C'
  if (activeBbox.value) return 'A'
  return 'B'
})

const bboxStyle = computed(() => {
  const bbox = activeBbox.value
  if (!bbox || bbox.length !== 4) return {}
  const [x1, y1, x2, y2] = bbox
  const isNormalized = x2 <= 1 && y2 <= 1
  const left = isNormalized ? `${x1 * 100}%` : `${x1}px`
  const top = isNormalized ? `${y1 * 100}%` : `${y1}px`
  const width = isNormalized ? `${Math.max(2, (x2 - x1) * 100)}%` : `${Math.max(16, x2 - x1)}px`
  const height = isNormalized ? `${Math.max(2, (y2 - y1) * 100)}%` : `${Math.max(16, y2 - y1)}px`
  return { left, top, width, height }
})

const zoomScale = computed(() => {
  if (zoom.value === '75') return 0.75
  if (zoom.value === '125') return 1.25
  return 1
})

const pageSpecs = computed(() =>
  relatedSpecs.value.filter(s => (s.page_start ?? 1) === currentPage.value)
)

watch(() => [props.open, props.spec?.id, props.document?.id], () => {
  if (!props.open) {
    previewAbort?.abort()
    return
  }
  currentPage.value = props.spec?.page_start ?? availablePages.value[0] ?? 1
  copiedSha.value = false
  void fetchServerPreview(currentPage.value)
}, { immediate: true })

watch(currentPage, (next, prev) => {
  if (props.open && next !== prev) {
    void fetchServerPreview(next)
  }
})

function prevPage() {
  const idx = availablePages.value.indexOf(currentPage.value)
  if (idx > 0) {
    currentPage.value = availablePages.value[idx - 1]
  } else if (currentPage.value > 1) {
    currentPage.value -= 1
  }
}

function nextPage() {
  const idx = availablePages.value.indexOf(currentPage.value)
  if (idx >= 0 && idx < availablePages.value.length - 1) {
    currentPage.value = availablePages.value[idx + 1]
  } else if (currentPage.value < totalPages.value) {
    currentPage.value += 1
  }
}

async function copySha() {
  if (!docSha256.value) return
  try {
    await navigator.clipboard.writeText(docSha256.value)
    copiedSha.value = true
    window.setTimeout(() => { copiedSha.value = false }, 1800)
  } catch {
    copiedSha.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
  } else if (event.key === 'ArrowLeft') {
    event.preventDefault()
    prevPage()
  } else if (event.key === 'ArrowRight') {
    event.preventDefault()
    nextPage()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="epm-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="epm-title"
      @click.self="emit('close')"
    >
      <div class="epm-shell">
        <header class="epm-toolbar">
          <div class="epm-title-wrap">
            <span class="epm-badge">知识库溯源</span>
            <h2 id="epm-title" class="epm-title" :title="docTitle">{{ docTitle }}</h2>
          </div>

          <div class="epm-controls">
            <div class="epm-group" role="group" aria-label="页码切换">
              <button type="button" class="epm-ctrl-btn" :disabled="currentPage <= 1" aria-label="上一页" @click="prevPage">‹</button>
              <span class="epm-page-ind">第 {{ currentPage }} / {{ totalPages }} 页</span>
              <button type="button" class="epm-ctrl-btn" :disabled="currentPage >= totalPages" aria-label="下一页" @click="nextPage">›</button>
            </div>

            <div v-if="activeMode !== 'C'" class="epm-group" role="group" aria-label="缩放比例">
              <button
                v-for="mode in (['fit', '75', '100', '125'] as const)"
                :key="mode"
                type="button"
                class="epm-ctrl-btn"
                :class="{ 'is-active': zoom === mode }"
                @click="zoom = mode"
              >
                {{ mode === 'fit' ? '适应' : `${mode}%` }}
              </button>
            </div>

            <div class="epm-group" role="group" aria-label="视图模式">
              <button type="button" class="epm-ctrl-btn" :class="{ 'is-active': viewMode === 'layout' }" @click="viewMode = 'layout'">版面视图</button>
              <button type="button" class="epm-ctrl-btn" :class="{ 'is-active': viewMode === 'ocr' }" @click="viewMode = 'ocr'">OCR 文本</button>
            </div>

            <button
              v-if="activeMode === 'A'"
              type="button"
              class="epm-ctrl-btn epm-highlight-toggle"
              :class="{ 'is-active': showHighlight }"
              @click="showHighlight = !showHighlight"
            >
              {{ showHighlight ? '隐藏高亮框' : '显示高亮框' }}
            </button>

            <button type="button" class="epm-close-btn" aria-label="关闭溯源预览" @click="emit('close')">✕</button>
          </div>
        </header>

        <div class="epm-body">
          <div ref="canvasRef" class="epm-canvas">
            <!-- Mode A / B: Authorized original page preview -->
            <template v-if="activeMode !== 'C' && viewMode === 'layout'">
              <div class="epm-page-sheet" :style="zoom === 'fit' ? { width: '100%' } : { transform: `scale(${zoomScale})`, transformOrigin: 'top center' }">
                <img :src="previewImageUrl!" :alt="`${docTitle} 第 ${currentPage} 页`" class="epm-page-img" />
                <div v-if="activeMode === 'A' && showHighlight && spec" class="epm-bbox" :style="bboxStyle">
                  <span class="epm-bbox-tag">
                    {{ spec.label }}: {{ specLabel(spec) }}
                  </span>
                </div>
              </div>
              <div v-if="activeMode === 'B' && spec?.source_excerpt" class="epm-mode-b-excerpt">
                <span class="epm-excerpt-label">第 {{ currentPage }} 页命中摘录（无坐标框）</span>
                <p>{{ spec.source_excerpt }}</p>
              </div>
            </template>

            <!-- OCR Text view (works for all modes) -->
            <template v-else-if="viewMode === 'ocr'">
              <div class="epm-ocr-sheet">
                <div class="epm-ocr-head">
                  <span>OCR 文本摘录 · 第 {{ currentPage }} 页</span>
                  <span class="epm-mono">{{ skuName }} ({{ modelCode }})</span>
                </div>
                <div v-if="spec?.source_excerpt" class="epm-ocr-hit">
                  <div class="epm-ocr-hit-meta">
                    <strong>{{ spec.label }}</strong>
                    <span class="epm-mono">{{ specLabel(spec) }}</span>
                  </div>
                  <p>{{ spec.source_excerpt }}</p>
                </div>
                <div v-if="pageSpecs.length" class="epm-ocr-list">
                  <p class="epm-ocr-sub">本页其他已核验摘录</p>
                  <article
                    v-for="item in pageSpecs"
                    :key="item.id"
                    class="epm-ocr-item"
                    :class="{ 'is-current': spec?.id === item.id }"
                    @click="emit('select-spec', item)"
                  >
                    <strong>{{ item.label }} · {{ specLabel(item) }}</strong>
                    <p>{{ item.source_excerpt || item.source_title }}</p>
                  </article>
                </div>
                <p v-else-if="!spec?.source_excerpt" class="epm-empty-note">当前页暂无可展示的 OCR 摘录文本。</p>
              </div>
            </template>

            <!-- Mode C: Controlled excerpt fallback when original_available is false -->
            <template v-else>
              <div class="epm-controlled-card">
                <div class="epm-controlled-banner">
                  <span class="epm-lock-badge">受控摘录模式</span>
                  <span>目录关联不直接授予 PDF 原件整页预览权限；以下展示已登记的核验摘录与定位元数据。</span>
                </div>

                <div v-if="spec" class="epm-controlled-excerpt">
                  <div class="epm-controlled-meta">
                    <span class="epm-spec-pill">{{ spec.label }}</span>
                    <span class="epm-val-mono">{{ specLabel(spec) }}</span>
                    <span v-if="spec.page_start" class="epm-page-pill">
                      PDF 第 {{ spec.page_start }}{{ spec.page_end && spec.page_end !== spec.page_start ? `–${spec.page_end}` : '' }} 页
                    </span>
                  </div>
                  <blockquote class="epm-quote">
                    {{ spec.source_excerpt || '该参数已登记来源标题，暂无展开摘录片段。' }}
                  </blockquote>
                </div>
                <div v-else class="epm-controlled-excerpt">
                  <p class="epm-doc-basis">{{ document?.basis || '已关联该技术资料，点击右侧任意参数项可查看具体摘录与页码定位。' }}</p>
                </div>

                <div class="epm-fingerprint-row">
                  <div>
                    <span class="epm-fp-label">文档来源</span>
                    <span class="epm-fp-val">{{ docTitle }}</span>
                  </div>
                  <div v-if="shortSha256">
                    <span class="epm-fp-label">SHA-256 指纹</span>
                    <span class="epm-fp-val epm-mono">{{ shortSha256 }}</span>
                    <button type="button" class="epm-mini-btn" @click="copySha">{{ copiedSha ? '已复制 ✓' : '复制' }}</button>
                  </div>
                </div>

                <div class="epm-controlled-actions">
                  <button type="button" class="epm-primary-btn" @click="emit('ask-manual'); emit('close')">
                    发起 AI 手册核验
                  </button>
                  <a
                    v-if="officialUrl"
                    :href="officialUrl"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="epm-secondary-btn"
                  >
                    访问官网原文 ↗
                  </a>
                </div>
              </div>
            </template>
          </div>

          <!-- Right Inspector Panel -->
          <aside class="epm-inspector">
            <div class="epm-insp-section">
              <div class="epm-insp-head">
                <h3>当前核验字段</h3>
                <span v-if="spec?.confidence != null" class="epm-conf-badge">
                  置信度 {{ Math.round(spec.confidence * 100) }}%
                </span>
              </div>
              <div v-if="spec" class="epm-active-spec">
                <div class="epm-active-row">
                  <span class="epm-active-label">{{ spec.label }}</span>
                  <span class="epm-status-ok">已核验</span>
                </div>
                <div class="epm-active-val">{{ specLabel(spec) }}</div>
                <p v-if="spec.source_excerpt" class="epm-active-excerpt">{{ spec.source_excerpt }}</p>
                <div class="epm-active-meta">
                  <span v-if="spec.page_start" class="epm-mono">第 {{ spec.page_start }} 页</span>
                  <a v-if="spec.source_url" :href="spec.source_url" target="_blank" rel="noopener noreferrer" class="epm-ext-link">
                    官网核验 ↗
                  </a>
                </div>
              </div>
              <p v-else class="epm-empty-note">请从下方选择一项规格参数查看对应摘录。</p>
            </div>

            <div class="epm-insp-section epm-insp-list-wrap">
              <div class="epm-insp-head">
                <h3>同文档已核验参数</h3>
                <span class="epm-count-pill">{{ relatedSpecs.length }} 项</span>
              </div>
              <ul v-if="relatedSpecs.length" class="epm-spec-list">
                <li v-for="item in relatedSpecs" :key="item.id">
                  <button
                    type="button"
                    class="epm-spec-item"
                    :class="{ 'is-active': spec?.id === item.id }"
                    @click="emit('select-spec', item)"
                  >
                    <div class="epm-spec-item-top">
                      <span class="epm-spec-item-name">{{ item.label }}</span>
                      <span v-if="item.page_start" class="epm-spec-item-pg">P.{{ item.page_start }}</span>
                    </div>
                    <div class="epm-spec-item-val">{{ specLabel(item) }}</div>
                  </button>
                </li>
              </ul>
              <p v-else class="epm-empty-note">暂无同文档关联参数。</p>
            </div>
          </aside>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.epm-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: rgba(15, 23, 42, 0.48);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.epm-shell {
  width: min(100%, 1080px);
  height: min(88vh, 760px);
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.epm-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  background: #f8fafc;
  border-bottom: 1px solid #e2e8f0;
  flex-wrap: wrap;
}

.epm-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1 1 240px;
}

.epm-badge {
  flex-shrink: 0;
  font-size: 11.5px;
  font-weight: 600;
  color: #1e3a8a;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  padding: 2px 8px;
  border-radius: 6px;
}

.epm-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.epm-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.epm-group {
  display: inline-flex;
  align-items: center;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  overflow: hidden;
}

.epm-ctrl-btn {
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 9px;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.epm-ctrl-btn:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}

.epm-ctrl-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.epm-ctrl-btn.is-active {
  background: #eff6ff;
  color: #2563eb;
  font-weight: 600;
}

.epm-highlight-toggle {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
}

.epm-page-ind {
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  color: #0f172a;
  padding: 0 8px;
}

.epm-close-btn {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #475569;
  font-size: 14px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.epm-close-btn:hover {
  background: #f1f5f9;
  color: #0f172a;
}

.epm-body {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
}

.epm-canvas {
  background: #f8fafc;
  padding: 20px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
}

.epm-page-sheet {
  position: relative;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  overflow: hidden;
  max-width: 100%;
}

.epm-page-img {
  display: block;
  max-width: 100%;
  height: auto;
}

.epm-bbox {
  position: absolute;
  border: 2px solid #f59e0b;
  background: rgba(254, 243, 199, 0.32);
  border-radius: 4px;
  pointer-events: none;
  animation: epmPulse 2s ease-in-out infinite;
}

.epm-bbox-tag {
  position: absolute;
  left: -2px;
  bottom: calc(100% + 4px);
  background: #f59e0b;
  color: #ffffff;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 4px;
  white-space: nowrap;
}

@keyframes epmPulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(245, 158, 11, 0.35); }
  50% { box-shadow: 0 0 0 6px rgba(245, 158, 11, 0); }
}

.epm-mode-b-excerpt {
  width: 100%;
  max-width: 680px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 4px solid #f59e0b;
  border-radius: 8px;
  padding: 12px 14px;
}

.epm-excerpt-label {
  display: block;
  font-size: 11.5px;
  font-weight: 600;
  color: #b45309;
  margin-bottom: 4px;
}

.epm-mode-b-excerpt p {
  margin: 0;
  font-size: 13px;
  color: #0f172a;
  line-height: 1.6;
}

.epm-controlled-card,
.epm-ocr-sheet {
  width: 100%;
  max-width: 680px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.epm-controlled-banner {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  font-size: 12.5px;
  color: #92400e;
  line-height: 1.5;
}

.epm-lock-badge {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 600;
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #fcd34d;
  padding: 1px 7px;
  border-radius: 6px;
}

.epm-controlled-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.epm-spec-pill {
  font-size: 12.5px;
  font-weight: 600;
  color: #0f172a;
  background: #f1f5f9;
  padding: 3px 10px;
  border-radius: 6px;
}

.epm-val-mono {
  font-size: 13px;
  font-weight: 600;
  color: #1e3a8a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.epm-page-pill {
  font-size: 11.5px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #475569;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  padding: 2px 8px;
  border-radius: 6px;
}

.epm-quote {
  margin: 0;
  padding: 14px 16px;
  background: #fef3c7;
  border-left: 4px solid #f59e0b;
  border-radius: 0 8px 8px 0;
  font-size: 13.5px;
  color: #0f172a;
  line-height: 1.7;
}

.epm-doc-basis {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
  line-height: 1.65;
}

.epm-fingerprint-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 12.5px;
}

.epm-fingerprint-row > div {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.epm-fp-label {
  color: #64748b;
  min-width: 84px;
}

.epm-fp-val {
  color: #0f172a;
  font-weight: 500;
}

.epm-mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.epm-mini-btn {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 6px;
  cursor: pointer;
}

.epm-mini-btn:hover {
  background: #f1f5f9;
}

.epm-controlled-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.epm-primary-btn {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  padding: 8px 16px;
  border-radius: 8px;
  cursor: pointer;
}

.epm-primary-btn:hover {
  background: #1d4ed8;
}

.epm-secondary-btn {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  padding: 8px 14px;
  border-radius: 8px;
  text-decoration: none;
}

.epm-secondary-btn:hover {
  background: #f8fafc;
  border-color: #94a3b8;
}

.epm-ocr-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: #64748b;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}

.epm-ocr-hit {
  padding: 12px 14px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 4px solid #f59e0b;
  border-radius: 8px;
}

.epm-ocr-hit-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 13px;
  color: #0f172a;
}

.epm-ocr-hit p {
  margin: 0;
  font-size: 13px;
  color: #334155;
  line-height: 1.65;
}

.epm-ocr-sub {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
}

.epm-ocr-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.epm-ocr-item {
  padding: 10px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  cursor: pointer;
}

.epm-ocr-item.is-current {
  border-color: #2563eb;
  background: #eff6ff;
}

.epm-ocr-item strong {
  display: block;
  font-size: 12.5px;
  color: #0f172a;
  margin-bottom: 4px;
}

.epm-ocr-item p {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.5;
}

.epm-inspector {
  border-left: 1px solid #e2e8f0;
  background: #ffffff;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.epm-insp-section {
  padding: 16px;
  border-bottom: 1px solid #e2e8f0;
}

.epm-insp-list-wrap {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-bottom: 0;
}

.epm-insp-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.epm-insp-head h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}

.epm-conf-badge,
.epm-count-pill {
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #475569;
  background: #f1f5f9;
  padding: 2px 7px;
  border-radius: 6px;
}

.epm-active-spec {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px;
}

.epm-active-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}

.epm-active-label {
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}

.epm-status-ok {
  font-size: 11px;
  font-weight: 600;
  color: #059669;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  padding: 1px 6px;
  border-radius: 6px;
}

.epm-active-val {
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  margin-bottom: 8px;
}

.epm-active-excerpt {
  margin: 0 0 10px;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.55;
}

.epm-active-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #64748b;
}

.epm-ext-link {
  color: #2563eb;
  text-decoration: none;
  font-weight: 500;
}

.epm-ext-link:hover {
  text-decoration: underline;
}

.epm-spec-list {
  list-style: none;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.epm-spec-item {
  width: 100%;
  text-align: left;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  border-radius: 8px;
  padding: 9px 11px;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.epm-spec-item:hover {
  border-color: #cbd5e1;
  background: #f8fafc;
}

.epm-spec-item.is-active {
  border-color: #2563eb;
  background: #eff6ff;
}

.epm-spec-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  margin-bottom: 3px;
}

.epm-spec-item-name {
  font-size: 12px;
  color: #475569;
  font-weight: 500;
}

.epm-spec-item-pg {
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #64748b;
}

.epm-spec-item-val {
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.epm-empty-note {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}

@media (max-width: 860px) {
  .epm-shell {
    height: 92vh;
  }
  .epm-body {
    grid-template-columns: 1fr;
    overflow-y: auto;
  }
  .epm-inspector {
    border-left: 0;
    border-top: 1px solid #e2e8f0;
  }
}
</style>
