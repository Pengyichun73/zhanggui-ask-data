import { specLabel, type CatalogDetail, type CatalogSpecification, type SpecFilter } from './types'

export function scaledDecimal(value: unknown) {
  if (typeof value !== 'string' || !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole + fraction.padEnd(8, '0'))
}

export function requirementVerdict(condition: SpecFilter, spec?: CatalogSpecification) {
  if (!spec || !spec.filterable || !spec.comparable || spec.quality !== 'known' || !spec.source_title || !spec.source_excerpt || condition.unit !== spec.canonical_unit) return '待核对'
  let matches: boolean
  if (spec.value_type === 'number') {
    const actual = scaledDecimal(spec.value)
    const expected = scaledDecimal(condition.value)
    if (actual === null || expected === null) return '待核对'
    matches = condition.operator === 'gte' ? actual >= expected : condition.operator === 'lte' ? actual <= expected : actual === expected
  } else {
    if (condition.operator !== 'eq' || spec.value === null || typeof spec.value !== typeof condition.value) return '待核对'
    matches = spec.value === condition.value
  }
  return matches ? '满足' : '不满足'
}

const units: Record<string, { dimension: string; multiplier: bigint; scale: number }> = {
  mm: { dimension: 'length', multiplier: 1n, scale: 3 }, cm: { dimension: 'length', multiplier: 1n, scale: 2 },
  m: { dimension: 'length', multiplier: 1n, scale: 0 }, in: { dimension: 'length', multiplier: 254n, scale: 4 },
  g: { dimension: 'mass', multiplier: 1n, scale: 3 }, kg: { dimension: 'mass', multiplier: 1n, scale: 0 },
  mW: { dimension: 'power', multiplier: 1n, scale: 3 }, W: { dimension: 'power', multiplier: 1n, scale: 0 },
  kW: { dimension: 'power', multiplier: 1000n, scale: 0 }, px: { dimension: 'pixels', multiplier: 1n, scale: 0 },
}
function numeric(spec: CatalogSpecification): string | undefined {
  if (typeof spec.value !== 'string' || !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(spec.value)) return
  const [integer = '', fraction = ''] = spec.value.split('.')
  const unit = spec.canonical_unit === null ? { dimension: 'unitless', multiplier: 1n, scale: 0 } : units[spec.canonical_unit]
  if (!unit) return
  let value = BigInt(integer + fraction) * unit.multiplier
  let scale = fraction.length + unit.scale
  while (scale > 0 && value % 10n === 0n) { value /= 10n; scale-- }
  return `${unit.dimension}:${value}:${scale}`
}
export interface ComparisonRow {
  id: string; label: string; status: 'same' | 'different' | 'incomplete' | 'incomparable'
  statusLabel: string; values: { text: string; spec?: CatalogSpecification }[]
}
export function compareSpecifications(details: CatalogDetail[]): { reason: string; rows: ComparisonRow[] } {
  if (details.length < 2 || details.length > 4) return { reason: '请选择2至4个同类目录型号；不会自动补齐商品。', rows: [] }
  if (new Set(details.map(item => item.sku_id)).size !== details.length) return { reason: '对比型号不能重复。', rows: [] }
  if (new Set(details.map(item => item.category_id)).size !== 1) return { reason: '跨类目型号可以加入选型清单，但不进行规格对比或优劣排名。', rows: [] }
  const attributes = new Map(details.flatMap(item => item.specifications.filter(spec => spec.comparable).map(spec => [spec.id, spec] as const)))
  const rows = [...attributes.values()].sort((first, second) => first.display_order - second.display_order || first.id.localeCompare(second.id)).map(attribute => {
    const specs = details.map(item => item.specifications.find(spec => spec.id === attribute.id))
    let status: ComparisonRow['status'] = 'same'
    if (specs.some(spec => !spec || spec.quality !== 'known')) status = 'incomplete'
    else if (specs.some(spec => !spec!.comparable || spec!.value_type !== attribute.value_type || spec!.category_id !== attribute.category_id || spec!.key !== attribute.key)) status = 'incomparable'
    else {
      const values = specs.map(spec => spec!.value_type === 'number' ? numeric(spec!) : `${spec!.value_type}:${spec!.value}`)
      if (values.some(value => value === undefined)) status = 'incomparable'
      else if (attribute.value_type === 'number' && new Set(values.map(value => value!.split(':')[0])).size > 1) status = 'incomparable'
      else if (new Set(values).size > 1) status = 'different'
    }
    return { id: attribute.id, label: attribute.label, status,
      statusLabel: { same: '相同', different: '不同（不代表更优）', incomplete: '资料未齐', incomparable: '定义或单位不可直接比较' }[status],
      values: specs.map(spec => ({ text: spec ? specLabel(spec) : '未提供', spec })) }
  })
  return { reason: rows.length ? '' : '这些型号没有已登记的可对齐规格，不能生成对比结论。', rows }
}
