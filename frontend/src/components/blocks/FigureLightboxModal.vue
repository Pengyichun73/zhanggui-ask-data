<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue'
import type { FigureAsset } from '../../types'
import type { FigureLoadStatus } from '../../services/figures'
import MotionModal from '../ui/MotionModal.vue'
import Icon from '../Icon.vue'

const props = defineProps<{ open: boolean; figure: FigureAsset | null; status: FigureLoadStatus; version: number }>()
const emit = defineEmits<{ close: []; locate: []; retry: []; loaded: [version: number]; failed: [version: number] }>()
const titleId = useId()
const notice = ref('')
const urlCopied = ref(false)
const zoom = ref(100)
const lastFigure = ref<FigureAsset | null>(props.figure)
let alive = true
let copyTimer: number | undefined
const activeFigure = computed(() => props.figure ?? lastFigure.value)
watch(() => props.figure, value => {
  if (value) {
    lastFigure.value = value
    zoom.value = 100
    notice.value = ''
    urlCopied.value = false
  }
})
onBeforeUnmount(() => { alive = false; if (copyTimer) window.clearTimeout(copyTimer) })
function imageVersion(event: Event) { return Number((event.currentTarget as HTMLImageElement).dataset.version) }
function adjustZoom(delta: number) {
  zoom.value = Math.min(200, Math.max(75, zoom.value + delta))
}
async function copyUrl() {
  const url = activeFigure.value?.url
  if (!url) return
  try {
    await navigator.clipboard.writeText(new URL(url, window.location.origin).href)
    if (alive && activeFigure.value?.url === url) {
      notice.value = '已复制图示链接。'
      urlCopied.value = true
      if (copyTimer) window.clearTimeout(copyTimer)
      copyTimer = window.setTimeout(() => { urlCopied.value = false }, 1800)
    }
  } catch {
    if (alive) notice.value = '复制失败，请从上方地址条手动复制。'
  }
}
</script>

<template>
  <Teleport to="body">
    <MotionModal :open="open && !!activeFigure" wide :labelled-by="titleId" @close="emit('close')">
      <section v-if="activeFigure" class="figure-lightbox-card">
        <header>
          <div>
            <h2 :id="titleId">{{ activeFigure.caption }}</h2>
            <p>{{ activeFigure.documentName || '来源手册（未提供文件名）' }} · 物理第 {{ activeFigure.page }} 页</p>
          </div>
          <div class="lightbox-head-tools">
            <div v-if="status === 'ready'" class="lightbox-zoom" role="group" aria-label="图示缩放">
              <button type="button" aria-label="缩小" :disabled="zoom <= 75" @click="adjustZoom(-25)">−</button>
              <span>{{ zoom }}%</span>
              <button type="button" aria-label="放大" :disabled="zoom >= 200" @click="adjustZoom(25)">+</button>
              <button v-if="zoom !== 100" type="button" aria-label="重置缩放" @click="zoom = 100">重置</button>
            </div>
            <button type="button" class="close" aria-label="关闭原图预览" autofocus @click="emit('close')">×</button>
          </div>
        </header>
        <div class="figure-stage" :aria-busy="status === 'loading' || status === 'resigning'">
          <template v-if="status === 'failed'"><div class="figure-degraded" role="status"><p>图示暂不可读取</p><button type="button" @click="emit('retry')">重新读取</button><button type="button" @click="emit('locate')">定位原手册</button></div></template>
          <p v-else-if="status === 'resigning'" role="status">正在续签图示…</p>
          <template v-else>
            <div class="figure-canvas" :style="{ width: `${zoom}%` }">
              <img :key="version" :data-version="version" :src="activeFigure.url" :alt="activeFigure.caption" referrerpolicy="no-referrer" @load="emit('loaded', imageVersion($event))" @error="emit('failed', imageVersion($event))" />
            </div>
          </template>
        </div>
        <details v-if="status === 'ready'"><summary>查看图示链接</summary><div class="figure-url">{{ activeFigure.url }}</div></details>
        <p class="signature-note">图示仅限具有当前资料读取权限的会话访问。</p>
        <footer>
          <button type="button" :class="['copy-feedback-btn', { 'is-copied': urlCopied }]" :disabled="status !== 'ready'" @click="copyUrl">
            <Icon :name="urlCopied ? 'check' : 'file-text'" :size="13" />
            <span>{{ urlCopied ? '已复制链接' : '复制图示链接' }}</span>
          </button>
          <button type="button" @click="emit('locate')">定位原手册</button>
        </footer>
        <p v-if="notice" class="signature-note" role="status">{{ notice }}</p>
      </section>
    </MotionModal>
  </Teleport>
</template>

<style scoped>
.figure-lightbox-card { box-sizing: border-box; padding: 18px 20px; color: var(--color-text); }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
header > div { min-width: 0; }
.lightbox-head-tools { display: inline-flex; align-items: center; gap: 8px; flex-shrink: 0; }
.lightbox-zoom { display: inline-flex; align-items: center; gap: 4px; padding: 2px 4px; border: 1px solid var(--color-border); border-radius: var(--radius-control); background: var(--color-surface-subtle); }
.lightbox-zoom span { min-width: 42px; text-align: center; font-size: 12px; font-variant-numeric: tabular-nums; color: var(--color-secondary); }
.lightbox-zoom button { padding: 3px 7px; border: 0; background: transparent; color: var(--color-text); }
.lightbox-zoom button:hover:not(:disabled) { background: var(--color-surface); }
h2 { margin: 0; font-size: 16px; overflow-wrap: anywhere; }
header p, .signature-note { margin: 6px 0 10px; color: var(--ink-muted); font-size: 12px; overflow-wrap: anywhere; }
.close { flex-shrink: 0; width: 32px; height: 32px; display: inline-grid; place-items: center; padding: 0; font-size: 20px; line-height: 1; color: var(--color-secondary); }
.figure-stage { display: grid; place-items: center; min-height: 180px; max-height: 60dvh; padding: 12px; border: 1px solid var(--color-border); border-radius: var(--radius-control); background: var(--color-surface-subtle); overflow: auto; }
.figure-canvas { margin: auto; transition: width 160ms var(--ease-micro); }
.figure-stage img { display: block; width: 100%; max-height: 56dvh; object-fit: contain; margin: 0 auto; }
.figure-degraded { width: 100%; padding: 20px; text-align: center; box-sizing: border-box; background: repeating-linear-gradient(135deg, var(--bg-subtle) 0 8px, var(--bg-surface) 8px 16px); }
.figure-degraded p { color: var(--ink-secondary); }
.figure-url { max-height: 72px; overflow: auto; overscroll-behavior: contain; padding: 8px; margin-top: 10px; border: 1px solid var(--border); border-radius: var(--r-md); color: var(--ink-secondary); font: 11px/1.5 var(--font-mono); word-break: break-all; user-select: text; }
footer { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px; }
button { padding: 6px 10px; background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); color: var(--accent); font: inherit; font-size: 12px; cursor: pointer; transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.copy-feedback-btn { display: inline-flex; align-items: center; gap: 5px; }
.copy-feedback-btn.is-copied { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
button:hover, button:focus-visible { border-color: var(--accent); }
button:focus-visible { outline: var(--focus-width) solid var(--focus-color); outline-offset: var(--focus-offset); }
button:disabled { color: var(--ink-muted); cursor: not-allowed; }
</style>
