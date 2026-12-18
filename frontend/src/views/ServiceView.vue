<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation, Run } from '../types'
import { navigate, session, state, statusLabels } from '../platform'
import { PlatformApi, PlatformApiError, type StreamEvent } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { ServiceClientError, forgetServiceClient, serviceClientFor, type ServiceOption, type ServiceRunResult } from '../services/service'
import { listSessionReferences, removeSessionReference, saveSessionReference } from '../services/session-references'
import { createProgressRenderer, isFinalRun, queueWaitLabel, runActivityLabel } from '../services/run-events'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'

defineProps<{ selectedCitationId?: string; selectedCitationKey?: string }>()
defineEmits<{ citation: [citation: Citation] }>()
type Screen = 'welcome' | 'S1' | 'S2' | 'S3' | 'S4' | 'S5' | 'S6' | 'failed' | 'cancelled' | 'running'
const api = new PlatformApi(resolveBaseUrl())
let client = serviceClientFor(session.value.id)
let controller = new AbortController()
let generation = 0
let progressRenderer = createProgressRenderer<ServiceRunResult>(value => apply(value), controller.signal)
const result = ref<ServiceRunResult | null>(null)
const selected = ref<ServiceOption | null>(null)
const question = ref('')
const answer = ref('')
const busy = ref(false)
const cancelling = ref(false)
const connected = ref(false)
const offline = ref(false)
const failure = ref('')
const exception = ref<'S5' | 'S6' | null>(null)
const demo = ref<Screen | null>(null)
const demoOptions: ServiceOption[] = [
  { action_id: 'demo:1', label: '演示订单 DEMO-ORDER-001', description: '演示商品 A · 非真实订单', value: 'DEMO-ORDER-001' },
  { action_id: 'demo:2', label: '演示订单 DEMO-ORDER-002', description: '演示商品 B · 非真实订单', value: 'DEMO-ORDER-002' },
]
const entries = [
  { label: '订单详情', query: '查一下我的订单' },
  { label: '物流查询', query: '查一下订单物流' },
  { label: '售后资格检查', query: '检查售后资格' },
]
const titles: Record<Screen, string> = {
  welcome: '查询与办理，都有清晰的下一步', S1: '订单选择', S2: '补充当前查询信息',
  S3: '本地查询对象确认', S4: '查询完成', S5: '选项已失效', S6: '结果暂不能确定',
  failed: '本次查询未完成', cancelled: '本次查询已结束', running: '正在读取查询结果',
}
const screen = computed<Screen>(() => {
  if (demo.value) return demo.value
  if (exception.value) return exception.value
  if (selected.value) return 'S3'
  if (result.value?.status === 'waiting_input') return result.value.interaction?.options.length ? 'S1' : 'S2'
  if (result.value?.status === 'completed') return 'S4'
  if (result.value?.status === 'failed') return 'failed'
  if (result.value?.status === 'cancelled') return 'cancelled'
  if (result.value?.status === 'interrupted') return 'S6'
  return busy.value || ['queued', 'running', 'cancelling'].includes(result.value?.status ?? '') ? 'running' : 'welcome'
})
const activityLabel = computed(() => result.value?.status
  ? runActivityLabel({ status: result.value.status, executionChannel: result.value.executionChannel, steps: result.value.steps ?? [],
    displayFrozen: result.value.displayFrozen, readDenied: result.value.readDenied })
  : busy.value ? '正在读取客服服务状态' : '等待客服状态')
const options = computed(() => demo.value ? demoOptions : result.value?.interaction?.options ?? [])
const locked = computed(() => busy.value || cancelling.value || !!result.value?.displayFrozen || ['S5', 'S6', 'running'].includes(screen.value))
const canStart = computed(() => connected.value && !demo.value && !locked.value && !result.value?.interaction)
const orderId = computed(() => String(selected.value?.value ?? result.value?.service?.slots?.order_id ?? '尚未选择'))
const flowNames: Record<string, string> = { query_order_detail: '订单详情', query_shipping_order_logistics: '订单物流', check_postsale: '售后资格检查' }
const flowName = computed(() => flowNames[result.value?.service?.flow_id ?? ''] ?? '只读客服查询')
const contextRule = computed(() => ({
  S1: '只使用当前问题返回的订单选项，不从历史办理中自动选择。',
  S2: '仅补充当前问题要求的信息，不继承其他业务槽位。',
  S3: '只核对查询对象与内容，不提供任何业务写入确认入口。',
  S4: '结果来自本次只读查询，不表示订单修改或售后提交成功。',
  S5: '仅重新读取会话，不创建运行、不重放旧动作。',
  S6: '不自动重试、不创建新运行、不重新提交业务。',
})[screen.value as 'S1'] ?? '以当前会话返回的问题和结果为准，不推断尚未取得的信息。')
function savedSessionId(localId: string): string | null {
  const reference = listSessionReferences(localId).find(item => item.mode === 'service')
  if (reference) return reference.sessionId
  try { return sessionStorage.getItem(`zhanggui.service.session:${localId}`) } catch { return null }
}

function remember(localId = session.value.id) {
  if (client.sessionId) saveSessionReference({ localId, mode: 'service', sessionId: client.sessionId,
    ...(client.runId ? { runId: client.runId } : {}) })
}

function recordRun(value: ServiceRunResult) {
  if (!value.runId) return
  const existing = state.runs.find(run => run.id === value.runId)
  const record: Run = {
    id: value.runId, backendRunId: value.runId, sessionId: session.value.id,
    title: '客服只读查询', mode: 'service', source: 'backend',
    status: value.status ?? 'running', blocks: value.blocks,
    createdAt: existing?.createdAt ?? new Date().toLocaleString('zh-CN', { hour12: false }),
    steps: value.steps ?? [],
    executionChannel: value.executionChannel,
    queueWaitMs: value.queueWaitMs,
    error: value.error,
    displayFrozen: value.displayFrozen, cancelControl: value.cancelControl,
    contentResetSequence: value.contentResetSequence,
    readDenied: value.readDenied,
    decisionSummary: value.readDenied ? undefined : value.decisionSummary,
  }
  if (existing) Object.assign(existing, record)
  else state.runs.unshift(record)
  if (['completed', 'failed', 'cancelled'].includes(value.status ?? '') && !session.value.messages.some(message => message.runId === value.runId)) {
    session.value.messages.push({ id: crypto.randomUUID(), role: 'assistant', runId: value.runId,
      blocks: value.blocks.length ? value.blocks : [{ type: 'text', text: value.error ?? '本次只读查询已结束。' }] })
  }
}

function apply(value: ServiceRunResult) {
  const previous = result.value
  if (previous?.runId === value.runId && previous?.readDenied) value = { ...value, readDenied: true, blocks: [] }
  if (previous?.runId === value.runId && previous?.status) {
    if (isFinalRun(previous.status) && value.status !== previous.status) return
    if (previous.displayFrozen && !value.readDenied && !isFinalRun(value.status ?? '')) value = { ...value,
      blocks: (value.contentResetSequence ?? 0) > (previous.contentResetSequence ?? 0) ? value.blocks : previous.blocks, displayFrozen: true,
      cancelControl: value.cancelControl ?? previous.cancelControl }
  }
  result.value = { ...value }
  recordRun(value)
  remember()
}

async function perform(operation: () => Promise<ServiceRunResult>) {
  if (busy.value || demo.value) return
  const captured = generation
  busy.value = true
  failure.value = ''
  exception.value = null
  try {
    const value = await operation()
    if (captured !== generation) return
    progressRenderer.flush()
    selected.value = null
    apply(value)
  } catch (error) {
    if (captured !== generation) return
    if ((error instanceof PlatformApiError || error instanceof ServiceClientError) && [401, 403, 404].includes(error.status ?? 0)) {
      progressRenderer.dispose()
      if (result.value) apply({ ...result.value, blocks: [], readDenied: true })
      failure.value = error.message
      return
    }
    if (client.state?.displayFrozen && !isFinalRun(client.state.status ?? '')) {
      apply(client.state)
      failure.value = '已停止本地显示，后端状态尚未确认，可重试停止或读取状态。'
      return
    }
    progressRenderer.flush()
    remember()
    failure.value = error instanceof Error ? error.message : '暂时无法读取客服服务。'
    if (error instanceof ServiceClientError) {
      if (['STALE_ACTION', 'STALE_INPUT'].includes(error.code)) exception.value = 'S5'
      else if (error.outcomeUnknown || error.runId) exception.value = 'S6'
    }
  } finally {
    if (captured === generation) busy.value = false
  }
}

function requestOptions() {
  const captured = generation
  const localId = session.value.id
  return { signal: controller.signal,
    onReference: (sessionId: string, runId?: string) => saveSessionReference({ localId, mode: 'service', sessionId,
      ...(runId ? { runId } : {}) }),
    onEvent: (event: StreamEvent) => {
    if (captured === generation && client.state) progressRenderer.push({ ...client.state }, !['progress', 'content.delta', 'block.upsert'].includes(event.type))
  } }
}

async function start(text = question.value) {
  if (!canStart.value || !text.trim()) return
  const query = text.trim()
  question.value = query
  const captured = generation
  await perform(() => client.start(query, requestOptions()))
  if (captured === generation && !exception.value && !failure.value) { question.value = ''; session.value.draft = '' }
}

function choose(option: ServiceOption) {
  if (locked.value) return
  selected.value = option
  if (demo.value) demo.value = 'S3'
}

async function confirm() {
  if (!selected.value || !result.value?.interaction || locked.value) return
  const option = selected.value
  const version = result.value.interaction.service_version
  await perform(() => client.choose(option.action_id, version, requestOptions()))
}

async function submitAnswer() {
  const interaction = result.value?.interaction
  if (!interaction || !answer.value.trim() || locked.value || demo.value) return
  const captured = generation
  await perform(() => client.answer(interaction.interaction_id, interaction.interaction_version, answer.value.trim(), requestOptions()))
  if (captured === generation && !exception.value && !failure.value) answer.value = ''
}

async function refresh() {
  const id = client.sessionId ?? savedSessionId(session.value.id)
  if (!id || busy.value || demo.value) return
  await perform(() => client.restore(id, requestOptions()))
}

async function cancel() {
  const current = client.state ?? result.value
  if (!current?.runId || cancelling.value || demo.value || (exception.value && !current.displayFrozen)) return
  const captured = generation
  const activeClient = client
  cancelling.value = true
  activeClient.freeze(current.runId)
  progressRenderer.dispose()
  progressRenderer = createProgressRenderer<ServiceRunResult>(value => apply(value), controller.signal)
  if (activeClient.state) apply(activeClient.state)
  try {
    await activeClient.cancel(current.runId)
    if (captured !== generation) return
    if (activeClient.state) apply(activeClient.state)
    selected.value = null
  } catch (error) {
    if (captured !== generation) return
    if (error instanceof ServiceClientError && [401, 403, 404].includes(error.status ?? 0) && result.value) {
      result.value = { ...result.value, blocks: [], readDenied: true }
    }
    if (activeClient.state) apply(activeClient.state)
    failure.value = error instanceof Error ? error.message : '已停止本地显示，后端取消尚未确认，可重试停止。'
  } finally { if (captured === generation) cancelling.value = false }
}

async function initialize() {
  const captured = ++generation
  cancelling.value = false
  controller.abort()
  controller = new AbortController()
  progressRenderer = createProgressRenderer<ServiceRunResult>(value => apply(value), controller.signal)
  client = serviceClientFor(session.value.id)
  result.value = null
  selected.value = null
  exception.value = null
  demo.value = null
  question.value = session.value.draft
  answer.value = ''
  failure.value = ''
  connected.value = false
  offline.value = false
  busy.value = true
  try {
    await client.whenIdle(controller.signal)
    if (captured !== generation) return
    const capabilities = await api.getCapabilities(controller.signal)
    if (captured !== generation) return
    connected.value = capabilities.items.some(item => item.id === 'customer_service.turn' && item.available)
    if (!connected.value) failure.value = '后端可访问，但客服能力尚未注册。'
    const localId = session.value.id
    const id = savedSessionId(localId)
    if (id && connected.value) {
      const value = await client.restore(id, requestOptions())
      if (captured === generation) {
        progressRenderer.flush()
        apply(value)
        try { sessionStorage.removeItem(`zhanggui.service.session:${localId}`) } catch {}
      }
    }
  } catch (error) {
    if (captured !== generation) return
    if ((error instanceof PlatformApiError || error instanceof ServiceClientError) && error.status === 404) {
      removeSessionReference(session.value.id, 'service')
      forgetServiceClient(session.value.id)
      client = serviceClientFor(session.value.id)
      try { sessionStorage.removeItem(`zhanggui.service.session:${session.value.id}`) } catch {}
    }
    offline.value = error instanceof TypeError || (error instanceof PlatformApiError && [500, 502, 504].includes(error.status))
    failure.value = error instanceof Error ? error.message : '客服服务暂不可用。'
    if (client.sessionId || savedSessionId(session.value.id)) exception.value = 'S6'
    if ((error instanceof PlatformApiError || error instanceof ServiceClientError) && error.status === 403) {
      failure.value = '当前访问身份无权读取该客服会话，请核对身份后重新读取。'
      exception.value = 'S6'
    }
  } finally { if (captured === generation) busy.value = false }
}

watch(() => session.value.id, initialize, { immediate: true, flush: 'sync' })
onBeforeUnmount(() => { ++generation; controller.abort(); progressRenderer.dispose() })
</script>

<template>
  <section class="page-view flow-page" :data-flow-state="screen" aria-labelledby="flow-title">
    <div :class="['flow-banner', { 'flow-demo-banner': demo }]" role="status">
      <Icon name="headset" :size="18" />
      <span>{{ demo ? '离线设计演示 · 全部为合成数据 · 非业务执行结果' : connected ? '真实客服数据 · 仅只读查询 · 写入操作未开放' : '客服连接尚未就绪 · 不展示虚构查询结果' }}</span>
    </div>
    <div class="page-heading"><div><span class="eyebrow plain">客服 Flow · {{ demo ? '离线演示' : '服务端状态' }}</span><h1 id="flow-title">{{ titles[screen] }}</h1><p>{{ screen === 'S3' ? '待发起查询 · 仅在本地核对查询对象；这不是业务写入确认。' : screen === 'S5' || screen === 'S6' ? contextRule : '订单、物流、售后资格查询；每一步以服务端返回状态为准。' }}</p></div><a class="text-button" href="https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=8-24" target="_blank" rel="noreferrer">六状态设计稿 <Icon name="chevron-right" :size="15" /></a></div>
    <div class="business-entry" aria-label="只读查询入口"><button v-for="entry in entries" :key="entry.label" class="button secondary" :disabled="!canStart" @click="start(entry.query)">{{ entry.label }}</button><button class="button secondary" disabled title="涉及真实写入，当前未开放">修改收货信息 · 未开放</button><button class="button secondary" disabled>取消订单 · 未开放</button><button class="button secondary" disabled>售后提交 · 未开放</button></div>
    <p v-if="failure" class="flow-error" role="alert">{{ failure }}</p>
    <div v-if="offline" class="panel flow-offline"><h2>后端连接不可用</h2><p>可以查看明确标注的合成设计状态；演示不发送业务请求。</p><div class="inline-actions wrap"><button v-for="item in ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'] as Screen[]" :key="item" class="button secondary" @click="demo = item; selected = item === 'S3' ? demoOptions[0]! : null">{{ item }} {{ titles[item] }}</button><button class="text-button" @click="initialize">检查连接</button></div></div>
    <div class="flow-layout">
      <div class="panel flow-card" aria-live="polite" :aria-busy="busy">
        <template v-if="screen === 'S1'">
          <div class="flow-message"><span class="eyebrow plain">{{ demo ? '掌柜智元 · 演示问题' : '当前问题' }}</span><p>{{ result?.interaction?.question ?? '请选择要查询的订单。以下候选均为合成示例。' }}</p></div>
          <div class="flow-options"><button v-for="option in options" :key="option.action_id" class="flow-order-option" :disabled="locked" @click="choose(option)"><span class="badge subtle">{{ demo ? '合成示例' : '当前有效选项' }}</span><strong>{{ option.label }}</strong><p>{{ option.description }}</p><span class="text-button">选择此订单 <Icon name="chevron-right" :size="16" /></span></button></div>
          <p class="flow-footnote">选择只用于当前查询；选项与当前交互版本绑定。</p>
        </template>
        <form v-else-if="screen === 'S2'" class="flow-slot-form" @submit.prevent="submitAnswer">
          <h2>{{ result?.interaction?.question ?? '请补充本次查询的信息。' }}</h2><label for="service-slot">当前所需信息<input id="service-slot" v-model="answer" autocomplete="off" :disabled="locked || !!demo" placeholder="仅填写当前问题要求的信息" /></label><p class="muted small">仅在实际需要补充信息时显示；不从其他办理自动继承业务槽位。</p><div class="inline-actions"><button class="button primary" :disabled="locked || !answer.trim() || !!demo">继续</button><button type="button" class="button secondary" :disabled="cancelling || !!demo" @click="cancel">放弃本次澄清</button></div>
        </form>
        <template v-else-if="screen === 'S3'">
          <h2>核对本次只读查询</h2><dl class="flow-details"><div><dt>查询对象</dt><dd>{{ orderId }}</dd></div><div><dt>查询内容</dt><dd>{{ flowName }}</dd></div><div><dt>操作影响</dt><dd>只读取业务信息，不修改订单</dd></div></dl><div class="flow-notice"><strong>写入操作未开放</strong><p>修改收货信息、取消订单、售后提交不可用。</p></div><div class="inline-actions wrap"><button class="button primary" :disabled="locked || !!demo" @click="confirm">确认查询</button><button class="button secondary" :disabled="busy" @click="selected = null; demo = demo ? 'S1' : null">返回选择</button></div>
        </template>
        <template v-else-if="screen === 'S4'">
          <span class="done-icon"><Icon name="check" :size="25" /></span><h2>查询完成 · 只读</h2><p>本次查询已结束，未修改订单，也未创建售后申请。</p><div v-if="demo" class="flow-message">合成结果展示位置 · DEMO-ORDER-001 · 不编造真实物流轨迹。</div><ResultBlocks v-else :blocks="result?.blocks ?? []" :origin-run-id="result?.runId" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" @citation="$emit('citation', $event)" /><button class="button secondary" @click="navigate(`/sessions/${session.id}`)">返回会话 <Icon name="chevron-right" :size="16" /></button>
        </template>
        <template v-else-if="screen === 'S5' || screen === 'S6'">
          <h2>{{ titles[screen] }}</h2><p>{{ screen === 'S5' ? '旧选项不可继续提交。请先读取当前会话，再使用最新问题与选项。' : '尚未取得足以确认结果的信息，不能判断成功或失败。请勿重复提交。' }}</p><dl class="flow-details"><div><dt>查询对象</dt><dd>{{ demo ? 'DEMO-ORDER-001 · 合成示例' : orderId }}</dd></div><div><dt>结果</dt><dd>{{ screen === 'S5' ? '旧选项已失效' : '待核对' }}</dd></div></dl><div class="flow-notice"><strong>不自动重试</strong><p>保留草稿与上下文。查看当前状态只读取会话，不创建运行、不重放动作。</p></div><button class="button primary" :disabled="busy || !!demo || !client.sessionId" @click="refresh">查看当前状态</button>
        </template>
        <template v-else-if="screen === 'failed' || screen === 'cancelled'">
          <h2>{{ titles[screen] }}</h2><p>{{ result?.error ?? '结束的是本次平台查询任务，不是取消业务订单。' }}</p><ResultBlocks :blocks="result?.blocks ?? []" :origin-run-id="demo ? undefined : result?.runId" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" @citation="$emit('citation', $event)" /><p class="flow-footnote">不会自动重试；可在确认当前结果后主动发起其他只读查询。</p>
        </template>
        <template v-else-if="screen === 'running'">
          <span class="badge running">{{ result?.status ? statusLabels[result.status] : '正在读取状态' }}</span><h2>{{ activityLabel }}</h2><p v-if="queueWaitLabel(result?.queueWaitMs)" class="muted small">{{ queueWaitLabel(result?.queueWaitMs) }}</p><p>请勿重复提交。排队时间只在服务端实际领取任务后提供；不推测剩余时间或完成百分比。</p><button v-if="!busy" class="button secondary" @click="refresh">查看当前状态</button>
        </template>
        <template v-else>
          <span class="feature-icon"><Icon name="headset" :size="28" /></span><h2>从一件具体查询开始</h2><p>选择订单详情、物流查询或售后资格检查。订单由后端查询，不混入演示记录。</p><span class="badge subtle">业务写入未开放</span>
        </template>
      </div>
      <aside class="panel flow-context">
        <h2>当前办理上下文</h2><span class="badge">{{ titles[screen] }}</span>
        <p>当前目的：{{ flowName }}</p><p class="muted small">{{ contextRule }}</p>
        <strong class="flow-write-warning">写入操作未开放</strong><p class="muted small">以当前会话返回的问题和选项为准，不推断未取得的信息。</p>
        <template v-if="!demo && result">
          <dl class="flow-context-ids"><dt>订单号</dt><dd>{{ orderId }}</dd></dl>
          <details class="flow-diagnostics"><summary>查询记录详情</summary><dl class="flow-context-ids"><dt>版本</dt><dd>{{ result.service?.version ?? result.interaction?.service_version ?? '尚未返回' }}</dd><dt>任务编号</dt><dd>{{ result.runId }}</dd></dl></details>
        </template>
        <button v-if="result?.interaction && !exception && !demo" class="text-button" :disabled="cancelling" @click="cancel">放弃本次澄清</button>
        <button v-if="client.sessionId && !demo && !busy && screen !== 'S5' && screen !== 'S6'" class="text-button" @click="refresh">读取当前状态</button>
        <RunDecisionSummary v-if="!demo && !exception && result" :run="state.runs.find(run => run.id === result?.runId)" />
      </aside>
    </div>
    <div v-if="screen === 'S5' || screen === 'S6'" class="panel flow-draft"><span class="eyebrow plain">输入草稿保留 · 本状态不提交</span><p>{{ question || answer || '没有已填写草稿。' }}</p></div>
    <form v-else class="panel flow-composer" @submit.prevent="start()"><label class="sr-only" for="service-question">客服查询问题</label><textarea id="service-question" v-model="question" rows="2" placeholder="描述本次只读查询，例如：查一下我的订单" :disabled="!canStart" /><div class="flow-composer-toolbar"><span class="muted small">{{ result?.displayFrozen ? '已停止本地显示，后端状态以回执为准。' : result?.interaction ? '请先回答当前问题，或放弃本次澄清。' : '仅只读客服查询 · 不上传附件、不切换身份' }}</span><button v-if="client.state?.runId && ['queued', 'running', 'cancelling'].includes(client.state?.status ?? '')" type="button" class="button secondary" :disabled="cancelling" @click="cancel">{{ cancelling ? '正在请求停止' : result?.cancelControl === 'unconfirmed' ? '重试停止' : '停止生成' }}</button><button class="button primary" :disabled="!canStart || !question.trim()">查询 <Icon name="arrow-up" :size="16" /></button></div></form>
    <p class="flow-footnote">客服状态来自后端持久化 Flow；本地确认不会修改业务数据。当前不提供跨能力插问与自动恢复任务栈。</p>
  </section>
</template>

<style scoped>
.flow-page { padding: var(--layout-content-inset); gap: var(--space-24); max-width: calc(var(--layout-service-query) + var(--layout-service-gap) + var(--layout-service-context) + var(--layout-content-inset) * 2); min-width: 0; }
.flow-banner { display: flex; align-items: center; gap: var(--space-10); border-radius: var(--radius-panel); padding: var(--space-18) var(--space-24); background: var(--color-selected); color: var(--color-primary); font-size: var(--font-table); line-height: var(--line-table); }
.flow-demo-banner { background: var(--color-warning-bg); color: var(--color-warning); }
.flow-page .page-heading h1 { font-size: var(--font-heading); line-height: var(--line-heading); margin-top: var(--space-6); }
.flow-layout { display: grid; grid-template-columns: minmax(0, var(--layout-service-query)) var(--layout-service-context); gap: var(--layout-service-gap); align-items: start; min-width: 0; }
.flow-card, .flow-context { padding: var(--space-24); display: flex; flex-direction: column; gap: var(--space-16); min-width: 0; }
.flow-card > p, .flow-context > p { font-size: var(--font-body); line-height: var(--line-body); }
.flow-options { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-16); }
.flow-card, .flow-context, .flow-slot-form { overflow-wrap: anywhere; }
.business-entry { display: flex; gap: var(--space-8); flex-wrap: wrap; }
.business-entry .button { white-space: normal; }
.flow-order-option { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-12); text-align: left; border: 1px solid var(--border); border-radius: var(--radius-panel); padding: var(--space-20); background: var(--surface); min-width: 0; overflow-wrap: anywhere; font-size: var(--font-table); line-height: var(--line-table); }
.flow-order-option:hover:not(:disabled) { border-color: var(--primary); background: var(--color-selected); }
.flow-order-option > p { font-size: var(--font-auxiliary); line-height: var(--line-auxiliary); color: var(--muted); }
.flow-message { padding: var(--space-16); border-radius: var(--radius-control); background: var(--color-muted); font-size: var(--font-body); line-height: var(--line-body); }
.flow-message p { margin-top: var(--space-8); }
.flow-details { display: flex; flex-direction: column; gap: var(--space-8); margin: 0; }
.flow-details > div { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: var(--space-16); border-radius: var(--radius-control); background: var(--color-muted); padding: var(--space-16); }
.flow-details dt { color: var(--muted); font-size: var(--font-table); line-height: var(--line-table); }
.flow-details dd { margin: 0; font-size: var(--font-table); line-height: var(--line-table); overflow-wrap: anywhere; }
.flow-notice { border: 1px solid var(--border); background: var(--color-muted); border-radius: var(--radius-panel); padding: var(--space-16); line-height: var(--line-body); }
.flow-notice strong, .flow-write-warning { font-size: var(--font-table); color: var(--warning); font-weight: var(--weight-medium); }
.flow-notice p { font-size: var(--font-auxiliary); line-height: var(--line-auxiliary); color: var(--muted); margin-top: var(--space-8); }
.flow-context-ids { display: grid; grid-template-columns: 72px minmax(0, 1fr); gap: var(--space-10); font-size: var(--font-auxiliary); line-height: var(--line-auxiliary); margin: 0; font-variant-numeric: tabular-nums; }
.flow-context-ids dt { color: var(--muted); }
.flow-context-ids dd { margin: 0; overflow-wrap: anywhere; }
.flow-context > .badge { align-self: flex-start; }
.flow-diagnostics { border-top: 1px solid var(--border); padding-top: var(--space-12); }
.flow-diagnostics summary { cursor: pointer; color: var(--muted); font-size: var(--font-auxiliary); }
.flow-diagnostics[open] summary { margin-bottom: var(--space-12); }
.flow-slot-form { display: flex; flex-direction: column; gap: var(--space-20); }
.flow-slot-form label { display: flex; flex-direction: column; gap: var(--space-8); font-size: var(--font-table); }
.flow-slot-form input { padding: var(--space-10) var(--space-12); min-height: 42px; border: 1px solid var(--border); border-radius: var(--radius-control); background: var(--surface); color: var(--text); font-size: var(--font-body); }
.flow-error { padding: var(--space-14) var(--space-18); border: 1px solid var(--color-danger-border); background: var(--color-danger-bg); border-radius: var(--radius-control); color: var(--danger); font-size: var(--font-table); overflow-wrap: anywhere; }
.flow-composer { padding: var(--space-20); display: flex; flex-direction: column; gap: var(--space-16); }
.flow-composer textarea { resize: vertical; min-height: 56px; max-height: var(--layout-composer-max); overflow-y: auto; border: 0; background: transparent; color: var(--text); font-size: var(--font-body); line-height: var(--line-body); width: 100%; }
.flow-composer-toolbar { display: flex; justify-content: space-between; align-items: center; gap: var(--space-16); }
.flow-footnote { font-size: var(--font-auxiliary); color: var(--muted); line-height: var(--line-auxiliary); }
.flow-draft { display: flex; flex-direction: column; gap: var(--space-10); overflow-wrap: anywhere; }
.flow-offline { display: flex; flex-direction: column; gap: var(--space-16); }
@media(max-width:1280px){.flow-page{padding:var(--layout-content-inset)}.flow-layout{grid-template-columns:minmax(0,1fr) var(--layout-service-context)}}
@media(max-width:1000px){.flow-layout{grid-template-columns:minmax(0,1fr)}.flow-context{order:1}.flow-context-ids{grid-template-columns:72px minmax(0,1fr)}}
@media(max-width:760px){.flow-page{padding:var(--space-24) var(--layout-content-inset-mobile)}.flow-page .page-heading{flex-direction:column}.flow-details>div{grid-template-columns:1fr;gap:var(--space-8)}.flow-composer-toolbar{align-items:flex-start;flex-direction:column}.flow-banner{padding:var(--space-16)}.flow-card,.flow-context{padding:var(--space-20)}}
</style>
