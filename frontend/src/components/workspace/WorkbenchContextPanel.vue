<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation } from '../../types'
import { knowledgeClient, isArchivedDocumentId, type IngestedDocument } from '../../services/knowledge'
import { citationDocumentHref, citationKey, citationPages } from '../../services/citations'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createSession, navigate, prepare } from '../../platform'
import Icon from '../Icon.vue'
import OriginalAccess from '../OriginalAccess.vue'

const props = defineProps<{
  activeCitation?: Citation
  citations?: Citation[]
}>()
const emit = defineEmits<{
  selectCitation: [citation: Citation]
  close: []
}>()

const tab = ref<'citations' | 'docs'>('citations')
const documents = ref<IngestedDocument[]>([])
const loading = ref(true)
const error = ref('')
const canManageKnowledge = ref(false)
let controller: AbortController | undefined
let requestId = 0

const citationList = computed<Citation[]>(() => {
  const list = props.citations ? [...props.citations] : []
  if (props.activeCitation && !list.some(item => citationKey(item) === citationKey(props.activeCitation!))) {
    list.unshift(props.activeCitation)
  }
  return list
})

watch(
  () => props.activeCitation,
  val => {
    if (val) tab.value = 'citations'
  },
)

function isHighlighted(item: Citation) {
  return !!props.activeCitation && citationKey(item) === citationKey(props.activeCitation)
}

function carryToWorkspace(mode: 'knowledge' | 'service', question: string) {
  createSession()
  prepare(mode, question)
  navigate('/workspace')
}

async function refresh() {
  controller?.abort()
  const currentRequest = ++requestId
  controller = new AbortController()
  const signal = controller.signal
  loading.value = true
  error.value = ''
  try {
    const api = new PlatformApi(resolveBaseUrl())
    const [page, access] = await Promise.all([
      knowledgeClient.listDocuments({ status: 'published', limit: 6, offset: 0 }, signal),
      api.knowledgeAccess(signal),
    ])
    if (signal.aborted || currentRequest !== requestId) return
    documents.value = page.items
    canManageKnowledge.value = access.can_manage === true || access.can_recover === true
  } catch (reason) {
    if (!signal.aborted && currentRequest === requestId) error.value = reason instanceof Error ? reason.message : '知识资料暂不可读。'
  } finally {
    if (!signal.aborted && currentRequest === requestId) loading.value = false
  }
}

onMounted(() => void refresh())
onBeforeUnmount(() => {
  requestId += 1
  controller?.abort()
})
</script>

<template>
  <aside class="context-rail" aria-label="溯源证据与已发布资料">
    <div class="context-head">
      <div class="seg-tabs" role="tablist">
        <button type="button" :class="['seg-tab', { 'is-active': tab === 'citations' }]" @click="tab = 'citations'">
          引用溯源 ({{ citationList.length }})
        </button>
        <button type="button" :class="['seg-tab', { 'is-active': tab === 'docs' }]" @click="tab = 'docs'">
          已发布资料 ({{ documents.length }})
        </button>
      </div>
      <div class="context-head-actions">
        <button v-if="tab === 'docs'" type="button" class="icon-btn-sm" aria-label="刷新已发布资料" :disabled="loading" @click="refresh">↻</button>
        <button type="button" class="icon-btn-sm" aria-label="收起溯源面板" @click="emit('close')">✕</button>
      </div>
    </div>

    <div v-if="tab === 'citations'" class="context-body">
      <p v-if="!citationList.length" class="context-note">
        点击对话正文中的任意 <span class="mono">[n]</span> 引用角标，即可在此处高亮查看原文段落、页码与原件入口。
      </p>
      <template v-else>
        <article
          v-for="(item, idx) in citationList"
          :key="citationKey(item)"
          :class="['evidence-card', { 'is-highlighted': isHighlighted(item) }]"
          @click="emit('selectCitation', item)"
        >
          <div class="evidence-top">
            <span class="ev-badge info mono">[{{ idx + 1 }}] {{ isArchivedDocumentId(item.documentId) ? '手册原文' : '引用来源' }}</span>
            <span class="mono muted-xs">{{ citationPages(item) }}</span>
          </div>
          <strong class="evidence-title">{{ item.title }}</strong>
          <span v-if="item.section" class="muted-xs">{{ item.section }}</span>
          <blockquote class="evidence-quote">{{ item.text }}</blockquote>
          <div class="evidence-foot">
            <a class="ev-link" :href="citationDocumentHref(item)">查看文档详情 →</a>
          </div>
          <OriginalAccess v-if="isHighlighted(item)" :key="`${citationKey(item)}:${item.originRunId ?? ''}`" :citation="item" />
        </article>
      </template>
    </div>

    <div v-else class="context-body">
      <p v-if="loading" class="context-note" role="status">正在读取已发布资料…</p>
      <p v-else-if="error" class="context-note" role="status">{{ error }}</p>
      <p v-else-if="!documents.length" class="context-note">当前没有可列出的已发布资料。</p>
      <template v-else>
        <article v-for="document in documents" :key="document.id" class="evidence-card">
          <div class="evidence-top">
            <a class="doc-link" :href="`#/knowledge/documents/${encodeURIComponent(document.id)}`">
              <Icon name="file-text" :size="14" />
              <span>{{ document.title }}</span>
            </a>
            <span class="ev-badge info">已发布</span>
          </div>
          <div class="evidence-foot">
            <span class="muted-xs">{{ document.page_count ? `${document.page_count} 页` : '归档文档' }}</span>
            <button type="button" class="ev-link-btn" @click="carryToWorkspace('knowledge', `请基于《${document.title}》回答我的问题：`)">
              带入提问 →
            </button>
          </div>
        </article>
      </template>
      <a v-if="canManageKnowledge" class="ev-link" href="#/knowledge/governance">打开资料关系与恢复管理 →</a>
    </div>
  </aside>
</template>

<style scoped>
.context-rail {
  width: 320px;
  flex-shrink: 0;
  height: 100%;
  background: #ffffff;
  border-left: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.context-head {
  padding: 10px 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.context-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.seg-tabs {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: #f1f5f9;
}
.seg-tab {
  height: 26px;
  padding: 0 9px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}
.seg-tab.is-active {
  background: #ffffff;
  color: #1d4ed8;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}
.icon-btn-sm {
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  display: grid;
  place-items: center;
}
.icon-btn-sm:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}

.context-body {
  flex: 1;
  overflow-y: auto;
  padding: 14px;
  display: grid;
  gap: 12px;
  align-content: start;
}
.context-note {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
  line-height: 1.6;
}
.evidence-card {
  padding: 12px 13px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 6px;
  font-size: 12.5px;
  cursor: pointer;
  min-width: 0;
  overflow-x: hidden;
  word-break: break-word;
  overflow-wrap: anywhere;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.evidence-card:hover {
  border-color: #bfdbfe;
}
.evidence-card.is-highlighted {
  border-color: #2563eb;
  background: #eff6ff;
}
.evidence-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.evidence-title {
  font-size: 13px;
  color: #0f172a;
}
.evidence-quote {
  margin: 0;
  padding: 8px 10px;
  border-left: 3px solid #2563eb;
  background: #ffffff;
  border-radius: 0 6px 6px 0;
  font-size: 12px;
  color: #475569;
  line-height: 1.55;
}
.evidence-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.doc-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #0f172a;
  font-weight: 600;
  text-decoration: none;
  min-width: 0;
}
.doc-link span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ev-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.ev-badge.info {
  background: #eff6ff;
  color: #1d4ed8;
  border: 1px solid #bfdbfe;
}
.ev-link,
.ev-link-btn {
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  text-decoration: none;
  background: transparent;
  border: 0;
  padding: 0;
  cursor: pointer;
}
.ev-link:hover,
.ev-link-btn:hover {
  text-decoration: underline;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.muted-xs {
  font-size: 11.5px;
  color: #64748b;
}
</style>
