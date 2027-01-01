<script setup lang="ts">
import { computed, ref } from 'vue'
import { pageMarks, type CanvasMark } from '../../services/evidence'

const props = defineProps<{
  src: string
  alt: string
  page: number
  marks?: CanvasMark[]
  active?: number
  hiddenMarks?: boolean
  related?: boolean
  fit?: boolean
  version?: number
}>()
defineEmits<{ loaded: [event: Event]; failed: [event: Event] }>()
const image = ref<HTMLImageElement>()
const visible = computed(() => props.hiddenMarks ? [] : pageMarks(props.marks, props.page))
function position([left, top, right, bottom]: CanvasMark['bbox']) {
  return {
    left: left * 100 + '%', top: top * 100 + '%',
    width: (right - left) * 100 + '%', height: (bottom - top) * 100 + '%',
  }
}
defineExpose({ image })
</script>

<template>
  <span :class="['evidence-image', { fit }]">
    <img ref="image" :key="src" :data-version="version" :src="src" :alt="alt" draggable="false" referrerpolicy="no-referrer"
      @load="$emit('loaded', $event)" @error="$emit('failed', $event)" />
    <span v-for="(mark, index) in visible" :key="index" :style="position(mark.bbox)"
      :class="['evidence-bbox', { related, current: index === active }]" :data-hit="index" aria-hidden="true">
      <span :class="{ below: mark.bbox[1] < 0.07 }">{{ mark.label || '#' + (index + 1) }}</span>
    </span>
  </span>
</template>

<style scoped>
.evidence-image { position: relative; display: block; width: 100%; line-height: 0; }
.evidence-image img { display: block; width: 100%; height: auto; user-select: none; border: 0; padding: 0; }
.evidence-image.fit { width: max-content; }
.fit img { width: auto; max-width: 90vw; max-height: 74dvh; }
.evidence-bbox { position: absolute; pointer-events: none; outline: 2px solid var(--color-warning); background: color-mix(in srgb, var(--color-warning) 15%, transparent); }
.evidence-bbox.related { outline-style: dashed; }
.evidence-bbox.current { outline-width: 3px; background: color-mix(in srgb, var(--color-warning) 30%, transparent); }
.evidence-bbox > span { position: absolute; bottom: 100%; left: 0; font: 600 12px/1.5 var(--font-mono); background: var(--color-warning); color: var(--color-warning-bg); padding: 0 4px; white-space: nowrap; border-radius: 3px; }
.evidence-bbox > .below { bottom: auto; top: 100%; }
</style>
