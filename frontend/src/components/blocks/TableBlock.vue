<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { compareMagnitude, magnitude } from '../../services/analytics-order'
import { analyticsCsv } from '../../services/analytics-export'
import { prefersReducedMotion } from '../../services/motion'
import type { Block } from '../../types'

const props = defineProps<{ selectedRow?: number; highlightKey?: number; block: Extract<Block, { type: 'table' }> }>()

const filterQuery = ref('')
const sortKey = ref<string | null>(null)
const sortDir = ref<'desc' | 'asc' | null>(null)
const copiedMd = ref(false)
const tableNotice = ref('')
const collator = new Intl.Collator('zh-CN', { numeric: true })

function resetView() {
  filterQuery.value = ''
  sortKey.value = null
  sortDir.value = null
  tableNotice.value = ''
  copiedMd.value = false
}
watch(() => props.block.dataset ?? props.block.rows, resetView)
watch([filterQuery, sortKey, sortDir], () => { copiedMd.value = false; tableNotice.value = '' }, { flush: 'sync' })
const pulsingRow = ref<number>()
let selectionFrame = 0
let pulseTimer: ReturnType<typeof setTimeout> | undefined
let copyTimer: ReturnType<typeof setTimeout> | undefined

watch(
  [() => props.selectedRow, () => props.highlightKey],
  ([row]) => {
    cancelAnimationFrame(selectionFrame)
    if (pulseTimer) clearTimeout(pulseTimer)
    if (row === undefined) {
      pulsingRow.value = undefined
      return
    }
    if (filterQuery.value && !displayRows.value.includes(row)) {
      filterQuery.value = ''
      tableNotice.value = '已清除明细筛选，定位到图表所选行。'
    }
    pulsingRow.value = undefined
    if (prefersReducedMotion()) return
    selectionFrame = requestAnimationFrame(() => {
      if (props.selectedRow !== row) return
      pulsingRow.value = row
      pulseTimer = setTimeout(() => {
        pulsingRow.value = undefined
      }, 1250)
    })
  },
)

onBeforeUnmount(() => {
  cancelAnimationFrame(selectionFrame)
  if (pulseTimer) clearTimeout(pulseTimer)
  if (copyTimer) clearTimeout(copyTimer)
})

const numeric = computed(() => new Set(props.block.dataset?.columns
  .filter(column => column.dataType !== 'category').map(column => column.key)))

function cell(rowIndex: number, key: string): string {
  if (props.block.dataset) return props.block.dataset.rows[rowIndex]?.[key] === null ? '—（未返回）' : props.block.dataset.rows[rowIndex]?.[key] ?? '—'
  return props.block.rows[rowIndex]?.[key] ?? '—'
}

function rawNumeric(rowIndex: number, key: string): number | null {
  if (!numeric.value.has(key)) return null
  const val = props.block.dataset ? props.block.dataset.rows[rowIndex]?.[key] : props.block.rows[rowIndex]?.[key]
  if (val === null || val === undefined || val === '') return null
  const num = Number(val)
  return Number.isFinite(num) ? num : null
}

const maxByColumn = computed(() => {
  const map = new Map<string, number>()
  for (const col of props.block.columns) {
    if (!numeric.value.has(col.key)) continue
    let max = 0
    for (let i = 0; i < props.block.rows.length; i++) {
      const n = rawNumeric(i, col.key)
      if (n !== null && n > max) max = n
    }
    if (max > 0) map.set(col.key, max)
  }
  return map
})

function barStyle(rowIndex: number, key: string) {
  const max = maxByColumn.value.get(key)
  if (!max) return undefined
  const n = rawNumeric(rowIndex, key)
  if (n === null || n <= 0) return undefined
  const pct = Math.min(100, Math.max(2, (n / max) * 100))
  return {
    backgroundImage: `linear-gradient(90deg, color-mix(in srgb, var(--color-primary) 11%, transparent) ${pct}%, transparent ${pct}%)`,
  }
}

function sourceValue(index: number, key: string) {
  return props.block.dataset ? props.block.dataset.rows[index]?.[key] : props.block.rows[index]?.[key]
}

const displayRows = computed(() => {
  const q = filterQuery.value.trim().toLowerCase()
  const indices = props.block.rows.map((_, index) => index)
  const filtered = q
    ? indices.filter(i => props.block.columns.some(col => sourceValue(i, col.key)?.toLowerCase().includes(q)))
    : indices
  const key = sortKey.value
  if (!key || !sortDir.value) return filtered
  const direction = sortDir.value === 'asc' ? 1 : -1
  const isNumeric = numeric.value.has(key)
  const values = filtered.map(index => {
    const raw = sourceValue(index, key)
    return { index, raw, number: isNumeric && raw ? magnitude(raw) : null }
  })
  return values.sort((a, b) => {
    const missingA = a.raw == null || a.raw === ''
    const missingB = b.raw == null || b.raw === ''
    if (missingA || missingB) return Number(missingA) - Number(missingB)
    const diff = a.number && b.number
      ? compareMagnitude(a.number, b.number) : collator.compare(a.raw!, b.raw!)
    return direction * diff || a.index - b.index
  }).map(row => row.index)
})

function toggleSort(key: string) {
  if (sortKey.value !== key) {
    sortKey.value = key
    sortDir.value = 'desc'
  } else if (sortDir.value === 'desc') {
    sortDir.value = 'asc'
  } else {
    sortKey.value = null
    sortDir.value = null
  }
}

function sortIndicator(key: string) {
  if (sortKey.value !== key) return '↕'
  return sortDir.value === 'desc' ? '↓' : '↑'
}

async function copyMarkdown() {
  const header = `| ${props.block.columns.map(c => c.label).join(' | ')} |`
  const sep = `| ${props.block.columns.map(() => '---').join(' | ')} |`
  const body = displayRows.value.map(idx => `| ${props.block.columns.map(c => cell(idx, c.key).replace(/\|/g, '\\|')).join(' | ')} |`)
  try {
    await navigator.clipboard.writeText([header, sep, ...body].join('\n'))
    copiedMd.value = true
    if (copyTimer) clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copiedMd.value = false }, 1800)
  } catch { copiedMd.value = false; tableNotice.value = '未能复制，请核对浏览器剪贴板权限。' }
}

function exportCsv() {
  const { dataset, columns, rows } = props.block
  const csv = dataset
    ? analyticsCsv({ ...dataset, rows: displayRows.value.map(index => dataset.rows[index]!) })
    : '\uFEFF' + [columns.map(c => c.label), ...displayRows.value.map(i => columns.map(c => rows[i]?.[c.key] ?? ''))]
      .map(row => row.map(value => value ? '"\'' + value.replace(/"/g, '""') + '"' : '""').join(',')).join('\r\n') + '\r\n'
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'table-data.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<template>
  <div class="table-result">
    <div class="result-label table-toolbar-row">
      <div class="table-toolbar-left">
        <span>明细数据（{{ displayRows.length }} / {{ block.rows.length }} 行）</span>
        <span class="badge subtle">{{ sortKey ? '仅对已返回行排序' : '原始顺序' }}</span>
        <button v-if="sortKey || filterQuery" type="button" class="table-tool-btn" @click="resetView">恢复原表</button>
      </div>
      <div class="table-toolbar-right">
        <input
          v-model="filterQuery"
          type="search"
          class="table-filter-input"
          placeholder="筛选关键字…"
          aria-label="筛选表格关键字"
        />
        <button type="button" class="table-tool-btn" :disabled="!displayRows.length" @click="copyMarkdown">{{ copiedMd ? '已复制 MD' : '复制 Markdown' }}</button>
        <button type="button" class="table-tool-btn" :disabled="!displayRows.length" @click="exportCsv">导出当前表格 CSV</button>
      </div>
    </div>
    <p v-if="tableNotice" role="status" class="muted small">{{ tableNotice }}</p>
    <div class="table-scroll bi-sticky-table" tabindex="0" role="region" aria-label="查询结果表格，可横向与纵向滚动">
      <table>
        <thead>
          <tr>
            <th
              v-for="column in block.columns"
              :key="column.key"
              scope="col"
              :class="['sortable-th', { numeric: numeric.has(column.key), 'is-sorted': sortKey === column.key }]"
              :aria-sort="sortKey === column.key ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'"
            >
              <button class="sort-button" type="button" @click="toggleSort(column.key)">
                {{ column.label }} <span class="sort-arrow" aria-hidden="true">{{ sortIndicator(column.key) }}</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="origIndex in displayRows" :key="origIndex" :aria-current="origIndex === selectedRow ? true : undefined" :class="{ 'is-pulse-highlight': origIndex === pulsingRow }">
            <td
              v-for="column in block.columns"
              :key="column.key"
              :class="{ numeric: numeric.has(column.key) }"
              :style="barStyle(origIndex, column.key)"
              :title="cell(origIndex, column.key).length > 24 ? cell(origIndex, column.key) : undefined"
            >
              {{ cell(origIndex, column.key) }}
            </td>
          </tr>
          <tr v-if="!displayRows.length"><td :colspan="block.columns.length" class="empty-cell">{{ filterQuery ? '没有匹配该关键字的数据行。' : '查询完成，没有符合条件的记录。' }}</td></tr>
        </tbody>
      </table>
    </div>
    <p v-if="block.truncated" class="muted small">结果已截断，请收窄问题后重新查询。</p>
  </div>
</template>

<style scoped>
.table-result, .table-toolbar-right { min-width: 0; max-width: 100%; }
.bi-sticky-table thead th { background: var(--color-table-header); }
.table-toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.table-toolbar-left,
.table-toolbar-right {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.table-filter-input {
  max-width: 100%;
  height: 36px;
  width: 150px;
  padding: 0 9px;
  font-size: 12px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  background: var(--color-surface);
  color: var(--color-text);
}
.table-filter-input:focus {
  outline: none;
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--color-primary) 16%, transparent);
}
.table-tool-btn {
  height: 28px;
  padding: 0 9px;
  font-size: 12px;
  font-weight: 500;
  color: var(--color-secondary);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  cursor: pointer;
}
.table-tool-btn:hover {
  color: var(--color-primary);
  border-color: var(--color-primary);
  background: var(--color-selected);
}
.sort-button { width: 100%; min-height: 30px; text-align: inherit; font: inherit; color: inherit; border: 0; padding: 0; background: transparent; cursor: pointer; }
.sort-button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.sortable-th {
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
}
.sortable-th:hover {
  color: var(--color-primary);
}
.sortable-th.is-sorted {
  color: var(--color-primary);
}
.sort-arrow {
  display: inline-block;
  margin-left: 4px;
  font-size: 11px;
  opacity: 0.65;
}
tr[aria-current="true"] td { background-color: var(--color-selected); box-shadow: inset 0 -2px var(--color-primary); }
tr[aria-current="true"] td:first-child { box-shadow: inset 3px 0 0 var(--color-primary), inset 0 -2px var(--color-primary); }
tr.is-pulse-highlight td { animation: table-row-pulse 1.25s var(--ease-panel); }
.bi-sticky-table { max-height: min(55dvh, 400px); overflow: auto; overscroll-behavior: contain; border: 1px solid var(--color-border); border-radius: 8px; }
@media (pointer: coarse) {
  .table-filter-input, .table-tool-btn, .sort-button { min-height: 44px; }
  .table-filter-input { font-size: 16px; }
}
td.numeric { font-variant-numeric: tabular-nums; }
@keyframes table-row-pulse {
  0% { background-color: color-mix(in srgb, var(--color-primary) 28%, var(--color-selected)); }
  45% { background-color: color-mix(in srgb, var(--color-primary) 18%, var(--color-selected)); }
  100% { background-color: var(--color-selected); }
}
@media (prefers-reduced-motion: reduce) {
  tr.is-pulse-highlight td { animation: none; }
}
</style>
