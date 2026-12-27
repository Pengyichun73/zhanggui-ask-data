<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { currentTheme } from '../../services/theme'
import type { EChartsType } from 'echarts/core'
import type { AnalyticsDataset, Block } from '../../types'

const props = defineProps<{ dataset: AnalyticsDataset; block: Extract<Block, { type: 'chart' }> }>()
defineEmits<{ showTable: [] }>()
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
    chart = engine.createBarChart(host.value, props.dataset, props.block)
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
watch([currentTheme, () => props.dataset, () => props.block], () => { if (mounted) void load() }, { flush: 'post' })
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
    <div class="bi-chart-stage" :aria-busy="loading">
      <div ref="host" class="bi-chart-canvas" role="img" :aria-label="`${column?.label ?? '查询结果'}单系列柱状图，精确原值请查看明细表`" :aria-hidden="loading || failed" />
      <div v-if="loading" class="bi-chart-placeholder" role="status"><span>正在加载图表资源</span><i class="bi-skeleton"></i><i class="bi-skeleton"></i></div>
      <div v-else-if="failed" class="bi-chart-placeholder" role="status"><p>图表加载或绘制失败，明细结果仍可查看。</p><div class="inline-actions wrap"><button class="button secondary" @click="$emit('showTable')">返回明细表</button><button class="button secondary" @click="load">再次加载图表</button></div><small>只尝试加载图表资源，不重新提交任务。</small></div>
    </div>
    <p class="muted small">柱形仅用于视觉比较，悬浮查看原始数值；缺失值不补零，完整原值以明细表为准。</p>
  </div>
</template>
