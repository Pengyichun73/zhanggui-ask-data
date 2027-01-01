import type { Mode, Run, RunExecutionChannel, RunStatus, Step } from '../types'
import { readResultBlocks } from './result-contract'
import type { RunReference, RunSnapshot, StreamEvent } from './api'
import { applyContentEvent } from './content-events'
import { markRendered } from './performance'
import { readDecisionSummary, readEvidenceAssessment, readEvidenceAssessments } from './decision-summary'

export class RunEventError extends Error {
  constructor(message: string, public readonly code: string) {
    super(message)
    this.name = 'RunEventError'
  }
}

export function eventRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

export function isSettledRun(status: string): boolean {
  return ['completed', 'failed', 'cancelled', 'interrupted', 'waiting_input'].includes(status)
}

export function isFinalRun(status: string): boolean {
  return ['completed', 'failed', 'cancelled', 'interrupted'].includes(status)
}

function readExecutionChannel(value: unknown): RunExecutionChannel | undefined {
  return value === 'shared' || value === 'analytics' || value === 'general' ? value : undefined
}

function readDurationMs(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined
}

export function runActivityLabel(run: Pick<Run, 'status' | 'executionChannel' | 'steps' | 'displayFrozen' | 'readDenied'>): string {
  const channelNames: Record<RunExecutionChannel, string> = {
    shared: '共享', analytics: '问数', general: '通用',
  }
  if (run.readDenied) return '当前身份无法读取任务状态'
  if (run.displayFrozen && !isFinalRun(run.status)) return '已停止本地显示，等待服务端确认'
  if (run.status === 'queued') {
    return run.executionChannel
      ? `已提交，等待${channelNames[run.executionChannel]}执行通道`
      : '等待任务执行状态'
  }
  if (run.status === 'running') {
    const activeStep = run.steps.find(step => step.status === 'running')
    return activeStep ? activeStep.title.startsWith('正在') ? activeStep.title : `正在${activeStep.title}`
      : run.executionChannel ? `已进入${channelNames[run.executionChannel]}执行通道` : '已进入执行通道'
  }
  if (run.status === 'cancelling') return '正在确认停止请求'
  return ''
}

export function queueWaitLabel(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return ''
  return value < 1000 ? `排队 ${value} 毫秒` : `排队 ${(value / 1000).toFixed(1)} 秒`
}

export function freezeRun(current: Run): Run {
  return { ...current, displayFrozen: true, cancelControl: 'requesting' }
}

export function mergeRunView(current: Run, incoming: Run): Run {
  if (current.readDenied) return { ...current, blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, lastEventSequence: Math.max(current.lastEventSequence ?? 0, incoming.lastEventSequence ?? 0) }
  if (incoming.readDenied) return { ...incoming, blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined }
  if (isFinalRun(current.status) && incoming.status !== current.status) return current
  if (isFinalRun(incoming.status)) return { ...incoming, displayFrozen: false, cancelControl: 'idle',
    blocks: incoming.status === 'completed' ? incoming.blocks : [],
    decisionSummary: incoming.status === 'completed' ? incoming.decisionSummary : undefined,
    evidenceAssessment: incoming.status === 'completed' ? incoming.evidenceAssessment : undefined,
    evidenceAssessments: incoming.status === 'completed' ? incoming.evidenceAssessments : undefined,
    ...(current.displayFrozen && incoming.status === 'completed' ? { note: '任务在取消生效前已完成。' } : {}) }
  if (current.displayFrozen || incoming.status === 'cancelling') return { ...incoming,
    status: incoming.status === 'waiting_input' && current.status !== 'waiting_input' ? current.status : incoming.status,
    blocks: (incoming.contentResetSequence ?? 0) > (current.contentResetSequence ?? 0) ? incoming.blocks : current.blocks,
    displayFrozen: true, cancelControl: current.cancelControl ?? 'accepted' }
  return incoming
}

export function parseRunStatus(value: string): RunStatus {
  if (!['queued', 'running', 'waiting_input', 'completed', 'failed', 'cancelling', 'cancelled', 'interrupted'].includes(value)) {
    throw new RunEventError('服务端返回了未知任务状态。', 'INVALID_RUN_STATUS')
  }
  return value as RunStatus
}

export function hasRunBaseline(snapshot: RunSnapshot) {
  const result = eventRecord(snapshot.result)
  // 旧快照可能仍有选项，交接关系只能从原任务的消费事件核对。
  if (snapshot.status === 'completed' && result?.interaction) return false
  const blocks = result?.blocks
  return ['completed', 'waiting_input'].includes(snapshot.status)
    && Array.isArray(blocks) && blocks.length > 0
    && Number.isSafeInteger(snapshot.last_event_sequence) && Number(snapshot.last_event_sequence) >= 0
}

export function createEventRun(reference: RunReference, mode: Mode): Run {
  const baseline = hasRunBaseline(reference)
  const result = baseline ? eventRecord((reference as RunSnapshot).result) : null
  const delivery = eventRecord(result?.delivery)
  const scheduling = eventRecord(reference.scheduling)
  return { id: reference.run_id, backendRunId: reference.run_id, title: '', mode,
    status: parseRunStatus(reference.status), createdAt: '', steps: [], blocks: readResultBlocks(result), source: 'backend',
    executionChannel: readExecutionChannel(scheduling?.channel),
    queueWaitMs: typeof scheduling?.queue_wait_ms === 'number' && Number.isFinite(scheduling.queue_wait_ms)
      && scheduling.queue_wait_ms >= 0 ? scheduling.queue_wait_ms : null,
    decisionSummary: ['completed', 'waiting_input'].includes(reference.status) ? readDecisionSummary(result?.decision_summary) : undefined,
    evidenceAssessment: ['completed', 'waiting_input'].includes(reference.status) ? readEvidenceAssessment(result?.evidence_assessment, result) : undefined,
    evidenceAssessments: ['completed', 'waiting_input'].includes(reference.status) ? readEvidenceAssessments(result?.evidence_assessments) : undefined,
    lastEventSequence: baseline ? reference.last_event_sequence : 0, deliveryAttempt: reference.attempt ?? 0,
    deliveryVersions: eventRecord(delivery?.versions) as Record<string, number> | undefined }
}

export function reduceRunSnapshot(current: Run, snapshot: RunSnapshot): Run {
  if (snapshot.run_id !== (current.backendRunId ?? current.id)) {
    throw new RunEventError('任务快照与当前订阅不匹配。', 'RUN_ID_MISMATCH')
  }
  if ((snapshot.attempt ?? 0) < (current.deliveryAttempt ?? 0)
    || (snapshot.last_event_sequence !== undefined && snapshot.last_event_sequence < (current.lastEventSequence ?? 0))) return current
  if (snapshot.status === 'completed' && eventRecord(snapshot.result)?.interaction) {
    return mergeRunView(current, { ...current, status: 'completed', blocks: [], decisionSummary: undefined,
      evidenceAssessment: undefined, evidenceAssessments: undefined, lastEventSequence: snapshot.last_event_sequence,
      note: '补充已交接，原选项已失效。' })
  }
  const baseline = hasRunBaseline(snapshot)
  const changed = (snapshot.attempt ?? 0) > (current.deliveryAttempt ?? 0)
  if (changed) current = { ...current, blocks: [], steps: [], deliveryVersions: {},
    decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined,
    lastEventSequence: 0, contentResetSequence: snapshot.last_event_sequence }
  const result = baseline ? eventRecord(snapshot.result) : null
  const error = eventRecord(snapshot.error)
  const delivery = eventRecord(result?.delivery)
  const scheduling = eventRecord(snapshot.scheduling)
  // 只有同一代的事件已读到快照末尾，空结果才可以沿用重放正文。
  const replayed = !changed && !baseline && (current.lastEventSequence ?? 0) > 0
    && current.lastEventSequence === snapshot.last_event_sequence
    && (snapshot.status === 'completed' || snapshot.status === 'waiting_input')
  const blocks = !replayed && Array.isArray(result?.blocks) ? readResultBlocks(result) : current.blocks
  return mergeRunView(current, { ...current, status: parseRunStatus(snapshot.status),
    ...(snapshot.status === 'cancelled' && error?.code === 'INPUT_ABANDONED' ? { note: '已放弃本次补充。' } : {}),
    createdAt: snapshot.created_at ?? current.createdAt,
    executionChannel: readExecutionChannel(scheduling?.channel) ?? current.executionChannel,
    queueWaitMs: typeof scheduling?.queue_wait_ms === 'number' && Number.isFinite(scheduling.queue_wait_ms)
      && scheduling.queue_wait_ms >= 0 ? scheduling.queue_wait_ms : scheduling?.queue_wait_ms === null ? null : current.queueWaitMs,
    decisionSummary: ['completed', 'waiting_input'].includes(snapshot.status) ? readDecisionSummary(result?.decision_summary) : undefined,
    evidenceAssessment: ['completed', 'waiting_input'].includes(snapshot.status) ? readEvidenceAssessment(result?.evidence_assessment, result) : undefined,
    evidenceAssessments: ['completed', 'waiting_input'].includes(snapshot.status) ? readEvidenceAssessments(result?.evidence_assessments) : undefined,
    lastEventSequence: baseline ? snapshot.last_event_sequence : current.lastEventSequence,
    deliveryAttempt: snapshot.attempt ?? current.deliveryAttempt,
    deliveryVersions: baseline ? (eventRecord(delivery?.versions) ?? {}) as Record<string, number> : current.deliveryVersions,
    blocks: ['failed', 'cancelled', 'interrupted'].includes(snapshot.status) ? []
      : replayed && snapshot.status === 'completed' ? blocks.filter(block => block.type !== 'options') : blocks,
    steps: snapshot.status === 'failed'
      ? current.steps.map(step => step.status === 'running' ? { ...step, status: 'failed' } : step) : current.steps,
    error: typeof error?.message === 'string' ? error.message
      : snapshot.status === 'failed' ? current.error ?? '任务执行失败。' : undefined })
}

export function reduceRunEvent(current: Run, event: StreamEvent): Run {
  if (event.run_id !== (current.backendRunId ?? current.id) || event.sequence <= (current.lastEventSequence ?? 0)) return current
  const next: Run = { ...current, lastEventSequence: event.sequence }
  if (['completed', 'failed', 'cancelled', 'interrupted'].includes(current.status)) return next
  const payload = event.payload
  if ((typeof payload.attempt === 'number' && payload.attempt < (current.deliveryAttempt ?? 0))) return next
  if (event.type === 'run.cancellation_requested') return { ...next, status: 'cancelling', displayFrozen: true, cancelControl: 'accepted' }
  if (['content.delta', 'content.completed', 'block.upsert', 'block.invalidated', 'blocks.reset'].includes(event.type)) {
    if ((current.displayFrozen || current.readDenied || current.status === 'cancelling') && !['blocks.reset', 'block.invalidated'].includes(event.type)) return next
    if (event.type === 'blocks.reset' || event.type === 'block.invalidated') {
      next.decisionSummary = undefined
      next.evidenceAssessment = undefined
      next.evidenceAssessments = undefined
    }
    const value = applyContentEvent(next, event)
    if (event.type === 'blocks.reset') return { ...value, steps: [], executionChannel: undefined, queueWaitMs: null, contentResetSequence: event.sequence }
    return event.type === 'block.invalidated' ? { ...value, contentResetSequence: event.sequence } : value
  }
  if (event.type === 'input.consumed' || event.type === 'input.abandoned') {
    const consumed = event.type === 'input.consumed'
    return mergeRunView(current, { ...next, status: consumed ? 'completed' : 'cancelled',
      blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined,
      note: consumed ? '补充已交接，原选项已失效。' : '已放弃本次补充。' })
  }
  if (event.type === 'run.completed') {
    next.status = 'completed'
    const result = eventRecord(payload.result)
    next.decisionSummary = readDecisionSummary(result?.decision_summary)
    next.evidenceAssessment = readEvidenceAssessment(result?.evidence_assessment, result)
    next.evidenceAssessments = readEvidenceAssessments(result?.evidence_assessments)
    if (result?.interaction) {
      return mergeRunView(current, { ...next, blocks: [], decisionSummary: undefined,
        evidenceAssessment: undefined, evidenceAssessments: undefined, note: '补充已交接，原选项已失效。' })
    }
    next.blocks = Array.isArray(result?.blocks) && result.blocks.length
      ? readResultBlocks(result) : next.blocks.filter(block => block.type !== 'options')
  } else if (event.type === 'run.failed') {
    next.status = 'failed'
    next.blocks = []
    const message = eventRecord(payload.error)?.message
    next.error = typeof message === 'string' ? message : '任务执行失败。'
    next.steps = current.steps.map(step => step.status === 'running' ? { ...step, status: 'failed' } : step)
  } else if (event.type === 'run.cancelled') { next.status = 'cancelled'; next.blocks = [] }
  else if (event.type === 'run.interrupted') { next.status = 'interrupted'; next.blocks = [] }
  else if (current.status !== 'waiting_input') {
    if (event.type === 'run.waiting_input' || event.type === 'input.required') {
      next.status = 'waiting_input'
      next.decisionSummary = readDecisionSummary(payload.decision_summary)
      next.evidenceAssessment = readEvidenceAssessment(payload.evidence_assessment, payload)
      next.evidenceAssessments = readEvidenceAssessments(payload.evidence_assessments)
    }
    else if (event.type === 'run.cancellation_requested') next.status = 'cancelling'
    else if (event.type === 'run.queued') {
      next.executionChannel = readExecutionChannel(payload.channel) ?? current.executionChannel
      next.queueWaitMs = null
      if (current.status === 'queued') next.status = 'queued'
    }
    else if (event.type === 'run.started' && current.status !== 'cancelling') {
      next.status = 'running'
      next.executionChannel = readExecutionChannel(payload.channel) ?? current.executionChannel
      next.queueWaitMs = typeof payload.queue_wait_ms === 'number' && Number.isFinite(payload.queue_wait_ms)
        && payload.queue_wait_ms >= 0 ? payload.queue_wait_ms : null
      next.deliveryAttempt = typeof payload.attempt === 'number' ? payload.attempt : current.deliveryAttempt
    }
    else if (event.type === 'progress') {
      const title = typeof payload.step === 'string' ? payload.step : '执行中'
      const status: Step['status'] = payload.status === 'success' ? 'completed' : payload.status === 'error' ? 'failed' : 'running'
      const index = current.steps.findIndex(step => event.step_id ? step.id === event.step_id : step.title === title)
      const previousStep = index < 0 ? undefined : current.steps[index]
      const durationMs = readDurationMs(payload.duration_ms) ?? (status === 'running' ? undefined : previousStep?.durationMs)
      const step: Step = { title, status, ...(event.step_id ? { id: event.step_id } : {}), ...(durationMs !== undefined ? { durationMs } : {}) }
      next.steps = index < 0 ? [...current.steps, step] : current.steps.map((value, position) => position === index ? step : value)
    }
  }
  return mergeRunView(current, next)
}

export function createProgressRenderer<Value>(publish: (value: Value) => void, signal?: AbortSignal) {
  let pending: { value: Value } | undefined
  let frame: number | undefined
  let disposed = false

  function clearFrame() {
    if (frame !== undefined) cancelAnimationFrame(frame)
    frame = undefined
  }

  function flush() {
    clearFrame()
    const next = pending
    pending = undefined
    if (!disposed && !signal?.aborted && next) {
      const started = performance.now()
      publish(next.value)
      const value = next.value as Partial<Run>
      if (value.backendRunId && value.blocks) requestAnimationFrame(() => {
        if (!signal?.aborted && !document.hidden) markRendered(value.backendRunId!, started,
          value.blocks!.some(block => block.type === 'table' || block.type === 'sql'),
          !!value.status && isSettledRun(value.status))
      })
    }
  }

  function dispose() {
    clearFrame()
    pending = undefined
    disposed = true
    signal?.removeEventListener('abort', dispose)
    document.removeEventListener('visibilitychange', visibilityChanged)
  }

  function visibilityChanged() {
    if (document.hidden) flush()
  }

  function push(value: Value, immediate = false) {
    if (disposed || signal?.aborted) return
    pending = { value }
    if (immediate || document.hidden) flush()
    else if (frame === undefined) frame = requestAnimationFrame(flush)
  }

  if (signal?.aborted) disposed = true
  else {
    signal?.addEventListener('abort', dispose, { once: true })
    document.addEventListener('visibilitychange', visibilityChanged)
  }
  return { push, flush, dispose }
}

export class RunEventDecoder {
  private readonly decoder = new TextDecoder('utf-8', { fatal: true })
  private buffer = ''
  private data: string[] = []
  private packetSize = 0
  private eventId = ''
  private eventType = ''
  private sequence: number
  private readonly maximumCharacters = 2 * 1024 * 1024

  constructor(private readonly runId: string, lastSequence: number, private readonly receive: (event: StreamEvent) => void) {
    if (!Number.isSafeInteger(lastSequence) || lastSequence < 0) throw new RunEventError('事件游标无效。', 'INVALID_EVENT_CURSOR')
    this.sequence = lastSequence
  }

  get lastSequence(): number { return this.sequence }

  push(bytes?: Uint8Array, final = false): void {
    let text: string
    try { text = this.decoder.decode(bytes, { stream: !final }) }
    catch { throw new RunEventError('事件流包含无效 UTF-8。', 'INVALID_EVENT_STREAM') }
    this.buffer += text
    let start = 0
    for (let position = 0; position < this.buffer.length; position++) {
      const character = this.buffer[position]
      if (character !== '\r' && character !== '\n') continue
      if (character === '\r' && position === this.buffer.length - 1 && !final) break
      this.line(this.buffer.slice(start, position))
      if (character === '\r' && this.buffer[position + 1] === '\n') position++
      start = position + 1
    }
    this.buffer = this.buffer.slice(start)
    if (this.buffer.length + this.packetSize > this.maximumCharacters) this.tooLarge()
    if (final) {
      if (this.buffer) this.line(this.buffer)
      this.buffer = ''
      this.dispatch()
    }
  }

  private tooLarge(): never {
    throw new RunEventError('单个事件超过客户端读取预算，请通过任务快照核对。', 'EVENT_TOO_LARGE')
  }

  private line(line: string): void {
    if (line === '') { this.dispatch(); return }
    this.packetSize += line.length + 1
    if (this.packetSize > this.maximumCharacters) this.tooLarge()
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    let value = colon < 0 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'data') this.data.push(value)
    else if (field === 'id') this.eventId = value
    else if (field === 'event') this.eventType = value
  }

  private dispatch(): void {
    const data = this.data.join('\n'), id = this.eventId, type = this.eventType
    this.data = []; this.packetSize = 0; this.eventId = ''; this.eventType = ''
    if (!data) return
    let event: Record<string, unknown> | null
    try { event = eventRecord(JSON.parse(data)) }
    catch { throw new RunEventError('事件数据不是有效 JSON。', 'INVALID_EVENT_STREAM') }
    if (!event || typeof event.run_id !== 'string' || !Number.isSafeInteger(event.sequence)
      || (event.sequence as number) <= 0 || typeof event.type !== 'string' || !event.type
      || !eventRecord(event.payload) || (event.step_id != null && typeof event.step_id !== 'string')
      || (id !== '' && id !== String(event.sequence)) || (type !== '' && type !== event.type)) {
      throw new RunEventError('事件数据与 SSE 协议不一致。', 'INVALID_EVENT_STREAM')
    }
    if (event.run_id !== this.runId) throw new RunEventError('事件不属于当前任务。', 'RUN_ID_MISMATCH')
    const sequence = event.sequence as number
    if (sequence <= this.sequence) return
    if (sequence !== this.sequence + 1) throw new RunEventError('事件序号存在缺口，需恢复任务状态。', 'EVENT_SEQUENCE_GAP')
    this.receive(event as unknown as StreamEvent)
    this.sequence = sequence
  }
}
