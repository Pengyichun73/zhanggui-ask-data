import type { Citation } from '../types'
import type { ServiceCase } from './unified'
import { eventRecord } from './run-events'

export interface ServiceContext {
  schema_version: 'service-context.v1'
  case_id: string; session_id: string; run_id: string; case_version: number
  observed_at: string; query: string; customer_id: string; demo: boolean
  order_id: string; order_status: string
  items: { line_id: string; sku_id: string; name: string; quantity: number | null }[]
  selected_line_id: string | null
  product: { name: string; model_code: string; basis: string; demo_mapping: boolean } | null
  manuals: { document_id: string; revision_id: string; title: string; basis: string }[]
  evidence: { evidence_id: string; document_id: string; revision_id: string; title: string; section: string; excerpt: string; page_start: number | null; page_end: number | null }[]
  logistics: { tracking: string | null; category: string | null }[] | null
  eligibility: { eligibility: 'eligible' | 'ineligible' | 'undetermined'; reasons: string[]; missing_inputs: string[]; evaluated_at: string; time_zone: string; submitted: false } | null
  warnings: string[]
}

const string = (value: unknown): value is string => typeof value === 'string'
const nullableString = (value: unknown) => value === null || string(value)
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every(string)
const page = (value: unknown) => value === null || (Number.isSafeInteger(value) && Number(value) > 0)

export function readServiceContext(result: unknown, current: ServiceCase, runId: string): ServiceContext | undefined {
  const value = eventRecord(eventRecord(result)?.service_context)
  if (!value || value.schema_version !== 'service-context.v1' || value.case_id !== current.case_id
    || value.session_id !== current.session_id || value.case_version !== current.version || value.run_id !== runId
    || !['answered', 'needs_review'].includes(current.status) || value.demo !== current.demo) return
  if (!['observed_at', 'query', 'customer_id', 'order_id', 'order_status'].every(key => string(value[key]))
    || !Number.isFinite(Date.parse(value.observed_at as string)) || typeof value.demo !== 'boolean'
    || !strings(value.warnings) || !nullableString(value.selected_line_id)) return
  if (!Array.isArray(value.items) || !value.items.every(item => {
    const row = eventRecord(item)
    return row && ['line_id', 'sku_id', 'name'].every(key => string(row[key]))
      && (row.quantity === null || Number.isSafeInteger(row.quantity))
  }) || (value.selected_line_id !== null && !value.items.some(item => item.line_id === value.selected_line_id))) return
  const product = eventRecord(value.product)
  if (value.product !== null && (!product || !['name', 'model_code', 'basis'].every(key => string(product[key]))
    || typeof product.demo_mapping !== 'boolean')) return
  if (!Array.isArray(value.manuals) || !value.manuals.every(item => {
    const manual = eventRecord(item)
    return manual && ['document_id', 'revision_id', 'title', 'basis'].every(key => string(manual[key]))
  }) || (!product && value.manuals.length)) return
  const manuals = value.manuals
  if (!Array.isArray(value.evidence) || !value.evidence.every(item => {
    const evidence = eventRecord(item)
    return evidence && ['evidence_id', 'document_id', 'revision_id', 'title', 'section', 'excerpt'].every(key => string(evidence[key]))
      && page(evidence.page_start) && page(evidence.page_end)
      && manuals.some(manual => manual.document_id === evidence.document_id && manual.revision_id === evidence.revision_id)
  })) return
  if (value.logistics !== null && (!Array.isArray(value.logistics) || !value.logistics.every(item => {
    const record = eventRecord(item)
    return record && nullableString(record.tracking) && nullableString(record.category)
  }))) return
  const eligibility = eventRecord(value.eligibility)
  if (value.eligibility !== null && (!eligibility || !['eligible', 'ineligible', 'undetermined'].includes(String(eligibility.eligibility))
    || !strings(eligibility.reasons) || !strings(eligibility.missing_inputs) || eligibility.submitted !== false
    || !string(eligibility.evaluated_at) || !string(eligibility.time_zone))) return
  return value as unknown as ServiceContext
}

export function contextCitation(item: ServiceContext['evidence'][number], runId: string): Citation {
  return { id: item.evidence_id, documentId: item.document_id, revisionId: item.revision_id, title: item.title,
    section: item.section, text: item.excerpt, pageStart: item.page_start ?? undefined,
    pageEnd: item.page_end ?? undefined, originRunId: runId }
}
