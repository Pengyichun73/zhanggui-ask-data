<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { AnimatePresence, m } from 'motion-v'
import type { Citation } from '../../types'
import { citationPages, citationKey, markerKey } from '../../services/citations'
import { popoverMotion } from '../../services/motion'

const props = defineProps<{ citation: Citation; number: number; selected: boolean }>()
const emit = defineEmits<{ citation: [citation: Citation] }>()
const tooltipId = useId()
const trigger = ref<HTMLButtonElement>()
const popup = ref<HTMLElement>()
const visible = ref(false)
const above = ref(false)
const position = ref<Record<string, string>>({ left: '0px', top: '0px' })
const pages = computed(() => citationPages(props.citation))
const motionPreset = computed(() => popoverMotion(above.value ? 'bottom' : 'top'))
let timer: ReturnType<typeof setTimeout> | undefined
let hovering = false
let focused = false
let dismissed = false

function clearTimer() { clearTimeout(timer) }
function hide() { clearTimer(); visible.value = false }
function place() {
  if (!trigger.value || !popup.value) return
  const anchor = trigger.value.getBoundingClientRect()
  const rect = { height: popup.value.offsetHeight, width: popup.value.offsetWidth }
  const margin = 16
  const below = anchor.bottom + 8
  above.value = below + rect.height > window.innerHeight - margin
  const top = above.value ? anchor.top - rect.height - 8 : below
  const left = Math.max(margin, Math.min(anchor.left, window.innerWidth - rect.width - margin))
  const caretX = Math.max(14, Math.min(rect.width - 14, anchor.left + anchor.width / 2 - left))
  position.value = {
    left: `${left}px`,
    top: `${Math.max(margin, Math.min(top, window.innerHeight - rect.height - margin))}px`,
    '--citation-caret-x': `${caretX}px`,
  }
}
function show() {
  clearTimer()
  if (dismissed) return
  visible.value = true
  void nextTick(place)
}
function leave() {
  clearTimer()
  timer = setTimeout(() => {
    if (!hovering && !focused) { dismissed = false; hide() }
  }, 120)
}
function enter(event: PointerEvent) {
  if (event.pointerType !== 'mouse') return
  hovering = true
  show()
}
function escape(event: KeyboardEvent) {
  if (event.key !== 'Escape' || !visible.value) return
  event.stopPropagation()
  dismissed = true
  hide()
}
function onScroll(event: Event) {
  if (event.target instanceof Node && popup.value?.contains(event.target)) return
  dismissed = true
  hide()
}
function openSource() {
  dismissed = true
  hide()
  trigger.value?.focus({ preventScroll: true })
  emit('citation', props.citation)
}
watch(visible, (open, _, onCleanup) => {
  if (!open) return
  window.addEventListener('resize', place)
  window.addEventListener('scroll', onScroll, true)
  window.addEventListener('keydown', escape, true)
  window.addEventListener('blur', hide)
  onCleanup(() => {
    window.removeEventListener('resize', place)
    window.removeEventListener('scroll', onScroll, true)
    window.removeEventListener('keydown', escape, true)
    window.removeEventListener('blur', hide)
  })
})
watch(() => props.citation, () => { dismissed = false; hovering = false; focused = false; hide() })
onBeforeUnmount(clearTimer)
</script>

<template>
  <span class="inline-citation-wrap">
    <button ref="trigger" type="button" :data-citation-key="citationKey(citation)" :data-marker="markerKey(citation)"
      :class="['inline-citation', { selected }]" :aria-pressed="selected" :aria-label="`查看来源 [${number}]：${citation.title}`" :aria-describedby="visible ? tooltipId : undefined" @pointerenter="enter" @pointerleave="hovering = false; leave()" @focus="focused = true; show()" @blur="focused = false; leave()" @click="openSource">[{{ number }}]</button>
    <Teleport to="body">
      <AnimatePresence>
        <m.div
          v-if="visible"
          key="citation-tooltip"
          v-bind="motionPreset"
          :id="tooltipId"
          :class="['citation-preview', { above }]"
          role="tooltip"
          :style="{ ...position, transformOrigin: above ? 'bottom' : 'top' }"
          @pointerenter="hovering = true; clearTimer()"
          @pointerleave="hovering = false; leave()"
        >
          <div ref="popup" class="citation-preview-inner">
            <div class="citation-preview-head">
              <strong>{{ citation.title }}</strong>
              <span class="citation-page-badge">{{ pages }}</span>
            </div>
            <span v-if="citation.section" class="citation-section">{{ citation.section }}</span>
            <p>{{ citation.text }}</p>
            <small>{{ citation.revisionId ? '已关联处理版本' : '未提供处理版本' }}</small>
          </div>
        </m.div>
      </AnimatePresence>
    </Teleport>
  </span>
</template>
