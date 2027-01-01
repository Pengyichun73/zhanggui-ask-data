import { PlatformApi, PlatformApiError } from './api'
import { resolveBaseUrl } from './analytics'
import { PAGE_SIZE } from './pagination'

export const knowledgeStatuses = ['queued', 'parsing', 'chunking', 'embedding', 'indexing', 'published', 'failed', 'needs_ocr'] as const
export type KnowledgeStatus = typeof knowledgeStatuses[number]
export type KnowledgeDisplayStatus = KnowledgeStatus | 'unknown'
export const knowledgeStatusLabels: Record<KnowledgeStatus, string> = {
  queued: '排队', parsing: '解析', chunking: '分块', embedding: '向量化',
  indexing: '索引', published: '已发布', failed: '失败', needs_ocr: '待 OCR',
}
export const knowledgePipelineStages: { key: KnowledgeStatus; label: string }[] = [
  { key: 'queued', label: '排队' },
  { key: 'parsing', label: '解析' },
  { key: 'chunking', label: '分块' },
  { key: 'embedding', label: '向量化' },
  { key: 'indexing', label: '索引' },
  { key: 'published', label: '已发布' },
]

export function knowledgeStatusLabel(value: KnowledgeDisplayStatus): string {
  return value === 'unknown' ? '状态未知' : knowledgeStatusLabels[value]
}

export function knowledgeStatusDescription(document: IngestedDocument): string {
  if (document.status === 'published') {
    return document.source_missing ? '可用于知识检索（来源文件已缺失，已发布内容保留）' : '可用于知识检索'
  }
  if (document.status === 'queued') {
    return document.published_revision_id ? '新版排队中，旧发布版本仍可检索' : '已被记录，等待处理'
  }
  if (document.status === 'parsing' || document.status === 'chunking' || document.status === 'embedding' || document.status === 'indexing') {
    const stage = `最近处理阶段：${knowledgeStatusLabels[document.status]}`
    return document.published_revision_id ? `${stage}；旧发布版本仍可检索` : stage
  }
  if (document.status === 'needs_ocr') {
    return document.error?.message || '未提取到可用文本'
  }
  if (document.status === 'failed') {
    return document.error?.message || '处理失败，查看详情'
  }
  return '状态未知'
}

export interface KnowledgeError { code: string; message: string }
export interface KnowledgeRevision {
  revision_id: string
  status: KnowledgeDisplayStatus
  attempts: number
  pipeline_version: string
  collection_name: string
  embedding_model: string
  vector_mode: string
  page_count: number
  chunk_count: number
  embedded_chunks: number
  indexed_chunks: number
  published_at: string | null
  updated_at: string | null
  next_attempt_at: string | null
  error: KnowledgeError | null
}
export interface PublishedDocument {
  id: string
  name: string
  title: string
  revision_id: string
  published_revision_id: string
  status: 'published'
  page_count: number
  published_at: string | null
}
export interface IngestedDocument extends KnowledgeRevision {
  latest_revision_id: string | null
  published_status: KnowledgeDisplayStatus | null
  visibility?: 'private' | 'public'
  version?: number
  id: string
  name: string
  title: string
  sha256: string
  size_bytes: number
  published_revision_id: string | null
  sources_count: number
  source_missing: boolean
}
export interface KnowledgeSource {
  sha256: string | null
  published_sha256: string | null
  seen: number
  last_seen_at: string | null
  missing_since: string | null
  ready: boolean
  error: KnowledgeError | null
}
export interface KnowledgeDocumentDetail extends IngestedDocument {
  sources: KnowledgeSource[]
  revisions: KnowledgeRevision[]
}
export interface KnowledgeDocumentPage { items: IngestedDocument[]; total: number; limit: number; offset: number }
export interface KnowledgeDocumentQuery { q?: string; view?: 'user' | 'admin'; limit?: number; offset?: number; status?: KnowledgeStatus }
export type KnowledgeIngestion = { total_documents: number } | ManagementIngestion
interface ManagementIngestion {
  counts: Record<KnowledgeStatus, number>
  total_documents: number
  total_sources: number
  duplicates: number
  missing_sources: number
  last_scan_at: string | null
  scan_started_at: string | null
  scan_running: boolean
  scan_error: KnowledgeError | null
  scanned_files: number
  failed_files: number
  worker_last_heartbeat_at: string | null
  worker_heartbeat_age_seconds: number | null
  actual_enabled: boolean | null
  vector_mode: string
  enabled: boolean
  scan_interval_seconds: number
  parser: string
  embedding_model: string
  retrieval_mode: string
  source_mode: string
}

export class KnowledgeClientError extends Error {
  constructor(message: string, public readonly code: string, public readonly status?: number) {
    super(message)
    this.name = 'KnowledgeClientError'
  }
}

function invalidResponse(): never {
  throw new KnowledgeClientError('知识库服务未返回有效数据，请确认 API 连接与路由配置。', 'INVALID_RESPONSE')
}
function record(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return invalidResponse()
  return value as Record<string, unknown>
}
function text(value: unknown): string { return typeof value === 'string' ? value : invalidResponse() }
function numeric(value: unknown): number { return typeof value === 'number' && Number.isFinite(value) ? value : invalidResponse() }
function boolean(value: unknown): boolean { return typeof value === 'boolean' ? value : invalidResponse() }
function nullableText(value: unknown): string | null { return value === null ? null : text(value) }
function array(value: unknown): unknown[] { return Array.isArray(value) ? value : invalidResponse() }
function safeError(value: unknown): KnowledgeError | null {
  if (value === null) return null
  const data = record(value)
  return { code: text(data.code), message: text(data.message) }
}
function status(value: unknown): KnowledgeDisplayStatus {
  if (typeof value !== 'string') return invalidResponse()
  return knowledgeStatuses.includes(value as KnowledgeStatus) ? value as KnowledgeStatus : 'unknown'
}
function revision(value: unknown): KnowledgeRevision {
  const data = record(value)
  return {
    revision_id: text(data.revision_id), status: status(data.status), attempts: numeric(data.attempts),
    pipeline_version: text(data.pipeline_version), collection_name: text(data.collection_name),
    embedding_model: text(data.embedding_model), vector_mode: text(data.vector_mode),
    page_count: numeric(data.page_count), chunk_count: numeric(data.chunk_count),
    embedded_chunks: numeric(data.embedded_chunks), indexed_chunks: numeric(data.indexed_chunks),
    published_at: nullableText(data.published_at), updated_at: nullableText(data.updated_at),
    next_attempt_at: nullableText(data.next_attempt_at), error: safeError(data.error),
  }
}
function publishedItem(value: unknown): PublishedDocument {
  const data = record(value)
  const id = text(data.id), revision = text(data.revision_id)
  if (!isArchivedDocumentId(id) || !isArchivedDocumentId(revision) || revision !== data.published_revision_id || data.status !== 'published')
    throw new KnowledgeClientError('无法核对资料发布版本。', 'INVALID_REVISION')
  return { id, name: text(data.name), title: text(data.title), page_count: numeric(data.page_count),
    status: 'published', published_at: nullableText(data.published_at), published_revision_id: revision, revision_id: revision }
}
function documentItem(value: unknown): IngestedDocument {
  const data = record(value)
  return {
    latest_revision_id: nullableText(data.latest_revision_id), published_status: data.published_status == null ? null : status(data.published_status),
    visibility: data.visibility === 'public' || data.visibility === 'private' ? data.visibility : undefined,
    version: typeof data.version === 'number' && Number.isSafeInteger(data.version) && data.version > 0 ? data.version : undefined,
    ...revision(data), id: text(data.id), name: text(data.name), title: text(data.title), sha256: text(data.sha256),
    size_bytes: numeric(data.size_bytes), published_revision_id: nullableText(data.published_revision_id),
    sources_count: numeric(data.sources_count), source_missing: boolean(data.source_missing),
  }
}
function source(value: unknown): KnowledgeSource {
  const data = record(value)
  return {
    sha256: nullableText(data.sha256), published_sha256: nullableText(data.published_sha256), seen: numeric(data.seen),
    last_seen_at: nullableText(data.last_seen_at), missing_since: nullableText(data.missing_since),
    ready: boolean(data.ready), error: safeError(data.error),
  }
}

export function isArchivedDocumentId(value: string): boolean { return /^[a-f\d]{64}$/i.test(value) }

export function knowledgeReadError(error: unknown): KnowledgeClientError {
  if (error instanceof KnowledgeClientError) return error
  if (error instanceof PlatformApiError) {
    if (error.status === 404) return new KnowledgeClientError('未找到已归档文档或知识库接口。', error.code, error.status)
    if (error.status === 401 || error.status === 403) return new KnowledgeClientError('尚未取得知识库读取权限，请检查登录状态。', error.code, error.status)
    return new KnowledgeClientError('知识库未连接或暂不可用，请检查后端连接。', error.code, error.status)
  }
  return new KnowledgeClientError('知识库未连接，未取得真实数据。', 'CONNECTION_FAILED')
}

export interface AdminDocumentChunk {
  chunk_id: string | null
  section: string
  page_start: number
  page_end: number
  content: string
}

export interface AdminDocumentContent {
  document_id: string
  revision_id: string | null
  title: string
  name: string
  page_count: number
  current_page: number
  original_available: boolean
  original_mime: string | null
  page_text: string
  total_chunks: number
  page_chunks: AdminDocumentChunk[]
  has_parsed_artifact: boolean
}

export interface CitationVisualHighlight {
  page: number
  bbox: [number, number, number, number]
  text?: string
  confidence?: number
  kind?: string
}

export interface CitationVisualPreview {
  document_id: string
  revision_id: string | null
  page: number
  page_count: number | null
  preview_mode: 'bbox' | 'page_image' | 'excerpt_only'
  signed_page_url: string | null
  expires_at: string | null
  page_dimensions: { width: number; height: number } | null
  highlights: CitationVisualHighlight[]
  fallback_reason: string | null
  page_source?: 'pdf_render' | 'minio_figure' | 'none'
  match_strategy?: string
}

export class KnowledgeClient {
  private readonly api: PlatformApi
  private readonly baseUrl: string

  constructor(baseUrl: string = resolveBaseUrl()) {
    this.baseUrl = baseUrl
    this.api = new PlatformApi(baseUrl)
  }

  adminOriginalUrl(documentId: string): string {
    return `${this.baseUrl}/api/v1/knowledge/documents/${encodeURIComponent(documentId)}/admin-original`
  }

  async getCitationPreview(
    documentId: string,
    payload: {
      revision_id?: string | null
      run_id?: string | null
      page?: number
      page_end?: number | null
      auto_locate?: boolean
      query?: string | null
      document_title?: string | null
      excerpt?: string | null
      citation_id?: string | null
    },
    signal?: AbortSignal,
  ): Promise<CitationVisualPreview> {
    // 与 CitationPreviewRequest 一致，按 Unicode 码点控制可选文本，保留原始标识符。
    const query = payload.query?.trim()
    const request = {
      ...payload,
      query: query && Array.from(query).length <= 500 ? query : undefined,
      document_title: Array.from(payload.document_title ?? '').slice(0, 256).join('') || undefined,
      excerpt: Array.from(payload.excerpt ?? '').slice(0, 2000).join('') || undefined,
    }
    const resp = await fetch(
      `${this.baseUrl}/api/v1/knowledge/documents/${encodeURIComponent(documentId)}/citation-preview`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(request),
        signal,
      },
    )
    if (!resp.ok) {
      throw new KnowledgeClientError(`原件预览请求失败（HTTP ${resp.status}）`, 'CITATION_PREVIEW_ERROR', resp.status)
    }
    const data = (await resp.json()) as CitationVisualPreview
    const page = payload.page ?? 1
    const last = payload.auto_locate === false ? page : Math.max(page, payload.page_end ?? page)
    if (data.document_id !== documentId || (payload.revision_id && data.revision_id !== payload.revision_id)
      || !Number.isSafeInteger(data.page) || data.page < page || data.page > last
      || (data.page_count != null && (!Number.isSafeInteger(data.page_count) || data.page_count < data.page))) {
      throw new KnowledgeClientError('无法核对引用修订或物理页。', 'PREVIEW_MISMATCH', 409)
    }
    if (data.page_source !== 'pdf_render') {
      data.highlights = []
      data.page_count = null
    }
    if (data.signed_page_url) {
      const path = `/api/v1/knowledge/evidence-pages/${documentId}/${data.page}/content?`
      const params = new URLSearchParams(data.signed_page_url.slice(path.length))
      if (!data.signed_page_url.startsWith(path) || !data.revision_id || params.get('rev') !== data.revision_id
        || (params.get('run_id') ?? '') !== (payload.run_id ?? '')
        || (data.page_source !== 'pdf_render' && data.page_source !== 'minio_figure')) {
        throw new KnowledgeClientError('无法核对预览画布。', 'PREVIEW_MISMATCH', 409)
      }
      data.signed_page_url = `${this.baseUrl}${data.signed_page_url}`
    }
    return data
  }

  async getAdminContent(documentId: string, page = 1, signal?: AbortSignal): Promise<AdminDocumentContent> {
    const resp = await fetch(
      `${this.baseUrl}/api/v1/knowledge/documents/${encodeURIComponent(documentId)}/admin-content?page=${Math.max(1, Math.floor(page))}`,
      { credentials: 'include', signal, cache: 'no-store' },
    )
    if (!resp.ok) {
      throw new KnowledgeClientError(`原件内容读取失败（HTTP ${resp.status}）`, 'ADMIN_CONTENT_ERROR', resp.status)
    }
    return (await resp.json()) as AdminDocumentContent
  }

  async listDocuments(query: KnowledgeDocumentQuery & { view: 'admin' }, signal?: AbortSignal): Promise<KnowledgeDocumentPage>
  async listDocuments(query?: KnowledgeDocumentQuery, signal?: AbortSignal): Promise<Omit<KnowledgeDocumentPage, 'items'> & { items: PublishedDocument[] }>
  async listDocuments(query: KnowledgeDocumentQuery = {}, signal?: AbortSignal) {
    const parameters = new URLSearchParams({ limit: String(query.limit ?? PAGE_SIZE), offset: String(query.offset ?? 0) })
    parameters.set('view', query.view ?? 'user')
    if (query.q?.trim()) parameters.set('q', query.q.trim())
    if (query.status) parameters.set('status', query.status)
    const data = record(await this.api.getKnowledgeDocuments(parameters, signal))
    return { items: query.view === 'admin' ? array(data.items).map(documentItem) : array(data.items).map(publishedItem), total: numeric(data.total), limit: numeric(data.limit), offset: numeric(data.offset) }
  }

  async getDocument(documentId: string, signal: AbortSignal | undefined, view: 'admin'): Promise<KnowledgeDocumentDetail>
  async getDocument(documentId: string, signal?: AbortSignal, view?: 'user'): Promise<PublishedDocument>
  async getDocument(documentId: string, signal?: AbortSignal, view: 'user' | 'admin' = 'user') {
    if (!isArchivedDocumentId(documentId)) {
      throw new KnowledgeClientError('该引用尚未关联已归档文档，无法提供文档详情或正文。', 'UNARCHIVED_REFERENCE')
    }
    const data = record(await this.api.getKnowledgeDocument(documentId, signal, view))
    if (data.id !== documentId) throw new KnowledgeClientError('文档不匹配。', 'INVALID_DOCUMENT')
    if (view === 'user') return publishedItem(data)
    return { ...documentItem(data), sources: array(data.sources).map(source), revisions: array(data.revisions).map(revision) }
  }

  async getIngestion(signal?: AbortSignal): Promise<KnowledgeIngestion> {
    const data = record(await this.api.getKnowledgeIngestion(signal))
    if (!('counts' in data)) return { total_documents: numeric(data.total_documents) }
    const counts = record(data.counts)
    return {
      counts: Object.fromEntries(knowledgeStatuses.map(key => [key, numeric(counts[key])])) as Record<KnowledgeStatus, number>,
      total_documents: numeric(data.total_documents), total_sources: numeric(data.total_sources),
      duplicates: numeric(data.duplicates), missing_sources: numeric(data.missing_sources),
      last_scan_at: nullableText(data.last_scan_at), scan_started_at: nullableText(data.scan_started_at),
      scan_running: boolean(data.scan_running), scan_error: safeError(data.scan_error),
      scanned_files: numeric(data.scanned_files), failed_files: numeric(data.failed_files),
      worker_last_heartbeat_at: nullableText(data.worker_last_heartbeat_at),
      worker_heartbeat_age_seconds: data.worker_heartbeat_age_seconds === null ? null : numeric(data.worker_heartbeat_age_seconds),
      actual_enabled: data.actual_enabled === null ? null : boolean(data.actual_enabled), vector_mode: text(data.vector_mode),
      enabled: boolean(data.enabled), scan_interval_seconds: numeric(data.scan_interval_seconds),
      parser: nullableText(data.parser) ?? '未知', embedding_model: text(data.embedding_model), retrieval_mode: nullableText(data.retrieval_mode) ?? '未知',
      source_mode: text(data.source_mode),
    }
  }
}

export const knowledgeClient = new KnowledgeClient()
