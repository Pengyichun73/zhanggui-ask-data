<script setup lang="ts">
import { answerInput, caseActionsLocked, caseSessionReadOnly, pendingInput } from '../../platform'
import type { Block } from '../../types'

defineProps<{ block: Extract<Block, { type: 'options' }> }>()

function isStale(block: Extract<Block, { type: 'options' }>) {
  return block.target.kind === 'input' ? block.target.interactionId !== pendingInput.value?.id || block.target.interactionVersion !== pendingInput.value?.version : true
}
function select(block: Extract<Block, { type: 'options' }>, id: string, label: string) {
  if (block.target.kind === 'input') void answerInput(pendingInput.value?.source === 'auto' || pendingInput.value?.backend ? id : label, block.target.interactionId, block.target.interactionVersion)
}
</script>

<template>
  <div :class="['options-card', { 'is-stale': isStale(block) }]" :aria-disabled="isStale(block) || caseActionsLocked || caseSessionReadOnly"><p>{{ block.prompt }}</p><div class="inline-actions wrap"><button v-for="option in block.options" :key="option.id" class="button secondary" :disabled="isStale(block) || caseActionsLocked || caseSessionReadOnly" @click="select(block, option.id, option.label)">{{ option.label }}</button><small v-if="isStale(block)" class="muted">本组选项已结束或过期</small></div></div>
</template>
