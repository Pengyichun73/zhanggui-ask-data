<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Block, Citation } from '../../types'
import { citationKey, markerKey, textMarkers, type PositionedCitation, type CitationSegment } from '../../services/citations'
import { parseProseBlocks } from '../../services/prose'
import InlineCitation from './InlineCitation.vue'
import CodeBlock from './CodeBlock.vue'
import { createTextReveal } from '../../services/text-reveal'

const props = defineProps<{ block: Extract<Block, { type: 'text' }>; citations?: Citation[]; textIndex?: number; selectedMarker?: string; selectedCitationId?: string; selectedCitationKey?: string; streaming?: boolean; displayFrozen?: boolean }>()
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
const fullSegments = computed(() => textMarkers(props.block, props.citations ?? [], props.textIndex ?? 0))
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
const proseBlocks = computed(() => parseProseBlocks(segments.value))
function selected(citation: PositionedCitation) {
  if (props.selectedMarker) return markerKey(citation) === props.selectedMarker
  return props.selectedCitationKey ? props.selectedCitationKey === citationKey(citation) : props.selectedCitationId === citation.id
}
</script>

<template>
  <div :class="['answer-text', 'answer-prose', { 'is-streaming-text': streaming && block.deliveryState === 'streaming' && !displayFrozen }]" :aria-busy="streaming && block.deliveryState === 'streaming' && !displayFrozen ? true : undefined">
    <template v-for="item in proseBlocks" :key="item.key">
      <component :is="item.level === 1 ? 'h2' : item.level === 2 ? 'h3' : 'h4'" v-if="item.kind === 'heading'" :class="['prose-heading', `prose-h${item.level}`]">
        <template v-for="tok in item.tokens" :key="tok.key">
          <InlineCitation v-if="tok.kind === 'citation' && tok.segment.citation && tok.segment.number" :citation="tok.segment.citation" :number="tok.segment.number" :selected="selected(tok.segment.citation)" @citation="$emit('citation', $event)" />
          <code v-else-if="tok.kind === 'code'" class="prose-inline-code">{{ tok.text }}</code>
          <strong v-else-if="tok.kind === 'strong'">{{ tok.text }}</strong>
          <template v-else>{{ tok.kind === 'citation' ? tok.segment.text : tok.text }}</template>
        </template>
      </component>
      <CodeBlock v-else-if="item.kind === 'code'" :code="item.code" :language="item.language" />
      <blockquote v-else-if="item.kind === 'blockquote'" class="prose-quote">
        <p v-for="(lineTokens, lineIdx) in item.lines" :key="`${item.key}-${lineIdx}`">
          <template v-for="tok in lineTokens" :key="tok.key">
            <InlineCitation v-if="tok.kind === 'citation' && tok.segment.citation && tok.segment.number" :citation="tok.segment.citation" :number="tok.segment.number" :selected="selected(tok.segment.citation)" @citation="$emit('citation', $event)" />
            <code v-else-if="tok.kind === 'code'" class="prose-inline-code">{{ tok.text }}</code>
            <strong v-else-if="tok.kind === 'strong'">{{ tok.text }}</strong>
            <template v-else>{{ tok.kind === 'citation' ? tok.segment.text : tok.text }}</template>
          </template>
        </p>
      </blockquote>
      <component :is="item.ordered ? 'ol' : 'ul'" v-else-if="item.kind === 'list'" :class="['prose-list', item.ordered ? 'is-ordered' : 'is-unordered']">
        <li v-for="(liTokens, liIdx) in item.items" :key="`${item.key}-${liIdx}`">
          <template v-for="tok in liTokens" :key="tok.key">
            <InlineCitation v-if="tok.kind === 'citation' && tok.segment.citation && tok.segment.number" :citation="tok.segment.citation" :number="tok.segment.number" :selected="selected(tok.segment.citation)" @citation="$emit('citation', $event)" />
            <code v-else-if="tok.kind === 'code'" class="prose-inline-code">{{ tok.text }}</code>
            <strong v-else-if="tok.kind === 'strong'">{{ tok.text }}</strong>
            <template v-else>{{ tok.kind === 'citation' ? tok.segment.text : tok.text }}</template>
          </template>
        </li>
      </component>
      <p v-else class="prose-p">
        <template v-for="tok in item.tokens" :key="tok.key">
          <InlineCitation v-if="tok.kind === 'citation' && tok.segment.citation && tok.segment.number" :citation="tok.segment.citation" :number="tok.segment.number" :selected="selected(tok.segment.citation)" @citation="$emit('citation', $event)" />
          <code v-else-if="tok.kind === 'code'" class="prose-inline-code">{{ tok.text }}</code>
          <strong v-else-if="tok.kind === 'strong'">{{ tok.text }}</strong>
          <template v-else>{{ tok.kind === 'citation' ? tok.segment.text : tok.text }}</template>
        </template>
      </p>
    </template>
  </div>
</template>
