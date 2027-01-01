<script setup lang="ts">
import { computed } from 'vue'
import type { Citation, Run } from '../types'
import DecisionSummary from './DecisionSummary.vue'

const props = defineProps<{ run?: Run; outputView?: 'structured' | 'compact' | 'deep' }>()
const emit = defineEmits<{ citation: [citation: Citation] }>()

const citations = computed<Citation[]>(() => {
  if (!props.run?.blocks.length) return []
  const originRunId = props.run.source === 'backend' ? props.run.backendRunId : undefined
  return props.run.blocks
    .filter((block): block is Extract<Run['blocks'][number], { type: 'citation' }> => block.type === 'citation')
    .map((block) => ({
      ...block.citation,
      ...(originRunId && !block.citation.originRunId ? { originRunId } : {}),
    }))
})
</script>

<template>
  <DecisionSummary
    v-if="run && (run.decisionSummary || run.evidenceAssessment || run.evidenceAssessments) && !run.readDenied && !run.displayFrozen && ['completed', 'waiting_input'].includes(run.status)"
    :summary="run.decisionSummary"
    :output-view="outputView"
    :evidence-assessment="run.evidenceAssessment"
    :evidence-assessments="run.evidenceAssessments"
    :citations="citations"
    @citation="emit('citation', $event)"
  />
</template>
