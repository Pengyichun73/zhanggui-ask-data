<script setup lang="ts">
import { computed, ref } from 'vue'
import { activeRun, addDocuments, askKnowledge, documentLabels, ingest, navigate, session, state } from '../platform'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'

const picker = ref<HTMLInputElement>()
const question = ref('')
const busy = computed(() => Boolean(activeRun.value))
const realReply = computed(() => session.value.messages.filter(item => item.role === 'assistant' && item.blocks.length).at(-1))
function upload(event: Event) { addDocuments((event.target as HTMLInputElement).files); (event.target as HTMLInputElement).value = '' }
function ask() { void askKnowledge(question.value); question.value = '' }
</script>

<template>
  <section class="page-view">
    <div class="page-heading"><div><span class="eyebrow plain">企业知识</span><h1>把文档变成可引用的知识</h1><p>先上传，再明确加入知识库。临时附件不会自动发布。</p></div><button class="button primary" @click="picker?.click()"><Icon name="file-text" :size="18" />上传文档</button></div>
    <div class="upload-journey"><div v-for="(step, index) in ['上传文档', '确认加入', '解析处理', '用于问答']" :key="step"><span>{{ String(index + 1).padStart(2, '0') }}</span><strong>{{ step }}</strong><Icon v-if="index < 3" name="chevron-right" :size="16" /></div></div>
    <div class="panel knowledge-ask">
      <div class="section-heading"><h2>知识问答 <span>已接入后端</span></h2><span class="muted small">基于已入库文档回答，并给出引用</span></div>
      <form class="knowledge-ask-form" @submit.prevent="ask">
        <input v-model="question" type="text" placeholder="例如：HAK 180 烫金机开机前要检查什么？" :disabled="busy" aria-label="知识库问题" />
        <button class="button primary" type="submit" :disabled="busy || !question.trim()">{{ busy ? '处理中' : '提问' }} <Icon name="arrow-up" :size="16" /></button>
      </form>
      <div v-if="realReply" class="result-blocks real-knowledge-result"><ResultBlocks :blocks="realReply.blocks" /></div>
      <p class="page-footnote">回答仅来自已发布文档；资料不足时会明确说明，不做推测。</p>
    </div>
    <div class="section-heading"><h2>文档列表 <span>{{ state.documents.length }} 份 · 演示记录</span></h2><span class="muted small">支持 PDF / Markdown</span></div>
    <div class="panel table-scroll"><table class="document-table"><thead><tr><th>文档名称</th><th>已发布版本</th><th>当前处理阶段</th><th>操作</th></tr></thead><tbody><tr v-for="document in state.documents" :key="document.id"><td><button class="document-name" @click="navigate(`/knowledge/documents/${document.id}`)"><span class="file-icon"><Icon name="file-text" /></span><span><strong>{{ document.name }}</strong><small>{{ Math.max(1, Math.round(document.size / 1024)) }} KB · {{ document.name.toLowerCase().endsWith('.md') ? 'Markdown' : 'PDF' }}</small></span></button></td><td><span v-if="document.activeRevision" class="version-label">{{ document.activeRevision }} · 可用</span><span v-else class="muted">尚未发布</span></td><td><span :class="['badge', document.revisions.at(-1)?.status]">{{ documentLabels[document.revisions.at(-1)!.status] }}</span><small class="stage-label">{{ document.revisions.at(-1)?.stage }}</small></td><td><button v-if="['uploaded', 'failed'].includes(document.revisions.at(-1)!.status)" class="text-button" @click="ingest(document)">{{ document.revisions.at(-1)?.status === 'uploaded' ? '加入知识库（演示）' : '重新处理（演示）' }}</button><button v-else class="text-button" @click="navigate(`/knowledge/documents/${document.id}`)">查看详情 <Icon name="chevron-right" :size="14" /></button></td></tr></tbody></table></div>
    <p class="page-footnote">原型只登记文件名并演示处理状态，不上传原件、不解析内容、不写入向量库。</p>
    <input ref="picker" type="file" accept=".pdf,.md" multiple class="sr-only" @change="upload" />
  </section>
</template>
