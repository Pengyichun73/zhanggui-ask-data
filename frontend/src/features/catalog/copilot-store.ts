import { reactive, shallowRef } from 'vue'
import type { Block, Run } from '../../types'
import { PlatformApi, PlatformApiError, RequestNotSentError, type CreateRunRequest, type RunReference } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createEventRun, freezeRun, isSettledRun, mergeRunView, reduceRunSnapshot } from '../../services/run-events'
import { normalizeResultBlocks } from '../../services/result-contract'
import { captureAccess, isCurrentAccess, onAccessInvalidated } from '../../services/access-context'
import { scopedStorageKey } from '../../services/storage-scope'
import { catalogContext } from './context-store'
import { readCatalogContext } from './copilot-contract'

import { observeRun, readRunState } from '../../services/run-recovery'

interface CatalogTarget { sessionId: string; runId?: string }
export const catalogTarget = shallowRef<CatalogTarget>()
export function requestCatalogThread(target: CatalogTarget) { catalogTarget.value = target }
const drafts = new Map<string, string>()
export const pendingThread = shallowRef<string>()
export const creationChecked = shallowRef(false)
let pendingRequest: CreateRunRequest | undefined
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
let submission: symbol | undefined

let generation = 0
function clearThread() {
  generation++
  creationChecked.value = false
  drafts.clear()
  pendingThread.value = pendingRequest = undefined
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
  if (pendingThread.value === id) pendingThread.value = pendingRequest = undefined
  if (copilot.sessionId === id) {
    stopCatalogObservation()
    selected = undefined
    copilot.liveRuns.clear()
    Object.assign(copilot, { sessionId: '', currentRunId: '', messages: [], runs: {}, pending: null,
      historyOnly: true, draft: '', error: '该咨询已不可访问。' })
    catalogContext.stale()
  }
  try {
    const key = scopedStorageKey(storageKey)
    if (JSON.parse(localStorage.getItem(key) ?? 'null')?.sessionId === id) localStorage.removeItem(key)
  } catch {}
})

function save() {
  if ((selected || pendingThread.value !== undefined) && pendingThread.value !== copilot.sessionId && !copilot.pending) return
  if (copilot.pending) {
    pendingThread.value = copilot.sessionId
    pendingRequest = copilot.pending
  } else if (pendingThread.value === copilot.sessionId) pendingThread.value = pendingRequest = undefined
  try { localStorage.setItem(scopedStorageKey(storageKey), JSON.stringify({ sessionId: copilot.sessionId, currentRunId: copilot.currentRunId, pending: copilot.pending })) } catch {}
}
function deny(error: unknown) {
  if (!(error instanceof PlatformApiError) || ![401, 403, 404].includes(error.status)) return
  copilot.messages = []
  for (const run of Object.values(copilot.runs)) Object.assign(run, { blocks: [], decisionSummary: undefined, evidenceAssessment: undefined, evidenceAssessments: undefined, readDenied: true })
  copilot.liveRuns.clear()
  if (error.status === 401) { clearThread(); return }
  // 旧任务不可读不能视为另一个请求的拒收回执。
  observer?.abort()
  observer = undefined
  copilot.busy = false
  copilot.historyOnly = true
  copilot.error = '原任务不可读取，请核对会话和资料权限。'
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
  const version = restoreVersion
  const sessionId = copilot.sessionId
  const owns = () => observer === controller && !controller.signal.aborted && version === restoreVersion
    && copilot.sessionId === sessionId && copilot.currentRunId === reference.run_id
  copilot.busy = true
  const current = copilot.runs[reference.run_id] ?? createEventRun(reference, 'auto')
  publish(current)
  try {
    await observeRun(api, reference, 'auto', {
      parent: sessionId, signal: controller.signal,
      apply(run) {
        if (!owns()) return
        const previous = copilot.runs[run.id]
        publish(previous ? mergeRunView(previous, run) : run)
      },
    })
  } catch (error) {
    if (owns()) {
      deny(error)
      if (owns()) copilot.error = error instanceof Error ? error.message : '状态暂不可读，请重新读取，不会自动重提任务。'
    }
  } finally {
    if (owns()) { copilot.busy = false; observer = undefined }
  }
}

async function checkCreation() {
  if (copilot.sessionId || !copilot.pending || copilot.restoring) return
  const access = captureAccess()
  const version = ++restoreVersion
  const controller = new AbortController()
  restoring = controller
  copilot.restoring = true
  creationChecked.value = false
  const current = () => isCurrentAccess(access) && version === restoreVersion && !controller.signal.aborted
  try {
    const page = await api.listSessions(new URLSearchParams({ limit: '30' }), controller.signal)
    if (!current()) return
    const count = page.items.filter(item => item.mode === 'auto').length
    copilot.error = '会话创建回执未确认。本人最近 ' + page.items.length + ' 条记录中有 ' + count + ' 个统一服务会话，无法据此确认归属。未重建会话或发送问题，请核对历史。'
    creationChecked.value = true
  } catch (error) {
    if (!current()) return
    if (error instanceof PlatformApiError && error.status === 401) { clearThread(); return }
    copilot.error = '暂时无法核对本人会话，草稿已保留，请稍后重新核对。'
  } finally {
    if (current()) copilot.restoring = false
  }
}

export function releaseCatalogDraft() {
  if (!creationChecked.value || copilot.sessionId || !copilot.pending || copilot.busy || copilot.restoring) return
  copilot.draft ||= copilot.pending.query
  copilot.pending = null
  creationChecked.value = false
  selected = undefined
  copilot.historyOnly = false
  copilot.error = '已保留草稿，未发送问题。请核对商品上下文后再主动发送。'
  save()
}

export async function restoreCatalogThread(target = selected) {
  if (target) {
    stopCatalogObservation()
    selected = target.sessionId ? target : undefined
    creationChecked.value = false
    if (copilot.sessionId !== target.sessionId) {
      drafts.set(copilot.sessionId, copilot.draft)
      copilot.draft = drafts.get(target.sessionId) ?? ''
    }
    copilot.pending = !target.runId && pendingThread.value === target.sessionId ? pendingRequest ?? null : null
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
    try {
      saved = pendingRequest ? { sessionId: pendingThread.value, pending: pendingRequest }
        : JSON.parse(localStorage.getItem(scopedStorageKey(storageKey)) ?? 'null')
    }
    catch { saved = null }
    if (saved && typeof saved === 'object' && 'sessionId' in saved && saved.sessionId === ''
      && 'pending' in saved && saved.pending && typeof saved.pending === 'object') {
      const input = saved.pending as Record<string, unknown>
      const context = readCatalogContext(input.catalog_context)
      if (context && input.mode === 'auto' && typeof input.query === 'string' && input.query.length > 0
        && input.query.length <= 32000 && typeof input.idempotency_key === 'string' && sessionIdentifier.test(input.idempotency_key)) {
        pendingThread.value = ''
        pendingRequest = { mode: 'auto', query: input.query, artifact_ids: [], idempotency_key: input.idempotency_key, catalog_context: context }
        if (!copilot.sessionId) {
          copilot.pending = pendingRequest
          copilot.draft ||= input.query
        }
      }
    }
    if (!copilot.sessionId && copilot.pending) {
      copilot.restoring = false
      return checkCreation()
    }
    if (!copilot.sessionId) {
      if (!saved || typeof saved !== 'object' || !('sessionId' in saved) || typeof saved.sessionId !== 'string') return
      if (!saved.sessionId) return
      if (!sessionIdentifier.test(saved.sessionId)) throw new Error('本机商品会话引用无效，请新建独立咨询；未发送旧请求。')
      copilot.sessionId = saved.sessionId
      if ('currentRunId' in saved && typeof saved.currentRunId === 'string') copilot.currentRunId = saved.currentRunId
    }
    if (saved && typeof saved === 'object' && 'sessionId' in saved && typeof saved.sessionId === 'string'
      && sessionIdentifier.test(saved.sessionId) && 'pending' in saved && saved.pending && typeof saved.pending === 'object') {
      const candidate = saved.pending as Record<string, unknown>
      const context = readCatalogContext(candidate.catalog_context)
      if (context && candidate.mode === 'auto' && typeof candidate.query === 'string' && candidate.query.length > 0 && candidate.query.length <= 32000
        && typeof candidate.idempotency_key === 'string' && candidate.idempotency_key.length > 0 && candidate.idempotency_key.length <= 128) {
        pendingThread.value = saved.sessionId
        pendingRequest ??= { mode: 'auto', query: candidate.query, artifact_ids: [], idempotency_key: candidate.idempotency_key, catalog_context: context }
        if (!target?.runId && saved.sessionId === copilot.sessionId) copilot.pending = pendingRequest
      }
    }
    const controller = new AbortController()
    restoring = controller
    copilot.messages = []
    copilot.runs = {}
    const session = await api.getSession(copilot.sessionId, controller.signal)
    if (version !== restoreVersion) return
    if (session.session_id !== copilot.sessionId || session.mode !== 'auto' || session.case_id
      || (!session.catalog_thread && (!copilot.pending || target?.runId || session.messages.length || session.latest_run))) {
      copilot.historyOnly = true
      throw new Error('此引用不是商品咨询会话，请新建独立咨询。')
    }
    const messages = session.messages.flatMap(message => message.role === 'assistant' || message.role === 'user'
      ? [{ id: message.id, role: message.role as 'user' | 'assistant', blocks: normalizeResultBlocks(message.blocks), runId: message.run_id ?? undefined }] : [])
    const reference = target?.runId ? { run_id: target.runId } : session.latest_run
    if (!reference) {
      copilot.messages = messages
      if (copilot.pending) {
        copilot.draft ||= copilot.pending.query
        copilot.error = '提交回执未确认。可使用原请求核对，系统不会自动重发。'
      }
    }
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
  } catch (error) {
    if (version !== restoreVersion) return
    deny(error)
    if (version === restoreVersion) {
      copilot.historyOnly = true
      copilot.error = error instanceof Error ? error.message : '会话状态暂不可读取。'
    }
  }
  finally { if (version === restoreVersion) copilot.restoring = false }
}

export async function sendCatalogQuestion(retry = false) {
  if ((copilot.historyOnly && !retry) || copilot.busy || copilot.restoring) return
  if (retry && copilot.pending && !copilot.sessionId) return checkCreation()
  if (!catalogCopilotEnabled) return
  if (!retry && copilot.currentRunId && copilot.runs[copilot.currentRunId] && !isSettledRun(copilot.runs[copilot.currentRunId]!.status)) {
    copilot.error = '原任务状态尚未确认，请先重新读取或取消，不能重复提交。'; return
  }
  copilot.busy = true
  const ticket = Symbol()
  submission = ticket
  let checking = false
  copilot.error = ''
  const access = captureAccess()
  const owns = () => submission === ticket && isCurrentAccess(access)
  try {
    if (retry && !copilot.pending) throw new Error('没有可重试的原请求。')
    if (pendingThread.value !== undefined && pendingThread.value !== copilot.sessionId)
      throw new Error('请先返回待核对咨询。')
    if (!retry && copilot.pending) throw new Error('原提交回执未确认，请使用原请求重试或重新读取状态。')
    const query = copilot.draft.trim()
    if (!retry && (!query || query.length > 32000)) throw new Error('请输入1至32000字的问题。')
    const input = retry ? copilot.pending! : { query, mode: 'auto' as const, artifact_ids: [], idempotency_key: crypto.randomUUID(), catalog_context: catalogContext.snapshot() }
    if (retry) {
      checking = true
      const detail = await api.getSession(copilot.sessionId)
      if (!owns()) return
      if (detail.session_id !== copilot.sessionId || detail.mode !== 'auto' || detail.case_id
        || (!detail.catalog_thread && (detail.messages.length || detail.latest_run)))
        throw new Error('无法核实原商品会话，已保留原请求。')
      checking = false
    }
    copilot.pending = input
    save()
    if (!copilot.sessionId) {
      creationChecked.value = false
      const created = await api.createSession('auto')
      if (!owns()) return
      if (!sessionIdentifier.test(created.session_id)) throw new Error('无法核实新会话标识。')
      copilot.sessionId = created.session_id
      save()
    }
    const reference = await api.createRun(copilot.sessionId, input)
    if (!owns()) return
    copilot.currentRunId = reference.run_id
    if (observing) copilot.liveRuns.add(reference.run_id)
    if (!copilot.messages.some(message => message.id === input.idempotency_key || message.role === 'user' && message.runId === reference.run_id)) copilot.messages.push({ id: input.idempotency_key, role: 'user', runId: reference.run_id, blocks: [{ type: 'text', text: input.query }] })
    copilot.pending = null
    if (copilot.draft.trim() === input.query) copilot.draft = ''
    save()
    copilot.busy = false
    submission = undefined
    if (observing && !document.hidden) await follow(reference)
  } catch (error) {
    if (!owns()) return
    if (error instanceof PlatformApiError && error.status === 401 && !(error instanceof RequestNotSentError)) {
      clearThread()
      return
    }
    if (checking) {
      deny(error)
      if (owns()) copilot.error = '无法核实原商品会话，原请求已保留，未重发。'
      return
    }
    const rejected = error instanceof PlatformApiError && !(error instanceof RequestNotSentError)
      && error.code !== 'REQUEST_CONFLICT' && [400, 403, 404, 409, 422].includes(error.status)
    if (copilot.pending && (rejected || (!retry && error instanceof RequestNotSentError))) {
      copilot.draft ||= copilot.pending.query
      copilot.pending = null
      save()
      if (rejected && copilot.sessionId) {
        copilot.historyOnly = true
        catalogContext.stale()
        if (error instanceof PlatformApiError && [403, 404].includes(error.status)) deny(error)
      }
    }
    if (!copilot.sessionId && copilot.pending && observing) {
      await checkCreation()
      return
    }
    copilot.error = error instanceof Error ? error.message : '提交回执未确认，请使用原请求重试。'
  } finally {
    if (owns()) { submission = undefined; copilot.busy = false }
  }
}

export async function cancelCatalogRun() {
  const run = copilot.runs[copilot.currentRunId]
  if (!run || isSettledRun(run.status)) return
  const access = captureAccess()
  const version = restoreVersion
  const start = generation
  const { sessionId, currentRunId } = copilot
  const currentTarget = () => isCurrentAccess(access) && start === generation && version === restoreVersion
    && sessionId === copilot.sessionId && currentRunId === copilot.currentRunId && run.id === currentRunId
    && !!copilot.runs[run.id] && !copilot.runs[run.id]!.readDenied
  if (!currentTarget() || run.cancelControl === 'requesting' || run.cancelControl === 'accepted') return
  publish(freezeRun(run))
  try {
    const reference = await api.cancelRun(run.id)
    if (!currentTarget() || isSettledRun(copilot.runs[run.id]!.status)) return
    if (reference.run_id !== run.id || !['completed', 'cancelled', 'cancelling', 'failed', 'interrupted'].includes(reference.status))
      throw new Error('取消回执与原任务不匹配。')
    const current = copilot.runs[run.id]!
    if (reference.status === 'cancelling') {
      publish({ ...current, cancelControl: 'accepted', status: 'cancelling' })
      // 只续读刚才取消的任务。会话最新任务可能已由另一端创建。
      if (!copilot.busy && observing) await follow(reference)
    } else {
      const snapshot = await readRunState(api, run.id, new AbortController().signal, sessionId)
      if (!currentTarget()) return
      if (snapshot.mode !== 'auto' || snapshot.origin !== 'catalog' || snapshot.status !== reference.status) throw new Error('无法核实原商品咨询。')
      publish(reduceRunSnapshot({ ...copilot.runs[run.id]!, displayFrozen: false, cancelControl: 'idle' }, snapshot))
    }
  } catch (error) {
    if (!currentTarget()) return
    deny(error)
    if (!currentTarget() || isSettledRun(copilot.runs[run.id]!.status)) return
    const current = copilot.runs[run.id]
    if (current) publish({ ...current, displayFrozen: true, cancelControl: 'unconfirmed' })
    copilot.error = '取消回执未确认，正文已冻结。请重新读取状态，不要重复提问。'
  }
}

function recheckCatalog() {
  if (!observing) return
  stopCatalogObservation()
  copilot.messages = []
  copilot.runs = {}
  if (!document.hidden) void restoreCatalogThread()
  else observing = true
}
document.addEventListener('visibilitychange', recheckCatalog)
window.addEventListener('zhanggui:knowledge-changed', recheckCatalog)

export function stopCatalogObservation() {
  ++restoreVersion
  observing = false
  submission = undefined
  restoring?.abort()
  observer?.abort()
  restoring = observer = undefined
  copilot.busy = copilot.restoring = false
}
export function newCatalogThread() {
  const run = copilot.runs[copilot.currentRunId]
  if (copilot.busy || copilot.restoring || copilot.pending || run && !run.readDenied && !isSettledRun(run.status)) return
  stopCatalogObservation()
  observing = true
  if (pendingThread.value !== undefined) {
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
