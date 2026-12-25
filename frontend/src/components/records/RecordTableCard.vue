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
.record-table-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; }
.table-toolbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 18px; background: #f8fafc; border-bottom: 1px solid #e2e8f0; }
.table-meta { display: flex; align-items: center; gap: 12px; font-size: 12px; color: #64748b; }
.btn-quiet { padding: 5px 10px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; font-size: 12px; color: #334155; cursor: pointer; }
.table-scroll { overflow-x: auto; }
.unified-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.unified-table th { text-align: left; padding: 11px 16px; background: #f8fafc; color: #475569; font-weight: 600; border-bottom: 1px solid #e2e8f0; white-space: nowrap; }
.unified-table td { padding: 12px 16px; color: #0f172a; border-bottom: 1px solid #f1f5f9; }
.unified-table tbody tr:hover { background: #f8fafc; }
.unified-table td.is-mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: #1e3a8a; }
.table-skeleton, .table-empty { padding: 40px 20px; text-align: center; font-size: 13px; color: #64748b; }
.table-pager { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px; border-top: 1px solid #e2e8f0; background: #f8fafc; }
.btn-pager { padding: 6px 14px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; font-size: 12px; font-weight: 600; color: #334155; cursor: pointer; }
.btn-pager:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
