import type { Mode } from '../types'
import { getTurnstileToken } from './turnstile'

export interface CreateRunRequest { query: string; mode: Mode; artifact_ids: string[]; idempotency_key: string; case_id?: string; expected_case_version?: number }
export interface RunReference { run_id: string; status: string }
export interface StreamEvent { run_id: string; sequence: number; type: string; step_id?: string; payload: Record<string, unknown> }
export interface RunSnapshot extends RunReference { session_id?: string; result?: unknown; error?: unknown }
export interface CapabilityInfo { id: string; mode: Mode; label: string; available: boolean }
export interface SessionDetail {
  session_id: string
  version: number
  mode: Mode
  latest_run?: RunReference | null
  service?: Record<string, unknown> | null
  pending_input?: { id: string; version: number; question: string; target_run_id?: string } | null
  messages: { id: string; role: string; blocks: unknown[]; run_id?: string | null; created_at: string }[]
}

export class PlatformApiError extends Error {
  constructor(message: string, public readonly code: string, public readonly status: number) {
    super(message)
    this.name = 'PlatformApiError'
  }
}

async function responseError(response: Response): Promise<PlatformApiError> {
  let code = 'HTTP_ERROR'
  let message = `请求失败：HTTP ${response.status}`
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'error' in body) {
      const error = body.error
      if (error && typeof error === 'object') {
        if ('code' in error && typeof error.code === 'string' && error.code.trim()) code = error.code
        if ('message' in error && typeof error.message === 'string' && error.message.trim()) message = error.message
      }
    }
  } catch {}
  return new PlatformApiError(message, code, response.status)
}

export class PlatformApi {
  constructor(private readonly baseUrl: string) {}

  private async request<Result>(path: string, init: RequestInit = {}): Promise<Result> {
    const headers = new Headers(init.headers)
    if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
    const method = (init.method ?? 'GET').toUpperCase()
    if (method !== 'GET' && method !== 'HEAD') {
      const token = await getTurnstileToken(path === '/sessions' ? 'session' : path.includes('/cancel') ? 'cancel' : path.includes('/runs') ? 'task' : 'action')
      if (token) headers.set('X-Turnstile-Token', token)
    }
    const response = await fetch(`${this.baseUrl.replace(/\/$/, '')}/api/v1${path}`, {
      ...init,
      headers,
      credentials: 'same-origin',
    })
    if (!response.ok) throw await responseError(response)
    return response.json() as Promise<Result>
  }

  getCapabilities(signal?: AbortSignal) { return this.request<{ items: CapabilityInfo[] }>('/capabilities', { signal }) }
  getKnowledgeDocuments(query: URLSearchParams, signal?: AbortSignal) { return this.request<unknown>(`/knowledge/documents?${query}`, { signal }) }
  getKnowledgeDocument(documentId: string, signal?: AbortSignal) { return this.request<unknown>(`/knowledge/documents/${encodeURIComponent(documentId)}`, { signal }) }
  getKnowledgeIngestion(signal?: AbortSignal) { return this.request<unknown>('/knowledge/ingestion', { signal }) }
  createSession(mode?: Mode, signal?: AbortSignal) { return this.request<{ session_id: string; version: number }>('/sessions', { method: 'POST', body: JSON.stringify(mode ? { mode } : {}), signal }) }
  getSession(sessionId: string, signal?: AbortSignal) { return this.request<SessionDetail>(`/sessions/${encodeURIComponent(sessionId)}`, { signal }) }
  createRun(sessionId: string, input: CreateRunRequest, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/runs`, { method: 'POST', body: JSON.stringify(input), signal }) }
  cancelRun(runId: string, signal?: AbortSignal) { return this.request<RunReference>(`/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST', body: '{}', signal }) }
  getRun(runId: string, signal?: AbortSignal) { return this.request<RunSnapshot>(`/runs/${encodeURIComponent(runId)}`, { signal }) }
  createCase(sessionId: string, key: string) { return this.request<unknown>('/service-cases', { method: 'POST', body: JSON.stringify({ session_id: sessionId, idempotency_key: key }) }) }
  getCase(caseId: string) { return this.request<unknown>(`/service-cases/${encodeURIComponent(caseId)}`) }
  caseCommand(caseId: string, operation: 'confirm-resolution' | 'close', payload: Record<string, unknown>) { return this.request<unknown>(`/service-cases/${encodeURIComponent(caseId)}/${operation}`, { method: 'POST', body: JSON.stringify(payload) }) }
  submitCaseInput(sessionId: string, payload: Record<string, unknown>) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/inputs`, { method: 'POST', body: JSON.stringify(payload) }) }
  abandonCaseInput(sessionId: string, interactionId: string, version: number) { return this.request<unknown>(`/sessions/${encodeURIComponent(sessionId)}/inputs/${encodeURIComponent(interactionId)}/abandon`, { method: 'POST', body: JSON.stringify({ interaction_id: interactionId, interaction_version: version }) }) }
  submitAction(sessionId: string, actionId: string, version: number, idempotencyKey: string, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/actions`, { method: 'POST', body: JSON.stringify({ action_id: actionId, service_version: version, idempotency_key: idempotencyKey }), signal }) }
  submitInput(sessionId: string, interactionId: string, version: number, text: string, idempotencyKey: string, signal?: AbortSignal) { return this.request<RunReference>(`/sessions/${encodeURIComponent(sessionId)}/inputs`, { method: 'POST', body: JSON.stringify({ interaction_id: interactionId, interaction_version: version, text, idempotency_key: idempotencyKey }), signal }) }

  async readEvents(runId: string, lastSequence: number, receive: (event: StreamEvent) => void, signal?: AbortSignal) {
    const response = await fetch(`${this.baseUrl.replace(/\/$/, '')}/api/v1/runs/${encodeURIComponent(runId)}/events`, { headers: { Accept: 'text/event-stream', 'Last-Event-ID': String(lastSequence) }, credentials: 'same-origin', signal })
    if (!response.ok) throw await responseError(response)
    if (!response.body) throw new PlatformApiError('事件响应没有可读取的内容。', 'EMPTY_EVENT_STREAM', response.status)
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let sequence = lastSequence
    try {
      while (true) {
        const chunk = await reader.read()
        if (chunk.done) break
        buffer = (buffer + decoder.decode(chunk.value, { stream: true })).replace(/\r\n/g, '\n')
        const packets = buffer.split('\n\n')
        buffer = packets.pop() ?? ''
        for (const packet of packets) {
          const data = packet.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n')
          if (!data) continue
          const event = JSON.parse(data) as StreamEvent
          if (event.run_id !== runId || event.sequence <= sequence) continue
          sequence = event.sequence
          receive(event)
        }
      }
    } finally {
      try { await reader.cancel() } catch {}
      reader.releaseLock()
    }
    return sequence
  }
}
