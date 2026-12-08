import { PlatformApi, PlatformApiError } from './api'
import { resolveBaseUrl } from './analytics'
import { catalogParams, catalogId } from '../features/catalog/catalog-query'
import type { CatalogAttribute, CatalogCategory, CatalogDetail, CatalogDocument, CatalogPage, CatalogQuery, CatalogSku, CatalogSpecification } from '../features/catalog/types'

const api = new PlatformApi(resolveBaseUrl())
const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
const text = (value: unknown): value is string => typeof value === 'string'
const nullableText = (value: unknown) => value === null || text(value)
const integer = (value: unknown) => Number.isSafeInteger(value) && Number(value) >= 0
const validId = (value: unknown) => text(value) && catalogId.test(value)
function invalid(): never { throw new PlatformApiError('目录响应结构无效，请联系维护者核对。', 'CATALOG_RESPONSE_INVALID', 502) }
export function vendorLink(value: unknown): string | null {
  if (value === null) return null
  if (!text(value) || value.length > 2048 || /[\s\u0000-\u001f\u007f]/.test(value)) return invalid()
  try {
    const url = new URL(value)
    if (url.protocol === 'https:' && !url.username && !url.password && (!url.port || url.port === '443')
      && ['asus.com', 'tendacn.com', 'tenda.com.cn', 'lenovo.com'].some(host => url.hostname === host || url.hostname.endsWith('.' + host))) return value
  } catch {}
  return invalid()
}
function attribute(value: unknown): CatalogAttribute {
  if (!record(value) || !validId(value.id) || !validId(value.category_id) || !validId(value.key) || !text(value.label)
    || !['number', 'text', 'boolean'].includes(String(value.value_type)) || !nullableText(value.canonical_unit)
    || typeof value.filterable !== 'boolean' || typeof value.comparable !== 'boolean' || !integer(value.display_order)) return invalid()
  return value as unknown as CatalogAttribute
}
function specification(value: unknown): CatalogSpecification {
  const meta = attribute(value)
  if (!record(value) || !['known', 'unknown', 'not_applicable'].includes(String(value.quality))) return invalid()
  if (value.quality === 'known') {
    if (meta.value_type === 'boolean' ? typeof value.value !== 'boolean' : !text(value.value)) return invalid()
    if (meta.value_type === 'number' && !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(String(value.value))) return invalid()
  } else if (value.value !== null) return invalid()
  for (const key of ['raw_value', 'raw_unit', 'source_title', 'source_excerpt']) if (!nullableText(value[key])) return invalid()
  vendorLink(value.source_url)
  if ([value.page_start, value.page_end].some(page => page !== null && (!integer(page) || Number(page) < 1))) return invalid()
  if (value.page_end !== null && (value.page_start === null || Number(value.page_end) < Number(value.page_start))) return invalid()
  return value as unknown as CatalogSpecification
}
function sku(value: unknown): CatalogSku {
  if (!record(value) || !validId(value.sku_id) || !validId(value.category_id) || !['name', 'brand', 'model_code', 'category_name', 'source_title', 'source_note'].every(key => text(value[key]))
    || !integer(value.catalog_version) || Number(value.catalog_version) < 1 || !integer(value.document_count) || value.data_kind !== 'curated_reference'
    || !Array.isArray(value.specifications) || value.specifications.length > 50 || !nullableText(value.image_license)) return invalid()
  if (value.image_path !== null && (!text(value.image_path) || !/^\/catalog-media\/[A-Za-z0-9_/-]+\.(png|jpg|jpeg|webp|avif)$/.test(value.image_path) || value.image_path.includes('//'))) return invalid()
  vendorLink(value.source_url)
  vendorLink(value.image_source_url)
  if (value.image_path !== null && (!value.image_source_url || !value.image_license)) return invalid()
  return { ...value, specifications: value.specifications.map(specification) } as unknown as CatalogSku
}
function items(value: unknown): unknown[] {
  if (!record(value) || !Array.isArray(value.items)) return invalid()
  return value.items
}
export const catalogClient = {
  async categories(signal: AbortSignal): Promise<CatalogCategory[]> {
    const result = items(await api.getCatalogCategories(signal))
    if (result.length > 200) return invalid()
    return result.map(value => {
      if (!record(value) || !validId(value.id) || !text(value.name) || !validId(value.slug) || value.parent_id !== null && !validId(value.parent_id)
        || !Array.isArray(value.attributes) || value.attributes.length > 50) return invalid()
      const attributes = value.attributes.map(attribute)
      if (attributes.some(item => item.category_id !== value.id)) return invalid()
      return { ...value, attributes } as unknown as CatalogCategory
    })
  },
  async list(query: CatalogQuery, signal: AbortSignal): Promise<CatalogPage> {
    const value = await api.getCatalogSkus(catalogParams(query), signal)
    if (!record(value) || !integer(value.total) || value.limit !== query.limit || value.offset !== query.offset) return invalid()
    const rows = items(value)
    if (rows.length > query.limit || rows.length > Number(value.total)) return invalid()
    return { items: rows.map(sku), total: Number(value.total), limit: query.limit, offset: query.offset }
  },
  async detail(id: string, signal: AbortSignal): Promise<CatalogDetail> {
    const value = await api.getCatalogSku(id, signal)
    const base = sku(value)
    if (!record(value) || base.sku_id !== id || !text(value.description) || !nullableText(value.series) || !nullableText(value.variant_label)
      || !Array.isArray(value.legacy_links) || !value.legacy_links.every(item => record(item) && text(item.source_system) && text(item.source_sku_id) && text(item.basis) && typeof item.demo_mapping === 'boolean')) return invalid()
    return { ...value, ...base } as unknown as CatalogDetail
  },
  async documents(id: string, signal: AbortSignal): Promise<CatalogDocument[]> {
    const result = items(await api.getCatalogDocuments(id, signal))
    if (result.length > 50) return invalid()
    return result.map(value => {
      if (!record(value) || !validId(value.id) || !text(value.title) || !text(value.basis) || !['linked_unchecked', 'unlinked'].includes(String(value.archive_state))
        || value.original_available !== false || typeof value.confirmed !== 'boolean') return invalid()
      vendorLink(value.source_url)
      return value as unknown as CatalogDocument
    })
  },
}
