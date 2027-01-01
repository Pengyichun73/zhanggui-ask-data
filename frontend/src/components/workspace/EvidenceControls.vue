<script setup lang="ts">
import type { CanvasMark } from '../../services/evidence'

withDefaults(defineProps<{
  zoom?: number
  min?: number
  max?: number
  marks?: CanvasMark[]
  hit?: number
}>(), { min: 75, max: 300, hit: 0 })
defineEmits<{ zoom: [value: number]; select: [index: number] }>()
</script>

<template>
  <div class="evidence-controls" role="group" aria-label="查看原图">
    <template v-if="zoom !== undefined">
      <button type="button" :disabled="zoom <= min" aria-label="缩小" @click="$emit('zoom', Math.max(min, zoom - 25))">−</button>
      <button type="button" title="复位至 100%" aria-label="复位至百分之百" @click="$emit('zoom', 100)">{{ zoom }}%</button>
      <button type="button" :disabled="zoom >= max" aria-label="放大" @click="$emit('zoom', Math.min(max, zoom + 25))">+</button>
    </template>
    <template v-if="marks?.length">
      <button type="button" :disabled="!hit" @click="$emit('select', hit - 1)">上一处</button>
      <span aria-live="polite">{{ hit + 1 }} / {{ marks.length }}</span>
      <button type="button" :disabled="hit + 1 >= marks.length" @click="$emit('select', hit + 1)">下一处</button>
      <span class="hit-text" aria-live="polite">{{ marks[hit]?.text || marks[hit]?.label }}</span>
    </template>
  </div>
</template>

<style scoped>
.evidence-controls { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 5px; min-width: 0; color: var(--color-text); font-size: 13px; }
button { min-height: 30px; min-width: 30px; cursor: pointer; padding: 3px 7px; font: inherit; color: var(--color-primary); background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 6px; }
button:disabled { opacity: .5; cursor: default; }
button:focus-visible { outline: 2px solid var(--color-primary); }
.hit-text { flex: 1 1 100%; min-width: 0; padding: 3px 8px; max-height: 12dvh; overflow: auto; line-height: 1.5; overflow-wrap: anywhere; }
@media (pointer: coarse), (max-width: 768px) { button { min-width: 44px; min-height: 44px; } }
</style>
