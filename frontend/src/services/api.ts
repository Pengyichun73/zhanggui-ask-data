import type { Mode } from '../types'
import type { SearchGroup } from './search-targets'
import { PAGE_SIZE } from './pagination'
import { parseRunStatus, RunEventDecoder, RunEventError } from './run-events'
import { markAcknowledged } from './performance'
import { accessSignal } from './access-context'

export interface CreateRunRequest { query: string; mode: Mode; artifact_ids: string[]; idempotency_key: string; case_id?: string; expected_case_version?: number; catalog_context?: import('../features/catalog/copilot-contract').CatalogContext }
export interface RunReference { run_id: string; status: string; attempt?: number; last_event_sequence?: number; scheduling?: { channel?: unknown; queue_wait_ms?: unknown } }
export interface StreamEvent { run_id: string; sequence: number; type: string; step_id?: string; payload: Record<string, unknown> }
export interface RunSummary {
  run_id: string
  session_id: string
  title: string
  origin: 'workspace' | 'catalog'
  mode: Mode
  status: import('../types').RunStatus
  created_at: string
}
export interface RunPage { items: RunSummary[]; total: number; next_cursor: string | null }
export interface RunSnapshot extends RunReference { title?: string; origin?: RunSummary['origin']; next_action?: string; session_id?: string; mode?: Mode; created_at?: string; result?: unknown; error?: unknown }
export interface CapabilityInfo { id: string; mode: Mode; label: string; available: boolean }
export interface SessionSummary {
  session_id: string
  title: string
  version: number
  mode: Mode
  is_pinned: boolean
  updated_at: string
}
export interface SessionPage { items: SessionSummary[]; total: number; next_cursor: string | null }
export interface MessagePage { items: SessionDetail['messages']; next_cursor: string | null }
export interface SessionDetail {
  updated_at?: string
  is_pinned?: boolean
  next_cursor?: string | null
  session_id: string
  title?: string
  version: number
  mode: Mode
  case_id?: string
  catalog_thread?: boolean
  latest_run?: RunReference | null
  service?: Record<string, unknown> | null
  pending_input?: { id: string; version: number; question: string; target_run_id?: string; source?: Mode } | null
  messages: { id: string; role: string; blocks: unknown[]; run_id?: string | null; created_at: string }[]
}

export class PlatformApiError extends Error {
  constructor(message: string, public readonly code: string, public readonly status: number, public readonly details?: unknown) {
    super(message)
    this.name = 'PlatformApiError'
  }
}

export class RequestNotSentError extends PlatformApiError {
  constructor(message: string, status = 0) {
    super(message, 'REQUEST_NOT_SENT', status)
    this.name = 'RequestNotSentError'
  }
}

export function rejectLoginResponse(response: Response): void {
  if (response.status === 401) window.dispatchEvent(new Event('zhanggui:login-required'))
  if (response.type === 'opaqueredirect' || response.redirected || [301, 302, 303, 307, 308].includes(response.status)
    || (response.ok && /text\/html/i.test(response.headers.get('Content-Type') ?? ''))) {
    void response.body?.cancel().catch(() => {})
    window.dispatchEvent(new Event('zhanggui:login-required'))
    throw new PlatformApiError('登录状态已失效，请刷新页面重新登录。', 'AUTHENTICATION_REQUIRED', 401)
  }
}

export async function responseError(response: Response): Promise<PlatformApiError> {
  let details: unknown
  let code = 'HTTP_ERROR'
  const fallback = response.status === 401 ? '登录状态需要重新验证，请刷新页面重新进入。'
    : response.status === 403 ? '当前请求未获授权，请核对登录状态与访问权限。'
    : response.status === 429 ? '请求较频繁，请稍后再操作；已提交的任务请先读取当前状态。'
    : response.status >= 500 ? '服务暂时无法返回结果。读取请求可稍后重读；已提交的操作请先核对原状态，避免重复提交。'
    : '本次请求未完成，请核对输入或读取当前状态。'
  let message = `${fallback}（HTTP ${response.status}）`
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'error' in body) {
      const error = body.error
      if (error && typeof error === 'object') {
        if ('code' in error && typeof error.code === 'string' && error.code.trim()) code = error.code
        if ('details' in error && error.details && typeof error.details === 'object') details = error.details
        if ('message' in error && typeof error.message === 'string' && error.message.trim()) message = error.message
      }
    }
  } catch {}
  if (response.status === 403 && code === 'PUBLIC_GATEWAY_REJECTED' && message === 'Human verification required') {
    return new RequestNotSentError('安全验证未通过，本次请求未发送至业务服务，请重新验证。', response.status)
  }
  if (response.status === 404) message = '记录不存在或当前账号不可访问。'
  if (code === 'HTTP_ERROR') message = fallback
  return new PlatformApiError(message, code, response.status, details)
}

function accessSignalWithTimeout(signal?: AbortSignal) {
  const timeout = AbortSignal.timeout(30_000)
  return signal ? AbortSignal.any([signal, timeout]) : timeout
}

export class PlatformApi {
  constructor(private readonly baseUrl: string) {}

  private async request<Result>(path: string, init: RequestInit = {}, empty = false): Promise<Result> {
    const headers = new Headers(init.headers)
    if (!headers.has('Content-Type') && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
    const method = (init.method ?? 'GET').toUpperCase()
    try {
      init.signal?.throwIfAborted()
    } catch (error) {
      throw new RequestNotSentError(error instanceof Error ? error.message : '请求在发送前已停止。')
    }
    const scope = accessSignal(init.signal)
    const signal = method === 'GET' || method === 'HEAD'
      ? AbortSignal.any([scope, AbortSignal.timeout(30_000)]) : scope
    const started = performance.now()
    const response = await fetch(`${this.baseUrl.replace(/\/$/, '')}/api/v1${path}`, {
      ...init,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'manual',
      signal,
    })
    signal.throwIfAborted()
    rejectLoginResponse(response)
    if (!response.ok) throw await responseError(response)
    if (empty) {
      if (response.status !== 204) throw new PlatformApiError('未收到操作回执，请重新核对状态。', 'INVALID_RESPONSE', response.status)
      return undefined as Result
    }
    const value = await response.json() as Result
    if (value == null) throw new PlatformApiError('响应内容不完整，请重新核对状态。', 'INVALID_RESPONSE', response.status)
    signal.throwIfAborted()
    if (method === 'POST' && /^\/sessions\/[^/]+\/(runs|inputs|actions)$/.test(path)) {
      if (typeof value !== 'object' || !('run_id' in value) || typeof value.run_id !== 'string'
        || !/^[A-Za-z0-9_-]{1,128}$/.test(value.run_id) || !('status' in value) || typeof value.status !== 'string')
        throw new PlatformApiError('未收到完整任务回执，请先核对原会话。', 'INVALID_RESPONSE', response.status)
      parseRunStatus(value.status)
      markAcknowledged(value.run_id, started)
    }
    return value
  }

  getCapabilities(signal?: AbortSignal) { return this.request<{ items: CapabilityInfo[] }>('/capabilities', { signal }) }
  getMcpStatus(signal?: AbortSignal) { return this.request<import('./mcp').McpStatus>('/mcp/status', { signal }) }
  callMcpTool(name: string, argumentsValue: Record<string, unknown>, key: string, signal: AbortSignal) {
    return this.request<{ result: unknown; protocol_verified: false }>('/mcp/call', {
      method: 'POST', headers: { 'X-Mcp-Intent': 'mcp-keys.v1', 'X-Mcp-Key': key },
      body: JSON.stringify({ name, arguments: argumentsValue }), signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]),
    })
  }
  getMcpTools(signal?: AbortSignal) { return this.request<{ items: import('./mcp').McpTool[] }>('/mcp/tools', { signal }) }
  getMcpAuditLogs(limit = PAGE_SIZE, signal?: AbortSignal) {
    return this.request<{ available: boolean; items: import('./mcp').McpAuditItem[]; message?: string }>(`/mcp/audit-logs?limit=${limit}`, { signal })
  }
  getMcpKeys(
    params?: { status?: 'all' | 'active' | 'revoked' | 'expired'; q?: string; page?: number; page_size?: number; before?: string },
    signal?: AbortSignal,
  ) {
    const query = new URLSearchParams()
    if (params?.status && params.status !== 'all') query.set('status', params.status)
    if (params?.q?.trim()) query.set('q', params.q.trim())
    if (params?.page) query.set('page', String(params.page))
    if (params?.page_size) query.set('page_size', String(params.page_size))
    if (params?.before) query.set('before', params.before)
    const suffix = query.toString()
    return this.request<import('./mcp').McpKeyPage>(`/mcp/keys${suffix ? `?${suffix}` : ''}`, { signal })
  }
  issueMcpKey(input: { label: string; scopes: string[]; valid_days: number }) {
    return this.request<{ id: string; key: string; shown_once: boolean }>('/mcp/keys', {
      method: 'POST', headers: { 'X-Mcp-Intent': 'mcp-keys.v1' }, body: JSON.stringify(input), signal: AbortSignal.timeout(20_000),
    })
  }
  revokeMcpKey(id: string) {
    return this.request<{ id: string; revoked: boolean }>(`/mcp/keys/${encodeURIComponent(id)}/revoke`, {
      method: 'POST', headers: { 'X-Mcp-Intent': 'mcp-keys.v1' }, signal: AbortSignal.timeout(20_000),
    })
  }
  deleteMcpKey(id: string) {
    return this.request<{ id: string; deleted: boolean }>(`/mcp/keys/${encodeURIComponent(id)}`, {
      method: 'DELETE', headers: { 'X-Mcp-Intent': 'mcp-keys.v1' }, signal: AbortSignal.timeout(20_000),
    })
  }
  purgeRevokedMcpKeys(includeExpired = true) {
    return this.request<{ deleted_count: number }>('/mcp/keys/purge-revoked', {
      method: 'POST',
      headers: { 'X-Mcp-Intent': 'mcp-keys.v1' },
      body: JSON.stringify({ include_expired: includeExpired }),
      signal: AbortSignal.timeout(20_000),
    })
  }
  draftCatalogRequirements(input: { category_id?: string; domain_id?: string; description: string }, signal: AbortSignal) {
    return this.request<unknown>('/catalog/requirements/draft', { method: 'POST', body: JSON.stringify(input),
      signal: AbortSignal.any([signal, AbortSignal.timeout(70_000)]) })
  }
  getCatalogCategories(signal?: AbortSignal, domain?: string | null) { return this.request<unknown>(`/catalog/categories${domain ? '?domain=' + encodeURIComponent(domain) : ''}`, { signal }) }
  getCatalogSkus(query: URLSearchParams, signal?: AbortSignal) { return this.request<unknown>(`/catalog/skus?${query}`, { signal }) }
  getCatalogSku(id: string, signal?: AbortSignal) { return this.request<unknown>(`/catalog/skus/${encodeURIComponent(id)}`, { signal }) }
  getCatalogDocuments(id: string, signal?: AbortSignal) { return this.request<unknown>(`/catalog/skus/${encodeURIComponent(id)}/documents`, { signal }) }
  getCatalogAccess(signal?: AbortSignal) { return this.request<unknown>('/catalog/access', { signal }) }
  getCatalogEvidenceAudit(signal?: AbortSignal) { return this.request<unknown>('/catalog/admin/evidence-audit', { signal }) }
  searchWorkspace(q: string, group?: SearchGroup, signal?: AbortSignal) {
    const term = Array.from(q.trim()).slice(0, 80).join('')
    if (!term) return Promise.resolve(null)
    const query = new URLSearchParams({ q: term, limit: '5' })
    if (group) query.set('group', group)
    return this.request<unknown>('/workspace/search?' + query, { signal })
  }
  getRunSuggestions(runId: string, signal?: AbortSignal) {
    return this.request<{ run_id: string; status: string; ghost_prompt: string | null; follow_ups: string[]; model_name?: string | null; latency_ms?: number | null }>(
      `/runs/${encodeURIComponent(runId)}/suggestions`,
      { signal },
    )
  }
  autocompleteWorkspaceInput(
    payload: { session_id?: string | null; last_run_id?: string | null; mode: 'auto' | 'knowledge' | 'analytics' | 'service'; prefix: string },
    signal?: AbortSignal,
  ) {
    return this.request<{ completion: string; source: string; latency_ms: number }>('/workspace/autocomplete', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    })
  }
  sendWorkspaceTelemetry(events: { event_type: string; session_id?: string | null; run_id?: string | null; payload?: Record<string, unknown> }[]) {
    return this.request<{ accepted: number }>('/workspace/telemetry', {
      method: 'POST',
      body: JSON.stringify({ events }),
    })
  }
  getAdminAccess(signal?: AbortSignal) { return this.request<unknown>('/admin/access', { signal }) }
  getServiceReadiness(signal?: AbortSignal) { return this.request<unknown>('/admin/service-readiness', { signal }) }
  getProposalAccess(signal: AbortSignal) { return this.request<unknown>('/admin/ai/proposals/access', { signal }) }
  getUnboundProposalDocuments(signal?: AbortSignal) { return this.request<unknown>('/admin/ai/proposals/unbound-documents', { signal }) }
  getAdminProposal(reference: string, byKey = false, signal?: AbortSignal) {
    return this.request<unknown>(`/admin/ai/proposals${byKey ? '?key=' : '/'}${encodeURIComponent(reference)}`, { signal })
  }
  createAdminProposal(input: Record<string, unknown>) {
    return this.request<unknown>('/admin/ai/proposals', { method: 'POST', headers: { 'X-Catalog-Intent': 'catalog-admin.v1' },
      body: JSON.stringify(input), signal: AbortSignal.timeout(90_000) })
  }
  resolveAdminProposal(id: string, action: 'confirm' | 'reject', input: Record<string, unknown>) {
    return this.request<unknown>(`/admin/ai/proposals/${encodeURIComponent(id)}/${action}`, { method: 'POST',
      headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, body: JSON.stringify(input), signal: AbortSignal.timeout(40_000) })
  }
  getWorkbenchPage(kind: 'express' | 'users' | 'products' | 'orders' | 'logistics', cursor: string | null, exact: string, signal: AbortSignal) {
    const query = new URLSearchParams({ limit: String(PAGE_SIZE) })
    if (cursor) query.set('cursor', cursor)
    if (exact && kind !== 'logistics') query.set('exact', exact)
    const path = kind === 'orders' ? '/me/order-lines' : kind === 'logistics' ? `/me/orders/${encodeURIComponent(exact)}/logistics` : `/admin/${kind}`
    return this.request<unknown>(`${path}?${query}`, { signal })
  }
  getAdminAudit(cursor: string | null, signal: AbortSignal) {
    const query = new URLSearchParams({ limit: String(PAGE_SIZE) })
    if (cursor) query.set('cursor', cursor)
    return this.request<unknown>(`/admin/audit-logs?${query}`, { signal })
  }
  getCatalogGovernance(offset: number, signal: AbortSignal) {
    return this.request<{ items: { sku_id: string; model: string; version: number; known: number; applicable: number; observations: number; unresolved: number; manual_misses: number;
      missing: { id: string; label: string; reports: number }[]; documents: { id: string; title: string; document_id: string | null; usable: boolean; current: string | null; revision_id: string | null; basis: string }[] }[]; more: boolean }>(`/catalog/admin/governance?offset=${offset}`, { signal })
  }
  reviewCatalogSpec(sku: string, attribute: string, input: Record<string, unknown>) {
    return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(sku)}/specifications/${encodeURIComponent(attribute)}`, {
      method: 'PUT', headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, body: JSON.stringify(input), signal: AbortSignal.timeout(60_000) })
  }
  reviewCatalogDocument(sku: string, link: string, input: Record<string, unknown>) {
    return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(sku)}/documents/${encodeURIComponent(link)}`, {
      method: 'PUT', headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, body: JSON.stringify(input), signal: AbortSignal.timeout(60_000) })
  }
  getCatalogCommand(key: string, signal?: AbortSignal) { return this.request<unknown>(`/catalog/admin/commands/${encodeURIComponent(key)}`, { signal }) }
  getCatalogGallery(id: string, signal?: AbortSignal) { return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(id)}/gallery`, { signal }) }
  createCatalogProduct(input: Record<string, unknown>, signal?: AbortSignal) { return this.request<unknown>('/catalog/admin/products', { method: 'POST', body: JSON.stringify(input), headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, signal: AbortSignal.any([AbortSignal.timeout(60_000), ...(signal ? [signal] : [])]) }) }
  updateCatalogProduct(id: string, input: Record<string, unknown>, signal?: AbortSignal) { return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(input), headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, signal: AbortSignal.any([AbortSignal.timeout(60_000), ...(signal ? [signal] : [])]) }) }
  updateCatalogGallery(id: string, input: Record<string, unknown>, signal?: AbortSignal) { return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(id)}/gallery`, { method: 'PUT', body: JSON.stringify(input), headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, signal: AbortSignal.any([AbortSignal.timeout(60_000), ...(signal ? [signal] : [])]) }) }
  deleteCatalogImage(id: string, imageId: string, input: Record<string, unknown>, signal?: AbortSignal) { return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(id)}/images/${encodeURIComponent(imageId)}`, { method: 'DELETE', body: JSON.stringify(input), headers: { 'X-Catalog-Intent': 'catalog-admin.v1' }, signal: AbortSignal.any([AbortSignal.timeout(60_000), ...(signal ? [signal] : [])]) }) }
  uploadCatalogImage(id: string, file: File, metadata: Record<string, unknown>, signal?: AbortSignal) {
    const bytes = new TextEncoder().encode(JSON.stringify(metadata))
    const header = btoa(Array.from(bytes, value => String.fromCharCode(value)).join(''))
    if (header.length > 8192) throw new RequestNotSentError('图片来源和许可说明合计过长，请精简后提交。')
    return this.request<unknown>(`/catalog/admin/skus/${encodeURIComponent(id)}/images`, { method: 'POST', body: file,
      headers: { 'Content-Type': file.type, 'X-Catalog-Intent': 'catalog-admin.v1', 'X-Catalog-Image-Metadata': header }, signal: AbortSignal.any([AbortSignal.timeout(60_000), ...(signal ? [signal] : [])]) })
  }
  getKnowledgeDocuments(query: URLSearchParams, signal?: AbortSignal) { return this.request<unknown>(`/knowledge/documents?${query}`, { signal }) }
  getKnowledgeDocument(documentId: string, signal?: AbortSignal, view: 'user' | 'admin' = 'user') {
    return this.request<unknown>(`/knowledge/documents/${encodeURIComponent(documentId)}?view=${view}`, { signal })
  }
  setDocumentVisibility(id: string, visibility: 'public' | 'private', expectedVersion: number, signal?: AbortSignal) {
    return this.request<{ document_id: string; visibility: 'public' | 'private'; version: number }>(
      `/knowledge/documents/${encodeURIComponent(id)}/visibility`,
      { method: 'PATCH', body: JSON.stringify({ visibility, expected_version: expectedVersion }), signal })
  }
  getKnowledgeIngestion(signal?: AbortSignal) { return this.request<unknown>('/knowledge/ingestion', { signal }) }
  knowledgeAccess(signal: AbortSignal) { return this.request<{can_manage: boolean; can_recover?: boolean; can_read_governance: boolean}>('/knowledge/access', { signal }) }
  knowledgeGovernance(id: string, signal: AbortSignal) {
    return this.request<import('./knowledge-management').Governance>(`/knowledge/documents/${encodeURIComponent(id)}/governance`, { signal })
  }
  knowledgeReceipts(signal: AbortSignal) { return this.request<{items: import('./knowledge-management').Receipt[]}>('/admin/knowledge/uploads', { signal }) }
  knowledgeReceipt(jobId: string, signal: AbortSignal) { return this.request<import('./knowledge-management').Receipt>(`/admin/knowledge/uploads/${encodeURIComponent(jobId)}`, { signal }) }
  knowledgeRecoveryInventory(signal: AbortSignal, offset = 0) { return this.request<unknown>(`/admin/knowledge/recovery?limit=${PAGE_SIZE}&offset=${offset}`, { signal }) }
  knowledgeRecoveryPreview(documentId: string, signal: AbortSignal) {
    return this.request<unknown>('/admin/knowledge/recovery/preview', { method: 'POST',
      body: JSON.stringify({document_id: documentId}), headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'}, signal })
  }
  knowledgeRecoveryConfirm(input: import('./knowledge-management').RecoveryApproval, signal: AbortSignal) {
    return this.request<unknown>('/admin/knowledge/recovery/confirm', { method: 'POST', body: JSON.stringify(input),
      headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'}, signal: AbortSignal.any([AbortSignal.timeout(30_000), signal]) })
  }
  knowledgeRecoveryReceipt(key: string, signal: AbortSignal) {
    return this.request<unknown>(`/admin/knowledge/recovery/commands/${encodeURIComponent(key)}`, { signal })
  }
  knowledgeRecoveryExecute(key: string, signal: AbortSignal) {
    return this.request<import('./knowledge-management').RecoveryReceipt>(`/admin/knowledge/recovery/commands/${encodeURIComponent(key)}/execute`, {
      method: 'POST', headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'},
      signal: AbortSignal.any([AbortSignal.timeout(200_000), signal]) })
  }
  knowledgePreflight(input: Record<string, unknown>, signal: AbortSignal) {
    return this.request<{deduplicated: boolean}>('/admin/knowledge/uploads/preflight', { method: 'POST',
      body: JSON.stringify(input), headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'}, signal })
  }
  knowledgeUpload(form: FormData, signal: AbortSignal) {
    return this.request<{job_id: string; status: string}>('/admin/knowledge/uploads', { method: 'POST', body: form,
      headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'}, signal })
  }
  revokeKnowledgeRelation(id: string, signal: AbortSignal) {
    return this.request<{status: string}>(`/admin/knowledge/relations/${encodeURIComponent(id)}`, { method: 'PATCH',
      body: JSON.stringify({status: 'revoked'}), headers: {'X-Knowledge-Intent': 'knowledge-admin.v1'}, signal })
  }
  presignKnowledgeFigure(figureId: string, runId: string, signal?: AbortSignal) {
    return this.request<unknown>(`/knowledge/figures/${encodeURIComponent(figureId)}/presign?${new URLSearchParams({ run_id: runId })}`, {
      method: 'POST', body: '{}', signal: AbortSignal.any([AbortSignal.timeout(15_000), ...(signal ? [signal] : [])]),
    })
  }
  async createSession(mode?: Mode, signal?: AbortSignal) {
    const value = await this.request<{ session_id: string; version: number }>('/sessions', {
      method: 'POST', body: JSON.stringify(mode ? { mode } : {}), signal: accessSignalWithTimeout(signal),
    })
    if (typeof value.session_id !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(value.session_id)
      || !Number.isSafeInteger(value.version) || value.version < 1) {
      throw new PlatformApiError('未收到完整会话回执，请从历史核对。', 'INVALID_RESPONSE', 200)
    }
    return value
  }
  getSession(sessionId: string, signal?: AbortSignal) { return this.request<SessionDetail>(`/sessions/${encodeURIComponent(sessionId)}`, { signal }) }
  listSessions(query: URLSearchParams, signal?: AbortSignal) {
    return this.request<SessionPage>('/sessions?' + query, { signal })
  }
  listSessionMessages(id: string, query: URLSearchParams, signal?: AbortSignal) {
    return this.request<MessagePage>('/sessions/' + encodeURIComponent(id) + '/messages?' + query, { signal })
  }
  updateSession(id: string, change: { title: string } | { is_pinned: boolean }, version: number, signal?: AbortSignal) {
    return this.request<SessionSummary>('/sessions/' + encodeURIComponent(id), {
      method: 'PATCH', body: JSON.stringify({ ...change, expected_version: version }), signal: accessSignalWithTimeout(signal),
    })
  }
  deleteSession(id: string, version: number, signal?: AbortSignal) {
    return this.request<void>('/sessions/' + encodeURIComponent(id) + '?expected_version=' + version,
      { method: 'DELETE', signal: accessSignalWithTimeout(signal) }, true)
  }
  createRun(sessionId: string, input: CreateRunRequest, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/runs`, { method: 'POST', body: JSON.stringify(input), signal }) }
  cancelRun(runId: string, signal?: AbortSignal) { return this.request<RunReference>(`/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST', body: '{}', signal: AbortSignal.any([AbortSignal.timeout(15_000), ...(signal ? [signal] : [])]) }) }
  listRuns(query: URLSearchParams, signal?: AbortSignal) {
    return this.request<RunPage>(`/runs?${query}`, { signal })
  }
  getRun(runId: string, signal?: AbortSignal) { return this.request<RunSnapshot>(`/runs/${encodeURIComponent(runId)}`, { signal }) }
  createCase(sessionId: string, key: string, catalogSkuHint?: string) { return this.request<unknown>('/service-cases', { method: 'POST', body: JSON.stringify({ session_id: sessionId, idempotency_key: key, catalog_sku_hint: catalogSkuHint }) }) }
  getCase(caseId: string, signal?: AbortSignal) { return this.request<unknown>(`/service-cases/${encodeURIComponent(caseId)}`, { signal }) }
  caseCommand(caseId: string, operation: 'confirm-resolution' | 'close', payload: Record<string, unknown>, signal?: AbortSignal) { return this.request<unknown>(`/service-cases/${encodeURIComponent(caseId)}/${operation}`, { method: 'POST', body: JSON.stringify(payload), signal }) }
  submitCaseInput(sessionId: string, payload: Record<string, unknown>) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/inputs`, { method: 'POST', body: JSON.stringify(payload) }) }
  abandonCaseInput(sessionId: string, interactionId: string, version: number, signal?: AbortSignal) { return this.request<unknown>(`/sessions/${encodeURIComponent(sessionId)}/inputs/${encodeURIComponent(interactionId)}/abandon`, { method: 'POST', body: JSON.stringify({ interaction_id: interactionId, interaction_version: version }), signal }) }
  submitAction(sessionId: string, actionId: string, version: number, idempotencyKey: string, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/actions`, { method: 'POST', body: JSON.stringify({ action_id: actionId, service_version: version, idempotency_key: idempotencyKey }), signal }) }
  submitInput(sessionId: string, interactionId: string, version: number, text: string, idempotencyKey: string, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/inputs`, { method: 'POST', body: JSON.stringify({ interaction_id: interactionId, interaction_version: version, text, idempotency_key: idempotencyKey }), signal }) }

  async readEvents(runId: string, lastSequence: number, receive: (event: StreamEvent) => void, signal?: AbortSignal) {
    signal = accessSignal(signal)
    const started = performance.now()
    const decoder = new RunEventDecoder(runId, lastSequence, receive)
    const response = await fetch(`${this.baseUrl.replace(/\/$/, '')}/api/v1/runs/${encodeURIComponent(runId)}/events`, { headers: { Accept: 'text/event-stream', 'Last-Event-ID': String(lastSequence) }, credentials: 'same-origin', cache: 'no-store', redirect: 'manual', signal })
    signal.throwIfAborted()
    rejectLoginResponse(response)
    if (!response.ok) throw await responseError(response)
    if (!response.body) throw new PlatformApiError('事件响应没有可读取的内容。', 'EMPTY_EVENT_STREAM', response.status)
    if (!/^text\/event-stream(?:;|$)/i.test(response.headers.get('Content-Type') ?? '')) {
      await response.body.cancel()
      throw new RunEventError('响应不是 SSE 事件流。', 'INVALID_EVENT_STREAM')
    }
    const leaseMs = Number(response.headers.get('X-Zhanggui-Stream-Lease-Ms'))
    const leaseMatured = () => leaseMs > 0 && leaseMs <= 30000
      && performance.now() - started >= Math.max(100, leaseMs - 2000)
    const reader = response.body.getReader()
    try {
      while (true) {
        const chunk = await reader.read()
        if (chunk.done) {
          if (!leaseMatured()) decoder.push(undefined, true)
          break
        }
        decoder.push(chunk.value)
      }
    } finally {
      try { await reader.cancel() } catch {}
      reader.releaseLock()
    }
    return { lastSequence: decoder.lastSequence, renewable: leaseMatured() }
  }
}
