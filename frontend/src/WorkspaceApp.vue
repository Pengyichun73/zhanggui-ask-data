<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { AnimatePresence, domAnimation, LazyMotion, m } from 'motion-v'
import CitationPager from './components/CitationPager.vue'
import type { Citation, Message, Run } from './types'
import { catalogClient } from './services/catalog'
import type { CatalogSpecification } from './features/catalog/types'
const EvidencePreviewModal = defineAsyncComponent(() => import('./features/catalog/components/EvidencePreviewModal.vue'))
import { dismissNotice, openSearchSession, activeRun, copy, createSession, currentServiceContext, modeLabels, navigate, restoreSession, selectSession, serviceCases, session, sessionRecovery, state, stopSessionRead } from './platform'
import { motionSprings } from './services/motion'
import { isArchivedDocumentId } from './services/knowledge'
import { citationDocumentHref, citationKey, citationPages } from './services/citations'
import { runViewTransition } from './services/view-transition'
import { workspaceSessionClient } from './services/workspaceSessionClient'
import { estimateSessionTokenBudget, formatTokenCount } from './services/token-budget'
import { externalMcpApi, SAMPLE_HTTP_MCP_JSON, useExternalMcp, validateHttpMcpJson } from './services/external-mcp'
import { LEFT_RAIL, RIGHT_RAIL, useDualWorkspaceRails } from './composables/useDualWorkspaceRails'
import MotionModal from './components/ui/MotionModal.vue'
import Icon from './components/Icon.vue'
import OriginalAccess from './components/OriginalAccess.vue'
import ServiceContextPanel from './components/ServiceContextPanel.vue'
import AsyncPage from './components/AsyncPage.vue'
import AppShell from './layouts/AppShell.vue'
import WorkbenchContextPanel from './components/workspace/WorkbenchContextPanel.vue'
import WorkspaceSessionRail from './components/workspace/WorkspaceSessionRail.vue'
const ImportDialog = defineAsyncComponent(() => import('./components/mcp/ImportDialog.vue'))
import { catalogRoute } from './services/navigation'
import { catalogEnabled } from './features/catalog/features'
import { claimOverlay, releaseOverlay } from './services/overlays'

import { pages } from './services/page-loaders'

function readRoute() {
  const raw = window.location.hash.slice(1)
  return !raw || raw === '/' ? (catalogEnabled ? catalogRoute : '/workspace') : raw
}
const route = ref(readRoute())
const catalogPreview = computed(() => import.meta.env.DEV && route.value.split('?')[0] === '/catalog-preview')
const knowledgeAdminMode = computed(() => ['/admin/knowledge', '/admin/knowledge/uploads', '/knowledge/governance'].includes(route.value.split('?')[0]!))
const adminMode = computed(() => knowledgeAdminMode.value || ['/admin', '/admin/accounts', '/admin/express', '/admin/users', '/admin/products', '/admin/proposals', '/catalog/manage'].includes(route.value.split('?')[0]!))
const catalogMode = computed(() => adminMode.value || catalogPreview.value || ['/account', '/orders', '/catalog', '/catalog/compare', '/catalog/selection', '/catalog/manage'].includes(route.value.split('?')[0]!) || route.value.startsWith('/catalog/sku/'))

const source = ref<Citation>()
const contextOpen = ref(false)
const panelOpen = computed(() => !!source.value || contextOpen.value)
const drawer = ref<HTMLElement>()
const overlayQuery = window.matchMedia('(max-width: 1280px)')
const overlayMode = ref(overlayQuery.matches)
let sourceTrigger: HTMLElement | undefined
const drawerOverlay = Symbol('source-drawer')
const updateOverlayMode = () => { overlayMode.value = overlayQuery.matches }
overlayQuery.addEventListener('change', updateOverlayMode)

// 3-Pane Resizable Workspace Rails
const {
  isNarrow,
  leftWidth,
  rightWidth,
  leftOpen: leftRailOpen,
  rightOpen: rightRailOpen,
  isResizing,
  toggleLeft,
  toggleRight,
  setLeftOpen,
  setRightOpen,
  resetWidth,
  nudgeWidth,
  startDrag,
} = useDualWorkspaceRails()
const sessionSearch = ref('')
const metaTick = ref(0)
const openActionMenuId = ref('')
const pendingDelete = ref('')
const renamingId = ref('')
const renameDraft = ref('')
const outputView = ref<'structured' | 'compact' | 'deep'>('structured')
const exportCopied = ref(false)
let exportTimer: number | undefined

const workspaceTokenBudget = computed(() => estimateSessionTokenBudget(session.value))
const sessionCitations = computed(() => {
  const seen = new Set<string>()
  const list: Citation[] = []
  for (let i = session.value.messages.length - 1; i >= 0; i--) {
    const msg = session.value.messages[i]
    if (!msg || msg.role !== 'assistant') continue
    const counts = new Map<number, number>()
    const firstPos = new Map<number, number>()
    let cursor = 0
    for (const block of msg.blocks) {
      if (block.type !== 'text') continue
      for (const match of block.text.matchAll(/\[(\d+)\]/g)) {
        const num = Number(match[1])
        counts.set(num, (counts.get(num) ?? 0) + 1)
        if (!firstPos.has(num)) firstPos.set(num, cursor + (match.index ?? 0))
      }
      cursor += block.text.length + 1
    }
    const citedBlocks = msg.blocks
      .map((block, idx) => (block.type === 'citation' ? { citation: block.citation, idx } : null))
      .filter((entry): entry is { citation: Citation; idx: number } => entry !== null)
      .sort((a, b) => {
        const numA = a.citation.sourceNumber ?? -1
        const numB = b.citation.sourceNumber ?? -1
        const countDiff = (counts.get(numB) ?? 0) - (counts.get(numA) ?? 0)
        if (countDiff !== 0) return countDiff
        const posDiff = (firstPos.get(numA) ?? Number.MAX_SAFE_INTEGER) - (firstPos.get(numB) ?? Number.MAX_SAFE_INTEGER)
        if (posDiff !== 0) return posDiff
        return a.idx - b.idx
      })
    for (const { citation } of citedBlocks) {
      const k = citationKey(citation)
      if (!seen.has(k)) {
        seen.add(k)
        list.push(citation)
      }
    }
  }
  return list
})
const inspectorCitation = ref<Citation>()
const activeInspectorCitation = computed(() => inspectorCitation.value ?? sessionCitations.value[0])
const inspectorCitationQuery = computed(() => {
  const target = activeInspectorCitation.value
  const msgs = session.value.messages
  if (target) {
    const tk = citationKey(target)
    for (let i = msgs.length - 1; i >= 0; i--) {
      const m = msgs[i]
      if (!m || m.role !== 'assistant') continue
      if (m.blocks.some(b => b.type === 'citation' && citationKey(b.citation) === tk)) {
        for (let j = i - 1; j >= 0; j--) {
          const u = msgs[j]
          if (u && u.role === 'user') {
            return u.blocks.filter(b => b.type === 'text').map(b => b.text).join(' ').trim()
          }
        }
      }
    }
  }
  for (let i = msgs.length - 1; i >= 0; i--) {
    const u = msgs[i]
    if (u && u.role === 'user') {
      return u.blocks.filter(b => b.type === 'text').map(b => b.text).join(' ').trim()
    }
  }
  return ''
})
const locateCitationTarget = ref<{ key: string; seq: number }>({ key: '', seq: 0 })
function handleInspectorSelectCitation(item: Citation) {
  inspectorCitation.value = item
  locateCitationTarget.value = { key: citationKey(item), seq: locateCitationTarget.value.seq + 1 }
}
watch(() => state.sessionId, () => {
  inspectorCitation.value = undefined
  locateCitationTarget.value = { key: '', seq: 0 }
})

async function exportSessionMarkdown() {
  const lines = [`# ${currentSessionDisplayTitle.value}`, '']
  for (const msg of session.value.messages) {
    lines.push(msg.role === 'user' ? '## 提问' : '## 掌柜智元回复')
    for (const block of msg.blocks) {
      if (block.type === 'text') lines.push(block.text)
      else if (block.type === 'citation') lines.push(`- [来源] ${block.citation.title} / ${block.citation.section}`)
      else if (block.type === 'table') {
        lines.push(block.columns.map(c => c.label).join(' | '))
        for (const row of block.rows) lines.push(block.columns.map(c => String(row[c.key] ?? '')).join(' | '))
      }
    }
    lines.push('')
  }
  await copy(lines.join('\n').trim())
  exportCopied.value = true
  window.clearTimeout(exportTimer)
  exportTimer = window.setTimeout(() => { exportCopied.value = false }, 2000)
}

// Quick HTTP MCP Import Modal inside Workspace
const mcp = useExternalMcp()
const mcpImportOpen = ref(false)
const mcpImportDraft = ref('')
const mcpAutoSync = ref(true)
const mcpImportBusy = ref(false)
const mcpImportError = ref('')
const mcpImportNotice = ref('')

function openMcpImport() {
  mcpImportError.value = ''
  mcpImportNotice.value = ''
  mcpImportOpen.value = true
}

function fillMcpSample() {
  mcpImportDraft.value = SAMPLE_HTTP_MCP_JSON
  mcpImportError.value = ''
}

async function submitMcpImport() {
  mcpImportError.value = ''
  mcpImportNotice.value = ''
  let mcpServers: Record<string, unknown>
  try {
    mcpServers = validateHttpMcpJson(mcpImportDraft.value)
  } catch (err) {
    mcpImportError.value = err instanceof Error ? err.message : 'JSON 校验失败。'
    return
  }
  mcpImportBusy.value = true
  try {
    const res = await externalMcpApi.importJson(mcpServers, mcpAutoSync.value)
    const okCount = res.imported?.length ?? 0
    const errList = res.errors ?? []
    if (okCount > 0) {
      mcpImportNotice.value = `成功导入 ${okCount} 个 HTTP MCP 服务${errList.length ? `（另有 ${errList.length} 项提示）` : ''}。`
      mcpImportDraft.value = ''
    }
    await mcp.refreshAll()
    if (errList.length) {
      mcpImportError.value = errList.map(item => `${item.name}: ${item.message}`).join('；')
    }
  } catch (err) {
    mcpImportError.value = err instanceof Error ? err.message : '导入失败，请核对配置。'
  } finally {
    mcpImportBusy.value = false
  }
}

const sessionGroups = computed(() => {
  void metaTick.value
  const metaMap = workspaceSessionClient.getAllMeta()
  const deleted = workspaceSessionClient.getDeletedIds()
  const kw = sessionSearch.value.trim().toLowerCase()
  const now = Date.now()
  const dayMs = 86_400_000

  const enriched = state.sessions
    .filter(item => !deleted.has(item.id))
    .map(item => {
      const m = metaMap[item.id]
      const title = m?.customTitle || item.title
      const pinned = !!m?.pinned
      const updatedAt = m?.updatedAt ?? now
      const tokenCount = estimateSessionTokenBudget(item).historyTokens
      return {
        id: item.id,
        title,
        pinned,
        updatedAt,
        mode: item.mode,
        messageCount: item.messages.length,
        tokenCount,
      }
    })
    .filter(item => !kw || item.title.toLowerCase().includes(kw))
    .sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updatedAt - a.updatedAt)

  const pinnedList = enriched.filter(i => i.pinned)
  const rest = enriched.filter(i => !i.pinned)
  const today = rest.filter(i => now - i.updatedAt < dayMs)
  const week = rest.filter(i => now - i.updatedAt >= dayMs && now - i.updatedAt < 7 * dayMs)
  const earlier = rest.filter(i => now - i.updatedAt >= 7 * dayMs)

  return [
    { label: '已置顶', items: pinnedList },
    { label: '今天', items: today },
    { label: '近 7 天', items: week },
    { label: '更早', items: earlier },
  ].filter(g => g.items.length > 0)
})

const currentSessionDisplayTitle = computed(() => {
  void metaTick.value
  const m = workspaceSessionClient.getAllMeta()[session.value.id]
  return m?.customTitle || session.value.title
})

const sourceRun = ref<Run>()
const documentCitation = ref<Citation>()
const sourceMessage = ref<Message>()
const chatPreview = ref<{ open: boolean; skuId: string; spec: CatalogSpecification | null; allSpecs: CatalogSpecification[] }>({
  open: false,
  skuId: '',
  spec: null,
  allSpecs: [],
})

async function openEvidencePreview(citation: Citation) {
  if (!citation.skuId) {
    showSource(citation)
    return
  }
  const controller = new AbortController()
  try {
    const detail = await catalogClient.detail(citation.skuId, controller.signal)
    const specs = detail.specifications ?? []
    const matched =
      specs.find(s => s.quality === 'known' && citation.pageStart && s.page_start === citation.pageStart) ??
      specs.find(s => s.quality === 'known') ??
      specs[0] ??
      null
    if (!matched) {
      showSource(citation)
      return
    }
    chatPreview.value = { open: true, skuId: citation.skuId, spec: matched, allSpecs: specs }
  } catch {
    showSource(citation)
  }
}

function selectPreviewSpec(attributeId: string) {
  const next = chatPreview.value.allSpecs.find(s => s.id === attributeId)
  if (next) chatPreview.value = { ...chatPreview.value, spec: next }
}
const sourceBlocks = computed(() => {
  const run = sourceRun.value
  if (run?.readDenied || run?.displayFrozen) return []
  const message = sourceMessage.value
  if (message && !session.value.messages.includes(message)) return []
  return run?.blocks ?? message?.blocks ?? []
})
function stepSource(target: Citation) {
  source.value = target
  drawer.value?.querySelector('.source-body')?.scrollTo({ top: 0 })
}
watch(() => sourceBlocks.value.filter(block => block.type === 'citation').map(block => citationKey(block.citation)), keys => {
  if (!sourceRun.value && !sourceMessage.value) return
  if (source.value && !keys.includes(citationKey(source.value))) closeSource()
  if (documentCitation.value && !keys.includes(citationKey(documentCitation.value))) documentCitation.value = undefined
})

function handleTogglePin(id: string) {
  workspaceSessionClient.togglePin(id)
  openActionMenuId.value = ''
  metaTick.value += 1
}
function startRename(id: string, currentTitle: string) {
  renamingId.value = id
  renameDraft.value = currentTitle
  openActionMenuId.value = ''
}
function commitRename(id: string) {
  if (renameDraft.value.trim()) {
    workspaceSessionClient.rename(id, renameDraft.value)
    const target = state.sessions.find(s => s.id === id)
    if (target) target.title = renameDraft.value.trim()
  }
  renamingId.value = ''
  metaTick.value += 1
}
function handleDeleteSession() {
  const id = pendingDelete.value
  if (!id) return
  pendingDelete.value = ''
  workspaceSessionClient.markDeleted(id)
  openActionMenuId.value = ''
  if (state.sessionId === id) {
    createSession()
  }
  metaTick.value += 1
}

function closeSource(restoreFocus = true) {
  source.value = undefined
  contextOpen.value = false
  releaseOverlay(drawerOverlay)
  if (restoreFocus) void nextTick(() => {
    const target = sourceTrigger?.isConnected ? sourceTrigger : document.getElementById('main-content')
    target?.focus({ preventScroll: true })
  })
}

function onSourceKey(event: KeyboardEvent) {
  if (document.querySelector('dialog[open]')) return
  if (!event.defaultPrevented && !event.repeat && !event.isComposing && !event.altKey && !event.metaKey && !event.ctrlKey
    && !panelOpen.value && !catalogMode.value && active.value === '/workspace'
    && !(event.target instanceof HTMLElement && (event.target.isContentEditable || event.target.closest('input, textarea, select, [role="combobox"], [role="textbox"], [role="menu"]')))) {
    if (event.key === '[') { leftRailOpen.value = !leftRailOpen.value; if (isNarrow.value) rightRailOpen.value = false }
    else if (event.key === ']') { rightRailOpen.value = !rightRailOpen.value; if (isNarrow.value) leftRailOpen.value = false }
    else if (event.key === '/') {
      if (isNarrow.value) leftRailOpen.value = rightRailOpen.value = false
      void nextTick(() => document.getElementById('task-input')?.focus())
    } else return handleDrawerKey(event)
    event.preventDefault()
    return
  }
  handleDrawerKey(event)
}
function handleDrawerKey(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    if (isNarrow.value && !panelOpen.value && !openActionMenuId.value) {
      leftRailOpen.value = false
      rightRailOpen.value = false
    }
    if (openActionMenuId.value) {
      document.querySelector<HTMLElement>('.ws-more-btn[aria-expanded="true"]')?.focus({ preventScroll: true })
      openActionMenuId.value = ''
      return
    }
    if (renamingId.value) { renamingId.value = ''; return }
    if (panelOpen.value) { event.preventDefault(); closeSource(); return }
  }
  if (!panelOpen.value || event.key !== 'Tab' || !overlayMode.value || !drawer.value) return
  const controls = Array.from(drawer.value.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], [tabindex="0"]'))
  const first = controls[0]
  const last = controls.at(-1)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === drawer.value)) {
    event.preventDefault(); last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault(); first?.focus()
  }
}
window.addEventListener('keydown', onSourceKey)

const onRoute = () => {
  pendingDelete.value = ''
  openActionMenuId.value = ''
  const hadSource = panelOpen.value
  const previous = route.value
  const next = readRoute()
  runViewTransition(previous, next, () => {
    if (next !== (source.value && citationDocumentHref(source.value).slice(1))) documentCitation.value = undefined
    else documentCitation.value = source.value
    route.value = next
    applyLegacyMode(next)
    source.value = undefined
    contextOpen.value = false
    releaseOverlay(drawerOverlay)
  })
  if (hadSource) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
}
window.addEventListener('hashchange', onRoute)

onBeforeUnmount(() => {
  stopSessionRead()
  window.removeEventListener('hashchange', onRoute)
  window.removeEventListener('keydown', onSourceKey)
  window.clearTimeout(exportTimer)
  overlayQuery.removeEventListener('change', updateOverlayMode)
})

const routePath = computed(() => route.value.split('?')[0] ?? '')
const knownRoute = computed(() => {
  const path = routePath.value
  return catalogPreview.value || path === '/login'
    || path === '/workspace' || path === '/knowledge' || path === '/analytics' || path === '/service'
    || path === '/tasks' || path.startsWith('/tasks/')
    || path === '/mcp'
    || path === '/knowledge/governance' || path.startsWith('/knowledge/documents/')
    || path === '/catalog' || path === '/catalog/compare' || path === '/catalog/selection'
    || path === '/catalog/manage' || path === '/account' || path === '/orders'
    || path.startsWith('/catalog/sku/')
    || ['/admin', '/admin/accounts', '/admin/express', '/admin/users', '/admin/products', '/admin/proposals', '/admin/knowledge', '/admin/knowledge/uploads'].includes(path)
})
const active = computed(() => {
  if (routePath.value.startsWith('/knowledge/documents/')) return '/document'
  if (routePath.value === '/knowledge/governance') return '/knowledge-governance'
  if (routePath.value === '/tasks' || routePath.value.startsWith('/tasks/')) return '/tasks'
  if (routePath.value === '/mcp') return '/mcp'
  return '/workspace'
})

function applyLegacyMode(path: string) {
  const clean = path.split('?')[0] ?? ''
  if (['/knowledge', '/analytics', '/service', '/workspace'].includes(clean) && !activeRun.value && !state.inputs[session.value.id] && !serviceCases[session.value.id]) {
    session.value.mode = 'auto'
  }
}

const documentId = computed(() => route.value.split('?')[0]?.split('/')[3] ?? '')
const documentPage = computed(() => {
  const page = Number(new URLSearchParams(route.value.split('?')[1] ?? '').get('page'))
  return Number.isSafeInteger(page) && page > 0 ? page : undefined
})
const runId = computed(() => route.value.startsWith('/tasks/') ? route.value.split('/')[2] : undefined)
const missingSession = computed(() => route.value.startsWith('/sessions/') && !state.sessions.some(item => item.id === route.value.split('/')[2]))

watch(route, value => { if (value.startsWith('/sessions/')) { const id = value.split('/')[2]; if (state.sessions.some(item => item.id === id)) state.sessionId = id! } }, { immediate: true })
watch(route, (value, _, cleanup) => {
  if (!value.startsWith('/workspace?')) return
  const id = new URLSearchParams(value.split('?')[1]).get('session')
  if (!id) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  void openSearchSession(id, controller.signal)
}, { immediate: true })
watch(route, async value => {
  if (new URLSearchParams(value.split('?')[1] ?? '').get('focus') !== 'prompt') return
  for (let attempt = 0; attempt < 12; attempt += 1) {
    await nextTick()
    const input = document.getElementById('task-input')
    if (input instanceof HTMLElement) { input.focus({ preventScroll: true }); return }
    await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
  }
})

onMounted(() => {
  if (!window.location.hash) window.location.hash = catalogEnabled ? catalogRoute : '/workspace'
  if (!catalogMode.value) void restoreSession().then(() => applyLegacyMode(route.value))
})

watch(() => state.sessionId, id => {
  workspaceSessionClient.touch(id)
  if (!catalogMode.value) void restoreSession(id)
})
watch(catalogMode, (value, previous) => {
  if (value) { source.value = undefined; contextOpen.value = false }
  else if (previous) void restoreSession()
})
watch(() => state.sessionId, () => {
  const hadPanel = panelOpen.value
  source.value = undefined
  contextOpen.value = false
  releaseOverlay(drawerOverlay)
  if (hadPanel) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
})

function showSource(citation: Citation, run?: Run, message?: Message) {
  if (run?.readDenied || run?.displayFrozen) return
  sourceRun.value = run
  sourceMessage.value = message
  if (active.value === '/workspace') {
    inspectorCitation.value = citation
    setRightOpen(true)
    return
  }
  if (document.activeElement instanceof HTMLElement && !drawer.value?.contains(document.activeElement)) sourceTrigger = document.activeElement
  claimOverlay(drawerOverlay, () => closeSource(false))
  contextOpen.value = false
  source.value = citation
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
}

function showContext() {
  if (document.activeElement instanceof HTMLElement && !drawer.value?.contains(document.activeElement)) sourceTrigger = document.activeElement
  claimOverlay(drawerOverlay, () => closeSource(false))
  source.value = undefined
  contextOpen.value = true
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
}
</script>

<template>
  <LazyMotion :features="domAnimation">
    <section v-if="!knownRoute" class="page-view empty-state route-not-found" role="status">
      <h1>页面不存在</h1>
      <p>未找到路由“{{ routePath }}”。请返回工作台或检查访问地址。</p>
      <div class="empty-state-actions">
        <a class="button secondary" href="#/workspace">返回工作台</a>
        <a class="button secondary" href="javascript:history.back()">返回上一页</a>
      </div>
    </section>
    <section v-else-if="catalogMode && !catalogEnabled && !adminMode && !['/orders', '/account'].includes(route.split('?')[0]!)" class="page-view empty-state" role="status">
      <h1>商品选型入口暂未开放</h1>
      <p>本机选型记录和已有任务未被删除。请返回工作台读取已有任务。</p>
      <a class="button secondary" href="#/workspace">返回工作台</a>
    </section>
    <AsyncPage v-else-if="catalogPreview" key="catalog-preview" :loader="pages.catalogPreview" />
    <AsyncPage v-else-if="knowledgeAdminMode" key="knowledge-admin" :loader="pages.knowledgeAdmin" :hash-route="route" />
    <AsyncPage v-else-if="catalogMode" key="catalog" :loader="pages.catalog" :hash-route="route" />
    <AppShell v-else variant="workbench" :class="{ 'reference-docked': panelOpen && !overlayMode }" :content-inert="panelOpen && overlayMode">
      <template #header-actions>
        <button
          v-if="active === '/workspace' && serviceCases[session.id]"
          class="button secondary context-trigger"
          :aria-expanded="contextOpen"
          aria-controls="service-context-panel"
          @click="showContext"
        >
          服务上下文
        </button>
      </template>

      <main id="main-content" tabindex="-1">
        <section v-if="active === '/workspace'" :class="['ws-shell', { 'is-resizing': isResizing }]">
          <!-- Narrow Screen Backdrop -->
          <div
            v-if="isNarrow && (leftRailOpen || rightRailOpen)"
            class="ws-scrim"
            @click="setLeftOpen(false); setRightOpen(false)"
          ></div>

          <!-- Left Resizable & Collapsible Session Rail -->
          <WorkspaceSessionRail
            :groups="sessionGroups"
            :active-id="state.sessionId"
            :open="leftRailOpen"
            :is-narrow="isNarrow"
            :width="leftWidth"
            :is-resizing="isResizing"
            :search="sessionSearch"
            :open-action-menu-id="openActionMenuId"
            :renaming-id="renamingId"
            :rename-draft="renameDraft"
            @create="createSession(); if (isNarrow) setLeftOpen(false)"
            @select="selectSession($event); if (isNarrow) setLeftOpen(false)"
            @collapse="setLeftOpen(false)"
            @update:search="sessionSearch = $event"
            @update:open-action-menu-id="openActionMenuId = $event"
            @update:rename-draft="renameDraft = $event"
            @toggle-pin="handleTogglePin"
            @start-rename="startRename"
            @commit-rename="commitRename"
            @cancel-rename="renamingId = ''"
            @request-delete="pendingDelete = $event"
            @open-mcp-import="openMcpImport"
          />

          <!-- Left Drag Resizer -->
          <div
            v-if="!isNarrow && leftRailOpen"
            class="ws-splitter"
            role="separator"
            aria-orientation="vertical"
            aria-label="调整会话栏宽度"
            :aria-valuemin="LEFT_RAIL.min"
            :aria-valuemax="LEFT_RAIL.max"
            :aria-valuenow="leftWidth"
            tabindex="0"
            @pointerdown="startDrag('left', $event)"
            @dblclick="resetWidth('left')"
            @keydown.left.prevent="nudgeWidth('left', -16)"
            @keydown.right.prevent="nudgeWidth('left', 16)"
          >
            <span class="ws-splitter-pill"></span>
          </div>

          <!-- Edge Reopen Tab (Left) -->
          <button
            v-if="!isNarrow && !leftRailOpen"
            type="button"
            class="ws-edge-reopen is-left"
            title="展开会话栏 ["
            aria-label="展开会话栏"
            @click="setLeftOpen(true)"
          >
            <Icon name="chevron-right" :size="14" />
          </button>

          <!-- Center Conversation Stage -->
          <section class="ws-chat-stage" aria-label="AI 统一工作台">
            <div class="stage-subbar">
              <div class="stage-subbar-left">
                <button type="button" class="ws-btn ws-btn-sm ws-btn-ghost" title="切换会话栏 [" @click="toggleLeft">
                  ☰
                </button>
                <strong class="stage-title">{{ currentSessionDisplayTitle }}</strong>
                <span class="ws-badge info">{{ modeLabels[session.mode] }}</span>
              </div>
              <div class="stage-subbar-right">
                <div class="ws-view-seg" role="group" aria-label="AI 输出展示密度">
                  <button type="button" :class="{ active: outputView === 'structured' }" @click="outputView = 'structured'">标准</button>
                  <button type="button" :class="{ active: outputView === 'compact' }" @click="outputView = 'compact'">紧凑</button>
                  <button type="button" :class="{ active: outputView === 'deep' }" @click="outputView = 'deep'">深度</button>
                </div>
                <span
                  class="ws-token-pill mono"
                  :class="`is-${workspaceTokenBudget.level}`"
                  :title="`上下文容量：${workspaceTokenBudget.totalTokens.toLocaleString('en-US')} / 36,000 tokens`"
                >
                  {{ formatTokenCount(workspaceTokenBudget.totalTokens) }} / 36K
                </span>
                <button
                  v-if="session.messages.length"
                  type="button"
                  class="ws-btn ws-btn-sm"
                  @click="exportSessionMarkdown"
                >
                  {{ exportCopied ? '已复制' : '导出' }}
                </button>
                <button type="button" class="ws-btn ws-btn-sm" title="切换检查器 ]" @click="toggleRight">
                  {{ rightRailOpen ? '收起检查器' : '展开检查器' }}
                </button>
              </div>
            </div>

            <div class="ws-stage-body">
              <section v-if="missingSession" class="page-view empty-state">
                <h1>当前浏览器没有这段会话的恢复引用</h1>
                <p>这里只恢复本浏览器保存的会话引用，不会自动加载全部服务端历史记录。</p>
                <button class="button secondary" @click="navigate('/workspace')">返回工作台</button>
              </section>
              <section v-else-if="sessionRecovery[state.sessionId]?.status === 'loading'" class="page-view empty-state" role="status">
                <h1>正在读取服务端会话</h1>
                <p>仅恢复消息、任务和当前交互，不会重新提交任务。</p>
              </section>
              <section v-else-if="sessionRecovery[state.sessionId]?.status === 'error'" class="page-view empty-state" role="status">
                <h1>会话状态待核对</h1>
                <p>{{ sessionRecovery[state.sessionId]?.message }}</p>
                <button class="button secondary" @click="restoreSession(state.sessionId, true)">重新读取状态</button>
                <button class="button secondary" @click="createSession()">新建独立会话</button>
              </section>
              <AsyncPage
                v-else
                key="unified-chat"
                :loader="pages.chat"
                :output-view="outputView"
                :locate-citation-target="locateCitationTarget"
                :selected-citation-id="inspectorCitation?.id ?? source?.id"
                :selected-citation-key="inspectorCitation ? citationKey(inspectorCitation) : (source ? citationKey(source) : undefined)"
                @citation="showSource"
                @preview="openEvidencePreview"
                @open-mcp-import="openMcpImport"
              />
            </div>
          </section>

          <!-- Edge Reopen Tab (Right) -->
          <button
            v-if="!isNarrow && !rightRailOpen"
            type="button"
            class="ws-edge-reopen is-right"
            title="展开检查器 ]"
            aria-label="展开检查器"
            @click="setRightOpen(true)"
          >
            <Icon name="arrow-left" :size="14" />
          </button>

          <!-- Right Drag Resizer -->
          <div
            v-if="!isNarrow && rightRailOpen"
            class="ws-splitter"
            role="separator"
            aria-orientation="vertical"
            aria-label="调整检查器宽度"
            :aria-valuemin="RIGHT_RAIL.min"
            :aria-valuemax="RIGHT_RAIL.max"
            :aria-valuenow="rightWidth"
            tabindex="0"
            @pointerdown="startDrag('right', $event)"
            @dblclick="resetWidth('right')"
            @keydown.left.prevent="nudgeWidth('right', -16)"
            @keydown.right.prevent="nudgeWidth('right', 16)"
          >
            <span class="ws-splitter-pill"></span>
          </div>

          <!-- Right Resizable & Collapsible Inspector Studio -->
          <div
            :inert="!rightRailOpen"
            :class="['ws-right-wrap', { 'is-collapsed': !rightRailOpen, 'is-floating': isNarrow, 'is-resizing': isResizing }]"
            :style="isNarrow ? undefined : { width: rightRailOpen ? `${rightWidth}px` : '0px' }"
          >
            <WorkbenchContextPanel
              v-if="rightRailOpen"
              id="workbench-context-panel"
              :selected-citation="inspectorCitation"
              :selected-citation-query="inspectorCitationQuery"
              :session-citations="sessionCitations"
              :token-budget="workspaceTokenBudget"
              @select-citation="handleInspectorSelectCitation"
              @preview="openEvidencePreview"
              @open-mcp-import="openMcpImport"
              @collapse="setRightOpen(false)"
            />
          </div>
        </section>

        <AsyncPage v-else-if="active === '/mcp'" key="mcp" :loader="pages.mcp" />
        <AsyncPage v-else-if="active === '/document'" key="document" :loader="pages.document" :document-id="documentId" :page="documentPage" :citation="documentCitation" />
        <AsyncPage
          v-else-if="active === '/knowledge-governance'"
          key="knowledge-governance"
          :loader="pages.knowledge"
          :selected-citation-id="source?.id"
          :selected-citation-key="source ? citationKey(source) : undefined"
          @citation="showSource"
        />
        <AsyncPage
          v-else-if="active === '/tasks'"
          key="tasks"
          :loader="pages.tasks"
          :run-id="runId"
          :selected-citation-id="source?.id"
          :selected-citation-key="source ? citationKey(source) : undefined"
          @citation="showSource"
        />
      </main>

      <template #reference>
        <Transition name="reference">
          <div v-if="panelOpen" :class="['reference-layer', { 'drawer-overlay': overlayMode }]" @click.self="closeSource()">
            <aside
              id="source-preview"
              ref="drawer"
              class="source-drawer"
              :role="overlayMode ? 'dialog' : 'complementary'"
              :aria-modal="overlayMode ? true : undefined"
              :aria-labelledby="source ? 'source-title' : 'context-title'"
              tabindex="-1"
            >
              <template v-if="source">
                <div class="drawer-heading">
                  <span class="eyebrow plain">{{ isArchivedDocumentId(source.documentId) ? '已归档文档引用' : '引用来源' }}</span>
                  <button class="quiet" aria-label="关闭来源" @click="closeSource()"><Icon name="x" /></button>
                </div>
                <CitationPager :blocks="sourceBlocks" :current="source" @select="stepSource" />
                <div class="source-body">
                  <span class="file-icon"><Icon name="book-open" :size="24" /></span>
                  <h2 id="source-title">{{ source.title }}</h2>
                  <p class="source-section">{{ source.section }}</p>
                  <mark class="source-pages">{{ citationPages(source) }}</mark>
                  <p v-if="source.rerankRank || source.rerankScore !== undefined || source.retrievalChannel" class="source-rerank-meta">
                    <span v-if="source.rerankRank" class="badge subtle">#{{ source.rerankRank }}</span>
                    <span v-if="source.rerankScore !== undefined" class="badge info">相关度 {{ Math.round(Math.max(0, Math.min(1, source.rerankScore)) * 100) }}%</span>
                    <span v-if="source.retrievalChannel" class="badge subtle">{{ source.retrievalChannel }}</span>
                  </p>
                  <p class="source-revision">{{ source.revisionId ? '已关联处理版本' : '未提供处理版本' }}</p>
                  <blockquote>{{ source.text }}</blockquote>
                  <button
                    v-if="source.skuId"
                    type="button"
                    class="button primary"
                    @click="openEvidencePreview(source)"
                  >
                    {{ source.hasBbox ? '打开原件页图与框选高亮 ↗' : '打开原件页图预览 ↗' }}
                  </button>
                  <a class="button secondary" :href="citationDocumentHref(source)">
                    查看文档登记信息 <Icon name="chevron-right" :size="16" />
                  </a>
                  <OriginalAccess :key="`${citationKey(source)}:${source.originRunId ?? ''}`" :citation="source" />
                </div>
              </template>
              <template v-else>
                <div class="drawer-heading">
                  <h2 id="context-title">服务上下文</h2>
                  <button class="quiet" aria-label="关闭服务上下文" @click="closeSource()"><Icon name="x" /></button>
                </div>
                <ServiceContextPanel
                  id="service-context-panel"
                  :snapshot="currentServiceContext"
                  :busy="!!activeRun || sessionRecovery[session.id]?.status === 'loading'"
                  @citation="showSource"
                @preview="openEvidencePreview"
                  @refresh="restoreSession(session.id, true)"
                />
              </template>
            </aside>
          </div>
        </Transition>
      </template>
    </AppShell>
    <EvidencePreviewModal
      v-if="chatPreview.open"
      :open="chatPreview.open"
      :sku-id="chatPreview.skuId"
      :spec="chatPreview.spec"
      :all-specs="chatPreview.allSpecs"
      @close="chatPreview.open = false"
      @select-spec="selectPreviewSpec"
      @consult-manual="chatPreview.open = false"
    />
    <ImportDialog
      v-if="mcpImportOpen"
      v-model:draft="mcpImportDraft"
      v-model:auto-sync="mcpAutoSync"
      :open="mcpImportOpen"
      :busy="mcpImportBusy"
      :error="mcpImportError"
      :notice="mcpImportNotice"
      @sample="fillMcpSample"
      @submit="submitMcpImport"
      @close="mcpImportOpen = false"
    />
    <MotionModal :open="!!pendingDelete" labelled-by="delete-heading" @close="pendingDelete = ''">
      <section class="confirm-panel">
        <h2 id="delete-heading">删除会话？</h2>
        <p>这条会话将从历史列表移除。</p>
        <div class="inline-actions">
          <button type="button" class="button secondary" autofocus @click="pendingDelete = ''">取消</button>
          <button type="button" class="button danger-action" @click="handleDeleteSession">删除会话</button>
        </div>
      </section>
    </MotionModal>
    <div
      :class="['toast-stack', { 'toast-workspace': catalogMode, 'toast-reference': !catalogMode && panelOpen && !overlayMode }]"
      role="status"
      aria-live="polite"
    >
      <AnimatePresence>
        <m.div
          v-for="item in state.notices"
          :key="item.id"
          layout
          :initial="{ opacity: 0, y: 14, scale: 0.96 }"
          :animate="{ opacity: 1, y: 0, scale: 1 }"
          :exit="{ opacity: 0, y: 8, scale: 0.96 }"
          :transition="motionSprings.snappy"
          class="toast-item"
        >
          <span class="toast-text">{{ item.text }}</span>
          <button type="button" class="toast-close" aria-label="关闭通知" @click="dismissNotice(item.id)">×</button>
        </m.div>
      </AnimatePresence>
    </div>
  </LazyMotion>
</template>

<style scoped>
.source-pages { background: var(--color-selected); color: var(--color-primary); }
.ws-shell {
  position: relative;
  display: flex;
  height: calc(100dvh - 58px);
  width: 100%;
  overflow: hidden;
  background: var(--color-surface-subtle);
}
.ws-scrim {
  position: absolute;
  inset: 0;
  z-index: 25;
  background: var(--color-scrim);
  backdrop-filter: blur(4px);
}

/* Left Session Rail */
.ws-session-rail {
  width: 260px;
  flex-shrink: 0;
  background: var(--color-surface);
  border-right: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  overflow: hidden;

}
.ws-session-rail.is-collapsed {
  width: 0;
  border-right: 0;
}
.ws-session-rail.is-floating.is-collapsed {
  transform: translateX(-100%);
  opacity: 0;
}
.ws-session-rail.is-floating {
  width: min(260px, 88vw);
  transition: transform var(--duration-panel) var(--ease-panel), opacity var(--duration-micro);
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 30;
  box-shadow: 0 12px 28px -6px color-mix(in srgb, var(--color-shadow) 16%, transparent);
}
.ws-rail-head {
  padding: 12px 12px 10px;
  display: grid;
  gap: 10px;
  border-bottom: 1px solid var(--color-border);
}
.ws-search-box {
  display: flex;
  align-items: center;
  height: 32px;
  padding: 0 9px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  transition: border-color 150ms ease, box-shadow 150ms ease, background-color 150ms ease;
}
.ws-search-box:focus-within {
  background: var(--color-surface);
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.ws-search-box input {
  width: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 12.5px;
  color: var(--color-text);
}

.ws-rail-list {
  flex: 1;
  overflow-y: auto;
  padding: 10px 8px;
  display: grid;
  gap: 12px;
  align-content: start;
}
.ws-rail-group { display: grid; gap: 2px; }
.ws-rail-group-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--color-secondary);
  padding: 0 8px 4px;
}
.ws-session-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 4px;
  border-radius: 8px;
  border: 1px solid transparent;
  transition: background-color 120ms ease;
}
.ws-session-row:hover { background: var(--color-surface-subtle); }
.ws-session-row.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
}
.ws-session-btn {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 8px;
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12.5px;
  text-align: left;
  cursor: pointer;
}
.ws-session-row.is-active .ws-session-btn {
  color: var(--color-primary-hover);
  font-weight: 600;
}
.ws-session-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ws-pin-tag {
  font-size: 10px;
  color: var(--color-primary);
  flex-shrink: 0;
}
.ws-session-menu-wrap { position: relative; flex-shrink: 0; }
.ws-more-btn {
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-secondary);
  cursor: pointer;
  opacity: 0;
}
.ws-session-row:hover .ws-more-btn,
.ws-session-row.is-active .ws-more-btn,
.ws-more-btn:focus-visible { opacity: 1; }
.ws-more-btn:hover { background: var(--color-border); color: var(--color-text); }
.ws-session-menu-wrap :deep(.ws-action-popover) {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  z-index: 40;
  min-width: 112px;
  padding: 4px;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  box-shadow: 0 10px 24px -6px color-mix(in srgb, var(--color-shadow) 14%, transparent);
  display: grid;
  gap: 2px;
}
.ws-action-popover button {
  padding: 6px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--color-text);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.ws-action-popover button:hover { background: var(--color-surface-subtle); }
.ws-action-popover button.is-danger { color: var(--color-danger); }
.ws-action-popover button.is-danger:hover { background: var(--color-danger-bg); }
.ws-rename-box { width: 100%; }
.ws-empty-hint { padding: 16px; font-size: 12px; color: var(--color-secondary); text-align: center; margin: 0; }

/* Center Stage */
.ws-chat-stage {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.stage-subbar {
  height: 48px;
  min-height: 48px;
  flex-shrink: 0;
  padding: 0 16px;
  background: var(--color-surface);
  border-bottom: 1px solid var(--color-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: nowrap;
}
.stage-subbar-left,
.stage-subbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: nowrap;
}
.stage-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ws-context-count {
  font-size: 11.5px;
  color: var(--color-secondary);
  white-space: nowrap;
  flex-shrink: 0;
}
.ws-stage-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* Right Rail Wrapper */
.ws-right-wrap {
  flex-shrink: 0;
  height: 100%;
  overflow: hidden;
  transition: width 220ms var(--ease-panel);
}
.ws-right-wrap.is-resizing {
  transition: none;
}
.ws-right-wrap.is-collapsed {
  width: 0;
}
.ws-right-wrap.is-floating.is-collapsed {
  transform: translateX(100%);
  opacity: 0;
  pointer-events: none;
}
.ws-right-wrap.is-floating {
  width: min(380px, 94vw);
  transition: transform var(--duration-panel) var(--ease-panel), opacity var(--duration-micro);
  position: absolute;
  top: 0;
  bottom: 0;
  right: 0;
  z-index: 30;
  box-shadow: -8px 0 24px color-mix(in srgb, var(--color-shadow) 14%, transparent);
}
.ws-splitter {
  position: relative;
  width: 6px;
  flex-shrink: 0;
  cursor: col-resize;
  background: transparent;
  display: grid;
  place-items: center;
  z-index: 18;
  touch-action: none;
  margin: 0 -3px;
}
.ws-splitter-pill {
  width: 2px;
  height: 36px;
  border-radius: 999px;
  background: transparent;
  transition: background-color 140ms ease, width 140ms ease, height 140ms ease;
}
.ws-splitter:hover .ws-splitter-pill,
.ws-splitter:focus-visible .ws-splitter-pill,
.ws-shell.is-resizing .ws-splitter-pill {
  width: 3px;
  height: 52px;
  background: var(--color-primary);
}
.ws-edge-reopen {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 16;
  width: 18px;
  height: 46px;
  border: 1px solid var(--color-border-strong);
  background: color-mix(in srgb, var(--color-surface) 92%, transparent);
  backdrop-filter: blur(8px);
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  cursor: pointer;
  box-shadow: var(--shadow-card);
  transition: width 140ms ease, color 140ms ease, border-color 140ms ease, background-color 140ms ease;
}
.ws-edge-reopen.is-left { left: 0; border-left: 0; border-radius: 0 8px 8px 0; }
.ws-edge-reopen.is-right { right: 0; border-right: 0; border-radius: 8px 0 0 8px; }
.ws-edge-reopen:hover {
  width: 24px;
  color: var(--color-primary);
  border-color: var(--color-primary-border);
  background: var(--color-selected);
}
.ws-view-seg {
  display: inline-flex;
  padding: 2px;
  gap: 2px;
  border-radius: 7px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.ws-view-seg button {
  padding: 2px 7px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--color-secondary);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
}
.ws-view-seg button.active {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 8%, transparent);
}
.ws-token-pill {
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-muted);
  font-size: 11px;
  white-space: nowrap;
}
.ws-token-pill.is-warn { color: var(--color-warning); border-color: var(--color-warning-border); background: var(--color-warning-bg); }
.ws-token-pill.is-critical,
.ws-token-pill.is-exceeded { color: var(--color-danger); border-color: var(--color-danger-border); background: var(--color-danger-bg); }

/* Buttons & Badges */
.ws-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
}
.ws-btn:hover { background: var(--color-surface-subtle); border-color: var(--color-secondary); }
.ws-btn-primary { background: var(--color-primary); border-color: var(--color-primary); color: var(--color-on-primary); font-weight: 600; }
.ws-btn-primary:hover { background: var(--color-primary-hover); border-color: var(--color-primary-hover); }
.ws-btn-full { width: 100%; }
.ws-btn-sm { height: 28px; padding: 0 9px; font-size: 12px; }
.ws-btn-ghost { border-color: transparent; background: transparent; color: var(--color-secondary); }
.ws-btn-ghost:hover { background: var(--color-surface-subtle); border-color: transparent; color: var(--color-text); }

.ws-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}
.ws-badge.info { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }

@media (max-width: 768px) {
  .reference-layer.drawer-overlay {
    align-items: flex-end;
    justify-content: stretch;
    overscroll-behavior: contain;
  }
  .reference-layer.drawer-overlay .source-drawer {
    width: 100%;
    max-width: 100%;
    max-height: 86dvh;
    border-radius: 16px 16px 0 0;
    border-left: 0;
    border-top: 1px solid var(--color-border);
    padding-bottom: calc(16px + env(safe-area-inset-bottom));
    overscroll-behavior: contain;
    -webkit-overflow-scrolling: touch;
  }
  .reference-layer.drawer-overlay .source-drawer::before {
    content: '';
    display: block;
    width: 38px;
    height: 4px;
    border-radius: 999px;
    background: var(--color-border-strong);
    margin: 8px auto 4px;
    flex-shrink: 0;
  }
  .ws-right-wrap.is-floating {
    position: fixed;
    inset: auto 0 0 0;
    width: 100%;
    height: min(82dvh, 620px);
    border-radius: 16px 16px 0 0;
    border-top: 1px solid var(--color-border);
    background: var(--color-surface);
    padding-bottom: env(safe-area-inset-bottom);
    overscroll-behavior: contain;
    z-index: 60;
    box-shadow: 0 -10px 28px color-mix(in srgb, var(--color-shadow) 18%, transparent);
  }
  .ws-right-wrap.is-floating.is-collapsed {
    transform: translateY(105%);
    opacity: 0;
    pointer-events: none;
  }
}
</style>
