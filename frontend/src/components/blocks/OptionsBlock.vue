<script setup lang="ts">
import { computed } from 'vue'
import { answerInput, caseActionsLocked, caseSessionReadOnly, pendingInput } from '../../platform'
import type { Block } from '../../types'

const props = defineProps<{ block: Extract<Block, { type: 'options' }> }>()

const richMode = computed(() =>
  props.block.options.some(opt => /ORD-|订单|·|已签收|已发货|售后中/.test(opt.label) || opt.label.length > 18),
)

function isStale(block: Extract<Block, { type: 'options' }>) {
  return block.target.kind === 'input' ? block.target.interactionId !== pendingInput.value?.id || block.target.interactionVersion !== pendingInput.value?.version : true
}
function select(block: Extract<Block, { type: 'options' }>, id: string, label: string) {
  if (block.target.kind === 'input') void answerInput(pendingInput.value?.source === 'auto' || pendingInput.value?.backend ? id : label, block.target.interactionId, block.target.interactionVersion)
}
function splitParts(label: string) {
  const parts = label.split(/\s*[·|]\s*/)
  return { title: parts[0] ?? label, meta: parts.slice(1) }
}
</script>

<template>
  <div :class="['options-card', { 'is-stale': isStale(block) }]" :aria-disabled="isStale(block) || caseActionsLocked || caseSessionReadOnly">
    <p>{{ block.prompt }}</p>
    <div v-if="richMode" class="option-card-grid">
      <button
        v-for="option in block.options"
        :key="option.id"
        type="button"
        class="option-pick-card"
        :disabled="isStale(block) || caseActionsLocked || caseSessionReadOnly"
        @click="select(block, option.id, option.label)"
      >
        <span class="option-radio" aria-hidden="true"></span>
        <span class="option-copy">
          <strong>{{ splitParts(option.label).title }}</strong>
          <span v-if="splitParts(option.label).meta.length" class="option-meta">
            <span v-for="(tag, idx) in splitParts(option.label).meta" :key="idx" class="option-meta-chip">{{ tag }}</span>
          </span>
        </span>
      </button>
    </div>
    <div v-else class="inline-actions wrap">
      <button
        v-for="option in block.options"
        :key="option.id"
        class="button secondary"
        :disabled="isStale(block) || caseActionsLocked || caseSessionReadOnly"
        @click="select(block, option.id, option.label)"
      >{{ option.label }}</button>
    </div>
    <small v-if="isStale(block)" class="muted">本组选项已结束或过期</small>
  </div>
</template>

<style scoped>
.option-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 8px;
}
.option-pick-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  text-align: left;
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-text);
  cursor: pointer;
  transition: border-color 0.16s ease, background-color 0.16s ease, box-shadow 0.16s ease;
}
.option-pick-card:hover:not(:disabled) {
  border-color: var(--color-primary);
  background: var(--color-selected);
}
.option-pick-card:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.option-radio {
  width: 14px;
  height: 14px;
  border-radius: 999px;
  border: 2px solid var(--color-border-strong);
  margin-top: 2px;
  flex-shrink: 0;
}
.option-pick-card:hover:not(:disabled) .option-radio {
  border-color: var(--color-primary);
}
.option-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.option-copy strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text);
}
.option-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.option-meta-chip {
  font-size: 11px;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: 4px;
  padding: 1px 6px;
}
</style>
