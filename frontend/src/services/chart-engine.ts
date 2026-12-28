import { init, use, type ComposeOption } from 'echarts/core'
import { BarChart, type BarSeriesOption } from 'echarts/charts'
import { AriaComponent, GridComponent, TooltipComponent, type AriaComponentOption, type GridComponentOption, type TooltipComponentOption } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { prefersReducedMotion } from './motion'
import type { AnalyticsDataset, Block } from '../types'

use([BarChart, GridComponent, TooltipComponent, AriaComponent, CanvasRenderer])
type BarOption = ComposeOption<BarSeriesOption | GridComponentOption | TooltipComponentOption | AriaComponentOption>
const plain = (value: string) => value.replace(/{/g, '｛').replace(/}/g, '｝')

interface ChartView {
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
  return { sign, power: sign ? whole!.length - digits.length + significant.length + Number(exponent ?? 0) : 0,
    digits: significant.replace(/0+$/, '') }
}

export function createBarChart(element: HTMLElement, dataset: AnalyticsDataset, block: Extract<Block, { type: 'chart' }>, view: ChartView) {
  const series = block.series[0]
  const column = dataset.columns.find(column => column.key === series?.columnKey)
  if (!series || !column) throw new Error('Chart column unavailable')
  const style = getComputedStyle(element)
  const color = (name: string) => style.getPropertyValue(name).trim()
  const rows = dataset.rows.map((row, index) => {
    const raw = row[series.columnKey]
    return { row, index, raw, value: raw == null ? null : magnitude(raw) }
  })
  if (view.order !== 'original') rows.sort((left, right) => {
    const first = left.value
    const second = right.value
    if (!first || !second) return Number(!first) - Number(!second)
    const digits = first.digits === second.digits ? 0 : first.digits < second.digits ? -1 : 1
    const difference = first.sign - second.sign || first.sign * (first.power - second.power || digits)
    return view.order === 'asc' ? difference : -difference
  })
  const labels = rows.map(({ row }) => row[block.xKey] ?? '')
  const values = rows.map(({ raw }) => raw == null ? null : Number(raw))
  const category = {
    type: 'category' as const, data: labels.map(plain), inverse: view.horizontal,
    axisLabel: { color: color('--color-secondary'), hideOverlap: true, width: view.horizontal ? Math.min(180, element.clientWidth * .32) : 80, overflow: 'truncate' as const },
    axisLine: { lineStyle: { color: color('--color-border-strong') } }, axisTick: { alignWithLabel: true },
  }
  const numeric = {
    type: 'value' as const, axisLabel: { color: color('--color-secondary') },
    splitLine: { lineStyle: { type: 'dashed' as const, width: 1, color: color('--color-border-strong') } },
  }
  const option: BarOption = {
    animation: !prefersReducedMotion(),
    animationDuration: 420,
    animationEasing: 'cubicOut',
    textStyle: { fontFamily: color('--font-sans'), color: color('--color-secondary') },
    aria: { enabled: true, label: { description: `${column.label}，单系列柱状图；精确原值与缺失值请切换明细表读取。` } },
    grid: { left: 20, right: 20, top: 32, bottom: 24, containLabel: true },
    xAxis: view.horizontal ? numeric : category,
    yAxis: view.horizontal ? category : numeric,
    tooltip: {
      trigger: 'axis', renderMode: 'richText', confine: true,
      backgroundColor: color('--color-surface-elevated'),
      borderColor: color('--color-border-strong'),
      textStyle: { color: color('--color-text'), fontFamily: color('--font-sans'), lineHeight: 22 },
      padding: [10, 14],
      axisPointer: { type: 'shadow', shadowStyle: { color: color('--color-row-hover') } },
      formatter(parameters) {
        const item = Array.isArray(parameters) ? parameters[0] : parameters
        if (!item || !Number.isInteger(item.dataIndex)) return ''
        const row = rows[item.dataIndex]?.row
        if (!row) return ''
        return `${plain(row[block.xKey] ?? '')}\n${plain(column.label)}：${plain(row[series.columnKey] ?? '未返回')}\n${plain(column.unit ?? '单位未确认')} · ${column.precision === 'approximate' ? '近似值' : '原始数值'}`
      },
    },
    series: [{ name: column.label, type: 'bar', data: values, barMaxWidth: 40,
      label: { show: view.labels, position: view.horizontal ? 'right' : 'top', color: color('--color-text'),
        formatter: item => plain(rows[item.dataIndex]?.raw ?? '') },
      labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' },
      emphasis: { itemStyle: { color: color('--color-primary-hover') } },
      itemStyle: { color: color('--color-primary'), borderRadius: view.horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0] } }],
  }
  const chart = init(element, undefined, { renderer: 'canvas' })
  try { chart.setOption(option, { notMerge: true }) } catch (error) { chart.dispose(); throw error }
  chart.on('click', 'series.bar', event => {
    const selected = rows[event.dataIndex]
    if (selected) view.select(selected.index)
  })
  return chart
}
