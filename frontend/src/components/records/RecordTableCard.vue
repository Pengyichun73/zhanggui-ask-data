<script setup lang="ts">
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
}>()
</script>

<template>
  <section class="record-table-card">
    <div class="table-toolbar">
      <slot name="filter" />
      <div class="table-meta">
        <span>{{ countHint }}</span>
        <button type="button" class="btn-quiet" :disabled="loading" @click="emit('refresh')">刷新</button>
      </div>
    </div>

    <div v-if="loading" class="table-skeleton" role="status">正在读取台账记录…</div>

    <div v-else-if="rows.length" class="table-scroll" tabindex="0" role="region" aria-label="台账记录表">
      <table class="unified-table">
        <thead>
          <tr>
            <th v-for="col in columns" :key="col" scope="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.reference">
            <td v-for="(val, idx) in row.values" :key="idx" :class="{ 'is-mono': idx === 0 }">
              {{ val ?? '—' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="table-empty">
      <p>当前筛选条件下没有匹配的只读记录。</p>
    </div>

    <footer class="table-pager">
      <button type="button" class="btn-pager" :disabled="!hasPrev || loading" @click="emit('prev')">上一页</button>
      <button type="button" class="btn-pager" :disabled="!hasNext || loading" @click="emit('next')">下一页</button>
    </footer>
  </section>
</template>

<style scoped>
.record-table-card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; overflow: hidden; }
.table-toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 18px; background: var(--color-surface-subtle); border-bottom: 1px solid var(--color-border); }
.table-meta { display: flex; align-items: center; gap: 12px; font-size: 12px; color: var(--color-secondary); }
.btn-quiet { padding: 5px 10px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); font-size: 12px; color: var(--color-secondary); cursor: pointer; }
.table-scroll { overflow-x: auto; }
.unified-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.unified-table th { text-align: left; padding: 11px 16px; background: var(--color-table-header); color: var(--color-secondary); font-weight: 600; border-bottom: 1px solid var(--color-border); white-space: nowrap; }
.unified-table td { padding: 12px 16px; color: var(--color-text); border-bottom: 1px solid var(--color-surface-subtle); }

.unified-table td.is-mono { font-family: var(--font-mono); font-size: 12px; color: var(--color-primary-hover); }
.table-skeleton, .table-empty { padding: 40px 20px; text-align: center; font-size: 13px; color: var(--color-secondary); }
.table-pager { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--color-border); background: var(--color-surface-subtle); }
.btn-pager { padding: 6px 14px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); font-size: 12px; font-weight: 600; color: var(--color-secondary); cursor: pointer; }
.btn-pager:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
