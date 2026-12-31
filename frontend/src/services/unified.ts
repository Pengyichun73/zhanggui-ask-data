import { scopedStorageKey } from './storage-scope'
import type { Block, RunStatus } from '../types'
import { reconnectDelay } from './reconnect'
import { readResultBlocks } from './result-contract'
import { PlatformApi, PlatformApiError, type RunReference, type StreamEvent } from './api'
import { resolveBaseUrl } from './analytics'
import { createEventRun, eventRecord, isSettledRun, reduceRunEvent, reduceRunSnapshot } from './run-events'
import { listSessionReferences, type ReferenceOptions } from './session-references'
import { readServiceContext, type ServiceContext } from './service-context'

export interface ServiceCase {
  catalog_sku_hint?: string
  case_id: string
  session_id: string
  version: number
  status: 'open' | 'waiting_input' | 'answered' | 'needs_review' | 'resolved' | 'closed'
  answer_run_id: string | null
  demo: boolean
  close_reason?: string | null
  pending_input?: { id: string; version: number; question: string; source: string; target_run_id: string } | null
}

export function readServiceCase(value: unknown, caseId?: string, sessionId?: string): ServiceCase {
  const current = eventRecord(value)
  const states = ['open', 'waiting_input', 'answered', 'needs_review', 'resolved', 'closed']
  if (!current || typeof current.case_id !== 'string' || !current.case_id || typeof current.session_id !== 'string' || !current.session_id
    || (current.catalog_sku_hint !== undefined && (typeof current.catalog_sku_hint !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(current.catalog_sku_hint)))
    || !Number.isSafeInteger(current.version) || Number(current.version) < 1 || !states.includes(String(current.status))
    || typeof current.demo !== 'boolean' || !(current.answer_run_id === null || typeof current.answer_run_id === 'string')
    || (caseId !== undefined && current.case_id !== caseId) || (sessionId !== undefined && current.session_id !== sessionId)
    || !(current.close_reason === undefined || current.close_reason === null || typeof current.close_reason === 'string')) {
    throw new Error('服务问题响应无效或不属于当前会话，请重新读取状态。')
  }
  const pending = eventRecord(current.pending_input)
  if (current.pending_input != null && (!pending || typeof pending.id !== 'string' || !pending.id
    || !Number.isSafeInteger(pending.version) || Number(pending.version) < 1 || typeof pending.question !== 'string'
    || typeof pending.source !== 'string' || typeof pending.target_run_id !== 'string')) {
    throw new Error('当前澄清状态无法核对，请重新读取状态。')
  }
  return current as unknown as ServiceCase
}

export function readCaseInteraction(result: unknown, current: ServiceCase, runId: string): UnifiedResult['interaction'] {
  if (current.status !== 'waiting_input') return
  const value = eventRecord(result)
  const interaction = eventRecord(value?.interaction)
  const savedCase = eventRecord(value?.service_case)
  const pending = current.pending_input
  if (!interaction || !savedCase || !pending || pending.source !== 'auto' || pending.target_run_id !== runId
    || savedCase.case_id !== current.case_id || savedCase.session_id !== current.session_id || savedCase.version !== current.version
    || savedCase.status !== 'waiting_input' || interaction.interaction_id !== pending.id
    || interaction.interaction_version !== pending.version || interaction.question !== pending.question) return
  return { interaction_id: pending.id, interaction_version: pending.version, question: pending.question }
}

export function serviceCaseLabel(current: ServiceCase): string {
  if (current.status !== 'closed') return { open: '处理中', waiting_input: '待补充', answered: '已答复，待确认',
    needs_review: '待核查', resolved: '已确认解决' }[current.status]
  return current.close_reason === 'archived_resolved' ? '已归档（此前已确认解决）'
    : current.close_reason === 'user_ended' ? '已结束跟进（未确认解决）' : '已关闭，关闭原因未提供'
}
export interface UnifiedResult {
  decisionSummary?: import('./decision-summary').DecisionSummary
  evidenceAssessment?: import('./decision-summary').EvidenceAssessment
  evidenceAssessments?: Record<string, import('./decision-summary').EvidenceAssessment>
  blocks: Block[]
  service_case: ServiceCase
  service_context?: ServiceContext
  interaction?: { interaction_id: string; interaction_version: number; question: string }
}

export class UnifiedClient {
  readonly api = new PlatformApi(resolveBaseUrl())
  private sessions = new Map<string, { sessionId: string; caseId?: string; createKey: string }>()
  private commandKeys = new Map<string, { signature: string; key: string }>()

  lastCaseId(): string | null {
    const saved = listSessionReferences().filter(item => item.mode === 'auto' && item.caseId).at(-1)
    if (saved?.caseId) return saved.caseId
    try {
      const legacy = localStorage.getItem(scopedStorageKey('zhanggui-last-service-case'))
      if (legacy && /^[A-Za-z0-9_-]{1,100}$/.test(legacy)) return legacy
      if (legacy) localStorage.removeItem(scopedStorageKey('zhanggui-last-service-case'))
    } catch {}
    return null
  }

  async restore(caseId: string, options: ReferenceOptions = {}, savedLocalId?: string) {
    const current = readServiceCase(await this.api.getCase(caseId, options.signal), caseId)
    const session = await this.api.getSession(current.session_id, options.signal)
    options.signal?.throwIfAborted()
    if (session.session_id !== current.session_id || session.mode !== 'auto' || session.catalog_thread
      || session.case_id !== current.case_id) throw new Error('无法核对原客服会话。')
    const snapshot = session.latest_run ? await this.api.getRun(session.latest_run.run_id, options.signal) : null
    options.signal?.throwIfAborted()
    const localId = savedLocalId ?? 'case-' + current.case_id
    this.sessions.set(localId, { sessionId: current.session_id, caseId: current.case_id, createKey: crypto.randomUUID() })
    options.onReference?.(session.session_id, snapshot?.run_id, current.case_id)
    return { current, session, snapshot, localId }
  }

  bind(localId: string, sessionId: string, caseId?: string): void {
    const previous = this.sessions.get(localId)
    const createKey = previous?.sessionId === sessionId ? previous.createKey : crypto.randomUUID()
    this.sessions.set(localId, { sessionId, caseId, createKey })
  }

  unbind(localId: string): void { this.sessions.delete(localId) }

  async run(localId: string, query: string, onEvent: (event: StreamEvent) => void, options: ReferenceOptions = {}, catalogSkuHint?: string): Promise<UnifiedResult & { runId: string; status: RunStatus }> {
    options.signal?.throwIfAborted()
    let binding = this.sessions.get(localId)
    if (!binding) {
      const session = await this.api.createSession('auto')
      options.signal?.throwIfAborted()
      binding = { sessionId: session.session_id, createKey: crypto.randomUUID() }
      this.sessions.set(localId, binding)
      options.onReference?.(binding.sessionId)
    }
    options.signal?.throwIfAborted()
    let current: ServiceCase
    if (!binding.caseId) {
      current = readServiceCase(await this.api.createCase(binding.sessionId, binding.createKey, catalogSkuHint), undefined, binding.sessionId)
      binding.caseId = current.case_id
      options.onReference?.(binding.sessionId, undefined, current.case_id)
    } else {
      current = readServiceCase(await this.api.getCase(binding.caseId, options.signal), binding.caseId, binding.sessionId)
    }
    if (['resolved', 'closed'].includes(current.status)) throw new Error('当前服务问题已结束，请新建会话提出新问题。')
    options.signal?.throwIfAborted()
    const reference = await this.api.createRun(binding.sessionId, {
      query, mode: 'auto', artifact_ids: [], idempotency_key: crypto.randomUUID(),
      case_id: current.case_id, expected_case_version: current.version,
    })
    options.onReference?.(binding.sessionId, reference.run_id, current.case_id)
    options.signal?.throwIfAborted()
    return this.follow(reference, current.case_id, onEvent, options.signal)
  }

  async input(current: ServiceCase, interactionId: string, version: number, text: string, onEvent: (event: StreamEvent) => void, options: ReferenceOptions = {}) {
    options.signal?.throwIfAborted()
    if (current.status !== 'waiting_input' || current.pending_input?.source !== 'auto'
      || current.pending_input.id !== interactionId || current.pending_input.version !== version) {
      throw new Error('当前澄清问题已变化，请重新读取状态，不重放旧选择。')
    }
    const reference = await this.api.submitCaseInput(current.session_id, {
      interaction_id: interactionId, interaction_version: version, text, idempotency_key: crypto.randomUUID(),
      case_id: current.case_id, expected_case_version: current.version,
    })
    options.onReference?.(current.session_id, reference.run_id, current.case_id)
    options.signal?.throwIfAborted()
    return this.follow(reference, current.case_id, onEvent, options.signal)
  }

  async command(current: ServiceCase, operation: 'confirm-resolution' | 'close', signal?: AbortSignal): Promise<ServiceCase> {
    if ((operation === 'confirm-resolution' && (current.status !== 'answered' || !current.answer_run_id))
      || (operation === 'close' && current.status === 'closed')) throw new Error('当前状态不可执行该操作，请重新读取服务问题。')
    const payload = {
      expected_case_version: current.version,
      ...(operation === 'confirm-resolution' ? { answer_run_id: current.answer_run_id }
        : { reason: current.status === 'resolved' ? 'archived_resolved' : 'user_ended' }),
    }
    const signature = JSON.stringify([operation, payload])
    let attempt = this.commandKeys.get(current.case_id)
    if (!attempt || attempt.signature !== signature) {
      attempt = { signature, key: crypto.randomUUID() }
      this.commandKeys.set(current.case_id, attempt)
    }
    const receipt = readServiceCase(await this.api.caseCommand(current.case_id, operation,
      { ...payload, idempotency_key: attempt.key }, signal), current.case_id, current.session_id)
    if (receipt.version !== current.version + 1 || receipt.status !== (operation === 'close' ? 'closed' : 'resolved')
      || (operation === 'confirm-resolution' && receipt.answer_run_id !== current.answer_run_id)) {
      throw new Error('操作回执与当前问题版本不匹配，请重新读取状态。')
    }
    const latest = readServiceCase(await this.api.getCase(current.case_id, signal), current.case_id, current.session_id)
    if (latest.version < receipt.version) throw new Error('服务问题状态尚未同步，请重新读取状态。')
    return latest
  }

  resume(reference: RunReference, caseId: string, onEvent: (event: StreamEvent) => void, signal?: AbortSignal) {
    return this.follow(reference, caseId, onEvent, signal)
  }

  private async follow(reference: RunReference, caseId: string, onEvent: (event: StreamEvent) => void, signal?: AbortSignal) {
    let run = createEventRun(reference, 'auto')
    for (let reconnect = 0; reconnect < 3; reconnect++) {
      if (reconnect) await reconnectDelay(reconnect - 1, signal)
      let callbackFailed = false
      let renewable = false
      try { const stream = await this.api.readEvents(reference.run_id, run.lastEventSequence ?? 0, event => {
        run = reduceRunEvent(run, event)
        try { onEvent(event) } catch (error) { callbackFailed = true; throw error }
      }, signal); renewable = stream.renewable } catch (error) {
        if (callbackFailed || signal?.aborted || (error instanceof PlatformApiError && error.status < 500)) throw error
      }
      const [snapshot, current] = await Promise.all([
        this.api.getRun(reference.run_id, signal),
        isSettledRun(run.status) ? this.api.getCase(caseId, signal) : Promise.resolve(null),
      ])
      run = reduceRunSnapshot(run, snapshot)
      if (isSettledRun(run.status)) {
        const serviceCase = readServiceCase(current ?? await this.api.getCase(caseId, signal), caseId, snapshot.session_id)
        const result = (snapshot.result ?? {}) as Partial<UnifiedResult>
        const failure = snapshot.error as { message?: string } | null
        const interaction = run.status === 'waiting_input' ? readCaseInteraction(snapshot.result, serviceCase, reference.run_id) : undefined
        if (serviceCase.status === 'waiting_input' && !interaction) {
          throw new Error('澄清任务与当前服务问题不一致，请重新读取状态。')
        }
        return { blocks: Array.isArray(result.blocks) ? readResultBlocks(result) : (run.blocks.length ? run.blocks : [{ type: 'text' as const, text: failure?.message ?? '本次执行已结束。' }]),
          interaction, service_case: serviceCase, decisionSummary: run.decisionSummary,
          evidenceAssessment: run.evidenceAssessment, evidenceAssessments: run.evidenceAssessments,
          service_context: run.status === 'completed' ? readServiceContext(snapshot.result, serviceCase, reference.run_id) : undefined,
          runId: reference.run_id, status: run.status }
      }
      if (renewable) reconnect = -1
    }
    throw new Error(`执行仍在进行，未重复提交。请通过任务 ${reference.run_id} 核对状态。`)
  }
}

export const unifiedClient = new UnifiedClient()
