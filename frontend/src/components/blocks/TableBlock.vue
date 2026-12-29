<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Block } from '../../types'

const props = defineProps<{ selectedRow?: number; highlightKey?: number; block: Extract<Block, { type: 'table' }> }>()

const filterQuery = ref('')
const sortKey = ref<string | null>(null)
const sortDir = ref<'desc' | 'asc' | null>(null)
const copiedMd = ref(false)
const pulsingRow = ref<number>()
let pulseTimer: ReturnType<typeof setTimeout> | undefined
let copyTimer: ReturnType<typeof setTimeout> | undefined

watch(
  [() => props.selectedRow, () => props.highlightKey],
  ([row]) => {
    if (pulseTimer) clearTimeout(pulseTimer)
    if (row === undefined) {
      pulsingRow.value = undefined
      return
    }
    pulsingRow.value = undefined
    requestAnimationFrame(() => {
      pulsingRow.value = row
      pulseTimer = setTimeout(() => {
        pulsingRow.value = undefined
      }, 1250)
    })
  },
)

onBeforeUnmount(() => {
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

const displayRows = computed(() => {
  const q = filterQuery.value.trim().toLowerCase()
  const indices = props.block.rows.map((_, i) => i)
  const filtered = q
    ? indices.filter(idx => props.block.columns.some(col => cell(idx, col.key).toLowerCase().includes(q)))
    : indices
  if (!sortKey.value || !sortDir.value) return filtered
  const key = sortKey.value
  const dir = sortDir.value
  const isNum = numeric.value.has(key)
  return [...filtered].sort((a, b) => {
    if (isNum) {
      const na = rawNumeric(a, key)
      const nb = rawNumeric(b, key)
      if (na === null && nb === null) return 0
      if (na === null) return 1
      if (nb === null) return -1
      return dir === 'asc' ? na - nb : nb - na
    }
    const sa = cell(a, key)
    const sb = cell(b, key)
    return dir === 'asc' ? sa.localeCompare(sb, 'zh-CN') : sb.localeCompare(sa, 'zh-CN')
  })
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
  } catch {}
}

function exportCsv() {
  const escapeCsv = (v: string) => {
    const safe = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v
    return `"${safe.replace(/"/g, '""')}"`
  }
  const lines = [
    props.block.columns.map(c => escapeCsv(c.label)).join(','),
    ...displayRows.value.map(idx => props.block.columns.map(c => escapeCsv(cell(idx, c.key))).join(',')),
  ]
  const blob = new Blob([`\uFEFF${lines.join('\n')}`], { type: 'text/csv;charset=utf-8' })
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
        <span class="badge subtle">{{ block.rowCount === undefined ? '演示数据' : '后端数据' }}</span>
      </div>
      <div class="table-toolbar-right">
        <input
          v-model="filterQuery"
          type="search"
          class="table-filter-input"
          placeholder="筛选关键字…"
          aria-label="筛选表格关键字"
        />
        <button type="button" class="table-tool-btn" @click="copyMarkdown">{{ copiedMd ? '已复制 MD' : '复制 Markdown' }}</button>
        <button type="button" class="table-tool-btn" @click="exportCsv">导出 CSV</button>
      </div>
    </div>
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
              @click="toggleSort(column.key)"
            >
              <span>{{ column.label }}</span>
              <span class="sort-arrow" aria-hidden="true">{{ sortIndicator(column.key) }}</span>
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
  height: 28px;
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
.bi-sticky-table { max-height: 360px; overflow: auto; border: 1px solid var(--color-border); border-radius: 8px; }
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
