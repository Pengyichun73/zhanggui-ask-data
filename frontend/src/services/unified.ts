import type { Block, RunStatus } from '../types'
import { PlatformApi, PlatformApiError, type RunReference, type StreamEvent } from './api'
import { resolveBaseUrl } from './analytics'

export interface ServiceCase {
  case_id: string
  session_id: string
  version: number
  status: 'open' | 'waiting_input' | 'answered' | 'needs_review' | 'resolved' | 'closed'
  answer_run_id: string | null
  demo: boolean
}
export interface UnifiedResult {
  blocks: Block[]
  service_case: ServiceCase
  interaction?: { interaction_id: string; interaction_version: number; question: string }
}

export class UnifiedClient {
  readonly api = new PlatformApi(resolveBaseUrl())
  private sessions = new Map<string, { sessionId: string; caseId?: string; createKey: string }>()

  lastCaseId(): string | null {
    try { return localStorage.getItem('zhanggui-last-service-case') } catch { return null }
  }

  async restore(caseId: string) {
    const current = await this.api.getCase(caseId) as ServiceCase
    const session = await this.api.getSession(current.session_id)
    const snapshot = session.latest_run ? await this.api.getRun(session.latest_run.run_id) : null
    const localId = 'case-' + current.case_id
    this.sessions.set(localId, { sessionId: current.session_id, caseId: current.case_id, createKey: crypto.randomUUID() })
    return { current, session, snapshot, localId }
  }

  async run(localId: string, query: string, onEvent: (event: StreamEvent) => void): Promise<UnifiedResult & { runId: string; status: RunStatus }> {
    let binding = this.sessions.get(localId)
    if (!binding) {
      const session = await this.api.createSession('auto')
      binding = { sessionId: session.session_id, createKey: crypto.randomUUID() }
      this.sessions.set(localId, binding)
    }
    if (!binding.caseId) {
      const created = await this.api.createCase(binding.sessionId, binding.createKey) as ServiceCase
      binding.caseId = created.case_id
      try { localStorage.setItem('zhanggui-last-service-case', created.case_id) } catch {}
    }
    const current = await this.api.getCase(binding.caseId) as ServiceCase
    const reference = await this.api.createRun(binding.sessionId, {
      query, mode: 'auto', artifact_ids: [], idempotency_key: crypto.randomUUID(),
      case_id: current.case_id, expected_case_version: current.version,
    })
    return this.follow(reference, current.case_id, onEvent)
  }

  async input(current: ServiceCase, interactionId: string, version: number, text: string, onEvent: (event: StreamEvent) => void) {
    const reference = await this.api.submitCaseInput(current.session_id, {
      interaction_id: interactionId, interaction_version: version, text, idempotency_key: crypto.randomUUID(),
      case_id: current.case_id, expected_case_version: current.version,
    })
    return this.follow(reference, current.case_id, onEvent)
  }

  async command(current: ServiceCase, operation: 'confirm-resolution' | 'close'): Promise<ServiceCase> {
    return await this.api.caseCommand(current.case_id, operation, {
      expected_case_version: current.version, idempotency_key: crypto.randomUUID(),
      ...(operation === 'confirm-resolution' ? { answer_run_id: current.answer_run_id }
        : { reason: current.status === 'resolved' ? 'archived_resolved' : 'user_ended' }),
    }) as ServiceCase
  }

  resume(reference: RunReference, caseId: string, onEvent: (event: StreamEvent) => void) {
    return this.follow(reference, caseId, onEvent)
  }

  private async follow(reference: RunReference, caseId: string, onEvent: (event: StreamEvent) => void) {
    let sequence = 0
    for (let reconnect = 0; reconnect < 3; reconnect++) {
      try { sequence = await this.api.readEvents(reference.run_id, sequence, event => { sequence = event.sequence; onEvent(event) }) } catch (error) {
        if (error instanceof PlatformApiError && error.status < 500) throw error
      }
      const snapshot = await this.api.getRun(reference.run_id)
      if (['completed', 'waiting_input', 'failed', 'cancelled', 'interrupted'].includes(snapshot.status)) {
        const current = await this.api.getCase(caseId) as ServiceCase
        const result = (snapshot.result ?? {}) as Partial<UnifiedResult>
        const failure = snapshot.error as { message?: string } | null
        return { blocks: result.blocks ?? [{ type: 'text' as const, text: failure?.message ?? '本次执行已结束。' }],
          interaction: result.interaction, service_case: current, runId: reference.run_id, status: snapshot.status as RunStatus }
      }
    }
    throw new Error(`执行仍在进行，未重复提交。请通过任务 ${reference.run_id} 核对状态。`)
  }
}

export const unifiedClient = new UnifiedClient()
