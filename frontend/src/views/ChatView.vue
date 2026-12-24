<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation, Message, Run } from '../types'
import { activeRun, askSideQuestion, business, modeLabels, navigate, pendingInput, prepare, restoreUnifiedCase, serviceCases, session, state } from '../platform'
import Icon from '../components/Icon.vue'
import Composer from '../components/Composer.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'
import ServiceCaseCard from '../components/ServiceCaseCard.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import { runActivityLabel } from '../services/run-events'

const props = defineProps<{ analytics?: boolean; selectedCitationId?: string; selectedCitationKey?: string }>()
const supportSku = computed(() => serviceCases[session.value.id]?.catalog_sku_hint ?? session.value.catalogSkuHint)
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
const features: { badgeClass: 'info' | 'success' | 'warning'; tag: string; title: string; description: string; question: string; icon: string; number: string }[] = [
  { badgeClass: 'info', tag: '资料与手册', title: '知识检索与图示溯源', description: '自动检索产品手册与企业文档，附带原文片段引用与原图证据。', question: '根据设备操作手册，说明启动前的检查事项', icon: 'book-open', number: '01' },
  { badgeClass: 'info', tag: '数据与指标', title: '经营数据自然语言分析', description: '自动生成受控只读 SQL、明细表格与趋势图表，指标口径可回溯。', question: '统计去年各地区的销售总额', icon: 'chart-column', number: '02' },
  { badgeClass: 'success', tag: '订单与售后', title: '订单、物流与资格查询', description: '在本人授权范围内查询订单状态、物流节点与售后办理条件。', question: '查询订单的物流信息', icon: 'headset', number: '03' },
  { badgeClass: 'warning', tag: '跨能力协同', title: '多源综合问题排查', description: '单次提问自动联动资料、数据与订单规则，缺依据时明确边界。', question: '查询设备订单物流，提供联网故障排查依据，并检查售后资格', icon: 'list-checks', number: '04' },
]

function choose(question: string) {
  prepare('auto', question)
  document.getElementById('task-input')?.focus()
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
  <section :class="['chat-column', { 'is-landing': landing }]">
    <div v-if="!landing" class="chat-subheader">
      <div class="chat-subheader-left">
        <h1>{{ session.title }}</h1>
        <span class="badge info">统一路由会话</span>
      </div>
      <span class="badge success">只读安全边界已启用</span>
    </div>

    <div ref="scrollRegion" class="chat-scroll" @scroll.passive="trackScroll">
      <div ref="scrollContent" class="chat-inner">
        <a v-if="supportSku" class="detail-back" :href="`#/catalog/sku/${encodeURIComponent(supportSku)}`">← 返回此型号的资料与支持</a>
        <ServiceCaseCard />

        <template v-if="landing">
          <div class="welcome-head">
            <div>
              <div class="welcome-eyebrow">AI 统一工作台 · 4 合一智能路由</div>
              <h2>一次提问，协同资料、数据与业务服务</h2>
              <p>无需手动切换模式，自动路由至知识溯源、只读问数或订单服务，所有结果附可核对依据。</p>
            </div>
            <button class="button secondary" type="button" @click="restoreUnifiedCase()">恢复上次服务问题</button>
          </div>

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
            <article v-for="message in session.messages" :key="message.id" :class="['message-row', { 'is-user': message.role === 'user' }]">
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
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding-top: 8px;
}
.welcome-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  margin-bottom: 8px;
}
.welcome-head h2 {
  margin: 0 0 6px;
  font-size: 24px;
  line-height: 1.3;
  letter-spacing: -0.025em;
  font-weight: 700;
  color: #0f172a;
}
.welcome-head p {
  margin: 0;
  font-size: 13.5px;
  color: #64748b;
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

.composer-area-wrap {
  position: relative;
  flex-shrink: 0;
}

@media (max-width: 720px) {
  .feature-grid { grid-template-columns: 1fr; }
  .chat-scroll { padding: 16px; }
  .chat-subheader { padding: 10px 16px; }
}
</style>
