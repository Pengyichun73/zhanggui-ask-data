<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Block, Citation } from '../../types'
import { citationKey, citationSegments, type CitationSegment } from '../../services/citations'
import InlineCitation from './InlineCitation.vue'
import { createTextReveal } from '../../services/text-reveal'

const props = defineProps<{ block: Extract<Block, { type: 'text' }>; citations?: Citation[]; selectedCitationId?: string; selectedCitationKey?: string; streaming?: boolean; displayFrozen?: boolean }>()
defineEmits<{ citation: [citation: Citation] }>()
const visibleText = ref('')
const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
const reducedMotion = ref(reducedMotionQuery.matches)
const hidden = ref(document.hidden)
const reveal = createTextReveal(text => { visibleText.value = text })
const motionChanged = () => { reducedMotion.value = reducedMotionQuery.matches }
const visibilityChanged = () => { hidden.value = document.hidden }
reducedMotionQuery.addEventListener('change', motionChanged)
document.addEventListener('visibilitychange', visibilityChanged)
watch(() => [props.block.text, props.block.deliveryState, props.streaming, props.displayFrozen, reducedMotion.value, hidden.value] as const,
  () => {
    const motion = !reducedMotion.value && !hidden.value
    reveal.push(props.block.text, !!props.streaming && props.block.deliveryState === 'streaming' && motion,
      !!props.displayFrozen, motion && (!props.streaming || props.block.deliveryState === 'completed'))
  },
  { immediate: true, flush: 'sync' })
onBeforeUnmount(() => {
  reveal.dispose()
  reducedMotionQuery.removeEventListener('change', motionChanged)
  document.removeEventListener('visibilitychange', visibilityChanged)
})
const fullSegments = computed(() => citationSegments(props.block.text, props.block.citations, props.citations ?? []))
const segments = computed(() => {
  if (visibleText.value === props.block.text) return fullSegments.value
  const visible: CitationSegment[] = []
  for (const segment of fullSegments.value) {
    if (segment.offset >= visibleText.value.length) break
    const length = Math.min(segment.text.length, visibleText.value.length - segment.offset)
    visible.push(length === segment.text.length ? segment : { text: segment.text.slice(0, length), offset: segment.offset })
  }
  return visible
})
function selected(citation: Citation) {
  return props.selectedCitationKey ? props.selectedCitationKey === citationKey(citation) : props.selectedCitationId === citation.id
}
</script>

<template>
  <div :class="['answer-text', { 'is-streaming-text': streaming && block.deliveryState === 'streaming' && !displayFrozen }]" :aria-busy="streaming && block.deliveryState === 'streaming' && !displayFrozen ? true : undefined"><template v-for="segment in segments" :key="segment.offset"><InlineCitation v-if="segment.citation && segment.number" :citation="segment.citation" :number="segment.number" :selected="selected(segment.citation)" @citation="$emit('citation', $event)" /><template v-else>{{ segment.text }}</template></template></div>
</template>
