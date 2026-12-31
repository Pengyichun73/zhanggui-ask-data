import { scopedStorageKey } from './storage-scope'

export type TableDensity = 'standard' | 'compact'

export interface CsvColumn<Row> {
  label: string
  value: (row: Row) => string | number | boolean | null | undefined
}

const DENSITY_KEY = 'zhanggui.records-density.v1'

export function readRecordsDensity(): TableDensity {
  try {
    const stored = localStorage.getItem(scopedStorageKey(DENSITY_KEY))
    return stored === 'compact' ? 'compact' : 'standard'
  } catch {
    return 'standard'
  }
}

export function saveRecordsDensity(density: TableDensity): void {
  try {
    localStorage.setItem(scopedStorageKey(DENSITY_KEY), density)
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

function escapeCsvCell(raw: string | number | boolean | null | undefined): string {
  if (raw === null || raw === undefined) return ''
  const text = String(raw)
  if (!text) return ''
  const needsQuotes = /[",\r\n]/.test(text)
  const safe = /^[=+\-@]/.test(text) ? `'${text}` : text
  return needsQuotes ? `"${safe.replace(/"/g, '""')}"` : safe
}

export function buildRecordsCsv<Row>(rows: readonly Row[], columns: readonly CsvColumn<Row>[]): string {
  const header = columns.map(column => escapeCsvCell(column.label)).join(',')
  const body = rows.map(row => columns.map(column => escapeCsvCell(column.value(row))).join(','))
  return `\uFEFF${[header, ...body].join('\r\n')}`
}

export function downloadRecordsCsv<Row>(
  filename: string,
  rows: readonly Row[],
  columns: readonly CsvColumn<Row>[],
): void {
  const csv = buildRecordsCsv(rows, columns)
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename.endsWith('.csv') ? filename : `${filename}.csv`
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
