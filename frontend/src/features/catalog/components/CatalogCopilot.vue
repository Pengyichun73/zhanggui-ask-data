<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation } from '../../../types'
import Icon from '../../../components/Icon.vue'
import ResultBlocks from '../../../components/ResultBlocks.vue'
import RunSteps from '../../../components/RunSteps.vue'
import { catalogContext } from '../context-store'
import { cancelCatalogRun, catalogCopilotEnabled, copilot, newCatalogThread, restoreCatalogThread, sendCatalogQuestion, stopCatalogObservation } from '../copilot-store'
import { storefrontUi } from '../ui-actions'
import '../copilot.css'

defineEmits<{ close: [] }>()
const source = ref<Citation>()
const viewport = ref<HTMLElement>()
const back = ref<HTMLButtonElement>()
let sourceTrigger: HTMLElement | undefined
const atBottom = ref(true)
const scrollAbove = ref(false)
const scrollBelow = ref(false)
const currentRun = computed(() => copilot.runs[copilot.currentRunId])
const outstanding = computed(() => !!currentRun.value && !currentRun.value.readDenied && ['queued', 'running', 'cancelling'].includes(currentRun.value.status))
function trackScroll() { const node = viewport.value; if (node) { atBottom.value = node.scrollHeight - node.scrollTop - node.clientHeight < 64; scrollAbove.value = node.scrollTop > 2; scrollBelow.value = node.scrollHeight - node.scrollTop - node.clientHeight > 2 } }
function scrollBottom() { const node = viewport.value; if (node) { node.scrollTop = node.scrollHeight; trackScroll() } }
watch(viewport, (node, _, onCleanup) => {
  if (!node) return
  const observer = new ResizeObserver(trackScroll)
  observer.observe(node)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })
watch(() => copilot.messages.map(message => message.blocks), async () => { const following = atBottom.value; await nextTick(); if (following) scrollBottom(); else trackScroll() }, { deep: true, flush: 'post' })
async function showSource(citation: Citation) {
  sourceTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined
  source.value = citation
  await nextTick(); back.value?.focus({ preventScroll: true })
}
function hideSource() { source.value = undefined; void nextTick(() => sourceTrigger?.isConnected && sourceTrigger.focus({ preventScroll: true })) }
function onKey(event: KeyboardEvent) { if (event.key === 'Escape' && source.value) { event.preventDefault(); event.stopPropagation(); hideSource() } }
watch(() => copilot.messages, messages => {
  if (source.value && !messages.some(message => message.runId === source.value?.originRunId && message.blocks.some(block => block.type === 'citation' && block.citation.id === source.value?.id))) source.value = undefined
}, { deep: true })
onMounted(() => { void restoreCatalogThread() })
onBeforeUnmount(stopCatalogObservation)
</script>
<template>
  <div class="catalog-live-copilot" @keydown="onKey">
    <header class="catalog-copilot-heading"><div><span class="catalog-demo-label">商品咨询 · 只读</span><h2 id="catalog-copilot-heading">{{ source ? '来源摘录' : 'Copilot · 伴随助手' }}</h2></div><button type="button" class="catalog-icon-button" aria-label="关闭伴随助手" @click="$emit('close')"><Icon name="x" :size="18" /></button></header>
    <template v-if="source">
      <div class="catalog-copilot-content" tabindex="0" role="region" aria-label="当前回答的来源摘录"><button ref="back" class="catalog-text-button" type="button" @click="hideSource">← 返回咨询</button><h3>{{ source.title }}</h3><p>{{ source.section }}<span v-if="source.pageStart"> · 第{{ source.pageStart }}<template v-if="source.pageEnd && source.pageEnd !== source.pageStart">–{{ source.pageEnd }}</template>页</span></p><blockquote class="catalog-source-quote">{{ source.text }}</blockquote><p class="catalog-reading-note">摘录来自本次回答。商品咨询尚未开放原件授权，不会借用订单权限。</p><a :href="`#/knowledge/documents/${encodeURIComponent(source.documentId)}`">查看文档详情</a></div>
    </template>
    <template v-else>
      <section class="copilot-context"><p>{{ catalogContext.label.value }}</p><div class="copilot-context-actions"><button type="button" @click="catalogContext.follow">跟随页面</button><button type="button" :disabled="!catalogContext.state.sku_ids.length || catalogContext.state.stale" @click="catalogContext.pin">固定商品</button><button type="button" @click="catalogContext.unbind">解除绑定</button></div><small>提交时保存快照，切换页面不会改变已运行的问题。</small></section>
      <div ref="viewport" :class="['catalog-copilot-content', 'copilot-messages', { 'has-scroll-above': scrollAbove, 'has-scroll-below': scrollBelow }]" tabindex="0" role="region" aria-label="商品咨询消息，可滚动" @scroll.passive="trackScroll">
        <p v-if="!catalogCopilotEnabled" class="catalog-scope-note">商品咨询尚未启用。请先显式准备目录数据并配置前后端开关；不会自动启动或导入。</p>
        <p v-else-if="!copilot.messages.length" class="catalog-reading-note">可询问当前型号的规格与适用手册。未绑定具体型号时只列目录候选；本轮不会办理订单或推断兼容性。</p>
        <article v-for="message in copilot.messages" :key="message.id" :class="['copilot-message', message.role]">
          <strong>{{ message.role === 'user' ? '你' : '伴随助手' }}</strong>
          <RunSteps v-if="message.role === 'assistant' && message.runId && copilot.runs[message.runId]" :run="copilot.runs[message.runId]!" />
          <ResultBlocks :blocks="message.blocks" :origin-run-id="message.runId" :streaming="message.runId ? copilot.runs[message.runId]?.status === 'running' : false" :display-frozen="message.runId ? copilot.runs[message.runId]?.displayFrozen : false" @citation="showSource" />
          <p v-if="message.runId && copilot.runs[message.runId]?.error" class="copilot-error">{{ copilot.runs[message.runId]?.error }}</p>
        </article>
      </div>
      <div class="copilot-controls"><button v-if="!atBottom" type="button" class="catalog-text-button" @click="scrollBottom">回到底部 ↓</button><p v-if="copilot.error" class="copilot-error" role="alert">{{ copilot.error }}</p><p v-if="storefrontUi.notice" role="status">{{ storefrontUi.notice }}</p><button v-if="copilot.sessionId" type="button" class="catalog-text-button" :disabled="copilot.busy || copilot.restoring" @click="restoreCatalogThread">重新读取状态</button><button v-if="copilot.pending" type="button" class="catalog-text-button" :disabled="copilot.busy" @click="sendCatalogQuestion(true)">使用原请求重试</button><button type="button" class="catalog-text-button" :disabled="copilot.busy || copilot.restoring || outstanding || !!copilot.pending" @click="newCatalogThread">新建独立咨询</button></div>
      <form class="catalog-composer-placeholder copilot-composer" @submit.prevent="sendCatalogQuestion()"><label for="catalog-question" class="sr-only">询问商品与适用资料</label><textarea id="catalog-question" v-model="copilot.draft" maxlength="32000" rows="3" :disabled="!catalogCopilotEnabled || copilot.restoring" placeholder="询问当前商品与适用资料…"></textarea><div><span>仅使用已登记规格与当前发布资料</span><button v-if="outstanding" type="button" class="button secondary" :disabled="currentRun?.cancelControl === 'requesting' || currentRun?.cancelControl === 'accepted'" @click="cancelCatalogRun">{{ currentRun?.displayFrozen ? '已冻结输出，等待确认' : '停止回答' }}</button><button v-else type="submit" class="button primary" :disabled="!catalogCopilotEnabled || copilot.busy || copilot.restoring || !!copilot.pending || !copilot.draft.trim() || catalogContext.state.stale">{{ copilot.busy ? '提交中…' : '发送' }}</button></div></form>
    </template>
  </div>
</template>
