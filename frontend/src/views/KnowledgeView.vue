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
import { PAGE_SIZE } from '../services/pagination'

defineProps<{ selectedCitationId?: string; selectedCitationKey?: string }>()
const emit = defineEmits<{ citation: [citation: Citation] }>()

const pageSize = PAGE_SIZE
const offset = ref(0)
const statusFilter = ref<'' | KnowledgeStatus>('')
const docKeyword = ref('')
const showManagement = ref(false)
const question = ref('')

const quickPrompts = [
  '设备启动前需要检查哪些事项？',
  '常见报警或故障代码如何排查？',
  '日常维护保养周期与注意事项是什么？',
]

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

const countsMap = computed(() => (ingestionRead.data.value?.counts ?? {}) as Record<string, number>)
const totalDocsCount = computed(() => ingestionRead.data.value?.total_documents ?? 0)
const publishedCount = computed(() => countsMap.value.published ?? 0)
const publishedRate = computed(() => (totalDocsCount.value > 0 ? Math.round((publishedCount.value / totalDocsCount.value) * 100) : 0))
const processingCount = computed(() =>
  (countsMap.value.queued ?? 0)
  + (countsMap.value.parsing ?? 0)
  + (countsMap.value.chunking ?? 0)
  + (countsMap.value.embedding ?? 0)
  + (countsMap.value.indexing ?? 0),
)
const attentionCount = computed(() => (countsMap.value.needs_ocr ?? 0) + (countsMap.value.failed ?? 0))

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

function statusDotClass(status: string): string {
  if (status === 'published') return 'is-success'
  if (['parsing', 'chunking', 'embedding', 'indexing'].includes(status)) return 'is-info'
  if (['needs_ocr', 'queued'].includes(status)) return 'is-warning'
  if (status === 'failed') return 'is-danger'
  return 'is-neutral'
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

function usePrompt(prompt: string) {
  question.value = prompt
}
</script>

<template>
  <section class="page-view kb-main">
    <header class="page-header">
      <div class="header-copy">
        <div class="header-eyebrow">
          <Icon name="book-open" :size="13" />
          <span>企业知识资产与入库管线</span>
        </div>
        <h1>知识库与资料治理</h1>
        <p>管理企业产品手册与规范文档，追踪 OCR、向量化发布状态与原件溯源。</p>
      </div>
      <div class="header-actions">
        <span :class="['worker-pill', workerOnline ? 'is-online' : ingestionRead.connection.value === 'connected' ? 'is-warn' : 'is-off']">
          <span class="worker-dot" aria-hidden="true"></span>
          <span>入库进程{{ workerStatusLabel }}</span>
        </span>
        <button class="kb-btn-primary" type="button" @click="showManagement = !showManagement">
          {{ showManagement ? '收起上传与治理' : '+ 上传与资料管理' }}
        </button>
      </div>
    </header>

    <section v-if="ingestionRead.data.value" class="kpi-strip" aria-label="知识库状态概览">
      <button type="button" :class="['kpi-card', { 'is-active': statusFilter === '' }]" @click="statusFilter = ''">
        <span class="kpi-label">文档总数</span>
        <strong class="kpi-value">{{ totalDocsCount }}</strong>
        <span class="kpi-sub">已纳入索引与队列</span>
      </button>
      <button type="button" :class="['kpi-card', { 'is-active': statusFilter === 'published' }]" @click="statusFilter = 'published'">
        <span class="kpi-label">已发布可检索</span>
        <strong class="kpi-value is-success">{{ publishedCount }}</strong>
        <span class="kpi-sub">发布覆盖率 {{ publishedRate }}%</span>
      </button>
      <div class="kpi-card is-static">
        <span class="kpi-label">处理中 / 排队</span>
        <strong class="kpi-value is-info">{{ processingCount }}</strong>
        <span class="kpi-sub">{{ ingestionRead.data.value.scan_running ? '正在扫描来源目录' : '按周期巡检更新' }}</span>
      </div>
      <button
        type="button"
        :class="['kpi-card', { 'is-active': statusFilter === 'failed' || statusFilter === 'needs_ocr' }]"
        @click="statusFilter = (countsMap.failed ?? 0) > 0 ? 'failed' : 'needs_ocr'"
      >
        <span class="kpi-label">待 OCR / 异常</span>
        <strong :class="['kpi-value', attentionCount > 0 ? 'is-warn' : '']">{{ attentionCount }}</strong>
        <span class="kpi-sub">{{ attentionCount > 0 ? '点击快速筛查异常文档' : '当前无异常阻断' }}</span>
      </button>
    </section>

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
        <span class="stage-title">入库管线</span>
        <div class="stage-steps">
          <template v-for="(stage, idx) in knowledgePipelineStages" :key="stage.key">
            <span v-if="idx > 0" class="stage-arrow" aria-hidden="true">→</span>
            <span :class="['stage-pill', stage.key === 'published' ? 'is-done' : stage.key === 'queued' ? 'is-start' : 'is-mid']">
              {{ stage.label }}
            </span>
          </template>
        </div>
      </div>
    </section>

    <section class="kb-card ask-bar" aria-label="知识库快捷问答">
      <div class="ask-head">
        <div class="ask-head-title">
          <span class="ask-icon"><Icon name="search" :size="14" /></span>
          <strong>知识库快速检索问答</strong>
        </div>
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
          <button
            v-if="question && !busy"
            type="button"
            class="input-clear"
            aria-label="清空问题"
            @click="question = ''"
          >
            <Icon name="x" :size="12" />
          </button>
        </div>
        <button class="kb-btn-primary ask-submit-btn" type="submit" :disabled="busy || !question.trim()">
          {{ busy ? '处理中…' : '提问 →' }}
        </button>
      </form>

      <div class="ask-prompts" aria-label="常用提问示例">
        <span class="ask-prompts-label">示例：</span>
        <button
          v-for="item in quickPrompts"
          :key="item"
          type="button"
          class="prompt-chip"
          :disabled="busy"
          @click="usePrompt(item)"
        >
          {{ item }}
        </button>
      </div>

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
          <h2>文档状态目录</h2>
          <span :class="['badge', workerBadgeClass]">{{ workerStatusLabel }}</span>
        </div>
        <nav class="filter-nav">
          <button type="button" :class="{ 'is-selected': statusFilter === '' }" @click="statusFilter = ''">
            <span class="filter-label">
              <span class="status-dot is-all" aria-hidden="true"></span>
              <span>全部文档</span>
            </span>
            <b v-if="ingestionRead.data.value">{{ ingestionRead.data.value.total_documents }}</b>
          </button>
          <button
            v-for="item in knowledgeStatuses"
            :key="item"
            type="button"
            :class="{ 'is-selected': statusFilter === item }"
            @click="statusFilter = item"
          >
            <span class="filter-label">
              <span :class="['status-dot', statusDotClass(item)]" aria-hidden="true"></span>
              <span>{{ knowledgeStatusLabels[item] }}</span>
            </span>
            <b v-if="ingestionRead.data.value">{{ countsMap[item] ?? 0 }}</b>
          </button>
        </nav>
        <div class="sidebar-meta">
          <p class="sidebar-runtime">{{ runtimeStateText }}</p>
          <span v-if="ingestionRead.data.value" class="sidebar-scan">最近扫描：{{ formatTime(ingestionRead.data.value.last_scan_at) }}</span>
        </div>
      </aside>

      <div class="kb-workspace">
        <div class="table-toolbar">
          <div class="table-toolbar-left">
            <h2>知识文档队列</h2>
            <span v-if="documentsRead.connection.value === 'connected' && documentsRead.data.value" class="count-pill">
              共 {{ documentsRead.data.value.total }} 份
            </span>
          </div>
          <div class="table-controls">
            <div class="input-box doc-search-box">
              <Icon name="search" :size="14" class="input-icon" />
              <input v-model="docKeyword" type="search" placeholder="按文档名称筛选…" aria-label="按文档名称筛选" />
              <button
                v-if="docKeyword"
                type="button"
                class="input-clear"
                aria-label="清空名称筛选"
                @click="docKeyword = ''"
              >
                <Icon name="x" :size="12" />
              </button>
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
          <div v-if="documentsRead.connection.value === 'loading'" class="queue-skeleton" role="status" aria-label="正在读取文档处理队列">
            <div v-for="n in 4" :key="n" class="sk-row">
              <span class="sk-box sk-w40"></span>
              <span class="sk-box sk-w18"></span>
              <span class="sk-box sk-w12"></span>
              <span class="sk-box sk-w24"></span>
            </div>
          </div>

          <div v-else-if="documentsRead.connection.value === 'disconnected'" class="queue-state">
            <p class="queue-error">{{ documentsRead.error.value?.message || '知识库未连接，暂无法读取文档队列。' }}</p>
            <button class="kb-btn-outline kb-btn-sm" type="button" @click="refreshAll">重新读取</button>
          </div>

          <div v-else-if="!filteredDocs.length" class="queue-state">
            <WorkbenchEmptyState
              icon="book-open"
              :title="statusFilter || docKeyword ? '当前筛选条件下暂无文档' : '尚未发现可用文档'"
              description="知识问答只使用已发布资料；可清空筛选或点击右上角上传新资料。"
              action-label="返回工作台"
              action-href="#/workspace"
            />
            <button
              v-if="statusFilter || docKeyword"
              class="kb-btn-outline kb-btn-sm"
              type="button"
              @click="docKeyword = ''; statusFilter = ''; refreshAll()"
            >
              重置筛选并刷新
            </button>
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
                      <span class="doc-name-stack">
                        <span class="doc-name-text">{{ doc.title || doc.name }}</span>
                        <span v-if="doc.name && doc.title && doc.name !== doc.title" class="doc-file-sub">{{ doc.name }}</span>
                      </span>
                    </button>
                  </td>
                  <td class="doc-meta">
                    <div class="meta-chip-group">
                      <span class="meta-chip">{{ formatSize(doc.size_bytes) }}</span>
                      <span :class="['meta-chip', doc.published_revision_id ? 'is-pub' : '']">
                        {{ doc.published_revision_id ? '已发布' : '未发布' }}
                      </span>
                      <span v-if="doc.source_missing" class="meta-chip is-warn">来源缺失</span>
                    </div>
                  </td>
                  <td>
                    <span :class="['badge', docBadgeTone(doc.status)]">{{ knowledgeStatusLabel(doc.status) }}</span>
                  </td>
                  <td class="doc-desc">{{ knowledgeStatusDescription(doc) }}</td>
                  <td class="doc-actions-cell">
                    <button class="action-pill" type="button" @click="navigate(`/knowledge/documents/${doc.id}`)">
                      查看溯源 →
                    </button>
                    <a
                      v-if="doc.status === 'published'"
                      class="action-pill is-secondary"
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

/* 顶部标题区 */
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.header-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary, #2563eb);
  margin-bottom: 5px;
}
.page-header h1 {
  margin: 0 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text, #0f172a);
}
.page-header p {
  margin: 0;
  font-size: 13px;
  color: var(--color-muted, #64748b);
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.worker-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  padding: 0 12px;
  border-radius: var(--radius-pill, 999px);
  font-size: 12.5px;
  font-weight: 600;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.1));
  background: var(--color-surface, #ffffff);
  color: var(--color-secondary, #475569);
}
.worker-pill.is-online {
  background: var(--color-success-bg, #f0fdf4);
  border-color: var(--color-success-border, #bbf7d0);
  color: var(--color-success, #15803d);
}
.worker-pill.is-warn {
  background: var(--color-warning-bg, #fffbeb);
  border-color: var(--color-warning-border, #fde68a);
  color: var(--color-warning, #92400e);
}
.worker-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}

/* KPI 概览条 */
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.kpi-card {
  text-align: left;
  padding: 14px 16px;
  border-radius: var(--radius-panel, 12px);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  background: var(--color-surface, #ffffff);
  display: grid;
  gap: 4px;
  cursor: pointer;
  transition: border-color 140ms ease, box-shadow 140ms ease, background-color 140ms ease;
}
.kpi-card:not(.is-static):hover {
  border-color: var(--color-primary-border, #bfdbfe);
  box-shadow: var(--shadow-card-hover, 0 4px 12px rgba(15, 23, 42, 0.05));
}
.kpi-card.is-active {
  border-color: var(--color-primary, #2563eb);
  background: #fafcff;
}
.kpi-card.is-static {
  cursor: default;
}
.kpi-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--color-muted, #64748b);
}
.kpi-value {
  font-size: 22px;
  line-height: 1.2;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--color-text, #0f172a);
}
.kpi-value.is-success { color: var(--color-success, #15803d); }
.kpi-value.is-info { color: var(--color-primary, #2563eb); }
.kpi-value.is-warn { color: var(--color-warning, #92400e); }
.kpi-sub {
  font-size: 11.5px;
  color: #94a3b8;
}

/* 通用卡片与按钮 */
.kb-card {
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}

.kb-btn-primary,
.kb-btn-outline {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.kb-btn-primary {
  background: var(--color-primary, #2563eb);
  border: 1px solid var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  font-weight: 600;
}
.kb-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-hover, #1d4ed8);
}
.kb-btn-primary:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.kb-btn-outline {
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  color: var(--color-secondary, #475569);
  font-weight: 500;
}
.kb-btn-outline:hover:not(:disabled) {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
}
.kb-btn-outline:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.kb-btn-sm {
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
}

/* 上传与治理抽屉 */
.manage-drawer {
  padding: 16px 18px;
  display: grid;
  gap: 14px;
  border-top: 3px solid var(--color-primary, #2563eb);
}
.ingest-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: var(--radius-card, 8px);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  background: var(--color-canvas, #f8fafc);
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
}
.ingest-strip-copy {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.ingest-strip-copy strong {
  color: var(--color-text, #0f172a);
}
.ingest-error {
  color: var(--color-danger, #b91c1c);
  font-weight: 600;
}
.stage-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.07));
}
.stage-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-muted, #64748b);
}
.stage-steps {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.stage-pill {
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: var(--radius-pill, 999px);
}
.stage-pill.is-start {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-secondary, #475569);
}
.stage-pill.is-mid {
  background: var(--color-info-bg, #eff6ff);
  color: var(--color-info, #1d4ed8);
}
.stage-pill.is-done {
  background: var(--color-success-bg, #f0fdf4);
  color: var(--color-success, #15803d);
}
.stage-arrow {
  color: #94a3b8;
  font-size: 11px;
}

/* 输入框 */
.input-box {
  height: 36px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-control, 8px);
  background: var(--color-surface, #ffffff);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:hover {
  border-color: #94a3b8;
}
.input-box:focus-within {
  border-color: var(--color-primary, #2563eb);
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
  color: var(--color-text, #0f172a);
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
.input-clear {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-muted, #64748b);
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
}
.input-clear:hover {
  color: var(--color-text, #0f172a);
}

/* 快捷问答区 */
.ask-bar {
  padding: 16px 18px;
  display: grid;
  gap: 11px;
}
.ask-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.ask-head-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.ask-icon {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
  display: grid;
  place-items: center;
}
.ask-head strong {
  font-size: 14px;
  color: var(--color-text, #0f172a);
}
.ask-head > span {
  font-size: 12px;
  color: var(--color-muted, #64748b);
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
  padding: 0 18px;
}
.ask-prompts {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.ask-prompts-label {
  font-size: 12px;
  color: #94a3b8;
}
.prompt-chip {
  padding: 4px 10px;
  border-radius: var(--radius-pill, 999px);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.1));
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}
.prompt-chip:hover:not(:disabled) {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
}
.ask-reply-wrap {
  display: grid;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
}
.ask-reply-blocks {
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--color-primary-border, #bfdbfe);
  border-left: 3px solid var(--color-primary, #2563eb);
  background: #fafcff;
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
  color: var(--color-text, #0f172a);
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
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary, #475569);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.filter-nav button:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}
.filter-nav button.is-selected {
  background: var(--color-selected, #eff6ff);
  border-color: var(--color-primary-border, #bfdbfe);
  color: var(--color-primary, #2563eb);
  font-weight: 600;
}
.filter-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
  background: #94a3b8;
}
.status-dot.is-all { background: var(--color-text, #0f172a); }
.status-dot.is-success { background: #16a34a; }
.status-dot.is-info { background: var(--color-primary, #2563eb); }
.status-dot.is-warning { background: #d97706; }
.status-dot.is-danger { background: var(--color-danger, #b91c1c); }

.filter-nav b {
  font-family: var(--font-mono);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  opacity: 0.85;
}
.sidebar-meta {
  padding: 10px 11px;
  border-radius: 8px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.07));
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--color-muted, #64748b);
  display: grid;
  gap: 5px;
}
.sidebar-runtime {
  margin: 0;
}
.sidebar-scan {
  font-family: var(--font-mono);
  font-size: 11px;
  color: #94a3b8;
}

/* 文档表格主区 */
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
  color: var(--color-text, #0f172a);
}
.count-pill {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-muted, #64748b);
  background: var(--color-surface-subtle, #f1f5f9);
  padding: 2px 9px;
  border-radius: var(--radius-pill, 999px);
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

/* 骨架态 */
.queue-skeleton {
  padding: 16px;
  display: grid;
  gap: 12px;
}
.sk-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.06));
}
.sk-row:last-child { border-bottom: 0; }
.sk-box {
  height: 14px;
  border-radius: 6px;
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 200% 100%;
  animation: kb-shimmer 1.4s infinite;
}
.sk-w40 { width: 40%; }
.sk-w18 { width: 18%; }
.sk-w12 { width: 12%; }
.sk-w24 { width: 24%; }
@keyframes kb-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.queue-state {
  padding: 36px 20px;
  text-align: center;
  color: var(--color-muted, #64748b);
  font-size: 13px;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.queue-state p {
  margin: 0;
}
.queue-error {
  color: var(--color-danger, #b91c1c);
  font-weight: 500;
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
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  padding: 11px 14px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  white-space: nowrap;
}
.doc-table tbody td {
  padding: 13px 14px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  vertical-align: middle;
  color: var(--color-text, #0f172a);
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
  gap: 10px;
  border: 0;
  background: none;
  padding: 0;
  color: var(--color-text, #0f172a);
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}
.doc-name-btn:hover .doc-name-text {
  color: var(--color-primary, #2563eb);
}
.doc-icon {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  background: var(--color-selected, #eff6ff);
  border: 1px solid var(--color-primary-border, #bfdbfe);
  color: var(--color-primary, #2563eb);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.doc-name-stack {
  display: grid;
  gap: 2px;
}
.doc-name-text {
  overflow-wrap: anywhere;
  transition: color 140ms ease;
}
.doc-file-sub {
  font-size: 11.5px;
  font-weight: 400;
  color: #94a3b8;
  font-family: var(--font-mono);
}

.meta-chip-group {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.meta-chip {
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
  background: var(--color-surface-subtle, #f1f5f9);
  padding: 2px 7px;
  border-radius: 5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.meta-chip.is-pub {
  background: var(--color-success-bg, #f0fdf4);
  color: var(--color-success, #15803d);
}
.meta-chip.is-warn {
  background: var(--color-warning-bg, #fffbeb);
  color: var(--color-warning, #92400e);
}

.doc-desc {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--color-secondary, #475569);
  max-width: 280px;
}
.doc-actions-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.action-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.action-pill:hover {
  background: var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  border-color: var(--color-primary, #2563eb);
}
.action-pill.is-secondary {
  border-color: var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  color: var(--color-secondary, #475569);
}
.action-pill.is-secondary:hover {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
}

.table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  background: var(--color-canvas, #f8fafc);
  font-size: 12.5px;
  color: var(--color-muted, #64748b);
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
  .kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .kb-split {
    grid-template-columns: 1fr;
  }
  .kb-sidebar {
    position: static;
  }
}
@media (max-width: 640px) {
  .kpi-strip {
    grid-template-columns: 1fr;
  }
  .ask-form {
    flex-direction: column;
  }
  .doc-search-box {
    width: 100%;
    flex: 1 1 180px;
  }
}
</style>
