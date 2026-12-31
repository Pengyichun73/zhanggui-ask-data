<script setup lang="ts">
import { ref, watch } from 'vue'
import WorkbenchEmptyState from '../workspace/WorkbenchEmptyState.vue'
import { readRecordsDensity, saveRecordsDensity, type TableDensity } from '../../services/records-export'

export interface RecordRow {
  reference: string
  values: (string | null)[]
}

defineProps<{
  columns: string[]
  rows: RecordRow[]
  loading: boolean
  hasPrev: boolean
  hasNext: boolean
  countHint: string
}>()

const emit = defineEmits<{
  prev: []
  next: []
  refresh: []
  selectRow: [row: RecordRow]
}>()

const density = ref<TableDensity>(readRecordsDensity())
watch(density, value => saveRecordsDensity(value))
</script>

<template>
  <section class="record-table-card">
    <div class="table-toolbar">
      <slot name="filter" />
      <div class="table-meta">
        <span>{{ countHint }}</span>
        <div class="density-switch" role="group" aria-label="行密度切换">
          <button type="button" :class="{ active: density === 'standard' }" :aria-pressed="density === 'standard'" @click="density = 'standard'">标准</button>
          <button type="button" :class="{ active: density === 'compact' }" :aria-pressed="density === 'compact'" @click="density = 'compact'">紧凑</button>
        </div>
        <button type="button" class="btn-quiet" :disabled="loading" @click="emit('refresh')">刷新</button>
      </div>
    </div>

    <div v-if="loading" class="table-scroll" role="status" aria-busy="true" aria-label="正在读取台账记录">
      <table class="unified-table is-skeleton" :class="{ 'is-compact': density === 'compact' }">
        <thead>
          <tr>
            <th v-for="(col, idx) in (columns.length ? columns : ['加载中', '', '', '', ''])" :key="idx" scope="col">
              <span v-if="col">{{ col }}</span>
              <span v-else class="sk-bar sk-bar-head"></span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="rowIdx in 6" :key="rowIdx">
            <td v-for="colIdx in (columns.length || 5)" :key="colIdx">
              <span
                class="sk-bar"
                :class="colIdx === 1 ? 'sk-bar-mono' : (rowIdx + colIdx) % 2 === 0 ? 'sk-bar-wide' : 'sk-bar-mid'"
              ></span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else-if="rows.length" class="table-scroll" tabindex="0" role="region" aria-label="台账记录表">
      <table class="unified-table" :class="{ 'is-compact': density === 'compact' }">
        <thead>
          <tr>
            <th v-for="col in columns" :key="col" scope="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.reference" @click="emit('selectRow', row)">
            <td v-for="(val, idx) in row.values" :key="idx" :class="{ 'is-mono': idx === 0 }">
              <span class="cell-truncate" :title="val && val.length > 20 ? val : undefined">{{ val ?? '—' }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="table-empty">
      <WorkbenchEmptyState
        icon="list-checks"
        title="当前筛选条件下没有匹配记录"
        description="可以清空筛选条件或刷新当前台账列表。"
      />
    </div>

    <footer class="table-pager">
      <button type="button" class="btn-pager" :disabled="!hasPrev || loading" @click="emit('prev')">上一页</button>
      <button type="button" class="btn-pager" :disabled="!hasNext || loading" @click="emit('next')">下一页</button>
    </footer>
  </section>
</template>

<style scoped>
.record-table-card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; box-shadow: var(--shadow-card); overflow: hidden; }
.table-toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 18px; background: var(--color-surface-subtle); border-bottom: 1px solid var(--color-border); }
.table-meta { display: flex; align-items: center; gap: 12px; font-size: 12px; color: var(--color-secondary); }
.density-switch {
  display: inline-flex;
  padding: 2px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
}
.density-switch button {
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 11.5px;
  font-weight: 500;
  padding: 3px 9px;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile);
}
.density-switch button.active {
  background: var(--color-selected);
  color: var(--color-primary);
  font-weight: 600;
}
.btn-quiet { padding: 5px 10px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); font-size: 12px; color: var(--color-secondary); cursor: pointer; transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.btn-quiet:hover:not(:disabled) { border-color: var(--color-secondary); background: var(--color-surface-subtle); color: var(--color-text); }
.table-scroll { overflow-x: auto; }
.unified-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.unified-table th { text-align: left; padding: 11px 16px; background: var(--color-table-header); color: var(--color-secondary); font-weight: 600; border-bottom: 1px solid var(--color-border); white-space: nowrap; transition: padding 0.16s var(--ease-panel); }
.unified-table td { padding: 12px 16px; color: var(--color-text); border-bottom: 1px solid var(--color-surface-subtle); transition: padding 0.16s var(--ease-panel); }
.unified-table.is-compact { font-size: 12.5px; }
.unified-table.is-compact th { padding: 7px 12px; }
.unified-table.is-compact td { padding: 6px 12px; }
.cell-truncate { display: inline-block; max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }
.unified-table td.is-mono { font-family: var(--font-mono); font-size: 12px; color: var(--color-primary-hover); }
.sk-bar {
  display: inline-block;
  height: 14px;
  border-radius: 6px;
  vertical-align: middle;
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}
.unified-table.is-compact .sk-bar { height: 12px; }
.sk-bar-head { width: 64px; height: 12px; }
.sk-bar-mono { width: 88px; }
.sk-bar-mid { width: 68%; min-width: 56px; max-width: 140px; }
.sk-bar-wide { width: 84%; min-width: 72px; max-width: 180px; }
.table-empty { padding: 18px; }
.table-pager { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--color-border); background: var(--color-surface-subtle); }
.btn-pager { padding: 6px 14px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); font-size: 12px; font-weight: 600; color: var(--color-secondary); cursor: pointer; transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.btn-pager:hover:not(:disabled) { border-color: var(--color-secondary); background: var(--color-surface-subtle); color: var(--color-text); }
.btn-pager:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
