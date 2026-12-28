import type { Block, Mode, RunStatus, Step } from '../types'
import { PlatformApi, PlatformApiError, type RunReference, type StreamEvent } from './api'
import { createEventRun, eventRecord, isSettledRun, reduceRunEvent, reduceRunSnapshot, RunEventError } from './run-events'
import type { ReferenceOptions } from './session-references'
import { reconnectDelay } from './reconnect'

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
    const reference = await this.api.createRun(sessionId, {
      query,
      mode,
      artifact_ids: [],
      idempotency_key: crypto.randomUUID(),
    })
    this.references.onReference?.(sessionId, reference.run_id)
    signal.throwIfAborted()
    return this.follow(reference, onEvent, signal, mode)
  }

  async resume(interactionId: string, version: number, text: string, onEvent: (event: StreamEvent) => void, signal: AbortSignal, mode: Mode = 'analytics') {
    if (!this.sessionId) throw new Error('当前知识会话尚未建立。')
    signal.throwIfAborted()
    const reference = await this.api.submitInput(this.sessionId, interactionId, version, text, crypto.randomUUID())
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
    let current = createEventRun(reference, mode)
    let interaction: AnalyticsRunResult['interaction']
    for (let reconnect = 0; reconnect < 3; reconnect++) {
      if (reconnect) await reconnectDelay(reconnect - 1, signal)
      let callbackFailed = false
      let renewable = false
      try {
        const stream = await this.api.readEvents(reference.run_id, current.lastEventSequence ?? 0, event => {
          current = reduceRunEvent(current, event)
          try { onEvent(event) } catch (error) { callbackFailed = true; throw error }
        }, signal)
        renewable = stream.renewable
      } catch (error) {
        if (callbackFailed || signal.aborted || (error instanceof PlatformApiError && error.status < 500)) throw error
      }
      const snapshot = await this.api.getRun(reference.run_id, signal)
      current = reduceRunSnapshot(current, snapshot)
      const result = eventRecord(snapshot.result)
      const value = eventRecord(result?.interaction)
      interaction = value && typeof value.interaction_id === 'string' && typeof value.interaction_version === 'number'
        && typeof value.question === 'string' ? value as AnalyticsRunResult['interaction'] : undefined
      if (isSettledRun(current.status)) {
        return { runId: reference.run_id, status: current.status, blocks: current.blocks,
          decisionSummary: current.decisionSummary,
          evidenceAssessment: current.evidenceAssessment,
          evidenceAssessments: current.evidenceAssessments,
          schemaVersion: typeof result?.schema_version === 'string' ? result.schema_version : undefined,
          steps: current.steps, error: current.error, interaction: current.status === 'waiting_input' ? interaction : undefined }
      }
      if (renewable) reconnect = -1
    }
    throw new RunEventError(`任务 ${reference.run_id} 仍在执行，未重复提交，请读取任务快照核对。`, 'RUN_STILL_ACTIVE')
  }

  async cancel(runId: string): Promise<void> {
    await this.api.cancelRun(runId)
  }
}

export const analyticsClient = new AnalyticsClient()
