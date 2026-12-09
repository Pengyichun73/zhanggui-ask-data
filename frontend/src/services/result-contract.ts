import type { AnalyticsDataset, Block } from '../types'
import { readCatalogBlock } from '../features/catalog/copilot-contract'
import { readFigure } from './figures'

const numeric = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?$/
const string = (value: unknown): value is string => typeof value === 'string'
const nullableString = (value: unknown): value is string | null => value === null || string(value)
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every(string)
const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
const unsupported = (reason: Extract<Block, { type: 'unsupported' }>['reason']): Block => ({ type: 'unsupported', reason })

function dataset(value: unknown, table: Extract<Block, { type: 'table' }>): AnalyticsDataset | undefined {
  if (!/^analytics-[0-9a-f]{16}$/.test(table.id ?? '')) return
  if (!record(value) || value.schemaVersion !== 'analytics-blocks.v1' || value.policyVersion !== 'analytics-semantics.v1') return
  if (!Array.isArray(value.columns) || !value.columns.length || value.columns.length > 6 || !Array.isArray(value.rows) || !value.rows.length || value.rows.length > 5000) return
  const keys = table.columns.map(column => column.key)
  if (new Set(keys).size !== keys.length || value.columns.length !== keys.length || value.rows.length !== table.rows.length
    || value.returnedRows !== value.rows.length || value.truncated !== table.truncated || table.rowCount !== value.rows.length) return
  for (const [index, column] of value.columns.entries()) {
    if (!record(column) || column.key !== keys[index] || !string(column.label) || !nullableString(column.unit) || !nullableString(column.metricId)) return
    if (column.dataType === 'category') {
      if (column.precision !== 'not_applicable' || column.metricId !== null || column.unit !== null) return
    } else if (!['integer', 'decimal', 'float'].includes(String(column.dataType)) || !['exact', 'approximate'].includes(String(column.precision)) || !string(column.metricId) || !column.metricId) return
    if (column.dataType === 'float' && column.precision !== 'approximate') return
  }
  let textBytes = 0
  const encoder = new TextEncoder()
  for (const [index, row] of value.rows.entries()) {
    if (!record(row) || Object.keys(row).length !== keys.length) return
    for (const column of value.columns) {
      const cell = row[column.key]
      if (!nullableString(cell) || !Object.hasOwn(row, column.key) || table.rows[index]?.[column.key] !== (cell ?? '')) return
      if (cell !== null) {
        if (cell.length > 512 * 1024) return
        textBytes += encoder.encode(cell).byteLength
        if (textBytes > 512 * 1024) return
      }
      if (column.dataType !== 'category' && cell !== null && (cell.length > 128 || !numeric.test(cell))) return
      if (column.dataType === 'integer' && cell !== null && !/^-?(?:0|[1-9]\d*)$/.test(cell)) return
      if (column.dataType === 'float' && cell !== null && !Number.isFinite(Number(cell))) return
    }
  }
  const scope = value.scope
  if (!record(scope) || scope.domain !== 'zg_dw' || !string(scope.factGrain) || !string(scope.timeBasis)
    || !nullableString(scope.whereSql) || !strings(scope.joinsSql) || !strings(scope.groupBySql) || !strings(scope.orderBySql) || !nullableString(scope.limitSql)
    || !nullableString(scope.databaseDate) || !nullableString(scope.sessionTimeZone) || !nullableString(scope.systemTimeZone)) return
  return value as unknown as AnalyticsDataset
}

function legacy(value: Record<string, unknown>, extensionsAllowed: boolean): Block {
  if (value.type === 'figure_gallery' && Array.isArray(value.figures)) {
    const status = value.status
    const page = value.sourcePage
    const sourcePage = record(page) && typeof page.documentId === 'string' && /^[a-f0-9]{64}$/.test(page.documentId) && Number.isSafeInteger(page.page) && Number(page.page) > 0 ? {documentId: page.documentId, page: Number(page.page)} : undefined
    return { type: 'figure_gallery', sourcePage, ...(status === 'loading' || status === 'fallback' || status === 'empty' || status === 'ready' ? {status} : {}), figures: value.figures.flatMap(item => { const figure = readFigure(item); return figure ? [figure] : [] }) }
  }
  if (value.type === 'product_cards' || value.type === 'ui_action') return (extensionsAllowed ? readCatalogBlock(value) : undefined)
    ?? { type: 'text', text: typeof value.fallbackText === 'string' ? value.fallbackText.slice(0, 2000) : '商品扩展展示不可用，请重新咨询。' }
  if (value.type === 'text' && string(value.text)) {
    const references = Array.isArray(value.citations) && value.citations.every(reference => record(reference)
      && Number.isSafeInteger(reference.number) && Number(reference.number) > 0 && string(reference.id) && string(reference.documentId)
      && (reference.revisionId === undefined || string(reference.revisionId))
      && [reference.pageStart, reference.pageEnd].every(page => page === undefined || Number.isSafeInteger(page))) ? value.citations : undefined
    return { type: 'text', text: value.text, ...(references ? { citations: references as Extract<Block, { type: 'text' }>['citations'] } : {}) }
  }
  if (value.type === 'sql' && string(value.sql)) return { type: 'sql', sql: value.sql }
  if (value.type === 'table' && Array.isArray(value.columns) && value.columns.every(column => record(column) && string(column.key) && string(column.label))
    && Array.isArray(value.rows) && value.rows.every(row => record(row) && Object.values(row).every(string)) && typeof value.truncated === 'boolean') {
    if (value.rowCount !== undefined && (!Number.isSafeInteger(value.rowCount) || Number(value.rowCount) < 0)) return unsupported('invalid_block')
    const table = { type: 'table', columns: value.columns, rows: value.rows, truncated: value.truncated,
      ...(Number.isSafeInteger(value.rowCount) && Number(value.rowCount) >= 0 ? { rowCount: value.rowCount } : {}),
      ...(string(value.id) ? { id: value.id } : {}) } as Extract<Block, { type: 'table' }>
    const typed = extensionsAllowed ? dataset(value.dataset, table) : undefined
    return typed ? { ...table, dataset: typed } : table
  }
  const citation = value.citation
  if (value.type === 'citation' && record(citation) && ['id', 'title', 'section', 'text', 'documentId'].every(key => string(citation[key]))) return value as unknown as Block
  if (value.type === 'artifact' && string(value.name) && string(value.content)) return value as unknown as Block
  if (value.type === 'options' && string(value.prompt) && Array.isArray(value.options)
    && value.options.every(option => record(option) && string(option.id) && string(option.label)) && record(value.target)) {
    if ((value.target.kind === 'input' && string(value.target.interactionId) && Number.isSafeInteger(value.target.interactionVersion))
      || (value.target.kind === 'service' && string(value.target.actionId) && Number.isSafeInteger(value.target.serviceVersion))) return value as unknown as Block
  }
  return unsupported(value.type === 'unsupported' && ['unsupported_type', 'unsupported_version', 'invalid_block'].includes(String(value.reason))
    ? value.reason as Extract<Block, { type: 'unsupported' }>['reason'] : 'invalid_block')
}

const deliveryCache = new WeakMap<object, { version: number; allowed: boolean; block: Block }>()

export function normalizeResultBlocks(value: unknown, extensionsAllowed = true): Block[] {
  if (!Array.isArray(value)) return []
  const blocks = value.map(block => {
    if (!record(block) || !string(block.type)) return unsupported('invalid_block')
    if (block.type === 'metric' || block.type === 'chart') return block
    if (!['text', 'sql', 'table', 'citation', 'artifact', 'options', 'unsupported', 'product_cards', 'ui_action', 'figure_gallery'].includes(block.type)) return unsupported('unsupported_type')
    const version = Number.isSafeInteger(block.deliveryVersion) ? Number(block.deliveryVersion) : 0
    const cached = version > 0 ? deliveryCache.get(block) : undefined
    if (cached?.version === version && cached.allowed === extensionsAllowed) return cached.block
    const normalized = legacy(block, extensionsAllowed)
    const delivered = { ...normalized,
      ...(string(block.id) ? { id: block.id } : {}),
      ...(Number.isSafeInteger(block.order) ? { order: Number(block.order) } : {}),
      ...(Number.isSafeInteger(block.deliveryVersion) ? { deliveryVersion: Number(block.deliveryVersion) } : {}),
      ...(block.deliveryState === 'streaming' || block.deliveryState === 'completed' ? { deliveryState: block.deliveryState } : {}) } as Block
    if (version > 0) deliveryCache.set(block, { version, allowed: extensionsAllowed, block: delivered })
    return delivered
  })
  const tables = blocks.filter((block): block is Extract<Block, { type: 'table' }> => block.type === 'table')
  return blocks.map(block => {
    if (block.type !== 'metric' && block.type !== 'chart') return block as Block
    const extension = block as Record<string, unknown>
    if (!extensionsAllowed || extension.schemaVersion !== 'analytics-blocks.v1') return unsupported('unsupported_version')
    if (!string(extension.tableId) || !/^analytics-[0-9a-f]{16}$/.test(extension.tableId)) return unsupported('invalid_block')
    const matching = tables.filter(table => table.id === extension.tableId)
    if (matching.length !== 1 || !matching[0]?.dataset) return unsupported('invalid_block')
    const data = matching[0].dataset
    const measure = (key: unknown, metricId: unknown) => string(key) && string(metricId) && data.columns.find(column => column.key === key && column.metricId === metricId && column.dataType !== 'category')
    if (extension.type === 'metric') {
      if (extension.rowIndex !== 0 || data.rows.length !== 1 || data.truncated || data.scope.groupBySql.length || data.columns.some(column => column.dataType === 'category') || !measure(extension.columnKey, extension.metricId)
        || !string(extension.columnKey) || data.rows[0]?.[extension.columnKey] == null) return unsupported('invalid_block')
    } else {
      if (extension.kind !== 'bar' || !string(extension.xKey) || !data.columns.some(column => column.key === extension.xKey && column.dataType === 'category')
        || data.columns.filter(column => column.dataType === 'category').length !== 1
        || data.scope.groupBySql.length !== 1 || !Array.isArray(extension.series) || extension.series.length !== 1
        || !extension.series.every(series => record(series) && measure(series.columnKey, series.metricId))) return unsupported('invalid_block')
      const labels = data.rows.map(row => row[String(extension.xKey)])
      if (labels.some(label => label == null) || new Set(labels).size !== labels.length) return unsupported('invalid_block')
      const columnKey = String(extension.series[0].columnKey)
      if (!data.rows.some(row => row[columnKey] !== null) || data.rows.some(row => row[columnKey] !== null && !plotSafe(row[columnKey]!))) return unsupported('invalid_block')
    }
    return block as unknown as Block
  })
}

function plotSafe(value: string): boolean {
  const number = Number(value)
  const coefficient = value.split(/[eE]/)[0]!
  const significant = coefficient.replace(/[-.]/g, '').replace(/^0+|0+$/g, '')
  return Number.isFinite(number) && Math.abs(number) <= Number.MAX_SAFE_INTEGER
    && (number !== 0 || !/[1-9]/.test(coefficient)) && significant.length <= 15
}

export function readResultBlocks(value: unknown): Block[] {
  if (!record(value)) return []
  return normalizeResultBlocks(value.blocks, value.schema_version === undefined || value.schema_version === 'analytics-result.v1')
}
