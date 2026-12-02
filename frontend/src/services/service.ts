import type { Block, RunStatus } from '../types'
import { PlatformApi, PlatformApiError, type RunReference, type RunSnapshot, type SessionDetail, type StreamEvent } from './api'
import { resolveBaseUrl } from './analytics'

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
  sessionId: string
  runId: string | null
  status: RunStatus | null
  blocks: Block[]
  interaction: ServiceInteraction | null
  service: ServiceState | null
  error?: string
}

export interface ServiceRequestOptions {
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
  const statuses: string[] = ['queued', 'running', 'waiting_input', 'completed', 'failed', 'cancelling', 'cancelled', 'interrupted']
  if (!statuses.includes(value)) throw new ServiceClientError('服务端返回了未知任务状态。', { code: 'INVALID_RUN_STATUS' })
  return value as RunStatus
}

export class ServiceClient {
  private readonly api: PlatformApi
  private current: ServiceRunResult | null = null
  private busy = false

  constructor(baseUrl: string = resolveBaseUrl()) {
    this.api = new PlatformApi(baseUrl)
  }

  get state(): ServiceRunResult | null { return this.current }
  get sessionId(): string | null { return this.current?.sessionId ?? null }
  get runId(): string | null { return this.current?.runId ?? null }

  start(query: string, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(async () => {
      if (!this.current) {
        const created = await this.post(() => this.api.createSession('service', options.signal), options)
        this.current = this.empty(created.session_id)
      }
      const sessionId = this.current.sessionId
      return this.submit(key => this.api.createRun(sessionId, {
        query, mode: 'service', artifact_ids: [], idempotency_key: key,
      }, options.signal), options)
    })
  }

  choose(actionId: string, serviceVersion: number, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(() => {
      const sessionId = this.requireSession()
      return this.submit(key => this.api.submitAction(sessionId, actionId, serviceVersion, key, options.signal), options)
    })
  }

  answer(interactionId: string, interactionVersion: number, text: string, options: ServiceRequestOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(() => {
      const sessionId = this.requireSession()
      return this.submit(key => this.api.submitInput(sessionId, interactionId, interactionVersion, text, key, options.signal), options)
    })
  }

  async cancel(runId: string, options: Pick<ServiceRequestOptions, 'signal'> = {}): Promise<RunReference> {
    if (options.signal?.aborted) throw this.wrap(options.signal.reason, '请求已取消。', { code: 'ABORTED', runId })
    let reference: RunReference
    try {
      reference = await this.api.cancelRun(runId, options.signal)
    } catch (error) {
      throw this.wrap(error, '取消请求结果未知，请读取任务快照核对，勿直接重复提交。', {
        code: error instanceof PlatformApiError ? error.code : 'SUBMISSION_UNKNOWN',
        runId, outcomeUnknown: !(error instanceof PlatformApiError) || error.status >= 500,
      })
    }
    try {
      if (this.current?.runId === reference.run_id) {
        this.current.status = runStatus(reference.status)
        if (reference.status !== 'waiting_input') this.current.interaction = null
      }
    } catch (error) {
      throw this.wrap(error, '取消请求已提交，请读取任务快照核对状态。', {
        code: error instanceof ServiceClientError ? error.code : 'READ_FAILED', runId,
      })
    }
    return reference
  }

  restore(sessionId: string, options: ServiceRestoreOptions = {}): Promise<ServiceRunResult> {
    return this.exclusive(async () => {
      const detail = await this.api.getSession(sessionId, options.signal)
      this.current = this.empty(detail.session_id)
      const latest = detail.messages.at(-1)
      const runId = detail.latest_run?.run_id ?? detail.pending_input?.target_run_id ?? latest?.run_id
      this.current.runId = runId ?? null
      this.applySession(detail)
      if (runId) {
        const snapshot = await this.api.getRun(runId, options.signal)
        this.applySnapshot(snapshot)
        if (options.subscribe !== false && ['queued', 'running', 'cancelling'].includes(snapshot.status)) {
          await this.follow(runId, options)
        }
      }
      return this.current
    })
  }

  private empty(sessionId: string): ServiceRunResult {
    return { sessionId, runId: null, status: null, blocks: [], interaction: null, service: null }
  }

  private requireSession(): string {
    if (!this.current) throw new ServiceClientError('请先开始或恢复会话。', { code: 'SESSION_REQUIRED' })
    return this.current.sessionId
  }

  private async exclusive(operation: () => Promise<ServiceRunResult>): Promise<ServiceRunResult> {
    if (this.busy) throw new ServiceClientError('当前请求尚未结束，请先等待或取消读取。', {
      code: 'CLIENT_BUSY', sessionId: this.sessionId ?? undefined, runId: this.runId ?? undefined,
    })
    this.busy = true
    try {
      return await operation()
    } catch (error) {
      if (error instanceof ServiceClientError) throw error
      throw this.wrap(error, '读取会话失败，请通过 GET 快照核对任务状态。')
    } finally {
      this.busy = false
    }
  }

  private wrap(error: unknown, message: string, context: Partial<ServiceErrorContext> = {}): ServiceClientError {
    return new ServiceClientError(error instanceof PlatformApiError ? error.message : message, {
      code: error instanceof PlatformApiError ? error.code : 'READ_FAILED',
      status: error instanceof PlatformApiError ? error.status : undefined,
      sessionId: this.sessionId ?? undefined, runId: this.runId ?? undefined, cause: error, ...context,
    })
  }

  private async post<Result>(operation: () => Promise<Result>, options: ServiceRequestOptions, key?: string): Promise<Result> {
    if (options.signal?.aborted) throw this.wrap(options.signal.reason, '请求已取消。', { code: 'ABORTED', runId: undefined })
    try {
      return await operation()
    } catch (error) {
      const unknown = !(error instanceof PlatformApiError) || error.status >= 500
      throw this.wrap(error, '提交结果未知，请读取会话或任务快照核对，勿直接重复提交。', {
        code: error instanceof PlatformApiError ? error.code : 'SUBMISSION_UNKNOWN',
        runId: undefined, idempotencyKey: key, outcomeUnknown: unknown,
      })
    }
  }

  private async submit(operation: (key: string) => Promise<RunReference>, options: ServiceRequestOptions): Promise<ServiceRunResult> {
    const key = crypto.randomUUID()
    const reference = await this.post(() => operation(key), options, key)
    this.current = { ...this.empty(this.requireSession()), service: this.current?.service ?? null, runId: reference.run_id }
    try {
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
    let callbackError: unknown
    let callbackFailed = false
    try {
      await this.api.readEvents(runId, 0, event => {
        this.applyEvent(event)
        try { options.onEvent?.(event) } catch (error) { callbackFailed = true; callbackError = error; throw error }
      }, options.signal)
    } catch (error) {
      if (callbackFailed) throw this.wrap(callbackError, '事件回调执行失败。', { code: 'EVENT_CALLBACK_FAILED', runId })
      if (options.signal?.aborted) throw this.wrap(error, '读取已取消，任务可能仍在服务端执行。', { code: 'ABORTED', runId })
    }
    this.applySnapshot(await this.api.getRun(runId, options.signal))
    this.applySession(await this.api.getSession(this.requireSession(), options.signal))
  }

  private applyResult(value: unknown): void {
    if (!this.current) return
    const result = record(value)
    if (!result) return
    if (Array.isArray(result.blocks)) this.current.blocks = result.blocks as Block[]
    if ('interaction' in result) this.current.interaction = interaction(result.interaction)
    if ('service' in result) this.current.service = serviceState(result.service)
  }

  private applySnapshot(snapshot: RunSnapshot): void {
    if (!this.current) return
    this.current.runId = snapshot.run_id
    this.current.status = runStatus(snapshot.status)
    this.applyResult(snapshot.result)
    if (snapshot.status !== 'waiting_input') this.current.interaction = null
    const error = record(snapshot.error)
    this.current.error = typeof error?.message === 'string' ? error.message : undefined
  }

  private applySession(detail: SessionDetail): void {
    if (!this.current) return
    this.current.service = serviceState(detail.service)
    const lastAssistant = [...detail.messages].reverse().find(message => message.role === 'assistant')
    if (lastAssistant && (!this.current.runId || lastAssistant.run_id === this.current.runId)) {
      this.current.blocks = lastAssistant.blocks as Block[]
    }
  }

  private applyEvent(event: StreamEvent): void {
    if (!this.current) return
    const payload = event.payload
    switch (event.type) {
      case 'run.queued': this.current.status = 'queued'; break
      case 'run.started': this.current.status = 'running'; break
      case 'run.waiting_input':
      case 'input.required':
        this.current.status = 'waiting_input'
        this.current.interaction = interaction(payload.interaction ?? payload)
        this.applyResult(payload)
        break
      case 'run.completed':
        this.current.status = 'completed'
        this.current.interaction = null
        this.applyResult(payload.result)
        break
      case 'run.failed':
        this.current.status = 'failed'
        this.current.error = typeof record(payload.error)?.message === 'string' ? record(payload.error)!.message as string : '客服办理执行失败。'
        break
      case 'run.cancelled': this.current.status = 'cancelled'; break
      case 'run.interrupted': this.current.status = 'interrupted'; break
      case 'run.cancellation_requested': this.current.status = 'cancelling'; break
    }
  }
}
