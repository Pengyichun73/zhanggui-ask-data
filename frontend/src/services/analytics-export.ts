import type { AnalyticsDataset } from '../types'

function textCell(value: string | null): string {
  if (value === null || value === '') return '""'
  return `"'${value.replace(/"/g, '""')}"`
}

export function analyticsCsv(dataset: AnalyticsDataset): string {
  const rows = [dataset.columns.map(column => column.label), ...dataset.rows.map(row => dataset.columns.map(column => row[column.key] ?? null))]
  return '\uFEFF' + rows.map(row => row.map(textCell).join(',')).join('\r\n') + '\r\n'
}
