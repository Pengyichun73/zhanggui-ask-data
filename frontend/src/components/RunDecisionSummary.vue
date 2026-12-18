<script setup lang="ts">
import type { Run } from '../types'
import DecisionSummary from './DecisionSummary.vue'

defineProps<{ run?: Run }>()
</script>

<template>
  <DecisionSummary
    v-if="run?.decisionSummary && !run.readDenied && !run.displayFrozen && ['completed', 'waiting_input'].includes(run.status)"
    :summary="run.decisionSummary"
  />
</template>
