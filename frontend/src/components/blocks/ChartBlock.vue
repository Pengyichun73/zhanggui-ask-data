<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import CountUpNumber from '../ui/CountUpNumber.vue'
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
  const key = props.block.series[0]?.columnKey
  if (!key) return null
  const nums: { label: string; value: number }[] = []
  for (const row of props.dataset.rows) {
    const raw = row[key]
    if (raw === null || raw === undefined || raw === '') continue
    const num = Number(raw)
    if (Number.isFinite(num)) nums.push({ label: row[props.block.xKey] ?? '—', value: num })
  }
  if (!nums.length) return null
  const total = nums.reduce((sum, item) => sum + item.value, 0)
  let maxItem = nums[0]!
  let minItem = nums[0]!
  for (const item of nums) {
    if (item.value > maxItem.value) maxItem = item
    if (item.value < minItem.value) minItem = item
  }
  const fmt = (n: number) => Number.isInteger(n) ? n.toLocaleString('zh-CN') : n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
  return {
    count: nums.length,
    total: fmt(total),
    mean: fmt(total / nums.length),
    max: `${fmt(maxItem.value)}`,
    maxLabel: maxItem.label,
    min: `${fmt(minItem.value)}`,
    minLabel: minItem.label,
  }
})

function downloadChart() {
  if (!chart || !host.value) return
  exportError.value = ''
  try {
    const link = document.createElement('a')
    link.download = `analytics-${chartType.value}.png`
    link.href = chart.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: getComputedStyle(host.value).getPropertyValue('--color-surface').trim() || '#ffffff' })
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
      <div class="bi-kpi-cell"><span>有效样本</span><strong class="tabular"><CountUpNumber :value="kpiStats.count" /></strong></div>
      <div class="bi-kpi-cell"><span>合计</span><strong class="tabular">{{ kpiStats.total }}</strong></div>
      <div class="bi-kpi-cell"><span>均值</span><strong class="tabular">{{ kpiStats.mean }}</strong></div>
      <div class="bi-kpi-cell"><span>最高 · {{ kpiStats.maxLabel }}</span><strong class="tabular is-max">{{ kpiStats.max }}</strong></div>
      <div class="bi-kpi-cell"><span>最低 · {{ kpiStats.minLabel }}</span><strong class="tabular">{{ kpiStats.min }}</strong></div>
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
    <p v-if="exportError" role="alert">{{ exportError }}</p>
    <div class="bi-chart-stage" :aria-busy="loading">
      <div ref="host" class="bi-chart-canvas" role="img" :aria-label="`${column?.label ?? '查询结果'}交互图表，精确原值请查看明细表`" :aria-hidden="loading || failed" />
      <div v-if="loading" class="bi-chart-placeholder" role="status"><span>正在加载图表资源</span><i class="bi-skeleton"></i><i class="bi-skeleton"></i></div>
      <div v-else-if="failed" class="bi-chart-placeholder" role="status"><p>图表加载或绘制失败，明细结果仍可查看。</p><div class="inline-actions wrap"><button class="button secondary" @click="$emit('showTable')">返回明细表</button><button class="button secondary" @click="load">再次加载图表</button></div><small>只尝试加载图表资源，不重新提交任务。</small></div>
    </div>
    <p class="muted small">点击图表元素定位明细，悬浮查看精确原值与占比。缺失值不补零，完整原值以明细表为准。</p>
  </div>
</template>

<style scoped>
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
  font-size: 11px;
  color: var(--color-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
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
</style>
