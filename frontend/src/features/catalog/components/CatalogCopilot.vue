<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation } from '../../../types'
import Icon from '../../../components/Icon.vue'
import ResultBlocks from '../../../components/ResultBlocks.vue'
import RunSteps from '../../../components/RunSteps.vue'
import RunDecisionSummary from '../../../components/RunDecisionSummary.vue'
import OriginalAccess from '../../../components/OriginalAccess.vue'
import CitationPager from '../../../components/CitationPager.vue'
import { citationDocumentHref, citationKey } from '../../../services/citations'
import { catalogContext } from '../context-store'
import { cancelCatalogRun, catalogCopilotEnabled, catalogTarget, copilot, creationChecked, newCatalogThread, pendingThread, releaseCatalogDraft, restoreCatalogThread, sendCatalogQuestion, stopCatalogObservation } from '../copilot-store'
import { storefrontUi } from '../ui-actions'
import { useCatalogRead } from '../useCatalogRead'
import { readSelectionDetails } from '../selection-export'
import '../copilot.css'

defineEmits<{ close: [] }>()
const source = ref<Citation>()
const viewport = ref<HTMLElement>()
const back = ref<HTMLButtonElement>()
let sourceTrigger: HTMLElement | undefined
let messageOffset = 0
const atBottom = ref(true)
const scrollAbove = ref(false)
const scrollBelow = ref(false)
const currentRun = computed(() => copilot.runs[copilot.currentRunId])
const outstanding = computed(() => !!currentRun.value && !currentRun.value.readDenied && ['queued', 'running', 'cancelling'].includes(currentRun.value.status))
const products = useCatalogRead(signal => readSelectionDetails([...catalogContext.state.sku_ids], signal), () => catalogContext.state.sku_ids.length ? `consultation-context:${catalogContext.state.sku_ids.join(',')}` : null)
const productLabel = computed(() => catalogContext.state.binding === 'unbound' ? '未绑定商品' : products.data.value?.map(item => `${item.brand} ${item.model_code}`).join('、') ?? (catalogContext.state.sku_ids.length ? '所选商品详情尚未取得' : '当前目录筛选范围'))
function trackScroll() { const node = viewport.value; if (node && !source.value && node.clientHeight) { atBottom.value = node.scrollHeight - node.scrollTop - node.clientHeight < 64; scrollAbove.value = node.scrollTop > 2; scrollBelow.value = node.scrollHeight - node.scrollTop - node.clientHeight > 2 } }
function scrollBottom() { const node = viewport.value; if (node && !source.value && node.clientHeight) { node.scrollTop = node.scrollHeight; trackScroll() } }
watch(() => [viewport.value, copilot.messages.length] as const, ([node], _, onCleanup) => {
  if (!node) return
  const observer = new ResizeObserver(() => { if (atBottom.value) scrollBottom(); else trackScroll() })
  observer.observe(node)
  for (const child of node.children) observer.observe(child)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })
watch(() => copilot.messages.map(message => message.blocks), async () => { const following = atBottom.value; await nextTick(); if (following) scrollBottom(); else trackScroll() }, { deep: true, flush: 'post' })
const sourceBlocks = computed(() => copilot.messages.find(message => message.role === 'assistant'
  && message.runId === source.value?.originRunId)?.blocks ?? [])
async function showSource(citation: Citation) {
  sourceTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined
  messageOffset = viewport.value?.scrollTop ?? 0
  source.value = citation
  await nextTick(); back.value?.focus({ preventScroll: true })
}
function hideSource() {
  source.value = undefined
  void nextTick(() => {
    if (viewport.value) viewport.value.scrollTop = messageOffset
    trackScroll()
    const target = sourceTrigger?.isConnected ? sourceTrigger : viewport.value
    target?.focus({ preventScroll: true })
    sourceTrigger = undefined
  })
}
defineExpose({ backFromSource() { if (!source.value) return false; hideSource(); return true } })
function onKey(event: KeyboardEvent) { if (event.key === 'Escape' && source.value) { event.preventDefault(); event.stopPropagation(); hideSource() } }
watch(() => copilot.messages, messages => {
  if (source.value && !messages.some(message => message.runId === source.value?.originRunId && message.blocks.some(block => block.type === 'citation' && source.value && citationKey(block.citation) === citationKey(source.value)))) source.value = undefined
}, { deep: true })
function restoreTarget() {
  const target = catalogTarget.value
  catalogTarget.value = undefined
  void restoreCatalogThread(target)
}
onMounted(restoreTarget)
watch(catalogTarget, target => { if (target) restoreTarget() })
onBeforeUnmount(stopCatalogObservation)
</script>
<template>
  <div class="catalog-live-copilot" @keydown="onKey">
    <header class="copilot-header"><div class="copilot-title-wrap"><span class="copilot-badge" aria-hidden="true"><Icon name="book-open" :size="16" /></span><div><h2 id="catalog-copilot-heading">{{ source ? '来源摘录' : 'AI 商品咨询' }}</h2><small>只读 · 商品与资料</small></div></div><button type="button" class="icon-btn tactile" aria-label="关闭商品咨询" @click="$emit('close')"><Icon name="x" :size="18" /></button></header>
    <div v-if="source" class="source-reader">
      <div id="source-preview" class="copilot-messages" tabindex="0" role="region" aria-label="当前回答的来源摘录">
        <button ref="back" class="reset-link tactile" type="button" @click="hideSource">← 返回咨询</button>
        <CitationPager :blocks="sourceBlocks" :current="source" @select="source = $event" />
        <h3 aria-live="polite">{{ source.title }}</h3>
        <p>{{ source.section }}<span v-if="source.pageStart"> · PDF 物理第{{ source.pageStart }}<template v-if="source.pageEnd && source.pageEnd !== source.pageStart">–{{ source.pageEnd }}</template>页</span></p>
        <blockquote class="catalog-source-quote">{{ source.text }}</blockquote>
        <p class="catalog-reading-note">摘录来自本次回答，资料及原件访问仍须服务端检查，不借用订单权限。</p>
        <OriginalAccess :key="`${source.originRunId}:${source.id}:${source.revisionId}`" :citation="source" />
        <a :href="citationDocumentHref(source)">查看文档登记信息</a>
      </div>
    </div>
    <div v-show="!source" class="consultation">
      <section class="context-bar" aria-label="下次提问范围">
        <details>
          <summary>下次提问范围 · {{ productLabel }}</summary>
          <p>{{ catalogContext.label.value }}</p>
          <small>{{ outstanding ? '执行中的任务仍使用提交时的范围。' : '处理另一个问题时，请新建独立咨询。' }}</small>
        </details>
        <p v-if="catalogContext.state.stale" role="status">范围需要重新核对，请使用当前页面后再提交。</p>
        <div class="context-controls">
          <button type="button" class="ctx-btn tactile" :disabled="outstanding || copilot.busy" @click="catalogContext.follow">使用当前页面</button>
          <button type="button" class="ctx-btn tactile" :disabled="outstanding || copilot.busy || !catalogContext.state.sku_ids.length || catalogContext.state.stale" @click="catalogContext.pin">固定商品</button>
          <button type="button" class="ctx-btn tactile" :disabled="outstanding || copilot.busy" @click="catalogContext.unbind">移除商品范围</button>
        </div>
        <p v-if="outstanding" role="status">本次任务仍使用提交时的范围。</p>
      </section>
      <div ref="viewport" :class="['copilot-messages', { 'has-scroll-above': scrollAbove, 'has-scroll-below': scrollBelow }]" tabindex="0" role="region" aria-label="商品咨询消息，可滚动" @scroll.passive="trackScroll">
        <p v-if="!catalogCopilotEnabled" class="catalog-scope-note">商品咨询尚未启用，暂时无法发送问题。</p>
        <p v-else-if="!copilot.messages.length" class="catalog-reading-note">可询问当前型号的规格与适用手册。未绑定具体型号时只列目录候选；本轮不会办理订单或推断兼容性。</p>
        <article v-for="message in copilot.messages" :key="message.id" class="msg-item">
          <div class="msg-meta"><span>{{ message.role === 'user' ? '你' : '伴随助手' }}</span></div>
          <RunSteps v-if="message.role === 'assistant' && message.runId && copilot.runs[message.runId]" :run="copilot.runs[message.runId]!" />
          <div :class="message.role === 'user' ? 'msg-user-bubble' : 'msg-answer'"><ResultBlocks :blocks="message.blocks" :origin-run-id="message.runId" :streaming="message.runId ? copilot.runs[message.runId]?.status === 'running' : false" :display-frozen="message.runId ? copilot.runs[message.runId]?.displayFrozen : false" @citation="showSource" /></div>
          <RunDecisionSummary v-if="message.role === 'assistant' && message.runId" :run="copilot.runs[message.runId]" @citation="showSource" />
          <p v-if="message.runId && copilot.runs[message.runId]?.error" class="copilot-error">{{ copilot.runs[message.runId]?.error }}</p>
        </article>
      </div>
      <div v-if="copilot.error || storefrontUi.notice" class="copilot-status"><p v-if="copilot.error" class="copilot-error" role="alert">{{ copilot.error }}</p><p v-if="storefrontUi.notice" role="status">{{ storefrontUi.notice }}</p></div>
      <div v-if="catalogCopilotEnabled || copilot.sessionId || copilot.pending || pendingThread !== undefined || !atBottom" class="quick-prompts">
        <button v-if="!atBottom" type="button" class="quick-chip tactile" @click="scrollBottom">回到底部 ↓</button>
        <button v-if="copilot.sessionId" type="button" class="quick-chip tactile" :disabled="copilot.busy || copilot.restoring" @click="restoreCatalogThread()">重新读取状态</button>
        <button v-if="copilot.pending && (!copilot.sessionId || catalogCopilotEnabled)" type="button" class="quick-chip tactile"
          :disabled="copilot.busy || copilot.restoring" @click="sendCatalogQuestion(true)">{{ copilot.sessionId ? '使用原请求重试' : '核对本人历史' }}</button>
        <button v-if="creationChecked && !copilot.sessionId && copilot.pending" type="button" class="quick-chip tactile" :disabled="copilot.busy || copilot.restoring" @click="releaseCatalogDraft">已核对，仅保留草稿</button>
        <button v-if="pendingThread !== undefined && !copilot.pending" type="button" class="quick-chip tactile"
          :disabled="copilot.restoring" @click="restoreCatalogThread({ sessionId: pendingThread })">返回待核对咨询</button>
        <button v-else type="button" class="quick-chip tactile" :disabled="copilot.busy || copilot.restoring || outstanding || !!copilot.pending" @click="newCatalogThread">新建独立咨询</button>
      </div>
      <form class="composer" @submit.prevent="sendCatalogQuestion()"><div class="composer-box"><label for="catalog-question" class="sr-only">询问商品与适用资料</label><textarea id="catalog-question" v-model="copilot.draft" maxlength="32000" rows="2" :disabled="!catalogCopilotEnabled || copilot.historyOnly || copilot.restoring || !!copilot.pending" placeholder="询问当前商品与适用资料…"></textarea><button v-if="outstanding" type="button" class="btn-secondary tactile" :disabled="currentRun?.cancelControl === 'requesting' || currentRun?.cancelControl === 'accepted'" @click="cancelCatalogRun">{{ currentRun?.displayFrozen ? '等待确认' : '停止回答' }}</button><button v-else type="submit" class="btn-primary tactile" :disabled="!catalogCopilotEnabled || copilot.historyOnly || copilot.busy || copilot.restoring || !!copilot.pending || !copilot.draft.trim() || catalogContext.state.stale">{{ copilot.busy ? '提交中…' : '发送' }}</button></div><div class="composer-foot"><span>{{ currentRun?.displayFrozen ? '已冻结输出，等待服务端确认' : '仅使用已登记规格与当前发布资料' }}</span></div></form>
    </div>
  </div>
</template>
