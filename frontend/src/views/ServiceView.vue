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
const stageBadgeTone = computed(() => {
  if (screen.value === 'S4') return 'success'
  if (screen.value === 'S5' || screen.value === 'S6') return 'warning'
  if (screen.value === 'failed') return 'danger'
  if (screen.value === 'welcome' || screen.value === 'cancelled') return 'subtle'
  return 'info'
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
      <div class="flow-banner-left">
        <Icon name="headset" :size="17" />
        <span>{{ demo ? '离线设计演示 · 全部为合成数据 · 非业务执行结果' : connected ? '真实客服数据 · 仅只读查询 · 写入操作未开放' : '客服连接尚未就绪 · 不展示虚构查询结果' }}</span>
      </div>
      <span :class="['svc-badge', connected && !demo ? 'info' : 'warning']">
        <span class="badge-dot" aria-hidden="true"></span>
        <span>{{ connected && !demo ? '只读服务就绪' : '连接待核对' }}</span>
      </span>
    </div>

    <div class="page-heading">
      <div>
        <span class="svc-eyebrow">客服办理 · {{ demo ? '离线演示' : '服务端状态' }}</span>
        <h1 id="flow-title">{{ titles[screen] }}</h1>
        <p>{{ screen === 'S3' ? '待发起查询 · 仅在本地核对查询对象；这不是业务写入确认。' : screen === 'S5' || screen === 'S6' ? contextRule : '订单、物流、售后资格只读查询；每一步以服务端返回状态为准。' }}</p>
      </div>
      <div class="business-entry" aria-label="只读查询入口">
        <button v-for="entry in entries" :key="entry.label" type="button" class="entry-chip" :disabled="!canStart" @click="start(entry.query)">
          {{ entry.label }}
        </button>
      </div>
    </div>

    <p v-if="failure" class="flow-error" role="alert">{{ failure }}</p>

    <section v-if="offline" class="svc-panel flow-offline">
      <div>
        <h2>后端连接不可用</h2>
        <p>可以查看明确标注的合成设计状态；演示不发送业务请求。</p>
      </div>
      <div class="inline-actions">
        <button
          v-for="item in ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'] as Screen[]"
          :key="item"
          type="button"
          class="svc-btn"
          @click="demo = item; selected = item === 'S3' ? demoOptions[0]! : null"
        >
          {{ item }} {{ titles[item] }}
        </button>
        <button type="button" class="svc-btn svc-btn-text" @click="initialize">检查连接</button>
      </div>
    </section>

    <div class="flow-layout">
      <section class="svc-panel flow-card" aria-live="polite" :aria-busy="busy">
        <template v-if="screen === 'S1'">
          <div class="flow-message">
            <span class="svc-eyebrow">{{ demo ? '掌柜智元 · 演示问题' : '当前问题' }}</span>
            <p>{{ result?.interaction?.question ?? '请选择要查询的订单。以下候选均为合成示例。' }}</p>
          </div>
          <div class="flow-options">
            <button v-for="option in options" :key="option.action_id" type="button" class="flow-order-option" :disabled="locked" @click="choose(option)">
              <div class="flow-order-head">
                <strong>{{ option.label }}</strong>
                <span class="svc-badge subtle">{{ demo ? '合成示例' : '当前有效选项' }}</span>
              </div>
              <p>{{ option.description }}</p>
              <span class="flow-order-cta">选择此订单 →</span>
            </button>
          </div>
          <p class="muted-small">选择只用于当前查询；选项与当前交互版本绑定。</p>
        </template>

        <form v-else-if="screen === 'S2'" class="flow-slot-form" @submit.prevent="submitAnswer">
          <h2>{{ result?.interaction?.question ?? '请补充本次查询的信息。' }}</h2>
          <div class="field">
            <label for="service-slot">当前所需信息</label>
            <div class="input-box">
              <input id="service-slot" v-model="answer" autocomplete="off" :disabled="locked || !!demo" placeholder="仅填写当前问题要求的信息" />
            </div>
          </div>
          <p class="muted-small">仅在实际需要补充信息时显示；不从其他办理自动继承业务槽位。</p>
          <div class="inline-actions">
            <button class="svc-btn svc-btn-primary" type="submit" :disabled="locked || !answer.trim() || !!demo">继续</button>
            <button class="svc-btn" type="button" :disabled="cancelling || !!demo" @click="cancel">放弃本次澄清</button>
          </div>
        </form>

        <template v-else-if="screen === 'S3'">
          <h2>核对本次只读查询</h2>
          <dl class="flow-details">
            <div><dt>查询对象</dt><dd class="mono">{{ orderId }}</dd></div>
            <div><dt>查询内容</dt><dd>{{ flowName }}</dd></div>
            <div><dt>操作影响</dt><dd>仅读取业务信息，不修改订单</dd></div>
          </dl>
          <div class="flow-notice">
            <strong>写入操作未开放</strong>
            <p>修改收货信息、取消订单、售后提交不可用；此步仅确认只读查询对象。</p>
          </div>
          <div class="inline-actions">
            <button class="svc-btn svc-btn-primary" type="button" :disabled="locked || !!demo" @click="confirm">确认查询</button>
            <button class="svc-btn" type="button" :disabled="busy" @click="selected = null; demo = demo ? 'S1' : null">返回选择</button>
          </div>
        </template>

        <template v-else-if="screen === 'S4'">
          <div class="done-header">
            <span class="done-icon" aria-hidden="true"><Icon name="check" :size="18" /></span>
            <div>
              <h2>查询完成 · 只读</h2>
              <p class="muted-small">本次查询已结束，未修改订单，也未创建售后申请。</p>
            </div>
          </div>
          <div v-if="demo" class="flow-message">合成结果展示位置 · DEMO-ORDER-001 · 不编造真实物流轨迹。</div>
          <div v-else class="result-blocks-wrap">
            <ResultBlocks
              :blocks="result?.blocks ?? []"
              :origin-run-id="result?.runId"
              :selected-citation-id="selectedCitationId"
              :selected-citation-key="selectedCitationKey"
              @citation="$emit('citation', $event)"
            />
          </div>
          <div class="inline-actions">
            <button class="svc-btn" type="button" @click="navigate(`/sessions/${session.id}`)">返回会话 →</button>
          </div>
        </template>

        <template v-else-if="screen === 'S5' || screen === 'S6'">
          <h2>{{ titles[screen] }}</h2>
          <p>{{ screen === 'S5' ? '旧选项不可继续提交。请先读取当前会话，再使用最新问题与选项。' : '尚未取得足以确认结果的信息，不能判断成功或失败。请勿重复提交。' }}</p>
          <dl class="flow-details">
            <div><dt>查询对象</dt><dd class="mono">{{ demo ? 'DEMO-ORDER-001 · 合成示例' : orderId }}</dd></div>
            <div><dt>结果</dt><dd>{{ screen === 'S5' ? '旧选项已失效' : '待核对' }}</dd></div>
          </dl>
          <div class="flow-notice">
            <strong>不自动重试</strong>
            <p>保留草稿与上下文。查看当前状态只读取会话，不创建运行、不重放动作。</p>
          </div>
          <div class="inline-actions">
            <button class="svc-btn svc-btn-primary" type="button" :disabled="busy || !!demo || !client.sessionId" @click="refresh">查看当前状态</button>
          </div>
        </template>

        <template v-else-if="screen === 'failed' || screen === 'cancelled'">
          <h2>{{ titles[screen] }}</h2>
          <p>{{ result?.error ?? '结束的是本次平台查询任务，不是取消业务订单。' }}</p>
          <div class="result-blocks-wrap">
            <ResultBlocks
              :blocks="result?.blocks ?? []"
              :origin-run-id="demo ? undefined : result?.runId"
              :selected-citation-id="selectedCitationId"
              :selected-citation-key="selectedCitationKey"
              @citation="$emit('citation', $event)"
            />
          </div>
          <p class="muted-small">不会自动重试；可在确认当前结果后主动发起其他只读查询。</p>
        </template>

        <template v-else-if="screen === 'running'">
          <div>
            <span class="svc-badge info">
              <span class="badge-dot" aria-hidden="true"></span>
              <span>{{ result?.status ? statusLabels[result.status] : '正在读取状态' }}</span>
            </span>
          </div>
          <h2>{{ activityLabel }}</h2>
          <p v-if="queueWaitLabel(result?.queueWaitMs)" class="muted-small">{{ queueWaitLabel(result?.queueWaitMs) }}</p>
          <p>请勿重复提交。排队时间只在服务端实际领取任务后提供；不推测剩余时间或完成百分比。</p>
          <div v-if="!busy" class="inline-actions">
            <button class="svc-btn" type="button" @click="refresh">查看当前状态</button>
          </div>
        </template>

        <div v-else class="welcome-box">
          <span class="feature-icon" aria-hidden="true"><Icon name="headset" :size="24" /></span>
          <h2>从一件具体查询开始</h2>
          <p>选择上方订单详情、物流查询或售后资格检查，或在下方输入查询问题。订单由后端实时查询，不混入演示记录。</p>
          <span class="svc-badge subtle">业务写入未开放</span>
        </div>
      </section>

      <aside class="svc-panel flow-context" aria-label="当前办理上下文">
        <div class="context-row">
          <h2>当前办理上下文</h2>
          <span :class="['svc-badge', stageBadgeTone]">{{ titles[screen] }}</span>
        </div>

        <div class="context-rule-box">
          <strong>当前目的：{{ flowName }}</strong>
          <p>{{ contextRule }}</p>
        </div>

        <div class="write-warning-box">
          <strong>写入操作未开放</strong>
          <p>以当前会话返回的问题和选项为准，不推断未取得的信息。</p>
        </div>

        <template v-if="!demo && result">
          <dl class="flow-context-ids">
            <dt>订单号</dt>
            <dd>{{ orderId }}</dd>
          </dl>
          <details class="flow-diagnostics">
            <summary>查询记录详情</summary>
            <dl class="flow-context-ids">
              <dt>版本</dt>
              <dd>{{ result.service?.version ?? result.interaction?.service_version ?? '尚未返回' }}</dd>
              <dt>任务编号</dt>
              <dd>{{ result.runId }}</dd>
            </dl>
          </details>
        </template>

        <div v-if="(result?.interaction && !exception && !demo) || (client.sessionId && !demo && !busy && screen !== 'S5' && screen !== 'S6')" class="inline-actions">
          <button v-if="result?.interaction && !exception && !demo" type="button" class="svc-btn svc-btn-text" :disabled="cancelling" @click="cancel">放弃本次澄清</button>
          <button v-if="client.sessionId && !demo && !busy && screen !== 'S5' && screen !== 'S6'" type="button" class="svc-btn svc-btn-text" @click="refresh">读取当前状态</button>
        </div>

        <div v-if="!demo && !exception && result" class="decision-wrap">
          <RunDecisionSummary :run="state.runs.find(run => run.id === result?.runId)" />
        </div>
      </aside>
    </div>

    <div v-if="screen === 'S5' || screen === 'S6'" class="svc-panel flow-draft">
      <span class="svc-eyebrow">输入草稿保留 · 本状态不提交</span>
      <p>{{ question || answer || '没有已填写草稿。' }}</p>
    </div>

    <form v-else class="flow-composer" @submit.prevent="start()">
      <label class="sr-only" for="service-question">客服查询问题</label>
      <textarea id="service-question" v-model="question" rows="2" placeholder="描述本次只读查询，例如：查一下我的订单、查一下订单物流、检查售后资格" :disabled="!canStart" />
      <div class="flow-composer-toolbar">
        <span class="muted-small">{{ result?.displayFrozen ? '已停止本地显示，后端状态以回执为准。' : result?.interaction ? '请先回答当前问题，或放弃本次澄清。' : '仅只读客服查询 · 不上传附件、不切换身份' }}</span>
        <div class="inline-actions">
          <button v-if="client.state?.runId && ['queued', 'running', 'cancelling'].includes(client.state?.status ?? '')" type="button" class="svc-btn" :disabled="cancelling" @click="cancel">
            {{ cancelling ? '正在请求停止' : result?.cancelControl === 'unconfirmed' ? '重试停止' : '停止生成' }}
          </button>
          <button class="svc-btn svc-btn-primary" type="submit" :disabled="!canStart || !question.trim()">
            <span>查询</span>
            <Icon name="arrow-up" :size="15" />
          </button>
        </div>
      </div>
    </form>

    <p class="muted-small">客服状态来自后端持久化 Flow；本地确认不会修改业务数据。当前不提供跨能力插问与自动恢复任务栈。</p>
  </section>
</template>

<style scoped>
.flow-page {
  max-width: 1160px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
  min-width: 0;
}

.svc-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.svc-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.svc-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.svc-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.svc-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.svc-btn-text {
  border-color: transparent;
  background: transparent;
  color: #2563eb;
  padding: 0 6px;
  height: 30px;
}
.svc-btn-text:hover:not(:disabled) {
  background: #eff6ff;
}
.svc-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.svc-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
}
.badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.svc-badge.info { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.svc-badge.success { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.svc-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.svc-badge.danger { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }
.svc-badge.subtle { background: #f1f5f9; color: #475569; border-color: rgba(15, 23, 42, 0.09); }

.flow-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  border-radius: 8px;
  padding: 11px 16px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #1d4ed8;
  font-size: 13px;
  font-weight: 500;
}
.flow-banner.flow-demo-banner {
  background: #fffbeb;
  border-color: #fde68a;
  color: #92400e;
}
.flow-banner-left {
  display: flex;
  align-items: center;
  gap: 9px;
}

.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.svc-eyebrow {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.business-entry {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.entry-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}
.entry-chip:hover:not(:disabled) {
  border-color: #2563eb;
  background: #eff6ff;
  color: #2563eb;
}
.entry-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.flow-error {
  margin: 0;
  padding: 12px 14px;
  border: 1px solid #fecaca;
  border-left: 4px solid #dc2626;
  background: #fef2f2;
  border-radius: 8px;
  color: #b91c1c;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.flow-offline {
  padding: 18px 20px;
  display: grid;
  gap: 12px;
}
.flow-offline h2 {
  margin: 0 0 4px;
  font-size: 15px;
  color: #0f172a;
}
.flow-offline p {
  margin: 0;
  font-size: 13px;
  color: #475569;
}

.flow-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 336px;
  gap: 16px;
  align-items: start;
  min-width: 0;
}
.flow-card,
.flow-context {
  padding: 20px 22px;
  display: grid;
  gap: 16px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.flow-card h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}
.flow-card > p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.welcome-box {
  padding: 24px 12px;
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 10px;
}
.feature-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #2563eb;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.welcome-box p {
  margin: 0;
  max-width: 440px;
  color: #475569;
  font-size: 13.5px;
}

.flow-message {
  padding: 13px 15px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  font-size: 13.5px;
  color: #0f172a;
}
.flow-message p {
  margin: 4px 0 0;
}

.flow-options {
  display: grid;
  gap: 12px;
}
.flow-order-option {
  display: grid;
  gap: 6px;
  text-align: left;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 15px 16px;
  background: #ffffff;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.flow-order-option:hover:not(:disabled) {
  border-color: #2563eb;
  background: #eff6ff;
}
.flow-order-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.flow-order-option strong {
  font-size: 14px;
  color: #0f172a;
  font-weight: 600;
}
.flow-order-option p {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
}
.flow-order-cta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: #2563eb;
  margin-top: 2px;
}

.flow-slot-form {
  display: grid;
  gap: 14px;
}
.field {
  display: grid;
  gap: 6px;
}
.field label {
  font-size: 13px;
  font-weight: 500;
  color: #475569;
}
.input-box {
  display: flex;
  align-items: center;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 12px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13.5px;
  color: #0f172a;
  padding: 9px 0;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.flow-details {
  display: grid;
  gap: 8px;
  margin: 0;
}
.flow-details > div {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr);
  gap: 12px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  padding: 11px 14px;
}
.flow-details dt {
  color: #64748b;
  font-size: 12.5px;
}
.flow-details dd {
  margin: 0;
  font-size: 13.5px;
  color: #0f172a;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.flow-notice {
  border: 1px solid #fde68a;
  border-left: 4px solid #d97706;
  background: #fffbeb;
  border-radius: 8px;
  padding: 12px 14px;
  line-height: 1.5;
}
.flow-notice strong {
  display: block;
  font-size: 13px;
  color: #92400e;
  font-weight: 600;
}
.flow-notice p {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: #78350f;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.done-header {
  display: flex;
  align-items: center;
  gap: 12px;
}
.done-icon {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.result-blocks-wrap {
  min-width: 0;
}

.flow-context h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
}
.context-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.context-rule-box {
  padding: 11px 13px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 4px;
  font-size: 12.5px;
}
.context-rule-box strong {
  color: #0f172a;
}
.context-rule-box p {
  margin: 0;
  color: #475569;
}

.write-warning-box {
  padding: 10px 12px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  font-size: 12.5px;
}
.write-warning-box strong {
  display: block;
  color: #92400e;
  font-weight: 600;
}
.write-warning-box p {
  margin: 2px 0 0;
  color: #78350f;
}

.flow-context-ids {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 6px 10px;
  font-size: 12.5px;
  margin: 0;
  font-variant-numeric: tabular-nums;
}
.flow-context-ids dt {
  color: #64748b;
}
.flow-context-ids dd {
  margin: 0;
  color: #0f172a;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  overflow-wrap: anywhere;
}

.flow-diagnostics {
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  padding-top: 10px;
}
.flow-diagnostics summary {
  cursor: pointer;
  color: #475569;
  font-size: 12.5px;
  font-weight: 500;
}
.flow-diagnostics[open] summary {
  margin-bottom: 8px;
}
.decision-wrap {
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  padding-top: 12px;
}

.flow-composer {
  padding: 13px 16px;
  display: grid;
  gap: 10px;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  background: #ffffff;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.flow-composer:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.flow-composer textarea {
  width: 100%;
  min-height: 52px;
  max-height: 160px;
  resize: vertical;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 14px;
  line-height: 1.55;
  color: #0f172a;
}
.flow-composer textarea:focus,
.flow-composer textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.flow-composer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.flow-draft {
  padding: 14px 18px;
  display: grid;
  gap: 6px;
  overflow-wrap: anywhere;
}
.flow-draft p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

@media (max-width: 960px) {
  .flow-layout {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 720px) {
  .flow-details > div {
    grid-template-columns: 1fr;
    gap: 4px;
  }
  .flow-composer-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
