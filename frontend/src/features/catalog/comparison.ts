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
  id: string
  label: string
  status: 'same' | 'different' | 'incomplete' | 'incomparable'
  statusLabel: string
  isCommon: boolean
  knownCount: number
  values: { text: string; missing?: boolean; spec?: CatalogSpecification }[]
}

function normalizeAttrKey(spec: CatalogSpecification): string {
  // Align attributes across categories by canonical key or normalized label
  const key = (spec.key || '').trim().toLowerCase()
  const label = (spec.label || '').trim().toLowerCase()
  return key || label || spec.id
}

export function compareSpecifications(details: CatalogDetail[]): { reason: string; rows: ComparisonRow[] } {
  if (details.length < 2 || details.length > 4) {
    return { reason: '请选择 2 至 4 个目录型号进行对比；不会自动补齐商品。', rows: [] }
  }
  if (new Set(details.map(item => item.sku_id)).size !== details.length) {
    return { reason: '对比型号不能重复。', rows: [] }
  }

  // Collect only attributes that at least ONE compared product actually has (quality === 'known')
  const attrMap = new Map<string, { rep: CatalogSpecification; specsBySku: (CatalogSpecification | undefined)[] }>()
  for (let i = 0; i < details.length; i++) {
    for (const spec of details[i].specifications) {
      if (spec.quality !== 'known') continue
      const groupKey = normalizeAttrKey(spec)
      let entry = attrMap.get(groupKey)
      if (!entry) {
        entry = { rep: spec, specsBySku: new Array(details.length).fill(undefined) }
        attrMap.set(groupKey, entry)
      }
      if (!entry.specsBySku[i]) {
        entry.specsBySku[i] = spec
      }
    }
  }

  const rows: ComparisonRow[] = [...attrMap.entries()].map(([groupKey, { rep, specsBySku }]) => {
    const knownCount = specsBySku.filter(Boolean).length
    const isCommon = knownCount === details.length
    let status: ComparisonRow['status'] = 'same'
    if (!isCommon) {
      status = 'incomplete'
    } else if (specsBySku.some(spec => !spec || spec.value_type !== rep.value_type)) {
      status = 'incomparable'
    } else {
      const values = specsBySku.map(spec =>
        spec!.value_type === 'number' ? numeric(spec!) : `${spec!.value_type}:${spec!.value}`,
      )
      if (values.some(value => value === undefined)) status = 'incomparable'
      else if (rep.value_type === 'number' && new Set(values.map(value => value!.split(':')[0])).size > 1) status = 'incomparable'
      else if (new Set(values).size > 1) status = 'different'
    }

    return {
      id: groupKey,
      label: rep.label,
      status,
      statusLabel: {
        same: '一致',
        different: '差异',
        incomplete: '部分商品拥有',
        incomparable: '口径不同',
      }[status],
      isCommon,
      knownCount,
      values: specsBySku.map(spec =>
        spec
          ? { text: specLabel(spec), missing: false, spec }
          : { text: '该商品没有此属性', missing: true, spec: undefined },
      ),
    }
  })

  // Sort: common attributes (all compared products have it) FIRST, then by knownCount desc, then label
  rows.sort((a, b) => {
    if (a.isCommon !== b.isCommon) return a.isCommon ? -1 : 1
    if (a.knownCount !== b.knownCount) return b.knownCount - a.knownCount
    return a.label.localeCompare(b.label, 'zh-CN')
  })

  return {
    reason: rows.length ? '' : '当前所选型号均暂无已核实或大模型识别的规格属性，无法生成对比表。',
    rows,
  }
}
