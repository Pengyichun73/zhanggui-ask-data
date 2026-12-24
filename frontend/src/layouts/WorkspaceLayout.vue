<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useSlots, watch } from 'vue'
import type { CSSProperties } from 'vue'
import TopNavigation from '../components/workspace/TopNavigation.vue'
import CopilotRail from '../components/workspace/CopilotRail.vue'
import ResizeHandle from '../components/workspace/ResizeHandle.vue'
import { useResizablePanel } from '../composables/useResizablePanel'
import '../workspace.css'

withDefaults(defineProps<{ contentWidth?: 'standard' | 'fluid' }>(), { contentWidth: 'standard' })

const root = ref<HTMLElement>()
const panelElement = ref<HTMLElement>()
const slots = useSlots()
const assistantAvailable = computed(() => !!slots.copilot)
const main = ref<HTMLElement>()
const { mode, width, minimum, maximum, opened, dragging, setOpen, resize, keyboard, resetWidth } = useResizablePanel(root)
const modal = computed(() => assistantAvailable.value && mode.value !== 'docked' && opened.value)
const layoutStyle = computed(() => ({ '--copilot-w': `${width.value}px` }) as CSSProperties)
let trigger: HTMLElement | undefined
function returnFocus() {
  void nextTick(() => {
    const target = trigger?.isConnected && !trigger.closest('[inert]') ? trigger : document.getElementById('catalog-copilot-trigger')
    target?.focus({ preventScroll: true })
  })
}
function close() { setOpen(false); returnFocus() }
function toggle(event: MouseEvent) {
  if (!assistantAvailable.value) return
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
    close()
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
defineExpose({
  revealMain() { if (modal.value) { setOpen(false); void nextTick(() => main.value?.focus({ preventScroll: true })) } },
  revealCopilot() {
    if (!assistantAvailable.value) return
    if (document.activeElement instanceof HTMLElement) trigger = document.activeElement
    setOpen(true)
    void nextTick(() => (panelElement.value?.querySelector<HTMLElement>('textarea:not(:disabled)') ?? panelElement.value?.querySelector<HTMLElement>('button:not(:disabled)'))?.focus({ preventScroll: true }))
  },
})
</script>

<template>
  <div ref="root" :class="['workspace', 'workspace-shell-unified', { 'is-dragging': dragging }]" :style="layoutStyle" @keydown="onKey">
    <button class="workbench-skip" type="button" :inert="modal" @click="main?.focus()">跳至主要内容</button>
    <button :class="['mobile-scrim', { 'is-open': modal }]" type="button" tabindex="-1" aria-label="关闭伴随助手覆层" :hidden="!modal" @click="close"></button>
    <TopNavigation :opened="assistantAvailable && opened" :modal="modal" :assistant-available="false" @toggle="toggle" />
    <div class="workspace-split">
      <div class="workspace-primary-column" :inert="modal">
        <main id="catalog-main" ref="main" class="catalog-canvas" tabindex="-1"><div :class="['canvas-inner', { 'canvas-inner-fluid': contentWidth === 'fluid' }]"><slot /></div></main>
      </div>
      <ResizeHandle v-if="assistantAvailable && mode === 'docked' && opened" :class="['resize-handle-full', { 'is-dragging': dragging }]" :width="width" :minimum="minimum" :maximum="maximum" @resize="resize" @keyboard="keyboard" @reset="resetWidth" />
      <aside v-if="assistantAvailable" id="catalog-copilot" ref="panelElement" :class="['copilot-panel', 'copilot-full-height', { 'is-collapsed': !opened, 'is-mobile-open': modal, 'is-dragging': dragging }]" :inert="mode !== 'docked' && !opened" :role="modal ? 'dialog' : 'complementary'" :aria-modal="modal ? true : undefined" aria-labelledby="catalog-copilot-heading" tabindex="-1">
        <CopilotRail @open="toggle" />
        <div class="copilot-full"><slot name="copilot" :close="close" /></div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.workspace-shell-unified {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
}
.workspace-shell-unified > .workspace-split {
  flex: 1;
  min-height: 0;
}
</style>
