<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import type { FigureAsset } from '../../types'
import type { FigureLoadStatus } from '../../services/figures'

const props = defineProps<{ figure: FigureAsset; status: FigureLoadStatus; version: number }>()
const emit = defineEmits<{ close: []; locate: []; retry: []; loaded: [version: number]; failed: [version: number] }>()
const dialog = ref<HTMLDialogElement>()
const titleId = useId()
const notice = ref('')
let previousFocus: HTMLElement | null = null
let locks: { element: HTMLElement; overflow: string }[] = []
let alive = true
watch(() => props.figure.url, () => { notice.value = '' })
onMounted(() => {
  previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  locks = [document.body, ...document.querySelectorAll<HTMLElement>('#main-content, .workspace-main, .copilot-messages')]
    .map(element => ({ element, overflow: element.style.overflow }))
  for (const lock of locks) lock.element.style.overflow = 'hidden'
  dialog.value?.showModal()
})
onBeforeUnmount(() => {
  alive = false
  dialog.value?.close()
  for (const lock of locks) lock.element.style.overflow = lock.overflow
  void nextTick(() => { if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true }) })
})
function backdrop(event: MouseEvent) {
  if (event.target !== dialog.value) return
  const rect = dialog.value.getBoundingClientRect()
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) emit('close')
}
function imageVersion(event: Event) { return Number((event.currentTarget as HTMLImageElement).dataset.version) }
function trapFocus(event: KeyboardEvent) {
  if (event.key !== 'Tab' || !dialog.value) return
  const targets = [...dialog.value.querySelectorAll<HTMLElement>('button:not(:disabled), [href], [tabindex="0"]')]
    .filter(element => element.getClientRects().length > 0)
  const first = targets[0]
  const last = targets[targets.length - 1]
  if (!first || !last) { event.preventDefault(); dialog.value.focus(); return }
  if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.value)) {
    event.preventDefault(); last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault(); first.focus()
  }
}
async function copyUrl() {
  const url = props.figure.url
  try {
    await navigator.clipboard.writeText(new URL(url, window.location.origin).href)
    if (alive && props.figure.url === url) notice.value = '已复制图示链接。'
  } catch {
    if (alive) notice.value = '复制失败，请从上方地址条手动复制。'
  }
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="figure-lightbox" :aria-labelledby="titleId" @cancel.prevent="emit('close')" @click="backdrop" @keydown="trapFocus">
      <header><div><h2 :id="titleId">{{ figure.caption }}</h2><p>{{ figure.documentName || '来源手册（未提供文件名）' }} · 物理第 {{ figure.page }} 页</p></div><button type="button" class="close" aria-label="关闭原图预览" autofocus @click="emit('close')">×</button></header>
      <div class="figure-stage" :aria-busy="status === 'loading' || status === 'resigning'">
        <template v-if="status === 'failed'"><div class="figure-degraded" role="status"><p>图示暂不可读取</p><button type="button" @click="emit('retry')">重新读取</button><button type="button" @click="emit('locate')">定位原手册</button></div></template>
        <p v-else-if="status === 'resigning'" role="status">正在续签图示…</p>
        <template v-else><img :key="version" :data-version="version" :src="figure.url" :alt="figure.caption" referrerpolicy="no-referrer" @load="emit('loaded', imageVersion($event))" @error="emit('failed', imageVersion($event))" /></template>
      </div>
      <details v-if="status === 'ready'"><summary>查看图示链接</summary><div class="figure-url">{{ figure.url }}</div></details>
      <p class="signature-note">图示仅限具有当前资料读取权限的会话访问。</p>
      <footer><button type="button" :disabled="status !== 'ready'" @click="copyUrl">复制图示链接</button><button type="button" @click="emit('locate')">定位原手册</button></footer>
      <p v-if="notice" class="signature-note" role="status">{{ notice }}</p>
    </dialog>
  </Teleport>
</template>

<style scoped>
.figure-lightbox { box-sizing: border-box; width: min(760px, 94vw); max-width: 94vw; max-height: 90vh; padding: 16px; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-surface); color: var(--ink-primary); }
.figure-lightbox::backdrop { background: var(--color-media-overlay); }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
header > div { min-width: 0; }
h2 { margin: 0; font-size: 16px; overflow-wrap: anywhere; }
header p, .signature-note { margin: 6px 0 10px; color: var(--ink-muted); font-size: 12px; overflow-wrap: anywhere; }
.close { flex-shrink: 0; font-size: 22px; line-height: 1; }
.figure-stage { display: grid; place-items: center; min-height: 100px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); overflow: hidden; }
.figure-stage img { display: block; max-width: 100%; max-height: 54vh; object-fit: contain; }
.figure-degraded { width: 100%; padding: 20px; text-align: center; box-sizing: border-box; background: repeating-linear-gradient(135deg, var(--bg-subtle) 0 8px, var(--bg-surface) 8px 16px); }
.figure-degraded p { color: var(--ink-secondary); }
.figure-url { max-height: 72px; overflow: auto; overscroll-behavior: contain; padding: 8px; margin-top: 10px; border: 1px solid var(--border); border-radius: var(--r-md); color: var(--ink-secondary); font: 11px/1.5 var(--font-mono); word-break: break-all; user-select: text; }
footer { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px; }
button { padding: 6px 10px; background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); color: var(--accent); font: inherit; font-size: 12px; cursor: pointer; transition: border-color 140ms; }
button:hover, button:focus-visible { border-color: var(--accent); }
button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
button:disabled { color: var(--ink-muted); cursor: not-allowed; }
</style>
