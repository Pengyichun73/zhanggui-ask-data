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

defineProps<{ selectedCitationId?: string; selectedCitationKey?: string }>()
const emit = defineEmits<{ citation: [citation: Citation] }>()

const pageSize = 20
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

const workerStatusLabel = computed(() => {
  if (ingestionRead.connection.value === 'loading') return '读取中'
  const summary = ingestionRead.data.value
  if (!summary) return '未连接'
  if (!summary.worker_last_heartbeat_at) return '尚未启动'
  if (heartbeatStale.value) return '已暂停或离线'
  if (summary.actual_enabled === true) return '已启用'
  if (summary.actual_enabled === false) return '未启用'
  return '状态未知'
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
  <section class="page-view">
    <div class="page-heading">
      <div>
        <span class="eyebrow plain">知识库与文件治理</span>
        <h1>知识库</h1>
        <p>查阅已发布资料、上传管理文档，并核对问答中的手册与图示来源。</p>
      </div>
      <div class="inline-actions wrap">
        <span v-if="ingestionRead.data.value" class="badge info">已发布 {{ ingestionRead.data.value.counts.published }} / {{ ingestionRead.data.value.total_documents }}</span>
        <button class="button primary" type="button" @click="showManagement = !showManagement">
          {{ showManagement ? '收起上传与治理' : '+ 上传与资料管理' }}
        </button>
      </div>
    </div>

    <section v-if="showManagement" class="panel knowledge-management-drawer">
      <div class="ingestion-banner">
        <div class="ingestion-banner-head">
          <h2>自动扫描 · 来源只读</h2>
          <span :class="['badge', ingestionRead.connection.value === 'connected' ? (ingestionRead.data.value?.actual_enabled && !heartbeatStale ? 'running' : 'queued') : 'unknown']">
            {{ workerStatusLabel }}
          </span>
        </div>
        <p>自动发现已配置来源中的 PDF，重复副本跳过。移除源文件不删除已发布知识。</p>
        <div class="ingestion-status-line">
          <span>{{ runtimeStateText }}</span>
          <template v-if="ingestionRead.connection.value === 'connected' && ingestionRead.data.value">
            <span>最近扫描：{{ formatTime(ingestionRead.data.value.last_scan_at) }}</span>
            <span>已发布：{{ ingestionRead.data.value.counts.published }} / 文档：{{ ingestionRead.data.value.total_documents }}</span>
            <span v-if="ingestionRead.data.value.scan_error" class="ingestion-error-text">扫描异常：{{ ingestionRead.data.value.scan_error.message }}</span>
          </template>
        </div>
      </div>
      <KnowledgeManagement />
      <div class="stage-legend-card">
        <h3>处理阶段说明</h3>
        <div class="stage-pill-row" aria-label="文档处理阶段顺序">
          <span
            v-for="stage in knowledgePipelineStages"
            :key="stage.key"
            :class="['stage-pill', stage.key === 'published' ? 'stage-published' : stage.key === 'queued' ? '' : 'stage-active']"
          >{{ stage.label }}</span>
        </div>
      </div>
    </section>

    <div class="panel knowledge-ask">
      <div class="section-heading">
        <h2>知识问答 <span>检索现有知识与已发布文档</span></h2>
        <span class="muted small">回答附带来源引用，资料不足时明确说明</span>
      </div>
      <form class="knowledge-ask-form" @submit.prevent="ask">
        <input v-model="question" type="text" placeholder="输入知识库问题，例如：设备启动前需要检查哪些事项？" :disabled="busy" aria-label="知识库问题" />
        <button class="button primary" type="submit" :disabled="busy || !question.trim()">{{ busy ? '处理中' : '提问' }} <Icon name="arrow-up" :size="16" /></button>
      </form>
      <div v-if="knowledgeReply" class="result-blocks"><ResultBlocks :blocks="knowledgeReply.blocks" :origin-run-id="replyRun?.source === 'backend' ? replyRun.backendRunId : undefined" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" :streaming="replyRun?.status === 'running'" :display-frozen="!!replyRun?.displayFrozen || !!replyRun?.readDenied || replyRun?.status === 'cancelling'" @citation="emit('citation', $event)" /></div>
    </div>

    <RunDecisionSummary v-if="knowledgeReply" :run="replyRun" />

    <div class="knowledge-split">
      <aside class="panel knowledge-sidebar" aria-label="知识目录与状态筛选">
        <div class="knowledge-sidebar-head">
          <h2>文档分类与状态</h2>
          <span :class="['badge', ingestionRead.connection.value === 'connected' ? (ingestionRead.data.value?.actual_enabled && !heartbeatStale ? 'running' : 'queued') : 'unknown']">
            {{ workerStatusLabel }}
          </span>
        </div>
        <nav class="knowledge-filter-nav">
          <button type="button" :class="{ selected: statusFilter === '' }" @click="statusFilter = ''">
            <span>全部文档</span>
            <b v-if="ingestionRead.data.value">{{ ingestionRead.data.value.total_documents }}</b>
          </button>
          <button v-for="item in knowledgeStatuses" :key="item" type="button" :class="{ selected: statusFilter === item }" @click="statusFilter = item">
            <span>{{ knowledgeStatusLabels[item] }}</span>
            <b v-if="ingestionRead.data.value">{{ (ingestionRead.data.value.counts as Record<string, number>)[item] ?? 0 }}</b>
          </button>
        </nav>
        <div class="knowledge-sidebar-meta">
          <p class="muted small">{{ runtimeStateText }}</p>
          <p v-if="ingestionRead.data.value" class="muted small">最近扫描：{{ formatTime(ingestionRead.data.value.last_scan_at) }}</p>
        </div>
      </aside>

      <div class="knowledge-workspace">
        <div class="queue-header">
          <div class="section-heading">
            <h2>
              知识文档
              <span v-if="documentsRead.connection.value === 'connected' && documentsRead.data.value">共 {{ documentsRead.data.value.total }} 份</span>
            </h2>
          </div>
          <div class="queue-controls">
            <input v-model="docKeyword" type="search" class="v2-search-input" placeholder="按文档名称筛选…" aria-label="按文档名称筛选" />
            <AppSelect v-model="statusFilter" class="status-filter" aria-label="按状态筛选文档" size="sm" :options="[{ value: '', label: '全部状态' }, ...knowledgeStatuses.map(item => ({ value: item, label: knowledgeStatusLabels[item] }))]" />
            <button class="button secondary" type="button" :disabled="refreshing" @click="refreshAll">
              {{ refreshing ? '读取中…' : '刷新' }}
            </button>
          </div>
        </div>

        <div class="panel management-table-panel">
          <div v-if="documentsRead.connection.value === 'loading'" class="queue-empty" role="status">正在读取文档处理队列…</div>
          <div v-else-if="documentsRead.connection.value === 'disconnected'" class="queue-empty">
            <p>{{ documentsRead.error.value?.message || '知识库未连接，暂无法读取文档队列。' }}</p>
            <button class="text-button" type="button" @click="refreshAll">重新读取</button>
          </div>
          <div v-else-if="!filteredDocs.length" class="queue-empty"><WorkbenchEmptyState icon="book-open" :title="statusFilter || docKeyword ? '当前筛选条件下暂无文档' : '尚未发现可用文档'" description="知识问答只使用已发布资料；可清空筛选或点击右上角上传新资料。" action-label="返回工作台" action-href="#/workspace" /><button class="text-button" type="button" @click="docKeyword = ''; statusFilter = ''; refreshAll()">重置筛选并刷新</button></div>
          <div v-else class="table-scroll management-table-scroll" tabindex="0" role="region" aria-label="文档处理队列表格，可横向滚动">
          <table class="document-table">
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
                <td class="document-cell">
                  <button class="document-title-button doc-name-btn" type="button" @click="navigate(`/knowledge/documents/${doc.id}`)">
                    <Icon name="file-text" :size="16" />
                    <strong>{{ doc.title || doc.name }}</strong>
                  </button>
                </td>
                <td class="muted small">
                  {{ formatSize(doc.size_bytes) }} · {{ doc.published_revision_id ? '已发布' : '未发布' }}<template v-if="doc.source_missing"> · 来源缺失</template>
                </td>
                <td>
                  <span :class="['badge', doc.status]">{{ knowledgeStatusLabel(doc.status) }}</span>
                </td>
                <td class="document-desc-cell">{{ knowledgeStatusDescription(doc) }}</td>
                <td class="document-action-cell">
                  <button class="text-button" type="button" @click="navigate(`/knowledge/documents/${doc.id}`)">查看溯源</button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
          <div v-if="documentsRead.connection.value === 'connected' && documentsRead.data.value && documentsRead.data.value.total > pageSize" class="pagination-bar">
            <span>第 {{ currentPage }} / {{ totalPages }} 页 · 共 {{ documentsRead.data.value.total }} 份</span>
            <div class="inline-actions">
              <button class="button secondary" type="button" :disabled="offset === 0" @click="prevPage">上一页</button>
              <button class="button secondary" type="button" :disabled="offset + pageSize >= documentsRead.data.value.total" @click="nextPage">下一页</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <p class="page-footnote">知识问答可检索已迁入的知识片段；本页新文档需发布后才能参与检索。扫描件显示“待 OCR”，不表示 OCR 已启用或正在执行。</p>
  </section>
</template>
