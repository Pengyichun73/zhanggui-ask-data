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
let abortController: AbortController | null = null

const lightbox = ref<{ open: boolean; src: string; caption: string; isMainPage: boolean; zoom: number }>({
  open: false,
  src: '',
  caption: '',
  isMainPage: false,
  zoom: 150,
})

function openLightbox(src: string, caption: string, isMainPage = false) {
  lightbox.value = { open: true, src, caption, isMainPage, zoom: isMainPage ? 150 : 175 }
}
function closeLightbox() {
  lightbox.value.open = false
}
function handleModalClose() {
  if (lightbox.value.open) {
    closeLightbox()
    return
  }
  emit('close')
}

const activeHighlights = computed(() =>
  (data.value?.highlights ?? []).filter(item => item.page === currentPage.value),
)

const isVisualAvailable = computed(() =>
  Boolean(data.value?.original_available && data.value?.render?.signed_url && !imageFailed.value),
)

async function loadPreview(spec: CatalogSpecification, page?: number) {
  abortController?.abort()
  const active = new AbortController()
  abortController = active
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
    if ((error as Error).name !== 'AbortError') imageFailed.value = true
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
  () => [props.open, props.spec?.id] as const,
  ([isOpen, specId]) => {
    if (isOpen && props.spec && specId) {
      zoom.value = 100
      showHighlight.value = true
      void loadPreview(props.spec, props.spec.page_start ?? 1)
    } else if (!isOpen) {
      abortController?.abort()
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => abortController?.abort())
</script>

<template>
  <Teleport to="body">
    <MotionModal :open="open" wide labelled-by="evidence-modal-title" @close="handleModalClose">
      <div class="evidence-modal-shell">
        <header class="evidence-modal-header">
          <div class="evidence-header-meta">
            <span class="evidence-pill" :class="data?.original_available ? 'is-ok' : 'is-degraded'">
              {{ isVisualAvailable ? '授权页图' : '受控摘录' }}
            </span>
            <h2 id="evidence-modal-title">{{ data?.document.title ?? spec?.source_title ?? '来源核验' }}</h2>
            <code v-if="data?.document.sha256_short" class="evidence-sha">SHA-256: {{ data.document.sha256_short }}</code>
          </div>
          <div class="evidence-toolbar">
            <div v-if="isVisualAvailable" class="evidence-seg">
              <button type="button" :class="{ active: viewMode === 'layout' }" @click="viewMode = 'layout'">原件版面</button>
              <button type="button" :class="{ active: viewMode === 'ocr' }" @click="viewMode = 'ocr'">OCR 文本</button>
            </div>
            <div v-if="isVisualAvailable && viewMode === 'layout'" class="evidence-zoom">
              <button type="button" aria-label="缩小" @click="zoom = Math.max(75, zoom - 25)">−</button>
              <span>{{ zoom }}%</span>
              <button type="button" aria-label="放大" @click="zoom = Math.min(225, zoom + 25)">+</button>
            </div>
            <button
              v-if="isVisualAvailable && viewMode === 'layout' && data?.render"
              type="button"
              class="evidence-expand-btn"
              @click="openLightbox(data.render.signed_url, `${data.document.title} · 第 ${currentPage} 页`, true)"
            >
              高清放大查看
            </button>
            <label v-if="isVisualAvailable && activeHighlights.length" class="evidence-toggle">
              <input v-model="showHighlight" type="checkbox" />
              <span>高亮框选</span>
            </label>
            <button type="button" class="evidence-close" aria-label="关闭预览弹窗" @click="emit('close')">✕</button>
          </div>
        </header>

        <div class="evidence-modal-body">
          <section ref="canvasWrap" class="evidence-stage">
            <div v-if="loading" class="evidence-loading" role="status">正在加载原件页与溯源坐标…</div>

            <template v-else-if="isVisualAvailable && viewMode === 'layout' && data?.render">
              <div class="evidence-page-bar">
                <button type="button" :disabled="currentPage <= 1" @click="changePage(-1)">上一页</button>
                <span class="evidence-page-num" role="status" :aria-current="currentPage === spec?.page_start ? 'page' : undefined">
                  第 {{ currentPage }} 页{{ data.document.page_count ? ` / 共 ${data.document.page_count} 页` : '' }}
                </span>
                <button
                  type="button"
                  :disabled="!!data.document.page_count && currentPage >= data.document.page_count"
                  @click="changePage(1)"
                >
                  下一页
                </button>
                <span v-if="data.anchor_mode === 'page_text'" class="evidence-hint">
                  已定位至目标页（当前暂无框坐标，可切换 OCR 文本查看高亮片段）
                </span>
              </div>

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
            </template>

            <div v-else class="evidence-excerpt-card">
              <div class="evidence-degrade-banner">
                <strong>{{ data?.original_available ? 'OCR 文本层核验视图' : '目录关联不自动授予私有原件读取权限' }}</strong>
                <p v-if="!data?.original_available">
                  当前文档未开放原件直连预览或尚未完成本地归档，已为你展示受控原文摘录与校验指纹，也可直接跳转厂商官网核验。
                </p>
              </div>
              <div class="evidence-excerpt-box">
                <div class="evidence-excerpt-meta">
                  <span>定位页码：{{ data?.document.page_start ? `第 ${data.document.page_start} 页` : '未标注页码' }}</span>
                  <span v-if="data?.document.sha256_short">文档指纹：{{ data.document.sha256_short }}</span>
                </div>
                <mark class="evidence-text-mark">{{ data?.ocr_text_fallback || spec?.source_excerpt || '暂无可展示的原文摘录。' }}</mark>
              </div>
              <div class="evidence-degrade-actions">
                <a
                  v-if="data?.document.official_url || spec?.source_url"
                  class="evidence-btn-primary"
                  :href="(data?.document.official_url || spec?.source_url) ?? '#'"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  前往厂商官网核验 ↗
                </a>
                <button type="button" class="evidence-btn-secondary" @click="emit('consultManual')">
                  发起 AI 手册核验
                </button>
              </div>
            </div>
          </section>

          <aside class="evidence-inspector">
            <div class="inspector-block">
              <span class="inspector-label">当前核验参数</span>
              <h3>{{ data?.attribute_label ?? spec?.label }}</h3>
              <p class="inspector-value">{{ data?.extracted_value }}</p>
            </div>

            <div class="inspector-block">
              <span class="inspector-label">原文摘录依据</span>
              <div v-if="spec?.revision_short || skuId" class="inspector-meta-row">
                <code v-if="spec?.revision_short" class="inspector-chip">修订 {{ spec.revision_short }}</code>
                <code v-if="skuId" class="inspector-chip">{{ skuId }}</code>
              </div>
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
                    <span class="inspector-fig-zoom-hint">点击高清放大查看</span>
                  </button>
                  <figcaption>
                    <span class="fig-page-badge">P.{{ image.page }}</span>
                    <span>{{ image.caption }}</span>
                  </figcaption>
                </figure>
              </div>
              <p v-else-if="data" class="inspector-empty-note">{{ data.original_available ? '本页未返回可展示图示。' : '仅展示资料摘录，当前无法查看原件。' }}</p>
              <div v-if="data?.table_preview?.length" class="inspector-table-wrap">
                <table class="inspector-table" aria-label="原文表格摘要">
                  <tbody>
                    <tr v-for="(row, index) in data.table_preview" :key="index">
                      <td v-for="(cell, column) in row" :key="column">{{ cell }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <blockquote class="inspector-quote"><mark class="evidence-text-mark">{{ data?.ocr_text_fallback || spec?.source_excerpt || '暂无摘录' }}</mark></blockquote>
              <a
                v-if="data?.document.official_url || spec?.source_url"
                class="inspector-ext-link"
                :href="(data?.document.official_url || spec?.source_url) ?? '#'"
                target="_blank"
                rel="noopener noreferrer"
              >
                前往来源页面 ↗
              </a>
            </div>

            <div v-if="data?.sibling_specs_in_doc.length" class="inspector-block">
              <span class="inspector-label">同手册关联参数（点击切页）</span>
              <ul class="inspector-siblings">
                <li v-for="sib in data.sibling_specs_in_doc" :key="sib.attribute_id">
                  <button type="button" @click="emit('selectSpec', sib.attribute_id)">
                    <span>{{ sib.label }}</span>
                    <small>{{ sib.page ? `P${sib.page}` : '摘录' }}</small>
                  </button>
                </li>
              </ul>
            </div>
          </aside>
        </div>

        <!-- Built-in HD Lightbox rendered inside native <dialog> Top Layer -->
        <div
          v-if="lightbox.open"
          class="evidence-lightbox"
          role="dialog"
          aria-modal="true"
          :aria-label="lightbox.caption"
          @click.self="closeLightbox"
        >
          <div class="lightbox-bar">
            <strong class="lightbox-title">{{ lightbox.caption }}</strong>
            <div class="lightbox-controls">
              <button type="button" :class="{ active: lightbox.zoom === 100 }" @click="lightbox.zoom = 100">100%</button>
              <button type="button" :class="{ active: lightbox.zoom === 150 }" @click="lightbox.zoom = 150">150%</button>
              <button type="button" :class="{ active: lightbox.zoom === 200 }" @click="lightbox.zoom = 200">200%</button>
              <button type="button" @click="lightbox.zoom = Math.max(75, lightbox.zoom - 25)">−</button>
              <span class="lightbox-zoom-val">{{ lightbox.zoom }}%</span>
              <button type="button" @click="lightbox.zoom = Math.min(300, lightbox.zoom + 25)">+</button>
              <button type="button" class="lightbox-close" aria-label="退出放大" @click="closeLightbox">✕ 关闭</button>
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
.evidence-modal-shell { width: 100%; height: min(92dvh, 880px); display: flex; flex-direction: column; overflow: hidden; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-panel); }
.evidence-modal-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 18px; border-bottom: 1px solid var(--color-border); background: var(--color-surface-subtle); }
.evidence-header-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; min-width: 0; }
.evidence-header-meta h2 { margin: 0; font-size: 15px; font-weight: 600; color: var(--color-text); }
.evidence-pill { padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.evidence-pill.is-ok { background: var(--color-selected); color: var(--color-primary-hover); }
.evidence-pill.is-degraded { background: var(--color-warning-bg); color: var(--color-warning); }
.evidence-sha { font-size: 12px; color: var(--color-secondary); background: var(--color-surface-subtle); padding: 2px 6px; border-radius: 6px; }
.evidence-toolbar { display: flex; align-items: center; gap: 10px; }
.evidence-seg, .evidence-zoom { display: inline-flex; align-items: center; border: 1px solid var(--color-border-strong); border-radius: var(--radius-control); overflow: visible; background: var(--color-surface-glass); backdrop-filter: blur(8px); }
.evidence-seg button, .evidence-zoom button { border: 0; background: transparent; padding: 5px 10px; font-size: 12px; color: var(--color-secondary); cursor: pointer; transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.evidence-seg button:first-child, .evidence-zoom button:first-child { border-radius: calc(var(--radius-control) - 1px) 0 0 calc(var(--radius-control) - 1px); }
.evidence-seg button:last-child, .evidence-zoom button:last-child { border-radius: 0 calc(var(--radius-control) - 1px) calc(var(--radius-control) - 1px) 0; }
.evidence-seg button:hover:not(.active), .evidence-zoom button:hover { background: var(--color-surface-subtle); color: var(--color-text); }
.evidence-seg button.active { background: var(--color-primary-hover); color: var(--color-on-primary); font-weight: 600; }
.evidence-zoom span { padding: 0 6px; font-size: 12px; font-variant-numeric: tabular-nums; color: var(--color-text); }
.evidence-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--color-secondary); cursor: pointer; }
.evidence-close { width: 30px; height: 30px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); cursor: pointer; color: var(--color-secondary); }
.evidence-modal-body { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 360px; }
.evidence-expand-btn { padding: 5px 11px; border: 1px solid var(--color-primary-border); border-radius: var(--radius-control); background: var(--color-selected); color: var(--color-primary-hover); font-size: 12px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.evidence-page-image.is-zoomable { cursor: zoom-in; }
.inspector-meta-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.inspector-chip { font-size: 11.5px; color: var(--color-secondary); background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 6px; padding: 2px 8px; font-variant-numeric: tabular-nums; }
.inspector-figures { display: grid; gap: 10px; margin-bottom: 12px; }
.inspector-fig-card { margin: 0; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); overflow: hidden; }
.inspector-fig-trigger { position: relative; display: block; width: 100%; padding: 6px; border: 0; background: #fff; cursor: zoom-in; }
.inspector-fig-trigger img { display: block; width: 100%; height: auto; border-radius: 6px; border: 1px solid var(--color-border); }
.inspector-fig-zoom-hint { position: absolute; right: 12px; bottom: 12px; padding: 3px 9px; border-radius: 999px; background: rgba(15, 23, 42, 0.78); color: #fff; font-size: 11px; font-weight: 600; }
.inspector-fig-card figcaption { display: flex; align-items: center; gap: 6px; padding: 7px 10px; font-size: 12px; color: var(--color-secondary); }
.fig-page-badge { font-size: 10.5px; font-weight: 700; color: #92400e; background: #fef3c7; border: 1px solid #fde68a; border-radius: 4px; padding: 1px 5px; flex-shrink: 0; }
.inspector-empty-note { margin: 0 0 10px; font-size: 12.5px; color: var(--color-secondary); }
.inspector-table-wrap { overflow: auto; margin-bottom: 12px; border: 1px solid var(--color-border); border-radius: 8px; }
.inspector-table { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.inspector-table td { padding: 6px 8px; border-bottom: 1px solid var(--color-border); }
.inspector-table tr:first-child td { background: var(--color-surface-subtle); font-weight: 600; }
.evidence-lightbox { position: fixed; inset: 0; z-index: 9999; display: flex; flex-direction: column; background: rgba(15, 23, 42, 0.9); backdrop-filter: blur(8px); }
.lightbox-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 18px; background: rgba(15, 23, 42, 0.86); border-bottom: 1px solid rgba(255, 255, 255, 0.14); color: #f8fafc; }
.lightbox-title { font-size: 13.5px; font-weight: 600; }
.lightbox-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.lightbox-controls button { padding: 5px 10px; border: 1px solid rgba(255, 255, 255, 0.24); border-radius: 6px; background: rgba(255, 255, 255, 0.08); color: #f8fafc; font-size: 12px; cursor: pointer; }
.lightbox-controls button.active { background: #2563eb; border-color: #3b82f6; }
.lightbox-zoom-val { font-size: 12px; font-variant-numeric: tabular-nums; min-width: 42px; text-align: center; }
.lightbox-close { background: rgba(239, 68, 68, 0.22) !important; border-color: rgba(248, 113, 113, 0.5) !important; }
.lightbox-stage { flex: 1; overflow: auto; padding: 24px; display: flex; justify-content: center; align-items: flex-start; }
.lightbox-frame { position: relative; max-width: none; background: #fff; border-radius: 8px; box-shadow: 0 18px 48px rgba(0, 0, 0, 0.45); flex-shrink: 0; }
.lightbox-frame img { display: block; width: 100%; height: auto; border-radius: 8px; }
.evidence-stage { overflow: auto; padding: 16px; background: var(--color-surface-subtle); display: flex; flex-direction: column; align-items: center; gap: 12px; }
.evidence-loading { margin: auto; font-size: 13px; color: var(--color-secondary); }
.evidence-page-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; width: 100%; justify-content: center; }
.evidence-page-bar button { padding: 4px 10px; border: 1px solid var(--color-border-strong); border-radius: 6px; background: var(--color-surface); font-size: 12px; cursor: pointer; }
.evidence-page-num { font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--color-text); }
.evidence-hint { font-size: 12px; color: var(--color-secondary); }
.evidence-canvas-frame { position: relative; background: var(--color-surface); border: 1px solid var(--color-border-strong); border-radius: 8px; box-shadow: 0 8px 24px var(--color-border); transition: width 0.15s ease; }
.evidence-page-image { display: block; width: 100%; height: auto; border-radius: 8px; }
.evidence-bbox { position: absolute; border: 2px solid var(--color-warning); background: color-mix(in srgb, var(--color-warning) 20%, transparent); border-radius: 4px; box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-warning) 18%, transparent); pointer-events: none; animation: evidence-pulse 1.8s var(--ease-panel) 2; }
@keyframes evidence-pulse { 0%, 100% { box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-warning) 18%, transparent); } 50% { box-shadow: 0 0 0 9px color-mix(in srgb, var(--color-warning) 28%, transparent); } }
@media (prefers-reduced-motion: reduce) { .evidence-bbox { animation: none; } }
.evidence-bbox-tag { position: absolute; top: -24px; left: -2px; white-space: nowrap; padding: 2px 7px; border-radius: 4px; background: var(--color-warning); color: var(--color-on-primary); font-size: 11px; font-weight: 600; }
.evidence-excerpt-card { width: min(640px, 100%); margin: auto; padding: 20px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 12px; display: flex; flex-direction: column; gap: 14px; }
.evidence-degrade-banner strong { display: block; font-size: 14px; color: var(--color-text); margin-bottom: 4px; }
.evidence-degrade-banner p { margin: 0; font-size: 13px; color: var(--color-secondary); line-height: 1.6; }
.evidence-excerpt-box { padding: 14px; border-radius: 8px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.evidence-excerpt-meta { display: flex; justify-content: space-between; font-size: 12px; color: var(--color-secondary); margin-bottom: 8px; }
.evidence-text-mark { display: block; padding: 6px 8px; border-radius: 6px; background: var(--color-warning-bg); color: var(--color-text); font-size: 14px; line-height: 1.65; }
.evidence-degrade-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.evidence-btn-primary { padding: 8px 14px; border-radius: 8px; background: var(--color-primary-hover); color: var(--color-on-primary); font-size: 13px; font-weight: 600; text-decoration: none; }
.evidence-btn-secondary { padding: 8px 14px; border-radius: 8px; border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); font-size: 13px; cursor: pointer; }
.evidence-inspector { overflow: auto; padding: 16px; border-left: 1px solid var(--color-border); background: var(--color-surface); display: flex; flex-direction: column; gap: 16px; }
.inspector-label { display: block; font-size: 11px; font-weight: 600; color: var(--color-secondary); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 6px; }
.inspector-block h3 { margin: 0 0 6px; font-size: 15px; color: var(--color-text); }
.inspector-value { margin: 0; font-size: 14px; font-weight: 600; color: var(--color-primary-hover); font-variant-numeric: tabular-nums; }
.inspector-quote { margin: 0 0 10px; padding: 10px 12px; border-left: 3px solid var(--color-warning); background: var(--color-warning-bg); color: var(--color-secondary); font-size: 13px; line-height: 1.6; border-radius: 0 6px 6px 0; }
.inspector-ext-link { font-size: 13px; font-weight: 600; color: var(--color-primary); text-decoration: none; }
.inspector-siblings { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; }
.inspector-siblings button { width: 100%; display: flex; justify-content: space-between; align-items: center; padding: 7px 10px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface-subtle); font-size: 13px; color: var(--color-text); cursor: pointer; }
.inspector-siblings button:hover { border-color: var(--color-primary-border); background: var(--color-selected); }
.inspector-siblings small { font-variant-numeric: tabular-nums; color: var(--color-secondary); }
@media (max-width: 860px) {
  .evidence-modal-body { grid-template-columns: 1fr; }
  .evidence-inspector { border-left: 0; border-top: 1px solid var(--color-border); max-height: 220px; }
}
</style>
