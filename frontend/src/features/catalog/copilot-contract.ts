import type { CatalogQuery, SpecFilter } from './types'
import { PAGE_SIZE } from '../../services/pagination'
import { catalogId, catalogParams, parseCatalogQuery } from './catalog-query'

export interface CatalogContext {
  schema_version: 'catalog-context.v1'; context_id: string; context_version: number
  binding: 'unbound' | 'following' | 'pinned'; view: 'catalog' | 'product' | 'comparison'
  sku_ids: string[]; category_id: string | null; q: string; filters: SpecFilter[]
  domain?: string | null; brand?: string | null; doc_status?: CatalogQuery['doc_status']
  sort: CatalogQuery['sort']; offset: number; limit: number
}
export interface ProductCardItem {
  skuId: string; name: string; brand: string; modelCode: string; catalogVersion: number
  specificationSummary: string[]; documentCount: number
  categoryId?: string; coverStatus?: 'loading' | 'ready' | 'fallback'; coverUrl?: string | null
}
export type StorefrontAction =
  | { kind: 'open_product'; skuId: string }
  | { kind: 'highlight_spec'; skuId: string; attributeId: string }
  | { kind: 'apply_filters'; filters: Pick<CatalogQuery, 'category_id' | 'q' | 'filters' | 'domain' | 'brand' | 'doc_status'> }
  | { kind: 'open_comparison'; skuIds: string[] }
export interface ProductCardsBlock { type: 'product_cards'; schemaVersion: 'catalog-blocks.v1'; items: ProductCardItem[]; fallbackText: string }
export interface UiActionBlock {
  type: 'ui_action'; schemaVersion: 'storefront-actions.v1'; actionId: string; contextId: string; contextVersion: number
  action: StorefrontAction; fallbackText: string
}
export type CatalogBlock = ProductCardsBlock | UiActionBlock
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value)
const bounded = (value: unknown, maximum: number): value is string => typeof value === 'string' && value.length > 0 && value.length <= maximum
const id = (value: unknown): value is string => typeof value === 'string' && catalogId.test(value)
const exact = (value: Record<string, unknown>, keys: string[]) => Object.keys(value).every(key => keys.includes(key))
const identifiers = (value: unknown, minimum: number, maximum: number): value is string[] => Array.isArray(value) && value.length >= minimum
  && value.length <= maximum && value.every(id) && new Set(value).size === value.length

export function readStorefrontAction(value: unknown): StorefrontAction | undefined {
  if (!object(value)) return
  if (value.kind === 'open_product' && id(value.skuId) && exact(value, ['kind', 'skuId'])) return value as unknown as StorefrontAction
  if (value.kind === 'highlight_spec' && id(value.skuId) && id(value.attributeId) && exact(value, ['kind', 'skuId', 'attributeId'])) return value as unknown as StorefrontAction
  if (value.kind === 'open_comparison' && identifiers(value.skuIds, 2, 4) && exact(value, ['kind', 'skuIds'])) return value as unknown as StorefrontAction
  if (value.kind === 'apply_filters' && object(value.filters) && exact(value, ['kind', 'filters']) && exact(value.filters, ['category_id', 'q', 'filters', 'domain', 'brand', 'doc_status'])) {
    try {
      const candidate = value.filters
      if (typeof candidate.q !== 'string' || candidate.category_id !== null && !id(candidate.category_id) || !Array.isArray(candidate.filters)) return
      if (candidate.domain !== undefined && candidate.domain !== null && !id(candidate.domain)
        || candidate.brand !== undefined && candidate.brand !== null && (typeof candidate.brand !== 'string' || !candidate.brand.length || candidate.brand.length > 128)
        || candidate.doc_status !== undefined && !['all', 'archived', 'kb_manual', 'source_only'].includes(String(candidate.doc_status))) return
      const query = { ...candidate, limit: PAGE_SIZE, offset: 0, sort: 'name_asc' } as CatalogQuery
      const parsed = parseCatalogQuery(catalogParams(query))
      return { kind: 'apply_filters', filters: { category_id: parsed.category_id, q: parsed.q, filters: parsed.filters, domain: parsed.domain, brand: parsed.brand, doc_status: parsed.doc_status } }
    } catch { return }
  }
}

export function readCatalogContext(value: unknown): CatalogContext | undefined {
  if (!object(value) || value.schema_version !== 'catalog-context.v1' || typeof value.context_id !== 'string'
    || !/^[A-Za-z0-9_-]{16,64}$/.test(value.context_id) || !Number.isSafeInteger(value.context_version) || Number(value.context_version) < 1
    || !['unbound', 'following', 'pinned'].includes(String(value.binding)) || !['catalog', 'product', 'comparison'].includes(String(value.view))
    || !identifiers(value.sku_ids, 0, 4) || value.binding === 'unbound' && value.sku_ids.length || value.binding === 'pinned' && !value.sku_ids.length) return
  if (value.view === 'product' && value.binding !== 'unbound' && value.sku_ids.length !== 1 || value.view === 'comparison' && value.sku_ids.length < 2) return
  const action = readStorefrontAction({ kind: 'apply_filters', filters: { category_id: value.category_id, q: value.q, filters: value.filters, domain: value.domain, brand: value.brand, doc_status: value.doc_status } })
  if (!action || action.kind !== 'apply_filters') return
  let pagination: CatalogQuery
  try { pagination = parseCatalogQuery(catalogParams({ ...action.filters, sort: value.sort as CatalogQuery['sort'], offset: Number(value.offset), limit: Number(value.limit) })) } catch { return }
  return { schema_version: 'catalog-context.v1', context_id: value.context_id, context_version: Number(value.context_version),
    binding: value.binding as CatalogContext['binding'], view: value.view as CatalogContext['view'], sku_ids: value.sku_ids,
    ...action.filters, sort: pagination.sort, offset: pagination.offset, limit: pagination.limit }
}

export function readCatalogBlock(value: Record<string, unknown>): CatalogBlock | undefined {
  if (!bounded(value.fallbackText, 2000)) return
  const metadata = ['id', 'order', 'deliveryVersion', 'deliveryState']
  if (!exact(value, [...metadata, ...(value.type === 'product_cards' ? ['type', 'schemaVersion', 'items', 'fallbackText']
    : ['type', 'schemaVersion', 'actionId', 'contextId', 'contextVersion', 'action', 'fallbackText'])])) return
  if (value.type === 'product_cards' && value.schemaVersion === 'catalog-blocks.v1' && Array.isArray(value.items)
    && value.items.length >= 1 && value.items.length <= 6 && value.items.every(item => object(item) && exact(item, ['skuId', 'name', 'brand', 'modelCode', 'catalogVersion', 'specificationSummary', 'documentCount', 'categoryId', 'coverStatus', 'coverUrl']) && id(item.skuId)
      && (item.categoryId == null || id(item.categoryId)) && (item.coverStatus === undefined || ['loading','ready','fallback'].includes(String(item.coverStatus)))
      && (item.coverStatus === 'ready' ? typeof item.coverUrl === 'string' && item.coverUrl.startsWith(`/media/catalog/skus/${item.skuId}/cover?v=`) && /^[a-f0-9]{8}$/.test(item.coverUrl.split('/cover?v=')[1]) && item.coverUrl.length === `/media/catalog/skus/${item.skuId}/cover?v=`.length + 8 : item.coverUrl == null)
      && bounded(item.name, 255) && bounded(item.brand, 128) && bounded(item.modelCode, 191)
      && Number.isSafeInteger(item.catalogVersion) && Number(item.catalogVersion) >= 1
      && Number.isInteger(item.documentCount) && Number(item.documentCount) >= 0 && Number(item.documentCount) <= 50
      && Array.isArray(item.specificationSummary) && item.specificationSummary.length <= 4 && item.specificationSummary.every(text => bounded(text, 512)))
    && new Set(value.items.map(item => item.skuId)).size === value.items.length) return value as unknown as ProductCardsBlock
  if (value.type === 'ui_action' && value.schemaVersion === 'storefront-actions.v1' && id(value.actionId)
    && typeof value.contextId === 'string' && /^[A-Za-z0-9_-]{16,64}$/.test(value.contextId)
    && Number.isSafeInteger(value.contextVersion) && Number(value.contextVersion) >= 1) {
    const action = readStorefrontAction(value.action)
    if (action) return { ...value, action } as unknown as UiActionBlock
  }
}
