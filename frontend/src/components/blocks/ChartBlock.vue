<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { currentTheme } from '../../services/theme'
import type { EChartsType } from 'echarts/core'
import type { AnalyticsDataset, Block } from '../../types'

const props = defineProps<{ dataset: AnalyticsDataset; block: Extract<Block, { type: 'chart' }> }>()
const emit = defineEmits<{ showTable: []; select: [index: number] }>()
const horizontal = ref(false)
const labels = ref(false)
const order = ref<'original' | 'asc' | 'desc'>('original')
const exportError = ref('')
function downloadChart() {
  if (!chart || !host.value) return
  exportError.value = ''
  try {
    const link = document.createElement('a')
    link.download = 'analytics.png'
    link.href = chart.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: getComputedStyle(host.value).getPropertyValue('--color-surface').trim() })
    link.click()
  } catch { exportError.value = '图表导出失败，请重试。' }
}
const host = ref<HTMLDivElement>()
const loading = ref(true)
const failed = ref(false)
const column = computed(() => props.dataset.columns.find(column => column.key === props.block.series[0]?.columnKey))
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
    chart = engine.createBarChart(host.value, props.dataset, props.block, {
      horizontal: horizontal.value, labels: labels.value, order: order.value, select: index => emit('select', index),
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
watch([horizontal, labels, order, currentTheme, () => props.dataset, () => props.block], () => { if (mounted) void load() }, { flush: 'post' })
onBeforeUnmount(() => {
  mounted = false
  motionPreference.removeEventListener('change', load)
  generation++
  clearTimeout(deadline)
  observer?.disconnect()
  if (frame) cancelAnimationFrame(frame)
  dispose()
})
</script>

<template>
  <div class="bi-chart">
    <p class="bi-chart-caption">{{ column?.label }} · {{ column?.unit ? `单位：${column.unit}` : '单位未确认' }}<span v-if="column?.precision === 'approximate'"> · 近似值</span></p>
    <div class="inline-actions wrap chart-controls" role="group" aria-label="图表显示方式">
      <button type="button" class="button secondary" :aria-pressed="horizontal" @click="horizontal = !horizontal">{{ horizontal ? '横向条形' : '竖向柱状' }}</button>
      <select v-model="order" aria-label="按数值排序">
        <option value="original">原序</option><option value="asc">升序</option><option value="desc">降序</option>
      </select>
      <button type="button" class="button secondary" :aria-pressed="labels" @click="labels = !labels">数值标签</button>
      <button type="button" class="button secondary" :disabled="loading || failed" @click="downloadChart">导出 PNG</button>
    </div>
    <p v-if="exportError" role="alert">{{ exportError }}</p>
    <div class="bi-chart-stage" :aria-busy="loading">
      <div ref="host" class="bi-chart-canvas" role="img" :aria-label="`${column?.label ?? '查询结果'}单系列柱状图，精确原值请查看明细表`" :aria-hidden="loading || failed" />
      <div v-if="loading" class="bi-chart-placeholder" role="status"><span>正在加载图表资源</span><i class="bi-skeleton"></i><i class="bi-skeleton"></i></div>
      <div v-else-if="failed" class="bi-chart-placeholder" role="status"><p>图表加载或绘制失败，明细结果仍可查看。</p><div class="inline-actions wrap"><button class="button secondary" @click="$emit('showTable')">返回明细表</button><button class="button secondary" @click="load">再次加载图表</button></div><small>只尝试加载图表资源，不重新提交任务。</small></div>
    </div>
    <p class="muted small">点击柱形定位明细，悬浮查看原值。缺失值不补零，完整原值以明细表为准。</p>
  </div>
</template>
<style scoped>
.chart-controls { margin-block: 8px; }
.chart-controls select, .chart-controls [aria-pressed="true"] { background: var(--color-surface); color: var(--color-primary); border: 1px solid var(--color-border-strong); border-radius: 8px; padding: 6px 10px; }
</style>
