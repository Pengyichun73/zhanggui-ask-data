<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { citationKey, markerKey, messageOrigin, type AnswerCitation } from '../services/citations'
import { figureReferences } from '../services/figures'
import { prefersReducedMotion } from '../services/motion'
import type { Citation, Message, Run } from '../types'
import {
  activeRun,
  earlierMessages,
  messageCursors,
  askSideQuestion,
  business,
  copy,
  modeLabels,
  navigate,
  pendingInput,
  notify,
  restoreUnifiedCase,
  serviceCases,
  session,
  state,
} from '../platform'
import Icon from '../components/Icon.vue'
import Composer from '../components/Composer.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'
import ServiceCaseCard from '../components/ServiceCaseCard.vue'
import RecentWorkspaceRuns from '../components/workspace/RecentWorkspaceRuns.vue'
import { promptsForMode } from '../services/workspace-prompts'
import AnimatedGraphic from '../components/ui/AnimatedGraphic.vue'
import { runActivityLabel } from '../services/run-events'
import {
  isPromptPinned,
  loadWorkspaceHub,
  removeRecentEntity,
  togglePinPromptTemplate,
  unpinPromptTemplate,
  workspaceHub,
} from '../services/workspace-hub'
import { catalogEnabled } from '../features/catalog/features'

const props = defineProps<{
  analytics?: boolean
  selectedSource?: AnswerCitation
  outputView?: 'structured' | 'compact' | 'deep'
  locateCitationTarget?: { item: AnswerCitation; seq: number }
}>()
const supportSku = computed(() => serviceCases[session.value.id]?.catalog_sku_hint ?? session.value.catalogSkuHint)
const supportScopeLabel = computed(() => {
  const brand = session.value.catalogBrandHint?.trim()
  const model = session.value.catalogModelHint?.trim()
  return [brand, model].filter(Boolean).join(' ')
})
const emit = defineEmits<{ citation: [citation: Citation, run?: Run, message?: Message]; preview: [citation: Citation, run?: Run, message?: Message]; openMcpImport: [] }>()
const runsById = computed(() => new Map(state.runs.map(run => [run.id, run])))

function messageRun(message: Message) {
  return message.runId ? runsById.value.get(message.runId) : undefined
}
function citationRunId(message: Message) {
  return messageOrigin(message, messageRun(message))
}

const currentOutputView = computed(() => props.outputView ?? 'structured')

const scrollRegion = ref<HTMLElement>()
const loadingEarlier = ref(false)
const earlierError = ref('')
let earlierRead: AbortController | undefined
function stopEarlier() {
  earlierRead?.abort()
  earlierRead = undefined
  loadingEarlier.value = false
  earlierError.value = ''
}
watch(() => session.value.id, stopEarlier)
onBeforeUnmount(stopEarlier)
async function loadEarlier() {
  const region = scrollRegion.value
  if (!region || loadingEarlier.value) return
  const request = earlierRead = new AbortController()
  loadingEarlier.value = true
  earlierError.value = ''
  pauseFollow()
  const top = region.getBoundingClientRect().top
  const anchor = Array.from(region.querySelectorAll<HTMLElement>('.message-row'))
    .find(row => row.getBoundingClientRect().bottom > top)
  const anchorTop = anchor?.getBoundingClientRect().top
  const offset = region.scrollHeight - region.scrollTop
  try {
    await earlierMessages(request.signal)
    await nextTick()
    if (!request.signal.aborted) {
      region.scrollTop = anchor?.isConnected && anchorTop !== undefined
        ? region.scrollTop + anchor.getBoundingClientRect().top - anchorTop : region.scrollHeight - offset
      lastScrollTop = region.scrollTop
    }
  } catch {
    if (!request.signal.aborted) earlierError.value = '暂时无法读取更早的消息，请重试。'
  } finally {
    if (request === earlierRead) loadingEarlier.value = false
  }
}
const scrollContent = ref<HTMLElement>()
const following = ref(true)
let resizeObserver: ResizeObserver | undefined
let scrollFrame = 0
let lastScrollTop = 0

function trackScroll() {
  const region = scrollRegion.value
  if (!region) return
  if (landing.value) return
  const wasFollowing = following.value
  const distance = region.scrollHeight - region.clientHeight - region.scrollTop
  if (distance <= 1) following.value = true
  else if (region.scrollTop < lastScrollTop) pauseFollow()
  else if (region.scrollTop > lastScrollTop && distance <= 48) following.value = true
  lastScrollTop = region.scrollTop
  if (!wasFollowing && following.value) followContent()
}
function pauseFollow() {
  following.value = false
  cancelAnimationFrame(scrollFrame)
  scrollFrame = 0
}
function onWheel(event: WheelEvent) {
  if (event.deltaY >= 0 || !scrollRegion.value?.scrollTop) return
  const target = event.target instanceof Element ? event.target.closest('.table-scroll, pre, textarea') : null
  if (!target?.scrollTop) pauseFollow()
}
function scrollToBottom(smooth = false) {
  const region = scrollRegion.value
  if (!region) return
  following.value = true
  if (smooth) region.focus({ preventScroll: true })
  if (smooth && !prefersReducedMotion()) return followContent()
  region.scrollTop = region.scrollHeight
  lastScrollTop = region.scrollTop
}
function followContent() {
  if (landing.value || !following.value || scrollFrame) return
  const sessionId = session.value.id
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    const region = scrollRegion.value
    if (!region || !following.value || session.value.id !== sessionId) return
    if (region.scrollTop < lastScrollTop) return trackScroll()
    const gap = region.scrollHeight - region.clientHeight - region.scrollTop
    if (gap <= 1 || prefersReducedMotion()) return scrollToBottom()
    region.scrollTop += Math.max(1, gap * 0.36)
    lastScrollTop = region.scrollTop
    followContent()
  })
}

onMounted(() => {
  loadWorkspaceHub(true)
  resizeObserver = new ResizeObserver(followContent)
  if (scrollContent.value) resizeObserver.observe(scrollContent.value)
  if (scrollRegion.value) resizeObserver.observe(scrollRegion.value)
  if (!landing.value) scrollToBottom()
})
onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  cancelAnimationFrame(scrollFrame)
  if (copiedMessageTimer) window.clearTimeout(copiedMessageTimer)
})

const landing = computed(() => !session.value.messages.length)
const features = computed(() => promptsForMode(session.value.mode))
const recentHubItems = computed(() =>
  workspaceHub.recent.filter(item => item.kind !== 'page' && (item.kind !== 'sku' || catalogEnabled)).slice(0, 6),
)
const hasHubContent = computed(() => workspaceHub.pinned.length > 0 || recentHubItems.value.length > 0)

const copiedMessageId = ref('')
let copiedMessageTimer: number | undefined

function messageMarkdown(message: Message): string {
  const figures = message.blocks.flatMap(block => block.type === 'figure_gallery' ? block.figures : [])
  return message.blocks
    .map(block => {
      if (block.type === 'text') return figureReferences(block.text, figures)
      if (block.type === 'sql') return `\`\`\`sql\n${block.sql}\n\`\`\``
      return ''
    })
    .filter(Boolean)
    .join('\n\n')
    .trim()
}

function messageCitations(message: Message): Citation[] {
  return message.blocks.flatMap(block => (block.type === 'citation' ? [block.citation] : []))
}

function precedingUserPrompt(messageId: string): string {
  const list = session.value.messages
  const index = list.findIndex(item => item.id === messageId)
  for (let cursor = index - 1; cursor >= 0; cursor--) {
    const item = list[cursor]
    if (item?.role !== 'user') continue
    const text = item.blocks
      .map(block => (block.type === 'text' ? block.text : ''))
      .join('\n')
      .trim()
    if (text) return text
  }
  return ''
}

async function copyMessageMarkdown(message: Message) {
  const content = messageMarkdown(message)
  if (!content) return
  if (!await copy(content)) return
  copiedMessageId.value = message.id
  if (copiedMessageTimer) window.clearTimeout(copiedMessageTimer)
  copiedMessageTimer = window.setTimeout(() => {
    if (copiedMessageId.value === message.id) copiedMessageId.value = ''
  }, 1800)
}

function inspectMessageCitations(message: Message) {
  const list = messageCitations(message)
  const first = list[0]
  if (!first) return
  emit('citation', { ...first, originRunId: citationRunId(message) ?? undefined }, messageRun(message), message)
}

function reaskFromMessage(message: Message) {
  const prompt = precedingUserPrompt(message.id)
  if (prompt) choose(prompt)
}

function choose(question: string) {
  if (pendingInput.value || activeRun.value) return
  if (session.value.draft.trim() && session.value.draft !== question) {
    notify('已保留正在编辑的内容，清空输入框后可填入问题。')
  } else {
    session.value.draft = question
  }
  document.getElementById('task-input')?.focus()
}
function messageSource(message: Message): string {
  const run = messageRun(message)
  if (!run) return ''
  if (run.source === 'demo') return '演示内容'
  return run.mode === 'document' ? '文档处理' : modeLabels[run.mode]
}

watch(
  () => props.locateCitationTarget?.seq,
  async () => {
    const request = props.locateCitationTarget
    if (!request || request.item.sessionId !== session.value.id) return
    const { item } = request
    pauseFollow()
    const cursors = new Set<string>()
    while (!session.value.messages.some(message => message.id === item.messageId)) {
      const cursor = messageCursors[session.value.id]
      if (!cursor || cursors.has(cursor) || loadingEarlier.value) break
      cursors.add(cursor)
      await loadEarlier()
      if (earlierError.value || request !== props.locateCitationTarget) break
    }
    await nextTick()
    if (request !== props.locateCitationTarget || session.value.id !== item.sessionId) return
    const message = session.value.messages.find(entry => entry.id === item.messageId)
    const run = message && messageRun(message)
    if (!message || run?.readDenied || run?.displayFrozen || run?.status === 'cancelling'
      || citationRunId(message) !== item.originRunId || item.ambiguous) {
      notify('无法唯一核对原答复或原任务。')
      return
    }
    const row = Array.from(scrollRegion.value?.querySelectorAll<HTMLElement>('[data-message-id]') ?? [])
      .find(el => el.dataset.messageId === item.messageId)
    const buttons = Array.from(row?.querySelectorAll<HTMLElement>('[data-citation-key]') ?? [])
      .filter(el => el.dataset.citationKey === citationKey(item))
    const match = buttons.find(el => item.position ? el.dataset.marker === markerKey(item) : !el.dataset.marker)
    if (!match) {
      notify('该处引用尚未显示或已更新，请重新选择。')
      return
    }
    match.focus({ preventScroll: true })
    match.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center' })
    const host = match.closest<HTMLElement>('.answer-card') ?? match
    host.classList.remove('is-citation-located')
    void host.offsetWidth
    host.classList.add('is-citation-located')
    window.setTimeout(() => { host.classList.remove('is-citation-located') }, 1650)
  },
)
watch(
  () => session.value.id,
  async id => {
    cancelAnimationFrame(scrollFrame)
    scrollFrame = 0
    following.value = true
    lastScrollTop = 0
    await nextTick()
    if (session.value.id !== id) return
    if (landing.value) scrollRegion.value?.scrollTo({ top: 0 })
    else scrollToBottom()
  },
)
watch(
  () => session.value.messages.length,
  (nextLength, prevLength) => {
    if (!loadingEarlier.value && nextLength > prevLength) {
      const latest = session.value.messages[nextLength - 1]
      if (latest?.role === 'user') {
        void nextTick(() => scrollToBottom(true))
      }
    }
  },
)
watch(
  () => props.analytics,
  value => {
    if (value && !activeRun.value && !pendingInput.value) session.value.mode = 'analytics'
  },
  { immediate: true },
)
</script>

<template>
  <section :class="['chat-column', { 'is-landing': landing, 'is-compact': currentOutputView === 'compact' }]">
    <div ref="scrollRegion" class="chat-scroll" role="region" aria-label="会话消息" tabindex="0" @scroll.passive="trackScroll" @wheel.passive="onWheel">
      <div ref="scrollContent" class="chat-inner">
        <button v-if="messageCursors[session.id]" class="button secondary" :disabled="loadingEarlier" @click="loadEarlier">
          {{ loadingEarlier ? '正在读取…' : '加载更早的消息' }}
        </button>
        <p v-if="earlierError" role="alert">{{ earlierError }}</p>
        <a v-if="supportSku" class="detail-back" :href="`#/catalog/sku/${encodeURIComponent(supportSku)}`">
          <Icon name="arrow-left" :size="14" />
          <span>返回此型号的资料与支持</span>
        </a>
        <div v-if="supportScopeLabel" class="support-scope-banner" role="status">
          <Icon name="book-open" :size="14" />
          <span>正在咨询：{{ supportScopeLabel }}</span>
          <small>回答仅使用当前商品的已发布资料</small>
        </div>
        <ServiceCaseCard />

        <template v-if="landing">
          <div class="welcome-head">
            <div>
              <span class="welcome-eyebrow">{{ modeLabels[session.mode] }}</span>
              <h2 class="atelier-serif welcome-title">今天想了解什么？</h2>
              <p>直接输入问题，或选择下方示例。示例只填入草稿，发送前可以修改。</p>
            </div>
            <button v-if="session.mode === 'auto'" class="button secondary" type="button" @click="restoreUnifiedCase()">恢复上次服务问题</button>
          </div>

          <section v-if="hasHubContent" class="workspace-hub" aria-label="工作台快捷工作区">
            <div v-if="workspaceHub.pinned.length" class="hub-group">
              <div class="hub-group-head">
                <span class="hub-label">置顶常用模板</span>
                <span class="hub-count mono">{{ workspaceHub.pinned.length }}</span>
              </div>
              <div class="hub-chip-list">
                <div v-for="pin in workspaceHub.pinned" :key="pin.id" class="hub-chip">
                  <button type="button" class="hub-chip-main" @click="choose(pin.prompt)">
                    <span class="hub-chip-tag">{{ pin.label }}</span>
                    <span class="hub-chip-text">{{ pin.prompt }}</span>
                  </button>
                  <button
                    type="button"
                    class="hub-chip-remove"
                    :aria-label="`取消置顶：${pin.label}`"
                    @click="unpinPromptTemplate(pin.id)"
                  >
                    ×
                  </button>
                </div>
              </div>
            </div>
            <div v-if="recentHubItems.length" class="hub-group">
              <div class="hub-group-head">
                <span class="hub-label">最近访问</span>
                <span class="hub-count mono">{{ recentHubItems.length }}</span>
              </div>
              <div class="hub-chip-list">
                <div v-for="item in recentHubItems" :key="`${item.kind}:${item.id}`" class="hub-chip">
                  <a class="hub-chip-main" :href="`#${item.path}`">
                    <span class="hub-chip-tag">{{ item.kind === 'sku' ? 'SKU' : '文档' }}</span>
                    <span class="hub-chip-text">{{ item.label }}</span>
                  </a>
                  <button
                    type="button"
                    class="hub-chip-remove"
                    :aria-label="`移除最近访问：${item.label}`"
                    @click="removeRecentEntity(item.kind, item.id)"
                  >
                    ×
                  </button>
                </div>
              </div>
            </div>
          </section>

          <section class="feature-grid" aria-label="提问示例">
            <div v-for="feature in features" :key="feature.text" class="prompt-tile">
              <button type="button" class="prompt-main" @click="choose(feature.text)">
                <span class="prompt-kind"><Icon :name="feature.icon" :size="16" />{{ feature.tag }}</span>
                <strong>{{ feature.title }}</strong>
                <span>{{ feature.text }}</span>
              </button>
              <button
                type="button" class="feature-pin-btn"
                :class="{ 'is-pinned': isPromptPinned(feature.text) }"
                :aria-pressed="isPromptPinned(feature.text)"
                :aria-label="'置顶示例 ' + feature.title"
                :title="isPromptPinned(feature.text) ? '取消置顶' : '置顶示例'"
                @click="togglePinPromptTemplate(feature.title, feature.text)"
              >{{ isPromptPinned(feature.text) ? '★' : '☆' }}</button>
            </div>
          </section>
          <RecentWorkspaceRuns />
        </template>

        <template v-else>
          <div v-if="business && business.step !== 'done'" class="pending-business">
            <span><Icon name="headset" :size="18" />{{ business.suspended ? '原办理已挂起' : '有待继续的办理' }}</span>
            <button class="text-button" type="button" @click="navigate('/service')">
              <span>继续办理</span>
              <Icon name="chevron-right" :size="15" />
            </button>
          </div>

          <div class="messages-stack">
            <article
              v-for="message in session.messages"
              :key="message.id"
              :data-message-id="message.id"
              :class="['message-row', { 'is-user': message.role === 'user' }]"
            >
              <template v-if="message.role === 'user'">
                <div class="user-bubble">
                  <ResultBlocks :blocks="message.blocks" />
                </div>
              </template>
              <template v-else>
                <div class="avatar is-ai">
                  <img src="/zhanggui-icon.png" width="30" height="30" alt="" />
                </div>
                <div class="ai-body">
                  <div class="ai-meta">
                    <span class="ai-name">掌柜智元</span>
                    <span v-if="messageSource(message)" class="ai-source-pill">{{ messageSource(message) }}</span>
                  </div>
                  <div v-if="messageRun(message)" class="ai-trace-stack">
                    <RunSteps :run="messageRun(message)!" :expanded="currentOutputView === 'deep'" />
                    <RunDecisionSummary :run="messageRun(message)" :output-view="currentOutputView" @citation="emit('citation', $event, messageRun(message), message)" />
                  </div>
                  <p v-if="messageRun(message)?.note && !messageRun(message)?.readDenied" class="muted small">{{ messageRun(message)?.note }}</p>
                  <div v-if="message.blocks.length && !messageRun(message)?.readDenied" class="answer-card">
                    <ResultBlocks
                      :blocks="message.blocks"
                      :origin-run-id="citationRunId(message)"
                      :deep="currentOutputView === 'deep'"
                      :selected-marker="selectedSource?.messageId === message.id ? markerKey(selectedSource) : undefined"
                      :selected-citation-key="selectedSource?.messageId === message.id ? citationKey(selectedSource) : undefined"
                      :streaming="messageRun(message)?.status === 'running'"
                      :display-frozen="
                        !!messageRun(message)?.displayFrozen ||
                        !!messageRun(message)?.readDenied ||
                        messageRun(message)?.status === 'cancelling'
                      "
                      @citation="emit('citation', $event, messageRun(message), message)"
                      @preview="emit('preview', $event, messageRun(message), message)"
                    />
                  </div>
                  <div
                    v-if="message.blocks.length && messageRun(message)?.status === 'completed' && !messageRun(message)?.readDenied && !messageRun(message)?.displayFrozen"
                    class="msg-action-bar"
                    aria-label="回复快捷操作"
                  >
                    <button
                      v-if="messageMarkdown(message)"
                      type="button"
                      class="msg-act-btn"
                      :class="{ 'is-done': copiedMessageId === message.id }"
                      @click="copyMessageMarkdown(message)"
                    >
                      <span>{{ copiedMessageId === message.id ? '已复制 ✓' : '复制 Markdown' }}</span>
                    </button>
                    <button
                      v-if="messageCitations(message).length"
                      type="button"
                      class="msg-act-btn"
                      @click="inspectMessageCitations(message)"
                    >
                      <Icon name="book-open" :size="12" />
                      <span class="tabular">巡检引用 ({{ messageCitations(message).length }})</span>
                    </button>
                    <button
                      v-if="!activeRun && !pendingInput && precedingUserPrompt(message.id)"
                      type="button"
                      class="msg-act-btn"
                      @click="reaskFromMessage(message)"
                    >
                      <span>填回问题</span>
                    </button>
                  </div>
                  <p
                    v-if="
                      !message.blocks.length &&
                      message.runId &&
                      ['queued', 'running'].includes(messageRun(message)?.status ?? '')
                    "
                    class="typing-indicator"
                  >
                    <AnimatedGraphic name="spinner" :size="24" />
                    <span>{{ messageRun(message) ? runActivityLabel(messageRun(message)!) : '等待任务执行状态' }}</span>
                  </p>
                </div>
              </template>
            </article>
          </div>

          <button
            v-if="business && business.step !== 'done' && !pendingInput"
            class="text-button inline-side-question"
            type="button"
            @click="askSideQuestion()"
          >
            临时查询售后说明，保留原办理
          </button>
        </template>
      </div>
    </div>

    <div class="composer-area-wrap">
      <Transition name="follow">
        <button
          v-if="!landing && !following"
          key="follow"
          class="button secondary scroll-to-bottom"
          type="button"
          @click="scrollToBottom(true)"
        >
          <span>回到底部</span>
          <Icon name="arrow-down" :size="16" />
        </button>
      </Transition>
      <Composer :show-mode-picker="false" @open-mcp-import="emit('openMcpImport')" />
    </div>
  </section>
</template>

<style scoped>
.chat-column {
  position: relative;
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  background: var(--color-canvas);
}

.chat-subheader {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 24px;
  background: var(--color-surface);
  border-bottom: 1px solid var(--color-border);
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
  font-size: 14.5px;
  font-weight: 700;
  color: var(--color-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.chat-subheader-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.view-seg {
  display: inline-flex;
  padding: 2px;
  gap: 2px;
  border-radius: var(--radius-control, 8px);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.view-seg button {
  padding: 4px 9px;
  border: 0;
  border-radius: var(--radius-chip, 6px);
  background: transparent;
  color: var(--color-secondary);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.view-seg button.active {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 6%, transparent);
}

.sub-action-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 10px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.sub-action-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.sub-action-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.chat-scroll {
  flex: 1;
  min-height: 0;
  height: 100%;
  overflow-y: auto;
  overscroll-behavior-y: contain;
  scrollbar-gutter: stable;
  padding: 20px clamp(16px, 2.8vw, 36px) 16px;
}
.chat-inner {
  grid-template-columns: minmax(0, 1fr);
  width: 100%;
  max-width: min(100%, 1040px);
  margin: 0 auto;
  display: grid;
  gap: 18px;
}

.detail-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--color-primary);
  text-decoration: none;
  width: fit-content;
}
.detail-back:hover {
  text-decoration: underline;
}
 .support-scope-banner {
  flex-wrap: wrap;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 10px 0 14px;
  padding: 9px 12px;
  border: 1px solid var(--color-primary-border);
  border-radius: 10px;
  background: var(--color-selected);
  color: var(--color-text);
  font-size: 13px;
 }
 .support-scope-banner small {
  color: var(--color-secondary);
 }

.welcome-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  padding: 20px 22px;
  border-radius: var(--radius-panel, 12px);
  border: 1px solid var(--color-border);
  background: linear-gradient(135deg, color-mix(in srgb, var(--color-selected) 52%, var(--color-surface)) 0%, var(--color-surface) 64%);
  box-shadow: var(--shadow-card), var(--rim-light);
}
.welcome-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary);
  font-size: 11.5px;
  font-weight: 600;
  margin-bottom: 8px;
}
.welcome-head h2 {
  margin: 0 0 6px;
  font-size: 23px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text);
}
.welcome-head p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary);
  max-width: 580px;
  line-height: 1.6;
}

.feature-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, max(280px, 45%)), 1fr));
  gap: 12px;
}
.workspace-hub {
  padding: 14px 16px;
  border-radius: var(--radius-panel, 12px);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 12px;
}
.hub-group {
  display: grid;
  gap: 7px;
}
.hub-group-head {
  display: flex;
  align-items: center;
  gap: 6px;
}
.hub-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--color-text-muted);
}
.hub-count {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 10.5px;
}
.hub-chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.hub-chip {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  border-radius: 9px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  overflow: hidden;
  transition: border-color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro);
}
.hub-chip:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
}
.hub-chip-main {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 300px;
  padding: 5px 8px;
  border: 0;
  background: transparent;
  color: var(--color-text);
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
}
.hub-chip-tag {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 5px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  color: var(--color-primary);
  font-size: 10.5px;
  font-weight: 600;
}
.hub-chip-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hub-chip-remove {
  width: 24px;
  align-self: stretch;
  border: 0;
  border-left: 1px solid var(--color-border);
  background: transparent;
  color: var(--color-text-muted);
  font-size: 12px;
  cursor: pointer;
}
.hub-chip-remove:hover {
  background: var(--color-danger-bg);
  color: var(--color-danger);
}
.feature-pin-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 36px;
  height: 36px;
  background: transparent;
  border-radius: 6px;
  border: 1px solid transparent;
  display: grid;
  place-items: center;
  color: var(--color-text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro), border-color var(--duration-micro) var(--ease-micro);
}
.feature-pin-btn:hover,
.feature-pin-btn.is-pinned {
  color: var(--color-primary);
  background: var(--color-selected);
  border-color: var(--color-primary-border);
}
.prompt-tile { position: relative; min-width: 0; }
.prompt-main {
  width: 100%;
  height: 100%;
  display: grid;
  align-content: start;
  gap: 7px;
  padding: 15px 17px;
  text-align: left;
  font-size: 13px;
  line-height: 1.55;
  color: var(--color-secondary);
  background: var(--color-surface);
  border-radius: var(--radius-panel, 12px);
  border: 1px solid var(--color-border);
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile);
}
.prompt-main strong { color: var(--color-text); font-size: 15px; }
.prompt-main:hover, .prompt-main:focus-visible { border-color: var(--color-primary); background: color-mix(in srgb, var(--color-selected) 38%, var(--color-surface)); }
.prompt-kind { display: flex; gap: 6px; align-items: center; color: var(--color-primary); padding-right: 30px; font-size: 12px; font-weight: 600; }
.message-row :deep(.copy-answer) {
  opacity: 0.24;
  transition: opacity var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile);
}
.message-row:hover :deep(.copy-answer),
.message-row:focus-within :deep(.copy-answer),
.message-row :deep(.copy-answer.is-copied) {
  opacity: 1;
}
.msg-action-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: -2px;
  opacity: 0.28;
  transition: opacity var(--duration-micro) var(--ease-micro);
}
.message-row:hover .msg-action-bar,
.message-row:focus-within .msg-action-bar {
  opacity: 1;
}
.msg-act-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color var(--duration-micro) var(--ease-micro), color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro);
}
.msg-act-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.msg-act-btn.is-done {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
@media (hover: none) {
  .message-row :deep(.copy-answer),
  .msg-action-bar {
    opacity: 1;
  }
}
.pending-business {
  flex-wrap: wrap;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  color: var(--color-warning);
  font-size: 13px;
  font-weight: 500;
}
.pending-business > span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.messages-stack {
  width: 100%;
  max-width: 760px;
  margin-inline: auto;
  grid-template-columns: minmax(0, 1fr);
  display: grid;
  gap: 20px;
}
.chat-column.is-compact .messages-stack {
  gap: 12px;
}
.message-row {
  min-width: 0;
  overflow-wrap: anywhere;
  display: flex;
  align-items: flex-start;
  gap: 12px;
}
.message-row.is-user {
  justify-content: flex-end;
}
.user-bubble {
  max-width: min(82%, 640px);
  padding: 12px 16px;
  border-radius: 16px 16px 4px 16px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  box-shadow: 0 2px 8px color-mix(in srgb, var(--color-primary) 16%, transparent);
}
.user-bubble :deep(*) {
  color: inherit;
}

.avatar.is-ai {
  width: 32px;
  height: 32px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  overflow: hidden;
}
.ai-body {
  grid-template-columns: minmax(0, 1fr);
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 8px;
}
.ai-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ai-name {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--color-text);
}
.ai-source-pill {
  padding: 1px 8px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  font-size: 11px;
  color: var(--color-muted);
}
.ai-trace-stack {
  display: grid;
  gap: 8px;
}
.answer-card {
  padding: 18px 20px;
  border-radius: 4px 16px 16px 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  box-shadow: 0 1px 3px color-mix(in srgb, var(--color-shadow) 3%, transparent);
  min-width: 0;
}
.answer-card.is-citation-located,
:deep(.is-citation-located) {
  animation: citation-locate-glow 1.6s ease-out;
}
@keyframes citation-locate-glow {
  0% { border-color: var(--color-primary); box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-primary) 38%, transparent); }
  55% { border-color: var(--color-primary); box-shadow: 0 0 0 8px color-mix(in srgb, var(--color-primary) 0%, transparent); }
  100% { border-color: var(--color-border); box-shadow: 0 1px 3px color-mix(in srgb, var(--color-shadow) 3%, transparent); }
}
.chat-column.is-compact .answer-card {
  padding: 13px 15px;
}

.typing-indicator {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-muted);
}
.typing-indicator i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
  opacity: 0.4;
  animation: chat-pulse 1.2s ease-in-out infinite;
}
.typing-indicator i:nth-child(2) { animation-delay: 0.2s; }
.typing-indicator i:nth-child(3) { animation-delay: 0.4s; }

@keyframes chat-pulse {
  0%, 100% { opacity: 0.3; transform: scale(0.85); }
  50% { opacity: 1; transform: scale(1.1); }
}

.inline-side-question {
  justify-self: start;
}

.composer-area-wrap {
  position: relative;
  flex: 0 0 auto;
  z-index: 12;
  background: transparent;
  pointer-events: none;
}
@media (prefers-reduced-motion: no-preference) {
  .follow-enter-active, .follow-leave-active { transition: opacity 140ms ease; }
  .follow-enter-from, .follow-leave-to { opacity: 0; }
}
@container (max-height: 500px) {
  .composer-area-wrap {
    flex-shrink: 1;
    min-height: 0;
    max-height: 72cqh;
    overflow-y: auto;
    pointer-events: auto;
  }
  .composer-area-wrap .scroll-to-bottom {
    position: sticky;
    top: 0;
    bottom: auto;
    display: flex;
    margin-inline: auto;
    left: auto;
    translate: none;
  }
}
.scroll-to-bottom {
  position: absolute;
  left: 50%;
  right: auto;
  bottom: calc(100% + 10px);
  translate: -50% 0;
  z-index: 14;
  pointer-events: auto;
  box-shadow: var(--shadow-floating);
}

@media (max-width: 760px) {
  .chat-subheader,
  .chat-scroll {
    padding-left: 14px;
    padding-right: 14px;
  }
  .messages-stack { gap: 16px; }
  .message-row { gap: 8px; }
  .avatar.is-ai { width: 26px; height: 26px; }
  .answer-card { padding: 12px; }
  .user-bubble { max-width: 92%; }
  .feature-grid {
    grid-template-columns: 1fr;
  }
  .safety-pill {
    display: none;
  }
}
</style>
