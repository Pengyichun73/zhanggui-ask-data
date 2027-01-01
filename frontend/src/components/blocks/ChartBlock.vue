<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { compareMagnitude, magnitude } from '../../services/analytics-order'
import { currentTheme } from '../../services/theme'
import type { ChartMode } from '../../services/chart-engine'
import type { EChartsType } from 'echarts/core'
import type { AnalyticsDataset, Block } from '../../types'

const props = defineProps<{ dataset: AnalyticsDataset; block: Extract<Block, { type: 'chart' }> }>()
const emit = defineEmits<{ showTable: []; select: [index: number] }>()

const chartType = ref<ChartMode>('bar')
const labels = ref(false)
const order = ref<'original' | 'asc' | 'desc'>('original')
const exportError = ref('')
const host = ref<HTMLDivElement>()
const loading = ref(true)
const failed = ref(false)

const column = computed(() => props.dataset.columns.find(col => col.key === props.block.series[0]?.columnKey))

const kpiStats = computed(() => {
  const key = column.value?.key
  if (!key) return null
  const values = props.dataset.rows.flatMap(row => {
    const raw = row[key]
    return raw == null ? [] : [{ raw, value: magnitude(raw), label: row[props.block.xKey] }]
  })
  if (!values.length) return null
  let max = values[0]!
  let min = values[0]!
  for (const item of values) {
    if (compareMagnitude(item.value, max.value) > 0) max = item
    if (compareMagnitude(item.value, min.value) < 0) min = item
  }
  return { count: values.length, max, min }
})

// 均值、去重人数和缺少分组的数据无法直接相加得到全量占比。
const canShowShares = computed(() => {
  const stats = kpiStats.value
  return !!stats && ['GMV', 'ORDER_COUNT', 'ORDER_QUANTITY'].includes(column.value?.metricId ?? '')
    && !props.dataset.truncated && !props.dataset.scope.limitSql && stats.count === props.dataset.rows.length
    && stats.min.value.sign >= 0 && stats.max.value.sign > 0
})
watch(canShowShares, enabled => {
  if (!enabled && chartType.value === 'pie') chartType.value = 'bar'
}, { flush: 'sync' })

function downloadChart() {
  if (!chart || !host.value) return
  exportError.value = ''
  try {
    const link = document.createElement('a')
    link.download = `analytics-${chartType.value}.png`
    link.href = chart.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: getComputedStyle(host.value).getPropertyValue('--color-surface').trim() })
    link.click()
  } catch { exportError.value = '图表导出失败，请重试。' }
}

let chart: EChartsType | undefined
let observer: ResizeObserver | undefined
const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)')
let generation = 0
let frame = 0
let mounted = false
let deadline: ReturnType<typeof setTimeout> | undefined

function dispose() { chart?.dispose(); chart = undefined }
async function load() {
  const current = ++generation
  exportError.value = ''
  clearTimeout(deadline)
  dispose()
  loading.value = true
  failed.value = false
  try {
    const engine = await Promise.race([
      import('../../services/chart-engine'),
      new Promise<never>((_, reject) => { deadline = setTimeout(() => reject(new Error('Chart resource timeout')), 15000) }),
    ])
    if (!mounted || current !== generation || !host.value) return
    chart = engine.createChart(host.value, props.dataset, props.block, {
      chartType: chartType.value,
      horizontal: chartType.value === 'horizontal_bar',
      labels: labels.value,
      order: order.value,
      select: index => emit('select', index),
    })
  } catch {
    if (mounted && current === generation) { dispose(); failed.value = true }
  } finally {
    if (current === generation) { clearTimeout(deadline); if (mounted) loading.value = false }
  }
}
function resize() {
  if (frame) cancelAnimationFrame(frame)
  frame = requestAnimationFrame(() => {
    frame = 0
    try { chart?.resize() } catch { dispose(); failed.value = true }
  })
}
onMounted(() => {
  mounted = true
  motionPreference.addEventListener('change', load)
  observer = new ResizeObserver(resize)
  if (host.value) observer.observe(host.value)
  void load()
})
watch([chartType, labels, order, currentTheme, () => props.dataset, () => props.block], () => { if (mounted) void load() }, { flush: 'post' })
onBeforeUnmount(() => {
  mounted = false
  motionPreference.removeEventListener('change', load)
  generation++
  clearTimeout(deadline)
  observer?.disconnect()
  if (frame) cancelAnimationFrame(frame)
  dispose()
})

const chartModes: { value: ChartMode; label: string }[] = [
  { value: 'bar', label: '竖向柱状' },
  { value: 'horizontal_bar', label: '横向条形' },
  { value: 'line', label: '趋势折线' },
  { value: 'pie', label: '环形占比' },
]
</script>

<template>
  <div class="bi-chart">
    <div v-if="kpiStats" class="bi-kpi-ribbon" aria-label="核心统计摘要">
      <div class="bi-kpi-cell"><span>有值分组</span><strong class="tabular">{{ kpiStats.count }} / {{ dataset.rows.length }}</strong></div>
      <div class="bi-kpi-cell"><span>返回范围最高 · {{ kpiStats.max.label }}</span><strong class="tabular is-max">{{ kpiStats.max.raw }}</strong></div>
      <div class="bi-kpi-cell"><span>返回范围最低 · {{ kpiStats.min.label }}</span><strong class="tabular">{{ kpiStats.min.raw }}</strong></div>
    </div>
    <div class="bi-chart-head">
      <p class="bi-chart-caption">{{ column?.label }} · {{ column?.unit ? `单位：${column.unit}` : '单位未确认' }}<span v-if="column?.precision === 'approximate'"> · 近似值</span></p>
      <div class="chart-capsule-bar" role="group" aria-label="图表显示方式">
        <button
          v-for="mode in chartModes"
          :key="mode.value"
          type="button"
          class="capsule-item"
          :class="{ 'is-active': chartType === mode.value }"
          :disabled="mode.value === 'pie' && !canShowShares"
          :title="mode.value === 'pie' && !canShowShares ? '仅完整、可加且非负的分组支持占比' : undefined"
          :aria-pressed="chartType === mode.value"
          @click="chartType = mode.value"
        >{{ mode.label }}</button>
        <span class="capsule-sep" aria-hidden="true"></span>
        <select v-if="chartType !== 'pie'" v-model="order" class="capsule-select" aria-label="按数值排序">
          <option value="original">原序</option><option value="asc">升序</option><option value="desc">降序</option>
        </select>
        <span v-if="chartType !== 'pie'" class="capsule-sep" aria-hidden="true"></span>
        <button type="button" class="capsule-item" :class="{ 'is-active': labels }" :aria-pressed="labels" @click="labels = !labels">数值标签</button>
        <span class="capsule-sep" aria-hidden="true"></span>
        <button type="button" class="capsule-item" :disabled="loading || failed" @click="downloadChart">导出 PNG</button>
      </div>
    </div>
    <p v-if="!canShowShares" class="muted small">环形占比只适用于完整、可相加、非负且合计大于零的分组。</p>
    <p v-if="exportError" role="alert">{{ exportError }}</p>
    <div class="bi-chart-stage" :aria-busy="loading">
      <div ref="host" class="bi-chart-canvas" role="img" :aria-label="`${column?.label ?? '查询结果'}交互图表，精确原值请查看明细表`" :aria-hidden="loading || failed" />
      <div v-if="loading" class="bi-chart-placeholder" role="status"><span>正在加载图表资源</span><i class="bi-skeleton"></i><i class="bi-skeleton"></i></div>
      <div v-else-if="failed" class="bi-chart-placeholder" role="status"><p>图表加载或绘制失败，明细结果仍可查看。</p><div class="inline-actions wrap"><button class="button secondary" @click="$emit('showTable')">返回明细表</button><button class="button secondary" @click="load">再次加载图表</button></div><small>只尝试加载图表资源，不重新提交任务。</small></div>
    </div>
    <div v-if="!loading && !failed" class="chart-actions">
      <p class="muted small">点击图表定位原始行。缺失值不补零，排序仅影响当前图表。</p>
      <button type="button" class="button secondary" @click="emit('showTable')">查看明细表</button>
    </div>
  </div>
</template>

<style scoped>
.bi-chart { min-width: 0; overflow-wrap: anywhere; container-type: inline-size; }
.chart-actions { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.bi-kpi-ribbon {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 8px;
  margin-bottom: 10px;
}
.bi-kpi-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  min-width: 0;
}
.bi-kpi-cell span {
  font-size: 13px;
  color: var(--color-secondary);
  line-height: 1.5;
}
.bi-kpi-cell strong {
  font-size: 14px;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
.bi-kpi-cell strong.is-max {
  color: var(--color-primary);
}
.tabular { font-variant-numeric: tabular-nums; }
.bi-chart-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 10px;
}
.bi-chart-head .bi-chart-caption { margin: 0; }
.chart-capsule-bar {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 3px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  box-shadow: var(--rim-light);
}
.capsule-item,
.capsule-select {
  min-height: 34px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  padding: 5px 10px;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile);
}
.capsule-item:hover:not(:disabled),
.capsule-select:hover {
  color: var(--color-text);
  background: color-mix(in srgb, var(--color-surface) 75%, transparent);
}
.capsule-item.is-active,
.capsule-item[aria-pressed="true"] {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: 0 1px 3px color-mix(in srgb, var(--color-shadow) 14%, transparent);
}
.capsule-item:disabled { opacity: 0.45; cursor: not-allowed; }
.capsule-select { padding-right: 16px; color: var(--color-text); }
.capsule-sep { width: 1px; height: 14px; background: var(--color-border); flex: none; }
@container (max-width: 640px) {
  .chart-capsule-bar { width: 100%; border-radius: 10px; gap: 4px; }
  .capsule-sep { display: none; }
  .capsule-select, .capsule-item { flex: 1 1 82px; border-radius: 6px; font-size: 13px; }
  .chart-actions .button { width: 100%; }
}
@media (pointer: coarse) {
  .capsule-item, .capsule-select { min-height: 44px; }
}
</style>
