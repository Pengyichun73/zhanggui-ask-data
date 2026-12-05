import { computed, reactive } from 'vue'
import type { Block, KnowledgeDocument, Mode, PendingInput, Run, RunStatus, ServiceBusiness, Session } from './types'
import { analyticsClient, AnalyticsClient } from './services/analytics'
import { unifiedClient, type ServiceCase, type UnifiedResult } from './services/unified'
import type { StreamEvent } from './services/api'
import { PlatformApi } from './services/api'
import { resolveBaseUrl } from './services/analytics'

const uid = (prefix: string) => `${prefix}-${crypto.randomUUID().slice(0, 8)}`
const platformApi = new PlatformApi(resolveBaseUrl())
const pause = (milliseconds: number) => new Promise<void>(resolve => window.setTimeout(resolve, milliseconds))
const cancellationRequested = (run: Run) => run.status === 'cancelling'
export const modeLabels: Record<Mode, string> = { auto: '统一服务', knowledge: '知识问答', analytics: '智能问数', service: '客服办理' }
export const serviceCases = reactive<Record<string, ServiceCase>>({})
export const caseLabels: Record<ServiceCase['status'], string> = { open: '处理中', waiting_input: '待补充', answered: '已答复，待确认', needs_review: '待核查', resolved: '已确认解决', closed: '已关闭' }
export const statusLabels: Record<RunStatus, string> = { queued: '排队中', running: '执行中', waiting_input: '等待输入', completed: '已完成', failed: '失败', cancelling: '取消处理中', cancelled: '已取消', interrupted: '需核对结果' }
export const documentLabels = { uploaded: '等待加入', processing: '处理中', ready: '可用', failed: '失败', cancelled: '已取消' }
export const salesTable: Block = {
  type: 'table', truncated: false,
  columns: [{ key: 'region', label: '地区' }, { key: 'amount', label: '销售总额（元）' }, { key: 'orders', label: '订单数量' }, { key: 'source', label: '数据来源' }],
  rows: [{ region: '华东', amount: '1,280,000.00', orders: '640', source: '演示数据' }, { region: '华南', amount: '960,000.00', orders: '480', source: '演示数据' }, { region: '华北', amount: '720,000.00', orders: '360', source: '演示数据' }, { region: '华中', amount: '540,000.00', orders: '270', source: '演示数据' }],
}
export const citation = { id: 'citation-demo-1', title: '设备操作手册 · 演示文档', section: '02 启动前检查', text: '这里展示来源原文的阅读位置。正式接入后，内容应来自所选已发布修订。原型不提供设备参数或真实操作规程。', documentId: 'doc-manual' }
const now = () => new Date().toLocaleString('zh-CN', { hour12: false })
const initialSession: Session = { id: 'session-welcome', title: '新的会话', messages: [], draft: '', mode: 'auto', attachments: [] }
export const state = reactive({
  sessions: [initialSession] as Session[],
  sessionId: initialSession.id,
  runs: [
    { id: 'run-report', sessionId: 'session-welcome', title: '产品销售与资料分析说明', mode: 'auto', status: 'completed', createdAt: '演示记录', source: 'demo', steps: ['分析问题', '查询销售数据', '检索产品资料', '整理说明'].map(title => ({ title, status: 'completed' })), blocks: [{ type: 'text', text: '这是多能力结果的布局演示。数据与资料需按明确标识对齐，无法对齐时先澄清。' }, salesTable, { type: 'citation', citation }, { type: 'artifact', name: '分析说明.md', content: '# 分析说明\n\n此文件为掌柜智元前端原型生成的演示文档，不是实际业务分析结果。' }] },
    { id: 'run-failed', title: '地区销售查询', mode: 'analytics', status: 'failed', createdAt: '演示记录', source: 'demo', steps: [{ title: '读取查询结果', status: 'pending' }], blocks: [], error: '演示失败状态：当前未取得数据结果。真实接入后由后端返回安全错误信息。' },
    { id: 'run-uncertain', title: '订单操作结果核对', mode: 'service', status: 'interrupted', createdAt: '演示记录', source: 'demo', steps: [], blocks: [], note: '演示状态：结果不确定时应核对业务记录，不能直接重跑写入。' },
  ] as Run[],
  documents: [
    { id: 'doc-manual', name: '设备操作手册.pdf', size: 248000, activeRevision: 'v1', revisions: [{ id: 'v1', status: 'ready', stage: '已发布', outline: ['01 设备概述', '02 启动前检查', '03 操作说明', '04 维护事项'] }, { id: 'v2', status: 'processing', stage: '解析文档' }] },
    { id: 'doc-aftersale', name: '售后服务说明.md', size: 12400, activeRevision: 'v1', revisions: [{ id: 'v1', status: 'ready', stage: '已发布', outline: ['01 服务范围', '02 申请步骤', '03 联系方式'] }] },
    { id: 'doc-failed', name: '产品资料.pdf', size: 36000, revisions: [{ id: 'v1', status: 'failed', stage: '解析文档', error: '演示失败状态：当前版本未生成可读取的结构清单。' }] },
  ] as KnowledgeDocument[],
  businesses: {} as Record<string, ServiceBusiness>,
  inputs: {} as Record<string, PendingInput>,
  notice: '',
})
const reportRun = state.runs.find(run => run.id === 'run-report')!
reportRun.sessionId = 'session-report'
state.sessions.push({ id: 'session-report', title: '产品销售与资料分析说明', draft: '', mode: 'auto', attachments: [], messages: [{ id: 'message-report-user', role: 'user', blocks: [{ type: 'text', text: '结合销售数据与产品资料，整理分析说明。' }] }, { id: 'message-report-answer', role: 'assistant', runId: reportRun.id, blocks: reportRun.blocks }] })
export const session = computed(() => state.sessions.find(item => item.id === state.sessionId) ?? state.sessions[0]!)
export const business = computed(() => state.businesses[state.sessionId])
export const pendingInput = computed(() => state.inputs[state.sessionId])
export const activeRun = computed(() => state.runs.find(item => item.sessionId === state.sessionId && ['queued', 'running', 'cancelling'].includes(item.status)))
export const knowledgeRuns = computed(() => state.runs.filter(run => run.sessionId === state.sessionId && run.mode === 'knowledge' && run.source === 'backend'))
export const knowledgeReply = computed(() => session.value.messages.filter(message => message.role === 'assistant'
  && message.blocks.length && knowledgeRuns.value.some(run => run.id === message.runId)).at(-1))
let noticeTimer: number | undefined
export function notify(message: string) {
  state.notice = message
  window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => { state.notice = '' }, 4500)
}
export function navigate(path: string) { window.location.hash = path }
export function selectSession(id: string) { if (state.sessions.some(item => item.id === id)) state.sessionId = id; navigate(`/sessions/${state.sessionId}`) }
export function createSession() {
  const created: Session = { id: uid('session'), title: '新的会话', messages: [], draft: '', mode: 'auto', attachments: [] }
  state.sessions.unshift(created)
  state.sessionId = created.id
  navigate('/workspace')
}
export async function askKnowledge(question: string) {
  if (serviceCases[session.value.id]) { notify('当前会话已绑定服务问题，请新建会话使用独立知识问答。'); return }
  const text = question.trim()
  if (!text) return
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  // 在当前会话内执行，页面才能直接展示本次结果，不额外新建会话。
  const target = session.value
  target.mode = 'knowledge'
  if (target.title === '新的会话') target.title = text.slice(0, 24)
  append(target, 'user', [{ type: 'text', text }])
  await sendKnowledge(target, text)
}
export async function askService(question: string) {
  if (serviceCases[session.value.id]) { notify('当前会话已绑定服务问题，请通过统一服务继续，或新建会话使用独立客服。'); return }
  const text = question.trim()
  if (!text) return
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  session.value.mode = 'service'
  session.value.draft = text
  navigate('/service')
}
export function prepare(mode: Mode, question: string) { session.value.mode = mode; session.value.draft = question }
function append(target: Session, role: MessageRole, blocks: Block[], runId?: string) { target.messages.push({ id: uid('message'), role, blocks, runId }) }
type MessageRole = 'user' | 'assistant'
function recordReadEvent(run: Run, event: StreamEvent) {
  run.backendRunId = event.run_id
  if (event.type === 'run.queued') run.status = 'queued'
  if (event.type === 'run.started') run.status = 'running'
  if (event.type === 'run.cancellation_requested') run.status = 'cancelling'
  if (event.type !== 'progress') return
  const title = String(event.payload.step ?? '执行中')
  const status = event.payload.status === 'success' ? 'completed' : event.payload.status === 'error' ? 'failed' : 'running'
  const existing = run.steps.find(step => step.title === title)
  if (existing) existing.status = status
  else run.steps.push({ title, status })
}
export async function send(text?: string, forcedMode?: Mode) {
  if (activeRun.value) { notify('当前会话已有任务在执行，请等待或请求取消。'); return }
  const target = session.value
  const question = (text ?? target.draft).trim()
  if (!question) return
  if (state.inputs[target.id]) { await answerInput(question); return }
  if ((forcedMode ?? target.mode) === 'service') { await askService(question); return }
  const mode = forcedMode ?? target.mode
  if (serviceCases[target.id] && mode !== 'auto') { notify('当前服务问题只能在统一服务模式下继续。'); return }
  target.draft = ''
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
    await sendUnified(target, question)
    return
  }
}

const analyticsControllers = new Map<string, AbortController>()
const knowledgeClients = new Map<string, AnalyticsClient>()

function applyUnified(target: Session, tracked: Run, result: UnifiedResult & { runId: string; status: RunStatus }) {
  serviceCases[target.id] = result.service_case
  tracked.status = result.status
  tracked.backendRunId = result.runId
  tracked.blocks = result.blocks
  const reply = target.messages.find(message => message.runId === tracked.id)
  if (reply) reply.blocks = result.blocks
  if (result.interaction && result.status === 'waiting_input') {
    state.inputs[target.id] = { id: result.interaction.interaction_id, version: result.interaction.interaction_version, question: result.interaction.question, source: 'auto' }
  } else delete state.inputs[target.id]
}

async function sendUnified(target: Session, question: string, input?: PendingInput) {
  const run: Run = { id: uid('run'), sessionId: target.id, title: question, mode: 'auto', status: 'queued', createdAt: now(), source: 'backend', steps: [], blocks: [] }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], tracked.id)
  navigate(`/sessions/${target.id}`)
  const onEvent = (event: import('./services/api').StreamEvent) => {
    tracked.backendRunId = event.run_id
    if (event.type === 'run.started') tracked.status = 'running'
    if (event.type === 'progress') {
      const title = String(event.payload.step ?? '处理服务请求')
      const step = tracked.steps.find(item => item.title === title)
      const status = event.payload.status === 'success' ? 'completed' : event.payload.status === 'error' ? 'failed' : 'running'
      if (step) step.status = status
      else tracked.steps.push({ title, status })
    }
  }
  try {
    const current = serviceCases[target.id]
    const result = input && current
      ? await unifiedClient.input(current, input.id, input.version, question, onEvent)
      : await unifiedClient.run(target.id, question, onEvent)
    applyUnified(target, tracked, result)
  } catch (error) {
    tracked.status = 'interrupted'
    tracked.error = error instanceof Error ? error.message : '统一服务请求失败，请刷新核对。'
    notify(tracked.error)
  }
}

export async function updateCase(operation: 'confirm-resolution' | 'close') {
  const current = serviceCases[session.value.id]
  if (!current || activeRun.value) return
  try {
    serviceCases[session.value.id] = await unifiedClient.command(current, operation)
    if (operation === 'close') delete state.inputs[session.value.id]
  } catch (error) { notify(error instanceof Error ? error.message : '服务状态更新失败。') }
}

export async function restoreUnifiedCase() {
  if (activeRun.value) return
  const caseId = unifiedClient.lastCaseId()
  if (!caseId) { notify('当前浏览器没有可恢复的服务问题。'); return }
  try {
    const restored = await unifiedClient.restore(caseId)
    const target: Session = { id: restored.localId, title: '已恢复的服务问题', draft: '', mode: 'auto', attachments: [],
      messages: restored.session.messages.filter(message => message.role === 'user' || message.role === 'assistant').map(message => ({
        id: message.id, role: message.role as 'user' | 'assistant', blocks: message.blocks as Block[], runId: message.run_id ?? undefined,
      })) }
    state.sessions = [target, ...state.sessions.filter(item => item.id !== target.id)]
    state.sessionId = target.id
    serviceCases[target.id] = restored.current
    delete state.inputs[target.id]
    if (restored.snapshot) {
      const snapshot = restored.snapshot
      state.runs = state.runs.filter(run => run.backendRunId !== snapshot.run_id)
      state.runs.unshift({ id: snapshot.run_id, backendRunId: snapshot.run_id, sessionId: target.id, mode: 'auto',
        title: target.title, status: snapshot.status as RunStatus, source: 'backend', createdAt: now(), steps: [],
        blocks: ((snapshot.result ?? {}) as { blocks?: Block[] }).blocks ?? [] })
      const result = (snapshot.result ?? {}) as { interaction?: { interaction_id: string; interaction_version: number; question: string } }
      if (snapshot.status === 'waiting_input' && result.interaction) state.inputs[target.id] = {
        id: result.interaction.interaction_id, version: result.interaction.interaction_version,
        question: result.interaction.question, source: 'auto',
      }
      if (['queued', 'running', 'cancelling'].includes(snapshot.status)) {
        const tracked = state.runs[0]!
        if (!target.messages.some(message => message.runId === tracked.id && message.role === 'assistant')) append(target, 'assistant', [], tracked.id)
        navigate(`/sessions/${target.id}`)
        try {
          const resumed = await unifiedClient.resume(snapshot, restored.current.case_id, event => {
            tracked.backendRunId = event.run_id
            if (event.type === 'run.started') tracked.status = 'running'
          })
          applyUnified(target, tracked, resumed)
        } catch (error) {
          tracked.status = 'interrupted'
          throw error
        }
      }
    }
    navigate(`/sessions/${target.id}`)
  } catch (error) { notify(error instanceof Error ? error.message : '无法恢复此服务问题。') }
}

async function sendAnalytics(target: Session, question: string) {
  const controller = new AbortController()
  const localRunId = uid('run')
  const run: Run = {
    id: localRunId, sessionId: target.id, title: question, mode: 'analytics',
    status: 'queued', createdAt: now(), steps: [], blocks: [], source: 'backend',
  }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], localRunId)
  analyticsControllers.set(localRunId, controller)
  navigate(window.location.hash.includes('/analytics') ? '/analytics' : `/sessions/${target.id}`)
  try {
    tracked.status = 'running'
    const result = await analyticsClient.run(question, event => recordReadEvent(tracked, event), controller.signal)
    // 保留本地 run id 作为消息关联键，真实 run_id 单独记录，避免消息断链。
    tracked.backendRunId = result.runId
    tracked.steps = result.steps
    tracked.status = result.status
    tracked.blocks = result.blocks
    if (result.error) tracked.error = result.error
    const reply = target.messages.find(item => item.runId === localRunId)
    if (reply) reply.blocks = tracked.blocks
    target.attachments = []
  } catch (error) {
    tracked.status = 'failed'
    tracked.error = controller.signal.aborted ? '已请求取消。' : '无法连接问数服务，请确认后端已启动。'
    notify(tracked.error)
  } finally {
    analyticsControllers.delete(localRunId)
  }
}

async function sendKnowledge(target: Session, question: string, input?: PendingInput) {
  const controller = new AbortController()
  const localRunId = uid('run')
  const run: Run = {
    id: localRunId, sessionId: target.id, title: question, mode: 'knowledge',
    status: 'queued', createdAt: now(), steps: [], blocks: [], source: 'backend',
  }
  state.runs.unshift(run)
  const tracked = state.runs[0]!
  append(target, 'assistant', [], localRunId)
  analyticsControllers.set(localRunId, controller)
  navigate(window.location.hash.includes('/knowledge') ? '/knowledge' : `/sessions/${target.id}`)
  try {
    tracked.status = 'running'
    let client = knowledgeClients.get(target.id)
    if (!client) { client = new AnalyticsClient(); knowledgeClients.set(target.id, client) }
    const result = input
      ? await client.resume(input.id, input.version, question, event => recordReadEvent(tracked, event), controller.signal)
      : await client.run(question, event => recordReadEvent(tracked, event), controller.signal, 'knowledge')
    tracked.backendRunId = result.runId
    tracked.steps = result.steps
    tracked.status = result.status
    tracked.blocks = result.blocks
    if (result.error) tracked.error = result.error
    const reply = target.messages.find(item => item.runId === localRunId)
    if (reply) reply.blocks = tracked.blocks
    if (result.interaction && result.status === 'waiting_input') {
      state.inputs[target.id] = { id: result.interaction.interaction_id, version: result.interaction.interaction_version,
        question: result.interaction.question, source: 'knowledge', backend: true }
    } else if (state.inputs[target.id]?.backend) delete state.inputs[target.id]
    target.attachments = []
  } catch (error) {
    tracked.status = 'failed'
    tracked.error = controller.signal.aborted ? '已请求取消。' : error instanceof Error ? error.message : '无法连接知识库服务，请确认后端已启动。'
    notify(tracked.error)
  } finally {
    analyticsControllers.delete(localRunId)
  }
}

export async function cancelRun(run: Run) {
  if (!['queued', 'running'].includes(run.status)) {
    notify(`任务当前为“${statusLabels[run.status]}”，不能将其改写为已取消。`)
    return
  }
  if (run.source === 'demo') { run.status = 'cancelled'; notify('演示任务已取消，未请求服务端。'); return }
  const backendRunId = run.backendRunId
  if (!backendRunId) { notify('尚未取得服务端任务编号，请稍后再请求取消。'); return }
  run.status = 'cancelling'
  try {
    await analyticsClient.cancel(backendRunId)
    let snapshot = await platformApi.getRun(backendRunId)
    // SSE 可能先于 Worker 落库结束；有界补读，避免界面停在“取消处理中”。
    for (let attempt = 0; attempt < 8 && snapshot.status === 'cancelling'; attempt += 1) {
      await pause(700)
      snapshot = await platformApi.getRun(backendRunId)
    }
    if (['queued', 'running', 'cancelling', 'cancelled', 'completed', 'failed', 'interrupted'].includes(snapshot.status)) {
      run.status = snapshot.status as RunStatus
    }
  } catch {
    if (run.status === 'cancelling') run.status = 'running'
    notify('取消请求未确认，请核对服务端任务状态。')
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
export async function answerInput(answer: string, interactionId?: string, version?: number) {
  const pending = pendingInput.value
  if (!pending || (interactionId && pending.id !== interactionId) || (version !== undefined && pending.version !== version)) { notify('查询选项已过期，请查看当前问题。'); return }
  if (activeRun.value) return
  const target = session.value
  if (pending.source === 'auto') {
    target.draft = ''
    append(target, 'user', [{ type: 'text', text: '已提交补充信息或选择。' }])
    await sendUnified(target, answer, pending)
    return
  }
  if (pending.source === 'knowledge' && pending.backend) {
    target.draft = ''
    append(target, 'user', [{ type: 'text', text: '已选择本次使用的资料。' }])
    await sendKnowledge(target, answer, pending)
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
  if (activeRun.value) { notify('请先等待查询结束或请求取消。'); return }
  const pending = pendingInput.value
  const current = serviceCases[session.value.id]
  if (pending?.source === 'knowledge' && pending.backend) {
    const client = knowledgeClients.get(session.value.id)
    if (!client) { notify('当前知识会话已失效，请重新打开会话核对状态。'); return }
    try { await client.abandon(pending.id, pending.version) }
    catch (error) { notify(error instanceof Error ? error.message : '放弃资料选择失败。'); return }
  }
  if (pending?.source === 'auto' && current) {
    try {
      await unifiedClient.api.abandonCaseInput(current.session_id, pending.id, pending.version)
      serviceCases[session.value.id] = await unifiedClient.api.getCase(current.case_id) as ServiceCase
    } catch (error) { notify(error instanceof Error ? error.message : '放弃选择失败，请核对当前状态。'); return }
  }
  delete state.inputs[state.sessionId]
  if (business.value) business.value.suspended = false
  notify('已放弃本次查询，原办理保持不变。')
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
export async function copy(text: string) { try { await navigator.clipboard.writeText(text); notify('已复制完整内容。') } catch { notify('浏览器未允许复制，请手动选择文字。') } }
