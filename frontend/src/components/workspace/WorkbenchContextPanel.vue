<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { knowledgeClient, type IngestedDocument } from '../../services/knowledge'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createSession, currentServiceContext, navigate, prepare } from '../../platform'
import Icon from '../Icon.vue'

const tab = ref<'evidence' | 'context'>('evidence')
const documents = ref<IngestedDocument[]>([])
const loading = ref(true)
const error = ref('')
const canManageKnowledge = ref(false)
let controller: AbortController | undefined
let requestId = 0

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
  <aside class="context-panel" aria-label="工作上下文与引用资料">
    <div class="context-head">
      <div class="context-tabs" role="tablist">
        <button type="button" :class="['context-tab', { 'is-active': tab === 'evidence' }]" @click="tab = 'evidence'">
          已发布资料 ({{ documents.length }})
        </button>
        <button type="button" :class="['context-tab', { 'is-active': tab === 'context' }]" @click="tab = 'context'">
          会话上下文
        </button>
      </div>
      <button type="button" class="icon-refresh" aria-label="重新读取知识资料" :disabled="loading" @click="refresh">↻</button>
    </div>

    <div v-if="tab === 'evidence'" class="context-scroll">
      <p v-if="loading" class="context-note" role="status">正在读取已发布资料…</p>
      <p v-else-if="error" class="context-note" role="status">{{ error }}</p>
      <p v-else-if="!documents.length" class="context-note">当前没有可列出的已发布资料。</p>
      <template v-else>
        <article v-for="document in documents" :key="document.id" class="evidence-card">
          <div class="evidence-card-top">
            <a :href="`#/knowledge/documents/${encodeURIComponent(document.id)}`"><Icon name="file-text" :size="15" /><span>{{ document.title }}</span></a>
            <span class="badge info">已发布</span>
          </div>
          <div class="evidence-foot">
            <span>{{ document.page_count ? `${document.page_count} 页` : '归档文档' }}</span>
            <button type="button" class="link-action" @click="carryToWorkspace('knowledge', `请基于《${document.title}》回答我的问题：`)">带入提问 →</button>
          </div>
        </article>
      </template>
      <a v-if="canManageKnowledge" class="link-action" href="#/knowledge/governance">打开资料关系与恢复管理 →</a>
    </div>

    <div v-else class="context-scroll">
      <article class="evidence-card">
        <div class="evidence-card-top">
          <span>本人授权订单</span>
          <span :class="['badge', currentServiceContext ? 'success' : '']">{{ currentServiceContext ? '已核对' : '按需读取' }}</span>
        </div>
        <template v-if="currentServiceContext">
          <p><strong>{{ currentServiceContext.order_id }}</strong> · {{ currentServiceContext.order_status }}</p>
          <div class="evidence-foot">
            <span>当前服务问题已核对</span>
            <button type="button" class="link-action" @click="carryToWorkspace('service', `请查询订单 ${currentServiceContext.order_id} 的物流和售后资格。`)">带入查询 →</button>
          </div>
        </template>
        <p v-else>订单仅在打开只读订单页或发起客服查询时按需读取，不在此预载。</p>
        <a class="link-action" href="#/orders">打开本人订单 →</a>
      </article>

      <article class="evidence-card">
        <div class="evidence-card-top">
          <span>执行安全策略</span>
          <span class="badge success">只读模式</span>
        </div>
        <p>当前会话启用严格只读边界：允许知识溯源、只读 SQL 问数与本人订单查询，拒绝未授权写入操作。</p>
      </article>
    </div>
  </aside>
</template>

<style scoped>
.context-panel {
  width: 344px;
  flex-shrink: 0;
  height: 100%;
  background: #ffffff;
  border-left: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.context-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.context-tabs {
  display: flex;
  gap: 4px;
}
.context-tab {
  border: 1px solid transparent;
  background: transparent;
  color: #64748b;
  padding: 4px 9px;
  border-radius: 6px;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}
.context-tab.is-active {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #2563eb;
  font-weight: 600;
}
.icon-refresh {
  width: 28px;
  height: 28px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  display: grid;
  place-items: center;
}
.icon-refresh:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}

.context-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px;
  display: grid;
  gap: 10px;
  align-content: start;
}
.context-note {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}
.evidence-card {
  padding: 12px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  display: grid;
  gap: 6px;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.evidence-card:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
}
.evidence-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: #0f172a;
}
.evidence-card-top a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  color: #0f172a;
}
.evidence-card-top a span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.evidence-card p {
  margin: 0;
  font-size: 12px;
  line-height: 1.55;
  color: #475569;
}
.evidence-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: #64748b;
  padding-top: 4px;
}
.link-action {
  color: #2563eb;
  font-weight: 600;
  border: 0;
  background: none;
  padding: 0;
  cursor: pointer;
  font-size: 12px;
  text-align: left;
}
.link-action:hover {
  text-decoration: underline;
}

@media (max-width: 1080px) {
  .context-panel {
    position: fixed;
    top: 58px;
    right: 0;
    bottom: 0;
    z-index: 45;
    width: min(344px, 92vw);
    box-shadow: var(--shadow-floating);
  }
}
</style>
