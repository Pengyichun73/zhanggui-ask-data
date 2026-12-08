<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { CSSProperties } from 'vue'
import TopNavigation from '../components/workspace/TopNavigation.vue'
import CopilotPanel from '../components/workspace/CopilotPanel.vue'
import CopilotRail from '../components/workspace/CopilotRail.vue'
import ResizeHandle from '../components/workspace/ResizeHandle.vue'
import { useResizablePanel } from '../composables/useResizablePanel'
import '../workspace.css'

const root = ref<HTMLElement>()
const panelElement = ref<HTMLElement>()
const panel = ref<InstanceType<typeof CopilotPanel>>()
const main = ref<HTMLElement>()
const { mode, width, minimum, maximum, opened, dragging, setOpen, resize, keyboard, resetWidth } = useResizablePanel(root)
const modal = computed(() => mode.value !== 'docked' && opened.value)
const layoutStyle = computed(() => ({ '--copilot-width': `${width.value}px`, '--catalog-side-width': mode.value === 'docked' ? `${opened.value ? width.value : 48}px` : '0px' }) as CSSProperties)
let trigger: HTMLElement | undefined
function returnFocus() {
  void nextTick(() => {
    const target = trigger?.isConnected && !trigger.closest('[inert]') ? trigger : document.getElementById('catalog-copilot-trigger')
    target?.focus({ preventScroll: true })
  })
}
function close() { setOpen(false); returnFocus() }
function toggle(event: MouseEvent) {
  if (opened.value) { close(); return }
  if (event.currentTarget instanceof HTMLElement) trigger = event.currentTarget
  setOpen(true)
  void nextTick(() => panelElement.value?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus({ preventScroll: true }))
}
function onKey(event: KeyboardEvent) {
  if (!opened.value || !panelElement.value?.contains(event.target as Node)) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    if (!panel.value?.backFromSource()) close()
    return
  }
  if (event.key !== 'Tab' || !modal.value) return
  const controls = Array.from(panelElement.value.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],textarea:not(:disabled),input:not(:disabled),[tabindex="0"]')).filter(element => element.getClientRects().length > 0)
  const first = controls[0]
  const last = controls.at(-1)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === panelElement.value)) { event.preventDefault(); last?.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
}
watch(modal, (value, _, onCleanup) => {
  if (!value) return
  const previous = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  onCleanup(() => { document.body.style.overflow = previous })
})
watch(mode, (value, previous) => {
  if (previous === 'docked' && value !== 'docked' && panelElement.value?.contains(document.activeElement)) returnFocus()
})
onBeforeUnmount(() => { trigger = undefined })
defineExpose({ revealMain() { if (modal.value) { setOpen(false); void nextTick(() => main.value?.focus({ preventScroll: true })) } } })
</script>

<template>
  <div ref="root" :class="['m1-workspace', `catalog-mode-${mode}`, { 'is-resizing': dragging }]" :style="layoutStyle" @keydown="onKey">
    <button class="catalog-skip" type="button" :inert="modal" @click="main?.focus()">跳至商品布局</button>
    <TopNavigation :opened="opened" :modal="modal" @toggle="toggle" />
    <div class="catalog-body">
      <main id="catalog-main" ref="main" class="catalog-main" tabindex="-1" :inert="modal"><slot /></main>
      <CopilotRail v-if="mode === 'docked' && !opened" @open="toggle" />
      <Transition name="catalog-scrim"><button v-if="modal" type="button" class="catalog-scrim" tabindex="-1" aria-label="关闭伴随助手覆层" @click="close"></button></Transition>
      <Transition name="catalog-panel"><aside v-if="opened" id="catalog-copilot" ref="panelElement" class="catalog-copilot" :role="modal ? 'dialog' : 'complementary'" :aria-modal="modal ? true : undefined" aria-labelledby="catalog-copilot-heading" tabindex="-1"><ResizeHandle v-if="mode === 'docked'" :width="width" :minimum="minimum" :maximum="maximum" @resize="resize" @keyboard="keyboard" @reset="resetWidth" /><slot name="copilot" :close="close"><CopilotPanel ref="panel" @close="close" /></slot></aside></Transition>
    </div>
  </div>
</template>
