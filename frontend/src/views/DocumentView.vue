<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { navigate } from '../platform'
import { knowledgeStatusDescription, knowledgeStatusLabel } from '../services/knowledge'
import { useKnowledgeDocument } from '../composables/useKnowledge'
import Icon from '../components/Icon.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { knowledgeStatusTone } from '../utils/status-tone'

const props = defineProps<{ documentId: string; page?: number }>()
const read = useKnowledgeDocument(() => props.documentId)
const doc = computed(() => read.data.value)

const copiedTarget = ref<'citation' | 'sha' | ''>('')
let copyTimer: number | undefined

onBeforeUnmount(() => {
  if (copyTimer !== undefined) window.clearTimeout(copyTimer)
})

function copyText(value: string, target: 'citation' | 'sha') {
  const markCopied = () => {
    copiedTarget.value = target
    if (copyTimer !== undefined) window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copiedTarget.value = '' }, 1800)
  }
  if (navigator.clipboard?.writeText) {
    void navigator.clipboard.writeText(value).then(markCopied).catch(() => fallbackCopy(value, markCopied))
  } else {
    fallbackCopy(value, markCopied)
  }
}

function fallbackCopy(value: string, onDone: () => void) {
  const ta = document.createElement('textarea')
  ta.value = value
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  try {
    document.execCommand('copy')
    onDone()
  } finally {
    document.body.removeChild(ta)
  }
}

function copyCitationLink() {
  const suffix = props.page ? `?page=${props.page}` : ''
  copyText(`#/knowledge/documents/${props.documentId}${suffix}`, 'citation')
}

function copySha() {
  if (!doc.value?.sha256) return
  copyText(doc.value.sha256, 'sha')
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function formatTime(value: string | null): string {
  if (!value) return '暂无'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function shortHash(value: string | null): string {
  if (!value) return '无'
  return value.length > 16 ? `${value.slice(0, 12)}…` : value
}

const errorLabels: Record<string, string> = {
  PDF_NEEDS_OCR: '需要文字识别',
  PDF_PARSE_FAILED: '文档解析失败',
  PDF_TOO_LARGE: '文件超过大小限制',
  SOURCE_CHANGED: '来源文件已变化',
  SOURCE_UNAVAILABLE: '来源暂不可读取',
  EMBEDDING_FAILED: '文档向量化失败',
  INDEXING_FAILED: '知识索引写入失败',
  COLLECTION_INCOMPATIBLE: '知识索引结构不兼容',
  ATTEMPTS_EXHAUSTED: '处理次数已达上限',
  INGESTION_FAILED: '文档处理失败',
}
function errorLabel(code: string): string {
  return errorLabels[code] ? `${errorLabels[code]}（${code}）` : code
}
function errorTitleOnly(code: string): string {
  return errorLabels[code] ?? code
}
function vectorModeLabel(mode: string): string {
  return mode === 'dense-only' ? '稠密向量（dense-only）' : mode
}

function statusBadgeTone(status: string): string {
  if (status === 'published') return 'published'
  if (['parsing', 'chunking', 'embedding', 'indexing', 'queued'].includes(status)) return 'indexing'
  if (status === 'needs_ocr') return 'warning'
  if (status === 'failed') return 'failed'
  return 'neutral'
}

const progressPercent = computed(() => {
  if (!doc.value || !doc.value.chunk_count) return 0
  return Math.min(100, Math.round((doc.value.indexed_chunks / doc.value.chunk_count) * 100))
})
</script>

<template>
  <section class="page-view doc-shell">
    <div class="breadcrumb-row">
      <div class="breadcrumb-left">
        <button class="doc-btn" type="button" @click="navigate('/knowledge')">
          <Icon name="arrow-left" :size="15" />
          <span>返回知识库</span>
        </button>
        <span class="breadcrumb-sep" aria-hidden="true">/</span>
        <span class="doc-id-tag">{{ documentId }}</span>
      </div>
      <span v-if="doc" class="muted-note">最近更新：{{ formatTime(doc.updated_at) }}</span>
    </div>

    <section v-if="read.connection.value === 'unarchived'" class="doc-panel state-panel" role="status">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>未归档文档引用</h2>
      <p>{{ read.error.value?.message || '该引用尚未关联已归档文档，暂不提供详情或正文预览。' }}</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate('/knowledge')">返回知识库</button>
      </div>
    </section>

    <section v-else-if="read.connection.value === 'loading'" class="doc-panel state-panel" role="status">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>正在读取文档详情…</h2>
      <p>正在同步文档元数据、切片进度与处理版本记录。</p>
    </section>

    <section v-else-if="read.connection.value === 'not_found'" class="doc-panel state-panel" role="status">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>未找到这份知识文档</h2>
      <p>该文档编号未在当前平台数据库中登记，请返回文档队列重新选择。</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate('/knowledge')">返回知识库</button>
      </div>
    </section>

    <section v-else-if="read.connection.value === 'disconnected'" class="doc-panel state-panel" role="alert">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>知识库服务未连接</h2>
      <p>{{ read.error.value?.message || '暂无法读取文档详情，请确认后端 API 可达。' }}</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate('/knowledge')">返回知识库</button>
        <button class="doc-btn doc-btn-primary" type="button" :disabled="read.loading.value" @click="read.refresh()">刷新状态</button>
      </div>
    </section>

    <template v-else-if="doc">
      <div v-if="page" class="doc-page-hit" role="status">
        <div class="doc-page-hit-main">
          <Icon name="file-text" :size="16" class="hit-icon" />
          <strong>命中来源定位：物理第 {{ page }} 页</strong>
          <span class="doc-page-hit-desc">由 AI 问答引用溯源进入，请结合下方已发布版本与内容指纹核对条款原文。</span>
        </div>
        <button type="button" class="doc-btn doc-btn-sm" @click="copyCitationLink">
          {{ copiedTarget === 'citation' ? '已复制定位' : '复制溯源定位' }}
        </button>
      </div>

      <section class="doc-panel doc-header-panel">
        <div class="doc-header-info">
          <span class="doc-eyebrow">文档资料与原件溯源</span>
          <h1 class="doc-title">{{ doc.title || doc.name }}</h1>
          <p class="doc-desc">{{ knowledgeStatusDescription(doc) }}</p>
        </div>
        <div class="doc-header-actions">
          <StatusBadge :tone="knowledgeStatusTone(doc.status)" dot>{{ knowledgeStatusLabel(doc.status) }}</StatusBadge>
          <button
            class="doc-btn"
            :class="{ 'is-spinning': read.loading.value }"
            type="button"
            :disabled="read.loading.value"
            @click="read.refresh()"
          >
            <svg class="refresh-svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
              <path d="M3 3v5h5" />
              <path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" />
              <path d="M16 16h5v5" />
            </svg>
            <span>{{ read.loading.value ? '刷新中…' : '刷新状态' }}</span>
          </button>
        </div>
      </section>

      <div v-if="doc.error" class="alert-banner danger" role="alert">
        <span class="alert-icon" aria-hidden="true">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
        </span>
        <div class="alert-body">
          <div class="alert-title">
            <span>处理异常说明：{{ errorTitleOnly(doc.error.code) }}</span>
            <span class="alert-code" :title="errorLabel(doc.error.code)">{{ doc.error.code }}</span>
          </div>
          <div class="alert-text">{{ doc.error.message }}</div>
        </div>
      </div>

      <div v-if="doc.source_missing" class="alert-banner warning" role="status">
        <span class="alert-icon" aria-hidden="true">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
            <line x1="12" y1="9" x2="12" y2="13" />
            <line x1="12" y1="17" x2="12.01" y2="17" />
          </svg>
        </span>
        <div class="alert-body">
          <div class="alert-title">来源文件当前缺失</div>
          <div class="alert-text">只读来源目录中当前未检测到该文档的源文件；若已有发布版本，已发布知识仍保留只读溯源。</div>
        </div>
      </div>

      <div class="doc-detail-grid">
        <aside class="doc-panel doc-meta-sidebar" aria-label="文档概览与索引状态">
          <h2 class="sidebar-title">文档概览与索引状态</h2>

          <div class="doc-progress-block">
            <div class="doc-progress-head">
              <span>切片索引进度</span>
              <strong>{{ doc.indexed_chunks }} / {{ doc.chunk_count }}</strong>
            </div>
            <div class="doc-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="progressPercent">
              <div
                class="doc-progress-fill"
                :class="{ 'is-danger': doc.status === 'failed' }"
                :style="{ width: `${progressPercent}%` }"
              ></div>
            </div>
            <div class="doc-progress-sub">
              <span>已嵌入 {{ doc.embedded_chunks }} 片</span>
              <span>{{ vectorModeLabel(doc.vector_mode) }}</span>
            </div>
          </div>

          <dl class="doc-meta-list">
            <div class="meta-item">
              <dt>文件大小 / 页数</dt>
              <dd>{{ formatSize(doc.size_bytes) }} · {{ doc.page_count }} 页</dd>
            </div>
            <div class="meta-item">
              <dt>内容指纹 (SHA-256)</dt>
              <dd>
                <span class="mono-text" :title="doc.sha256">{{ shortHash(doc.sha256) }}</span>
                <button v-if="doc.sha256" type="button" class="doc-btn doc-btn-ghost doc-btn-sm" @click="copySha">
                  {{ copiedTarget === 'sha' ? '已复制' : '复制' }}
                </button>
              </dd>
            </div>
            <div class="meta-item">
              <dt>已发布版本</dt>
              <dd>
                <span class="mono-text">{{ doc.published_revision_id ? shortHash(doc.published_revision_id) : '尚未发布' }}</span>
                <span v-if="doc.published_revision_id" class="doc-badge published">生效中</span>
              </dd>
            </div>
            <div class="meta-item">
              <dt>嵌入模型</dt>
              <dd class="mono-text">{{ doc.embedding_model }}</dd>
            </div>
            <div class="meta-item">
              <dt>最近更新时间</dt>
              <dd>{{ formatTime(doc.updated_at) }}</dd>
            </div>
          </dl>
        </aside>

        <div class="doc-detail-main">
          <section class="doc-panel doc-table-card">
            <div class="doc-section-heading">
              <h2>
                <span>处理版本记录</span>
                <span class="count-pill">{{ doc.revisions.length }} 条</span>
              </h2>
              <span class="muted-note">按最近更新时间倒序展示</span>
            </div>
            <div class="doc-table-scroll" tabindex="0" role="region" aria-label="文档处理版本表格，可横向滚动">
              <table class="doc-table">
                <thead>
                  <tr>
                    <th>处理版本</th>
                    <th>阶段</th>
                    <th>切片 / 索引</th>
                    <th>尝试</th>
                    <th>更新时间</th>
                    <th>异常说明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="rev in doc.revisions" :key="rev.revision_id">
                    <td>
                      <span class="rev-cell">
                        <span class="mono-text">{{ shortHash(rev.revision_id) }}</span>
                        <span v-if="rev.revision_id === doc.published_revision_id" class="doc-badge published">已发布</span>
                      </span>
                    </td>
                    <td><StatusBadge :tone="knowledgeStatusTone(rev.status)">{{ knowledgeStatusLabel(rev.status) }}</StatusBadge></td>
                    <td class="mono-text">{{ rev.indexed_chunks }} / {{ rev.chunk_count }}</td>
                    <td class="mono-text">{{ rev.attempts }}</td>
                    <td class="muted-note">{{ formatTime(rev.updated_at) }}</td>
                    <td class="document-desc-cell">{{ rev.error ? rev.error.message : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section class="doc-panel doc-table-card">
            <div class="doc-section-heading">
              <h2>
                <span>来源引用摘要</span>
                <span class="count-pill">{{ doc.sources.length }} 条</span>
              </h2>
              <span class="muted-note">不展示宿主机文件路径</span>
            </div>
            <div class="doc-table-scroll" tabindex="0" role="region" aria-label="文档来源摘要表格，可横向滚动">
              <table class="doc-table">
                <thead>
                  <tr>
                    <th>来源</th>
                    <th>状态</th>
                    <th>已发布引用</th>
                    <th>最近观察</th>
                    <th>缺失记录</th>
                    <th>异常</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!doc.sources.length">
                    <td colspan="6" class="empty-cell">暂无来源记录。</td>
                  </tr>
                  <tr v-for="(item, index) in doc.sources" :key="index">
                    <td>来源 #{{ index + 1 }}</td>
                    <td><span :class="['doc-badge', item.ready ? 'published' : 'indexing']">{{ item.ready ? '已就绪' : '待稳定' }}</span></td>
                    <td class="mono-text">{{ item.published_sha256 ? shortHash(item.published_sha256) : '未发布' }}</td>
                    <td class="muted-note">{{ formatTime(item.last_seen_at) }}</td>
                    <td class="muted-note">{{ item.missing_since ? formatTime(item.missing_since) : '正常' }}</td>
                    <td class="document-desc-cell">{{ item.error ? item.error.message : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <KnowledgeManagement :key="documentId" :document-id="documentId" />
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.doc-shell {
  max-width: 1280px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.doc-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.doc-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.doc-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.doc-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.doc-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.doc-btn-ghost {
  border-color: transparent;
  background: transparent;
  color: #475569;
  padding: 0 8px;
}
.doc-btn-ghost:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}
.doc-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: 6px;
}
.doc-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

@keyframes doc-spin {
  to { transform: rotate(360deg); }
}
.doc-btn.is-spinning .refresh-svg {
  animation: doc-spin 0.7s linear infinite;
}

.doc-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.doc-badge.published {
  background: #ecfdf5;
  color: #047857;
  border-color: #a7f3d0;
}
.doc-badge.indexing {
  background: #eff6ff;
  color: #2563eb;
  border-color: #bfdbfe;
}
.doc-badge.warning {
  background: #fffbeb;
  color: #b45309;
  border-color: #fde68a;
}
.doc-badge.failed {
  background: #fef2f2;
  color: #b91c1c;
  border-color: #fecaca;
}
.doc-badge.neutral {
  background: #f1f5f9;
  color: #475569;
  border-color: rgba(15, 23, 42, 0.09);
}

.breadcrumb-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.breadcrumb-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.breadcrumb-sep {
  color: #cbd5e1;
  font-size: 12px;
}
.doc-id-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  color: #64748b;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  padding: 2px 8px;
  border-radius: 6px;
}
.muted-note {
  font-size: 12px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}

.doc-page-hit {
  padding: 12px 16px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-left: 4px solid #2563eb;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
  font-size: 13px;
  color: #0f172a;
}
.doc-page-hit-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.hit-icon {
  color: #2563eb;
  flex-shrink: 0;
}
.doc-page-hit strong {
  color: #1d4ed8;
  font-weight: 600;
}
.doc-page-hit-desc {
  color: #475569;
  font-size: 12.5px;
}

.doc-header-panel {
  padding: 20px 22px;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}
.doc-header-info {
  min-width: 0;
  flex: 1 1 420px;
  display: grid;
  gap: 6px;
}
.doc-eyebrow {
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  letter-spacing: 0.02em;
}
.doc-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.015em;
  line-height: 1.3;
  word-break: break-word;
}
.doc-desc {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}
.doc-header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.alert-banner {
  padding: 13px 16px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: flex-start;
  gap: 12px;
  font-size: 13px;
}
.alert-banner.danger {
  background: #fef2f2;
  border-color: #fecaca;
  border-left: 4px solid #dc2626;
  color: #7f1d1d;
}
.alert-banner.warning {
  background: #fffbeb;
  border-color: #fde68a;
  border-left: 4px solid #d97706;
  color: #78350f;
}
.alert-icon {
  flex-shrink: 0;
  margin-top: 2px;
}
.alert-body {
  display: grid;
  gap: 3px;
  min-width: 0;
}
.alert-title {
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.alert-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11.5px;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.75);
  border: 1px solid currentColor;
  opacity: 0.88;
}
.alert-text {
  font-size: 12.5px;
  opacity: 0.92;
}

.doc-detail-grid {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.doc-meta-sidebar {
  padding: 18px;
  display: grid;
  gap: 16px;
  position: sticky;
  top: 16px;
}
.sidebar-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  color: #0f172a;
}

.doc-progress-block {
  display: grid;
  gap: 8px;
  padding: 13px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.doc-progress-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 12.5px;
  color: #475569;
}
.doc-progress-head strong {
  color: #0f172a;
  font-variant-numeric: tabular-nums;
  font-size: 13px;
}
.doc-progress-track {
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}
.doc-progress-fill {
  height: 100%;
  background: #2563eb;
  border-radius: 999px;
  transition: width 240ms ease;
}
.doc-progress-fill.is-danger {
  background: #dc2626;
}
.doc-progress-sub {
  font-size: 12px;
  color: #64748b;
  display: flex;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.doc-meta-list {
  display: grid;
  gap: 12px;
  margin: 0;
}
.meta-item {
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.meta-item:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}
.doc-meta-list dt {
  font-size: 12px;
  color: #64748b;
}
.doc-meta-list dd {
  margin: 3px 0 0;
  font-size: 13px;
  color: #0f172a;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.mono-text {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

.doc-detail-main {
  min-width: 0;
  display: grid;
  gap: 16px;
}
.doc-table-card {
  padding: 18px 20px;
  display: grid;
  gap: 12px;
}
.doc-section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.doc-section-heading h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.count-pill {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.09);
  padding: 1px 8px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}

.doc-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.doc-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 620px;
  font-size: 13px;
}
.doc-table thead th {
  text-align: left;
  padding: 10px 12px;
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  white-space: nowrap;
}
.doc-table tbody td {
  padding: 11px 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  color: #0f172a;
  vertical-align: middle;
}
.doc-table tbody tr:last-child td {
  border-bottom: 0;
}
.doc-table tbody tr:hover td {
  background: #f8fafc;
}
.rev-cell {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
.document-desc-cell {
  color: #475569;
  max-width: 260px;
}
.empty-cell {
  text-align: center;
  color: #64748b;
  padding: 24px 12px;
}

.state-panel {
  padding: 40px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.state-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.09);
  color: #475569;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.state-panel h2 {
  margin: 4px 0 0;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}
.state-panel p {
  margin: 0;
  max-width: 460px;
  font-size: 13px;
  color: #475569;
}
.state-actions {
  margin-top: 6px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: center;
}

@media (max-width: 980px) {
  .doc-detail-grid {
    grid-template-columns: 1fr;
  }
  .doc-meta-sidebar {
    position: static;
  }
}
</style>
