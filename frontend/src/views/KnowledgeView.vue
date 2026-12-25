<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Citation } from '../types'
import { activeRun, askKnowledge, knowledgeReply, navigate, state } from '../platform'
import {
  knowledgePipelineStages,
  knowledgeStatusDescription,
  knowledgeStatusLabel,
  knowledgeStatusLabels,
  knowledgeStatuses,
  type KnowledgeStatus,
} from '../services/knowledge'
import { useKnowledgeDocuments, useKnowledgeIngestion } from '../composables/useKnowledge'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import AppSelect from '../components/AppSelect.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { knowledgeStatusTone } from '../utils/status-tone'
import { PAGE_SIZE } from '../services/pagination'

defineProps<{ selectedCitationId?: string; selectedCitationKey?: string }>()
const emit = defineEmits<{ citation: [citation: Citation] }>()

const pageSize = PAGE_SIZE
const offset = ref(0)
const statusFilter = ref<'' | KnowledgeStatus>('')
const docKeyword = ref('')
const showManagement = ref(false)
const question = ref('')

const query = computed(() => ({
  limit: pageSize,
  offset: offset.value,
  ...(statusFilter.value ? { status: statusFilter.value } : {}),
}))

const ingestionRead = useKnowledgeIngestion()
const documentsRead = useKnowledgeDocuments(query, () => ingestionRead.data.value)
const filteredDocs = computed(() => {
  const items = documentsRead.data.value?.items ?? []
  const kw = docKeyword.value.trim().toLowerCase()
  if (!kw) return items
  return items.filter(doc => `${doc.title || ''} ${doc.name || ''}`.toLowerCase().includes(kw))
})

watch(statusFilter, () => {
  offset.value = 0
})

watch(() => documentsRead.data.value, value => {
  if (value && value.total > 0 && offset.value >= value.total) {
    offset.value = Math.floor((value.total - 1) / pageSize) * pageSize
  }
})

const busy = computed(() => Boolean(activeRun.value))
const replyRun = computed(() => state.runs.find(run => run.id === knowledgeReply.value?.runId))
const refreshing = computed(() => ingestionRead.loading.value || documentsRead.loading.value)

const heartbeatStale = computed(() => {
  const summary = ingestionRead.data.value
  if (!summary || !summary.worker_last_heartbeat_at) return true
  return summary.worker_heartbeat_age_seconds === null || summary.worker_heartbeat_age_seconds > 45
})

const workerOnline = computed(() =>
  ingestionRead.connection.value === 'connected' && Boolean(ingestionRead.data.value?.actual_enabled) && !heartbeatStale.value,
)

const workerStatusLabel = computed(() => {
  if (ingestionRead.connection.value === 'loading') return '读取中'
  const summary = ingestionRead.data.value
  if (!summary) return '未连接'
  if (!summary.worker_last_heartbeat_at) return '尚未启动'
  if (heartbeatStale.value) return '已暂停或离线'
  if (summary.actual_enabled === true) return '在线'
  if (summary.actual_enabled === false) return '未启用'
  return '状态未知'
})

const workerBadgeClass = computed(() => {
  if (workerOnline.value) return 'success'
  if (ingestionRead.connection.value === 'connected') return 'warning'
  return ''
})

const runtimeStateText = computed(() => {
  if (ingestionRead.connection.value === 'loading') return '正在读取入库服务状态…'
  if (ingestionRead.connection.value === 'disconnected') return '未连接后端服务，暂无法读取实时入库状态'
  const summary = ingestionRead.data.value
  if (!summary) return '入库状态待读取'
  if (!summary.worker_last_heartbeat_at) return '尚未收到入库进程心跳；需要处理文档时在本机手动启动'
  if (heartbeatStale.value) return '入库进程心跳已过期（已暂停或离线）'
  if (summary.actual_enabled === false) return '入库进程在线，但进程内自动入库开关为关闭'
  if (summary.actual_enabled !== true) return '已收到心跳，但入库开关状态未知'
  if (summary.scan_running) return '入库进程在线，正在扫描来源目录'
  return '入库进程在线，按周期巡检来源目录'
})

const totalPages = computed(() => {
  const total = documentsRead.data.value?.total ?? 0
  return Math.max(1, Math.ceil(total / pageSize))
})

const currentPage = computed(() => Math.floor(offset.value / pageSize) + 1)

function docBadgeTone(status: string): string {
  if (status === 'published') return 'success'
  if (['parsing', 'chunking', 'embedding', 'indexing', 'processing', 'running'].includes(status)) return 'info'
  if (['needs_ocr', 'uploaded', 'queued'].includes(status)) return 'warning'
  if (status === 'failed') return 'danger'
  return ''
}

function formatTime(value: string | null): string {
  if (!value) return '暂无'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function refreshAll() {
  void ingestionRead.refresh()
  void documentsRead.refresh()
}

function prevPage() {
  offset.value = Math.max(0, offset.value - pageSize)
}

function nextPage() {
  const total = documentsRead.data.value?.total ?? 0
  if (offset.value + pageSize < total) offset.value += pageSize
}

function ask() {
  const text = question.value.trim()
  if (!text) return
  void askKnowledge(text)
  question.value = ''
}
</script>

<template>
  <section class="page-view kb-main">
    <header class="page-header">
      <div>
        <h1>知识库与资料治理</h1>
        <p>管理企业产品手册与规范文档，追踪 OCR、向量化发布状态与原件溯源。</p>
      </div>
      <div class="header-actions">
        <span v-if="ingestionRead.data.value" class="badge info">
          已发布 {{ ingestionRead.data.value.counts.published }} / {{ ingestionRead.data.value.total_documents }}
        </span>
        <span :class="['badge', workerBadgeClass]">
          入库进程{{ workerStatusLabel }}
        </span>
        <button class="kb-btn-primary" type="button" @click="showManagement = !showManagement">
          {{ showManagement ? '收起上传与治理' : '+ 上传与资料管理' }}
        </button>
      </div>
    </header>

    <section v-if="showManagement" class="kb-card manage-drawer" aria-label="上传与资料管理">
      <div class="ingest-strip">
        <div class="ingest-strip-copy">
          <strong>自动扫描 · 来源只读</strong>
          <span>自动发现已配置目录中的 PDF，重复副本自动跳过；移除源文件不删除已发布知识。</span>
          <span v-if="ingestionRead.data.value?.scan_error" class="ingest-error">
            扫描异常：{{ ingestionRead.data.value.scan_error.message }}
          </span>
        </div>
        <span v-if="ingestionRead.data.value" :class="['badge', workerBadgeClass]">
          最近扫描：{{ formatTime(ingestionRead.data.value.last_scan_at) }}
        </span>
      </div>

      <KnowledgeManagement />

      <div class="stage-row" aria-label="文档处理阶段顺序">
        <span>处理阶段：</span>
        <template v-for="(stage, idx) in knowledgePipelineStages" :key="stage.key">
          <span v-if="idx > 0" class="stage-arrow" aria-hidden="true">→</span>
          <span :class="['badge', stage.key === 'published' ? 'success' : stage.key === 'queued' ? '' : 'info']">
            {{ stage.label }}
          </span>
        </template>
      </div>
    </section>

    <section class="kb-card ask-bar" aria-label="知识库快捷问答">
      <div class="ask-head">
        <strong>知识库快速检索问答</strong>
        <span>仅基于已发布资料作答并附原文引用，资料不足时明确拒绝臆造</span>
      </div>
      <form class="ask-form" @submit.prevent="ask">
        <div class="input-box ask-input-box">
          <Icon name="search" :size="15" class="input-icon" />
          <input
            v-model="question"
            type="text"
            placeholder="输入知识库问题，例如：设备启动前需要检查哪些事项？"
            :disabled="busy"
            aria-label="知识库问题"
          />
        </div>
        <button class="kb-btn-primary ask-submit-btn" type="submit" :disabled="busy || !question.trim()">
          {{ busy ? '处理中…' : '提问 →' }}
        </button>
      </form>
      <div v-if="knowledgeReply" class="ask-reply-wrap">
        <div class="ask-reply-blocks">
          <ResultBlocks
            :blocks="knowledgeReply.blocks"
            :origin-run-id="replyRun?.source === 'backend' ? replyRun.backendRunId : undefined"
            :selected-citation-id="selectedCitationId"
            :selected-citation-key="selectedCitationKey"
            :streaming="replyRun?.status === 'running'"
            :display-frozen="!!replyRun?.displayFrozen || !!replyRun?.readDenied || replyRun?.status === 'cancelling'"
            @citation="emit('citation', $event)"
          />
        </div>
        <RunDecisionSummary :run="replyRun" />
      </div>
    </section>

    <div class="kb-split">
      <aside class="kb-card kb-sidebar" aria-label="文档状态目录">
        <div class="kb-sidebar-head">
          <h2>文档分类与状态</h2>
          <span :class="['badge', workerBadgeClass]">{{ workerStatusLabel }}</span>
        </div>
        <nav class="filter-nav">
          <button type="button" :class="{ 'is-selected': statusFilter === '' }" @click="statusFilter = ''">
            <span>全部文档</span>
            <b v-if="ingestionRead.data.value">{{ ingestionRead.data.value.total_documents }}</b>
          </button>
          <button
            v-for="item in knowledgeStatuses"
            :key="item"
            type="button"
            :class="{ 'is-selected': statusFilter === item }"
            @click="statusFilter = item"
          >
            <span>{{ knowledgeStatusLabels[item] }}</span>
            <b v-if="ingestionRead.data.value">{{ (ingestionRead.data.value.counts as Record<string, number>)[item] ?? 0 }}</b>
          </button>
        </nav>
        <div class="sidebar-meta">
          <span>{{ runtimeStateText }}</span>
          <span v-if="ingestionRead.data.value">最近扫描：{{ formatTime(ingestionRead.data.value.last_scan_at) }}</span>
        </div>
      </aside>

      <div class="kb-workspace">
        <div class="table-toolbar">
          <div class="table-toolbar-left">
            <h2>知识文档</h2>
            <span v-if="documentsRead.connection.value === 'connected' && documentsRead.data.value" class="badge">
              共 {{ documentsRead.data.value.total }} 份
            </span>
          </div>
          <div class="table-controls">
            <div class="input-box doc-search-box">
              <Icon name="search" :size="14" class="input-icon" />
              <input v-model="docKeyword" type="search" placeholder="按文档名称筛选…" aria-label="按文档名称筛选" />
            </div>
            <AppSelect
              v-model="statusFilter"
              class="kb-status-select"
              aria-label="按状态筛选文档"
              size="sm"
              :options="[{ value: '', label: '全部状态' }, ...knowledgeStatuses.map(item => ({ value: item, label: knowledgeStatusLabels[item] }))]"
            />
            <button class="kb-btn-outline" type="button" :disabled="refreshing" @click="refreshAll">
              {{ refreshing ? '读取中…' : '刷新队列' }}
            </button>
          </div>
        </div>

        <section class="kb-card table-card" aria-label="知识文档队列">
          <div v-if="documentsRead.connection.value === 'loading'" class="queue-state" role="status">
            正在读取文档处理队列…
          </div>
          <div v-else-if="documentsRead.connection.value === 'disconnected'" class="queue-state">
            <p>{{ documentsRead.error.value?.message || '知识库未连接，暂无法读取文档队列。' }}</p>
            <button class="link-btn" type="button" @click="refreshAll">重新读取</button>
          </div>
          <div v-else-if="!filteredDocs.length" class="queue-state">
            <WorkbenchEmptyState
              icon="book-open"
              :title="statusFilter || docKeyword ? '当前筛选条件下暂无文档' : '尚未发现可用文档'"
              description="知识问答只使用已发布资料；可清空筛选或点击右上角上传新资料。"
              action-label="返回工作台"
              action-href="#/workspace"
            />
            <button class="link-btn" type="button" @click="docKeyword = ''; statusFilter = ''; refreshAll()">重置筛选并刷新</button>
          </div>
          <div v-else class="table-scroll" tabindex="0" role="region" aria-label="文档处理队列表格，可横向滚动">
            <table class="doc-table">
              <thead>
                <tr>
                  <th>文档名称</th>
                  <th>大小与发布态</th>
                  <th>入库状态</th>
                  <th>处理说明</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="doc in filteredDocs" :key="doc.id">
                  <td>
                    <button class="doc-name-btn" type="button" @click="navigate(`/knowledge/documents/${doc.id}`)">
                      <span class="doc-icon" aria-hidden="true">
                        <Icon name="file-text" :size="15" />
                      </span>
                      <span class="doc-name-text">{{ doc.title || doc.name }}</span>
                    </button>
                  </td>
                  <td class="doc-meta">
                    {{ formatSize(doc.size_bytes) }} · {{ doc.published_revision_id ? '已发布' : '未发布' }}<template v-if="doc.source_missing"> · 来源缺失</template>
                  </td>
                  <td>
                    <StatusBadge :tone="knowledgeStatusTone(doc.status)" dot>{{ knowledgeStatusLabel(doc.status) }}</StatusBadge>
                  </td>
                  <td class="doc-desc">{{ knowledgeStatusDescription(doc) }}</td>
                  <td class="doc-actions-cell">
                    <button class="link-btn" type="button" @click="navigate(`/knowledge/documents/${doc.id}`)">查看溯源 →</button>
                    <a
                      v-if="doc.status === 'published'"
                      class="link-btn"
                      :href="`#/admin/proposals?tab=document-bind&doc=${encodeURIComponent(doc.id)}`"
                    >
                      AI 绑定提案
                    </a>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div
            v-if="documentsRead.connection.value === 'connected' && documentsRead.data.value"
            class="table-foot"
          >
            <span>
              第 {{ currentPage }} / {{ totalPages }} 页 · 共 {{ documentsRead.data.value.total }} 份文档
            </span>
            <div class="foot-btns">
              <button class="kb-btn-outline kb-btn-sm" type="button" :disabled="offset === 0" @click="prevPage">上一页</button>
              <button class="kb-btn-outline kb-btn-sm" type="button" :disabled="offset + pageSize >= documentsRead.data.value.total" @click="nextPage">下一页</button>
            </div>
          </div>
        </section>
      </div>
    </div>

    <p class="page-note">知识问答仅检索已发布文档切块；新上传或扫描文档需发布后生效。扫描件显示“待 OCR”时不代表正在后台执行。</p>
  </section>
</template>

<style scoped>
.kb-main {
  max-width: 1240px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.page-header h1 {
  margin: 0 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.page-header p {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.kb-card {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.kb-btn-primary,
.kb-btn-outline {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.kb-btn-primary {
  background: #2563eb;
  border: 1px solid #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.kb-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.kb-btn-primary:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.kb-btn-outline {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  color: #475569;
  font-weight: 500;
}
.kb-btn-outline:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}
.kb-btn-outline:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.kb-btn-sm {
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: 6px;
}

.manage-drawer {
  padding: 16px 18px;
  display: grid;
  gap: 14px;
}
.ingest-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  font-size: 12.5px;
  color: #475569;
}
.ingest-strip-copy {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ingest-strip-copy strong {
  color: #0f172a;
}
.ingest-error {
  color: #b91c1c;
  font-weight: 500;
}
.stage-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: #64748b;
  padding-top: 2px;
}
.stage-arrow {
  color: #94a3b8;
}

/* 单层焦点输入框 */
.input-box {
  height: 36px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:hover {
  border-color: #94a3b8;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-icon {
  color: #94a3b8;
  flex-shrink: 0;
}
.input-box input {
  width: 100%;
  min-width: 0;
  height: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box input::placeholder {
  color: #94a3b8;
}

.ask-bar {
  padding: 14px 16px;
  display: grid;
  gap: 10px;
}
.ask-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.ask-head strong {
  font-size: 14px;
  color: #0f172a;
}
.ask-head span {
  font-size: 12px;
  color: #64748b;
}
.ask-form {
  display: flex;
  gap: 10px;
}
.ask-input-box {
  flex: 1;
  height: 38px;
}
.ask-submit-btn {
  height: 38px;
  padding: 0 16px;
}
.ask-reply-wrap {
  display: grid;
  gap: 10px;
  padding-top: 6px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
}
.ask-reply-blocks {
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
}

/* 左目录 + 右表格双栏 */
.kb-split {
  display: grid;
  grid-template-columns: 244px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.kb-sidebar {
  padding: 14px;
  display: grid;
  gap: 12px;
  position: sticky;
  top: 16px;
}
.kb-sidebar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 4px;
}
.kb-sidebar-head h2 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
  color: #0f172a;
}
.filter-nav {
  display: grid;
  gap: 3px;
}
.filter-nav button {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.filter-nav button:hover {
  background: #f1f5f9;
  color: #0f172a;
}
.filter-nav button.is-selected {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #2563eb;
  font-weight: 600;
}
.filter-nav b {
  font-family: "SFMono-Regular", ui-monospace, Consolas, monospace;
  font-size: 11.5px;
  font-weight: 600;
  opacity: 0.85;
}
.sidebar-meta {
  padding-top: 10px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  font-size: 11.5px;
  line-height: 1.6;
  color: #64748b;
  display: grid;
  gap: 4px;
}

.kb-workspace {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.table-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.table-toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.table-toolbar-left h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}
.table-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.doc-search-box {
  width: 220px;
}
.kb-status-select {
  min-width: 128px;
}

.table-card {
  overflow: hidden;
}
.queue-state {
  padding: 36px 20px;
  text-align: center;
  color: #64748b;
  font-size: 13px;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.queue-state p {
  margin: 0;
}
.table-scroll {
  overflow-x: auto;
}
table.doc-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.doc-table thead th {
  background: #f8fafc;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  white-space: nowrap;
}
.doc-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  vertical-align: middle;
  color: #0f172a;
}
.doc-table tbody tr:last-child td {
  border-bottom: 0;
}
.doc-table tbody tr:hover td {
  background: #fafcff;
}

.doc-name-btn {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  border: 0;
  background: none;
  padding: 0;
  color: #0f172a;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}
.doc-name-btn:hover {
  color: #2563eb;
}
.doc-icon {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #2563eb;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.doc-name-text {
  overflow-wrap: anywhere;
}
.doc-meta {
  font-size: 12px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.doc-desc {
  font-size: 12.5px;
  color: #475569;
  max-width: 280px;
}
.doc-actions-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.link-btn {
  border: 0;
  background: none;
  padding: 4px 6px;
  color: #2563eb;
  font-size: 12.5px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}
.link-btn:hover {
  text-decoration: underline;
}

.table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  font-size: 12.5px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}
.foot-btns {
  display: flex;
  gap: 6px;
}

.page-note {
  margin: 0;
  font-size: 12px;
  color: #94a3b8;
}

@media (max-width: 960px) {
  .kb-split {
    grid-template-columns: 1fr;
  }
  .kb-sidebar {
    position: static;
  }
}
@media (max-width: 640px) {
  .ask-form {
    flex-direction: column;
  }
  .doc-search-box {
    width: 100%;
    flex: 1 1 180px;
  }
}
</style>
