<script setup lang="ts">
import { computed } from 'vue'
import type { Block } from '../../types'

const props = defineProps<{ selectedRow?: number; block: Extract<Block, { type: 'table' }> }>()
const numeric = computed(() => new Set(props.block.dataset?.columns
  .filter(column => column.dataType !== 'category').map(column => column.key)))
function cell(block: Extract<Block, { type: 'table' }>, rowIndex: number, key: string): string {
  if (block.dataset) return block.dataset.rows[rowIndex]?.[key] === null ? '—（未返回）' : block.dataset.rows[rowIndex]?.[key] ?? '—'
  return block.rows[rowIndex]?.[key] ?? '—'
}
</script>

<template>
  <div class="table-result">
    <div class="result-label"><span>明细数据（{{ block.rows.length }} 行）</span><span class="badge subtle">{{ block.rowCount === undefined ? '演示数据' : '后端数据' }}</span></div>
    <div class="table-scroll bi-sticky-table" tabindex="0" role="region" aria-label="查询结果表格，可横向与纵向滚动">
      <table>
        <thead>
          <tr>
            <th v-for="column in block.columns" :key="column.key" scope="col" :class="{ numeric: numeric.has(column.key) }">{{ column.label }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(_, rowIndex) in block.rows" :key="rowIndex" :aria-current="rowIndex === selectedRow ? true : undefined">
            <td v-for="column in block.columns" :key="column.key" :class="{ numeric: numeric.has(column.key) }">
              {{ cell(block, rowIndex, column.key) }}
            </td>
          </tr>
          <tr v-if="!block.rows.length"><td :colspan="block.columns.length" class="empty-cell">查询完成，没有符合条件的记录。</td></tr>
        </tbody>
      </table>
    </div>
    <p v-if="block.truncated" class="muted small">结果已截断，请收窄问题后重新查询。</p>
  </div>
</template>

<style scoped>
tr[aria-current="true"] td { background: var(--color-selected); box-shadow: inset 0 -2px var(--color-primary); }
.bi-sticky-table { max-height: 360px; overflow: auto; border: 1px solid var(--color-border); border-radius: 8px; }
</style>
