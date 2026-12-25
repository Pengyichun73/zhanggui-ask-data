<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { knowledgeClient, type IngestedDocument } from '../../services/knowledge'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createSession, currentServiceContext, modeLabels, navigate, prepare, state } from '../../platform'
import Icon from '../Icon.vue'

const tab = ref<'evidence' | 'context' | 'runs'>('evidence')
const documents = ref<IngestedDocument[]>([])
const loading = ref(true)
const error = ref('')
const canManageKnowledge = ref(false)
let controller: AbortController | undefined
let requestId = 0

const recentRuns = computed(() => state.runs.slice(0, 6))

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
    if (!signal.aborted && currentRequest === requestId) {
      error.value = reason instanceof Error ? reason.message : '知识资料暂不可读。'
    }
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
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'evidence'"
          :class="['context-tab', { 'is-active': tab === 'evidence' }]"
          @click="tab = 'evidence'"
        >
          资料 ({{ documents.length }})
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'context'"
          :class="['context-tab', { 'is-active': tab === 'context' }]"
          @click="tab = 'context'"
        >
          上下文
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'runs'"
          :class="['context-tab', { 'is-active': tab === 'runs' }]"
          @click="tab = 'runs'"
        >
          任务 ({{ recentRuns.length }})
        </button>
      </div>
      <button
        type="button"
        class="icon-refresh"
        aria-label="重新读取知识资料"
        :disabled="loading"
        @click="refresh"
      >
        ↻
      </button>
    </div>

    <div v-if="tab === 'evidence'" class="context-scroll">
      <p v-if="loading" class="context-note" role="status">正在读取已发布资料…</p>
      <p v-else-if="error" class="context-note is-error" role="status">{{ error }}</p>
      <p v-else-if="!documents.length" class="context-note">当前没有可列出的已发布资料。</p>
      <template v-else>
        <article v-for="document in documents" :key="document.id" class="evidence-card">
          <div class="evidence-card-top">
            <a :href="`#/knowledge/documents/${encodeURIComponent(document.id)}`">
              <Icon name="file-text" :size="15" />
              <span>{{ document.title }}</span>
            </a>
            <span class="badge info">已发布</span>
          </div>
          <div class="evidence-foot">
            <span>{{ document.page_count ? `${document.page_count} 页` : '归档文档' }}</span>
            <button
              type="button"
              class="link-action"
              @click="carryToWorkspace('knowledge', `请基于《${document.title}》回答我的问题：`)"
            >
              带入提问 →
            </button>
          </div>
        </article>
      </template>
      <a v-if="canManageKnowledge" class="link-action panel-footer-link" href="#/knowledge/governance">
        打开资料关系与恢复管理 →
      </a>
    </div>

    <div v-else-if="tab === 'context'" class="context-scroll">
      <article class="evidence-card">
        <div class="evidence-card-top">
          <strong>本人授权订单</strong>
          <span :class="['badge', currentServiceContext ? 'success' : 'neutral']">
            {{ currentServiceContext ? '已核对' : '按需读取' }}
          </span>
        </div>
        <template v-if="currentServiceContext">
          <p class="context-body">
            <strong class="mono">{{ currentServiceContext.order_id }}</strong> · {{ currentServiceContext.order_status }}
          </p>
          <div class="evidence-foot">
            <span>当前服务问题已核对</span>
            <button
              type="button"
              class="link-action"
              @click="carryToWorkspace('service', `请查询订单 ${currentServiceContext.order_id} 的物流和售后资格。`)"
            >
              带入查询 →
            </button>
          </div>
        </template>
        <p v-else class="context-body">订单仅在打开只读订单页或发起客服查询时按需读取，不在此预载。</p>
        <a class="link-action" href="#/orders">打开本人订单 →</a>
      </article>

      <article class="evidence-card">
        <div class="evidence-card-top">
          <strong>执行安全策略</strong>
          <span class="badge success">只读模式</span>
        </div>
        <p class="context-body">
          当前会话启用严格只读边界：允许知识溯源、只读 SQL 问数与本人订单查询，拒绝未授权写入操作。
        </p>
      </article>

      <article class="evidence-card">
        <div class="evidence-card-top">
          <strong>MCP 开放接入</strong>
          <span class="badge info">受控扩展</span>
        </div>
        <p class="context-body">可签发个人只读 API Key 供外部 AI 客户端调用，或在控制台在线调试已注册工具。</p>
        <a class="link-action" href="#/mcp">打开 MCP 控制台 →</a>
      </article>
    </div>

    <div v-else class="context-scroll">
      <p v-if="!recentRuns.length" class="context-note">当前会话暂无后台任务记录。</p>
      <template v-else>
        <article v-for="run in recentRuns" :key="run.id" class="evidence-card">
          <div class="evidence-card-top">
            <button type="button" class="run-title-btn" @click="navigate(`/tasks/${run.id}`)">
              <span>{{ run.title }}</span>
            </button>
            <span :class="['badge', run.status === 'completed' ? 'success' : run.status === 'failed' ? 'danger' : 'info']">
              {{ run.status === 'completed' ? '已完成' : run.status === 'running' ? '执行中' : run.status }}
            </span>
          </div>
          <div class="evidence-foot">
            <span>{{ run.mode === 'document' ? '文档处理' : modeLabels[run.mode] }}</span>
            <span class="mono">{{ run.createdAt }}</span>
          </div>
        </article>
      </template>
      <a class="link-action panel-footer-link" href="#/tasks">查看全部后台任务 →</a>
    </div>
  </aside>
</template>

<style scoped>
.context-panel {
  width: 348px;
  flex-shrink: 0;
  height: 100%;
  background: var(--color-surface, #ffffff);
  border-left: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.context-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  flex-shrink: 0;
}
.context-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 3px;
  flex: 1;
  padding: 3px;
  border-radius: var(--radius-control, 8px);
  background: var(--color-surface-subtle, #f1f5f9);
}
.context-tab {
  border: 0;
  border-radius: var(--radius-chip, 6px);
  background: transparent;
  color: var(--color-secondary, #475569);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 6px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease;
}
.context-tab.is-active {
  background: var(--color-surface, #ffffff);
  color: var(--color-primary, #2563eb);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.icon-refresh {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  color: var(--color-secondary, #475569);
  cursor: pointer;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.icon-refresh:hover:not(:disabled) {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}
.icon-refresh:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.context-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
  display: grid;
  align-content: start;
  gap: 10px;
}

.context-note {
  margin: 0;
  padding: 14px 12px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  border: 1px dashed var(--color-border-strong, #cbd5e1);
  font-size: 12.5px;
  color: var(--color-muted, #64748b);
  text-align: center;
}
.context-note.is-error {
  border-color: var(--color-danger-border, #fecaca);
  background: var(--color-danger-bg, #fef2f2);
  color: #b91c1c;
}

.evidence-card {
  padding: 12px 13px;
  border-radius: var(--radius-card, 8px);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  background: var(--color-canvas, #f8fafc);
  display: grid;
  gap: 8px;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.evidence-card:hover {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-surface, #ffffff);
}
.evidence-card-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.evidence-card-top a,
.run-title-btn {
  display: inline-flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
  text-decoration: none;
  background: none;
  border: 0;
  padding: 0;
  text-align: left;
  cursor: pointer;
  line-height: 1.45;
  min-width: 0;
}
.evidence-card-top a:hover,
.run-title-btn:hover {
  color: var(--color-primary, #2563eb);
}
.evidence-card-top strong {
  font-size: 13px;
  color: var(--color-text, #0f172a);
}
.context-body {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
  line-height: 1.55;
}
.evidence-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
}
.link-action {
  border: 0;
  background: none;
  padding: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary, #2563eb);
  text-decoration: none;
  cursor: pointer;
  width: fit-content;
}
.link-action:hover {
  text-decoration: underline;
}
.panel-footer-link {
  margin-top: 2px;
  padding: 4px 2px;
}
.mono {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
}
</style>
