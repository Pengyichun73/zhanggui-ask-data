import type { Block, Mode, RunStatus, Step } from '../types'
import { PlatformApi, PlatformApiError, type RunReference, type StreamEvent } from './api'
import { eventRecord } from './run-events'
import type { ReferenceOptions } from './session-references'
import { observeRun, readWorkspaceInput, submitIntent } from './run-recovery'

export interface AnalyticsRunResult {
  decisionSummary?: import('./decision-summary').DecisionSummary
  evidenceAssessment?: import('./decision-summary').EvidenceAssessment
  evidenceAssessments?: Record<string, import('./decision-summary').EvidenceAssessment>
  schemaVersion?: string
  runId: string
  status: RunStatus
  blocks: Block[]
  steps: Step[]
  error?: string
  interaction?: { interaction_id: string; interaction_version: number; question: string }
}

export function resolveBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()
  return configured ? configured.replace(/\/$/, '') : ''
}

export class AnalyticsClient {
  private readonly api: PlatformApi
  private sessionId: string | null = null

  constructor(baseUrl: string = resolveBaseUrl(), sessionId: string | null = null, private readonly references: ReferenceOptions = {}) {
    this.api = new PlatformApi(baseUrl)
    this.sessionId = sessionId
  }

  private async ensureSession(mode: Mode): Promise<string> {
    if (!this.sessionId) {
      const created = await this.api.createSession(mode)
      this.sessionId = created.session_id
      this.references.onReference?.(this.sessionId)
    }
    return this.sessionId
  }

  async run(
    query: string,
    onEvent: (event: StreamEvent) => void,
    signal: AbortSignal,
    mode: Mode = 'analytics',
  ): Promise<AnalyticsRunResult> {
    signal.throwIfAborted()
    const sessionId = await this.ensureSession(mode)
    signal.throwIfAborted()
    const reference = await submitIntent(['run', sessionId, mode, query], key => this.api.createRun(sessionId, {
      query,
      mode,
      artifact_ids: [],
      idempotency_key: key,
    }))
    this.references.onReference?.(sessionId, reference.run_id)
    signal.throwIfAborted()
    return this.follow(reference, onEvent, signal, mode)
  }

  async resume(interactionId: string, version: number, text: string, onEvent: (event: StreamEvent) => void, signal: AbortSignal, mode: Mode = 'analytics') {
    if (!this.sessionId) throw new Error('当前知识会话尚未建立。')
    signal.throwIfAborted()
    const sessionId = this.sessionId
    const reference = await submitIntent(['input', sessionId, interactionId, version, text],
      key => this.api.submitInput(sessionId, interactionId, version, text, key))
    this.references.onReference?.(this.sessionId, reference.run_id)
    signal.throwIfAborted()
    return this.follow(reference, onEvent, signal, mode)
  }

  async abandon(interactionId: string, version: number, signal?: AbortSignal) {
    if (!this.sessionId) throw new Error('当前知识会话尚未建立。')
    await this.api.abandonCaseInput(this.sessionId, interactionId, version, signal)
  }

  resumeRun(reference: RunReference, onEvent: (event: StreamEvent) => void, signal: AbortSignal, mode: Mode = 'analytics') {
    return this.follow(reference, onEvent, signal, mode)
  }

  private async follow(reference: RunReference, onEvent: (event: StreamEvent) => void, signal: AbortSignal, mode: Mode): Promise<AnalyticsRunResult> {
    const { run: current, snapshot } = await observeRun(this.api, reference, mode,
      { signal, onEvent, parent: this.sessionId ?? undefined })
    const result = eventRecord(snapshot.result)
    let interaction: AnalyticsRunResult['interaction']
    if (current.status === 'waiting_input') {
      const detail = await this.api.getSession(snapshot.session_id!, signal)
      const pending = readWorkspaceInput(detail, snapshot)
      if (!pending || detail.case_id) throw new PlatformApiError('待办已变化，请重新读取原会话。', 'STALE_INPUT', 409)
      interaction = { interaction_id: pending.id, interaction_version: pending.version, question: pending.question }
    }
    return { runId: reference.run_id, status: current.status, blocks: current.blocks,
      decisionSummary: current.decisionSummary, evidenceAssessment: current.evidenceAssessment,
      evidenceAssessments: current.evidenceAssessments,
      schemaVersion: typeof result?.schema_version === 'string' ? result.schema_version : undefined,
      steps: current.steps, error: current.error, interaction }
  }

  async cancel(runId: string): Promise<void> {
    await this.api.cancelRun(runId)
  }
}

export const analyticsClient = new AnalyticsClient()
