<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { createSession, navigate, prepare } from '../platform'
import { knowledgeClient, knowledgePipelineStages, knowledgeStatusDescription, knowledgeStatusLabel, type AdminDocumentContent } from '../services/knowledge'
import { useKnowledgeDocument } from '../composables/useKnowledge'
import { useAdministrationLinks } from '../composables/useNavigationAccess'
import { documentProposalHref, proposalRoute } from '../services/navigation'
import Icon from '../components/Icon.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { onAccessInvalidated } from '../services/access-context'

const props = defineProps<{ documentId: string; page?: number; citation?: import('../types').Citation }>()
const read = useKnowledgeDocument(() => props.documentId)
const doc = computed(() => read.data.value)
const canManage = computed(() => Boolean(doc.value))
const adminLinks = useAdministrationLinks()
const proposalHref = computed(() => doc.value?.status === 'published' && adminLinks.value.some(link => link.path === proposalRoute)
  ? documentProposalHref(doc.value.id) : undefined)
const selectedVisibility = ref<'public' | 'private'>()
const visibilityBusy = ref(false)
const visibilityNotice = ref('')
const api = new PlatformApi(resolveBaseUrl())
const lifetime = new AbortController()
const unsubscribe = onAccessInvalidated(() => {
  lifetime.abort()
  adminAbort?.abort()
  adminContent.value = null
  selectedVisibility.value = undefined
})
onBeforeUnmount(() => { lifetime.abort(); unsubscribe() })
async function changeVisibility() {
  const current = doc.value, target = selectedVisibility.value
  if (!current?.version || !current.visibility || !target || target === current.visibility || visibilityBusy.value) return
  visibilityBusy.value = true
  visibilityNotice.value = ''
  try {
    const saved = await api.setDocumentVisibility(current.id, target, current.version, lifetime.signal)
    if (saved.document_id !== current.id || saved.visibility !== target || saved.version !== current.version + 1)
      throw new Error('回执不匹配')
    selectedVisibility.value = undefined
    visibilityNotice.value = '可见范围已更新。'
    window.dispatchEvent(new Event('zhanggui:knowledge-changed'))
  } catch {
    visibilityNotice.value = '变更结果待核对，请对照重新读取的当前值和原选择。'
  } finally {
    if (!lifetime.signal.aborted) await read.refresh()
    visibilityBusy.value = false
  }
}
const libraryRoute = computed(() => canManage.value ? '/admin/knowledge' : '/catalog')

const adminViewMode = ref<'text' | 'original'>('text')
const adminPage = ref(props.page && props.page > 0 ? props.page : 1)
const adminContent = ref<AdminDocumentContent | null>(null)
const adminLoading = ref(false)
const adminError = ref('')
const pageTextCopied = ref(false)
let adminAbort: AbortController | undefined

async function loadAdminContent(targetPage = adminPage.value) {
  if (!canManage.value || !props.documentId || props.documentId.length !== 64) return
  adminAbort?.abort()
  const request = adminAbort = new AbortController()
  adminContent.value = null
  adminLoading.value = true
  adminError.value = ''
  try {
    const data = await knowledgeClient.getAdminContent(props.documentId, targetPage, request.signal)
    if (request.signal.aborted || !doc.value) return
    if (data.document_id !== doc.value.id || data.revision_id !== (doc.value.published_revision_id ?? doc.value.revision_id))
      throw new Error('资料修订已变化，请重新读取。')
    adminContent.value = data
    adminPage.value = data.current_page
  } catch (err) {
    if (request.signal.aborted) return
    adminError.value = err instanceof Error ? err.message : '原件内容读取失败。'
  } finally {
    if (adminAbort === request) adminLoading.value = false
  }
}

function goAdminPage(next: number) {
  const max = Math.max(1, adminContent.value?.page_count ?? doc.value?.page_count ?? 1)
  const clamped = Math.max(1, Math.min(max, Math.floor(next)))
  adminPage.value = clamped
  void loadAdminContent(clamped)
}

function copyPageText() {
  if (!adminContent.value?.page_text) return
  void navigator.clipboard?.writeText(adminContent.value.page_text).then(() => {
    pageTextCopied.value = true
    window.setTimeout(() => { pageTextCopied.value = false }, 1800)
  })
}

watch(
  () => [props.documentId, props.page, doc.value?.published_revision_id ?? doc.value?.revision_id] as const,
  ([, pageVal, manage]) => {
    adminPage.value = pageVal && pageVal > 0 ? pageVal : 1
    if (manage) void loadAdminContent(adminPage.value)
    else { adminAbort?.abort(); adminContent.value = null; adminError.value = '' }
  },
  { immediate: true },
)

const copiedTarget = ref<'citation' | 'page' | 'sha' | ''>('')
const shellRef = ref<HTMLElement | null>(null)
const hitRef = ref<HTMLElement | null>(null)
const readProgress = ref(0)
const activeSection = ref('doc-overview')
const hitPulsing = ref(false)
let copyTimer: number | undefined
let hitPulseTimer: number | undefined
let scrollRaf: number | undefined
let scrollTarget: HTMLElement | Window | null = null

const outlineSections = computed(() => {
  if (!doc.value) return []
  const items: { id: string; label: string; badge?: string }[] = []
  if (props.page) items.push({ id: 'doc-hit', label: '来源摘录定位', badge: `P${props.page}` })
  items.push({ id: 'doc-overview', label: '文档概览' })
  if (canManage.value) items.push({ id: 'doc-original', label: '原件内容预览', badge: `${adminPage.value}/${adminContent.value?.page_count ?? doc.value.page_count}` })
  items.push({ id: 'doc-revisions', label: '处理版本记录', badge: String(doc.value.revisions.length) })
  items.push({ id: 'doc-sources', label: '来源引用摘要', badge: String(doc.value.sources.length) })
  if (canManage.value) items.push({ id: 'doc-upload', label: '上传与版本治理' })
  return items
})

function resolveScrollTarget(el: HTMLElement | null): HTMLElement | Window {
  let current = el?.parentElement ?? null
  while (current) {
    const style = window.getComputedStyle(current)
    if (/(auto|scroll)/.test(style.overflowY)) return current
    current = current.parentElement
  }
  return window
}

function updateReadingState() {
  if (!doc.value || !shellRef.value) {
    readProgress.value = 0
    return
  }
  const target = scrollTarget ?? resolveScrollTarget(shellRef.value)
  let scrollTop = 0
  let maxScroll = 0
  let containerTop = 0
  if (target === window) {
    scrollTop = window.scrollY || document.documentElement.scrollTop
    maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight)
    containerTop = 0
  } else {
    const container = target as HTMLElement
    scrollTop = container.scrollTop
    maxScroll = Math.max(0, container.scrollHeight - container.clientHeight)
    containerTop = container.getBoundingClientRect().top
  }
  readProgress.value = maxScroll > 4 ? Math.min(1, Math.max(0, scrollTop / maxScroll)) : 0

  const sections = outlineSections.value
  if (!sections.length) return
  let currentId = sections[0]!.id
  for (const item of sections) {
    const sectionEl = shellRef.value.querySelector<HTMLElement>(`#${item.id}`)
    if (!sectionEl) continue
    if (sectionEl.getBoundingClientRect().top - containerTop <= 128) {
      currentId = item.id
    }
  }
  activeSection.value = currentId
}

function scheduleReadingUpdate() {
  if (scrollRaf !== undefined) return
  scrollRaf = window.requestAnimationFrame(() => {
    scrollRaf = undefined
    updateReadingState()
  })
}

function scrollToSection(id: string) {
  const sectionEl = shellRef.value?.querySelector<HTMLElement>(`#${id}`)
  if (!sectionEl) return
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  sectionEl.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  activeSection.value = id
}

async function triggerHitPulse() {
  if (!props.page || !doc.value) return
  hitPulsing.value = false
  await nextTick()
  if (hitRef.value) {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    hitRef.value.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'nearest' })
  }
  hitPulsing.value = true
  if (hitPulseTimer !== undefined) window.clearTimeout(hitPulseTimer)
  hitPulseTimer = window.setTimeout(() => { hitPulsing.value = false }, 1550)
}

onMounted(() => {
  scrollTarget = resolveScrollTarget(shellRef.value)
  scrollTarget.addEventListener('scroll', scheduleReadingUpdate, { passive: true })
  window.addEventListener('resize', scheduleReadingUpdate, { passive: true })
  void nextTick(() => updateReadingState())
})

watch(
  () => [props.documentId, props.page, props.citation?.text, doc.value?.id] as const,
  () => {
    void nextTick(() => {
      updateReadingState()
      if (props.page && doc.value) void triggerHitPulse()
    })
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  adminAbort?.abort()
  if (copyTimer !== undefined) window.clearTimeout(copyTimer)
  if (hitPulseTimer !== undefined) window.clearTimeout(hitPulseTimer)
  if (scrollRaf !== undefined) window.cancelAnimationFrame(scrollRaf)
  scrollTarget?.removeEventListener('scroll', scheduleReadingUpdate)
  window.removeEventListener('resize', scheduleReadingUpdate)
})

function copyText(value: string, target: 'citation' | 'page' | 'sha') {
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
    if (document.execCommand('copy')) onDone()
  } finally {
    document.body.removeChild(ta)
  }
}

function copyCitationLink(targetPage = props.page, target: 'citation' | 'page' = 'citation') {
  const suffix = '?view=admin' + (targetPage ? `&page=${targetPage}` : '')
  copyText(`#/knowledge/documents/${props.documentId}${suffix}`, target)
}

function copySha() {
  if (!doc.value?.sha256) return
  copyText(doc.value.sha256, 'sha')
}

function askWithDocument() {
  if (!doc.value) return
  const title = doc.value.title || doc.value.name
  const pageHint = props.page ? `第 ${props.page} 页` : ''
  createSession()
  prepare('knowledge', `请基于《${title}》${pageHint}回答我的问题：`)
  navigate('/workspace')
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

const currentStageIndex = computed(() => {
  if (!doc.value) return -1
  return knowledgePipelineStages.findIndex(stage => stage.key === doc.value?.status)
})

function stageState(index: number): 'done' | 'current' | 'error' | 'pending' {
  if (!doc.value) return 'pending'
  if (doc.value.status === 'published') return 'done'
  if (doc.value.status === 'failed' || doc.value.status === 'needs_ocr') {
    if (index === 0) return 'done'
    if (index === 1) return 'error'
    return 'pending'
  }
  if (currentStageIndex.value < 0) return 'pending'
  if (index < currentStageIndex.value) return 'done'
  if (index === currentStageIndex.value) return 'current'
  return 'pending'
}

const progressPercent = computed(() => {
  if (!doc.value || !doc.value.chunk_count) return 0
  return Math.min(100, Math.round((doc.value.indexed_chunks / doc.value.chunk_count) * 100))
})
</script>

<template>
  <section ref="shellRef" class="page-view doc-shell">
    <div v-if="doc" class="doc-read-progress" aria-hidden="true">
      <span class="doc-read-progress-fill" :style="{ transform: `scaleX(${readProgress})` }"></span>
    </div>
    <div class="breadcrumb-row">
      <div class="breadcrumb-left">
        <button class="doc-btn" type="button" @click="navigate(libraryRoute)">
          <Icon name="arrow-left" :size="15" />
          <span>{{ libraryRoute === '/catalog' ? '返回商品目录' : '返回资料列表' }}</span>
        </button>
        <span class="breadcrumb-sep" aria-hidden="true">/</span>
        <span class="doc-id-tag" :title="documentId">{{ documentId }}</span>
      </div>
      <div class="breadcrumb-right">
        <span v-if="doc" class="muted-note">最近更新：{{ formatTime(doc.updated_at) }}</span>
        <button v-if="doc" type="button" :class="['doc-btn', 'doc-btn-sm', { 'is-copied': copiedTarget === 'citation' }]" @click="copyCitationLink()">
          <Icon :name="copiedTarget === 'citation' ? 'check' : 'file-text'" :size="12" />
          <span>{{ copiedTarget === 'citation' ? '已复制链接' : '复制文档定位' }}</span>
        </button>
      </div>
    </div>

    <section v-if="read.connection.value === 'unarchived'" class="doc-panel state-panel" role="status">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>未归档文档引用</h2>
      <p>{{ read.error.value?.message || '该引用尚未关联已归档文档，暂不提供详情或正文预览。' }}</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate(libraryRoute)">返回资料入口</button>
      </div>
    </section>

    <section v-else-if="read.connection.value === 'loading'" class="doc-skeleton" role="status" aria-label="正在读取文档详情">
      <div class="doc-panel sk-hero">
        <div class="sk-line sk-w24"></div>
        <div class="sk-line sk-w56 sk-lg"></div>
        <div class="sk-line sk-w40"></div>
      </div>
      <div class="doc-detail-grid">
        <div class="doc-panel sk-card">
          <div class="sk-line sk-w48"></div>
          <div class="sk-line sk-w100"></div>
          <div class="sk-line sk-w80"></div>
          <div class="sk-line sk-w64"></div>
        </div>
        <div class="doc-panel sk-card">
          <div class="sk-line sk-w36"></div>
          <div class="sk-line sk-w100"></div>
          <div class="sk-line sk-w100"></div>
          <div class="sk-line sk-w80"></div>
        </div>
      </div>
    </section>

    <section v-else-if="read.connection.value === 'not_found'" class="doc-panel state-panel" role="status">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>未找到这份知识文档</h2>
      <p>该文档编号未在当前平台数据库中登记，请返回文档队列重新选择。</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate(libraryRoute)">返回资料入口</button>
      </div>
    </section>

    <section v-else-if="read.connection.value === 'disconnected'" class="doc-panel state-panel" role="alert">
      <div class="state-icon" aria-hidden="true"><Icon name="file-text" :size="22" /></div>
      <h2>知识库服务未连接</h2>
      <p>{{ read.error.value?.message || '暂无法读取文档详情，请确认后端 API 可达。' }}</p>
      <div class="state-actions">
        <button class="doc-btn" type="button" @click="navigate(libraryRoute)">返回资料入口</button>
        <button class="doc-btn doc-btn-primary" type="button" :disabled="read.loading.value" @click="read.refresh()">刷新状态</button>
      </div>
    </section>

    <template v-else-if="doc">
      <div v-if="page" id="doc-hit" ref="hitRef" :class="['doc-page-hit', { 'is-hit-pulse': hitPulsing }]" role="status">
        <div class="doc-page-hit-main">
          <span class="hit-badge">第 {{ page }} 页</span>
          <strong>命中来源定位：物理第 {{ page }} 页</strong>
          <blockquote v-if="citation?.documentId === doc?.id && citation?.pageStart === page && citation?.text">
            <mark>{{ citation.text }}</mark>
            <small v-if="citation.revisionId !== doc?.published_revision_id">引用版本与当前发布版本需核对</small>
          </blockquote>
          <span class="doc-page-hit-desc">请按来源页码、资料修订和内容指纹核对原文。</span>
        </div>
      </div>

      <section v-if="canManage" class="doc-panel">
        <h2>文档可见范围</h2>
        <p>当前{{ doc.visibility === 'public' ? '公开' : doc.visibility === 'private' ? '私有' : '未知' }}。公开后可从可用资料检索已发布版本，商品关联和原件权限各自保留。</p>
        <div v-if="doc.visibility && doc.version" class="inline-actions">
          <select v-model="selectedVisibility" aria-label="目标可见范围" :disabled="visibilityBusy">
            <option :value="undefined" disabled>选择目标范围</option><option value="private">私有</option><option value="public">公开</option>
          </select>
          <button class="doc-btn doc-btn-primary" :disabled="visibilityBusy || !selectedVisibility || selectedVisibility === doc.visibility" @click="changeVisibility">确认更改</button>
        </div>
        <p role="status">{{ visibilityNotice }}</p>
      </section>
      <section id="doc-overview" :class="['doc-panel', 'doc-header-panel', `accent-${statusBadgeTone(doc.status)}`]">
        <div class="doc-header-top">
          <div class="doc-header-info">
            <h1 class="doc-title">{{ doc.title || doc.name }}</h1>
            <p v-if="doc.name && doc.title && doc.name !== doc.title" class="doc-filename">{{ doc.name }}</p>
            <p class="doc-desc">{{ knowledgeStatusDescription(doc) }}</p>
          </div>
          <div class="doc-header-actions">
            <span :class="['doc-badge', statusBadgeTone(doc.status)]">
              <span class="badge-dot" aria-hidden="true"></span>
              <span>{{ knowledgeStatusLabel(doc.status) }}</span>
            </span>
            <button
              v-if="canManage"
              class="doc-btn"
              type="button"
              @click="scrollToSection('doc-original')"
            >
              <Icon name="book-open" :size="14" />
              <span>查看原件内容</span>
            </button>
            <button
              v-if="canManage"
              class="doc-btn"
              type="button"
              @click="scrollToSection('doc-upload')"
            >
              <span>上传 / 补充文档</span>
            </button>
            <button
              v-if="doc.status === 'published'"
              class="doc-btn doc-btn-primary"
              type="button"
              @click="askWithDocument"
            >
              <Icon name="search" :size="14" />
              <span>带入工作台提问</span>
            </button>
            <a
              v-if="proposalHref"
              class="doc-btn"
              :href="proposalHref"
            >
              AI 绑定提案
            </a>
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
        </div>

        <div class="doc-kpi-row">
          <div class="doc-kpi">
            <span>文件大小</span>
            <strong>{{ formatSize(doc.size_bytes) }}</strong>
          </div>
          <div class="doc-kpi">
            <span>物理页数</span>
            <strong>{{ doc.page_count }} 页</strong>
          </div>
          <div class="doc-kpi">
            <span>索引完成度</span>
            <strong>{{ progressPercent }}% <small>({{ doc.indexed_chunks }}/{{ doc.chunk_count }})</small></strong>
          </div>
          <div class="doc-kpi">
            <span>关联来源 / 版本</span>
            <strong>{{ doc.sources.length }} 来源 · {{ doc.revisions.length }} 版本</strong>
          </div>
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
          <nav v-if="outlineSections.length" class="doc-outline" aria-label="文档章节大纲">
            <div class="doc-outline-head">
              <span>章节大纲</span>
              <span class="doc-outline-pct">{{ Math.round(readProgress * 100) }}%</span>
            </div>
            <button
              v-for="item in outlineSections"
              :key="item.id"
              type="button"
              :class="['doc-outline-link', { 'is-active': activeSection === item.id }]"
              :aria-current="activeSection === item.id ? 'location' : undefined"
              @click="scrollToSection(item.id)"
            >
              <span class="doc-outline-label">{{ item.label }}</span>
              <span v-if="item.badge" class="doc-outline-badge">{{ item.badge }}</span>
            </button>
          </nav>

          <h2 class="sidebar-title">文档概览与索引状态</h2>

          <div class="pipeline-box" aria-label="入库管线阶段">
            <div class="pipeline-label">入库处理阶段</div>
            <div class="pipeline-pills">
              <span
                v-for="(stage, idx) in knowledgePipelineStages"
                :key="stage.key"
                :class="['pipe-step', `is-${stageState(idx)}`]"
              >
                <Icon v-if="stageState(idx) === 'done'" name="check" :size="11" />
                <span>{{ stage.label }}</span>
              </span>
            </div>
          </div>

          <div class="doc-progress-block">
            <div class="doc-progress-head">
              <span>切片索引进度</span>
              <strong>{{ doc.indexed_chunks }} / {{ doc.chunk_count }}</strong>
            </div>
            <div class="doc-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="progressPercent">
              <div
                class="doc-progress-fill"
                :class="{ 'is-danger': doc.status === 'failed', 'is-done': doc.status === 'published' }"
                :style="{ transform: `scaleX(${progressPercent / 100})` }"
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
                <button v-if="doc.sha256" type="button" :class="['doc-btn', 'doc-btn-ghost', 'doc-btn-sm', { 'is-copied': copiedTarget === 'sha' }]" @click="copySha">
                  <Icon :name="copiedTarget === 'sha' ? 'check' : 'file-text'" :size="12" />
                  <span>{{ copiedTarget === 'sha' ? '已复制' : '复制' }}</span>
                </button>
              </dd>
            </div>
            <div class="meta-item">
              <dt>已发布版本</dt>
              <dd>
                <span class="mono-text">{{ doc.published_revision_id ? shortHash(doc.published_revision_id) : '尚未发布' }}</span>
                <span v-if="doc.published_revision_id && doc.published_status === 'published'" class="doc-badge published">生效中</span>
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
          <!-- Superadmin Original Content & Paged Reader -->
          <section v-if="canManage" id="doc-original" class="doc-panel doc-table-card">
            <div class="doc-section-heading doc-original-head">
              <h2>
                <span>原件内容与分页阅读（超管）</span>
                <span v-if="adminContent" class="count-pill">{{ adminContent.original_available ? '原件可用' : '仅解析产物' }}</span>
              </h2>
              <div class="doc-original-controls">
                <div class="doc-view-switch" role="group" aria-label="原件查看模式">
                  <button type="button" :aria-pressed="adminViewMode === 'text'" :class="{ active: adminViewMode === 'text' }" @click="adminViewMode = 'text'">分页原文与切片</button>
                  <button type="button" :aria-pressed="adminViewMode === 'original'" :class="{ active: adminViewMode === 'original' }" @click="adminViewMode = 'original'">原件文件预览</button>
                </div>
                <div class="doc-pager-mini">
                  <button type="button" class="doc-btn doc-btn-sm" :disabled="adminLoading || adminPage <= 1" @click="goAdminPage(adminPage - 1)">上一页</button>
                  <span class="mono-text">第 {{ adminPage }} / {{ adminContent?.page_count ?? doc.page_count }} 页</span>
                  <button type="button" class="doc-btn doc-btn-sm" :disabled="adminLoading || adminPage >= (adminContent?.page_count ?? doc.page_count)" @click="goAdminPage(adminPage + 1)">下一页</button>
                </div>
                <a
                  v-if="adminContent?.original_available"
                  class="doc-btn doc-btn-sm"
                  :href="knowledgeClient.adminOriginalUrl(doc.id)"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  新窗口打开原件 ↗
                </a>
              </div>
            </div>

            <div v-if="adminLoading" class="doc-admin-state" role="status">正在读取第 {{ adminPage }} 页原件内容…</div>
            <div v-else-if="adminError" class="doc-admin-state is-error" role="alert">
                {{ adminError }}
                <button type="button" class="doc-btn" @click="loadAdminContent()">重读第 {{ adminPage }} 页</button>
              </div>
            <template v-else-if="adminContent">
                <div class="doc-sub-head">
                  <span>当前修订 {{ adminContent.revision_id }} · 第 {{ adminContent.current_page }} 页</span>
                  <button class="doc-btn doc-btn-sm" type="button" @click="copyCitationLink(adminContent.current_page, 'page')">
                    {{ copiedTarget === 'page' ? '已复制本页定位' : '复制本页定位' }}
                  </button>
                </div>
              <div v-if="adminViewMode === 'original'" class="doc-original-viewer">
                <iframe
                  v-if="adminContent.original_available && adminContent.original_mime === 'application/pdf'"
                  :src="`${knowledgeClient.adminOriginalUrl(doc.id)}#page=${adminPage}`"
                  class="doc-original-frame"
                  :title="`${doc.title || doc.name} 第 ${adminPage} 页原件预览`"
                ></iframe>
                <pre v-else-if="adminContent.page_text" class="doc-page-text-box">{{ adminContent.page_text }}</pre>
                <div v-else class="doc-admin-state">原件文件未在本机持久化，可切换至「分页原文与切片」查看解析结果。</div>
              </div>

              <div v-else class="doc-text-and-chunks">
                <div class="doc-sub-block">
                  <div class="doc-sub-head">
                    <strong>第 {{ adminContent.current_page }} 页解析原文</strong>
                    <button v-if="adminContent.page_text" type="button" class="doc-btn doc-btn-sm" @click="copyPageText">
                      {{ pageTextCopied ? '已复制' : '复制本页原文' }}
                    </button>
                  </div>
                  <pre v-if="adminContent.page_text" class="doc-page-text-box">{{ adminContent.page_text }}</pre>
                  <p v-else class="muted-note">该页暂无已落盘的 parsed.json 文本产物。</p>
                </div>

                <div class="doc-sub-block">
                  <div class="doc-sub-head">
                    <strong>命中第 {{ adminContent.current_page }} 页的知识切片（{{ adminContent.page_chunks.length }} / 共 {{ adminContent.total_chunks }}）</strong>
                  </div>
                  <div v-if="adminContent.page_chunks.length" class="doc-chunk-list">
                    <article v-for="(chunk, idx) in adminContent.page_chunks" :key="chunk.chunk_id || idx" class="doc-chunk-card">
                      <div class="doc-chunk-meta">
                        <strong>{{ chunk.section || `切片 #${idx + 1}` }}</strong>
                        <span class="mono-text">P{{ chunk.page_start }}–{{ chunk.page_end }}</span>
                      </div>
                      <p>{{ chunk.content }}</p>
                    </article>
                  </div>
                  <p v-else class="muted-note">当前页没有对应的切片记录。</p>
                </div>
              </div>
            </template>
          </section>

          <section id="doc-revisions" class="doc-panel doc-table-card">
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
                  <tr
                    v-for="rev in doc.revisions"
                    :key="rev.revision_id"
                    :class="{ 'is-live-rev': rev.revision_id === doc.published_revision_id }"
                  >
                    <td>
                      <span class="rev-cell">
                        <span class="mono-text" :title="rev.revision_id">{{ shortHash(rev.revision_id) }}</span>
                        <span v-if="rev.revision_id === doc.published_revision_id" class="doc-badge published">已发布</span>
                      </span>
                    </td>
                    <td><span :class="['doc-badge', statusBadgeTone(rev.status)]">{{ knowledgeStatusLabel(rev.status) }}</span></td>
                    <td class="mono-text">{{ rev.indexed_chunks }} / {{ rev.chunk_count }}</td>
                    <td class="mono-text">{{ rev.attempts }}</td>
                    <td class="muted-note">{{ formatTime(rev.updated_at) }}</td>
                    <td class="document-desc-cell">{{ rev.error ? rev.error.message : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section id="doc-sources" class="doc-panel doc-table-card">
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
                    <td><strong>来源 #{{ index + 1 }}</strong></td>
                    <td><span :class="['doc-badge', item.ready ? 'published' : 'indexing']">{{ item.ready ? '已就绪' : '待稳定' }}</span></td>
                    <td class="mono-text" :title="item.published_sha256 || ''">{{ item.published_sha256 ? shortHash(item.published_sha256) : '未发布' }}</td>
                    <td class="muted-note">{{ formatTime(item.last_seen_at) }}</td>
                    <td class="muted-note">{{ item.missing_since ? formatTime(item.missing_since) : '正常' }}</td>
                    <td class="document-desc-cell">{{ item.error ? item.error.message : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <section v-if="canManage" id="doc-upload" class="doc-panel doc-table-card doc-upload-card">
            <div class="doc-section-heading">
              <h2>
                <span>文档上传、补充与版本治理（超管）</span>
              </h2>
              <a v-if="adminLinks.some(link => link.path === '/admin/knowledge/uploads')" class="doc-btn doc-btn-sm" href="#/admin/knowledge/uploads">打开完整上传队列 →</a>
            </div>
            <p class="muted-note">支持在此直接上传补充说明、勘误文档、替代新版本或绑定关联商品；提交后将进入预检与入库队列。</p>
            <KnowledgeManagement :key="documentId" :document-id="documentId" />
          </section>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.doc-original-head { flex-wrap: wrap; gap: 10px; }
.doc-original-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.doc-view-switch { display: inline-flex; padding: 2px; border-radius: 8px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.doc-view-switch button { padding: 4px 10px; border: 0; border-radius: 6px; background: transparent; font-size: 12px; color: var(--color-secondary); cursor: pointer; }
.doc-view-switch button.active { background: var(--color-surface); color: var(--color-primary); font-weight: 600; box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 8%, transparent); }
.doc-pager-mini { display: inline-flex; align-items: center; gap: 8px; font-size: 12px; }
.doc-admin-state { padding: 18px; border-radius: 8px; background: var(--color-surface-subtle); border: 1px dashed var(--color-border-strong); font-size: 13px; color: var(--color-muted); text-align: center; }
.doc-admin-state.is-error { border-color: var(--color-danger-border); background: var(--color-danger-bg); color: var(--color-danger); }
.doc-original-frame { width: 100%; height: min(74dvh, 720px); border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-canvas); }
.doc-text-and-chunks { display: grid; gap: 16px; }
.doc-sub-block { display: grid; gap: 8px; }
.doc-sub-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--color-text); }
.doc-page-text-box { margin: 0; padding: 14px 16px; max-height: 420px; overflow: auto; white-space: pre-wrap; word-break: break-word; border-radius: 10px; border: 1px solid var(--color-border); background: var(--color-canvas); font: 13px/1.7 var(--font-mono); color: var(--color-text); }
.doc-chunk-list { display: grid; gap: 8px; }
.doc-chunk-card { padding: 12px 14px; border-radius: 10px; border: 1px solid var(--color-border); background: var(--color-canvas); display: grid; gap: 6px; }
.doc-chunk-meta { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 12.5px; color: var(--color-text); }
.doc-chunk-card p { margin: 0; font-size: 12.5px; line-height: 1.6; color: var(--color-secondary); white-space: pre-wrap; }
.doc-upload-card { display: grid; gap: 12px; }
</style>

<style scoped>
.doc-shell {
  container: document-reader / inline-size;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  overflow-wrap: anywhere;
  max-width: 1280px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.doc-read-progress {
  position: sticky;
  top: 0;
  z-index: 8;
  height: 3px;
  margin: -16px 0 -8px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-border) 70%, transparent);
  overflow: hidden;
  pointer-events: none;
}
.doc-read-progress-fill {
  display: block;
  width: 100%;
  height: 100%;
  background: var(--color-primary);
  transform-origin: left;
  transition: transform 120ms linear;
}

#doc-hit,
#doc-overview,
#doc-revisions,
#doc-sources,
#doc-original,
#doc-upload {
  scroll-margin-top: 20px;
}

.doc-panel {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel, 12px);
  box-shadow: var(--shadow-card);
}

.doc-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.doc-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
}
.doc-btn-primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.doc-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}
.doc-btn-ghost {
  border-color: transparent;
  background: transparent;
  color: var(--color-secondary);
  padding: 0 8px;
}
.doc-btn-ghost:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.doc-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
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
  padding: 3px 10px;
  border-radius: var(--radius-pill, 999px);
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
  background: var(--color-success-bg);
  color: var(--color-success);
  border-color: var(--color-success-border);
}
.doc-badge.indexing {
  background: var(--color-info-bg);
  color: var(--color-primary);
  border-color: var(--color-info-border);
}
.doc-badge.warning {
  background: var(--color-warning-bg);
  color: var(--color-warning);
  border-color: var(--color-warning-border);
}
.doc-badge.failed {
  background: var(--color-danger-bg);
  color: var(--color-danger);
  border-color: var(--color-danger-border);
}
.doc-badge.neutral {
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border-color: var(--color-border);
}

/* 面包屑 */
.breadcrumb-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.breadcrumb-left,
.breadcrumb-right {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}
.breadcrumb-sep {
  color: var(--color-border-strong);
  font-size: 12px;
}
.doc-id-tag {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-muted);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  padding: 3px 9px;
  border-radius: 6px;
}
.muted-note {
  font-size: 12px;
  color: var(--color-muted);
  font-variant-numeric: tabular-nums;
}

/* 骨架态 */
.doc-skeleton {
  display: grid;
  gap: 16px;
}
.sk-hero,
.sk-card {
  padding: 20px;
  display: grid;
  gap: 10px;
}
.sk-line {
  height: 13px;
  border-radius: 6px;
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}
.sk-lg { height: 22px; }
.sk-w24 { width: 24%; }
.sk-w36 { width: 36%; }
.sk-w40 { width: 40%; }
.sk-w48 { width: 48%; }
.sk-w56 { width: 56%; }
.sk-w64 { width: 64%; }
.sk-w80 { width: 80%; }
.sk-w100 { width: 100%; }

/* 命中页码定位条 */
.doc-page-hit mark { background: color-mix(in srgb, var(--color-primary) 16%, transparent); color: var(--color-text); padding: 1px 4px; border-radius: 4px; overflow-wrap: anywhere; transition: background-color 400ms var(--ease-panel); }
.doc-page-hit blockquote { margin: 4px 0 0; width: 100%; max-height: 12rem; overflow: auto; padding: 10px 14px; border-left: 3px solid var(--color-primary); border-radius: 0 var(--radius-small) var(--radius-small) 0; background: var(--color-surface); color: var(--color-text); line-height: 1.65; transition: box-shadow 400ms var(--ease-panel), background-color 400ms var(--ease-panel); }
.doc-page-hit blockquote small { display: block; margin-top: 6px; color: var(--color-warning); font-size: 11.5px; }
@keyframes doc-hit-pulse {
  0% {
    box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-primary) 36%, transparent);
    background: color-mix(in srgb, var(--color-primary) 22%, var(--color-surface));
  }
  35% {
    box-shadow: 0 0 0 6px color-mix(in srgb, var(--color-primary) 14%, transparent);
    background: color-mix(in srgb, var(--color-primary) 14%, var(--color-surface));
  }
  100% {
    box-shadow: 0 0 0 0 transparent;
    background: var(--color-selected);
  }
}
@keyframes doc-mark-pulse {
  0%, 30% {
    background: color-mix(in srgb, var(--color-primary) 34%, transparent);
  }
  100% {
    background: color-mix(in srgb, var(--color-primary) 16%, transparent);
  }
}
.doc-page-hit.is-hit-pulse {
  animation: doc-hit-pulse 1.5s var(--ease-panel) forwards;
}
.doc-page-hit.is-hit-pulse mark {
  animation: doc-mark-pulse 1.5s var(--ease-panel) forwards;
}
.doc-page-hit {
  padding: 12px 16px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  border-left: 4px solid var(--color-primary);
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
  font-size: 13px;
  color: var(--color-text);
}
.doc-page-hit-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
}
.hit-badge {
  padding: 2px 8px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 11.5px;
  font-weight: 700;
}
.doc-page-hit strong {
  color: var(--color-text);
  font-weight: 600;
}
.doc-page-hit-desc {
  color: var(--color-secondary);
  font-size: 12.5px;
}

/* 头部 Hero 卡 */
.doc-header-panel {
  padding: 20px 22px 18px;
  display: grid;
  gap: 16px;
  position: relative;
  overflow: hidden;
}
.doc-header-panel::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: var(--color-primary);
}
.doc-header-panel.accent-published::before { background: var(--color-success); }
.doc-header-panel.accent-warning::before { background: var(--color-warning); }
.doc-header-panel.accent-failed::before { background: var(--color-danger); }

.doc-header-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  flex-wrap: wrap;
}
.doc-header-info {
  min-width: 0;
  flex: 1 1 400px;
  display: grid;
  gap: 5px;
}
.doc-title {
  margin: 0;
  font-size: var(--font-heading);
  font-weight: 650;
  color: var(--color-text);
  line-height: var(--line-heading);
  word-break: break-word;
}
.doc-filename {
  margin: 0;
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-secondary);
}
.doc-desc {
  margin: 2px 0 0;
  font-size: 13.5px;
  color: var(--color-secondary);
}
.doc-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  max-width: 100%;
}

.doc-kpi-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}
.doc-kpi {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 3px;
}
.doc-kpi span {
  font-size: 11.5px;
  color: var(--color-muted);
}
.doc-kpi strong {
  font-size: 14px;
  font-weight: 700;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
.doc-kpi small {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--color-muted);
}

/* 告警条 */
.alert-banner {
  padding: 13px 16px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  display: flex;
  align-items: flex-start;
  gap: 12px;
  font-size: 13px;
}
.alert-banner.danger {
  background: var(--color-danger-bg);
  border-color: var(--color-danger-border);
  border-left: 4px solid var(--color-danger);
  color: var(--color-danger);
}
.alert-banner.warning {
  background: var(--color-warning-bg);
  border-color: var(--color-warning-border);
  border-left: 4px solid var(--color-warning);
  color: var(--color-warning);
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
  font-family: var(--font-mono);
  font-size: 11.5px;
  padding: 1px 6px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--color-surface) 78%, transparent);
  border: 1px solid currentColor;
  opacity: 0.9;
}
.alert-text {
  font-size: 12.5px;
  opacity: 0.92;
}

/* 主体双栏 */
.doc-detail-grid {
  display: grid;
  grid-template-columns: 328px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.doc-meta-sidebar {
  padding: 18px;
  display: grid;
  gap: 16px;
  position: sticky;
  top: 16px;
  background: var(--color-sidebar);
  box-shadow: var(--rim-light);
}
.doc-outline {
  display: grid;
  gap: 4px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-border);
}
.doc-outline-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--color-muted);
  margin-bottom: 4px;
}
.doc-outline-pct {
  font-variant-numeric: tabular-nums;
  color: var(--color-primary);
}
.doc-outline-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 32px;
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-control, 8px);
  background: transparent;
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile);
}
.doc-outline-link:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.doc-outline-link.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.doc-outline-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-outline-badge {
  flex-shrink: 0;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  padding: 1px 6px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-canvas);
  color: var(--color-muted);
}
.doc-outline-link.is-active .doc-outline-badge {
  background: color-mix(in srgb, var(--color-primary) 14%, transparent);
  color: var(--color-primary);
}
.sidebar-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 700;
  color: var(--color-text);
}

/* 管线阶段胶囊 */
.pipeline-box {
  display: grid;
  gap: 8px;
}
.pipeline-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-muted);
}
.pipeline-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.pipe-step {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: var(--radius-pill, 999px);
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  color: var(--color-secondary);
}
.pipe-step.is-done {
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  color: var(--color-success);
}
.pipe-step.is-current {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.pipe-step.is-error {
  background: var(--color-danger-bg);
  border-color: var(--color-danger-border);
  color: var(--color-danger);
}

/* 索引进度条 */
.doc-progress-block {
  display: grid;
  gap: 8px;
  padding: 13px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
.doc-progress-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 12.5px;
  color: var(--color-secondary);
}
.doc-progress-head strong {
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  font-size: 13px;
}
.doc-progress-track {
  height: 7px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
}
.doc-progress-fill {
  height: 100%;
  background: var(--color-primary);
  border-radius: 999px;
  transform-origin: left;
  transition: transform var(--duration-panel) var(--ease-panel);
}
.doc-progress-fill.is-done {
  background: var(--color-success);
}
.doc-progress-fill.is-danger {
  background: var(--color-danger);
}
.doc-progress-sub {
  font-size: 12px;
  color: var(--color-muted);
  display: flex;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.doc-meta-list {
  display: grid;
  gap: 11px;
  margin: 0;
}
.meta-item {
  padding-bottom: 10px;
  border-bottom: 1px solid var(--color-border);
}
.meta-item:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}
.doc-meta-list dt {
  font-size: 12px;
  color: var(--color-muted);
}
.doc-meta-list dd {
  margin: 3px 0 0;
  font-size: 13px;
  color: var(--color-text);
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.mono-text {
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  padding: 1px 6px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-small);
  background: var(--color-code-bg);
  color: var(--color-text);
}

/* 右侧记录表 */
.doc-detail-main, .doc-table-card, .doc-text-and-chunks, .doc-sub-block {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.doc-detail-main {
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
  font-weight: 700;
  color: var(--color-text);
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.count-pill {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  padding: 1px 8px;
  border-radius: var(--radius-pill, 999px);
  font-variant-numeric: tabular-nums;
}

.doc-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: 9px;
}
.doc-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 620px;
  font-size: 13px;
}
.doc-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  text-align: left;
  padding: 10px 12px;
  background: var(--color-table-header);
  box-shadow: inset 0 -1px 0 var(--color-border), var(--rim-light);
  color: var(--color-secondary);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border);
  white-space: nowrap;
}
.doc-table tbody td {
  padding: 11px 12px;
  border-bottom: 1px solid var(--color-border);
  color: var(--color-text);
  vertical-align: middle;
}
.doc-table tbody tr:last-child td {
  border-bottom: 0;
}
.doc-table tbody tr:hover td {
  background: var(--color-surface-subtle);
}
.doc-table tbody tr.is-live-rev td {
  background: var(--color-success-bg);
}
.doc-table tbody tr.is-live-rev td:first-child {
  box-shadow: inset 3px 0 0 var(--color-success);
}

.rev-cell {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
.document-desc-cell {
  color: var(--color-secondary);
  max-width: 260px;
}
.empty-cell {
  text-align: center;
  color: var(--color-muted);
  padding: 24px 12px;
}

/* 异常状态卡 */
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
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.state-panel h2 {
  margin: 4px 0 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--color-text);
}
.state-panel p {
  margin: 0;
  max-width: 460px;
  font-size: 13px;
  color: var(--color-secondary);
}
.state-actions {
  margin-top: 6px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: center;
}

@container document-reader (max-width: 980px) {
  .doc-detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .doc-meta-sidebar {
    position: static;
  }
  .doc-kpi-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container document-reader (max-width: 720px) {
  .doc-header-top, .doc-pager-mini, .doc-view-switch, .doc-sub-head, .doc-chunk-meta, .breadcrumb-row, .breadcrumb-left, .breadcrumb-right { flex-wrap: wrap; }
  .doc-btn, .doc-view-switch button, select { min-height: 44px; height: auto; white-space: normal; }
  .doc-panel { min-width: 0; padding: 14px; }
  .doc-page-text-box { padding: 12px; font-size: 14px; }
  .doc-section-heading h2, .doc-meta-list dd { flex-wrap: wrap; }
}
@container document-reader (max-width: 560px) {
  .doc-kpi-row {
    grid-template-columns: 1fr;
  }
}
@media (prefers-reduced-motion: reduce) {
  .doc-read-progress-fill,
  .doc-page-hit mark,
  .doc-page-hit blockquote {
    transition: none;
  }
  .doc-page-hit.is-hit-pulse,
  .doc-page-hit.is-hit-pulse mark {
    animation: none;
  }
}
</style>
