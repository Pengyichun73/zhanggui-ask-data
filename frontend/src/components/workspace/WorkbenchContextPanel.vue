<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation } from '../../types'
import { isArchivedDocumentId, knowledgeClient, type PublishedDocument } from '../../services/knowledge'
import { citationDocumentHref, citationKey, citationPages } from '../../services/citations'
import { prefersReducedMotion } from '../../services/motion'
import { formatTokenCount, type SessionTokenBudget } from '../../services/token-budget'
import { externalMcpApi, useExternalMcp, type ExternalMcpServerItem } from '../../services/external-mcp'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { activeRun, caseSessionReadOnly, createSession, currentServiceContext, modeLabels, navigate, pendingInput, prepare, runStatusLabel, runStatusClass, session, state } from '../../platform'
import { onAccessInvalidated } from '../../services/access-context'
import { loginCheck } from '../../services/auth'
import OriginalAccess from '../OriginalAccess.vue'
import VisualEvidenceViewer from './VisualEvidenceViewer.vue'
import Icon from '../Icon.vue'

type InspectorTab = 'evidence' | 'docs' | 'mcp' | 'context'
const tabs = [
  { key: 'evidence', label: '溯源' },
  { key: 'docs', label: '资料' },
  { key: 'mcp', label: 'MCP' },
  { key: 'context', label: '会话' },
] as const

const props = defineProps<{
  selectedCitation?: Citation
  selectedCitationQuery?: string
  sessionCitations: Citation[]
  tokenBudget: SessionTokenBudget
}>()

const emit = defineEmits<{
  selectCitation: [citation: Citation]
  preview: [citation: Citation]
  openMcpImport: []
  focusComposer: []
  collapse: []
}>()

const tab = ref<InspectorTab>(props.sessionCitations.length || props.selectedCitation ? 'evidence' : 'docs')
function moveTab(event: KeyboardEvent) {
  if (event.isComposing || event.ctrlKey || event.altKey || event.metaKey) return
  const controls = Array.from((event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>('[role="tab"]'))
  const index = controls.indexOf(event.target as HTMLButtonElement)
  if (index < 0) return
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? controls.length - 1
    : event.key === 'ArrowLeft' ? (index + controls.length - 1) % controls.length
    : event.key === 'ArrowRight' ? (index + 1) % controls.length : -1
  if (next < 0) return
  event.preventDefault()
  // 方向键仅移动焦点，确认后才读取对应分组。
  controls[next]?.focus()
}
const documents = ref<PublishedDocument[]>([])
const docSearch = ref('')
const loadingDocs = ref(true)
const docsError = ref('')
const canManageKnowledge = ref(false)
const evidenceScrollRef = ref<HTMLElement>()
const focusPulsing = ref(false)
let focusPulseTimer: number | undefined
let focusFrame = 0
const mcp = useExternalMcp()
const mcpBusyId = ref('')
const mcpNotice = ref('')
const mcpError = ref('')

let controller: AbortController | undefined
let requestId = 0

function handleSelectCitation(item: Citation) {
  emit('selectCitation', item)
  evidenceScrollRef.value?.scrollTo({
    top: 0,
    behavior: prefersReducedMotion() ? 'auto' : 'smooth',
  })
  focusPulsing.value = false
  window.clearTimeout(focusPulseTimer)
  cancelAnimationFrame(focusFrame)
  if (prefersReducedMotion()) return
  focusFrame = requestAnimationFrame(() => {
    focusPulsing.value = true
    focusPulseTimer = window.setTimeout(() => { focusPulsing.value = false }, 1250)
  })
}

watch(
  () => props.selectedCitation,
  citation => {
    if (citation) tab.value = 'evidence'
  },
)

const activeCitation = computed(() => props.selectedCitation ?? props.sessionCitations[0] ?? null)
const activeCitationIndex = computed(() => {
  if (!activeCitation.value) return -1
  const currentKey = citationKey(activeCitation.value)
  return props.sessionCitations.findIndex(item => citationKey(item) === currentKey)
})
function stepSessionCitation(delta: -1 | 1) {
  const total = props.sessionCitations.length
  if (total <= 1) return
  const base = activeCitationIndex.value >= 0 ? activeCitationIndex.value : 0
  const target = props.sessionCitations[(base + delta + total) % total]
  if (target) handleSelectCitation(target)
}
const recentRuns = computed(() => state.runs.filter(run => run.sessionId === session.value.id
  && run.source === 'backend' && !!run.backendRunId && !run.readDenied).slice(0, 6))
const filteredDocs = computed(() => documents.value)
const docTotal = ref(0)
const docOffset = ref(0)
const docLimit = 12
let debounce: number | undefined
function clearDocs() {
  window.clearTimeout(debounce)
  controller?.abort()
  requestId++
  docTotal.value = 0
  docOffset.value = 0
  documents.value = []
  docsError.value = ''
  canManageKnowledge.value = false
  loadingDocs.value = false
}
const releaseAccess = onAccessInvalidated(clearDocs)
watch(docSearch, () => {
  clearDocs()
  if (tab.value !== 'docs' || loginCheck.refreshing) return
  loadingDocs.value = true
  debounce = window.setTimeout(() => void refreshDocs(), 220)
}, { flush: 'sync' })
watch(tab, next => {
  clearDocs()
  if (next === 'docs') void refreshDocs()
  if (next === 'mcp' && !mcp.loaded.value) void mcp.refreshAll()
})

const userTokenPercent = computed(() =>
  Math.min(100, Math.round((props.tokenBudget.userTokens / props.tokenBudget.limit) * 1000) / 10),
)
const assistantTokenPercent = computed(() =>
  Math.min(100 - userTokenPercent.value, Math.round((props.tokenBudget.assistantTokens / props.tokenBudget.limit) * 1000) / 10),
)
const draftTokenPercent = computed(() =>
  Math.min(
    100 - userTokenPercent.value - assistantTokenPercent.value,
    Math.round((props.tokenBudget.draftTokens / props.tokenBudget.limit) * 1000) / 10,
  ),
)

const canFillDraft = computed(() => !pendingInput.value && !activeRun.value && !caseSessionReadOnly.value)
function fillCurrentDraft(question: string) {
  if (!canFillDraft.value) return
  session.value.draft = session.value.draft ? `${session.value.draft.trim()}\n${question}` : question
  emit('focusComposer')
}

function carryToWorkspace(mode: 'knowledge' | 'service', question: string) {
  createSession()
  prepare(mode, question)
  navigate('/workspace')
}

async function refreshDocs(offset = 0) {
  if (tab.value !== 'docs' || loginCheck.refreshing) return
  window.clearTimeout(debounce)
  controller?.abort()
  documents.value = []
  canManageKnowledge.value = false
  const currentRequest = ++requestId
  controller = new AbortController()
  const signal = controller.signal
  loadingDocs.value = true
  docsError.value = ''
  try {
    const api = new PlatformApi(resolveBaseUrl())
    const [page, access] = await Promise.all([
      knowledgeClient.listDocuments({ q: docSearch.value.trim(), status: 'published', limit: docLimit, offset }, signal),
      api.knowledgeAccess(signal).catch(() => null),
    ])
    if (signal.aborted || currentRequest !== requestId) return
    documents.value = page.items
    docOffset.value = page.offset
    docTotal.value = page.total
    canManageKnowledge.value = access?.can_manage === true
  } catch (reason) {
    if (!signal.aborted && currentRequest === requestId) {
      docsError.value = reason instanceof Error ? reason.message : '知识资料暂不可读。'
    }
  } finally {
    if (!signal.aborted && currentRequest === requestId) loadingDocs.value = false
  }
}

async function refreshActiveTab() {
  if (tab.value === 'mcp') {
    await mcp.refreshAll()
  } else {
    await refreshDocs()
  }
}

async function syncServer(srv: ExternalMcpServerItem) {
  mcpBusyId.value = srv.id
  mcpError.value = ''
  mcpNotice.value = ''
  try {
    const updated = await externalMcpApi.syncServer(srv.id)
    await mcp.refreshAll()
    if (updated.health_status !== 'healthy') throw new Error(updated.last_error || '同步失败，请稍后重试。')
    mcpNotice.value = `已同步「${srv.display_name}」。`
  } catch (err) {
    mcpError.value = err instanceof Error ? err.message : '同步失败。'
  } finally {
    mcpBusyId.value = ''
  }
}

async function toggleServer(srv: ExternalMcpServerItem) {
  mcpBusyId.value = srv.id
  mcpError.value = ''
  try {
    await externalMcpApi.updateServer(srv.id, { expected_version: srv.version, enabled: !srv.enabled })
    await mcp.refreshAll()
  } catch (err) {
    mcpError.value = err instanceof Error ? err.message : '状态切换失败。'
  } finally {
    mcpBusyId.value = ''
  }
}

function insertToolCall(toolName: string, serverName: string) {
  fillCurrentDraft(`请调用外接工具 ${toolName}（服务：${serverName}）协助查询：`)
}

watch(() => loginCheck.refreshing, checking => {
  clearDocs()
  if (!checking && tab.value === 'docs') void refreshDocs()
})
function reloadVisibleDocs() {
  clearDocs()
  if (tab.value === 'docs') void refreshDocs()
}
onMounted(() => {
  window.addEventListener('zhanggui:knowledge-changed', reloadVisibleDocs)
  if (tab.value === 'docs') void refreshDocs()
})
onBeforeUnmount(() => {
  cancelAnimationFrame(focusFrame)
  window.removeEventListener('zhanggui:knowledge-changed', reloadVisibleDocs)
  releaseAccess()
  clearDocs()
  window.clearTimeout(focusPulseTimer)
})
</script>

<template>
  <aside class="inspector-panel" aria-label="工作台检查器与溯源中心">
    <header class="inspector-head">
      <div class="inspector-head-title">
        <strong>工作台检查器</strong>
        <span class="inspector-pill mono">{{ tab === 'evidence' ? `${sessionCitations.length} 引用` : tab === 'mcp' ? `${mcp.approvedToolCount.value} 工具` : `${formatTokenCount(tokenBudget.totalTokens)}/36K` }}</span>
      </div>
      <div class="inspector-head-actions">
        <button
          type="button"
          class="inspector-icon-btn"
          v-if="tab === 'docs' || tab === 'mcp'"
          aria-label="刷新检查器数据"
          title="刷新"
          :disabled="loadingDocs || mcp.loading.value"
          @click="refreshActiveTab"
        >
          ↻
        </button>
        <button
          type="button"
          class="inspector-icon-btn"
          aria-label="收起检查器"
          title="收起面板 ]"
          @click="emit('collapse')"
        >
          <Icon name="chevron-right" :size="15" />
        </button>
      </div>
    </header>

    <div class="inspector-tabs" role="tablist" aria-label="检查器分组" @keydown="moveTab">
      <button
        v-for="item in tabs" :id="`inspector-tab-${item.key}`" :key="item.key"
        type="button" role="tab" aria-controls="inspector-active-panel"
        :tabindex="tab === item.key ? 0 : -1"
        :aria-selected="tab === item.key"
        :class="['inspector-tab', { 'is-active': tab === item.key }]"
        @click="tab = item.key"
      >
        <span>{{ item.label }}</span>
        <em v-if="item.key === 'evidence' && sessionCitations.length" class="tab-count mono">{{ sessionCitations.length }}</em>
        <em v-if="item.key === 'mcp' && mcp.servers.value.length" class="tab-count mono">{{ mcp.servers.value.length }}</em>
      </button>
    </div>

    <div id="inspector-active-panel" role="tabpanel" :aria-labelledby="`inspector-tab-${tab}`" class="inspector-body">
    <!-- Tab 1: Evidence & Reranked Citations -->
    <div v-if="tab === 'evidence'" ref="evidenceScrollRef" class="inspector-scroll">
      <template v-if="activeCitation">
        <article :class="['focus-evidence-card', { 'is-focus-pulsing': focusPulsing }]">
          <div class="focus-evidence-badges">
            <span class="badge info">{{ isArchivedDocumentId(activeCitation.documentId) ? '已归档' : '引用证据' }}</span>
            <span v-if="activeCitation.rerankRank" class="badge subtle mono">#{{ activeCitation.rerankRank }}</span>
            <span v-if="activeCitation.retrievalChannel" class="badge subtle">{{ activeCitation.retrievalChannel }}</span>
            <mark class="focus-page-pill mono">{{ citationPages(activeCitation) }}</mark>
          </div>

          <h3 class="focus-evidence-title">{{ activeCitation.title }}</h3>
          <p v-if="activeCitation.section" class="focus-evidence-section">{{ activeCitation.section }}</p>

          <VisualEvidenceViewer :key="citationKey(activeCitation)" :citation="activeCitation" :query="selectedCitationQuery" />

          <div v-if="activeCitation.rerankScore !== undefined" class="score-bar-wrap">
            <div class="score-bar-label">
              <span>重排相关度</span>
              <strong class="mono">{{ Math.round(Math.max(0, Math.min(1, activeCitation.rerankScore)) * 100) }}%</strong>
            </div>
            <div class="score-bar-track">
              <div
                class="score-bar-fill"
                :style="{ width: `${Math.round(Math.max(0, Math.min(1, activeCitation.rerankScore)) * 100)}%` }"
              ></div>
            </div>
          </div>

          <blockquote class="focus-excerpt">{{ activeCitation.text }}</blockquote>

          <div class="focus-actions">
            <button
              v-if="activeCitation.skuId"
              type="button"
              class="inspector-btn is-primary"
              @click="emit('preview', activeCitation)"
            >
              {{ activeCitation.hasBbox ? '打开原件与 BBox 框选 ↗' : '打开原件页图预览 ↗' }}
            </button>
            <a class="inspector-btn" :href="citationDocumentHref(activeCitation)">
              查看文档登记 →
            </a>
          </div>
          <OriginalAccess :key="`${citationKey(activeCitation)}:${activeCitation.originRunId ?? ''}`" :citation="activeCitation" />
        </article>

        <div v-if="sessionCitations.length > 1" class="sub-list-section">
          <div class="sub-list-head">
            <span>本会话全部引用（{{ sessionCitations.length }}）</span>
            <div class="citation-step-btns">
              <button type="button" class="step-mini-btn" aria-label="上一条引用" @click="stepSessionCitation(-1)">‹</button>
              <span class="mono step-mini-index">{{ activeCitationIndex >= 0 ? activeCitationIndex + 1 : 1 }}/{{ sessionCitations.length }}</span>
              <button type="button" class="step-mini-btn" aria-label="下一条引用" @click="stepSessionCitation(1)">›</button>
            </div>
          </div>
          <button
            v-for="(item, idx) in sessionCitations"
            :key="citationKey(item)"
            type="button"
            :class="['citation-list-item', { 'is-active': citationKey(item) === citationKey(activeCitation) }]"
            @click="handleSelectCitation(item)"
          >
            <span class="citation-idx mono">{{ idx + 1 }}</span>
            <span class="citation-item-body">
              <strong>{{ item.title }}</strong>
              <span class="citation-item-meta mono">
                {{ citationPages(item) }}
                <template v-if="item.hasBbox"> · BBox</template>
              </span>
            </span>
          </button>
        </div>
      </template>
      <div v-else class="inspector-empty">
        <Icon name="book-open" :size="22" />
        <strong>暂无会话引用证据</strong>
        <p>提问后，系统会自动汇总重排后的手册摘录、页码与 BBox 框选入口至此。</p>
      </div>
    </div>

    <!-- Tab 2: Published Documents -->
    <div v-else-if="tab === 'docs'" class="inspector-scroll">
      <div class="inspector-search">
        <Icon name="search" :size="13" />
        <input v-model="docSearch" type="search" aria-label="按标题或编号查找已发布资料" placeholder="查标题或文档编号" autocomplete="off" @keydown.enter="!$event.isComposing && $event.keyCode !== 229 && refreshDocs()" />
      </div>

      <p v-if="loadingDocs" class="context-note" role="status">正在读取已发布资料…</p>
      <p v-else-if="docsError" class="context-note is-error" role="status">{{ docsError }}</p>
      <p v-else-if="!filteredDocs.length" class="context-note" role="status">
        {{ docOffset ? '本页已无资料。' : docSearch.trim() ? '没有匹配的已发布资料。' : '当前没有可读的已发布资料。' }}
        <button v-if="docOffset" type="button" class="link-action" @click="refreshDocs()">返回首页</button>
      </p>
      <template v-else>
        <nav v-if="docTotal > docLimit" class="sub-list-head" aria-label="工作台资料分页">
          <button type="button" class="link-action" :disabled="!docOffset" @click="refreshDocs(Math.max(0, docOffset - docLimit))">上一页</button>
          <span aria-live="polite">{{ docOffset + 1 }}–{{ docOffset + filteredDocs.length }} / {{ docTotal }}</span>
          <button type="button" class="link-action" :disabled="docOffset + filteredDocs.length >= docTotal" @click="refreshDocs(docOffset + docLimit)">下一页</button>
        </nav>
        <article v-for="document in filteredDocs" :key="document.id" class="inspector-card">
          <div class="inspector-card-top">
            <a
              :href="`#/knowledge/documents/${encodeURIComponent(document.id)}?revision_id=${document.revision_id}`"
              class="doc-link"
            >
              <Icon name="file-text" :size="14" />
              <span>{{ document.title }}</span>
            </a>
            <span class="badge info">已发布</span>
          </div>
          <div class="inspector-card-foot">
            <span class="mono">{{ document.page_count ? `${document.page_count} 页` : '页数未提供' }}</span>
            <button
              type="button"
              class="link-action"
              :disabled="!canFillDraft"
              @click="fillCurrentDraft(`请基于《${document.title}》回答：`)"
            >
              填入提问 →
            </button>
          </div>
        </article>
      </template>
      <a href="#/knowledge/library" class="link-action panel-footer-link">查看全部可用资料 →</a>
      <a v-if="canManageKnowledge" class="link-action panel-footer-link" href="#/knowledge/governance">
        打开资料关系与恢复管理 →
      </a>
    </div>

    <!-- Tab 3: Personal HTTP MCP -->
    <div v-else-if="tab === 'mcp'" class="inspector-scroll">
      <article class="mcp-security-banner">
        <div class="mcp-sec-top">
          <strong>个人 HTTP MCP</strong>
          <span class="mcp-sec-badge">Fernet 加密</span>
        </div>
        <p>凭据加密保存于数据库，绝不外显明文。仅放行只读 HTTP/HTTPS 工具。</p>
        <div class="mcp-sec-actions">
          <button type="button" class="inspector-btn is-primary" @click="emit('openMcpImport')">＋ 添加 HTTP MCP</button>
          <a class="inspector-btn" href="#/mcp?tab=external">资源库 ↗</a>
        </div>
      </article>

      <div v-if="mcpError" class="context-note is-error" role="alert">{{ mcpError }}</div>
      <div v-if="mcpNotice" class="context-note is-success" role="status">{{ mcpNotice }}</div>

      <p v-if="mcp.loading.value && !mcp.servers.value.length" class="context-note" role="status">正在读取个人 MCP 服务…</p>
      <p v-else-if="mcp.error.value && !mcp.servers.value.length" class="context-note is-error" role="alert">个人 MCP 服务读取失败，请刷新检查器。</p>
      <div v-else-if="!mcp.servers.value.length" class="inspector-empty">
        <Icon name="layout-dashboard" :size="22" />
        <strong>尚未添加个人 HTTP MCP</strong>
        <p>点击上方「＋ 添加 HTTP MCP」粘贴标准 HTTP mcp.json，即可在工作台快速调用。</p>
      </div>
      <template v-else>
        <article v-for="srv in mcp.servers.value" :key="srv.id" class="inspector-card">
          <div class="inspector-card-top">
            <div class="mcp-srv-title">
              <span :class="['srv-dot', srv.health_status === 'healthy' ? 'is-ok' : srv.health_status === 'degraded' || srv.health_status === 'error' ? 'is-warn' : '']"></span>
              <strong>{{ srv.display_name }}</strong>
              <span class="badge subtle">{{ srv.scope === 'personal' ? '个人' : '共享' }}</span>
            </div>
            <span class="badge" :class="srv.enabled ? 'success' : 'neutral'">{{ srv.enabled ? '已启用' : '已停用' }}</span>
          </div>
          <p class="mcp-srv-url mono">{{ srv.endpoint_url }}</p>
          <div class="inspector-card-foot">
            <span class="mono">{{ srv.transport }} · {{ srv.tools?.length ?? srv.tool_count ?? 0 }} 工具</span>
            <div class="mcp-srv-btns">
              <button type="button" class="link-action" :disabled="mcpBusyId === srv.id" @click="syncServer(srv)">同步</button>
              <button type="button" class="link-action" :disabled="mcpBusyId === srv.id" @click="toggleServer(srv)">
                {{ srv.enabled ? '停用' : '启用' }}
              </button>
            </div>
          </div>
          <div v-if="srv.tools?.some(t => t.enabled)" class="mcp-mini-tools">
            <button
              v-for="tool in srv.tools.filter(t => t.enabled).slice(0, 4)"
              :key="tool.name"
              type="button"
              class="mcp-mini-tool-chip mono"
              @click="insertToolCall(tool.namespaced_name || tool.name, srv.display_name)"
            >
              {{ tool.name }} →
            </button>
          </div>
        </article>
      </template>
    </div>

    <!-- Tab 4: Session Context, 36K Token Meter & Runs -->
    <div v-else class="inspector-scroll">
      <article class="inspector-card token-dashboard">
        <div class="inspector-card-top">
          <strong>上下文容量（36K 上限）</strong>
          <span :class="['badge', tokenBudget.level === 'exceeded' || tokenBudget.level === 'critical' ? 'danger' : tokenBudget.level === 'warn' ? 'warning' : 'info']">
            {{ tokenBudget.percent }}%
          </span>
        </div>
        <div class="token-big-row mono">
          <strong>{{ tokenBudget.totalTokens.toLocaleString('en-US') }}</strong>
          <span>/ 36,000 tokens</span>
        </div>
        <div class="token-stacked-bar" aria-hidden="true">
          <span class="seg-user" :style="{ width: `${userTokenPercent}%` }"></span>
          <span class="seg-ai" :style="{ width: `${assistantTokenPercent}%` }"></span>
          <span class="seg-draft" :style="{ width: `${draftTokenPercent}%` }"></span>
        </div>
        <div class="token-legend mono">
          <span><i class="seg-user"></i>提问 {{ formatTokenCount(tokenBudget.userTokens) }}</span>
          <span><i class="seg-ai"></i>回复 {{ formatTokenCount(tokenBudget.assistantTokens) }}</span>
          <span><i class="seg-draft"></i>草稿 {{ formatTokenCount(tokenBudget.draftTokens) }}</span>
        </div>
        <div class="inspector-card-foot">
          <span class="mono">剩余 {{ formatTokenCount(tokenBudget.remaining) }}</span>
          <button type="button" class="link-action" @click="createSession()">新建会话释放 →</button>
        </div>
      </article>

      <article class="inspector-card">
        <div class="inspector-card-top">
          <strong>本人授权订单</strong>
          <span :class="['badge', currentServiceContext ? 'success' : 'neutral']">
            {{ currentServiceContext ? '已核对' : '按需读取' }}
          </span>
        </div>
        <template v-if="currentServiceContext">
          <p class="context-body">
            <strong class="mono">{{ currentServiceContext.order_id }}</strong> · {{ currentServiceContext.order_status }}
          </p>
          <div class="inspector-card-foot">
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
        <p v-else class="context-body">订单仅在打开只读订单页或发起客服查询时按需读取。</p>
        <a class="link-action" href="#/orders">打开本人订单 →</a>
      </article>

      <div class="sub-list-section">
        <div class="sub-list-head">
          <span>本会话已载入任务</span>
          <a class="link-action" href="#/tasks">全部 →</a>
        </div>
        <p v-if="!recentRuns.length" class="context-note">当前会话尚未载入任务。</p>
        <article v-for="run in recentRuns" :key="run.id" class="inspector-card">
          <div class="inspector-card-top">
            <a class="run-title-btn" :href="'#/tasks/' + encodeURIComponent(run.backendRunId!)">{{ run.title }}</a>
            <span :class="['badge', runStatusClass(run)]">{{ runStatusLabel(run) }}</span>
          </div>
          <div class="inspector-card-foot">
            <span>{{ run.mode === 'document' ? '文档处理' : modeLabels[run.mode] }}</span>
            <span class="mono">{{ run.createdAt }}</span>
          </div>
        </article>
      </div>
    </div>
    </div>
  </aside>
</template>

<style scoped>
.inspector-panel {
  width: 100%;
  min-width: 0;
  height: 100%;
  background: var(--color-surface);
  border-left: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.inspector-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 46px;
  padding: 0 12px;
  border-bottom: 1px solid var(--color-border);
  flex-shrink: 0;
}
.inspector-head-title {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  font-size: 13px;
  color: var(--color-text);
}
.inspector-pill {
  font-size: 10.5px;
  font-weight: 600;
  color: var(--color-primary);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  padding: 1px 7px;
  border-radius: 999px;
  white-space: nowrap;
}
.inspector-head-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.inspector-icon-btn {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  cursor: pointer;
}
.inspector-icon-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-border);
  color: var(--color-text);
}
.inspector-icon-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.inspector-tabs {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 3px;
  margin: 10px 12px 6px;
  padding: 3px;
  border-radius: 9px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  flex-shrink: 0;
}
.inspector-tab {
  min-height: 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 4px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.inspector-tab.is-active {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 8%, transparent);
}
.tab-count {
  font-style: normal;
  font-size: 10px;
  padding: 0 5px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-primary) 12%, transparent);
  color: var(--color-primary);
}

.inspector-body {
  display: flex;
  flex: 1;
  min-height: 0;
}
.inspector-scroll {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 8px 12px 16px;
  display: grid;
  align-content: start;
  gap: 10px;
}

.inspector-search {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-muted);
}
.inspector-search:focus-within {
  border-color: var(--color-primary);
  background: var(--color-surface);
}
.inspector-search input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 12.5px;
  color: var(--color-text);
}

.focus-evidence-card {
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--color-primary-border);
  background: linear-gradient(180deg, color-mix(in srgb, var(--color-selected) 45%, var(--color-surface)) 0%, var(--color-surface) 100%);
  display: grid;
  gap: 9px;
}
.focus-evidence-card.is-focus-pulsing {
  animation: focus-evidence-pulse 1.15s ease-out;
}
@keyframes focus-evidence-pulse {
  0% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-primary) 42%, transparent); border-color: var(--color-primary); }
  55% { box-shadow: 0 0 0 6px color-mix(in srgb, var(--color-primary) 0%, transparent); border-color: var(--color-primary); }
  100% { box-shadow: none; }
}
.focus-evidence-badges {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}
.focus-page-pill {
  margin-left: auto;
  padding: 1px 7px;
  border-radius: 6px;
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  color: var(--color-warning);
  font-size: 11px;
  font-weight: 600;
}
.focus-evidence-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
  color: var(--color-text);
  line-height: 1.45;
}
.focus-evidence-section {
  margin: 0;
  font-size: 12px;
  color: var(--color-muted);
}
.score-bar-wrap {
  display: grid;
  gap: 4px;
}
.score-bar-label {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--color-secondary);
}
.score-bar-track {
  height: 5px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
}
.score-bar-fill {
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--color-primary) 0%, var(--color-link) 100%);
}
.focus-excerpt {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  border-left: 3px solid var(--color-primary);
  background: var(--color-surface-subtle);
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--color-text);
  max-height: 220px;
  overflow-y: auto;
}
.focus-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.inspector-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 30px;
  padding: 0 11px;
  border-radius: 7px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}
.inspector-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.inspector-btn.is-primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.inspector-btn.is-primary:hover {
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
}

.sub-list-section {
  display: grid;
  gap: 6px;
  margin-top: 2px;
}
.sub-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--color-muted);
  padding: 2px 2px 0;
}
.citation-list-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  text-align: left;
  cursor: pointer;
}
.citation-list-item:hover {
  border-color: var(--color-primary-border);
  background: var(--color-surface);
}
.citation-list-item.is-active {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
}
.citation-idx {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  font-size: 10.5px;
  font-weight: 700;
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.citation-item-body {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 2px;
}
.citation-item-body strong {
  font-size: 12px;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.citation-item-meta {
  font-size: 10.5px;
  color: var(--color-muted);
}

.inspector-card {
  padding: 11px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  display: grid;
  gap: 7px;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.inspector-card:hover {
  border-color: var(--color-primary-border);
  background: var(--color-surface);
}
.inspector-card-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: var(--color-text);
}
.doc-link,
.run-title-btn {
  display: inline-flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
  text-decoration: none;
  background: none;
  border: 0;
  padding: 0;
  text-align: left;
  cursor: pointer;
  line-height: 1.45;
  min-width: 0;
}
.doc-link:hover,
.run-title-btn:hover {
  color: var(--color-primary);
}
.inspector-card-foot {
  flex-wrap: wrap;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--color-muted);
}
.context-body {
  margin: 0;
  font-size: 12px;
  color: var(--color-secondary);
  line-height: 1.55;
}
.context-note {
  margin: 0;
  padding: 12px;
  border-radius: 8px;
  background: var(--color-canvas);
  border: 1px dashed var(--color-border-strong);
  font-size: 12px;
  color: var(--color-muted);
  text-align: center;
}
.context-note.is-error {
  border-color: var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
}
.context-note.is-success {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
.inspector-empty {
  padding: 28px 16px;
  border-radius: 12px;
  border: 1px dashed var(--color-border-strong);
  background: var(--color-canvas);
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 6px;
  color: var(--color-muted);
}
.inspector-empty strong {
  font-size: 13px;
  color: var(--color-text);
}
.inspector-empty p {
  margin: 0;
  font-size: 12px;
  line-height: 1.55;
}

/* MCP Tab */
.mcp-security-banner {
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--color-primary-border);
  background: linear-gradient(135deg, var(--color-selected) 0%, var(--color-surface) 100%);
  display: grid;
  gap: 6px;
}
.mcp-sec-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--color-text);
}
.mcp-sec-badge {
  font-size: 10px;
  font-weight: 700;
  color: var(--color-success);
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  padding: 1px 6px;
  border-radius: 999px;
}
.mcp-security-banner p {
  margin: 0;
  font-size: 11.5px;
  color: var(--color-secondary);
  line-height: 1.5;
}
.mcp-sec-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}
.mcp-srv-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex-wrap: wrap;
}
.srv-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-disabled);
  flex-shrink: 0;
}
.srv-dot.is-ok { background: var(--color-success); }
.srv-dot.is-warn { background: var(--color-warning); }
.mcp-srv-url {
  margin: 0;
  font-size: 11px;
  color: var(--color-muted);
  word-break: break-all;
}
.mcp-srv-btns {
  display: inline-flex;
  gap: 10px;
}
.mcp-mini-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding-top: 4px;
  border-top: 1px solid var(--color-border);
}
.mcp-mini-tool-chip {
  padding: 2px 7px;
  border-radius: 6px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 10.5px;
  font-weight: 600;
  cursor: pointer;
}
.mcp-mini-tool-chip:hover {
  background: var(--color-primary);
  color: var(--color-on-primary);
}

/* 36K Token Dashboard */
.token-big-row {
  display: flex;
  align-items: baseline;
  gap: 5px;
  font-size: 12px;
  color: var(--color-muted);
}
.token-big-row strong {
  font-size: 20px;
  font-weight: 700;
  color: var(--color-text);
}
.token-stacked-bar {
  display: flex;
  height: 8px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
}
.seg-user { background: var(--color-primary); display: block; height: 100%; }
.seg-ai { background: var(--color-link); display: block; height: 100%; }
.seg-draft { background: var(--color-warning); display: block; height: 100%; }
.citation-step-btns {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.step-mini-btn {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  line-height: 1;
  display: grid;
  place-items: center;
  cursor: pointer;
}
.step-mini-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.step-mini-index {
  font-size: 10.5px;
  color: var(--color-secondary);
  padding: 0 2px;
}
.token-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: var(--color-secondary);
}
.token-legend span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.token-legend i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  display: inline-block;
}

.link-action {
  border: 0;
  background: none;
  padding: 0;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--color-primary);
  text-decoration: none;
  cursor: pointer;
  width: fit-content;
}
.link-action:hover { text-decoration: underline; }
.link-action:disabled { opacity: 0.45; cursor: not-allowed; }
.panel-footer-link { margin-top: 2px; padding: 4px 2px; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@media (pointer: coarse) {
  .inspector-tab, .inspector-btn, .inspector-icon-btn, .step-mini-btn, .inspector-search { min-height: 44px; }
  .inspector-icon-btn, .step-mini-btn { min-width: 44px; }
  .inspector-search input { font-size: 16px; }
}
</style>
