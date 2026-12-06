<script setup lang="ts">
import type { Block } from '../../types'

defineProps<{ block: Extract<Block, { type: 'table' }> }>()
function cell(block: Extract<Block, { type: 'table' }>, rowIndex: number, key: string): string {
  if (block.dataset) return block.dataset.rows[rowIndex]?.[key] === null ? '—（未返回）' : block.dataset.rows[rowIndex]?.[key] ?? '—'
  return block.rows[rowIndex]?.[key] ?? '—'
}
</script>

<template>
  <div class="table-result">
    <div class="result-label"><span>查询结果</span><span class="badge subtle">{{ block.rowCount === undefined ? '演示数据' : '后端数据' }}</span></div>
    <div class="table-scroll" tabindex="0" role="region" aria-label="查询结果表格，可横向滚动"><table><thead><tr><th v-for="column in block.columns" :key="column.key">{{ column.label }}</th></tr></thead><tbody><tr v-for="(_, rowIndex) in block.rows" :key="rowIndex"><td v-for="column in block.columns" :key="column.key">{{ cell(block, rowIndex, column.key) }}</td></tr><tr v-if="!block.rows.length"><td :colspan="block.columns.length" class="empty-cell">查询完成，没有符合条件的记录。</td></tr></tbody></table></div>
    <p v-if="block.truncated" class="muted small">结果已截断，请收窄问题后重新查询。</p>
  </div>
</template>
