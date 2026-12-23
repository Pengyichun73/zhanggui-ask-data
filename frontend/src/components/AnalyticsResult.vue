<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import type { Block } from '../types'
import { analyticsCsv } from '../services/analytics-export'
import MetricBlock from './blocks/MetricBlock.vue'
import ChartBlock from './blocks/ChartBlock.vue'
import TableBlock from './blocks/TableBlock.vue'
import AppSelect from './AppSelect.vue'

const props = defineProps<{ table: Extract<Block, { type: 'table' }>; metrics: Extract<Block, { type: 'metric' }>[]; charts: Extract<Block, { type: 'chart' }>[] }>()
const mode = ref<'table' | 'chart'>(props.charts.length ? 'chart' : 'table')
const selection = ref('')
const message = ref('')
const tableButton = ref<HTMLButtonElement>()
const regionId = useId()
const data = computed(() => props.table.dataset)
const insightSummary = computed(() => {
  if (!data.value) return ''
  const parts = [`本次查询返回 ${data.value.returnedRows} 条记录`]
  if (data.value.scope.factGrain) parts.push(`粒度：${data.value.scope.factGrain}`)
  if (data.value.scope.timeBasis) parts.push(`时间口径：${data.value.scope.timeBasis}`)
  if (data.value.truncated) parts.push('结果已按上限截断')
  return `${parts.join(' · ')}。`
})
const selected = computed(() => props.charts.find(block => block.series[0]?.columnKey === selection.value) ?? props.charts[0])
const columns = computed(() => data.value?.columns.filter(column => column.dataType !== 'category') ?? [])
const displayTable = computed(() => data.value ? { ...props.table, columns: data.value.columns.map(column => ({ key: column.key, label: column.label })) } : props.table)
const scopeItems = computed(() => data.value ? [
  ['数据域', '问数数仓'], ['已返回行数', String(data.value.returnedRows)], ['事实粒度', data.value.scope.factGrain], ['时间口径', data.value.scope.timeBasis],
  ['查询条件', data.value.scope.whereSql ?? '未设置'], ['关联条件', data.value.scope.joinsSql.join('\n') || '未设置'],
  ['分组', data.value.scope.groupBySql.join('\n') || '未设置'], ['排序', data.value.scope.orderBySql.join('\n') || '未设置'],
  ['查询行数限制', data.value.scope.limitSql ?? '未设置'], ['数据库日期', data.value.scope.databaseDate ?? '未提供'],
  ['数据库会话时区', data.value.scope.sessionTimeZone ?? '未提供'], ['数据库系统时区', data.value.scope.systemTimeZone ?? '未提供'],
] : [])
let downloadUrl: string | undefined
let revokeTimer: ReturnType<typeof setTimeout> | undefined
function clearDownload() {
  clearTimeout(revokeTimer)
  if (downloadUrl) URL.revokeObjectURL(downloadUrl)
  downloadUrl = undefined
}
onBeforeUnmount(clearDownload)
watch(() => props.table.dataset, () => { mode.value = props.charts.length ? 'chart' : 'table'; selection.value = props.charts[0]?.series[0]?.columnKey ?? ''; message.value = ''; clearDownload() })
watch(() => props.charts, charts => {
  if (!charts.some(block => block.series[0]?.columnKey === selection.value)) selection.value = charts[0]?.series[0]?.columnKey ?? ''
  if (!charts.length) mode.value = 'table'
}, { immediate: true })
function showTable() {
  mode.value = 'table'
  void nextTick(() => tableButton.value?.focus({ preventScroll: true }))
}
function exportRows() {
  if (!data.value) return
  clearDownload()
  try {
    downloadUrl = URL.createObjectURL(new Blob([analyticsCsv(data.value)], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = downloadUrl
    link.download = 'analytics-result.csv'
    document.body.appendChild(link)
    try { link.click() } finally { link.remove() }
    message.value = `已发起下载，仅包含当前返回的 ${data.value.returnedRows} 行。`
    revokeTimer = setTimeout(clearDownload, 1000)
  } catch { clearDownload(); message.value = '未能发起下载，请检查浏览器下载权限后再试。' }
}
function seriesLabel(block: Extract<Block, { type: 'chart' }>) {
  return data.value?.columns.find(column => column.key === block.series[0]?.columnKey)?.label ?? '查询指标'
}
</script>

<template>
  <section v-if="data" class="bi-result" aria-label="问数结果展示">
    <div class="bi-insight-card" role="region" aria-label="核心数据摘要">
      <span class="bi-insight-eyebrow">核心结论摘要</span>
      <p class="bi-insight-text">{{ insightSummary }}</p>
    </div>
    <div v-if="metrics.length" class="bi-metric-grid"><MetricBlock v-for="block in metrics" :key="block.columnKey" :block="block" :dataset="data" /></div>
    <div class="bi-toolbar">
      <div class="bi-mode-switch" role="group" aria-label="结果展示方式">
        <button v-if="charts.length" class="button secondary" :class="{ selected: mode === 'chart' }" :aria-pressed="mode === 'chart'" :aria-controls="regionId" @click="mode = 'chart'">图表视图</button>
        <button ref="tableButton" class="button secondary" :class="{ selected: mode === 'table' }" :aria-pressed="mode === 'table'" :aria-controls="regionId" @click="mode = 'table'">明细表</button>
      </div>
      <button class="button secondary" @click="exportRows">导出已返回明细 CSV</button>
    </div>
    <p v-if="data.scope.limitSql" class="bi-notice">本次 SQL 包含行数限制，不能据此认定覆盖全部分组；导出仅包含已返回行。</p>
    <p v-if="data.truncated && mode === 'chart'" class="bi-notice">结果已被仓储截断，当前图表不代表全部分组。</p>
    <div :id="regionId" class="bi-result-body">
      <template v-if="mode === 'chart' && selected"><label v-if="charts.length > 1" class="bi-series-selector">展示指标<AppSelect v-model="selection" aria-label="图表展示指标" size="sm" :options="charts.map(block => ({ value: block.series[0]?.columnKey ?? '', label: seriesLabel(block) }))" /></label><ChartBlock :block="selected" :dataset="data" @show-table="showTable" /></template>
      <TableBlock v-else :block="displayTable" />
    </div>
    <div class="bi-column-notes"><span v-for="column in columns" :key="column.key" class="muted small">{{ column.label }}：{{ column.unit ?? '单位未确认' }} · {{ column.precision === 'approximate' ? '近似值' : '原始精确数值' }}</span></div>
    <details class="bi-scope"><summary>统计口径与范围</summary><dl><template v-for="[label, value] in scopeItems" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></template></dl><p class="muted small">范围记录来自本次实际 SQL，不代表全量业务覆盖；聚合公式请结合上方 SQL 核对。</p></details>
    <details class="bi-scope"><summary>CSV 导出说明</summary><p class="muted small">导出仅包含已返回明细。CSV 按安全文本导出，非空单元格加入前导单引号，避免公式执行与大数字自动改写；空值导出为空白。</p></details>
    <p v-if="message" class="muted small" role="status">{{ message }}</p>
  </section>
  <TableBlock v-else :block="table" />
</template>

<style scoped>
.bi-result-overview { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: var(--space-12); margin-block: var(--space-12); }
.bi-result-overview > div { min-width: 0; padding: var(--space-12); border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); }
.bi-result-overview dt { font-size: var(--font-auxiliary); color: var(--ink-secondary); }
.bi-result-overview dd { margin: var(--space-4) 0 0; color: var(--ink-primary); overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
</style>
