import { reactive, shallowRef } from 'vue'
import type { Block, Run } from '../../types'
import { PlatformApi, PlatformApiError, type CreateRunRequest, type RunReference } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createEventRun, freezeRun, isSettledRun, reduceRunSnapshot } from '../../services/run-events'
import { normalizeResultBlocks } from '../../services/result-contract'
import { onAccessInvalidated } from '../../services/access-context'
import { scopedStorageKey } from '../../services/storage-scope'
import { catalogContext } from './context-store'
import { readCatalogContext } from './copilot-contract'

import { observeRun, readRunState } from '../../services/run-recovery'

interface CatalogTarget { sessionId: string; runId?: string }
export const catalogTarget = shallowRef<CatalogTarget>()
export function requestCatalogThread(target: CatalogTarget) { catalogTarget.value = target }
const drafts = new Map<string, string>()
export const pendingThread = shallowRef<string>()
let deferredTarget: CatalogTarget | undefined
let selected: CatalogTarget | undefined
let restoring: AbortController | undefined
const api = new PlatformApi(resolveBaseUrl())
const storageKey = 'zhanggui.catalog-thread.v1'
const sessionIdentifier = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export const catalogCopilotEnabled = import.meta.env.VITE_CATALOG_COPILOT_ENABLED === 'true'
export const copilot = reactive({ historyOnly: false, sessionId: '', currentRunId: '', busy: false, restoring: false, error: '', draft: '',
  pending: null as CreateRunRequest | null, messages: [] as { id: string; role: 'user' | 'assistant'; blocks: Block[]; runId?: string }[],
  runs: {} as Record<string, Run>, liveRuns: new Set<string>() })
let observer: AbortController | undefined
let restoreVersion = 0
let observing = false
let submitting = false

let generation = 0
function clearThread() {
  generation++
  drafts.clear()
  submitting = false
  pendingThread.value = deferredTarget = undefined
  selected = catalogTarget.value = undefined
  copilot.historyOnly = false
  stopCatalogObservation()
  copilot.liveRuns.clear()
  Object.assign(copilot, { sessionId: '', currentRunId: '', messages: [], runs: {}, pending: null,
    draft: '', error: '', busy: false, restoring: false })
  catalogContext.stale()
}
onAccessInvalidated(clearThread)
window.addEventListener('zhanggui:session-hidden', event => {
  const id = (event as CustomEvent<string>).detail
  drafts.delete(id)
  if (pendingThread.value === id) pendingThread.value = undefined
  if (deferredTarget?.sessionId === id) deferredTarget = undefined
  if (copilot.sessionId === id) clearThread()
  try {
    const key = scopedStorageKey(storageKey)
    if (JSON.parse(localStorage.getItem(key) ?? 'null')?.sessionId === id) localStorage.removeItem(key)
  } catch {}
})

function save() {
  if (selected && pendingThread.value !== copilot.sessionId) return
  if (copilot.pending) pendingThread.value = copilot.sessionId
  else if (pendingThread.value === copilot.sessionId) pendingThread.value = undefined
  try { localStorage.setItem(scopedStorageKey(storageKey), JSON.stringify({ sessionId: copilot.sessionId, currentRunId: copilot.currentRunId, pending: copilot.pending })) } catch {}
}
function deny(error: unknown) {
  if (!(error instanceof PlatformApiError) || ![401, 403, 404].includes(error.status)) return
  copilot.messages = []
  for (const run of Object.values(copilot.runs)) Object.assign(run, { blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, readDenied: true })
  copilot.liveRuns.clear()
  copilot.pending = null
  save()
  catalogContext.stale()
}
function publish(run: Run) {
  const question = copilot.messages.find(message => message.role === 'user' && message.runId === run.id)
    ?.blocks.find(block => block.type === 'text')
  const title = question?.type === 'text' ? question.text.trim().slice(0, 120) : ''
  copilot.runs[run.id] = {
    ...run,
    sessionId: copilot.sessionId,
    title: run.title || title || '商品资料咨询',
  }
  const message = copilot.messages.find(value => value.runId === run.id && value.role === 'assistant')
  if (message) message.blocks = copilot.runs[run.id]!.blocks
  else copilot.messages.push({ id: `answer-${run.id}`, role: 'assistant', runId: run.id, blocks: copilot.runs[run.id]!.blocks })
}
async function follow(reference: RunReference) {
  if (!observing) return
  observer?.abort()
  const controller = new AbortController()
  observer = controller
  copilot.busy = true
  const current = copilot.runs[reference.run_id] ?? createEventRun(reference, 'auto')
  publish(current)
  try {
    await observeRun(api, reference, 'auto', {
      parent: copilot.sessionId, signal: controller.signal,
      apply(run) {
        if (observer === controller && !controller.signal.aborted) publish(run)
      },
    })
  } catch (error) {
    if (!controller.signal.aborted && observer === controller) {
      deny(error)
      copilot.error = error instanceof Error ? error.message : '状态暂不可读，请重新读取，不会自动重提任务。'
    }
  } finally {
    if (observer === controller) { copilot.busy = false; observer = undefined }
  }
}

export async function restoreCatalogThread(target = selected) {
  if (target) {
    if (submitting) {
      observing = true
      deferredTarget = target
      copilot.error = '当前咨询尚有提交待核对，请核对回执后再切换。'
      return
    }
    stopCatalogObservation()
    selected = target
    deferredTarget = undefined
    if (copilot.sessionId !== target.sessionId) {
      drafts.set(copilot.sessionId, copilot.draft)
      copilot.draft = drafts.get(target.sessionId) ?? ''
      copilot.pending = null
    }
    Object.assign(copilot, { historyOnly: true, sessionId: target.sessionId, currentRunId: '', runs: {}, messages: [] })
    catalogContext.stale()
  }
  observing = true
  if (copilot.busy || copilot.restoring) return
  const version = ++restoreVersion
  copilot.restoring = true
  copilot.error = ''
  copilot.liveRuns.clear()
  try {
    let saved: unknown
    try { saved = JSON.parse(localStorage.getItem(scopedStorageKey(storageKey)) ?? 'null') }
    catch { saved = null }
    if (!copilot.sessionId) {
      if (!saved || typeof saved !== 'object' || !('sessionId' in saved) || typeof saved.sessionId !== 'string') return
      if (!saved.sessionId) return
      if (!sessionIdentifier.test(saved.sessionId)) throw new Error('本机商品会话引用无效，请新建独立咨询；未发送旧请求。')
      copilot.sessionId = saved.sessionId
      if ('currentRunId' in saved && typeof saved.currentRunId === 'string') copilot.currentRunId = saved.currentRunId
    }
    if (saved && typeof saved === 'object' && 'sessionId' in saved && typeof saved.sessionId === 'string'
      && sessionIdentifier.test(saved.sessionId) && 'pending' in saved && saved.pending && typeof saved.pending === 'object') {
      pendingThread.value = saved.sessionId
      if (saved.sessionId === copilot.sessionId && !copilot.pending) {
        const candidate = saved.pending as Record<string, unknown>
        const context = readCatalogContext(candidate.catalog_context)
        if (context && candidate.mode === 'auto' && typeof candidate.query === 'string' && candidate.query.length > 0 && candidate.query.length <= 32000
          && typeof candidate.idempotency_key === 'string' && candidate.idempotency_key.length > 0 && candidate.idempotency_key.length <= 128) {
          copilot.pending = { mode: 'auto', query: candidate.query, artifact_ids: [], idempotency_key: candidate.idempotency_key, catalog_context: context }
        } else pendingThread.value = undefined
      }
    }
    const controller = new AbortController()
    restoring = controller
    copilot.messages = []
    copilot.runs = {}
    const session = await api.getSession(copilot.sessionId, controller.signal)
    if (version !== restoreVersion) return
    if (session.session_id !== copilot.sessionId || session.mode !== 'auto' || session.case_id || (!session.catalog_thread && ((target && (!copilot.pending || target.runId)) || session.messages.length))) throw new Error('此引用不是商品咨询会话，请新建独立咨询。')
    const messages = session.messages.flatMap(message => message.role === 'assistant' || message.role === 'user'
      ? [{ id: message.id, role: message.role as 'user' | 'assistant', blocks: normalizeResultBlocks(message.blocks), runId: message.run_id ?? undefined }] : [])
    const reference = target?.runId ? { run_id: target.runId } : session.latest_run
    if (!reference) copilot.messages = messages
    if (reference) {
      copilot.currentRunId = reference.run_id
      const snapshot = await readRunState(api, reference.run_id, controller.signal, session.session_id)
      if (version !== restoreVersion) return
      if (snapshot.origin !== 'catalog' || snapshot.mode !== 'auto') throw new Error('无法核对原商品任务。')
      copilot.messages = target?.runId ? messages.filter(message => message.runId === target.runId) : messages
      copilot.historyOnly = true
      copilot.error = '原商品绑定无法核实，当前仅供查阅。请新建独立咨询后选择商品。'
      const base = copilot.runs[reference.run_id] ?? createEventRun(snapshot, 'auto')
      publish(reduceRunSnapshot(snapshot.status === 'cancelling' ? { ...base, displayFrozen: true, cancelControl: 'accepted' } : base, snapshot))
      if (copilot.pending) {
        const pendingQuery = copilot.pending.query
        copilot.error = `原提交回执仍待核对（${pendingQuery.slice(0, 40)}）。请使用原请求重试以取得幂等结果。`
      }
      if (!target) save()
      if (!isSettledRun(snapshot.status) || (snapshot.status === 'completed' && !base.blocks.length)) void follow(snapshot)
    }
  } catch (error) { if (version === restoreVersion) { deny(error); copilot.error = error instanceof Error ? error.message : '会话状态暂不可读取。' } }
  finally { if (version === restoreVersion) copilot.restoring = false }
}

export async function sendCatalogQuestion(retry = false) {
  if (!catalogCopilotEnabled || (copilot.historyOnly && !retry) || copilot.busy || copilot.restoring) return
  if (!retry && copilot.currentRunId && copilot.runs[copilot.currentRunId] && !isSettledRun(copilot.runs[copilot.currentRunId]!.status)) {
    copilot.error = '原任务状态尚未确认，请先重新读取或取消，不能重复提交。'; return
  }
  copilot.busy = true
  submitting = true
  copilot.error = ''
  const start = generation
  try {
    if (retry && !copilot.pending) throw new Error('没有可重试的原请求。')
    if (!retry && copilot.pending) throw new Error('原提交回执未确认，请使用原请求重试或重新读取状态。')
    const query = copilot.draft.trim()
    if (!retry && (!query || query.length > 32000)) throw new Error('请输入1至32000字的问题。')
    const input = retry ? copilot.pending! : { query, mode: 'auto' as const, artifact_ids: [], idempotency_key: crypto.randomUUID(), catalog_context: catalogContext.snapshot() }
    if (!copilot.sessionId) {
      const created = await api.createSession('auto')
      if (start !== generation) return
      copilot.sessionId = created.session_id
    }
    copilot.pending = input
    save()
    const reference = await api.createRun(copilot.sessionId, input)
    if (start !== generation) return
    copilot.currentRunId = reference.run_id
    if (observing) copilot.liveRuns.add(reference.run_id)
    if (!copilot.messages.some(message => message.id === input.idempotency_key || message.role === 'user' && message.runId === reference.run_id)) copilot.messages.push({ id: input.idempotency_key, role: 'user', runId: reference.run_id, blocks: [{ type: 'text', text: input.query }] })
    copilot.pending = null
    if (copilot.draft.trim() === input.query) copilot.draft = ''
    save()
    copilot.busy = false
    submitting = false
    if (!deferredTarget && observing && !document.hidden) await follow(reference)
  } catch (error) {
    if (start !== generation) return
    deny(error)
    if (error instanceof PlatformApiError && [400, 404, 409, 422].includes(error.status)) { copilot.pending = null; save() }
    copilot.error = error instanceof Error ? error.message : '提交回执未确认，请使用原请求重试。'
  } finally {
    if (start === generation && submitting && !observer) { submitting = false; copilot.busy = false }
    if (start === generation && deferredTarget && observing) {
      const next = deferredTarget
      deferredTarget = undefined
      await restoreCatalogThread(next)
    }
  }
}

export async function cancelCatalogRun() {
  const run = copilot.runs[copilot.currentRunId]
  if (!run || isSettledRun(run.status)) return
  const start = generation
  publish(freezeRun(run))
  try {
    const reference = await api.cancelRun(run.id)
    if (start !== generation) return
    const current = copilot.runs[run.id]!
    publish({ ...current, cancelControl: 'accepted', status: reference.status === 'cancelled' ? 'cancelled' : reference.status === 'completed' ? 'completed' : 'cancelling',
      blocks: reference.status === 'cancelled' ? [] : current.blocks })
    if (reference.status === 'completed') {
      const snapshot = await api.getRun(run.id)
      if (start !== generation) return
      publish(reduceRunSnapshot({ ...copilot.runs[run.id]!, displayFrozen: false, cancelControl: 'idle' }, snapshot))
    } else if (!copilot.busy && observing) await restoreCatalogThread()
  } catch (error) {
    if (start !== generation) return
    deny(error)
    const current = copilot.runs[run.id]
    if (current) publish({ ...current, displayFrozen: true, cancelControl: 'unconfirmed' })
    copilot.error = '取消回执未确认，正文已冻结。请重新读取状态，不要重复提问。'
  }
}

function recheckCatalog() {
  if (!observing || submitting) return
  stopCatalogObservation()
  copilot.messages = []
  copilot.runs = {}
  if (!document.hidden) void restoreCatalogThread()
  else observing = true
}
document.addEventListener('visibilitychange', recheckCatalog)
window.addEventListener('zhanggui:knowledge-changed', recheckCatalog)

export function stopCatalogObservation() { restoring?.abort(); observing = false; if (observer) { observer.abort(); observer = undefined }; if (!submitting) copilot.busy = false; ++restoreVersion; copilot.restoring = false }
export function newCatalogThread() {
  const run = copilot.runs[copilot.currentRunId]
  if (copilot.busy || copilot.restoring || copilot.pending || run && !run.readDenied && !isSettledRun(run.status)) return
  stopCatalogObservation()
  observing = true
  if (pendingThread.value) {
    void restoreCatalogThread({ sessionId: pendingThread.value })
    return
  }
  if (copilot.sessionId) {
    drafts.set(copilot.sessionId, copilot.draft)
    copilot.draft = drafts.get('') ?? ''
    drafts.delete('')
    catalogContext.follow()
  }
  selected = undefined
  copilot.historyOnly = false
  Object.assign(copilot, { sessionId: '', currentRunId: '', messages: [], runs: {}, error: '', pending: null })
  copilot.liveRuns.clear()
  save()
}
