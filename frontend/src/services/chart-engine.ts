import { init, use, type ComposeOption } from 'echarts/core'
import { BarChart, type BarSeriesOption } from 'echarts/charts'
import { AriaComponent, GridComponent, TooltipComponent, type AriaComponentOption, type GridComponentOption, type TooltipComponentOption } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { prefersReducedMotion } from './motion'
import type { AnalyticsDataset, Block } from '../types'

use([BarChart, GridComponent, TooltipComponent, AriaComponent, CanvasRenderer])
type BarOption = ComposeOption<BarSeriesOption | GridComponentOption | TooltipComponentOption | AriaComponentOption>
const plain = (value: string) => value.replace(/{/g, '｛').replace(/}/g, '｝')

export function createBarChart(element: HTMLElement, dataset: AnalyticsDataset, block: Extract<Block, { type: 'chart' }>) {
  const series = block.series[0]
  const column = dataset.columns.find(column => column.key === series?.columnKey)
  if (!series || !column) throw new Error('Chart column unavailable')
  const style = getComputedStyle(element)
  const color = (name: string) => style.getPropertyValue(name).trim()
  const labels = dataset.rows.map(row => row[block.xKey] ?? '')
  const values = dataset.rows.map(row => row[series.columnKey] === null ? null : Number(row[series.columnKey]))
  const option: BarOption = {
    animation: !prefersReducedMotion(),
    animationDuration: 420,
    animationEasing: 'cubicOut',
    textStyle: { fontFamily: color('--font-sans'), color: color('--color-secondary') },
    aria: { enabled: true, label: { description: `${column.label}，单系列柱状图；精确原值与缺失值请切换明细表读取。` } },
    grid: { left: 20, right: 20, top: 32, bottom: 24, containLabel: true },
    xAxis: { type: 'category', data: labels.map(plain), axisLabel: { color: color('--color-secondary'), hideOverlap: true, width: 80, overflow: 'truncate' }, axisLine: { lineStyle: { color: color('--color-border-strong') } }, axisTick: { alignWithLabel: true } },
    yAxis: { type: 'value', axisLabel: { color: color('--color-secondary') }, splitLine: { lineStyle: { type: 'dashed', width: 1, color: color('--color-border-strong') } } },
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
        const row = dataset.rows[item.dataIndex]
        if (!row) return ''
        return `${plain(row[block.xKey] ?? '')}\n${plain(column.label)}：${plain(row[series.columnKey] ?? '未返回')}\n${plain(column.unit ?? '单位未确认')} · ${column.precision === 'approximate' ? '近似值' : '原始数值'}`
      },
    },
    series: [{ name: column.label, type: 'bar', data: values, barMaxWidth: 40,
      emphasis: { itemStyle: { color: color('--color-primary-hover') } },
      itemStyle: { color: color('--color-primary'), borderRadius: [4, 4, 0, 0] } }],
  }
  const chart = init(element, undefined, { renderer: 'canvas' })
  try { chart.setOption(option, { notMerge: true }) } catch (error) { chart.dispose(); throw error }
  return chart
}
