import type { CatalogQuery, SpecFilter } from './types'
import { PAGE_SIZE } from '../../services/pagination'

export const catalogId = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/
const decimal = /^-?\d{1,16}(?:\.\d{1,8})?$/
export function parseCatalogQuery(params: URLSearchParams): CatalogQuery {
  if (params.toString().length > 8000) throw new Error('筛选地址过长，请精简条件后重试。')
  const allowed = new Set(['q', 'category_id', 'domain', 'brand', 'brands', 'doc_status', 'limit', 'offset', 'sort', 'filters', 'page', 'pageSize'])
  for (const key of params.keys()) if (!allowed.has(key) || key !== 'brands' && params.getAll(key).length !== 1) throw new Error('目录地址包含未知或重复条件，请清空后重新选择。')
  const q = params.get('q')?.trim() ?? ''
  const category_id = params.get('category_id') || null
  const domain = params.get('domain') || null
  const brand = params.get('brand') || null
  const brands = [...new Set(params.getAll('brands').map(value => value.trim()).filter(Boolean))]
  const doc_status = params.get('doc_status') ?? 'all'
  const sort = params.get('sort') ?? 'name_asc'
  function integer(key: string, fallback: number, minimum: number, maximum: number) {
    const raw = params.get(key)
    if (raw === null) return fallback
    const value = Number(raw)
    if (!/^(0|[1-9]\d*)$/.test(raw) || !Number.isSafeInteger(value) || value < minimum || value > maximum) throw new Error('分页条件无效。')
    return value
  }
  if (q.length > 200 || category_id !== null && !catalogId.test(category_id) || domain !== null && !catalogId.test(domain)
    || brand !== null && brand.length > 128 || brands.length > 20 || brands.some(value => value.length > 128)
    || !['all', 'archived', 'kb_manual', 'source_only'].includes(doc_status)
    || !['name_asc', 'model_asc', 'brand_asc', 'completeness_desc'].includes(sort)) throw new Error('目录搜索或排序条件无效。')
  const raw = params.get('filters') ?? '[]'
  if (raw.length > 8000) throw new Error('规格筛选过长。')
  let filters: unknown
  try { filters = JSON.parse(raw) } catch { throw new Error('规格筛选格式无效。') }
  if (!Array.isArray(filters) || filters.length > 10) throw new Error('最多支持10项规格条件。')
  const seen = new Set<string>()
  for (const filter of filters) {
    if (filter && typeof filter === 'object') {
      if (filter.operator === undefined) filter.operator = 'eq'
      if (filter.unit === undefined) filter.unit = null
    }
    if (!filter || typeof filter !== 'object' || Object.keys(filter).some(key => !['attribute_id', 'operator', 'value', 'unit'].includes(key))
      || typeof filter.attribute_id !== 'string' || !catalogId.test(filter.attribute_id) || !['eq', 'gte', 'lte'].includes(filter.operator)
      || !['string', 'boolean'].includes(typeof filter.value) || typeof filter.value === 'string' && filter.value.length > 255
      || filter.unit !== null && (typeof filter.unit !== 'string' || filter.unit.length > 32)) throw new Error('规格筛选内容无效。')
    if (filter.operator !== 'eq' && (typeof filter.value !== 'string' || !decimal.test(filter.value))) throw new Error('范围条件需要十进制数字。')
    const key = `${filter.attribute_id}:${filter.operator}`
    if (seen.has(key)) throw new Error('同一属性和操作不能重复。')
    seen.add(key)
  }
  if (filters.length && !category_id) throw new Error('规格筛选需要先选择类目。')
  if ((params.has('page') || params.has('pageSize')) && (params.has('limit') || params.has('offset'))) throw new Error('不能混用两套分页参数。')
  const aliases = params.has('page') || params.has('pageSize')
  const requestedLimit = aliases ? integer('pageSize', PAGE_SIZE, 1, 99) : integer('limit', PAGE_SIZE, 1, 99)
  const limit = PAGE_SIZE
  const offset = aliases ? (integer('page', 1, 1, 1000001) - 1) * limit : Math.floor(integer('offset', 0, 0, 1000000) / requestedLimit) * limit
  if (offset > 1000000) throw new Error('分页超出当前目录读取范围。')
  return { q, category_id, domain, brand, brands, doc_status: doc_status as CatalogQuery['doc_status'], sort: sort as CatalogQuery['sort'], limit, offset, filters: filters as SpecFilter[] }
}
export function catalogParams(query: CatalogQuery): URLSearchParams {
  const params = new URLSearchParams()
  if (query.q) params.set('q', query.q.trim())
  if (query.category_id) params.set('category_id', query.category_id)
  if (query.domain) params.set('domain', query.domain)
  if (query.brand) params.set('brand', query.brand)
  for (const brand of [...new Set(query.brands ?? [])]) params.append('brands', brand)
  if (query.doc_status && query.doc_status !== 'all') params.set('doc_status', query.doc_status)
  if (query.limit !== PAGE_SIZE) params.set('limit', String(query.limit))
  if (query.offset) params.set('offset', String(query.offset))
  if (query.sort !== 'name_asc') params.set('sort', query.sort)
  if (query.filters.length) params.set('filters', JSON.stringify(query.filters))
  parseCatalogQuery(params)
  return params
}
export function catalogHref(query: CatalogQuery): string {
  const search = catalogParams(query).toString()
  return `#/catalog${search ? '?' + search : ''}`
}
