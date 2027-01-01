<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watchPostEffect } from 'vue'
import { AnimatePresence, m } from 'motion-v'
import { drawerMotion, modalBackdropMotion, modalPanelMotion } from '../../services/motion'

const props = defineProps<{
  open: boolean
  labelledBy: string
  side?: 'left' | 'right'
  busy?: boolean
  wide?: boolean
  size?: 'default' | 'preview' | 'wide' | 'checkout'
}>()
const emit = defineEmits<{ close: []; closed: [] }>()
const dialog = ref<HTMLDialogElement>()
const opener = ref<HTMLElement>()
const panel = computed(() => props.side ? drawerMotion(props.side) : modalPanelMotion())
const backdrop = computed(() => modalBackdropMotion())
watchPostEffect(() => {
  if (!props.open || dialog.value?.open) return
  const active = document.activeElement
  if (active instanceof HTMLElement && !dialog.value?.contains(active)) opener.value = active
  dialog.value?.showModal()
  void nextTick(focusInitial)
})
function finishExit() {
  if (!props.open && dialog.value?.open) {
    dialog.value.close()
    emit('closed')
    void nextTick(restoreFocus)
  }
}
onBeforeUnmount(() => dialog.value?.close())
function dismiss() {
  if (!props.busy && props.open) emit('close')
}
function focusable() {
  return Array.from(dialog.value?.querySelectorAll<HTMLElement>(
    '[autofocus], button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]',
  ) ?? []).filter(element => element.getClientRects().length > 0 && !element.closest('[inert]'))
}
function focusInitial() {
  const current = document.activeElement
  if (current instanceof HTMLElement && dialog.value?.contains(current)) return
  const target = focusable()[0] ?? dialog.value
  if (!target) return
  if (target === dialog.value) target.tabIndex = -1
  target.focus({ preventScroll: true })
}
function restoreFocus() {
  const target = opener.value
  opener.value = undefined
  if (target?.isConnected && target.getClientRects().length && !target.closest('[inert]')) target.focus({ preventScroll: true })
}
function keepFocusInside(event: KeyboardEvent) {
  if (event.key !== 'Tab' || event.defaultPrevented) return
  const controls = focusable()
  const first = controls[0]
  const last = controls.at(-1)
  if (!first || !last) return
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus({ preventScroll: true })
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus({ preventScroll: true })
  }
}
</script>

<template>
  <dialog ref="dialog" class="motion-window" :class="{ wide: wide || size === 'wide', preview: size === 'preview', checkout: size === 'checkout' }" :aria-labelledby="labelledBy" @cancel.prevent="dismiss" @keydown="keepFocusInside">
    <div class="motion-stage" :inert="!open">
      <AnimatePresence @exit-complete="finishExit">
        <m.div v-if="open" key="scrim" class="motion-scrim" :class="side" v-bind="backdrop" @click.self="dismiss">
          <m.div class="motion-content" :class="{ 'is-wide': wide || size === 'wide', 'is-preview': size === 'preview', 'is-checkout': size === 'checkout' }" v-bind="panel">
            <div class="motion-sheet-handle" aria-hidden="true"></div>
            <slot />
          </m.div>
        </m.div>
      </AnimatePresence>
    </div>
  </dialog>
</template>

<style scoped>
.motion-window {
  margin: 0;
  padding: 0;
  border: 0;
  max-width: none;
  max-height: none;
  width: 100%;
  height: 100%;
  color: var(--color-text);
  background: transparent;
}
.motion-window:not([open]) { display: none; }
.motion-window::backdrop { background: transparent; }
.motion-stage { height: 100%; overflow: clip; }
/* 尺寸只作用于本层，快览内的结算或确认弹窗按各自尺寸显示。 */
.motion-content.is-wide { width: min(96vw, 1360px); }
.motion-content.is-checkout { width: min(100%, 860px); }
.motion-content.is-preview {
  width: min(calc(100vw - 64px), 1040px);
  height: min(88dvh, 720px);
  max-height: min(86dvh, 680px);
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  box-shadow: var(--shadow-floating), var(--rim-light);
}
.motion-scrim {
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 16px;
  background: var(--color-scrim);
  backdrop-filter: blur(var(--blur-overlay));
  -webkit-backdrop-filter: blur(var(--blur-overlay));
}
.motion-scrim:is(.left, .right) { padding: 0; align-items: stretch; }
.left { justify-content: flex-start; }
.right { justify-content: flex-end; }
.motion-content {
  width: min(100%, 600px);
  max-height: 100%;
  overflow: auto;
  overscroll-behavior: contain;
  border-radius: var(--radius-panel);
  background: var(--color-overlay-glass);
  backdrop-filter: blur(var(--blur-header));
  -webkit-backdrop-filter: blur(var(--blur-header));
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-floating), var(--rim-light);
}
:is(.left, .right) > .motion-content {
  width: min(100%, 560px);
  border-radius: 0;
  box-shadow: var(--shadow-drawer);
}
.motion-sheet-handle {
  display: none;
}
@media (max-width: 900px) {
  .motion-content.is-preview {
    width: min(94vw, 680px);
    height: auto;
    max-height: 88dvh;
  }
}
@media (max-width: 768px) {
  .motion-scrim,
  .motion-scrim:is(.left, .right) {
    align-items: flex-end;
    justify-content: stretch;
    padding: 0;
    overscroll-behavior: contain;
  }
  .motion-content,
  .motion-content.is-wide,
  .motion-content.is-checkout,
  .motion-content.is-preview,
  :is(.left, .right) > .motion-content {
    width: 100%;
    max-width: 100%;
    height: auto;
    max-height: 92dvh;
    border-radius: 16px 16px 0 0;
    border-bottom: 0;
    padding-bottom: env(safe-area-inset-bottom);
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
  }
  .motion-window.preview .motion-content.is-preview {
    height: 100dvh;
    max-height: 100dvh;
    padding-top: env(safe-area-inset-top, 0px);
    padding-bottom: env(safe-area-inset-bottom, 0px);
    border: 0;
    border-radius: 0;
  }
  .motion-content.is-preview > .motion-sheet-handle { display: none; }
  .motion-sheet-handle {
    display: block;
    width: 38px;
    height: 4px;
    border-radius: 999px;
    background: var(--color-border-strong);
    margin: 10px auto 4px;
    flex-shrink: 0;
  }
}
</style>
