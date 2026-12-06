<script setup lang="ts">
import { computed } from 'vue'
import type { Block, Citation } from '../../types'
import { citationKey, citationSegments } from '../../services/citations'
import InlineCitation from './InlineCitation.vue'

const props = defineProps<{ block: Extract<Block, { type: 'text' }>; citations?: Citation[]; selectedCitationId?: string; selectedCitationKey?: string }>()
defineEmits<{ citation: [citation: Citation] }>()
const segments = computed(() => citationSegments(props.block.text, props.block.citations, props.citations ?? []))
function selected(citation: Citation) {
  return props.selectedCitationKey ? props.selectedCitationKey === citationKey(citation) : props.selectedCitationId === citation.id
}
</script>

<template>
  <div class="answer-text"><template v-for="segment in segments" :key="segment.offset"><InlineCitation v-if="segment.citation && segment.number" :citation="segment.citation" :number="segment.number" :selected="selected(segment.citation)" @citation="$emit('citation', $event)" /><template v-else>{{ segment.text }}</template></template></div>
</template>
