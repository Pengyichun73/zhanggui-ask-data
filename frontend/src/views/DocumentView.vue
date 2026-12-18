<script setup lang="ts">
import { computed } from 'vue'
import { navigate } from '../platform'
import { knowledgeStatusDescription, knowledgeStatusLabel } from '../services/knowledge'
import { useKnowledgeDocument } from '../composables/useKnowledge'
import Icon from '../components/Icon.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'

const props = defineProps<{ documentId: string; page?: number }>()
const read = useKnowledgeDocument(() => props.documentId)
const doc = computed(() => read.data.value)

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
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
function vectorModeLabel(mode: string): string {
  return mode === 'dense-only' ? '稠密向量（dense-only）' : mode
}
</script>

<template>
  <section class="page-view">
    <button class="text-button back-link" type="button" @click="navigate('/knowledge')">
      <Icon name="arrow-left" :size="16" />返回知识库
    </button>

    <div v-if="read.connection.value === 'unarchived'" class="panel empty-state">
      <Icon name="file-text" :size="36" />
      <h2>未归档文档引用</h2>
      <p>{{ read.error.value?.message || '该引用尚未关联已归档文档，暂不提供详情或正文预览。' }}</p>
      <button class="button secondary" type="button" @click="navigate('/knowledge')">返回知识库</button>
    </div>

    <div v-else-if="read.connection.value === 'loading'" class="panel empty-state">
      <p>正在读取文档详情…</p>
    </div>

    <div v-else-if="read.connection.value === 'not_found'" class="panel empty-state">
      <Icon name="file-text" :size="36" />
      <h2>未找到这份知识文档</h2>
      <p>该文档编号未在当前平台数据库中登记，请返回文档队列重新选择。</p>
      <button class="button secondary" type="button" @click="navigate('/knowledge')">返回知识库</button>
    </div>

    <div v-else-if="read.connection.value === 'disconnected'" class="panel empty-state">
      <Icon name="file-text" :size="36" />
      <h2>知识库服务未连接</h2>
      <p>{{ read.error.value?.message || '暂无法读取文档详情，请确认后端 API 可达。' }}</p>
      <button class="button secondary" type="button" @click="read.refresh()">刷新状态</button>
    </div>

    <template v-else-if="doc">
      <p v-if="page" class="panel" role="status">图示来源：物理第 {{ page }} 页。当前页面显示文档登记信息，不等同于 PDF 原页预览。</p>
      <div class="page-heading">
        <div>
          <span class="eyebrow plain">文档资料与来源</span>
          <h1>{{ doc.title || doc.name }}</h1>
          <p>{{ knowledgeStatusDescription(doc) }}</p>
        </div>
        <div class="inline-actions">
          <span :class="['badge', doc.status]">{{ knowledgeStatusLabel(doc.status) }}</span>
          <button class="button secondary" type="button" :disabled="read.loading.value" @click="read.refresh()">刷新状态</button>
        </div>
      </div>

      <div v-if="doc.error" class="panel error-panel">
        <h2>处理异常说明</h2>
        <p>{{ doc.error.message }}</p>
        <p class="small">异常类型：{{ errorLabel(doc.error.code) }}</p>
      </div>

      <div v-if="doc.source_missing" class="panel warning-panel">
        <h2>来源文件当前缺失</h2>
        <p>只读来源目录中当前未检测到该文档的源文件；若已有发布版本，已发布知识仍会保留。</p>
      </div>

      <details class="panel document-processing-details">
      <summary>处理详情与版本记录 · {{ doc.revisions.length }} 条版本</summary>
      <div class="document-meta-grid">
        <div class="meta-item">
          <span>内容指纹</span>
          <strong class="mono-text">{{ shortHash(doc.sha256) }}</strong>
        </div>
        <div class="meta-item">
          <span>文件大小 / 页数</span>
          <strong>{{ formatSize(doc.size_bytes) }} · {{ doc.page_count }} 页</strong>
        </div>
        <div class="meta-item">
          <span>切片 / 索引进度</span>
          <strong>{{ doc.indexed_chunks }} / {{ doc.chunk_count }} 片（已嵌入 {{ doc.embedded_chunks }}）</strong>
        </div>
        <div class="meta-item">
          <span>已发布版本</span>
          <strong class="mono-text">{{ doc.published_revision_id ? shortHash(doc.published_revision_id) : '尚未发布' }}</strong>
        </div>
      </div>

      <div class="panel">
        <div class="section-heading">
          <h2>处理版本记录 <span>{{ doc.revisions.length }} 条</span></h2>
          <span class="muted small">检索向量：{{ vectorModeLabel(doc.vector_mode) }} · 嵌入模型：{{ doc.embedding_model }}</span>
        </div>
        <div class="table-scroll management-table-scroll management-table-section" tabindex="0" role="region" aria-label="文档处理版本表格，可横向滚动">
          <table>
            <thead>
              <tr>
                <th>处理版本</th>
                <th>最近处理阶段</th>
                <th>切片 / 索引</th>
                <th>尝试次数</th>
                <th>更新时间</th>
                <th>异常说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rev in doc.revisions" :key="rev.revision_id">
                <td class="mono-text">{{ shortHash(rev.revision_id) }}<span v-if="rev.revision_id === doc.published_revision_id" class="version-label"> · 已发布</span></td>
                <td><span :class="['badge', rev.status]">{{ knowledgeStatusLabel(rev.status) }}</span></td>
                <td>{{ rev.indexed_chunks }} / {{ rev.chunk_count }}</td>
                <td>{{ rev.attempts }}</td>
                <td class="muted">{{ formatTime(rev.updated_at) }}</td>
                <td class="document-desc-cell">{{ rev.error ? rev.error.message : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      </details>

      <div class="panel">
        <div class="section-heading">
          <h2>来源引用摘要 <span>{{ doc.sources.length }} 条</span></h2>
          <span class="muted small">为避免暴露宿主机目录结构，不展示服务器文件路径</span>
        </div>
        <div class="table-scroll management-table-scroll management-table-section" tabindex="0" role="region" aria-label="文档来源摘要表格，可横向滚动">
          <table>
            <thead>
              <tr>
                <th>来源序号</th>
                <th>扫描状态</th>
                <th>已发布引用</th>
                <th>最近观察时间</th>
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
                <td><span :class="['badge', item.ready ? 'published' : 'queued']">{{ item.ready ? '已就绪' : '待稳定' }}</span></td>
                <td class="mono-text">{{ item.published_sha256 ? shortHash(item.published_sha256) : '未发布' }}</td>
                <td class="muted">{{ formatTime(item.last_seen_at) }}</td>
                <td class="muted">{{ item.missing_since ? formatTime(item.missing_since) : '正常' }}</td>
                <td class="document-desc-cell">{{ item.error ? item.error.message : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <KnowledgeManagement :key="documentId" :document-id="documentId" />
    </template>
  </section>
</template>

<style scoped>
.document-processing-details > summary { cursor: pointer; color: var(--ink-primary); font-weight: var(--weight-medium); }
.document-processing-details[open] > summary { margin-bottom: var(--space-16); }
</style>
