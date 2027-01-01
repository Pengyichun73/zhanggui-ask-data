<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation, FigureAsset, FigureGalleryBlock } from '../../types'
import { citationKey, citationPages, documentHref } from '../../services/citations'
import { navigate } from '../../platform'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { figureExpired, figureSources, readFigureSignature, type FigureLoadStatus } from '../../services/figures'
import FigureLightboxModal from './FigureLightboxModal.vue'

const props = defineProps<{ block: FigureGalleryBlock; citations?: Citation[]; numberOffset?: number; originRunId?: string | null }>()
interface FigureState {
  key: string; figure: FigureAsset; sourceUrl: string; sourceExpiry?: string
  status: FigureLoadStatus; hasRetried: boolean; version: number
}
import { onAccessInvalidated } from '../../services/access-context'
const api = new PlatformApi(resolveBaseUrl())
const figures = ref<FigureState[]>([])
const selectedKey = ref<string>()
const selected = computed(() => figures.value.find(item => item.key === selectedKey.value))
const controllers = new Map<string, AbortController>()
let disposed = false

function clearFigures() {
  for (const controller of controllers.values()) controller.abort()
  controllers.clear()
  selectedKey.value = undefined
  figures.value = []
}
const unsubscribe = onAccessInvalidated(clearFigures)
window.addEventListener('zhanggui:knowledge-changed', clearFigures)
watch(() => [props.block.figures, props.originRunId] as const, ([values]) => {
  const counts = new Map<string, number>()
  figures.value = values.map(figure => {
    const identity = `${props.originRunId}:${figure.documentId}:${figure.revisionId}:${figure.figureId}`
    const occurrence = counts.get(identity) ?? 0
    counts.set(identity, occurrence + 1)
    const key = `${identity}:${occurrence}`
    const old = figures.value.find(item => item.key === key)
    if (old && old.sourceUrl === figure.url && old.sourceExpiry === figure.expiresAt) {
      old.figure = { ...figure, url: old.figure.url, expiresAt: old.figure.expiresAt }
      return old
    }
    controllers.get(key)?.abort()
    controllers.delete(key)
    return { key, figure: { ...figure }, sourceUrl: figure.url, sourceExpiry: figure.expiresAt,
      status: figure.mediaStatus === 'fallback' ? 'failed' : 'loading', hasRetried: false, version: (old?.version ?? 0) + 1 }
  })
  for (const [key, controller] of controllers) {
    if (!figures.value.some(item => item.key === key)) { controller.abort(); controllers.delete(key) }
  }
  for (const item of figures.value) if (figureExpired(item.figure) && !item.hasRetried) void resign(item)
}, { immediate: true, deep: true })

async function resign(item: FigureState) {
  if (disposed || controllers.has(item.key)) return
  if (!item.sourceUrl || item.sourceUrl.startsWith('/media/')) {
    if (item.sourceUrl) { item.figure.url = item.sourceUrl; item.version++; item.status = 'loading' }
    return
  }
  item.hasRetried = true
  item.status = 'resigning'
  const controller = new AbortController()
  controllers.set(item.key, controller)
  try {
    const runId = props.originRunId
    if (!runId) throw new Error('图示缺少关联任务')
    const signature = readFigureSignature(await api.presignKnowledgeFigure(item.figure.figureId, runId, controller.signal))
    if (disposed || controller.signal.aborted || controllers.get(item.key) !== controller) return
    item.figure = { ...item.figure, ...signature, expiresAt: signature.expiresAt }
    item.version += 1
    item.status = 'loading'
  } catch {
    if (!disposed && !controller.signal.aborted && controllers.get(item.key) === controller) {
      item.status = 'failed'
      item.sourceUrl = ''
      item.figure.url = ''
      if (selectedKey.value === item.key) close()
    }
  } finally {
    if (controllers.get(item.key) === controller) controllers.delete(item.key)
  }
}
function imageError(item: FigureState, version: number) {
  if (item.version !== version || item.status === 'resigning' || item.status === 'failed') return
  if (!item.hasRetried && figureExpired(item.figure) && !item.sourceUrl.startsWith('/media/')) void resign(item)
  else {
    item.status = 'failed'
    item.figure.url = ''
  }
}
function imageReady(item: FigureState, version: number) {
  if (item.version === version && item.status === 'loading') item.status = 'ready'
}
function imageVersion(event: Event) { return Number((event.currentTarget as HTMLImageElement).dataset.version) }
function open(item: FigureState) {
  selectedKey.value = item.key
  if (figureExpired(item.figure) && !item.hasRetried) void resign(item)
}
function locations(figure: FigureAsset) {
  if (!figure.revisionId || !props.originRunId || !/^[a-z0-9_-]{1,128}$/i.test(props.originRunId)) return []
  const path = documentHref(figure.documentId, figure.revisionId, figure.page)
  if (!path) return []
  const candidates = figureSources(figure, props.citations ?? [])
  const ref = figure.citation
  const bound = ref && candidates.find(item => citationKey(item) === citationKey(ref))
  return (bound ? [bound] : candidates).map(item => ({
    path: path + '&run_id=' + encodeURIComponent(props.originRunId!) + '&citation_id=' + encodeURIComponent(item.id),
    label: [item.sourceNumber ? '[' + item.sourceNumber + ']' : '', citationPages(item), item.section, item.text.slice(0, 90)].filter(Boolean).join(' · '),
  }))
}
function locate(figure: FigureAsset, index?: number) {
  const choices = locations(figure)
  if (index === undefined && choices.length !== 1) {
    const state = figures.value.find(item => item.figure === figure)
    if (state) open(state)
    return
  }
  const target = choices[index ?? 0]
  if (target) {
    close()
    navigate(target.path)
  }
}
function close() { selectedKey.value = undefined }
window.addEventListener('hashchange', close)
onBeforeUnmount(() => {
  unsubscribe()
  window.removeEventListener('zhanggui:knowledge-changed', clearFigures)
  disposed = true
  for (const controller of controllers.values()) controller.abort()
  controllers.clear()
  window.removeEventListener('hashchange', close)
})
</script>

<template>
  <div v-if="!figures.length && (block.status === 'loading' || block.status === 'fallback')" class="figure-thumbnail media-placeholder" role="status">{{ block.status === 'loading' ? '正在查找手册图示…' : '图示暂不可读取，请查看回答来源。' }}</div>
  <section v-else-if="figures.length" class="figure-evidence" aria-label="原手册图示证据">
    <header class="figure-heading"><strong>手册图示</strong><span>{{ figures.length }} 张 · 点击放大</span></header>
    <div :class="['figure-grid', { single: figures.length === 1 }]">
      <article v-for="item in figures" :key="item.key" class="figure-card">
        <div class="figure-thumbnail" :aria-busy="item.status === 'loading' || item.status === 'resigning'">
          <button v-if="item.status !== 'failed'" type="button" class="figure-open" :aria-label="`放大图 ${(numberOffset ?? 0) + figures.indexOf(item) + 1}：${item.figure.caption}`" @click="open(item)">
            <img v-if="item.figure.url && item.status !== 'resigning'" :key="item.version" :data-version="item.version" :src="item.figure.url" :alt="item.figure.caption" referrerpolicy="no-referrer" :class="{ pending: item.status === 'loading' }" @load="imageReady(item, imageVersion($event))" @error="imageError(item, imageVersion($event))" />
            <span v-if="item.status !== 'ready'" class="figure-loading" role="status">{{ item.status === 'resigning' ? '正在续签图示…' : '正在加载图示…' }}</span>
          </button>
          <div v-else class="figure-fallback" role="status"><span>图示暂不可读取</span><button v-if="item.sourceUrl" type="button" @click="resign(item)">重新读取</button><button v-if="locations(item.figure).length" type="button" @click="locate(item.figure)">定位原手册</button></div>
          <span class="figure-badge">图 {{ (numberOffset ?? 0) + figures.indexOf(item) + 1 }} · P.{{ item.figure.page }}</span>
        </div>
        <div class="figure-info"><strong :title="item.figure.caption">{{ item.figure.caption }}</strong><div class="figure-actions"><button type="button" :disabled="!item.figure.url" @click="open(item)">查看原图</button><button v-if="locations(item.figure).length" type="button" @click="locate(item.figure)">定位手册</button></div></div>
      </article>
    </div>
    <FigureLightboxModal :key="selectedKey" :locations="selected ? locations(selected.figure) : []" :open="!!selected" :figure="selected?.figure ?? null" :status="selected?.status ?? 'ready'" :version="selected?.version ?? 0" @close="close" @locate="selected && locate(selected.figure, $event)" @retry="selected && resign(selected)" @loaded="selected && imageReady(selected, $event)" @failed="selected && imageError(selected, $event)" />
  </section>
</template>

<style scoped>
.figure-evidence { min-width: 0; width: 100%; margin: 12px 0; color: var(--ink-primary); }
.figure-heading { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 8px; margin-bottom: 8px; font-size: 12px; }
.figure-heading strong { font-weight: 500; }
.figure-heading span { color: var(--ink-muted); font-size: 11px; }
.figure-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.figure-grid.single { grid-template-columns: 1fr; }
.figure-card { min-width: 0; overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-surface); transition: border-color 140ms; }
.figure-card:hover { border-color: var(--accent); }
.figure-thumbnail { position: relative; aspect-ratio: 16 / 10; background: var(--bg-subtle); }
.figure-open { display: block; width: 100%; height: 100%; padding: 0; border: 0; background: transparent; color: var(--ink-secondary); cursor: zoom-in; }
.figure-open img { display: block; width: 100%; height: 100%; object-fit: contain; }
.figure-open img.pending { opacity: 0; }
.media-placeholder { display: grid; place-items: center; color: var(--ink-secondary); }
@media (prefers-reduced-motion: no-preference) { .figure-open img { transition: opacity 140ms ease-out; } }
.figure-loading { position: absolute; inset: 0; display: grid; place-items: center; font-size: 11px; padding-top: 24px; }
.figure-badge { position: absolute; top: 6px; left: 6px; padding: 2px 5px; border-radius: 3px; background: var(--color-media-overlay); color: var(--color-media-ink); font: 10px/1.5 var(--font-mono); pointer-events: none; }
.figure-info { padding: 7px 8px; }
.figure-info > strong { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 12px; font-weight: 500; }
.figure-actions { display: flex; justify-content: space-between; gap: 4px; margin-top: 4px; }
.figure-actions button, .figure-fallback button { padding: 2px 0; border: 0; background: transparent; color: var(--accent); font: inherit; font-size: 11px; cursor: pointer; }
.figure-fallback { height: 100%; display: flex; flex-wrap: wrap; align-content: center; justify-content: center; gap: 4px 10px; padding: 28px 6px 6px; box-sizing: border-box; background: repeating-linear-gradient(135deg, var(--bg-subtle) 0 8px, var(--bg-surface) 8px 16px); }
.figure-fallback > span { width: 100%; text-align: center; color: var(--ink-secondary); font-size: 11px; }
button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
