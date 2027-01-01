import { scopedStorageKey } from './services/storage-scope'
import { computed, reactive, watch } from 'vue'
import type { Block, KnowledgeDocument, Mode, PendingInput, Run, RunStatus, ServiceBusiness, Session } from './types'
import { AnalyticsClient } from './services/analytics'
import { normalizeResultBlocks } from './services/result-contract'
import { readCaseInteraction, readServiceCase, unifiedClient, type ServiceCase, type UnifiedResult } from './services/unified'
import { readServiceContext, type ServiceContext } from './services/service-context'
import type { SessionDetail, StreamEvent } from './services/api'
import { PlatformApi, PlatformApiError, RequestNotSentError } from './services/api'
import { createProgressRenderer, isSettledRun, isFinalRun, freezeRun, mergeRunView, reduceRunEvent, reduceRunSnapshot, createEventRun } from './services/run-events'
import { resolveBaseUrl } from './services/analytics'
import { estimateSessionTokenBudget, MAX_CHAT_TOKENS } from './services/token-budget'
import { legacySessionPath, listSessionReferences, removeSessionReference, saveSessionReference, sessionIdentifier, sessionPath, type SessionReference } from './services/session-references'
import { readDrafts, storeDraft } from './services/session-drafts'
import { onAccessInvalidated } from './services/access-context'
import { observeRun, readRunState, readWorkspaceInput, submitIntent } from './services/run-recovery'

const uid = (prefix: string) => `${prefix}-${crypto.randomUUID().slice(0, 8)}`
const platformApi = new PlatformApi(resolveBaseUrl())
const pause = (milliseconds: number) => new Promise<void>(resolve => window.setTimeout(resolve, milliseconds))
const cancellationRequested = (run: Run) => run.status === 'cancelling'
export const modeLabels: Record<Mode, string> = { auto: '统一服务', knowledge: '知识问答', analytics: '智能问数', service: '客服办理' }
export const serviceCases = reactive<Record<string, ServiceCase>>({})
export const caseCommandPending = reactive<Record<string, 'confirm-resolution' | 'close' | undefined>>({})
const sessionReadBusy = reactive<Record<string, boolean>>({})
const serviceContexts = reactive<Record<string, ServiceContext | undefined>>({})
export const caseLabels: Record<ServiceCase['status'], string> = { open: '处理中', waiting_input: '待补充', answered: '已答复，待确认', needs_review: '待核查', resolved: '已确认解决', closed: '已关闭' }
export const statusLabels: Record<RunStatus, string> = { queued: '排队中', running: '执行中', waiting_input: '等待输入', completed: '已完成', failed: '失败', cancelling: '取消处理中', cancelled: '已取消', interrupted: '需核对结果' }
export const documentLabels = { uploaded: '等待加入', processing: '处理中', ready: '可用', failed: '失败', cancelled: '已取消' }

export function runStatusLabel(run: Run): string {
  if (run.status !== 'completed') return statusLabels[run.status]
  if (run.note === '补充已交接，原选项已失效。') return '已交接'
  const outcomes = run.decisionSummary?.outcomes ?? []
  const unfinished = outcomes.filter(outcome => outcome.status !== 'succeeded')
  if (unfinished.length) return outcomes.some(outcome => outcome.status === 'succeeded') ? '部分目标未完成' : '目标未成功'
  if (run.decisionSummary?.state === 'needs_review') return '结果待核查'
  if (run.decisionSummary?.state === 'needs_input') return '待补充信息'
  return statusLabels.completed
}

export function runStatusClass(run: Run): string {
  if (run.status !== 'completed') return run.status
  const outcomes = run.decisionSummary?.outcomes ?? []
  const unfinished = outcomes.filter(outcome => outcome.status !== 'succeeded')
  if (unfinished.length) return outcomes.some(outcome => outcome.status === 'succeeded') ? 'interrupted'
    : unfinished.some(outcome => outcome.status === 'failed') ? 'failed' : 'interrupted'
  return run.decisionSummary?.state === 'needs_review' || run.decisionSummary?.state === 'needs_input' ? 'interrupted' : 'completed'
}

const now = () => new Date().toLocaleString('zh-CN', { hour12: false })
const initialSession: Session = { id: uid('session'), title: '新的会话', messages: [], draft: '', mode: 'auto', attachments: [] }
export const state = reactive({
  sessions: [initialSession] as Session[],
  sessionId: initialSession.id,
  runs: [] as Run[],
  documents: [] as KnowledgeDocument[],
  businesses: {} as Record<string, ServiceBusiness>,
  inputs: {} as Record<string, PendingInput>,
  notice: '',
  notices: [] as { id: number; text: string }[],
})
export const sessionRecovery = reactive<Record<string, { status: 'loading' | 'ready' | 'error'; message?: string }>>({})
const bindings = reactive(new Map<string, string>())
export const messageCursors = reactive<Record<string, string | null>>({})
export const sessionRevision = reactive({ value: 0 })
export const serverSessionId = (localId: string) => bindings.get(localId)
export { sessionPath }
const unconfirmed = new Set<string>()
let draftsLoaded = false
export function loadSessionDrafts() {
  if (draftsLoaded) return
  draftsLoaded = true
  for (const draft of readDrafts()) {
    if (state.sessions.some(item => item.id === draft.id)) continue
    const refs = listSessionReferences(draft.id)
    const saved = draft.sessionId ?? (refs.length === 1 ? refs[0]?.sessionId : undefined)
    if (saved) bindings.set(draft.id, saved)
    else if (draft.creating) {
      unconfirmed.add(draft.id)
      needsRecovery.add(draft.id)
      sessionRecovery[draft.id] = { status: 'error', message: creationNotice }
    }
    state.sessions.push({ id: draft.id, title: '本机草稿', mode: draft.mode,
      draft: draft.text, attachments: [], messages: [] })
  }
}
const creationNotice = '尚未确认会话是否创建。请先从历史核对，原问题不会自动重发。'
export const session = computed(() => state.sessions.find(item => item.id === state.sessionId) ?? state.sessions[0]!)
let draftWarning = false
function persistDraft(id: string, mode: Mode, text: string) {
  if (!storeDraft(id, mode, text, bindings.get(id), unconfirmed.has(id)) && !draftWarning) {
    draftWarning = true
    notify('此设备无法保存草稿，离开前请保留未发送的内容。')
  }
}
watch(() => [session.value.id, session.value.mode, session.value.draft] as const, ([id, mode, text], prev) => {
  if (prev?.[0] === id) persistDraft(id, mode, text)
}, { flush: 'sync' })
export const business = computed(() => state.businesses[state.sessionId])
export const pendingInput = computed(() => state.inputs[state.sessionId])
export const activeRun = computed(() => state.runs.find(item => item.sessionId === state.sessionId && ['queued', 'running', 'cancelling'].includes(item.status)))
export const latestCompletedBackendRun = computed(() => {
  const current = state.runs.find(item => item.sessionId === state.sessionId && item.source === 'backend')
  return current?.status === 'completed' && !current.readDenied && !current.displayFrozen ? current : undefined
})
export const caseSessionReadOnly = computed(() => ['resolved', 'closed'].includes(serviceCases[state.sessionId]?.status ?? ''))
export const caseActionsLocked = computed(() => !!activeRun.value || !!sessionReadBusy[state.sessionId]
  || !!caseCommandPending[state.sessionId] || ['loading', 'error'].includes(sessionRecovery[state.sessionId]?.status ?? ''))
export const currentServiceContext = computed(() => {
  const current = serviceCases[state.sessionId]
  const snapshot = serviceContexts[state.sessionId]
  const latest = state.runs.find(item => item.sessionId === state.sessionId && item.mode === 'auto' && item.source === 'backend')
  if (!current || !snapshot || activeRun.value || (sessionRecovery[state.sessionId] && sessionRecovery[state.sessionId]?.status !== 'ready')
    || latest?.status !== 'completed' || (latest.backendRunId ?? latest.id) !== snapshot.run_id
    || current.case_id !== snapshot.case_id || current.session_id !== snapshot.session_id
    || current.version !== snapshot.case_version || !['answered', 'needs_review'].includes(current.status)) return
  return snapshot
})
export const knowledgeRuns = computed(() => state.runs.filter(run => run.sessionId === state.sessionId && run.mode === 'knowledge' && run.source === 'backend'))
export const knowledgeReply = computed(() => session.value.messages.filter(message => message.role === 'assistant'
  && message.blocks.length && knowledgeRuns.value.some(run => run.id === message.runId)).at(-1))
let noticeTimer: number | undefined
let noticeSeq = 0
const noticeTimers = new Map<number, number>()
export function dismissNotice(id: number) {
  const timer = noticeTimers.get(id)
  if (timer) window.clearTimeout(timer)
  noticeTimers.delete(id)
  const index = state.notices.findIndex(item => item.id === id)
  if (index >= 0) state.notices.splice(index, 1)
  state.notice = state.notices.at(-1)?.text ?? ''
}
export function notify(message: string) {
  const trimmed = message.trim()
  if (!trimmed) return
  state.notice = trimmed
  window.clearTimeout(noticeTimer)
  const existing = state.notices.find(item => item.text === trimmed)
  if (existing) dismissNotice(existing.id)
  const id = ++noticeSeq
  state.notices.push({ id, text: trimmed })
  while (state.notices.length > 3) {
    const oldest = state.notices[0]
    if (oldest) dismissNotice(oldest.id)
  }
  const timer = window.setTimeout(() => dismissNotice(id), 4500)
  noticeTimers.set(id, timer)
  noticeTimer = window.setTimeout(() => {
    if (!state.notices.length) state.notice = ''
  }, 4600)
}
export function navigate(path: string) {
  if (window.location.hash === `#${path}`) return
  // 与链接、前进和后退共用 hashchange 入口，避免在隐私判断前捕获页面。
  window.location.hash = path
}
export function selectSession(id: string) {
  const saved = serverSessionId(id)
  if (saved) { navigate(sessionPath(saved)); return }
  if (listSessionReferences(id).length) { navigate(legacySessionPath(id)); return }
  if (state.sessions.some(item => item.id === id)) {
    state.sessionId = id
    navigate('/workspace')
  }
}
export function createSession() {
  const created: Session = { id: uid('session'), title: '新的会话', messages: [], draft: '', mode: 'auto', attachments: [] }
  state.sessions.unshift(created)
  state.sessionId = created.id
  navigate('/workspace')
}
export function preparePurchasedSupport(skuId: string, model: string, brand?: string) {
  createSession()
  session.value.catalogSkuHint = skuId
  session.value.catalogBrandHint = brand?.trim() || undefined
  session.value.catalogModelHint = model.trim() || undefined
  session.value.title = `${model} · 已购设备服务`
  session.value.draft = '查询已购商品订单的物流和售后资格'
}
export function prepareCatalogManual(skuId: string, model: string, brand?: string) {
  const target = session.value
  if (serverSessionId(target.id) || target.draft || target.attachments.length || activeRun.value || pendingInput.value) return
  target.catalogSkuHint = skuId.trim() || undefined
  target.catalogBrandHint = brand?.trim() || undefined
  target.catalogModelHint = model.trim() || undefined
  if (target.title === '新的会话') target.title = `${model} · 商品手册咨询`
  target.mode = 'knowledge'
}
export async function askKnowledge(question: string) {
  if (!requireRecovered(state.sessionId)) return
  if (serviceCases[session.value.id] || (serverSessionId(session.value.id) && session.value.mode !== 'knowledge')) {
    notify('请新建会话后使用独立知识问答。')
    return
  }
  const text = question.trim()
  if (!text) return
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  // 在当前会话内执行，页面才能直接展示本次结果，不额外新建会话。
  const target = session.value
  if (state.inputs[target.id]) {
    await answerInput(text)
    return
  }
  target.mode = 'knowledge'
  if (!serverSessionId(target.id)) beginCreation(target, text)
  if (target.title === '新的会话') target.title = text.slice(0, 24)
  append(target, 'user', [{ type: 'text', text }])
  await sendKnowledge(target, text)
}
export async function askService(question: string) {
  if (!requireRecovered(state.sessionId)) return
  if (serviceCases[session.value.id]) { notify('当前会话已绑定服务问题，请通过统一服务继续，或新建会话使用独立客服。'); return }
  const text = question.trim()
  if (!text) return
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  session.value.mode = 'service'
  session.value.draft = text
  navigate('/service')
}
export function prepare(mode: Mode, question: string) {
  if (!serverSessionId(session.value.id) && !activeRun.value && !pendingInput.value && !session.value.attachments.length)
    session.value.mode = mode
  session.value.draft = question
}
export function prepareOrderLookup(orderId: string, promptOverride?: string) {
  const id = orderId.trim()
  if (!id) return
  createSession()
  session.value.title = `订单 ${id} · 查询`
  session.value.mode = 'auto'
  session.value.draft = promptOverride?.trim() || `查询订单 ${id} 的物流和售后资格`
}
function append(target: Session, role: MessageRole, blocks: Block[], runId?: string) { target.messages.push({ id: uid('message'), role, blocks, runId }) }
type MessageRole = 'user' | 'assistant'
function textFromMessageBlocks(blocks: unknown[]): string {
  return blocks.map(block => {
    if (!block || typeof block !== 'object' || !('text' in block)) return ''
    const text = (block as { text?: unknown }).text
    return typeof text === 'string' ? text : ''
  }).join('\n').trim()
}

function titleForRun(messages: SessionDetail['messages'], runId: string, fallback: string): string {
  const question = messages.find(item => item.role === 'user' && item.run_id === runId)
  const text = question ? textFromMessageBlocks(question.blocks) : ''
  return text || fallback
}

function recordReadEvent(run: Run, event: StreamEvent) {
  if (!run.sessionId) return
  const controller = sessionReads.get(run.sessionId)
  if (!controller || !ownsRead(run.sessionId, controller)) return
  run.backendRunId ??= event.run_id
  let view = runRenderers.get(run.id)
  if (view && (view.controller !== controller || view.run !== run)) {
    view.renderer.dispose()
    runRenderers.delete(run.id)
    view = undefined
  }
  if (!view) {
    const renderer = createProgressRenderer<Run>(next => {
      if (run.sessionId && ownsRead(run.sessionId, controller)) {
        if (isSettledRun(run.status) && !isSettledRun(next.status)) {
          run.lastEventSequence = Math.max(run.lastEventSequence ?? 0, next.lastEventSequence ?? 0)
          return
        }
        commitRunView(run, next)
      }
    }, controller.signal)
    view = { run, controller, current: { ...run, backendRunId: run.backendRunId ?? event.run_id }, renderer }
    runRenderers.set(run.id, view)
  }
  if (run.status === 'cancelling' && !isSettledRun(view.current.status)) view.current = { ...view.current, status: 'cancelling' }
  view.current = reduceRunEvent({ ...view.current, displayFrozen: run.displayFrozen, cancelControl: run.cancelControl }, event)
  view.renderer.push(view.current, !['progress', 'content.delta', 'block.upsert'].includes(event.type))
}

function flushRunRendering(run: Run): void { runRenderers.get(run.id)?.renderer.flush() }

function commitRunView(run: Run, next: Run): void {
  const value = mergeRunView(run, next)
  Object.assign(run, value)
  const target = state.sessions.find(item => item.id === run.sessionId)
  const reply = target?.messages.find(item => item.role === 'assistant' && item.runId === run.id)
  if (reply) reply.blocks = run.blocks
  if (isFinalRun(run.status) && target && state.runs.includes(run)
    && !state.runs.some(item => item.sessionId === target.id && item.status === 'waiting_input')) delete state.inputs[target.id]
}

// 只在后端已确认交接或放弃后撤下原待办，避免等待新回答期间仍能看到旧选项。
function retireInput(target: Session, status: 'completed' | 'cancelled') {
  const pending = state.inputs[target.id]
  if (!pending?.backend) return
  const waiting = state.runs.find(item => item.sessionId === target.id && item.source === 'backend'
    && item.mode === pending.source && item.status === 'waiting_input')
  if (waiting) {
    commitRunView(waiting, { ...waiting, status, blocks: [], decisionSummary: undefined,
      evidenceAssessment: undefined, evidenceAssessments: undefined,
      note: status === 'completed' ? '补充已交接，原选项已失效。' : '已放弃本次补充。' })
  }
  delete state.inputs[target.id]
}

function discardDeniedContent(localId: string, error: unknown) {
  if (!(error instanceof PlatformApiError) || ![401, 403, 404].includes(error.status)) return
  const target = state.sessions.find(item => item.id === localId)
  if (target) target.messages = []
  delete state.inputs[localId]
  delete serviceCases[localId]
  delete serviceContexts[localId]
  state.runs = state.runs.filter(item => item.sessionId !== localId || item.source === 'demo')
}

function retainStopIntent(run: Run, error: unknown): boolean {
  if (error instanceof PlatformApiError && [401, 403, 404].includes(error.status)) {
    runRenderers.get(run.id)?.renderer.dispose()
    runRenderers.delete(run.id)
    run.blocks = []
    run.readDenied = true
    commitRunView(run, { ...run, blocks: [] })
    if (run.sessionId) discardDeniedContent(run.sessionId, error)
  }
  if (!run.displayFrozen || isFinalRun(run.status)) return false
  run.cancelControl = 'unconfirmed'
  run.note = '已停止本地显示，后端状态尚未确认；可重试停止或重新读取状态。'
  commitRunView(run, { ...run })
  notify(run.note)
  return true
}

function settleUnsentRequest(run: Run, error: unknown): boolean {
  if (!(error instanceof RequestNotSentError) || run.backendRunId || !run.sessionId) return false
  runRenderers.get(run.id)?.renderer.dispose()
  runRenderers.delete(run.id)
  Object.assign(run, { status: 'failed', blocks: [], error: error.message, note: '本次请求未发送，可重新验证后手动提交。' })
  const target = state.sessions.find(item => item.id === run.sessionId)
  const reply = target?.messages.find(item => item.runId === run.id)
  if (reply) reply.blocks = []
  unconfirmed.delete(run.sessionId)
  if (target) {
    if (!target.draft && !state.inputs[target.id]?.backend) target.draft = run.title
    persistDraft(target.id, target.mode, target.draft)
  }
  needsRecovery.delete(run.sessionId)
  sessionRecovery[run.sessionId] = { status: 'ready' }
  notify(error.message)
  return true
}

export function cancelLabel(run: Run): string {
  if (run.cancelControl === 'requesting') return '正在请求停止'
  if (run.cancelControl === 'unconfirmed') return '重试停止'
  return run.status === 'cancelling' || run.cancelControl === 'accepted' ? '正在停止' : '停止生成'
}
function beginCreation(target: Session, question: string) {
  // 在首次发送前保存待核对标记，刷新或断开连接都不会把它当成新草稿重发。
  unconfirmed.add(target.id)
  persistDraft(target.id, target.mode, target.draft || question)
}

export async function send(text?: string, forcedMode?: Mode) {
  if (!requireRecovered(state.sessionId)) return
  if (caseSessionReadOnly.value) { notify('当前服务问题已结束，请新建会话提出新问题。'); return }
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  const target = session.value
  const question = (text ?? target.draft).trim()
  if (!question) return
  if (estimateSessionTokenBudget(target, question).totalTokens > MAX_CHAT_TOKENS) {
    notify('当前会话上下文已超过 36K Token 上限，请精简输入或点击「新建会话」释放容量。')
    return
  }
  if ((target.catalogSkuHint || serviceCases[target.id]?.catalog_sku_hint) && (forcedMode ?? target.mode) !== 'auto') {
    notify('已购设备查询请使用统一服务模式；咨询手册可返回型号资料。'); return
  }
  if (state.inputs[target.id]) { await answerInput(question); return }
  if ((forcedMode ?? target.mode) === 'service') {
    if (serverSessionId(target.id)) notify('当前没有可核实的客服待办。可查看历史，其他咨询请新建会话。')
    else await askService(question)
    return
  }
  const mode = forcedMode ?? target.mode
  if (serviceCases[target.id] && mode !== 'auto') { notify('当前服务问题只能在统一服务模式下继续。'); return }
  const original = listSessionReferences(target.id).find(item => item.sessionId === serverSessionId(target.id))
  if (original && original.mode !== mode) {
    notify('请新建会话后切换模式，当前草稿已保留。')
    return
  }
  if (serverSessionId(target.id)) target.draft = ''
  else beginCreation(target, question)
  if (target.title === '新的会话') target.title = question.slice(0, 24)
  append(target, 'user', [{ type: 'text', text: question }])
  if (mode === 'analytics') {
    await sendAnalytics(target, question)
    return
  }
  if (mode === 'knowledge') {
    await sendKnowledge(target, question)
    return
  }
  if (mode === 'auto') {
    if (serviceCases[target.id] || target.catalogSkuHint) await sendUnified(target, question)
    else await sendAuto(target, question)
    return
  }
}

const knowledgeClients = new Map<string, AnalyticsClient>()
const analyticsClients = new Map<string, AnalyticsClient>()
const autoClients = new Map<string, AnalyticsClient>()
const sessionReads = new Map<string, AbortController>()
const cancellationRequests = new Set<string>()
const runRenderers = new Map<string, { run: Run; controller: AbortController; current: Run;
  renderer: ReturnType<typeof createProgressRenderer<Run>> }>()
const readSettlements = new Map<string, { controller: AbortController; done: Promise<void>; finish: () => void }>()
const needsRecovery = new Set<string>()
onAccessInvalidated(() => {
  for (const key of sessionReads.keys()) stopSessionRead(key)
  bindings.clear()
  draftsLoaded = false
  needsRecovery.clear()
  unconfirmed.clear()
  for (const clients of [knowledgeClients, analyticsClients, autoClients]) clients.clear()
  for (const item of state.sessions) unifiedClient.unbind(item.id)
  for (const map of [state.inputs, state.businesses, serviceCases, serviceContexts, caseCommandPending,
    sessionRecovery, messageCursors, sessionReadBusy]) {
    for (const id of Object.keys(map)) delete map[id]
  }
  state.runs = []
  state.documents = []
  const blank: Session = { id: uid('session'), title: '新的会话', mode: 'auto', messages: [], draft: '', attachments: [] }
  state.sessions = [blank]
  state.sessionId = blank.id
  state.notices = []
  state.notice = ''
})

function rememberReference(localId: string, mode: Mode, sessionId: string, runId?: string, caseId?: string) {
  const target = state.sessions.find(item => item.id === localId)
  if (!target || (serverSessionId(localId) && serverSessionId(localId) !== sessionId)) return
  const prior = listSessionReferences(localId).find(item => item.mode === mode && item.sessionId === sessionId)
  saveSessionReference({ ...prior, localId, mode, sessionId,
    ...(runId ? { runId } : {}), ...(caseId ? { caseId } : {}) })
  bindings.set(localId, sessionId)
  if (unconfirmed.delete(localId)) persistDraft(localId, mode, target.draft)
  sessionRevision.value++
  if (localId === state.sessionId && /^#\/(workspace|analytics|knowledge|service)(?:\?|$)/.test(window.location.hash)) {
    navigate(sessionPath(sessionId))
  }
  if (runId) {
    const tracked = state.runs.find(item => item.sessionId === localId && item.mode === mode && item.source === 'backend'
      && !item.backendRunId && !isSettledRun(item.status))
    if (tracked) {
      if (state.inputs[localId]?.backend) {
        const index = target.messages.findIndex(message => message.runId === tracked.id)
        if (index >= 0) target.messages.splice(index, 0, { id: uid('message'), role: 'user',
          blocks: [{ type: 'text', text: '已提交补充信息或选择。' }] })
      }
      retireInput(target, 'completed')
      tracked.backendRunId = runId
      if (target.draft.trim() === tracked.title) {
        target.draft = ''
        persistDraft(localId, mode, '')
      }
      if (tracked.displayFrozen) void cancelRun(tracked)
    }
  }
}

function readClient(localId: string, mode: 'analytics' | 'knowledge' | 'auto'): AnalyticsClient {
  const clients = mode === 'knowledge' ? knowledgeClients : mode === 'analytics' ? analyticsClients : autoClients
  let client = clients.get(localId)
  if (!client) {
    const saved = listSessionReferences(localId).find(item => item.mode === mode)
    client = new AnalyticsClient(resolveBaseUrl(), saved?.sessionId, {
      onReference: (sessionId, runId) => rememberReference(localId, mode, sessionId, runId),
    })
    clients.set(localId, client)
  }
  return client
}

function beginRead(localId: string): AbortController {
  sessionReads.get(localId)?.abort()
  const controller = new AbortController()
  sessionReads.set(localId, controller)
  sessionReadBusy[localId] = true
  let finish!: () => void
  const done = new Promise<void>(resolve => { finish = resolve })
  readSettlements.set(localId, { controller, done, finish })
  return controller
}

function ownsRead(localId: string, controller: AbortController): boolean {
  return !controller.signal.aborted && sessionReads.get(localId) === controller && state.sessionId === localId
}

function finishRead(localId: string, controller: AbortController): void {
  for (const [runId, view] of runRenderers) {
    if (view.controller !== controller) continue
    view.renderer.flush()
    view.renderer.dispose()
    runRenderers.delete(runId)
  }
  if (sessionReads.get(localId) === controller) {
    sessionReads.delete(localId)
    sessionRevision.value++
    delete sessionReadBusy[localId]
  }
  const settlement = readSettlements.get(localId)
  if (settlement?.controller === controller) {
    settlement.finish()
    readSettlements.delete(localId)
  }
}

function requireRecovered(localId: string): boolean {
  if (!unconfirmed.has(localId) && !needsRecovery.has(localId) && !sessionReads.has(localId) && sessionRecovery[localId]?.status !== 'error') return true
  notify('请先读取服务端会话状态，避免重复提交尚未确认的任务。')
  return false
}

export function stopSessionRead(localId: string = state.sessionId): void {
  const controller = sessionReads.get(localId)
  if (!controller) return
  controller.abort()
  for (const [runId, view] of runRenderers) {
    if (view.controller !== controller) continue
    view.renderer.dispose()
    runRenderers.delete(runId)
  }
  sessionReads.delete(localId)
  delete sessionReadBusy[localId]
  needsRecovery.add(localId)
}

watch(() => state.sessionId, (_current, previous) => {
  if (!sessionReads.has(previous)) return
  stopSessionRead(previous)
  sessionRecovery[previous] = { status: 'error', message: '读取已停止，切回后将核对服务端状态。' }
}, { flush: 'sync' })

function applyUnified(target: Session, tracked: Run, result: UnifiedResult & { runId: string; status: RunStatus }) {
  flushRunRendering(tracked)
  serviceCases[target.id] = result.service_case
  serviceContexts[target.id] = result.service_context
  commitRunView(tracked, { ...tracked, status: result.status, backendRunId: result.runId, blocks: result.blocks, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
  const reply = target.messages.find(message => message.runId === tracked.id)
  if (reply) reply.blocks = tracked.blocks
  if (result.interaction && result.status === 'waiting_input' && !tracked.displayFrozen) {
    state.inputs[target.id] = { id: result.interaction.interaction_id, version: result.interaction.interaction_version, question: result.interaction.question, source: 'auto', backend: true }
  } else delete state.inputs[target.id]
}

async function sendUnified(target: Session, question: string, input?: PendingInput) {
  delete serviceContexts[target.id]
  const controller = beginRead(target.id)
  const run: Run = { id: uid('run'), sessionId: target.id, title: question, mode: 'auto', status: 'queued', createdAt: now(), source: 'backend', steps: [], blocks: [] }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], tracked.id)
  if (!serverSessionId(target.id)) navigate('/workspace')
  const onEvent = (event: import('./services/api').StreamEvent) => {
    if (ownsRead(target.id, controller)) recordReadEvent(tracked, event)
  }
  try {
    const current = serviceCases[target.id]
    const options = { signal: controller.signal,
      onReference: (sessionId: string, runId?: string, caseId?: string) => rememberReference(target.id, 'auto', sessionId, runId, caseId) }
    const result = input && current
      ? await unifiedClient.input(current, input.id, input.version, question, onEvent, options)
      : await unifiedClient.run(target.id, question, onEvent, options, target.catalogSkuHint)
    if (!ownsRead(target.id, controller)) return
    applyUnified(target, tracked, result)
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    if ((input || tracked.backendRunId) && error instanceof PlatformApiError && ['STALE_INPUT', 'STALE_CASE', 'STALE_ACTION'].includes(error.code)) {
      tracked.status = 'interrupted'
      notify('原交互已变化，请核对更新后的会话。')
      finishRead(target.id, controller)
      await restoreSession(target.id, true)
      return
    }
    if (settleUnsentRequest(tracked, error)) return
    if (retainStopIntent(tracked, error)) return
    flushRunRendering(tracked)
    if (!isSettledRun(tracked.status)) tracked.status = 'interrupted'
    tracked.error = error instanceof Error ? error.message : '统一服务请求失败，请刷新核对。'
    notify(tracked.error)
    if (!serverSessionId(target.id)) {
      if (!target.draft) target.draft = question
      tracked.error = creationNotice
    }
    needsRecovery.add(target.id)
    sessionRecovery[target.id] = { status: 'error', message: tracked.error }
  } finally {
    finishRead(target.id, controller)
  }
}

async function sendAuto(target: Session, question: string, input?: PendingInput) {
  const controller = beginRead(target.id)
  const localRunId = uid('run')
  const run: Run = { id: localRunId, sessionId: target.id, title: question, mode: 'auto', status: 'queued',
    createdAt: now(), source: 'backend', steps: [], blocks: [] }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], localRunId)
  if (!serverSessionId(target.id)) navigate('/workspace')
  try {
    const client = readClient(target.id, 'auto')
    const receive = (event: StreamEvent) => { if (ownsRead(target.id, controller)) recordReadEvent(tracked, event) }
    const result = input
      ? await client.resume(input.id, input.version, question, receive, controller.signal, 'auto')
      : await client.run(question, receive, controller.signal, 'auto')
    if (!ownsRead(target.id, controller)) return
    flushRunRendering(tracked)
    commitRunView(tracked, { ...tracked, backendRunId: result.runId, steps: result.steps, status: result.status,
      blocks: result.blocks, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
    if (result.error) tracked.error = result.error
    const reply = target.messages.find(item => item.runId === localRunId)
    if (reply) reply.blocks = tracked.blocks
    if (result.interaction && result.status === 'waiting_input' && !tracked.displayFrozen) {
      state.inputs[target.id] = { id: result.interaction.interaction_id, version: result.interaction.interaction_version,
        question: result.interaction.question, source: 'auto', backend: true }
    } else if (state.inputs[target.id]?.backend) delete state.inputs[target.id]
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    if ((input || tracked.backendRunId) && error instanceof PlatformApiError && ['STALE_INPUT', 'STALE_CASE', 'STALE_ACTION'].includes(error.code)) {
      tracked.status = 'interrupted'
      notify('原交互已变化，请核对更新后的会话。')
      finishRead(target.id, controller)
      await restoreSession(target.id, true)
      return
    }
    if (settleUnsentRequest(tracked, error)) return
    if (retainStopIntent(tracked, error)) return
    flushRunRendering(tracked)
    if (!isSettledRun(tracked.status)) tracked.status = 'interrupted'
    tracked.error = error instanceof Error ? error.message : '无法读取统一工作台任务，请核对服务端状态。'
    notify(tracked.error)
    if (!serverSessionId(target.id)) {
      if (!target.draft) target.draft = question
      tracked.error = creationNotice
    }
    needsRecovery.add(target.id)
    sessionRecovery[target.id] = { status: 'error', message: tracked.error }
  } finally {
    finishRead(target.id, controller)
  }
}

export async function updateCase(operation: 'confirm-resolution' | 'close', expected?: ServiceCase) {
  const localId = session.value.id
  if (!requireRecovered(localId)) return
  const current = serviceCases[localId]
  if (!current || caseActionsLocked.value) return
  if (expected && (expected.case_id !== current.case_id || expected.session_id !== current.session_id
    || expected.version !== current.version || expected.answer_run_id !== current.answer_run_id || expected.status !== current.status)) {
    notify('问题状态已更新，请重新核对后操作。'); return
  }
  caseCommandPending[localId] = operation
  const controller = beginRead(localId)
  try {
    const result = await unifiedClient.command(current, operation, controller.signal)
    const waiting = operation === 'close' ? state.runs.find(run => run.sessionId === localId
      && run.mode === 'auto' && run.source === 'backend' && run.status === 'waiting_input'
      && (run.backendRunId ?? run.id) === current.pending_input?.target_run_id) : undefined
    const snapshot = waiting ? await platformApi.getRun(waiting.backendRunId ?? waiting.id, controller.signal) : null
    if (!ownsRead(localId, controller)) return
    if (waiting && snapshot) {
      if (snapshot.session_id !== current.session_id || snapshot.status !== 'cancelled') throw new Error('关闭后的任务响应与当前会话不匹配，请重新读取状态。')
      commitRunView(waiting, reduceRunSnapshot(waiting, snapshot))
    }
    serviceCases[localId] = result
    delete serviceContexts[localId]
    if (operation === 'close') delete state.inputs[localId]
    sessionRevision.value++
  } catch (error) {
    if (!ownsRead(localId, controller)) return
    needsRecovery.add(localId)
    discardDeniedContent(localId, error)
    sessionRecovery[localId] = { status: 'error', message: error instanceof Error ? error.message : '服务状态更新结果待核对。' }
    notify(sessionRecovery[localId]!.message!)
  } finally { delete caseCommandPending[localId]; finishRead(localId, controller) }
}

export function forgetServerSession(id: string) {
  const locals = new Set([...bindings].filter(([, value]) => value === id).map(([key]) => key))
  for (const ref of listSessionReferences().filter(item => item.sessionId === id)) {
    removeSessionReference(ref.localId, ref.mode)
    if (!listSessionReferences(ref.localId).length) locals.add(ref.localId)
  }
  for (const localId of locals) {
    stopSessionRead(localId)
    bindings.delete(localId)
    needsRecovery.delete(localId)
    unconfirmed.delete(localId)
    delete caseCommandPending[localId]
    unifiedClient.unbind(localId)
    for (const clients of [knowledgeClients, analyticsClients, autoClients]) clients.delete(localId)
    delete serviceCases[localId]
    delete serviceContexts[localId]
    delete sessionRecovery[localId]
    delete messageCursors[localId]
    delete state.inputs[localId]
    delete state.businesses[localId]
    storeDraft(localId, 'auto', '')
  }
  state.runs = state.runs.filter(run => !run.sessionId || !locals.has(run.sessionId))
  if (locals.has(state.sessionId)) {
    const empty = state.sessions.find(item => !locals.has(item.id) && !bindings.has(item.id)
      && !item.draft && !item.attachments.length && !item.messages.length && !item.catalogSkuHint)
    if (!empty) state.sessions.push({ id: uid('session'), title: '新的会话', messages: [], draft: '', mode: 'auto', attachments: [] })
    state.sessionId = empty?.id ?? state.sessions.at(-1)!.id
    navigate('/workspace?history=1')
  }
  state.sessions = state.sessions.filter(item => !locals.has(item.id))
  sessionRevision.value++
  window.dispatchEvent(new CustomEvent('zhanggui:session-hidden', { detail: id }))
}

export async function openServerSession(id: string, signal: AbortSignal, runId?: string) {
  if (!sessionIdentifier.test(id)) throw new Error('会话地址无效。')
  if (bindings.get(state.sessionId) === id && sessionReads.has(state.sessionId)) {
    if (runId) throw new Error('任务与商品会话不匹配。')
    return
  }
  const detail = await platformApi.getSession(id, signal)
  signal.throwIfAborted()
  if (detail.session_id !== id || !Object.hasOwn(modeLabels, detail.mode)) throw new Error('会话信息不匹配。')
  if (detail.catalog_thread) {
    const { requestCatalogThread } = await import('./features/catalog/copilot-store')
    signal.throwIfAborted()
    if (detail.case_id || detail.mode !== 'auto') throw new Error('商品会话归属不明。')
    requestCatalogThread({ sessionId: id, runId })
    navigate('/catalog')
    return
  }
  if (runId) throw new Error('任务与商品会话不匹配。')
  const saved = listSessionReferences().find(ref => ref.sessionId === id && ref.mode === detail.mode
    && listSessionReferences(ref.localId).length === 1)
  const localId = [...bindings].find(([, value]) => value === id)?.[0] ?? saved?.localId ?? uid('session')
  if (!state.sessions.some(item => item.id === localId)) {
    state.sessions.unshift({ id: localId, title: detail.title || '历史会话', mode: detail.mode,
      messages: [], draft: '', attachments: [] })
  }
  bindings.set(localId, id)
  saveSessionReference({ localId, mode: detail.mode, sessionId: id, caseId: detail.case_id, runId: detail.latest_run?.run_id })
  state.sessionId = localId
  needsRecovery.add(localId)
  sessionRecovery[localId] = { status: 'loading' }
  void restoreSession(localId, true, detail)
}

// 历史消息可能没有常驻 Run。只从这条服务端消息绑定原任务，不采用块中携带的其他任务。
function restoredBlocks(item: { blocks: unknown; run_id?: string | null }): Block[] {
  return normalizeResultBlocks(item.blocks).map(block => block.type === 'citation'
    ? { ...block, citation: { ...block.citation, originRunId: item.run_id ?? undefined } }
    : block)
}

export async function earlierMessages(signal: AbortSignal) {
  const current = session.value
  const id = bindings.get(current.id)
  const cursor = messageCursors[current.id]
  if (!id || !cursor) return
  const page = await platformApi.listSessionMessages(id, new URLSearchParams({ cursor }), signal)
  if (signal.aborted || current !== session.value || cursor !== messageCursors[current.id]) return
  const seen = new Set(current.messages.map(item => item.id))
  current.messages.unshift(...page.items.filter(item => {
    if (seen.has(item.id) || !['user', 'assistant'].includes(item.role)) return false
    seen.add(item.id)
    return true
  })
  .map(item => ({ id: item.id, role: item.role as MessageRole,
    blocks: restoredBlocks(item).filter(block => block.type !== 'options'), runId: item.run_id ?? undefined })))
  messageCursors[current.id] = page.next_cursor
}

export async function restoreUnifiedCase() {
  const caseId = unifiedClient.lastCaseId()
  if (!caseId) { notify('当前浏览器没有可恢复的服务问题。'); return }
  const saved = listSessionReferences().find(item => item.caseId === caseId)
  if (saved) {
    navigate(sessionPath(saved.sessionId))
    return
  }
  const localId = 'case-' + caseId
  if (!state.sessions.some(item => item.id === localId)) state.sessions.unshift({ id: localId, title: '待恢复的服务问题', mode: 'auto', draft: '', attachments: [], messages: [] })
  state.sessionId = localId
  navigate('/workspace')
  const controller = beginRead(localId)
  sessionRecovery[localId] = { status: 'loading' }
  try {
    await unifiedClient.restore(caseId, { signal: controller.signal,
      onReference: (sessionId, runId, restoredCaseId) => rememberReference(localId, 'auto', sessionId, runId, restoredCaseId) }, localId)
    if (!ownsRead(localId, controller)) return
    try { localStorage.removeItem(scopedStorageKey('zhanggui-last-service-case')) } catch {}
    needsRecovery.add(localId)
  } catch (error) {
    if (!ownsRead(localId, controller)) return
    if (error instanceof PlatformApiError && error.status === 404) {
      try { localStorage.removeItem(scopedStorageKey('zhanggui-last-service-case')) } catch {}
    }
    sessionRecovery[localId] = { status: 'error', message: recoveryMessage(error) }
    return
  } finally { finishRead(localId, controller) }
  await restoreSession(localId, true)
}

function recoveryMessage(error: unknown): string {
  if (error instanceof PlatformApiError && error.status === 403) return '无权读取此会话，请核对当前访问身份；未重新提交任务。'
  if (error instanceof PlatformApiError && error.status === 404) return '服务端记录不存在或当前身份不可见，该恢复引用已移除。'
  return error instanceof Error ? error.message : '无法读取服务端状态，请检查连接后重试恢复。'
}

export async function restoreSession(localId: string = state.sessionId, force = false, known?: SessionDetail): Promise<void> {
  if (state.sessionId !== localId || sessionReads.has(localId)) return
  if (!force && !needsRecovery.has(localId)) return
  const pendingRead = readSettlements.get(localId)
  if (pendingRead) {
    sessionRecovery[localId] = { status: 'loading' }
    await pendingRead.done
    if (state.sessionId !== localId || sessionReads.has(localId)) return
  }
  const target = state.sessions.find(item => item.id === localId)
  const selected = bindings.get(localId)
  const references = listSessionReferences(localId).filter(ref => !selected || ref.sessionId === selected)
  if (references.length > 1) {
    navigate(legacySessionPath(localId))
    return
  }
  if (!target) return
  if (!references.length) {
    if (force) {
      sessionRecovery[localId] = { status: 'error', message: '尚未确认会话是否创建。请从历史记录核对，原问题不会自动重发。' }
      sessionRevision.value++
    }
    return
  }
  const controller = beginRead(localId)
  sessionRecovery[localId] = { status: 'loading' }
  target.messages = []
  delete state.inputs[localId]
  delete serviceCases[localId]
  delete serviceContexts[localId]
  state.runs = state.runs.filter(item => item.sessionId !== localId || item.source === 'demo')
  const messageTimes = new Map<string, string>()
  let reading: SessionReference | undefined
  try {
    for (const reference of references) {
      reading = reference
      const detail = known ?? await platformApi.getSession(reference.sessionId, controller.signal)
      if (detail.session_id !== reference.sessionId || detail.mode !== reference.mode || detail.catalog_thread)
        throw new Error('无法核实原会话类型，请从历史重新选择。')
      if (!ownsRead(localId, controller)) return
      bindings.set(localId, detail.session_id)
      messageCursors[localId] = detail.next_cursor ?? null
      const pending = detail.pending_input
      if (pending && !pending.target_run_id) throw new Error('当前交互缺少原任务，请重新读取会话。')
      const runId = pending?.target_run_id ?? detail.latest_run?.run_id
      const caseId = reference.mode === 'auto' ? detail.case_id : undefined
      const [snapshot, caseValue] = await Promise.all([
        runId ? readRunState(platformApi, runId, controller.signal, detail.session_id) : Promise.resolve(null),
        caseId ? platformApi.getCase(caseId, controller.signal) : Promise.resolve(null),
      ])
      if (snapshot && (snapshot.mode !== reference.mode || snapshot.origin !== 'workspace')) throw new Error('任务模式与恢复引用不匹配。')
      if (pending && snapshot?.status !== 'waiting_input') throw new Error('原交互已处理，请重读会话核对后续任务。')
      const current = caseId ? readServiceCase(caseValue, caseId, detail.session_id) : null
      if (current && current.session_id !== detail.session_id) throw new Error('服务问题与会话不匹配。')
      if (!ownsRead(localId, controller)) return
      saveSessionReference({ localId, mode: reference.mode, sessionId: detail.session_id,
        ...(runId ? { runId } : {}), ...(caseId ? { caseId } : {}) })
      const knownMessages = new Set(target.messages.map(item => item.id))
      for (const item of detail.messages) messageTimes.set(item.id, item.created_at)
      target.messages.push(...detail.messages.filter(item => (item.role === 'user' || item.role === 'assistant') && !knownMessages.has(item.id))
      .map(item => ({ id: item.id, role: item.role as MessageRole, runId: item.run_id ?? undefined,
        blocks: restoredBlocks(item).filter(block => block.type !== 'options'
          || (snapshot?.status === 'waiting_input' && item.run_id === snapshot.run_id && block.target.kind === 'input'
            && block.target.interactionId === pending?.id && block.target.interactionVersion === pending?.version)) })))
      target.messages.sort((first, second) => (messageTimes.get(first.id) ?? '').localeCompare(messageTimes.get(second.id) ?? ''))
      target.mode = reference.mode
      target.title = detail.title === '新会话' ? `已恢复的${modeLabels[reference.mode]}会话` : detail.title ?? `已恢复的${modeLabels[reference.mode]}会话`
      if (current) serviceCases[localId] = current
      if (reference.mode === 'auto') unifiedClient.bind(localId, detail.session_id, current?.case_id)
      if (reference.mode === 'analytics' || reference.mode === 'knowledge' || reference.mode === 'auto') {
        const clients = reference.mode === 'knowledge' ? knowledgeClients : reference.mode === 'analytics' ? analyticsClients : autoClients
        clients.delete(localId)
        readClient(localId, reference.mode)
      }
      if (!snapshot) {
        if (current?.status === 'waiting_input') throw new Error('当前澄清问题缺少可核对的任务记录，请重新读取状态。')
        continue
      }
      if (current && snapshot.status === 'completed') serviceContexts[localId] = readServiceContext(snapshot.result, current, snapshot.run_id)
      const tracked = reactive(reduceRunSnapshot({ ...createEventRun(snapshot, reference.mode), sessionId: localId,
        title: snapshot.title || titleForRun(detail.messages, snapshot.run_id, target.title), createdAt: snapshot.created_at ?? '已恢复记录' }, snapshot))
      state.runs.unshift(tracked)
      const verified = readWorkspaceInput(detail, snapshot)
      if (snapshot.status === 'waiting_input' && reference.mode !== 'service' && !verified)
        throw new Error('待补充内容已变化，请重新读取原会话。')
      const caseInteraction = current && snapshot.status === 'waiting_input' ? readCaseInteraction(snapshot.result, current, snapshot.run_id) : undefined
      if (current?.status === 'waiting_input' && !caseInteraction) {
        throw new Error('当前服务问题与澄清记录不同步，请重新读取状态。')
      }
      if (verified && current && !caseInteraction) throw new Error('原客服问题已变化，请重新读取。')
      if (verified) state.inputs[localId] = verified
      if (snapshot.status === 'waiting_input' && reference.mode === 'service') {
        const reply = target.messages.find(item => item.runId === snapshot.run_id && item.role === 'assistant')
        const blocks: Block[] = tracked.blocks.filter(block => block.type !== 'options')
        if (verified?.service) {
          const actions = verified.service.options
          if (actions.length) blocks.push({ type: 'options', prompt: verified.question, options: actions,
            target: { kind: 'input', interactionId: verified.id, interactionVersion: verified.version } })
          else if (!blocks.length) blocks.push({ type: 'text', text: verified.question })
        } else {
          blocks.push({ type: 'text', text: '无法核实原客服选项或版本，当前仅供查看，请重新读取原会话。' })
        }
        tracked.blocks = blocks
        if (reply) reply.blocks = blocks
        else append(target, 'assistant', blocks, tracked.id)
      }
      if (!isSettledRun(tracked.status)) {
        const assistant = target.messages.find(item => item.runId === tracked.id && item.role === 'assistant')
        if (!assistant) append(target, 'assistant', tracked.blocks, tracked.id)
        const receive = (event: StreamEvent) => { if (ownsRead(localId, controller)) recordReadEvent(tracked, event) }
        sessionRecovery[localId] = { status: 'ready' }
        if (reference.mode === 'service') {
          await observeRun(platformApi, snapshot, 'service', { parent: detail.session_id, signal: controller.signal,
            apply(run) {
              if (!ownsRead(localId, controller)) return
              commitRunView(tracked, { ...run, sessionId: localId, title: tracked.title, createdAt: tracked.createdAt })
              const reply = target.messages.find(item => item.runId === tracked.id && item.role === 'assistant')
              if (reply) reply.blocks = tracked.blocks
            },
          })
          if (!ownsRead(localId, controller)) return
          finishRead(localId, controller)
          return restoreSession(localId, true)
        } else if (reference.mode === 'auto' && caseId) {
          const result = await unifiedClient.resume(snapshot, caseId, receive, controller.signal)
          if (!ownsRead(localId, controller)) return
          applyUnified(target, tracked, result)
        } else if (reference.mode === 'auto') {
          const result = await readClient(localId, 'auto').resumeRun(snapshot, receive, controller.signal, 'auto')
          if (!ownsRead(localId, controller)) return
          flushRunRendering(tracked)
          commitRunView(tracked, { ...tracked, status: result.status, blocks: result.blocks, steps: result.steps,
            error: result.error, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
          const reply = target.messages.find(item => item.runId === tracked.id && item.role === 'assistant')
          if (reply) reply.blocks = tracked.blocks
          if (result.status === 'waiting_input' && result.interaction && !tracked.displayFrozen) state.inputs[localId] = {
            id: result.interaction.interaction_id, version: result.interaction.interaction_version,
            question: result.interaction.question, source: 'auto', backend: true,
          }
        } else {
          const result = await readClient(localId, reference.mode).resumeRun(snapshot, receive, controller.signal, reference.mode)
          if (!ownsRead(localId, controller)) return
          flushRunRendering(tracked)
          commitRunView(tracked, { ...tracked, status: result.status, blocks: result.blocks, steps: result.steps, error: result.error, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
          const reply = target.messages.find(item => item.runId === tracked.id && item.role === 'assistant')
          if (reply) reply.blocks = tracked.blocks
          if (result.status === 'waiting_input' && result.interaction && !tracked.displayFrozen) state.inputs[localId] = {
            id: result.interaction.interaction_id, version: result.interaction.interaction_version,
            question: result.interaction.question, source: reference.mode, backend: true,
          }
        }
      }
    }
    if (ownsRead(localId, controller)) {
      needsRecovery.delete(localId)
      sessionRecovery[localId] = { status: 'ready' }
    }
  } catch (error) {
    if (!ownsRead(localId, controller)) return
    if (error instanceof PlatformApiError && error.status === 404 && reading && !known && !bindings.has(localId)) {
      removeSessionReference(localId, reading.mode)
      if (reading.mode === 'knowledge') knowledgeClients.delete(localId)
      if (reading.mode === 'analytics') analyticsClients.delete(localId)
      if (reading.mode === 'auto') { unifiedClient.unbind(localId); autoClients.delete(localId) }
    }
    needsRecovery.add(localId)
    target.messages = []
    delete state.inputs[localId]
    delete serviceCases[localId]
    delete serviceContexts[localId]
    state.runs = state.runs.filter(item => item.sessionId !== localId || item.source === 'demo')
    sessionRecovery[localId] = { status: 'error', message: recoveryMessage(error) }
  } finally { finishRead(localId, controller) }
}

async function sendAnalytics(target: Session, question: string) {
  const controller = beginRead(target.id)
  const localRunId = uid('run')
  const run: Run = {
    id: localRunId, sessionId: target.id, title: question, mode: 'analytics',
    status: 'queued', createdAt: now(), steps: [], blocks: [], source: 'backend',
  }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], localRunId)
  if (!serverSessionId(target.id)) navigate('/workspace')
  try {
    const result = await readClient(target.id, 'analytics').run(question, event => {
      if (ownsRead(target.id, controller)) recordReadEvent(tracked, event)
    }, controller.signal)
    if (!ownsRead(target.id, controller)) return
    flushRunRendering(tracked)
    // 保留本地 run id 作为消息关联键，真实 run_id 单独记录，避免消息断链。
    commitRunView(tracked, { ...tracked, backendRunId: result.runId, steps: result.steps, status: result.status, blocks: result.blocks, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
    if (result.error) tracked.error = result.error
    const reply = target.messages.find(item => item.runId === localRunId)
    if (reply) reply.blocks = tracked.blocks
    target.attachments = []
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    if (settleUnsentRequest(tracked, error)) return
    if (retainStopIntent(tracked, error)) return
    flushRunRendering(tracked)
    if (!isSettledRun(tracked.status)) tracked.status = 'interrupted'
    tracked.error = controller.signal.aborted ? '读取已停止，任务可能仍在服务端执行。' : error instanceof Error ? error.message : '无法读取问数任务，请核对服务端状态。'
    notify(tracked.error)
    if (!serverSessionId(target.id)) {
      if (!target.draft) target.draft = question
      tracked.error = creationNotice
    }
    needsRecovery.add(target.id)
    sessionRecovery[target.id] = { status: 'error', message: tracked.error }
  } finally {
    finishRead(target.id, controller)
  }
}

async function sendKnowledge(target: Session, question: string, input?: PendingInput, mode: 'knowledge' | 'analytics' = 'knowledge') {
  const controller = beginRead(target.id)
  const localRunId = uid('run')
  const run: Run = {
    id: localRunId, sessionId: target.id, title: question, mode,
    status: 'queued', createdAt: now(), steps: [], blocks: [], source: 'backend',
  }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], localRunId)
  if (!serverSessionId(target.id)) navigate('/workspace')
  try {
    const client = readClient(target.id, mode)
    const receive = (event: StreamEvent) => { if (ownsRead(target.id, controller)) recordReadEvent(tracked, event) }
    const result = input
      ? await client.resume(input.id, input.version, question, receive, controller.signal, mode)
      : await client.run(question, receive, controller.signal, mode)
    if (!ownsRead(target.id, controller)) return
    flushRunRendering(tracked)
    commitRunView(tracked, { ...tracked, backendRunId: result.runId, steps: result.steps, status: result.status, blocks: result.blocks, decisionSummary: result.decisionSummary, evidenceAssessment: result.evidenceAssessment, evidenceAssessments: result.evidenceAssessments })
    if (result.error) tracked.error = result.error
    const reply = target.messages.find(item => item.runId === localRunId)
    if (reply) reply.blocks = tracked.blocks
    if (result.interaction && result.status === 'waiting_input' && !tracked.displayFrozen) {
      state.inputs[target.id] = { id: result.interaction.interaction_id, version: result.interaction.interaction_version,
        question: result.interaction.question, source: mode, backend: true }
    } else if (state.inputs[target.id]?.backend) delete state.inputs[target.id]
    target.attachments = []
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    if ((input || tracked.backendRunId) && error instanceof PlatformApiError && ['STALE_INPUT', 'STALE_CASE', 'STALE_ACTION'].includes(error.code)) {
      tracked.status = 'interrupted'
      notify('原交互已变化，请核对更新后的会话。')
      finishRead(target.id, controller)
      await restoreSession(target.id, true)
      return
    }
    if (settleUnsentRequest(tracked, error)) return
    if (retainStopIntent(tracked, error)) return
    flushRunRendering(tracked)
    if (!isSettledRun(tracked.status)) tracked.status = 'interrupted'
    tracked.error = controller.signal.aborted ? '读取已停止，任务可能仍在服务端执行。' : error instanceof Error ? error.message : '无法读取查询任务，请核对服务端状态。'
    notify(tracked.error)
    if (!serverSessionId(target.id)) {
      if (!target.draft) target.draft = question
      tracked.error = creationNotice
    }
    needsRecovery.add(target.id)
    sessionRecovery[target.id] = { status: 'error', message: tracked.error }
  } finally {
    finishRead(target.id, controller)
  }
}

export async function cancelRun(run: Run) {
  if (!['queued', 'running', 'cancelling'].includes(run.status)) {
    notify(`任务当前为“${statusLabels[run.status]}”，不能将其改写为已取消。`)
    return
  }
  if (run.source === 'demo') { run.status = 'cancelled'; notify('演示任务已取消，未请求服务端。'); return }
  if (run.cancelControl === 'requesting' && run.backendRunId && cancellationRequests.has(run.backendRunId)) return
  const started = performance.now()
  Object.assign(run, freezeRun(run))
  runRenderers.get(run.id)?.renderer.dispose()
  runRenderers.delete(run.id)
  if (import.meta.env.VITE_PERFORMANCE_LOGS === 'true') console.info('latency.cancel.freeze', {
    run_id: run.backendRunId ?? run.id, frontend_freeze_ms: performance.now() - started })
  const backendRunId = run.backendRunId
  if (!backendRunId) { run.cancelControl = 'unconfirmed'; notify('已停止本地显示，取得任务编号后将请求后端停止。'); return }
  if (cancellationRequests.has(backendRunId)) return
  cancellationRequests.add(backendRunId)
  const control = new AbortController()
  const signal = AbortSignal.any([control.signal, AbortSignal.timeout(15_000)])
  try {
    const receipt = await platformApi.cancelRun(backendRunId, signal)
    if (import.meta.env.VITE_PERFORMANCE_LOGS === 'true') console.info('latency.cancel.ack', {
      run_id: backendRunId, ack_ms: performance.now() - started })
    if (!state.runs.includes(run)) return
    if (receipt.run_id !== backendRunId) throw new Error('取消回执与当前任务不一致。')
    if (!isFinalRun(run.status)) run.cancelControl = 'accepted'
    const parent = run.sessionId ? serverSessionId(run.sessionId) : undefined
    let snapshot = await readRunState(platformApi, backendRunId, signal, parent)
    if (!state.runs.includes(run)) return
    // SSE 可能先于 Worker 落库结束；有界补读，避免界面停在“取消处理中”。
    for (let attempt = 0; attempt < 8 && ['queued', 'running', 'cancelling'].includes(snapshot.status); attempt += 1) {
      commitRunView(run, reduceRunSnapshot(run, snapshot))
      await pause(700)
      signal.throwIfAborted()
      snapshot = await readRunState(platformApi, backendRunId, signal, parent)
      if (!state.runs.includes(run)) return
    }
    if (['queued', 'running', 'cancelling', 'cancelled', 'completed', 'failed', 'interrupted'].includes(snapshot.status)) {
      commitRunView(run, reduceRunSnapshot(run, snapshot))
      if (!isFinalRun(run.status)) {
        run.cancelControl = 'unconfirmed'
        run.note = '已停止本地显示，后端取消尚未确认；可重试停止或重新读取状态。'
      } else run.note = run.status === 'completed' ? '任务在取消生效前已完成。' : '任务已停止或结束。'
    }
  } catch (error) {
    if (!state.runs.includes(run)) return
    if (error instanceof PlatformApiError && [401, 403, 404].includes(error.status)) {
      run.blocks = []
      run.readDenied = true
      commitRunView(run, { ...run, blocks: [] })
    }
    if (!isFinalRun(run.status)) {
      run.cancelControl = 'unconfirmed'
      run.note = '已停止本地显示，后端取消尚未确认；可重试停止。'
      if (state.sessionId === run.sessionId) notify(run.note)
    }
  } finally {
    cancellationRequests.delete(backendRunId)
    control.abort()
    if (import.meta.env.VITE_PERFORMANCE_LOGS === 'true') console.info('latency.cancel', { run_id: backendRunId, duration_ms: performance.now() - started, status: run.status })
  }
}
export const demoOrders = [{ order_id: 'DEMO-1001', sku_name: '设备配件套装', order_status: '待发货' }, { order_id: 'DEMO-1002', sku_name: '维护耗材套装', order_status: '已发货' }]
export function startBusiness(flow: ServiceBusiness['flow']) {
  if (activeRun.value || pendingInput.value) { notify('请先完成当前任务或查询澄清。'); return }
  if (business.value && business.value.step !== 'done') { notify('请先继续或结束当前办理。'); navigate('/service'); return }
  state.businesses[state.sessionId] = { flow, version: (business.value?.version ?? 0) + 1, step: 'order', suspended: false, draft: { receiver_name: '', receiver_phone: '', receive_province: '', receive_city: '', receive_district: '', receive_street_address: '', postsale_type: '', postsale_reason: '' } }
  append(session.value, 'assistant', [{ type: 'text', text: '请选择要办理的演示订单。业务操作不会提交到真实系统。' }])
  navigate('/service')
}
export function selectOrder(id: string, version: number) {
  if (activeRun.value) { notify('请先等待当前任务结束或请求取消。'); return }
  const current = business.value
  if (!current || current.version !== version || current.suspended || current.step !== 'order') { notify('该选项已过期，请使用当前办理选项。'); return }
  if (!demoOrders.some(order => order.order_id === id)) return
  current.orderId = id
  current.version += 1
  if (current.flow === 'modify' || current.flow === 'postsale') current.step = 'edit'
  else if (current.flow === 'cancel') current.step = 'confirm'
  else {
    current.step = 'done'
    append(session.value, 'assistant', [{ type: 'text', text: current.flow === 'logistics' ? `订单 ${id} 的物流展示示例：等待实际物流数据接入。此处不生成虚构运输轨迹。` : `已选择演示订单 ${id}。实际商品、金额、收货信息和状态将在后端接入后展示。` }])
  }
}
export function reviewBusiness(version: number) {
  if (activeRun.value) { notify('请先等待当前任务结束或请求取消。'); return }
  const current = business.value
  if (!current || current.version !== version || current.suspended || current.step !== 'edit') { notify('办理状态已改变，请重新查看当前步骤。'); return }
  const fields = current.flow === 'postsale' ? ['postsale_type', 'postsale_reason'] as const : ['receiver_name', 'receiver_phone', 'receive_province', 'receive_city', 'receive_district', 'receive_street_address'] as const
  if (!fields.every(field => current.draft[field].trim())) { notify('请补充本次办理需要的信息。'); return }
  current.step = 'confirm'; current.version += 1
}
export function confirmBusiness(version: number) {
  if (activeRun.value) { notify('请先等待当前任务结束或请求取消。'); return }
  const current = business.value
  if (!current || current.version !== version || current.suspended || current.step !== 'confirm') { notify('确认已失效，请回到当前办理步骤。'); return }
  current.step = 'done'; current.version += 1
  append(session.value, 'assistant', [{ type: 'text', text: `已完成演示确认。订单 ${current.orderId} 未发生真实业务变更。正式接入后，应以服务端返回的业务结果为准。` }])
  state.runs.unshift({ id: uid('run'), sessionId: state.sessionId, title: '客服操作演示确认', mode: 'service', status: 'completed', createdAt: now(), steps: [], blocks: [{ type: 'text', text: '仅完成原型交互，不代表订单已修改。' }] })
}
export function backToEdit() { if (!activeRun.value && business.value && ['modify', 'postsale'].includes(business.value.flow) && !business.value.suspended) { business.value.step = 'edit'; business.value.version += 1 } }
export function endBusiness() { if (activeRun.value) return; delete state.inputs[state.sessionId]; delete state.businesses[state.sessionId]; notify('已结束当前演示办理。') }
export function askSideQuestion() {
  if (activeRun.value || pendingInput.value) return
  const interaction: PendingInput = { id: uid('input'), version: 1, source: 'knowledge', question: '本次查询要了解哪类售后说明？' }
  state.inputs[state.sessionId] = interaction
  if (business.value) business.value.suspended = true
  append(session.value, 'user', [{ type: 'text', text: '临时查询一下售后说明。' }])
  append(session.value, 'assistant', [{ type: 'options', prompt: '请选择查询类型；原办理保持挂起。', options: [{ id: 'return', label: '退货说明' }, { id: 'exchange', label: '换货说明' }], target: { kind: 'input', interactionId: interaction.id, interactionVersion: 1 } }])
}
async function continueService(target: Session, pending: PendingInput, answer?: string) {
  const original = pending.service
  if (!original || serverSessionId(target.id) !== original.sessionId || sessionReadBusy[target.id]) return
  const action = original.options.find(option => option.id === answer)
  if (answer !== undefined && original.options.length && !action) {
    notify('请从原客服问题的有效选项中选择。')
    return
  }
  const controller = beginRead(target.id)
  const { sessionId, version, runId } = original
  let reload = false
  try {
    const detail = await platformApi.getSession(sessionId, controller.signal)
    if (!ownsRead(target.id, controller)) return
    const pointer = detail.pending_input
    if (detail.session_id !== sessionId || detail.mode !== 'service' || detail.version !== version
      || detail.case_id || detail.catalog_thread || pointer?.source !== 'service' || pointer.target_run_id !== runId
      || pointer.id !== pending.id || pointer.version !== pending.version) {
      notify('原待办已变化，未提交本次操作。')
      reload = true
      return
    }
    if (answer === undefined) {
      await platformApi.abandonCaseInput(sessionId, pending.id, pending.version, controller.signal)
    } else {
      const reference = action
        ? await submitIntent(['action', sessionId, action.id, version],
          key => platformApi.submitAction(sessionId, action.id, version, key, controller.signal))
        : await submitIntent(['input', sessionId, pending.id, pending.version, answer],
          key => platformApi.submitInput(sessionId, pending.id, pending.version, answer, key, controller.signal))
      if (!ownsRead(target.id, controller)) return
      rememberReference(target.id, 'service', sessionId, reference.run_id)
      if (!action && target.draft.trim() === answer) target.draft = ''
    }
    reload = true
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    if (error instanceof PlatformApiError && ['STALE_ACTION', 'STALE_INPUT'].includes(error.code)) {
      notify('原客服交互已过期，未提交的文字已保留。')
      reload = true
    } else {
      needsRecovery.add(target.id)
      sessionRecovery[target.id] = { status: 'error', message: '请重新读取原会话核对办理状态，系统不会自动重发。' }
      discardDeniedContent(target.id, error)
      notify(error instanceof Error ? error.message : '客服提交结果待核对。')
    }
  } finally {
    const current = ownsRead(target.id, controller)
    finishRead(target.id, controller)
    if (current && reload) await restoreSession(target.id, true)
  }
}

export async function answerInput(answer: string, interactionId?: string, version?: number) {
  if (!requireRecovered(state.sessionId)) return
  if (caseSessionReadOnly.value) { notify('该问题已结束，不能继续旧选择。'); return }
  const pending = pendingInput.value
  if (!pending || (interactionId && pending.id !== interactionId) || (version !== undefined && pending.version !== version)) { notify('查询选项已过期，请查看当前问题。'); return }
  if (activeRun.value) return
  const target = session.value
  // 点击选项时保留其他草稿。文本只在原请求取得回执后清空，避免过期选项 ID 回填为文字。
  if (pending.backend && interactionId === undefined && !target.draft) target.draft = answer
  if (pending.source === 'service') {
    await continueService(target, pending, answer)
    return
  }
  if (pending.source === 'auto') {
    if (serviceCases[target.id]) await sendUnified(target, answer, pending)
    else await sendAuto(target, answer, pending)
    return
  }
  if ((pending.source === 'knowledge' || pending.source === 'analytics') && pending.backend) {
    await sendKnowledge(target, answer, pending, pending.source)
    return
  }
  const capturedId = pending.id
  append(target, 'user', [{ type: 'text', text: answer }])
  const run: Run = { id: uid('run'), sessionId: target.id, title: '续接售后说明查询', mode: 'knowledge', status: 'running', createdAt: now(), steps: [{ title: '依据补充信息继续查询', status: 'running' }], blocks: [] }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  await pause(650)
  if (cancellationRequested(tracked)) { tracked.status = 'cancelled'; return }
  tracked.steps[0]!.status = 'completed'; tracked.status = 'completed'
  tracked.blocks = [{ type: 'text', text: `已展示“${answer}”的查询结果位置。实际售后条款应引用已发布文档，本原型不编造服务承诺。${state.businesses[target.id] ? '\n\n已恢复原办理，请继续填写或确认原问题。' : ''}` }]
  append(target, 'assistant', tracked.blocks, tracked.id)
  if (state.inputs[target.id]?.id === capturedId) delete state.inputs[target.id]
  if (state.businesses[target.id]) state.businesses[target.id]!.suspended = false
  target.draft = ''
}
export async function abandonInput() {
  const target = session.value
  if (!requireRecovered(target.id)) return
  if (activeRun.value) { notify('请先等待查询结束或请求取消。'); return }
  const pending = state.inputs[target.id]
  const current = serviceCases[target.id]
  if (!pending) return
  if (pending.source === 'service') {
    await continueService(target, pending)
    return
  }
  if (pending.source === 'auto' && current) {
    if (current.pending_input?.id !== pending.id || current.pending_input.version !== pending.version) {
      notify('当前交互已变化，请重新读取原问题。')
      return
    }
    await updateCase('close', current)
    return
  }
  const controller = beginRead(target.id)
  try {
    if ((pending.source === 'knowledge' || pending.source === 'analytics') && pending.backend) {
      const client = readClient(target.id, pending.source)
      await client.abandon(pending.id, pending.version, controller.signal)
    }
    if (pending?.source === 'auto' && !current && pending.backend) {
      await readClient(target.id, 'auto').abandon(pending.id, pending.version, controller.signal)
    }
    if (!ownsRead(target.id, controller)) return
    retireInput(target, 'cancelled')
    delete state.inputs[target.id]
    if (state.businesses[target.id]) state.businesses[target.id]!.suspended = false
    sessionRevision.value++
    notify('已放弃本次查询，原办理保持不变。')
  } catch (error) {
    if (!ownsRead(target.id, controller)) return
    needsRecovery.add(target.id)
    discardDeniedContent(target.id, error)
    sessionRecovery[target.id] = { status: 'error', message: error instanceof Error ? error.message : '放弃选择结果待核对，请重新读取状态。' }
    notify(sessionRecovery[target.id]!.message!)
  } finally { finishRead(target.id, controller) }
}
export function attach(files: FileList | null) {
  if (!files) return
  for (const file of Array.from(files)) session.value.attachments.push({ id: uid('attachment'), name: file.name, size: file.size })
  notify('附件仅登记在当前浏览器，不会上传或自动加入知识库。')
}
export function addDocuments(files: FileList | null) {
  if (!files) return
  for (const file of Array.from(files)) {
    if (!/\.(pdf|md)$/i.test(file.name)) { notify('知识库原型仅支持 PDF 和 Markdown。'); continue }
    state.documents.unshift({ id: uid('doc'), name: file.name, size: file.size, revisions: [{ id: 'v1', status: 'uploaded', stage: '等待明确加入知识库' }] })
  }
}
export async function ingest(document: KnowledgeDocument) {
  const revision = document.revisions[document.revisions.length - 1]!
  if (!['uploaded', 'failed'].includes(revision.status)) return
  revision.status = 'processing'
  const run: Run = { id: uid('run'), title: document.name, mode: 'document', status: 'running', createdAt: now(), steps: ['解析文档', '整理标题', '生成向量', '发布知识'].map(title => ({ title, status: 'pending' })), blocks: [] }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  for (const step of tracked.steps) {
    if (cancellationRequested(tracked)) { tracked.status = 'cancelled'; revision.status = 'cancelled'; revision.stage = '演示处理已取消'; return }
    step.status = 'running'; revision.stage = `${step.title}（演示）`; await pause(500)
    if (cancellationRequested(tracked)) { tracked.status = 'cancelled'; revision.status = 'cancelled'; revision.stage = '演示处理已取消'; return }
    step.status = 'completed'
  }
  revision.status = 'ready'; revision.stage = '演示处理完成'; revision.outline = ['01 文档概述', '02 内容与说明']; document.activeRevision = revision.id; tracked.status = 'completed'; tracked.blocks = [{ type: 'text', text: '仅演示文档状态流转，未上传原件、解析内容或写入向量库。' }]
}
export function download(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
  const anchor = document.createElement('a'); anchor.href = url; anchor.download = name; anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
export async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    notify('已复制完整内容。')
    return true
  } catch {
    notify('浏览器未允许复制，请手动选择文字。')
    return false
  }
}
