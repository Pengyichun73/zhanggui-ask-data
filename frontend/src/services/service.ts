import type { Block, CancelControlState, Run, RunExecutionChannel, RunStatus, Step } from '../types'
import { normalizeResultBlocks, readResultBlocks } from './result-contract'
import { PlatformApi, PlatformApiError, type RunReference, type RunSnapshot, type SessionDetail, type StreamEvent } from './api'
import { resolveBaseUrl } from './analytics'
import { createEventRun, isFinalRun, freezeRun, parseRunStatus, reduceRunEvent, reduceRunSnapshot } from './run-events'
import type { ReferenceOptions } from './session-references'
import { reconnectDelay } from './reconnect'
import { observeRun, readRunState, readWorkspaceInput, submitIntent } from './run-recovery'

export interface ServiceOption {
  action_id: string
  label: string
  description?: string
  value?: unknown
}

export interface ServiceInteraction {
  interaction_id: string
  interaction_version: number
  question: string
  options: ServiceOption[]
  service_version: number
  pending_action: Record<string, unknown> | null
}

export interface ServiceState {
  flow_id?: string | null
  step_id?: string | null
  slots?: Record<string, unknown>
  version: number
}

export interface ServiceRunResult {
  decisionSummary?: import('./decision-summary').DecisionSummary
  evidenceAssessment?: import('./decision-summary').EvidenceAssessment
  evidenceAssessments?: Record<string, import('./decision-summary').EvidenceAssessment>
  displayFrozen?: boolean
  cancelControl?: CancelControlState
  contentResetSequence?: number
  readDenied?: boolean
  sessionId: string
  runId: string | null
  status: RunStatus | null
  blocks: Block[]
  interaction: ServiceInteraction | null
  service: ServiceState | null
  error?: string
  steps?: Step[]
  executionChannel?: RunExecutionChannel
  queueWaitMs?: number | null
}

export interface ServiceRequestOptions extends ReferenceOptions {
  onEvent?: (event: StreamEvent) => void
  signal?: AbortSignal
}

export interface ServiceRestoreOptions extends ServiceRequestOptions {
  subscribe?: boolean
}

export interface ServiceErrorContext {
  code: string
  status?: number
  sessionId?: string
  runId?: string
  idempotencyKey?: string
  outcomeUnknown?: boolean
  cause?: unknown
}

export class ServiceClientError extends Error {
  readonly code: string
  readonly status?: number
  readonly sessionId?: string
  readonly runId?: string
  readonly idempotencyKey?: string
  readonly outcomeUnknown: boolean

  constructor(message: string, context: ServiceErrorContext) {
    super(message, { cause: context.cause })
    this.name = 'ServiceClientError'
    this.code = context.code
    this.status = context.status
    this.sessionId = context.sessionId
    this.runId = context.runId
    this.idempotencyKey = context.idempotencyKey
    this.outcomeUnknown = context.outcomeUnknown ?? false
  }
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

function interaction(value: unknown): ServiceInteraction | null {
  const data = record(value)
  if (!data || typeof data.interaction_id !== 'string' || typeof data.interaction_version !== 'number'
    || typeof data.question !== 'string' || typeof data.service_version !== 'number') return null
  const options = Array.isArray(data.options) ? data.options.flatMap(value => {
    const option = record(value)
    if (!option || typeof option.action_id !== 'string' || typeof option.label !== 'string') return []
    return [{ action_id: option.action_id, label: option.label,
      ...(typeof option.description === 'string' ? { description: option.description } : {}),
      ...('value' in option ? { value: option.value } : {}) }]
  }) : []
  return { interaction_id: data.interaction_id, interaction_version: data.interaction_version,
    question: data.question, options, service_version: data.service_version, pending_action: record(data.pending_action) }
}

function serviceState(value: unknown): ServiceState | null {
  const data = record(value)
  if (!data || typeof data.version !== 'number') return null
  return {
    version: data.version,
    ...(typeof data.flow_id === 'string' || data.flow_id === null ? { flow_id: data.flow_id } : {}),
    ...(typeof data.step_id === 'string' || data.step_id === null ? { step_id: data.step_id } : {}),
    ...(record(data.slots) ? { slots: record(data.slots)! } : {}),
  }
}

function runStatus(value: string): RunStatus {
  try { return parseRunStatus(value) }
  catch { throw new ServiceClientError('服务端返回了未知任务状态。', { code: 'INVALID_RUN_STATUS' }) }
}

export class ServiceClient {
  private readonly api: PlatformApi
  private current: ServiceRunResult | null = null
  private busy = false
  private eventRun: Run | null = null
  private cancellationRequests = new Map<string, Promise<RunReference>>()
  private idle = Promise.resolve()

  async whenIdle(signal?: AbortSignal): Promise<void> {
    signal?.throwIfAborted()
    await this.idle
    signal?.throwIfAborted()
  }

  constructor(baseUrl: string = resolveBaseUrl()) {
    this.api = new PlatformApi(baseUrl)
  }

  get state(): ServiceRunResult | null { return this.current }
  get sessionId(): string | null { return this.current?.sessionId ?? null }
  get runId(): string | null { return this.current?.runId ?? null }

  start(query: string, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(async () => {
      if (!this.current) {
        const created = await this.post(() => this.api.createSession('service'), options)
        this.current = this.empty(created.session_id)
        options.onReference?.(created.session_id)
      }
      const sessionId = this.current.sessionId
      return this.submit(['run', sessionId, 'service', query], key => this.api.createRun(sessionId, {
        query, mode: 'service', artifact_ids: [], idempotency_key: key,
      }), options)
    })
  }

  choose(actionId: string, serviceVersion: number, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(() => {
      const sessionId = this.requireSession()
      return this.submit(['action', sessionId, actionId, serviceVersion], key => this.api.submitAction(sessionId, actionId, serviceVersion, key), options)
    })
  }

  answer(interactionId: string, interactionVersion: number, text: string, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(() => {
      const sessionId = this.requireSession()
      return this.submit(['input', sessionId, interactionId, interactionVersion, text], key => this.api.submitInput(sessionId, interactionId, interactionVersion, text, key), options)
    })
  }

  freeze(runId: string): void {
    if (!this.current || this.current.runId !== runId || (this.current.status && isFinalRun(this.current.status))) return
    this.eventRun = freezeRun(this.eventRun?.id === runId ? this.eventRun
      : { ...createEventRun({ run_id: runId, status: this.current.status ?? 'running' }, 'service'), blocks: this.current.blocks })
    this.current.displayFrozen = true
    this.current.cancelControl = 'requesting'
  }

  async cancel(runId: string, _options: Pick<ServiceRequestOptions, 'signal'> = {}): Promise<RunReference> {
    const pending = this.cancellationRequests.get(runId)
    if (pending) return pending
    this.freeze(runId)
    const request = this.cancelCurrent(runId).finally(() => this.cancellationRequests.delete(runId))
    this.cancellationRequests.set(runId, request)
    return request
  }

  private async cancelCurrent(runId: string): Promise<RunReference> {
    const signal = AbortSignal.timeout(15_000)
    let reference: RunReference
    try {
      const pending = this.current?.runId === runId && this.current.status === 'waiting_input' ? this.current.interaction : null
      if (pending) {
        await this.api.abandonCaseInput(this.requireSession(), pending.interaction_id, pending.interaction_version, signal)
        reference = await this.api.getRun(runId, signal)
      } else reference = await this.api.cancelRun(runId, signal)
      if (this.current?.runId === runId && !isFinalRun(this.current.status ?? '')) this.current.cancelControl = 'accepted'
      for (let index = 0; index < 8; index++) {
        const snapshot = await this.api.getRun(runId, signal)
        if (this.current?.runId !== runId) break
        this.applySnapshot(snapshot)
        reference = snapshot
        if (isFinalRun(snapshot.status)) break
        await reconnectDelay(0, signal)
      }
      if (this.current?.runId === runId && !isFinalRun(this.current.status ?? '')) this.current.cancelControl = 'unconfirmed'
    } catch (error) {
      if (this.current?.runId === runId && !isFinalRun(this.current.status ?? '')) this.current.cancelControl = 'unconfirmed'
      if (this.current?.runId === runId && error instanceof PlatformApiError && [401, 403, 404].includes(error.status)) {
        this.current.blocks = []
        this.current.readDenied = true
        this.current.decisionSummary = undefined
        this.current.evidenceAssessment = undefined
        this.current.evidenceAssessments = undefined
        if (this.eventRun) this.eventRun = { ...this.eventRun, blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, readDenied: true }
      }
      throw this.wrap(error, '取消请求结果未知，请读取任务快照核对，勿直接重复提交。', {
        code: error instanceof PlatformApiError ? error.code : 'SUBMISSION_UNKNOWN',
        status: error instanceof PlatformApiError ? error.status : undefined,
        runId, outcomeUnknown: !(error instanceof PlatformApiError) || error.status >= 500,
      })
    }
    return reference
  }

  restore(sessionId: string, options: ServiceRestoreOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(async () => {
      const detail = await this.api.getSession(sessionId, options.signal)
      if (detail.session_id !== sessionId || detail.mode !== 'service' || detail.case_id || detail.catalog_thread) throw this.wrap(null, '恢复的会话不匹配。', { code: 'SESSION_ID_MISMATCH' })
      this.current = this.empty(detail.session_id)
      const runId = detail.pending_input ? detail.pending_input.target_run_id : detail.latest_run?.run_id
      if (detail.pending_input && !runId) throw this.wrap(null, '原交互缺少目标任务。', { code: 'STALE_INPUT' })
      this.current.runId = runId ?? null
      options.onReference?.(detail.session_id, runId ?? undefined)
      this.applySession(detail)
      if (runId) {
        const snapshot = await readRunState(this.api, runId, options.signal ?? new AbortController().signal, sessionId)
        if (snapshot.mode !== 'service') throw this.wrap(null, '恢复的客服任务不匹配。', { code: 'SESSION_ID_MISMATCH' })
        this.applySnapshot(snapshot)
        if (snapshot.status === 'waiting_input' && !readWorkspaceInput(detail, snapshot)?.service) {
          this.current.interaction = null
          this.current.blocks = this.current.blocks.filter(block => block.type !== 'options')
          throw this.wrap(null, '原交互已更新，请重新读取。', { code: 'STALE_INPUT' })
        }
        if (options.subscribe !== false && ['queued', 'running', 'cancelling'].includes(snapshot.status)) {
          await this.follow(runId, options)
        }
      }
      return this.current
    })
  }

  private empty(sessionId: string): ServiceRunResult {
    return { sessionId, runId: null, status: null, blocks: [], interaction: null, service: null, steps: [] }
  }

  private requireSession(): string {
    if (!this.current) throw new ServiceClientError('请先开始或恢复会话。', { code: 'SESSION_REQUIRED' })
    return this.current.sessionId
  }

  private async exclusive<Result>(operation: () => Promise<Result>): Promise<Result> {
    if (this.busy) throw new ServiceClientError('当前请求尚未结束，请先等待或取消读取。', {
      code: 'CLIENT_BUSY', sessionId: this.sessionId ?? undefined, runId: this.runId ?? undefined,
    })
    this.busy = true
    let finish!: () => void
    this.idle = new Promise<void>(resolve => { finish = resolve })
    try {
      return await operation()
    } catch (error) {
      if (error instanceof ServiceClientError) throw error
      throw this.wrap(error, '读取会话失败，请通过 GET 快照核对任务状态。')
    } finally {
      this.busy = false
      finish()
    }
  }

  private wrap(error: unknown, message: string, context: Partial<ServiceErrorContext> = {}): ServiceClientError {
    if ((error instanceof PlatformApiError || error instanceof ServiceClientError) && [401, 403, 404].includes(error.status ?? 0)) {
      if (this.current) { this.current.blocks = []; this.current.decisionSummary = undefined; this.current.evidenceAssessment = undefined; this.current.evidenceAssessments = undefined; this.current.readDenied = true }
      if (this.eventRun) this.eventRun = { ...this.eventRun, blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, readDenied: true }
    }
    return new ServiceClientError(error instanceof PlatformApiError ? error.message : message, {
      code: error instanceof PlatformApiError ? error.code : 'READ_FAILED',
      status: error instanceof PlatformApiError ? error.status : undefined,
      sessionId: this.sessionId ?? undefined, runId: this.runId ?? undefined, cause: error, ...context,
    })
  }

  private async post<Result>(operation: () => Promise<Result>, options: ServiceRequestOptions, submittedKey?: () => string | undefined): Promise<Result> {
    if (options.signal?.aborted) throw this.wrap(options.signal.reason, '请求已取消。', { code: 'ABORTED', runId: undefined })
    try {
      return await operation()
    } catch (error) {
      const unknown = !(error instanceof PlatformApiError) || error.status >= 500
      throw this.wrap(error, '提交结果未知，请读取会话或任务快照核对，勿直接重复提交。', {
        code: error instanceof PlatformApiError ? error.code : 'SUBMISSION_UNKNOWN',
        runId: undefined, idempotencyKey: submittedKey?.(), outcomeUnknown: unknown,
      })
    }
  }

  private async submit(identity: unknown[], operation: (key: string) => Promise<RunReference>, options: ServiceRequestOptions): Promise<ServiceRunResult> {
    let key: string | undefined
    const reference = await this.post(() => submitIntent(identity, attempt => {
      key = attempt
      return operation(attempt)
    }), options, () => key)
    this.current = { ...this.empty(this.requireSession()), service: this.current?.service ?? null, runId: reference.run_id }
    options.onReference?.(this.current.sessionId, reference.run_id)
    try {
      options.signal?.throwIfAborted()
      this.current.status = runStatus(reference.status)
      await this.follow(reference.run_id, options)
      return this.current
    } catch (error) {
      throw this.wrap(error, '任务已提交，读取结果失败，请通过 GET 快照核对。', {
        ...(error instanceof ServiceClientError ? { code: error.code, status: error.status } : {}),
        runId: reference.run_id, idempotencyKey: key,
      })
    }
  }

  private async follow(runId: string, options: ServiceRequestOptions): Promise<void> {
    this.eventRun = { ...createEventRun({ run_id: runId, status: this.current?.status ?? 'running' }, 'service'),
      blocks: this.current?.blocks ?? [], displayFrozen: this.current?.displayFrozen, cancelControl: this.current?.cancelControl,
      contentResetSequence: this.current?.contentResetSequence, readDenied: this.current?.readDenied }
    try {
      const { snapshot } = await observeRun(this.api, { run_id: runId, status: this.eventRun.status }, 'service', {
        signal: options.signal, parent: this.requireSession(),
        onEvent: event => {
          this.applyEvent(event)
          try { options.onEvent?.(event) } catch (error) {
            throw this.wrap(error, '事件回调执行失败。', { code: 'EVENT_CALLBACK_FAILED', runId })
          }
        },
        apply: (run, snapshot) => {
          if (snapshot) { this.eventRun = run; this.applySnapshot(snapshot) }
        },
      })
      const detail = await this.api.getSession(this.requireSession(), options.signal)
      if (detail.session_id !== snapshot.session_id || detail.mode !== 'service' || detail.case_id || detail.catalog_thread
        || (snapshot.status === 'waiting_input' && !readWorkspaceInput(detail, snapshot)?.service)) {
        if (this.current) {
          this.current.interaction = null
          this.current.blocks = this.current.blocks.filter(block => block.type !== 'options')
        }
        throw this.wrap(null, '客服任务已变化，请重新读取原会话。', { code: 'STALE_INPUT' })
      }
      this.applySession(detail)
    } catch (error) {
      if (error instanceof PlatformApiError && [401, 403, 404].includes(error.status)) {
        this.eventRun = null
        if (this.current) Object.assign(this.current, { blocks: [], steps: [], interaction: null, service: null,
          decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, readDenied: true })
      }
      throw error
    }
  }

  private applyResult(value: unknown): void {
    if (!this.current) return
    const result = record(value)
    if (!result) return
    if (this.current.displayFrozen || this.current.readDenied) return
    if (Array.isArray(result.blocks) && result.blocks.length) this.current.blocks = readResultBlocks(result)
    if ('interaction' in result) this.current.interaction = interaction(result.interaction)
    if ('service' in result) this.current.service = serviceState(result.service)
  }

  private applySnapshot(snapshot: RunSnapshot): void {
    if (!this.current) return
    if (this.current.runId && snapshot.run_id !== this.current.runId) {
      throw this.wrap(null, '任务快照与当前客服查询不匹配。', { code: 'RUN_ID_MISMATCH' })
    }
    if (snapshot.session_id && snapshot.session_id !== this.current.sessionId) {
      throw this.wrap(null, '任务不属于当前客服会话。', { code: 'SESSION_ID_MISMATCH' })
    }
    this.eventRun = reduceRunSnapshot(this.eventRun?.id === snapshot.run_id ? this.eventRun
      : createEventRun(snapshot, 'service'), snapshot)
    this.current.runId = snapshot.run_id
    this.current.status = this.eventRun.status
    this.current.blocks = this.eventRun.blocks
    this.current.error = this.eventRun.error
    this.current.steps = this.eventRun.steps
    this.current.executionChannel = this.eventRun.executionChannel
    this.current.queueWaitMs = this.eventRun.queueWaitMs
    this.current.decisionSummary = this.eventRun.decisionSummary
    this.current.evidenceAssessment = this.eventRun.evidenceAssessment
    this.current.evidenceAssessments = this.eventRun.evidenceAssessments
    this.current.displayFrozen = this.eventRun.displayFrozen
    this.current.cancelControl = this.eventRun.cancelControl
    this.current.contentResetSequence = this.eventRun.contentResetSequence
    this.current.readDenied = this.eventRun.readDenied
    if (snapshot.status === this.eventRun.status && !this.current.displayFrozen && !['cancelled', 'failed', 'interrupted'].includes(snapshot.status)
      && !(snapshot.status === 'completed' && record(snapshot.result)?.interaction)) this.applyResult(snapshot.result)
    if (snapshot.status !== 'waiting_input') this.current.interaction = null
  }

  private applySession(detail: SessionDetail): void {
    if (!this.current) return
    this.current.service = serviceState(detail.service)
    const lastAssistant = [...detail.messages].reverse().find(message => message.role === 'assistant')
    if (lastAssistant && !this.current.displayFrozen && !this.current.readDenied && !['cancelled', 'failed', 'interrupted'].includes(this.current.status ?? '') && (!this.current.runId || lastAssistant.run_id === this.current.runId)) {
      this.current.blocks = normalizeResultBlocks(lastAssistant.blocks)
        .filter(block => block.type !== 'options' || this.current?.status === 'waiting_input')
    }
  }

  private applyEvent(event: StreamEvent): void {
    if (!this.current || !this.eventRun || event.run_id !== this.current.runId) return
    const previous = this.eventRun
    this.eventRun = reduceRunEvent(previous, event)
    if (this.eventRun === previous) return
    this.current.status = this.eventRun.status
    this.current.blocks = this.eventRun.blocks
    this.current.error = this.eventRun.error
    this.current.steps = this.eventRun.steps
    this.current.executionChannel = this.eventRun.executionChannel
    this.current.queueWaitMs = this.eventRun.queueWaitMs
    this.current.decisionSummary = this.eventRun.decisionSummary
    this.current.evidenceAssessment = this.eventRun.evidenceAssessment
    this.current.evidenceAssessments = this.eventRun.evidenceAssessments
    this.current.displayFrozen = this.eventRun.displayFrozen
    this.current.cancelControl = this.eventRun.cancelControl
    this.current.contentResetSequence = this.eventRun.contentResetSequence
    this.current.readDenied = this.eventRun.readDenied
    if (this.current.status !== 'waiting_input') this.current.interaction = null
    if (['completed', 'failed', 'cancelled', 'interrupted'].includes(previous.status)) return
    const payload = event.payload
    switch (event.type) {
      case 'run.waiting_input':
      case 'input.required':
        this.current.interaction = interaction(payload.interaction ?? payload)
        this.applyResult(payload)
        break
      case 'run.completed':
        if (!record(payload.result)?.interaction) this.applyResult(payload.result)
        break
    }
  }
}

const sessionClients = new Map<string, ServiceClient>()

export function serviceClientFor(localId: string): ServiceClient {
  let client = sessionClients.get(localId)
  if (!client) { client = new ServiceClient(); sessionClients.set(localId, client) }
  return client
}

export function forgetServiceClient(localId: string): void { sessionClients.delete(localId) }
