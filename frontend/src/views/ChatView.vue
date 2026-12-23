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
  region.scrollTo({ top: region.scrollHeight, behavior: smooth && !window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'auto' })
  lastScrollTop = region.scrollTop
}
function followContent() {
  cancelAnimationFrame(scrollFrame)
  const sessionId = session.value.id
  if (following.value) scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    if (following.value && session.value.id === sessionId) scrollToBottom()
  })
}
onMounted(() => {
  resizeObserver = new ResizeObserver(followContent)
  if (scrollContent.value) resizeObserver.observe(scrollContent.value)
  if (scrollRegion.value) resizeObserver.observe(scrollRegion.value)
  scrollToBottom()
})
onBeforeUnmount(() => { resizeObserver?.disconnect(); cancelAnimationFrame(scrollFrame) })
const landing = computed(() => !session.value.messages.length)
const features: { tone: 'indigo' | 'sky' | 'emerald' | 'amber'; tag: string; title: string; description: string; question: string; icon: string; number: string }[] = [
  { tone: 'indigo', tag: '资料与手册', title: '知识检索与图示溯源', description: '自动检索产品手册与企业文档，附带原文引用与原图证据。', question: '根据设备操作手册，说明启动前的检查事项', icon: 'book-open', number: '01' },
  { tone: 'sky', tag: '数据与指标', title: '经营数据自然语言分析', description: '自动生成只读 SQL、数据表格与趋势图表，指标口径可核对。', question: '统计去年各地区的销售总额', icon: 'chart-column', number: '02' },
  { tone: 'emerald', tag: '订单与售后', title: '订单、物流与资格查询', description: '在本人授权范围内查询订单、物流进度与售后办理条件。', question: '查询订单的物流信息', icon: 'headset', number: '03' },
  { tone: 'amber', tag: '跨能力协同', title: '多源综合问题排查', description: '单次提问自动联动资料、数据与订单规则，缺依据时明确说明。', question: '查询设备订单物流，提供联网故障排查依据，并检查售后资格', icon: 'list-checks', number: '04' },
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
  if (source === 'backend') return message ? '后端返回' : '后端任务'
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
watch(() => props.analytics, value => { if (value && !activeRun.value && !pendingInput.value) session.value.mode = 'analytics' }, { immediate: true })
</script>

<template>
  <section :class="['chat-page', { 'is-landing': landing }]">
    <div ref="scrollRegion" class="chat-scroll-region" @scroll.passive="trackScroll">
    <div ref="scrollContent" class="chat-scroll-content">
    <a v-if="supportSku" class="detail-back" :href="`#/catalog/sku/${encodeURIComponent(supportSku)}`">← 返回此型号的资料与支持</a>
    <ServiceCaseCard />
    <template v-if="landing">
      <div class="welcome-banner">
        <div class="welcome-copy">
          <span class="eyebrow">AI 统一工作台 · 4 合一智能路由</span>
          <h1>一次提问，协同资料、数据与业务服务</h1>
          <p>无需手动切换模式，系统自动路由至知识检索、经营数据分析或只读订单服务，所有结果均来自真实后端返回。</p>
        </div>
        <button class="button secondary" type="button" @click="restoreUnifiedCase()">恢复上次服务问题</button>
      </div>
      <div class="feature-grid feature-grid-unified">
        <button v-for="feature in features" :key="feature.number" :class="['feature-card', `tone-${feature.tone}`]" @click="choose(feature.question)">
          <span class="feature-heading">
            <span class="feature-icon"><Icon :name="feature.icon" :size="20" /></span>
            <span class="feature-tag">{{ feature.tag }}</span>
            <span class="feature-number">{{ feature.number }}</span>
          </span>
          <strong>{{ feature.title }}</strong>
          <span class="feature-description">{{ feature.description }}</span>
          <span class="feature-example">{{ feature.question }}<Icon name="chevron-right" :size="15" /></span>
        </button>
      </div>
      <div class="recent-section"><div class="section-heading"><h2>最近处理 <span>当前浏览器记录</span></h2><button class="text-button" @click="navigate('/tasks')">查看全部记录 <Icon name="chevron-right" :size="16" /></button></div><div v-if="state.runs.length" class="recent-list"><button v-for="run in state.runs.slice(0, 3)" :key="run.id" @click="navigate(`/tasks/${run.id}`)"><span class="recent-icon"><Icon :name="run.mode === 'analytics' ? 'chart-column' : 'file-text'" :size="18" /></span><span class="recent-copy"><span class="recent-title">{{ run.title }}</span><small>{{ sourceLabel(run.source) }}</small></span><span class="badge">{{ run.mode === 'document' ? '文档处理' : modeLabels[run.mode] }}</span><Icon name="chevron-right" :size="16" /></button></div><WorkbenchEmptyState v-else icon="list-checks" title="还没有本地任务记录" description="点击上方任意场景示例或在底部直接提问，系统将自动完成路由并保留可追溯记录。" action-label="打开任务记录" action-href="#/tasks" /></div>
    </template>
    <template v-else>
      <div class="page-heading compact"><div><span class="eyebrow">AI 统一工作台</span><h1>{{ session.title }}</h1><p>按问题自动协同资料检索、经营数据分析与授权订单服务，所有依据均可核对。</p></div><span class="badge">统一路由会话</span></div>
      <div v-if="business && business.step !== 'done'" class="pending-business"><span><Icon name="headset" :size="18" />{{ business.suspended ? '原办理已挂起' : '有待继续的办理' }}</span><button class="text-button" @click="navigate('/service')">继续办理 <Icon name="chevron-right" :size="15" /></button></div>
      <div class="messages">
        <article v-for="message in session.messages" :key="message.id" :class="['message', message.role]">
          <div class="message-avatar"><template v-if="message.role === 'user'">你</template><img v-else src="/zhanggui-icon.png" width="32" height="32" alt="" /></div>
          <div class="message-content">
            <div class="message-author">{{ message.role === 'user' ? '你' : '掌柜智元' }}<span v-if="message.role === 'assistant'" class="muted small">{{ messageSource(message) }}</span></div>
            <div v-if="message.role === 'assistant' && messageRun(message)" class="ai-trace-header">
              <RunSteps :run="messageRun(message)!" />
              <RunDecisionSummary :run="messageRun(message)" />
            </div>
            <ResultBlocks :blocks="message.blocks" :origin-run-id="citationRunId(message)" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" :streaming="message.role === 'assistant' && messageRun(message)?.status === 'running'" :display-frozen="!!messageRun(message)?.displayFrozen || !!messageRun(message)?.readDenied || messageRun(message)?.status === 'cancelling'" @citation="emit('citation', $event)" />
            <p v-if="!message.blocks.length && message.runId && ['queued', 'running'].includes(messageRun(message)?.status ?? '')" class="typing-indicator"><i></i><i></i><i></i><span>{{ messageRun(message) ? runActivityLabel(messageRun(message)!) : '等待任务执行状态' }}</span></p>
          </div>
        </article>
      </div>
      <button v-if="business && business.step !== 'done' && !pendingInput" class="text-button inline-side-question" @click="askSideQuestion()">临时查询售后说明，保留原办理</button>
    </template>
    </div>
    </div>
    <div class="chat-composer-area"><Transition name="slide-fade"><button v-if="!following" class="button secondary scroll-to-bottom" @click="scrollToBottom(true)">回到底部 <Icon name="arrow-up" :size="16" /></button></Transition><Composer :show-mode-picker="false" /></div>
  </section>
</template>
