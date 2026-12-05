import type { Block, Mode, RunStatus, Step } from '../types'
import { PlatformApi, type RunReference, type StreamEvent } from './api'

export interface AnalyticsRunResult {
  runId: string
  status: RunStatus
  blocks: Block[]
  steps: Step[]
  error?: string
  interaction?: { interaction_id: string; interaction_version: number; question: string }
}

const STEP_LABELS: Record<string, string> = {
  'run.queued': '排队等待执行',
  'run.started': '开始执行',
  'run.completed': '完成',
}

const KNOWN_STATUSES: RunStatus[] = [
  'queued', 'running', 'waiting_input', 'completed', 'failed', 'cancelling', 'cancelled', 'interrupted',
]

function asStatus(value: string): RunStatus {
  return (KNOWN_STATUSES as string[]).includes(value) ? (value as RunStatus) : 'running'
}

export function resolveBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim()
  return configured ? configured.replace(/\/$/, '') : ''
}

export class AnalyticsClient {
  private readonly api: PlatformApi
  private sessionId: string | null = null

  constructor(baseUrl: string = resolveBaseUrl()) {
    this.api = new PlatformApi(baseUrl)
  }

  private async ensureSession(): Promise<string> {
    if (!this.sessionId) {
      const created = await this.api.createSession()
      this.sessionId = created.session_id
    }
    return this.sessionId
  }

  async run(
    query: string,
    onEvent: (event: StreamEvent) => void,
    signal: AbortSignal,
    mode: Mode = 'analytics',
  ): Promise<AnalyticsRunResult> {
    const sessionId = await this.ensureSession()
    const reference = await this.api.createRun(sessionId, {
      query,
      mode,
      artifact_ids: [],
      idempotency_key: crypto.randomUUID(),
    })
    return this.follow(reference, onEvent, signal)
  }

  async resume(interactionId: string, version: number, text: string, onEvent: (event: StreamEvent) => void, signal: AbortSignal) {
    if (!this.sessionId) throw new Error('当前知识会话尚未建立。')
    const reference = await this.api.submitInput(this.sessionId, interactionId, version, text, crypto.randomUUID(), signal)
    return this.follow(reference, onEvent, signal)
  }

  async abandon(interactionId: string, version: number) {
    if (!this.sessionId) throw new Error('当前知识会话尚未建立。')
    await this.api.abandonCaseInput(this.sessionId, interactionId, version)
  }

  private async follow(reference: RunReference, onEvent: (event: StreamEvent) => void, signal: AbortSignal): Promise<AnalyticsRunResult> {

    const steps: Step[] = []
    let blocks: Block[] = []
    let error: string | undefined
    let finalStatus: RunStatus = asStatus(reference.status)

    const applyEvent = (event: StreamEvent) => {
      onEvent(event)
      const payload = event.payload ?? {}
      if (event.type === 'run.queued' || event.type === 'run.started') {
        finalStatus = event.type === 'run.queued' ? 'queued' : 'running'
      }
      if (event.type === 'progress') {
        const title = String(payload.step ?? '执行中')
        const state = String(payload.status ?? 'running')
        const existing = steps.find(step => step.title === title)
        const mapped: Step['status'] = state === 'success' ? 'completed' : state === 'error' ? 'failed' : 'running'
        if (existing) existing.status = mapped
        else steps.push({ title, status: mapped })
      }
      if (event.type === 'run.completed') {
        finalStatus = 'completed'
        const result = payload.result as { blocks?: Block[] } | undefined
        if (result?.blocks) blocks = result.blocks
      }
      if (event.type === 'run.failed') {
        finalStatus = 'failed'
        const failure = payload.error as { message?: string } | undefined
        error = failure?.message ?? '问数执行失败。'
      }
      if (event.type === 'run.cancelled') finalStatus = 'cancelled'
      if (event.type === 'run.cancellation_requested') finalStatus = 'cancelling'
      if (event.type === 'input.required' || event.type === 'run.waiting_input') finalStatus = 'waiting_input'
    }

    await this.api.readEvents(reference.run_id, 0, applyEvent, signal)

    let interaction: AnalyticsRunResult['interaction']
    if (['queued', 'running', 'waiting_input'].includes(finalStatus)) {
      // SSE 可能错过终止事件（断线/重连），必须用快照回填状态，
      // 否则前端会一直显示“执行中”并锁住后续操作。
      const snapshot = await this.api.getRun(reference.run_id)
      const typed = snapshot as { status?: RunStatus; result?: { blocks?: Block[]; interaction?: AnalyticsRunResult['interaction'] }; error?: { message?: string } }
      if (typed.status) finalStatus = asStatus(typed.status)
      if (!blocks.length && typed.result?.blocks) blocks = typed.result.blocks
      interaction = typed.result?.interaction
      if (typed.status === 'failed' && !error) {
        error = typed.error?.message ?? '问数执行失败。'
      }
    }

    if (finalStatus === 'failed') {
      for (const step of steps) if (step.status === 'running') step.status = 'failed'
    }
    if (!steps.length && finalStatus === 'completed') steps.push({ title: STEP_LABELS['run.started'] ?? '执行查询', status: 'completed' })

    return { runId: reference.run_id, status: finalStatus, blocks, steps, error, interaction }
  }

  async cancel(runId: string): Promise<void> {
    await this.api.cancelRun(runId)
  }
}

export const analyticsClient = new AnalyticsClient()
