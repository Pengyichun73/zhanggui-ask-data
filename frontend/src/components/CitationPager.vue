<script setup lang="ts">
import { computed } from 'vue'
import type { Block, Citation } from '../types'
import { citationKey } from '../services/citations'

const props = defineProps<{ blocks: Block[]; current: Citation }>()
const emit = defineEmits<{ select: [citation: Citation] }>()
const citations = computed(() => {
  const unique = new Map<string, Citation>()
  for (const block of props.blocks) {
    if (block.type !== 'citation') continue
    const key = citationKey(block.citation)
    if (!unique.has(key)) unique.set(key, block.citation)
  }
  return Array.from(unique.values())
})
const position = computed(() => citations.value.findIndex(item => citationKey(item) === citationKey(props.current)))
function move(delta: number) {
  const target = citations.value[position.value + delta]
  if (target) emit('select', { ...target, originRunId: props.current.originRunId })
}
</script>

<template>
  <nav v-if="citations.length > 1 && position >= 0" class="source-steps" aria-label="本次答复引用">
    <button type="button" class="quiet" :aria-disabled="position === 0" @click="move(-1)">上一条引用</button>
    <span role="status">{{ position + 1 }} / {{ citations.length }}</span>
    <button type="button" class="quiet" :aria-disabled="position === citations.length - 1" @click="move(1)">下一条引用</button>
  </nav>
</template>

<style scoped>
.source-steps { display: flex; justify-content: space-between; align-items: center; padding-inline: 12px; border-bottom: 1px solid var(--color-border); }
.source-steps button { min-height: 40px; }
.source-steps [aria-disabled="true"] { color: var(--color-muted); cursor: default; }
</style>
