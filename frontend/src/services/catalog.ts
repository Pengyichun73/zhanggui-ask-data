import { PlatformApi, PlatformApiError } from './api'
import { resolveBaseUrl } from './analytics'
import { catalogParams, catalogId } from '../features/catalog/catalog-query'
import type { RequirementDraftResponse, RequirementItem } from '../features/catalog/types'
import type {
  CatalogAttribute,
  CatalogCategory,
  CatalogDetail,
  CatalogDocument,
  CatalogDomain,
  CatalogEvidencePreviewResponse,
  CatalogGallery,
  CatalogMetadata,
  CatalogPage,
  CatalogQuery,
  CatalogSku,
  CatalogSpecification,
  ProductImage,
  SelectionRankCheck,
  SelectionRankItem,
  SelectionRankMethod,
  SelectionRankRequestPayload,
  SelectionRankResponse,
} from '../features/catalog/types'
import { specLabel } from '../features/catalog/types'

const api = new PlatformApi(resolveBaseUrl())
const record = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
const text = (value: unknown): value is string => typeof value === 'string'
const nullableText = (value: unknown) => value === null || text(value)
const integer = (value: unknown) => Number.isSafeInteger(value) && Number(value) >= 0
const validId = (value: unknown): value is string => text(value) && catalogId.test(value)
function invalid(): never { throw new PlatformApiError('目录响应结构无效，请联系维护者核对。', 'CATALOG_RESPONSE_INVALID', 502) }
export function vendorLink(value: unknown): string | null {
  if (value === null) return null
  if (!text(value) || value.length > 2048 || /[\s\u0000-\u001f\u007f]/.test(value)) return invalid()
  try {
    const url = new URL(value)
    if (url.protocol === 'https:' && !url.username && !url.password && (!url.port || url.port === '443')
      && ['ask.takagihub.online', 'asus.com', 'tendacn.com', 'tenda.com.cn', 'lenovo.com', 'lcsc.com'].some(host => url.hostname === host || url.hostname.endsWith('.' + host))) return value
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
  if (value.source_document_sha256 != null && (typeof value.source_document_sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(value.source_document_sha256))) return invalid()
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
  const images = readProductImages(value.images)
  const managed = images.find(image => image.isDefault)
  if (value.image_path !== null && (!text(value.image_path) || (!/^\/catalog-media\/[A-Za-z0-9_/-]+\.(png|jpg|jpeg|webp|avif)$/.test(value.image_path) && value.image_path !== managed?.url) || value.image_path.includes('//'))) return invalid()
  vendorLink(value.source_url)
  vendorLink(value.image_source_url)
  if (value.image_path !== null && !managed && (!value.image_source_url || !value.image_license)) return invalid()
  if (managed && (value.image_path !== managed.url || value.image_license !== managed.license || value.image_source_url !== managed.sourceUrl)) return invalid()
  return { ...value, images, specifications: value.specifications.map(specification) } as unknown as CatalogSku
}

export function readProductImages(value: unknown): ProductImage[] {
  if (value === undefined) return []
  if (!Array.isArray(value) || value.length > 12) return invalid()
  const images = value.map(image => {
    if (!record(image) || !text(image.id) || !/^[0-9a-f]{32}$/.test(image.id) || image.url !== `/api/v1/catalog/images/${image.id}`
      || !text(image.alt) || !image.alt.length || image.alt.length > 255 || !integer(image.sortOrder) || Number(image.sortOrder) > 11
      || typeof image.isDefault !== 'boolean' || !integer(image.width) || !integer(image.height) || Number(image.width) < 1 || Number(image.height) < 1
      || Number(image.width) > 2048 || Number(image.height) > 2048 || !text(image.sourceNote) || !image.sourceNote.length || image.sourceNote.length > 1024
      || !text(image.license) || !image.license.length || image.license.length > 512) return invalid()
    vendorLink(image.sourceUrl)
    return image as unknown as ProductImage
  })
  if (new Set(images.map(image => image.id)).size !== images.length || new Set(images.map(image => image.sortOrder)).size !== images.length
    || images.length && images.filter(image => image.isDefault).length !== 1) return invalid()
  return images.sort((first, second) => first.sortOrder - second.sortOrder)
}
export function readGallery(value: unknown): CatalogGallery {
  if (!record(value) || !validId(value.sku_id) || !integer(value.catalog_version) || Number(value.catalog_version) < 1 || !Array.isArray(value.images)) return invalid()
  return { sku_id: String(value.sku_id), catalog_version: Number(value.catalog_version), images: readProductImages(value.images) }
}
export function catalogMediaUrl(value: string): string {
  if (/^\/media\/catalog\/skus\/[A-Za-z0-9_-]{1,64}\/cover\?v=[a-f0-9]{8}$/.test(value)) return value
  if (/^\/api\/v1\/catalog\/images\/[0-9a-f]{32}$/.test(value)) return resolveBaseUrl() + value
  if (/^\/catalog-media\/[A-Za-z0-9_/-]+\.(png|jpg|jpeg|webp|avif)$/.test(value) && !value.includes('//')) return value
  return ''
}
function items(value: unknown): unknown[] {
  if (!record(value) || !Array.isArray(value.items)) return invalid()
  return value.items
}

export function buildFallbackEvidence(
  skuId: string,
  spec: CatalogSpecification,
  allSpecs: CatalogSpecification[],
): CatalogEvidencePreviewResponse {
  const sha = spec.source_document_sha256 ?? null
  const siblings = allSpecs
    .filter(item => item.id !== spec.id && spec.evidence_link_id && spec.evidence_link_id === item.evidence_link_id)
    .map(item => ({
      attribute_id: item.id,
      label: item.label,
      page: item.page_start,
      anchor_mode: item.evidence_anchor_mode ?? 'excerpt_only',
    }))

  return {
    sku_id: skuId,
    attribute_id: spec.id,
    attribute_label: spec.label,
    extracted_value: specLabel(spec),
    preview_mode: 'excerpt_only',
    anchor_mode: 'excerpt_only',
    original_available: false,
    degrade_reason: 'ORIGINAL_NOT_ACCESSIBLE',
    document: {
      document_id: null,
      revision_id: null,
      title: spec.source_title ?? '已登记技术资料',
      sha256_short: sha ? sha.slice(0, 12) : null,
      page_count: null,
      current_page: spec.page_start,
      page_start: spec.page_start,
      page_end: spec.page_end,
      official_url: spec.source_url,
    },
    render: null,
    highlights: [],
    ocr_text_fallback: spec.source_excerpt,
    sibling_specs_in_doc: siblings,
  }
}

export async function fetchEvidencePreview(
  skuId: string,
  spec: CatalogSpecification,
  _allSpecs: CatalogSpecification[],
  page?: number,
  signal?: AbortSignal,
): Promise<CatalogEvidencePreviewResponse> {
  try {
    const response = await fetch(`${resolveBaseUrl()}/api/v1/catalog/skus/${encodeURIComponent(skuId)}/evidence-preview`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        attribute_id: spec.id,
        document_id: spec.evidence_link_id,
        page: page ?? spec.page_start ?? 1,
        prefer_format: 'page_image',
      }),
      signal,
    })
    if (!response.ok) throw new Error([401, 403, 404].includes(response.status)
      ? '当前资料不可访问。' : '原件预览暂不可用，请稍后重试。')
    const preview = (await response.json()) as CatalogEvidencePreviewResponse
    if (preview.sku_id !== skuId || preview.attribute_id !== spec.id
      || (spec.source_document_sha256 && spec.source_document_sha256 !== preview.document.document_id)
      || (spec.revision_short && !preview.document.revision_id?.startsWith(spec.revision_short))) return invalid()
    const doc = preview.document
    function matchesCanvas(url: string, figure: boolean) {
      if (!doc.document_id || !doc.revision_id || !doc.current_page || doc.current_page !== (page ?? spec.page_start ?? 1)) return false
      const path = `/api/v1/catalog/evidence-pages/${doc.document_id}/${doc.current_page}/content?`
      if (!url.startsWith(path)) return false
      const params = new URLSearchParams(url.slice(path.length))
      return params.get('rev') === doc.revision_id && params.get('sku') === skuId && params.get('attr') === spec.id
        && !!params.get('figure') === figure && (!spec.evidence_link_id || params.get('link') === spec.evidence_link_id)
    }
    for (const image of preview.figures ?? []) {
      if (image.page !== doc.current_page || !matchesCanvas(image.signed_url, true)) return invalid()
      image.signed_url = resolveBaseUrl() + image.signed_url
    }
    if (preview.render) {
      if (!matchesCanvas(preview.render.signed_url, false)) return invalid()
      preview.render.signed_url = resolveBaseUrl() + preview.render.signed_url
    }
    return preview
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error
    throw error
  }
}

export const catalogClient = {
  async draftRequirements(input: { category?: CatalogCategory; domainId?: string | null; description: string }, categories: CatalogCategory[], brands: string[], signal: AbortSignal): Promise<RequirementDraftResponse> {
    const data = await api.draftCatalogRequirements({ ...(input.category ? { category_id: input.category.id } : {}),
      ...(input.domainId ? { domain_id: input.domainId } : {}), description: input.description }, signal)
    if (!record(data) || !record(data.classification) || !Array.isArray(data.items) || !data.items.length || data.items.length > 49
      || !Array.isArray(data.suggested_brands) || !data.suggested_brands.every(value => text(value) && brands.includes(value))
      || !text(data.suggested_q) || data.suggested_q.length > 200) return invalid()
    const classification = data.classification
    if (!['auto', 'manual'].includes(String(classification.mode)) || !['high', 'medium', 'low'].includes(String(classification.confidence))
      || !nullableText(classification.domain_id) || !nullableText(classification.domain_name) || !nullableText(classification.category_id)
      || !nullableText(classification.category_name) || !text(classification.reason) || !Array.isArray(classification.candidates)
      || classification.candidates.length > 3) return invalid()
    function candidate(value: unknown) {
      if (!record(value) || !validId(value.domain_id) || !text(value.domain_name) || !validId(value.category_id) || !text(value.category_name)
        || !categories.some(item => item.id === value.category_id)) return invalid()
      return { domainId: value.domain_id as string, domainName: value.domain_name, categoryId: value.category_id as string, categoryName: value.category_name }
    }
    const selectedCategory = classification.category_id ? categories.find(item => item.id === classification.category_id) : undefined
    if (classification.category_id && (!selectedCategory || !text(classification.domain_id) || !text(classification.domain_name))) return invalid()
    const parsedClassification = {
      mode: classification.mode as 'auto' | 'manual', confidence: classification.confidence as 'high' | 'medium' | 'low',
      domain_id: classification.domain_id as string | null, domain_name: classification.domain_name as string | null,
      category_id: classification.category_id as string | null, category_name: classification.category_name as string | null,
      reason: classification.reason, candidates: classification.candidates.map(candidate),
    }
    if (parsedClassification.confidence === 'low' && parsedClassification.category_id !== null) return invalid()
    const parsedItems: RequirementItem[] = data.items.map(item => {
      if (!record(item) || typeof item.quote !== 'string' || !item.quote || !input.description.includes(item.quote)) return invalid()
      if (item.priority === 'review' && item.condition === null) return { quote: item.quote, priority: 'review' as const, condition: null }
      const value = item.condition
      if ((item.priority !== 'required' && item.priority !== 'preferred' && item.priority !== 'excluded') || !record(value)) return invalid()
      if (!selectedCategory) return invalid()
      const attribute = selectedCategory.attributes.find(attr => attr.filterable && attr.id === value.attribute_id)
      if (!attribute || value.unit !== attribute.canonical_unit || (value.operator !== 'eq' && value.operator !== 'gte' && value.operator !== 'lte')) return invalid()
      if (attribute.value_type !== 'number' && value.operator !== 'eq') return invalid()
      if (typeof value.value !== 'string' && typeof value.value !== 'boolean') return invalid()
      if (attribute.value_type === 'boolean' ? typeof value.value !== 'boolean' : typeof value.value !== 'string' || !value.value.trim() || value.value.length > 255) return invalid()
      if (attribute.value_type === 'number' && !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(String(value.value))) return invalid()
      return { quote: item.quote, priority: item.priority as 'required' | 'preferred' | 'excluded', condition: { attribute_id: attribute.id, operator: value.operator as 'eq' | 'gte' | 'lte', value: value.value, unit: attribute.canonical_unit } }
    })
    return { classification: parsedClassification, suggested_brands: data.suggested_brands as string[], suggested_q: data.suggested_q, items: parsedItems }
  },
  async metadata(domain: string | null | undefined, signal: AbortSignal): Promise<CatalogMetadata> {
    const value = await api.getCatalogCategories(signal, domain)
    const categories = parseCategories(value)
    if (!record(value) || !record(value.facets) || value.facets.schema_version !== 'catalog-facets.v1'
      || !integer(value.facets.total) || !Array.isArray(value.facets.domains) || value.facets.domains.length > 200
      || !Array.isArray(value.facets.brands) || value.facets.brands.length > 200 || !value.facets.brands.every(brand => text(brand) && brand.length > 0 && brand.length <= 128)
      || value.facets.count_scope !== 'all_catalog_skus_before_query_filters' || value.facets.brand_scope !== 'selected_domain_before_query_filters') return invalid()
    const domains = value.facets.domains.map(item => {
      if (!record(item) || !validId(item.id) || !text(item.name) || !integer(item.count) || !Array.isArray(item.category_ids)
        || !item.category_ids.length || item.category_ids.some(id => !categories.some(category => category.id === id))) return invalid()
      return item as unknown as CatalogDomain
    })
    const categoryIds = domains.flatMap(item => item.category_ids)
    if (new Set(domains.map(item => item.id)).size !== domains.length || new Set(categoryIds).size !== categoryIds.length
      || domains.reduce((sum, item) => sum + item.count, 0) !== value.facets.total) return invalid()
    return { items: categories, domains, brands: value.facets.brands as string[], total: Number(value.facets.total) }
  },
  async categories(signal: AbortSignal): Promise<CatalogCategory[]> {
    return parseCategories(await api.getCatalogCategories(signal))
  },
  async list(query: CatalogQuery, signal: AbortSignal, summaryAttributes: string[] = []): Promise<CatalogPage> {
    const params = catalogParams(query)
    params.set('limit', String(query.limit))
    for (const id of summaryAttributes) params.append('summary_attributes', id)
    const value = await api.getCatalogSkus(params, signal)
    if (!record(value) || !integer(value.total) || value.limit !== query.limit || value.offset !== query.offset) return invalid()
    const rows = items(value)
    if (rows.length > query.limit || rows.length > Number(value.total)) return invalid()
    return { items: rows.map(sku), total: Number(value.total), limit: query.limit, offset: query.offset }
  },
  async detail(id: string, signal: AbortSignal): Promise<CatalogDetail> {
    const value = await api.getCatalogSku(id, signal)
    const base = sku(value)
    if (record(value) && value.decision_evidence !== undefined && (!Array.isArray(value.decision_evidence) || value.decision_evidence.length !== base.document_count || !value.decision_evidence.every(item => record(item) && validId(item.id) && text(item.title) && nullableText(item.revision) && typeof item.fingerprint === 'string' && /^[0-9a-f]{64}$/.test(item.fingerprint)))) return invalid()
    if (!record(value) || base.sku_id !== id || !text(value.description) || !nullableText(value.series) || !nullableText(value.variant_label)
      || !Array.isArray(value.legacy_links) || !value.legacy_links.every(item => record(item) && text(item.source_system) && text(item.source_sku_id) && text(item.basis) && typeof item.demo_mapping === 'boolean')) return invalid()
    return { ...value, ...base } as unknown as CatalogDetail
  },
  async documents(id: string, signal: AbortSignal): Promise<CatalogDocument[]> {
    const result = items(await api.getCatalogDocuments(id, signal))
    if (result.length > 50) return invalid()
    return result.map(value => {
      if (!record(value) || !validId(value.id) || !text(value.title) || !text(value.basis)
        || !['archived_public', 'archived_authorized', 'linked_unchecked', 'unlinked', 'restricted_or_unlinked'].includes(String(value.archive_state))
        || (value.document_id != null && !/^[a-f0-9]{64}$/.test(String(value.document_id)))
        || (value.revision_id != null && !/^[a-f0-9]{64}$/.test(String(value.revision_id)))
        || typeof value.original_available !== 'boolean' || typeof value.confirmed !== 'boolean') return invalid()
      vendorLink(value.source_url)
      return value as unknown as CatalogDocument
    })
  },
  async analyzeComparison(skuIds: string[], scenario: string, signal?: AbortSignal): Promise<ComparisonAnalysis> {
    const response = await fetch(`${resolveBaseUrl()}/api/v1/catalog/compare/analyze`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sku_ids: skuIds, scenario }),
      signal,
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) throw new PlatformApiError(data?.error?.message ?? '受控选型解读暂不可用。', data?.error?.code ?? 'COMPARE_ANALYZE_FAILED', response.status)
    return data as ComparisonAnalysis
  },
  async comparisonMetrics(skuIds: string[], signal?: AbortSignal): Promise<ComparisonMetricsResponse> {
    const response = await fetch(`${resolveBaseUrl()}/api/v1/catalog/compare/metrics`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sku_ids: skuIds }),
      signal,
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) throw new PlatformApiError(data?.error?.message ?? '只读经营参考暂不可读取。', data?.error?.code ?? 'COMPARE_METRICS_FAILED', response.status)
    return data as ComparisonMetricsResponse
  },
  async rankSelection(payload: SelectionRankRequestPayload, signal?: AbortSignal): Promise<SelectionRankResponse> {
    return rankCatalogSelection(payload, signal)
  },
}

function finiteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function parseSelectionRankCheck(value: unknown): SelectionRankCheck {
  if (!record(value) || !text(value.text)
    || !['required', 'excluded', 'preferred', 'review'].includes(String(value.priority))
    || !validId(value.attribute_id) || !finiteNumber(value.weight) || value.weight < 0
    || !['match', 'mismatch', 'unknown'].includes(String(value.verdict))
    || !record(value.evidence)) return invalid()
  const evidence = value.evidence
  if (!nullableText(evidence.label)
    || !(evidence.value === null || evidence.value === undefined || text(evidence.value) || typeof evidence.value === 'boolean')
    || !nullableText(evidence.source_title)
    || !(evidence.page_start === null || evidence.page_start === undefined || (integer(evidence.page_start) && Number(evidence.page_start) >= 1))) return invalid()
  return {
    text: value.text,
    priority: value.priority as SelectionRankCheck['priority'],
    attribute_id: value.attribute_id,
    weight: value.weight,
    verdict: value.verdict as SelectionRankCheck['verdict'],
    evidence: {
      label: (evidence.label ?? null) as string | null,
      value: (evidence.value ?? null) as string | boolean | null,
      source_title: (evidence.source_title ?? null) as string | null,
      page_start: (evidence.page_start ?? null) as number | null,
    },
  }
}

function parseSelectionRankItem(value: unknown): SelectionRankItem {
  if (!record(value) || !validId(value.sku_id) || !text(value.brand) || !text(value.model_code)
    || typeof value.eligible !== 'boolean' || !finiteNumber(value.score) || !finiteNumber(value.evidence_coverage)
    || !Array.isArray(value.checks) || !text(value.reason)) return invalid()
  return {
    sku_id: value.sku_id,
    brand: value.brand,
    model_code: value.model_code,
    eligible: value.eligible,
    score: value.score,
    evidence_coverage: value.evidence_coverage,
    checks: value.checks.map(parseSelectionRankCheck),
    reason: value.reason,
  }
}

export async function rankCatalogSelection(
  payload: SelectionRankRequestPayload,
  signal?: AbortSignal,
): Promise<SelectionRankResponse> {
  const response = await fetch(`${resolveBaseUrl()}/api/v1/catalog/selection/rank`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new PlatformApiError(
      data?.error?.message ?? '服务端选型排序接口暂不可用。',
      data?.error?.code ?? 'SELECTION_RANK_FAILED',
      response.status,
    )
  }
  if (!record(data) || !text(data.algorithm)
    || !['equal', 'weighted', 'topsis'].includes(String(data.method))
    || !Array.isArray(data.items) || !integer(data.eligible_count)
    || data.unknown_is_match !== false) return invalid()
  const parsedItems = data.items.map(parseSelectionRankItem)
  const remaining = new Set(payload.sku_ids)
  const conditions = payload.requirements.filter(item => item.condition && item.priority !== 'review')
  if (data.method !== payload.method || data.algorithm !== `catalog-selection-${payload.method}-v1`
    || parsedItems.filter(item => item.eligible).length !== data.eligible_count) return invalid()
  for (const item of parsedItems) {
    if (!remaining.delete(item.sku_id) || item.score < 0 || item.score > 1
      || item.evidence_coverage < 0 || item.evidence_coverage > 1 || item.checks.length !== conditions.length) return invalid()
    for (const [index, check] of item.checks.entries()) {
      const requirement = conditions[index]!
      if (requirement.condition?.attribute_id !== check.attribute_id || requirement.priority !== check.priority
        || requirement.text !== check.text || requirement.weight !== check.weight) return invalid()
    }
  }
  if (remaining.size) return invalid()
  return {
    algorithm: data.algorithm,
    method: data.method as SelectionRankMethod,
    items: parsedItems,
    eligible_count: Number(data.eligible_count),
    unknown_is_match: false,
  }
}

export interface ComparisonAnalysis {
  mode: 'grounded_llm' | 'deterministic_fallback' | 'unavailable'
  scenario: string
  summary: string
  key_differences: { spec: string; explanation: string }[]
  missing_gaps: string[]
  citations: { model_code: string; source_title: string; page_start: number | null; page_end: number | null; excerpt: string }[]
  disclaimer: string
}

export interface ComparisonMetricsResponse {
  available: boolean
  window_days: number
  scope_note: string
  items: {
    sku_id: string
    model_code: string
    brand: string
    sample_available: boolean
    order_count: number | null
    total_quantity: number | null
    note: string
  }[]
}

function parseCategories(value: unknown): CatalogCategory[] {
  const result = items(value)
  if (result.length > 200) return invalid()
  return result.map(value => {
    if (!record(value) || !validId(value.id) || !text(value.name) || !validId(value.slug) || value.parent_id !== null && !validId(value.parent_id)
      || !Array.isArray(value.attributes) || value.attributes.length > 50) return invalid()
    const attributes = value.attributes.map(attribute)
    if (attributes.some(item => item.category_id !== value.id)) return invalid()
    return { ...value, attributes } as unknown as CatalogCategory
  })
}
