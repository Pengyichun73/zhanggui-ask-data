import { init, use, type ComposeOption } from 'echarts/core'
import { BarChart, LineChart, PieChart, type BarSeriesOption, type LineSeriesOption, type PieSeriesOption } from 'echarts/charts'
import {
  AriaComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  type AriaComponentOption,
  type GridComponentOption,
  type LegendComponentOption,
  type TooltipComponentOption,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { prefersReducedMotion } from './motion'
import type { AnalyticsDataset, Block } from '../types'

use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, AriaComponent, CanvasRenderer])

type AnyChartOption = ComposeOption<
  BarSeriesOption | LineSeriesOption | PieSeriesOption | GridComponentOption | LegendComponentOption | TooltipComponentOption | AriaComponentOption
>

export type ChartMode = 'bar' | 'horizontal_bar' | 'line' | 'pie'

const plain = (value: string) => value.replace(/{/g, '｛').replace(/}/g, '｝')

interface ChartView {
  chartType?: ChartMode
  horizontal: boolean
  labels: boolean
  order: 'original' | 'asc' | 'desc'
  select: (index: number) => void
}

function magnitude(raw: string) {
  const [coefficient, exponent] = raw.replace(/^-/, '').split(/[eE]/)
  const [whole, fraction = ''] = coefficient!.split('.')
  const digits = whole! + fraction
  const significant = digits.replace(/^0+/, '')
  const sign = significant ? (raw.startsWith('-') ? -1 : 1) : 0
  return {
    sign,
    power: sign ? whole!.length - digits.length + significant.length + Number(exponent ?? 0) : 0,
    digits: significant.replace(/0+$/, ''),
  }
}

export function createChart(element: HTMLElement, dataset: AnalyticsDataset, block: Extract<Block, { type: 'chart' }>, view: ChartView) {
  const series = block.series[0]
  const column = dataset.columns.find(col => col.key === series?.columnKey)
  if (!series || !column) throw new Error('Chart column unavailable')

  const mode: ChartMode = view.chartType ?? (view.horizontal ? 'horizontal_bar' : 'bar')
  const horizontal = mode === 'horizontal_bar'
  const style = getComputedStyle(element)
  const color = (name: string) => style.getPropertyValue(name).trim()
  const primary = color('--color-primary') || '#1c1917'
  const primaryHover = color('--color-primary-hover') || '#292524'
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark' || document.documentElement.getAttribute('data-theme') === 'emerald'
  const palette = isDark
    ? ['#f5f2ec', '#52b788', '#e07a5f', '#e9c46a', '#7aa2d4', '#a8a29e']
    : ['#1c1917', '#2d6a4f', '#b54132', '#a4661b', '#2a5c8f', '#78716c']

  const rows = dataset.rows.map((row, index) => {
    const raw = row[series.columnKey]
    return { row, index, raw, value: raw == null ? null : magnitude(raw) }
  })
  if (view.order !== 'original' && mode !== 'pie') {
    rows.sort((left, right) => {
      const first = left.value
      const second = right.value
      if (!first || !second) return Number(!first) - Number(!second)
      const digits = first.digits === second.digits ? 0 : first.digits < second.digits ? -1 : 1
      const difference = first.sign - second.sign || first.sign * (first.power - second.power || digits)
      return view.order === 'asc' ? difference : -difference
    })
  }

  const labels = rows.map(({ row }) => row[block.xKey] ?? '')
  const values = rows.map(({ raw }) => raw == null ? null : Number(raw))
  const unitText = plain(column.unit ?? '单位未确认')
  const precText = column.precision === 'approximate' ? '近似值' : '原始数值'

  let option: AnyChartOption

  if (mode === 'pie') {
    const pieData = rows
      .map(item => ({ name: plain(item.row[block.xKey] ?? '未命名'), value: item.raw == null ? NaN : Number(item.raw), raw: item.raw, rowIndex: item.index }))
      .filter(item => Number.isFinite(item.value) && item.value > 0)
    option = {
      animation: !prefersReducedMotion(),
      animationDuration: 420,
      color: palette,
      textStyle: { fontFamily: color('--font-sans'), color: color('--color-secondary') },
      aria: { enabled: true, label: { description: `${column.label}，环形占比图；精确原值请切换明细表读取。` } },
      legend: { type: 'scroll', bottom: 0, textStyle: { color: color('--color-secondary'), fontSize: 12 } },
      tooltip: {
        trigger: 'item',
        renderMode: 'richText',
        confine: true,
        backgroundColor: color('--color-surface-elevated'),
        borderColor: color('--color-border-strong'),
        textStyle: { color: color('--color-text'), fontFamily: color('--font-sans'), lineHeight: 22 },
        padding: [10, 14],
        formatter(param) {
          const p = Array.isArray(param) ? param[0] : param
          const dataItem = p?.data as { raw?: string | null; name?: string } | undefined
          const pct = typeof p?.percent === 'number' ? ` (${p.percent}%)` : ''
          return `${dataItem?.name ?? ''}\n${plain(column.label)}：${plain(dataItem?.raw ?? '未返回')}${pct}\n${unitText} · ${precText}`
        },
      },
      series: [{
        name: column.label,
        type: 'pie',
        radius: ['42%', '70%'],
        center: ['50%', '44%'],
        itemStyle: { borderColor: color('--color-surface') || '#ffffff', borderWidth: 2, borderRadius: 4 },
        label: { show: view.labels, formatter: '{b}: {d}%', color: color('--color-text'), fontSize: 11 },
        data: pieData,
      }],
    }
  } else {
    const category = {
      type: 'category' as const,
      data: labels.map(plain),
      inverse: horizontal,
      axisLabel: { color: color('--color-secondary'), hideOverlap: true, width: horizontal ? Math.min(180, element.clientWidth * 0.32) : 84, overflow: 'truncate' as const },
      axisLine: { lineStyle: { color: color('--color-border-strong') } },
      axisTick: { alignWithLabel: true },
    }
    const numeric = {
      type: 'value' as const,
      axisLabel: { color: color('--color-secondary') },
      splitLine: { lineStyle: { type: 'dashed' as const, width: 1, color: color('--color-border-strong') } },
    }
    option = {
      animation: !prefersReducedMotion(),
      animationDuration: 480,
      animationEasing: 'cubicOut',
      animationDelay: (idx: number) => Math.min(idx * 40, 360),
      textStyle: { fontFamily: color('--font-sans'), color: color('--color-secondary') },
      aria: { enabled: true, label: { description: `${column.label}，${mode === 'line' ? '趋势折线图' : '柱状图'}；精确原值与缺失值请切换明细表读取。` } },
      grid: { left: 20, right: 20, top: 32, bottom: 24, containLabel: true },
      xAxis: horizontal ? numeric : category,
      yAxis: horizontal ? category : numeric,
      tooltip: {
        trigger: 'axis',
        renderMode: 'richText',
        confine: true,
        backgroundColor: color('--color-surface-elevated'),
        borderColor: color('--color-border-strong'),
        textStyle: { color: color('--color-text'), fontFamily: color('--font-sans'), lineHeight: 22 },
        padding: [10, 14],
        axisPointer: { type: mode === 'line' ? 'line' : 'shadow', shadowStyle: { color: color('--color-row-hover') } },
        formatter(parameters) {
          const item = Array.isArray(parameters) ? parameters[0] : parameters
          if (!item || !Number.isInteger(item.dataIndex)) return ''
          const row = rows[item.dataIndex]?.row
          if (!row) return ''
          return `${plain(row[block.xKey] ?? '')}\n${plain(column.label)}：${plain(row[series.columnKey] ?? '未返回')}\n${unitText} · ${precText}`
        },
      },
      series: [
        mode === 'line'
          ? {
              name: column.label,
              type: 'line',
              data: values,
              smooth: true,
              connectNulls: false,
              symbolSize: 7,
              lineStyle: { color: primary, width: 2.5 },
              itemStyle: { color: primary },
              areaStyle: { color: primary, opacity: 0.1 },
              label: {
                show: view.labels,
                position: 'top',
                color: color('--color-text'),
                formatter: item => plain(rows[item.dataIndex]?.raw ?? ''),
              },
              labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' },
            }
          : {
              name: column.label,
              type: 'bar',
              data: values,
              barMaxWidth: 40,
              label: {
                show: view.labels,
                position: horizontal ? 'right' : 'top',
                color: color('--color-text'),
                formatter: item => plain(rows[item.dataIndex]?.raw ?? ''),
              },
              labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' },
              emphasis: { itemStyle: { color: primaryHover } },
              itemStyle: { color: primary, borderRadius: horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0] },
            },
      ],
    }
  }

  const chart = init(element, undefined, { renderer: 'canvas' })
  try { chart.setOption(option, { notMerge: true }) } catch (error) { chart.dispose(); throw error }
  chart.on('click', event => {
    if (mode === 'pie') {
      const dataItem = event.data as { rowIndex?: number } | undefined
      if (typeof dataItem?.rowIndex === 'number') view.select(dataItem.rowIndex)
      return
    }
    const selected = rows[event.dataIndex]
    if (selected) view.select(selected.index)
  })
  return chart
}

export const createBarChart = createChart
