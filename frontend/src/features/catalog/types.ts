export type EvidenceAnchorMode = 'bbox' | 'page_text' | 'excerpt_only'
export type EvidencePreviewMode = 'page_image' | 'pdf_stream' | 'excerpt_only'

export interface EvidenceHighlight {
  anchor_id: string
  page: number
  bbox: [number, number, number, number]
  label: string
  matched_text: string
  confidence: number | null
}

export interface CatalogEvidencePreviewResponse {
  figures?: Array<{ caption: string; page: number; signed_url: string }>
  table_preview?: string[][]
  sku_id: string
  attribute_id: string
  attribute_label: string
  extracted_value: string
  evidence_tier?: 'published_original' | 'catalog_source' | 'description_excerpt'
  evidence_tier_label?: string
  preview_mode: EvidencePreviewMode
  anchor_mode: EvidenceAnchorMode
  original_available: boolean
  degrade_reason: string | null
  product_description_context?: {
    full_text: string
    match_start: number | null
    match_end: number | null
  } | null
  document: {
    document_id: string | null
    revision_id: string | null
    revision_short?: string | null
    title: string
    sha256_short: string | null
    page_count: number | null
    current_page: number | null
    page_start: number | null
    page_end: number | null
    official_url: string | null
  }
  render: {
    signed_url: string
    expires_at: string
    mime_type: string
    page_width: number
    page_height: number
  } | null
  highlights: EvidenceHighlight[]
  ocr_text_fallback: string | null
  sibling_specs_in_doc: {
    attribute_id: string
    label: string
    page: number | null
    anchor_mode: EvidenceAnchorMode
  }[]
}

export interface CatalogAttribute {
  id: string; category_id: string; key: string; label: string; value_type: 'number' | 'text' | 'boolean'
  canonical_unit: string | null; filterable: boolean; comparable: boolean; display_order: number
}
export interface CatalogCategory { id: string; name: string; slug: string; parent_id: string | null; attributes: CatalogAttribute[] }
export type CatalogEvidenceOrigin = 'published_document' | 'catalog_source' | 'description_excerpt' | 'unknown' | 'not_applicable' | 'blocked'
export interface CatalogSpecification extends CatalogAttribute {
  source_document_sha256?: string | null
  evidence_link_id?: string
  quality: 'known' | 'unknown' | 'not_applicable'; value: string | boolean | null
  raw_value: string | null; raw_unit: string | null; source_title: string | null; source_url: string | null
  source_excerpt: string | null; page_start: number | null; page_end: number | null
  evidence_origin?: CatalogEvidenceOrigin
  evidence_status?: 'verified' | 'contextual' | 'missing' | 'not_applicable' | 'blocked'
  evidence_conflict?: boolean
  conflict_reason?: string | null
  revision_short?: string | null
  evidence_anchor_mode?: EvidenceAnchorMode
  evidence_preview_available?: boolean
  evidence_highlight_count?: number
}
export interface CatalogSemanticTag {
  tag_key: string
  tag_group: 'feature' | 'scene' | 'audience' | 'accessory' | string
  display_label: string
  source_excerpt?: string | null
}
export interface CatalogSku {
  sku_id: string; name: string; brand: string; model_code: string; category_id: string; category_name: string; catalog_version: number
  image_path: string | null; image_source_url: string | null; image_license: string | null
  source_title: string; source_url: string | null; source_note: string; specifications: CatalogSpecification[]
  document_count: number; data_kind: 'curated_reference'
  images?: ProductImage[]
  semantic_tags?: CatalogSemanticTag[]
}
export interface ProductImage { id: string; url: string; alt: string; sortOrder: number; isDefault: boolean; width: number; height: number; sourceUrl: string | null; sourceNote: string; license: string }
export interface CatalogGallery { sku_id: string; catalog_version: number; images: ProductImage[] }
export interface CatalogDetail extends CatalogSku {
  decision_evidence?: { id: string; title: string; revision: string | null; fingerprint: string }[]
  description: string; series: string | null; variant_label: string | null
  legacy_links: { source_system: string; source_sku_id: string; basis: string; demo_mapping: boolean }[]
}
export interface CatalogDocument {
  id: string; title: string; source_url: string | null; basis: string
  archive_state: 'archived_public' | 'archived_authorized' | 'linked_unchecked' | 'unlinked' | 'restricted_or_unlinked'
  original_available: boolean; confirmed: boolean
  document_id?: string | null; revision_id?: string | null; sha256?: string | null
  document_sha256?: string | null; page_count?: number | null
}
export interface SpecFilter { attribute_id: string; operator: 'eq' | 'gte' | 'lte'; value: string | boolean; unit: string | null }
export interface RequirementItem { quote: string; priority: 'required' | 'excluded' | 'preferred' | 'review'; condition: SpecFilter | null }
export interface CategoryCandidate { domainId: string; domainName: string; categoryId: string; categoryName: string }
export interface RequirementClassification { mode: 'auto' | 'manual'; confidence: 'high' | 'medium' | 'low'; domain_id: string | null; domain_name: string | null; category_id: string | null; category_name: string | null; reason: string; candidates: CategoryCandidate[] }
export interface RequirementDraftResponse { classification: RequirementClassification; suggested_brands: string[]; suggested_q: string; items: RequirementItem[] }
export interface CatalogQuery { q: string; category_id: string | null; domain?: string | null; brand?: string | null; brands?: string[]; doc_status?: 'all' | 'archived' | 'kb_manual' | 'source_only'; limit: number; offset: number; sort: 'name_asc' | 'model_asc' | 'brand_asc' | 'completeness_desc'; filters: SpecFilter[] }
export interface CatalogDomain { id: string; name: string; category_ids: string[]; count: number }
export interface CatalogMetadata { items: CatalogCategory[]; domains: CatalogDomain[]; brands: string[]; total: number }
export interface CatalogPage { items: CatalogSku[]; total: number; limit: number; offset: number }

export type SelectionRankMethod = 'equal' | 'weighted' | 'topsis'

export interface SelectionRankRequirementPayload {
  priority: 'required' | 'excluded' | 'preferred' | 'review'
  text: string
  condition: SpecFilter | null
  weight: number
}

export interface SelectionRankRequestPayload {
  requirements: SelectionRankRequirementPayload[]
  sku_ids: string[]
  method: SelectionRankMethod
}

export interface SelectionRankCheckEvidence {
  label: string | null
  value: string | boolean | null
  source_title: string | null
  page_start: number | null
}

export interface SelectionRankCheck {
  text: string
  priority: 'required' | 'excluded' | 'preferred' | 'review'
  attribute_id: string
  weight: number
  verdict: 'match' | 'mismatch' | 'unknown'
  evidence: SelectionRankCheckEvidence
}

export interface SelectionRankItem {
  sku_id: string
  brand: string
  model_code: string
  eligible: boolean
  score: number
  evidence_coverage: number
  checks: SelectionRankCheck[]
  reason: string
}

export interface SelectionRankResponse {
  algorithm: string
  method: SelectionRankMethod
  items: SelectionRankItem[]
  eligible_count: number
  unknown_is_match: false
}

export function specLabel(item: CatalogSpecification): string {
  if (item.quality !== 'known') return item.quality === 'unknown' ? '暂无可核实数据' : '该商品不适用'
  const value = typeof item.value === 'boolean' ? item.value ? '是' : '否' : item.value_type === 'number' && typeof item.value === 'string' && item.value.includes('.')
    ? item.value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '') : String(item.value)
  return item.canonical_unit ? `${value} ${item.canonical_unit}` : value
}
