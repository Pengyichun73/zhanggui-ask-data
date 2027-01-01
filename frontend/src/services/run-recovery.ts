import type { Mode, Run } from '../types'
import { accessSignal, onAccessInvalidated } from './access-context'
import { PlatformApiError, type PlatformApi, type RunReference, type RunSnapshot, type StreamEvent } from './api'
import { createEventRun, hasRunBaseline, isSettledRun, parseRunStatus, reduceRunEvent, reduceRunSnapshot, RunEventError } from './run-events'
import { reconnectDelay } from './reconnect'

const pending = new Map<string, string>()
onAccessInvalidated(() => pending.clear())

// 只保留尚无确定回执的原请求。相同内容在收到回执后允许再次主动提问。
export async function submitIntent(identity: unknown[], submit: (key: string) => Promise<RunReference>) {
  const signature = JSON.stringify(identity)
  const key = pending.get(signature) ?? crypto.randomUUID()
  pending.set(signature, key)
  try {
    const result = await submit(key)
    if (pending.get(signature) === key) pending.delete(signature)
    return result
  } catch (error) {
    if (error instanceof PlatformApiError && error.status >= 400 && error.status < 500
      && error.status !== 408 && pending.get(signature) === key) pending.delete(signature)
    throw error
  }
}

export async function readRunState(api: PlatformApi, id: string, signal: AbortSignal, parent?: string) {
  const snapshot = await api.getRun(id, signal)
  signal.throwIfAborted()
  // 服务端的指定任务查询同时校验本人和未删除的父会话。
  if (snapshot.run_id !== id || !snapshot.session_id || (parent && snapshot.session_id !== parent)
    || !Number.isSafeInteger(snapshot.attempt) || Number(snapshot.attempt) < 0
    || !Number.isSafeInteger(snapshot.last_event_sequence) || Number(snapshot.last_event_sequence) < 0)
    throw new RunEventError('无法核对任务归属或进度。', 'RUN_ID_MISMATCH')
  parseRunStatus(snapshot.status)
  return snapshot
}

interface Observation {
  signal?: AbortSignal
  parent?: string
  onEvent?: (event: StreamEvent) => void
  apply?: (run: Run, snapshot?: RunSnapshot) => void
}

// 只读取。事件先应用成功才推进本地游标，连接提前结束后先核对快照。
export async function observeRun(api: PlatformApi, reference: RunReference, mode: Mode, options: Observation) {
  const signal = accessSignal(options.signal)
  const id = reference.run_id
  let parent = options.parent
  let run = createEventRun(reference, mode)
  let failures = 0
  let snapshot: RunSnapshot | undefined = 'session_id' in reference ? reference as RunSnapshot : undefined
  if (!snapshot && isSettledRun(reference.status)) snapshot = await readRunState(api, id, signal, parent)
  let reset = false
  let expired = false
  for (;;) {
    signal.throwIfAborted()
    if (snapshot) {
      if (snapshot.run_id !== id || !snapshot.session_id || (parent && snapshot.session_id !== parent) || snapshot.mode !== mode)
        throw new RunEventError('无法核对原任务与会话。', 'RUN_ID_MISMATCH')
      parent ??= snapshot.session_id
      const settled = isSettledRun(snapshot.status)
      const changed = Number(snapshot.attempt) !== run.deliveryAttempt
      const replay = !hasRunBaseline(snapshot) && ['completed', 'waiting_input'].includes(snapshot.status)
        && (reset || changed || (run.lastEventSequence ?? 0) < Number(snapshot.last_event_sequence))
      if (reset || changed || (replay && isSettledRun(run.status))) {
        run = createEventRun({ run_id: id, status: replay ? 'queued' : snapshot.status, attempt: snapshot.attempt }, mode)
      }
      reset = false
      if (!replay) run = reduceRunSnapshot(run, snapshot)
      if (settled && !replay && !run.blocks.length && ['completed', 'waiting_input'].includes(snapshot.status))
        run = { ...run, note: '没有可恢复的结果内容，请查看关联会话。' }
      options.apply?.(run, snapshot)
      if (settled && !replay) return { run, snapshot }
      if (expired) throw new RunEventError('历史事件已缺失，当前进度无法恢复。', 'EVENT_CURSOR_EXPIRED')
      if (failures >= 3) throw new RunEventError('进度连接已中断，请重新读取任务。', 'RUN_STILL_ACTIVE')
      if (failures) await reconnectDelay(failures - 1, signal)
    }
    let callbackFailed = false
    let renewable = false
    try {
      const stream = await api.readEvents(id, run.lastEventSequence ?? 0, event => {
        signal.throwIfAborted()
        let incoming: Run
        try { incoming = reduceRunEvent(run, event) }
        catch { throw new RunEventError('事件内容不连续，请重新读取快照。', 'EVENT_SEQUENCE_GAP') }
        try {
          options.onEvent?.(event)
          options.apply?.(incoming)
        } catch (error) { callbackFailed = true; throw error }
        run = incoming
      }, signal)
      renewable = stream.renewable
    } catch (error) {
      signal.throwIfAborted()
      if (callbackFailed) throw error
      if (error instanceof PlatformApiError) {
        expired = error.code === 'EVENT_CURSOR_EXPIRED'
        reset = expired || error.code === 'INVALID_CURSOR'
        if (!reset && error.status < 500) throw error
      } else if (error instanceof RunEventError) reset = true
    }
    snapshot = await readRunState(api, id, signal, parent)
    failures = renewable ? 0 : failures + 1
  }
}
