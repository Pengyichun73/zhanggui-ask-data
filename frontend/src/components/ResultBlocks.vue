<script setup lang="ts">
import { answerInput, copy, download, pendingInput, state } from '../platform'
import type { Block, Citation } from '../types'
import Icon from './Icon.vue'

defineProps<{ blocks: Block[]; selectedCitationId?: string }>()
defineEmits<{ citation: [citation: Citation] }>()
function isStale(block: Extract<Block, { type: 'options' }>) {
  return block.target.kind === 'input' ? block.target.interactionId !== pendingInput.value?.id || block.target.interactionVersion !== pendingInput.value?.version : true
}
function select(block: Extract<Block, { type: 'options' }>, id: string, label: string) {
  if (block.target.kind === 'input') void answerInput(pendingInput.value?.source === 'auto' || pendingInput.value?.backend ? id : label, block.target.interactionId, block.target.interactionVersion)
}
function copyAnswer(blocks: Block[]) {
  const content = blocks.map(block => {
    if (block.type === 'text') return block.text
    if (block.type === 'table') return [block.columns.map(column => column.label).join('\t'), ...block.rows.map(row => block.columns.map(column => row[column.key] ?? '').join('\t'))].join('\n')
    if (block.type === 'citation') return `[来源] ${block.citation.title} / ${block.citation.section}`
    return ''
  }).filter(Boolean).join('\n\n')
  void copy(content)
}
</script>

<template>
  <div class="result-blocks">
    <template v-for="(block, index) in blocks" :key="index">
      <div v-if="block.type === 'text'" class="answer-text">{{ block.text }}</div>
      <div v-else-if="block.type === 'table'" class="table-result">
        <div class="result-label"><span>查询结果</span><span class="badge subtle">{{ block.rowCount === undefined ? '演示数据' : '后端数据' }}</span></div>
        <div class="table-scroll" tabindex="0" role="region" aria-label="查询结果表格，可横向滚动"><table><thead><tr><th v-for="column in block.columns" :key="column.key">{{ column.label }}</th></tr></thead><tbody><tr v-for="(row, rowIndex) in block.rows" :key="rowIndex"><td v-for="column in block.columns" :key="column.key">{{ row[column.key] ?? '—' }}</td></tr><tr v-if="!block.rows.length"><td :colspan="block.columns.length" class="empty-cell">查询完成，没有符合条件的记录。</td></tr></tbody></table></div>
        <p v-if="block.truncated" class="muted small">结果已截断，请收窄问题后重新查询。</p>
      </div>
      <details v-else-if="block.type === 'sql'" class="sql-block"><summary>查看本次 SQL <Icon name="chevron-right" :size="16" /></summary><pre>{{ block.sql }}</pre><button class="text-button" @click="copy(block.sql)">复制 SQL</button></details>
      <button v-else-if="block.type === 'citation'" :class="['citation-card', { selected: selectedCitationId === block.citation.id }]" :aria-pressed="selectedCitationId === block.citation.id" @click="$emit('citation', block.citation)"><span class="citation-number">{{ index }}</span><span><strong>{{ block.citation.title }}</strong><small>{{ block.citation.section }} · 查看来源</small></span><Icon name="chevron-right" :size="18" /></button>
      <div v-else-if="block.type === 'artifact'" class="artifact-card"><span class="file-icon"><Icon name="file-text" :size="24" /></span><span><strong>{{ block.name }}</strong><small>当前原型生成的演示文档</small></span><button class="button secondary" @click="download(block.name, block.content)"><Icon name="download" :size="16" />下载</button></div>
      <div v-else-if="block.type === 'options'" :class="['options-card', { 'is-stale': isStale(block) }]" :aria-disabled="isStale(block)"><p>{{ block.prompt }}</p><div class="inline-actions wrap"><button v-for="option in block.options" :key="option.id" class="button secondary" :disabled="isStale(block)" @click="select(block, option.id, option.label)">{{ option.label }}</button><small v-if="isStale(block)" class="muted">本组选项已结束或过期</small></div></div>
    </template>
    <button v-if="blocks.length && !blocks.every(block => block.type === 'options')" class="text-button copy-answer" @click="copyAnswer(blocks)"><Icon name="file-text" :size="15" />复制完整回答</button>
    <span v-if="state.notice" class="sr-only" aria-live="polite">{{ state.notice }}</span>
  </div>
</template>
