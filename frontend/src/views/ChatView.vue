<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation, Message, Run } from '../types'
import { activeRun, askSideQuestion, business, modeLabels, navigate, pendingInput, prepare, restoreUnifiedCase, send, serviceCases, session, state } from '../platform'
import { workspaceSessionClient, type MessageFeedbackRecord } from '../services/workspaceSessionClient'
import Icon from '../components/Icon.vue'
import Composer from '../components/Composer.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'
import ServiceCaseCard from '../components/ServiceCaseCard.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import { runActivityLabel } from '../services/run-events'
import { catalogClient } from '../services/catalog'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'

const props = defineProps<{ analytics?: boolean; selectedCitationId?: string; selectedCitationKey?: string }>()
const supportSku = computed(() => serviceCases[session.value.id]?.catalog_sku_hint ?? session.value.catalogSkuHint)
const product = useCatalogRead(signal => catalogClient.detail(supportSku.value!, signal), () => supportSku.value ? `workspace-product:${supportSku.value}` : null)
const capabilities = useCatalogRead(signal => new PlatformApi(resolveBaseUrl()).getCapabilities(signal), () => 'workspace-capabilities')
const availableModes = computed(() => capabilities.data.value?.items.filter(item => item.available).map(item => item.mode) ?? [])
const emit = defineEmits<{ citation: [citation: Citation] }>()
const runsById = computed(() => new Map(state.runs.map(run => [run.id, run])))
function messageRun(message: Message) { return message.runId ? runsById.value.get(message.runId) : undefined }
function citationRunId(message: Message) {
  const run = messageRun(message)
  return run?.source === 'backend' ? run.backendRunId : undefined
}
const scrollRegion = ref<HTMLElement>()
const scrollContent = ref<HTMLElement>()
const following = ref(true)
let resizeObserver: ResizeObserver | undefined
let scrollFrame = 0
let lastScrollTop = 0

function trackScroll() {
  const region = scrollRegion.value
  if (!region) return
  if (region.scrollHeight - region.clientHeight - region.scrollTop <= 48) following.value = true
  else if (region.scrollTop < lastScrollTop - 1) following.value = false
  lastScrollTop = region.scrollTop
}
function scrollToBottom(smooth = false) {
  const region = scrollRegion.value
  if (!region) return
  following.value = true
  region.scrollTo({
    top: region.scrollHeight,
    behavior: smooth && !window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'auto',
  })
  lastScrollTop = region.scrollTop
}
function followContent() {
  cancelAnimationFrame(scrollFrame)
  const sessionId = session.value.id
  if (following.value) {
    scrollFrame = requestAnimationFrame(() => {
      scrollFrame = 0
      if (following.value && session.value.id === sessionId) scrollToBottom()
    })
  }
}

onMounted(() => {
  resizeObserver = new ResizeObserver(followContent)
  if (scrollContent.value) resizeObserver.observe(scrollContent.value)
  if (scrollRegion.value) resizeObserver.observe(scrollRegion.value)
  scrollToBottom()
})
onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  cancelAnimationFrame(scrollFrame)
})

const landing = computed(() => !session.value.messages.length)
const features = computed(() => [
  { mode: 'knowledge', badgeClass: 'info', tag: '资料与手册', title: '咨询商品使用问题', description: '先明确品牌与完整型号；回答附资料引用，缺少证据时会说明。', question: '请先确认我想咨询的商品品牌与完整型号，再根据对应资料回答使用问题。', icon: 'book-open', number: '01' },
  { mode: 'analytics', badgeClass: 'info', tag: '数据与指标', title: '查询支持的经营指标', description: '以当前开放口径进行只读查询；未支持的条件会明确提示。', question: '订单总数是多少？', icon: 'chart-column', number: '02' },
  { mode: 'service', badgeClass: 'success', tag: '订单与售后', title: '查询本人订单与物流', description: '请准备订单号；缺少信息时可在当前咨询中补充。', question: '我想查询本人订单状态和物流，请先让我提供订单号。', icon: 'headset', number: '03' },
].filter(item => availableModes.value.some(mode => mode === item.mode)))

function choose(question: string) {
  prepare('auto', question)
  document.getElementById('task-input')?.focus()
}

const copiedMsgId = ref('')
const feedbackOpenId = ref('')
const feedbackTick = ref(0)
const outputStyle = ref<'structured' | 'compact' | 'deep'>('structured')
const exportedSession = ref(false)
let copyMsgTimer: number | undefined
let exportTimer: number | undefined

async function exportSessionMarkdown() {
  const lines = [`# ${session.value.title || 'AI 工作台会话摘要'}`, '']
  for (const msg of session.value.messages) {
    const who = msg.role === 'user' ? '用户' : '掌柜智元 AI'
    const text = msg.blocks.filter(b => b.type === 'text').map(b => b.text).join('\n').trim()
    if (text) lines.push(`### ${who}`, text, '')
  }
  try {
    await navigator.clipboard.writeText(lines.join('\n'))
    exportedSession.value = true
    window.clearTimeout(exportTimer)
    exportTimer = window.setTimeout(() => { exportedSession.value = false }, 1800)
  } catch {
    // ignore
  }
}

function getFeedback(messageId: string): MessageFeedbackRecord | undefined {
  void feedbackTick.value
  return workspaceSessionClient.getFeedback(messageId)
}

async function copyAssistantMessage(message: Message) {
  const text = message.blocks
    .filter(block => block.type === 'text')
    .map(block => block.text)
    .join('\n\n')
    .trim()
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copiedMsgId.value = message.id
    window.clearTimeout(copyMsgTimer)
    copyMsgTimer = window.setTimeout(() => {
      if (copiedMsgId.value === message.id) copiedMsgId.value = ''
    }, 1400)
  } catch {
    // ignore
  }
}

function regenerateFrom(messageIndex: number) {
  if (activeRun.value) return
  for (let i = messageIndex - 1; i >= 0; i -= 1) {
    const prev = session.value.messages[i]
    if (prev?.role === 'user') {
      const prompt = prev.blocks.filter(b => b.type === 'text').map(b => b.text).join('\n').trim()
      if (prompt) {
        session.value.draft = prompt
        void send()
      }
      break
    }
  }
}

function rateMessage(messageId: string, rating: 'up' | 'down') {
  if (rating === 'up') {
    workspaceSessionClient.saveFeedback(messageId, { rating: 'up' })
    if (feedbackOpenId.value === messageId) feedbackOpenId.value = ''
    feedbackTick.value += 1
  } else {
    feedbackOpenId.value = feedbackOpenId.value === messageId ? '' : messageId
  }
}

function submitDownReason(messageId: string, reason: 'missing_citation' | 'inaccurate' | 'incomplete') {
  workspaceSessionClient.saveFeedback(messageId, { rating: 'down', reason })
  feedbackOpenId.value = ''
  feedbackTick.value += 1
}

function followUpsFor(message: Message): string[] {
  const run = messageRun(message)
  if (!run || run.status !== 'completed') return []
  const mode = run.mode
  if (mode === 'analytics') {
    return ['按月份拆分上述指标的变化趋势', '导出该分析对应的只读 SQL 口径说明']
  }
  if (mode === 'service') {
    return ['核对关联订单的物流签收时间与售后窗口', '查看该型号已发布手册的故障排查步骤']
  }
  return ['补充列出本回答引用的手册页码与关键参数', '对比同品类其他型号的关键差异项']
}

function sendFollowUp(question: string) {
  if (activeRun.value) return
  session.value.draft = question
  void send()
}
function messageSource(message: Message): string {
  if (!message.runId) return ''
  const run = messageRun(message)
  if (!run) return ''
  return sourceLabel(run.source, true)
}
function sourceLabel(source: Run['source'], message = false): string {
  if (source === 'backend') return message ? '后端返回 · 自动路由' : '后端任务'
  if (source === 'demo') return message ? '演示内容' : '演示记录'
  return '来源未标注'
}

watch(() => session.value.id, async id => {
  cancelAnimationFrame(scrollFrame)
  scrollFrame = 0
  following.value = true
  lastScrollTop = 0
  await nextTick()
  if (session.value.id === id) scrollToBottom()
})
watch(() => props.analytics, value => {
  if (value && !activeRun.value && !pendingInput.value) session.value.mode = 'analytics'
}, { immediate: true })
</script>

<template>
  <section :class="['chat-column', { 'is-landing': landing, 'is-compact': outputStyle === 'compact', 'is-deep': outputStyle === 'deep' }]">
    <header v-if="!landing" class="chat-view-toolbar" aria-label="AI 输出视图控制">
      <div class="chat-view-title">
        <strong>{{ session.title || '统一路由会话' }}</strong>
        <span class="view-pill">只读安全边界</span>
      </div>
      <div class="chat-view-controls">
        <div class="style-seg" role="tablist" aria-label="AI 输出视图">
          <button type="button" :class="{ active: outputStyle === 'structured' }" @click="outputStyle = 'structured'">标准结构化</button>
          <button type="button" :class="{ active: outputStyle === 'compact' }" @click="outputStyle = 'compact'">紧凑视图</button>
          <button type="button" :class="{ active: outputStyle === 'deep' }" @click="outputStyle = 'deep'">深度溯源</button>
        </div>
        <button type="button" class="export-md-btn" @click="exportSessionMarkdown">
          <Icon :name="exportedSession ? 'check' : 'download'" :size="13" />
          <span>{{ exportedSession ? '已复制摘要' : '导出摘要' }}</span>
        </button>
      </div>
    </header>
    <div ref="scrollRegion" class="chat-scroll" @scroll.passive="trackScroll">
      <div ref="scrollContent" class="chat-inner">
        <section v-if="supportSku" class="consultation-context" aria-label="当前咨询商品"><strong>当前商品：{{ product.data.value ? `${product.data.value.brand} ${product.data.value.model_code}` : supportSku }}</strong><p>{{ product.data.value?.name ?? '商品详情尚未取得，当前咨询仍保留原商品标识。' }}</p><a class="detail-back" :href="`#/catalog/sku/${encodeURIComponent(supportSku)}`">查看商品与资料</a><p>继续提问将沿用此商品。切换商品请从商品目录新建咨询，运行中的任务不会改变范围。</p></section>
        <ServiceCaseCard />

        <template v-if="landing">
          <div class="welcome-head">
            <span class="welcome-eyebrow">掌柜智元 · 多能力统一路由工作台</span>
            <h1>一次提问，联动知识溯源、经营问数与订单核验</h1>
            <p>系统自动识别意图并规划执行链路，所有技术规格、SQL 指标与售后规则均附带可核验的原始依据与只读边界。</p>
            <div class="welcome-actions">
              <button class="button secondary" type="button" @click="restoreUnifiedCase()">恢复上次服务问题</button>
            </div>
          </div>

          <p v-if="capabilities.error.value" role="status">可用场景暂未取得，请重新读取。<button class="text-button" @click="capabilities.refresh">重新读取</button></p>
          <div class="feature-grid">
            <button v-for="feature in features" :key="feature.number" type="button" class="feature-card" @click="choose(feature.question)">
              <div class="feature-top">
                <span class="feature-icon"><Icon :name="feature.icon" :size="16" /></span>
                <span :class="['badge', feature.badgeClass]">{{ feature.tag }}</span>
                <span class="feature-num">{{ feature.number }}</span>
              </div>
              <strong>{{ feature.title }}</strong>
              <p>{{ feature.description }}</p>
              <span class="feature-example">
                <span>{{ feature.question }}</span>
                <span aria-hidden="true">→</span>
              </span>
            </button>
          </div>

          <section class="recent-card" aria-label="最近处理记录">
            <div class="recent-head">
              <h3>最近处理记录</h3>
              <button class="text-button" type="button" @click="navigate('/tasks')">查看全部记录 <Icon name="chevron-right" :size="14" /></button>
            </div>
            <template v-if="state.runs.length">
              <button v-for="run in state.runs.slice(0, 3)" :key="run.id" type="button" class="recent-row" @click="navigate(`/tasks/${run.id}`)">
                <span :class="['status-dot', run.status === 'completed' ? 'completed' : run.status]" aria-hidden="true"></span>
                <span class="recent-title">{{ run.title }}</span>
                <span class="badge info">{{ run.mode === 'document' ? '文档处理' : modeLabels[run.mode] }}</span>
                <span class="recent-time">{{ run.createdAt }}</span>
              </button>
            </template>
            <div v-else class="recent-empty">
              <WorkbenchEmptyState icon="list-checks" title="还没有本地任务记录" description="点击上方任意场景示例或在底部直接提问，系统将自动完成路由并保留可追溯记录。" action-label="打开任务记录" action-href="#/tasks" />
            </div>
          </section>
        </template>

        <template v-else>
          <div v-if="business && business.step !== 'done'" class="pending-business">
            <span><Icon name="headset" :size="18" />{{ business.suspended ? '原办理已挂起' : '有待继续的办理' }}</span>
            <button class="text-button" type="button" @click="navigate('/service')">继续办理 <Icon name="chevron-right" :size="15" /></button>
          </div>

          <div class="messages-stack">
            <article v-for="(message, msgIdx) in session.messages" :key="message.id" :class="['message-row', { 'is-user': message.role === 'user' }]">
              <template v-if="message.role === 'user'">
                <div class="user-bubble">
                  <ResultBlocks :blocks="message.blocks" />
                </div>
              </template>
              <template v-else>
                <div class="avatar is-ai"><img src="/zhanggui-icon.png" width="30" height="30" alt="" /></div>
                <div class="ai-body">
                  <div class="ai-meta">掌柜智元 <span>{{ messageSource(message) }}</span></div>
                  <div v-if="messageRun(message)" class="ai-trace-stack">
                    <RunSteps :run="messageRun(message)!" />
                    <RunDecisionSummary :run="messageRun(message)" />
                  </div>
                  <div class="answer-card">
                    <ResultBlocks
                      :blocks="message.blocks"
                      :origin-run-id="citationRunId(message)"
                      :selected-citation-id="selectedCitationId"
                      :selected-citation-key="selectedCitationKey"
                      :streaming="messageRun(message)?.status === 'running'"
                      :display-frozen="!!messageRun(message)?.displayFrozen || !!messageRun(message)?.readDenied || messageRun(message)?.status === 'cancelling'"
                      @citation="emit('citation', $event)"
                    />
                  </div>
                  <p v-if="!message.blocks.length && message.runId && ['queued', 'running'].includes(messageRun(message)?.status ?? '')" class="typing-indicator">
                    <i></i><i></i><i></i><span>{{ messageRun(message) ? runActivityLabel(messageRun(message)!) : '等待任务执行状态' }}</span>
                  </p>

                  <!-- Message Action Bar & Tiered Feedback -->
                  <div v-if="message.blocks.length && messageRun(message)?.status === 'completed'" class="msg-actions">
                    <button type="button" class="msg-act-btn" @click="copyAssistantMessage(message)">
                      {{ copiedMsgId === message.id ? '已复制 ✓' : '复制回答' }}
                    </button>
                    <button type="button" class="msg-act-btn" :disabled="!!activeRun" @click="regenerateFrom(msgIdx)">
                      重新生成
                    </button>
                    <button
                      type="button"
                      :class="['msg-act-btn', { 'is-active': getFeedback(message.id)?.rating === 'up' }]"
                      @click="rateMessage(message.id, 'up')"
                    >
                      {{ getFeedback(message.id)?.rating === 'up' ? '👍 感谢反馈' : '👍 有帮助' }}
                    </button>
                    <button
                      type="button"
                      :class="['msg-act-btn', { 'is-active': getFeedback(message.id)?.rating === 'down' }]"
                      @click="rateMessage(message.id, 'down')"
                    >
                      👎 需改进
                    </button>
                  </div>

                  <div v-if="feedbackOpenId === message.id" class="feedback-row">
                    <span>哪里不够准确？</span>
                    <button type="button" class="msg-act-btn" @click="submitDownReason(message.id, 'missing_citation')">缺少出处</button>
                    <button type="button" class="msg-act-btn" @click="submitDownReason(message.id, 'inaccurate')">结论不准确</button>
                    <button type="button" class="msg-act-btn" @click="submitDownReason(message.id, 'incomplete')">步骤不完整</button>
                  </div>
                  <div v-else-if="getFeedback(message.id)?.rating === 'down'" class="feedback-done">
                    已记录改进反馈，感谢帮助优化检索质量 ✓
                  </div>

                  <!-- Follow-up Suggestions (only on latest completed assistant message) -->
                  <div v-if="msgIdx === session.messages.length - 1 && followUpsFor(message).length" class="followup-row">
                    <button
                      v-for="fu in followUpsFor(message)"
                      :key="fu"
                      type="button"
                      class="followup-chip"
                      :disabled="!!activeRun"
                      @click="sendFollowUp(fu)"
                    >
                      {{ fu }} →
                    </button>
                  </div>
                </div>
              </template>
            </article>
          </div>

          <button v-if="business && business.step !== 'done' && !pendingInput" class="text-button inline-side-question" type="button" @click="askSideQuestion()">临时查询售后说明，保留原办理</button>
        </template>
      </div>
    </div>

    <div class="composer-area-wrap">
      <Transition name="slide-fade">
        <button v-if="!following" class="button secondary scroll-to-bottom" type="button" @click="scrollToBottom(true)">回到底部 <Icon name="arrow-up" :size="16" /></button>
      </Transition>
      <Composer :show-mode-picker="false" />
    </div>
  </section>
</template>

<style scoped>
.consultation-context { padding: 16px; border: 1px solid var(--color-primary-border); border-radius: 12px; background: var(--color-selected); color: var(--color-text); }
.consultation-context p { margin: 8px 0; color: var(--color-secondary); }
.chat-column {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #f8fafc;
}

.chat-subheader {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 24px;
  background: #f8fafc;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  flex-shrink: 0;
}
.chat-subheader-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.chat-subheader h1 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.chat-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px 24px 16px;
}
.chat-inner {
  width: 100%;
  max-width: 820px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.welcome-head {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
  padding: 16px 0 8px;
}
.welcome-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  font-size: 12px;
  font-weight: 600;
  color: #1d4ed8;
}
.welcome-head h1 {
  margin: 0;
  font-size: clamp(22px, 2.4vw, 28px);
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.welcome-head p {
  margin: 0;
  max-width: 620px;
  font-size: 13.5px;
  line-height: 1.65;
  color: #475569;
}
.welcome-actions {
  margin-top: 4px;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.feature-card {
  text-align: left;
  padding: 16px;
  border-radius: 12px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
  display: grid;
  gap: 8px;
  cursor: pointer;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.feature-card:hover {
  border-color: #bfdbfe;
  background: #fafcff;
}
.feature-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.feature-icon {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #2563eb;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.feature-num {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 11px;
  color: #94a3b8;
}
.feature-card strong {
  font-size: 14px;
  color: #0f172a;
}
.feature-card p {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: #64748b;
}
.feature-example {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  font-size: 12px;
  color: #2563eb;
  font-weight: 500;
}

.recent-card {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  overflow: hidden;
}
.recent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
}
.recent-head h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}
.recent-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 16px;
  border: 0;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
  text-align: left;
  cursor: pointer;
  transition: background-color 140ms ease;
}
.recent-row:last-child { border-bottom: 0; }
.recent-row:hover { background: #f8fafc; }
.recent-title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  color: #0f172a;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.recent-time {
  font-family: var(--font-mono);
  font-size: 11.5px;
  color: #94a3b8;
  flex-shrink: 0;
}
.recent-empty {
  padding: 16px;
}

.messages-stack {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.message-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}
.message-row.is-user {
  justify-content: flex-end;
}
.avatar {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  overflow: hidden;
  flex-shrink: 0;
}
.avatar img {
  display: block;
  width: 30px;
  height: 30px;
  object-fit: cover;
}
.user-bubble {
  max-width: 78%;
  padding: 11px 15px;
  border-radius: 12px 12px 3px 12px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #0f172a;
  font-size: 14px;
  line-height: 1.6;
}
.user-bubble :deep(.result-blocks) {
  padding: 0;
  border: 0;
  background: transparent;
}
.user-bubble :deep(.copy-answer) {
  display: none;
}

.ai-body {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 10px;
}
.ai-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: #0f172a;
}
.ai-meta span {
  font-size: 11.5px;
  font-weight: 400;
  color: #64748b;
}
.ai-trace-stack {
  display: grid;
  gap: 8px;
}
.answer-card {
  padding: 16px 18px;
  border-radius: 12px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
}
.answer-card :deep(.result-blocks) {
  padding: 0;
  border: 0;
  background: transparent;
}

.msg-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.msg-act-btn {
  height: 27px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 130ms ease, color 130ms ease, border-color 130ms ease;
}
.msg-act-btn:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}
.msg-act-btn.is-active {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #1d4ed8;
  font-weight: 600;
}
.msg-act-btn:disabled { opacity: 0.45; cursor: not-allowed; }

.feedback-row {
  padding: 8px 12px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #475569;
}
.feedback-done {
  font-size: 12px;
  font-weight: 600;
  color: #15803d;
}

.followup-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-top: 2px;
}
.followup-chip {
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12.5px;
  cursor: pointer;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}
.followup-chip:hover:not(:disabled) {
  border-color: #2563eb;
  color: #1d4ed8;
  background: #eff6ff;
}
.followup-chip:disabled { opacity: 0.45; cursor: not-allowed; }

.chat-view-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 24px;
  background: #ffffff;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
  flex-shrink: 0;
}
.chat-view-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.chat-view-title strong {
  font-size: 13px;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 360px;
}
.view-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.chat-view-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.style-seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.08);
}
.style-seg button {
  border: 0;
  background: transparent;
  padding: 4px 9px;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 500;
  color: #475569;
  cursor: pointer;
}
.style-seg button.active {
  background: #ffffff;
  color: #2563eb;
  font-weight: 600;
}
.export-md-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.export-md-btn:hover {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}
.chat-column.is-compact .chat-inner {
  gap: 12px;
}

.composer-area-wrap {
  position: relative;
  flex-shrink: 0;
  width: 100%;
  max-width: 868px;
  margin: 0 auto;
  padding: 0 24px 8px;
  box-sizing: border-box;
}

@media (max-width: 720px) {
  .feature-grid { grid-template-columns: 1fr; }
  .chat-scroll { padding: 16px; }
  .chat-view-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 24px;
  background: #ffffff;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
  flex-shrink: 0;
}
.chat-view-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.chat-view-title strong {
  font-size: 13px;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 360px;
}
.view-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.chat-view-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.style-seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.08);
}
.style-seg button {
  border: 0;
  background: transparent;
  padding: 4px 9px;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 500;
  color: #475569;
  cursor: pointer;
}
.style-seg button.active {
  background: #ffffff;
  color: #2563eb;
  font-weight: 600;
}
.export-md-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #334155;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.export-md-btn:hover {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}
.chat-column.is-compact .chat-inner {
  gap: 12px;
}

.composer-area-wrap { padding: 0 12px 8px; }
}
</style>
