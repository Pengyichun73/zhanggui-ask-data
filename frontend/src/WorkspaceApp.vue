<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { AnimatePresence, domAnimation, LazyMotion, m } from 'motion-v'
import CitationPager from './components/CitationPager.vue'
import type { Citation, Message, Run } from './types'
import VisualEvidenceViewer from './components/workspace/VisualEvidenceViewer.vue'
import { loadSessionDrafts, dismissNotice, openServerSession, serverSessionId, sessionPath, forgetServerSession, sessionRevision, notify, activeRun, copy, createSession, currentServiceContext, modeLabels, navigate, restoreSession, selectSession, serviceCases, session, sessionRecovery, state, stopSessionRead } from './platform'
import { motionSprings, prefersReducedMotion } from './services/motion'
import { isArchivedDocumentId } from './services/knowledge'
import { citationDocumentHref, citationKey, citationPages } from './services/citations'
import { runViewTransition, skipActiveTransition } from './services/view-transition'
import { provideNavigationAccess } from './composables/useNavigationAccess'
import { useSessionHistory } from './composables/useSessionHistory'
import { PlatformApiError, type SessionSummary, type SessionDetail } from './services/api'
import { legacyCandidates, legacySessionId, sessionIdentifier } from './services/session-references'
import { accessSignal, captureAccess, isCurrentAccess } from './services/access-context'
import { loginCheck } from './services/auth'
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
loadSessionDrafts()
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
let contextCitationTrigger: HTMLElement | undefined
const drawerOverlay = Symbol('source-drawer')
const updateOverlayMode = () => { overlayMode.value = overlayQuery.matches }
overlayQuery.addEventListener('change', updateOverlayMode)

// 3-Pane Resizable Workspace Rails
const {
  shell: workspaceShell,
  rightFloating,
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
const leftTrigger = ref<HTMLButtonElement>()
const rightTrigger = ref<HTMLButtonElement>()
const missingSession = computed(() => locating.value || !!locationNotice.value || choices.value.length > 0)
const inspectorVisible = computed(() => rightRailOpen.value && !missingSession.value && !panelOpen.value)
const floatingRail = computed(() => {
  if (!workspaceShell.value || panelOpen.value) return
  if (isNarrow.value && leftRailOpen.value) return 'left'
  if (rightFloating.value && inspectorVisible.value) return 'right'
})
let railTrigger: HTMLElement | undefined
function closeFloatingRail() {
  if (floatingRail.value === 'left') setLeftOpen(false)
  else if (floatingRail.value === 'right') setRightOpen(false)
}
function focusComposer() {
  closeFloatingRail()
  void nextTick(() => document.getElementById('task-input')?.focus({ preventScroll: true }))
}
watch(floatingRail, (side, previous) => {
  if (side && !previous && document.activeElement instanceof HTMLElement) railTrigger = document.activeElement
  void nextTick(() => {
    const shell = workspaceShell.value
    if (!shell || floatingRail.value !== side || panelOpen.value) return
    if (side) {
      const selector = side === 'left' ? '.ws-session-rail .ws-rail-icon-btn' : '#workbench-context-panel .inspector-tab[aria-selected="true"]'
      shell.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true })
    } else if (previous) {
      const trigger = railTrigger
      railTrigger = undefined
      if (document.activeElement?.id === 'task-input') return
      const fallback = previous === 'left' ? leftTrigger.value : rightTrigger.value
      const target = trigger && shell.contains(trigger) && !trigger.closest('[inert]') ? trigger : fallback
      ;(target ?? document.getElementById('main-content'))?.focus({ preventScroll: true })
    }
  })
})
const sessionSearch = ref('')
const legacyId = computed(() => legacySessionId(route.value))
const inWorkspace = computed(() => /^\/(workspace|service|analytics|knowledge)(?:\?|$)/.test(route.value)
  || !!legacyId.value)
const historyRead = useSessionHistory(sessionSearch, inWorkspace)
const historyItems = historyRead.items
const locationNotice = ref('')
const choices = ref<SessionDetail[]>([])
const locating = ref(false)
const retryLocation = ref(0)
const modifying = ref(false)
const changeError = ref('')
const editTarget = ref<SessionSummary>()
const actionNames: Record<string, string> = { wait: '等待结束', cancel: '请求取消', continue: '继续补充', abandon: '放弃补充', close_case: '结束客服问题' }
const blockingRuns = ref<{run_id: string; status: string; actions: string[]}[]>([])
const historyKey = (id: string) => 'server:' + id
const selectedHistory = computed(() => {
  const id = serverSessionId(state.sessionId)
  return id ? historyKey(id) : state.sessionId
})
const historyEntry = (key: string) => historyItems.value.find(item => historyKey(item.session_id) === key)
watch(() => sessionRevision.value, () => { void historyRead.load() })
const openActionMenuId = ref('')
watch(leftRailOpen, open => {
  if (!open) openActionMenuId.value = ''
})
const menuTarget = ref<SessionSummary>()
function openActions(key: string) {
  if (modifying.value) return
  menuTarget.value = historyEntry(key)
  openActionMenuId.value = key
}
function actionTarget(key: string) {
  return menuTarget.value && historyKey(menuTarget.value.session_id) === key ? menuTarget.value : historyEntry(key)
}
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
  const exporting = state.sessionId
  const copied = await copy(lines.join('\n').trim())
  if (disposed || exporting !== state.sessionId) return
  exportCopied.value = copied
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
  skipActiveTransition()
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
  const remote = historyItems.value.map(item => ({
    id: historyKey(item.session_id), title: item.title, pinned: item.is_pinned, mode: item.mode,
    updatedAt: Date.parse(item.updated_at), remote: true,
  }))
  const term = sessionSearch.value.trim().toLowerCase()
  const local = state.sessions.filter(item => !serverSessionId(item.id) && !historyRead.pinned.value
    && (item.draft || item.attachments.length || item.messages.length || item.id === state.sessionId)
    && (!term || item.title.toLowerCase().includes(term))).map(item => ({
      id: item.id, title: item.title, mode: item.mode, pinned: false, updatedAt: 0, remote: false,
      messageCount: item.messages.length, tokenCount: estimateSessionTokenBudget(item).historyTokens,
    }))
  return [
    { label: '已置顶', items: remote.filter(item => item.pinned) },
    { label: '历史会话', items: remote.filter(item => !item.pinned) },
    { label: '本机草稿与演示', items: local },
  ].filter(group => group.items.length > 0)
})
const currentSessionDisplayTitle = computed(() =>
  historyEntry(selectedHistory.value)?.title ?? session.value.title)
function openHistory(key: string) {
  const entry = historyEntry(key)
  if (entry) {
    const path = sessionPath(entry.session_id)
    if (path === route.value) retryLocation.value++
    else navigate(path)
  } else selectSession(key)
  if (isNarrow.value) setLeftOpen(false)
}

const sourceRun = ref<Run>()
const documentCitation = ref<Citation>()
const sourceMessage = ref<Message>()
const previewCitation = ref<Citation>()
function clearPreview() { previewCitation.value = undefined }
watch([route, () => state.sessionId], clearPreview, { flush: 'sync' })
function openEvidencePreview(citation: Citation) {
  if (!citation.originRunId || !citation.revisionId) {
    notify('缺少原任务或修订，无法定位此次引用。')
    return
  }
  showSource(citation)
  previewCitation.value = citation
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

function handleTogglePin(key: string) {
  const target = actionTarget(key)
  openActionMenuId.value = ''
  if (target) void changeSession(target, { is_pinned: !target.is_pinned })
}
function startRename(key: string, title: string) {
  editTarget.value = actionTarget(key)
  if (!editTarget.value) return
  changeError.value = ''
  renamingId.value = key
  renameDraft.value = editTarget.value.title ?? title
  openActionMenuId.value = ''
}
function commitRename(key: string) {
  if (!editTarget.value || renamingId.value !== key || modifying.value) return
  const title = renameDraft.value.trim()
  if (!title) { changeError.value = '请填写会话标题。'; return }
  if (title === editTarget.value.title) { renamingId.value = ''; return }
  void changeSession(editTarget.value, { title })
}
function confirmDelete(key: string) {
  editTarget.value = actionTarget(key)
  if (!editTarget.value) return
  changeError.value = ''
  blockingRuns.value = []
  openActionMenuId.value = ''
  pendingDelete.value = key
}
async function changeSession(target: SessionSummary, change?: {title: string} | {is_pinned: boolean}) {
  if (modifying.value) return
  modifying.value = true
  changeError.value = ''
  const id = target.session_id
  const epoch = captureAccess()
  const currentScope = () => isCurrentAccess(epoch) && !disposed
  const removeInvisible = () => {
    forgetServerSession(id)
    pendingDelete.value = renamingId.value = ''
    notify('记录不存在或当前账号不可访问。')
  }
  try {
    if (change) {
      const updated = await historyRead.api.updateSession(id, change, target.version)
      if (!currentScope()) return
      if (updated.session_id !== id || !Number.isInteger(updated.version)) throw new Error('未收到会话更新回执。')
      const local = state.sessions.find(item => serverSessionId(item.id) === id)
      if (local) local.title = updated.title
      renamingId.value = ''
    } else {
      await historyRead.api.deleteSession(id, target.version)
      if (!currentScope()) return
      pendingDelete.value = ''
      forgetServerSession(id)
      closeSource(false)
      notify('会话和关联任务已从历史隐藏。')
    }
    window.dispatchEvent(new Event('zhanggui:history-changed'))
  } catch (failure) {
    if (!currentScope()) return
    if (failure instanceof PlatformApiError && [403, 404].includes(failure.status)) {
      removeInvisible()
    } else if (failure instanceof PlatformApiError && failure.code === 'SESSION_BUSY') {
      const rows = (failure.details as { blocking_runs?: typeof blockingRuns.value } | undefined)?.blocking_runs
      blockingRuns.value = Array.isArray(rows) ? rows.filter(row => row && typeof row.run_id === 'string'
        && Array.isArray(row.actions)) : []
      changeError.value = '请先处理未结束的任务，再重新发起删除。'
    } else if (failure instanceof PlatformApiError && failure.status === 422) {
      changeError.value = failure.message
      if (!change || !('title' in change)) { pendingDelete.value = ''; notify(failure.message) }
    } else {
      let current: SessionDetail
      try {
        current = await historyRead.api.getSession(id)
      } catch (reason) {
        if (!currentScope()) return
        if (reason instanceof PlatformApiError && [403, 404].includes(reason.status)) removeInvisible()
        else {
          pendingDelete.value = ''
          changeError.value = '尚未确认操作结果，请重新读取历史。'
          notify(changeError.value)
        }
        return
      }
      if (!currentScope() || current.session_id !== id) return
      if (change && 'title' in change) {
        editTarget.value = { ...target, version: current.version, title: current.title ?? target.title }
        changeError.value = '目前标题为“' + (current.title ?? '未知') + '”。已保留你的修改，请核对后再保存。'
      } else {
        pendingDelete.value = ''
        if (change) notify('当前状态为' + (current.is_pinned ? '已置顶' : '未置顶') +
          '，原操作为' + (change.is_pinned ? '置顶' : '取消置顶') + '。请核对后再决定。')
        else notify('会话仍可读取，请核对最新版本后重新确认删除。')
      }
    }
  } finally {
    if (currentScope()) {
      modifying.value = false
      if (!renamingId.value && !blockingRuns.value.length) void historyRead.load()
    }
  }
}

let disposed = false
function reviewBlockers() {
  const target = editTarget.value
  pendingDelete.value = ''
  blockingRuns.value = []
  if (target) openHistory(historyKey(target.session_id))
  void historyRead.load()
}

function closeSource(restoreFocus = true) {
  if (restoreFocus && contextOpen.value && source.value) {
    source.value = undefined
    const trigger = contextCitationTrigger
    contextCitationTrigger = undefined
    void nextTick(() => {
      if (!contextOpen.value || source.value) return
      const target = trigger?.isConnected ? trigger : drawer.value?.querySelector('button')
      target?.focus({ preventScroll: true })
    })
    return
  }
  contextCitationTrigger = undefined
  source.value = undefined
  contextOpen.value = false
  releaseOverlay(drawerOverlay)
  if (restoreFocus) void nextTick(() => {
    const target = sourceTrigger?.isConnected ? sourceTrigger : document.getElementById('main-content')
    target?.focus({ preventScroll: true })
  })
}

function onSourceKey(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || document.querySelector('dialog[open]')) return
  if (!event.defaultPrevented && !event.repeat && !event.isComposing && !event.altKey && !event.metaKey && !event.ctrlKey
    && !panelOpen.value && !catalogMode.value && active.value === '/workspace'
    && !(event.target instanceof HTMLElement && (event.target.isContentEditable || event.target.closest('input, textarea, select, [role="combobox"], [role="textbox"], [role="menu"]')))) {
    if (event.key === '[') toggleLeft()
    else if (event.key === ']' && !missingSession.value) toggleRight()
    else if (event.key === '/') focusComposer()
    else return handleDrawerKey(event)
    event.preventDefault()
    return
  }
  handleDrawerKey(event)
}
function handleDrawerKey(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    if (panelOpen.value) { event.preventDefault(); closeSource(); return }
    if (openActionMenuId.value) {
      document.querySelector<HTMLElement>('.ws-more-btn[aria-expanded="true"]')?.focus({ preventScroll: true })
      openActionMenuId.value = ''
      return
    }
    if (renamingId.value && leftRailOpen.value && floatingRail.value !== 'right') {
      if (!modifying.value) renamingId.value = ''
      return
    }
    closeFloatingRail()
  }
  if (event.key !== 'Tab') return
  const layer = floatingRail.value
    ? workspaceShell.value?.querySelector<HTMLElement>(floatingRail.value === 'left' ? '.ws-session-rail' : '#workbench-context-panel')
    : panelOpen.value && overlayMode.value ? drawer.value : undefined
  if (!layer) return
  const controls = Array.from(layer.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), textarea:not(:disabled), select:not(:disabled), [tabindex="0"]'))
    .filter(item => item.tabIndex >= 0 && item.getClientRects().length && !item.closest('[inert]'))
  const first = controls[0]
  const last = controls.at(-1)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === layer)) {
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
    if (disposed || next !== readRoute()) return
    if (next !== (source.value && citationDocumentHref(source.value).slice(1))) documentCitation.value = undefined
    else documentCitation.value = source.value
    route.value = next
    applyLegacyMode(next)
    source.value = undefined
    contextOpen.value = false
    releaseOverlay(drawerOverlay)
    if (hadSource) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
  })
}
window.addEventListener('hashchange', onRoute)

onBeforeUnmount(() => {
  disposed = true
  skipActiveTransition()
  stopSessionRead()
  window.removeEventListener('hashchange', onRoute)
  window.removeEventListener('keydown', onSourceKey)
  window.clearTimeout(exportTimer)
  overlayQuery.removeEventListener('change', updateOverlayMode)
})

const routePath = computed(() => route.value.split('?')[0] ?? '')
const navigationAccess = provideNavigationAccess(routePath)
const knownRoute = computed(() => {
  const path = routePath.value
  return catalogPreview.value || path === '/login'
    || path === '/workspace' || path === '/knowledge' || path === '/analytics' || path === '/service'
    || !!legacyId.value
    || path === '/tasks' || path.startsWith('/tasks/')
    || path === '/mcp'
    || path === '/knowledge/library' || path === '/knowledge/governance' || /^\/knowledge\/documents\/[^/]+$/.test(path)
    || path === '/catalog' || path === '/catalog/compare' || path === '/catalog/selection'
    || path === '/catalog/manage' || path === '/account' || path === '/orders'
    || path.startsWith('/catalog/sku/')
    || ['/admin', '/admin/accounts', '/admin/express', '/admin/users', '/admin/products', '/admin/proposals', '/admin/knowledge', '/admin/knowledge/uploads'].includes(path)
})
const active = computed(() => {
  if (routePath.value.startsWith('/knowledge/documents/')) return '/document'
  if (routePath.value === '/knowledge/library') return '/knowledge/library'
  if (routePath.value === '/tasks' || routePath.value.startsWith('/tasks/')) return '/tasks'
  if (routePath.value === '/mcp') return '/mcp'
  return '/workspace'
})

function applyLegacyMode(path: string) {
  const clean = path.split('?')[0] ?? ''
  if (!session.value.draft && !session.value.attachments.length && !serverSessionId(state.sessionId) && ['/knowledge', '/analytics', '/service', '/workspace'].includes(clean) && !activeRun.value && !state.inputs[session.value.id] && !serviceCases[session.value.id]) {
    session.value.mode = 'auto'
  }
}

const documentId = computed(() => route.value.split('?')[0]?.split('/')[3] ?? '')
const documentParams = computed(() => new URLSearchParams(route.value.split('?')[1] ?? ''))
const adminDocument = computed(() => documentParams.value.getAll('view').length === 1 && documentParams.value.get('view') === 'admin'
  && !documentParams.value.has('revision_id') && !documentParams.value.has('run_id'))
const documentPage = computed(() => {
  const page = Number(new URLSearchParams(route.value.split('?')[1] ?? '').get('page'))
  return Number.isSafeInteger(page) && page > 0 ? page : undefined
})
const runId = computed(() => routePath.value.startsWith('/tasks/') ? routePath.value.slice(7) || 'invalid/' : undefined)
watch([route, retryLocation, () => loginCheck.refreshing], async ([path, , checking], _, cleanup) => {
  locationNotice.value = ''
  inspectorCitation.value = undefined
  choices.value = []
  locating.value = false
  const separator = path.indexOf('?')
  const base = separator < 0 ? path : path.slice(0, separator)
  const query = separator < 0 ? '' : path.slice(separator + 1)
  const params = new URLSearchParams(query)
  const legacy = legacyId.value
  if (checking) return
  if (base === '/workspace' && params.size === 1 && params.get('history') === '1') {
    locationNotice.value = '请选择历史会话或新建会话。'
    setLeftOpen(true)
    return
  }
  if (!legacy && (base !== '/workspace' || (!params.has('session') && !params.has('run_id')))) return
  const controller = new AbortController()
  const signal = accessSignal(controller.signal)
  cleanup(() => controller.abort())
  locating.value = true
  try {
    if (legacy) {
      const matches = new Map<string, SessionDetail>()
      const candidates = legacyCandidates(legacy)
      for (const candidate of candidates) {
        try {
          const detail = await historyRead.api.getSession(candidate.sessionId, signal)
          signal.throwIfAborted()
          if (detail.session_id !== candidate.sessionId) throw new Error('会话信息不匹配。')
          if (detail.mode === candidate.mode) matches.set(detail.session_id, detail)
        } catch (failure) {
          if (!(failure instanceof PlatformApiError && failure.status === 404)) throw failure
        }
      }
      if (signal.aborted || path !== readRoute()) return
      const valid = [...matches.values()]
      if (!valid.length) {
        locationNotice.value = '此设备无法定位原会话，请从历史选择。'
        setLeftOpen(true)
      } else if (valid.length === 1) {
        locationNotice.value = '正在定位会话…'
        window.location.replace('#' + sessionPath(valid[0]!.session_id))
      }
      else choices.value = valid
    } else {
      const ids = params.getAll('session')
      if (ids.length !== 1 || !ids[0] || !sessionIdentifier.test(ids[0])
        || query.includes('?') || query.split('&').length !== params.size
        || [...params.keys()].some(key => key !== 'session' && key !== 'run_id')) throw new Error('会话地址无效。')
      const targets = params.getAll('run_id')
      if (targets.length > 1 || (targets.length && !/^[A-Za-z0-9_-]{1,128}$/.test(targets[0]!))) throw new Error('任务地址无效。')
      await openServerSession(ids[0], signal, targets[0])
    }
  } catch (error) {
    if (signal.aborted) return
    if (!legacy && error instanceof PlatformApiError && error.status === 404) {
      forgetServerSession(params.get('session')!)
      void historyRead.load()
    }
    locationNotice.value = legacy ? '仍有会话未核实，请重试。'
      : error instanceof Error ? error.message : '无法定位会话。'
  } finally {
    if (!signal.aborted) locating.value = false
  }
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
  applyLegacyMode(route.value)
})

watch(() => loginCheck.refreshing, (checking, previous) => {
  if (checking) {
    closeSource(false)
    clearPreview()
    inspectorCitation.value = documentCitation.value = undefined
  }
  if (!checking && previous && inWorkspace.value) {
    void historyRead.load()
    const params = new URLSearchParams(route.value.split('?')[1])
    if (!legacyId.value && !params.has('session') && !params.has('run_id') && !params.has('history')
      && serverSessionId(session.value.id)) void restoreSession(session.value.id, true)
  }
})
watch(catalogMode, value => {
  if (value) { source.value = undefined; contextOpen.value = false }
})
watch(() => state.sessionId, () => {
  const hadPanel = panelOpen.value
  exportCopied.value = false
  source.value = undefined
  contextOpen.value = false
  releaseOverlay(drawerOverlay)
  if (hadPanel) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
})

function knowledgeChanged() {
  clearPreview()
  closeSource(false)
  inspectorCitation.value = documentCitation.value = undefined
  if (serverSessionId(session.value.id) && !legacyId.value && !missingSession.value) {
    stopSessionRead(session.value.id)
    void restoreSession(session.value.id, true)
  }
}
onMounted(() => window.addEventListener('zhanggui:knowledge-changed', knowledgeChanged))
onBeforeUnmount(() => window.removeEventListener('zhanggui:knowledge-changed', knowledgeChanged))

function showSource(citation: Citation, run?: Run, message?: Message) {
  if (run?.readDenied || run?.displayFrozen) return
  if (contextOpen.value) closeSource(false)
  if (!citation.originRunId && run?.backendRunId) citation = { ...citation, originRunId: run.backendRunId }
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

const preserveInspector = ref(false)
function showContextCitation(citation: Citation) {
  if (!contextOpen.value || !currentServiceContext.value || citation.originRunId !== currentServiceContext.value.run_id) return
  const trigger = document.activeElement
  contextCitationTrigger = trigger instanceof HTMLElement && drawer.value?.contains(trigger) ? trigger : undefined
  sourceRun.value = undefined
  sourceMessage.value = undefined
  source.value = citation
  void nextTick(() => drawer.value?.querySelector('button')?.focus({ preventScroll: true }))
}
watch(currentServiceContext, snapshot => {
  if (contextOpen.value && source.value && snapshot?.run_id !== source.value.originRunId) closeSource()
})
watch(panelOpen, open => {
  preserveInspector.value = open && rightRailOpen.value && !rightFloating.value
})
function showContext() {
  closeFloatingRail()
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
    <section v-else-if="adminMode && !navigationAccess.allowed.value" class="page-view empty-state" role="status">
      <h1 v-if="navigationAccess.checking.value">正在核对管理权限…</h1>
      <template v-else>
        <h1>{{ navigationAccess.failed.value ? '暂时无法确认管理权限' : '当前账号无权访问此入口或功能未开放' }}</h1>
        <button class="button secondary" @click="navigationAccess.retry()">重新核对</button>
        <a class="button secondary" href="#/workspace">返回工作台</a>
      </template>
    </section>
    <AsyncPage v-else-if="catalogPreview" key="catalog-preview" :loader="pages.catalogPreview" />
    <AsyncPage v-else-if="knowledgeAdminMode" key="knowledge-admin" :loader="pages.knowledgeAdmin" :hash-route="route" />
    <AsyncPage v-else-if="catalogMode" key="catalog" :loader="pages.catalog" :hash-route="route" />
    <AppShell v-else variant="workbench" :class="{ 'reference-docked': panelOpen && !overlayMode }" :content-inert="panelOpen && overlayMode">
      <template #header-actions>
        <button
          v-if="active === '/workspace' && !missingSession && serviceCases[session.id]"
          class="button secondary context-trigger"
          :aria-expanded="contextOpen"
          aria-controls="source-preview"
          @click="showContext"
        >
          服务上下文
        </button>
      </template>

      <main id="main-content" tabindex="-1">
        <section v-if="active === '/workspace'" ref="workspaceShell" :class="['ws-shell', { 'is-resizing': isResizing }]">
          <!-- Narrow Screen Backdrop -->
          <div
            v-if="floatingRail"
            class="ws-scrim"
            @click="closeFloatingRail"
          ></div>

          <!-- Left Resizable & Collapsible Session Rail -->
          <WorkspaceSessionRail
            id="workspace-session-rail"
            :groups="sessionGroups"
            :active-id="selectedHistory"
            :open="leftRailOpen"
            :covered="floatingRail === 'right'"
            :is-narrow="isNarrow"
            :width="leftWidth"
            :is-resizing="isResizing"
            :search="sessionSearch"
            :loading="historyRead.loading.value"
            :has-more="!!historyRead.cursor.value"
            :error="historyRead.error.value"
            :pinned-only="historyRead.pinned.value"
            :change-error="changeError"
            :modifying="modifying"
            @more="historyRead.load(!!historyRead.cursor.value)"
            @toggle-filter="historyRead.pinned.value = !historyRead.pinned.value"
            :open-action-menu-id="openActionMenuId"
            :renaming-id="renamingId"
            :rename-draft="renameDraft"
            @create="createSession(); if (isNarrow) setLeftOpen(false)"
            @select="openHistory"
            @collapse="setLeftOpen(false)"
            @update:search="sessionSearch = $event"
            @update:open-action-menu-id="openActions($event)"
            @update:rename-draft="renameDraft = $event"
            @toggle-pin="handleTogglePin"
            @start-rename="startRename"
            @commit-rename="commitRename"
            @cancel-rename="renamingId = ''"
            @request-delete="confirmDelete"
            @open-mcp-import="openMcpImport"
          />

          <!-- Left Drag Resizer -->
          <div
            v-if="!isNarrow && leftRailOpen"
            :inert="!!floatingRail"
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
            :inert="!!floatingRail"
            type="button"
            class="ws-edge-reopen is-left"
            title="展开会话栏 ["
            aria-label="展开会话栏"
            @click="setLeftOpen(true)"
          >
            <Icon name="chevron-right" :size="14" />
          </button>

          <!-- Center Conversation Stage -->
          <section class="ws-chat-stage" aria-label="AI 统一工作台" :inert="!!floatingRail">
            <div v-if="!missingSession" class="stage-subbar">
              <div class="stage-subbar-left">
                <button ref="leftTrigger" type="button" class="ws-btn ws-btn-sm ws-btn-ghost" title="切换会话栏 [" aria-label="切换会话栏" aria-controls="workspace-session-rail" :aria-expanded="leftRailOpen" @click="toggleLeft">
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
                <button ref="rightTrigger" type="button" class="ws-btn ws-btn-sm" title="切换检查器 ]" :aria-expanded="inspectorVisible" @click="panelOpen ? closeSource() : toggleRight()">
                  {{ panelOpen ? '关闭上下文' : inspectorVisible ? '收起检查器' : '展开检查器' }}
                </button>
              </div>
            </div>

            <div class="ws-stage-body">
              <section v-if="missingSession" class="page-view empty-state">
                <h1>{{ locating ? '正在定位会话…' : choices.length ? '请选择原会话' : locationNotice }}</h1>
                <button v-for="item in choices" :key="item.session_id" class="button secondary"
                  @click="navigate(sessionPath(item.session_id))">{{ modeLabels[item.mode] }} · {{ item.title }} · {{ item.updated_at }}</button>
                <button v-if="locationNotice && route !== '/workspace?history=1'" class="button secondary" @click="retryLocation++">重新核对</button>
                <button v-if="!locating" class="button secondary" @click="setLeftOpen(true)">从历史选择</button>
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
            v-if="!isNarrow && !rightRailOpen && !missingSession && !panelOpen"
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
            v-if="!rightFloating && inspectorVisible"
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
            :inert="!inspectorVisible"
            :class="['ws-right-wrap', { 'is-collapsed': !inspectorVisible, 'is-floating': rightFloating, 'is-resizing': isResizing }]"
            :style="rightFloating ? undefined : { width: inspectorVisible ? `${rightWidth}px` : '0px' }"
          >
            <WorkbenchContextPanel
              v-if="(rightRailOpen || preserveInspector) && !missingSession"
              @focus-composer="focusComposer"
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
        <AsyncPage v-else-if="active === '/document' && adminDocument" :key="route" :loader="pages.document" :document-id="documentId" :page="documentPage" />
        <AsyncPage
          v-else-if="active === '/knowledge/library' || active === '/document'"
          :key="route"
          :loader="pages.knowledge"
          :document-id="active === '/document' ? documentId : undefined"
          :parameters="documentParams"
          :citation="documentCitation"
          :page="documentPage"
          :selected-citation-id="source?.id"
          :selected-citation-key="source ? citationKey(source) : undefined"
          @citation="showSource"
        />
        <AsyncPage
          v-else-if="active === '/tasks'"
          key="tasks"
          :loader="pages.tasks"
          :run-id="runId"
          @preview="openEvidencePreview"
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
                  <button class="quiet" :aria-label="contextOpen ? '返回服务上下文' : '关闭来源'" @click="closeSource()">
                    <template v-if="contextOpen"><Icon name="arrow-left" />返回上下文</template>
                    <Icon v-else name="x" />
                  </button>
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
                  <VisualEvidenceViewer v-if="previewCitation && citationKey(previewCitation) === citationKey(source)"
                    :citation="source" />
                  <a class="button secondary" :href="citationDocumentHref(source)">
                    查看文档登记信息 <Icon name="chevron-right" :size="16" />
                  </a>
                  <OriginalAccess :key="`${citationKey(source)}:${source.originRunId ?? ''}`" :citation="source" />
                </div>
              </template>
              <template v-if="contextOpen">
                <div v-show="!source" class="drawer-heading">
                  <h2 id="context-title">服务上下文</h2>
                  <button class="quiet" aria-label="关闭服务上下文" @click="closeSource()"><Icon name="x" /></button>
                </div>
                <ServiceContextPanel
                  v-show="!source"
                  id="service-context-panel"
                  :snapshot="currentServiceContext"
                  :busy="!!activeRun || sessionRecovery[session.id]?.status === 'loading'"
                  @citation="showContextCitation"
                  @refresh="restoreSession(session.id, true)"
                />
              </template>
            </aside>
          </div>
        </Transition>
      </template>
    </AppShell>
    <div v-if="mcpImportOpen" data-private-view>
      <ImportDialog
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
    </div>
    <MotionModal :open="!!pendingDelete" labelled-by="delete-heading" @close="pendingDelete = ''">
      <section class="confirm-panel">
        <h2 id="delete-heading">删除会话？</h2>
        <p>此会话及关联任务将从历史、任务记录和搜索中隐藏。</p>
        <p v-if="changeError" role="alert">{{ changeError }}</p>
        <div v-for="item in blockingRuns" :key="item.run_id">
          <p>
            {{ item.run_id }} · {{ item.status === 'waiting_input' ? '待补充' : item.status === 'cancelling' ? '取消中' : item.status === 'queued' ? '排队中' : '运行中' }}
            · {{ item.actions.map(action => actionNames[action]).filter(Boolean).join('、') }}
          </p>
        </div>
        <div class="inline-actions">
          <button type="button" class="button secondary" autofocus @click="pendingDelete = ''">保留会话</button>
          <button v-if="blockingRuns.length" class="button secondary" @click="reviewBlockers">查看原会话</button>
          <button v-if="!blockingRuns.length && editTarget" type="button" class="button danger-action" :disabled="modifying" @click="changeSession(editTarget)">删除会话</button>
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
          :initial="prefersReducedMotion() ? false : { opacity: 0, y: 14, scale: 0.96 }"
          :animate="{ opacity: 1, y: 0, scale: 1 }"
          :exit="prefersReducedMotion() ? { opacity: 0 } : { opacity: 0, y: 8, scale: 0.96 }"
          :transition="prefersReducedMotion() ? { duration: 0 } : motionSprings.snappy"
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
  height: min(100%, var(--visible-height, 100dvh));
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

/* Center Stage */
.ws-chat-stage {
  container: conversation / inline-size;
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.stage-subbar {
  height: auto;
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
@container conversation (max-width: 720px) {
  .stage-subbar {
    padding: 6px 12px;
    flex-wrap: wrap;
    gap: 6px;
  }
  .stage-subbar-left, .stage-subbar-right { width: 100%; }
  .stage-subbar-right { flex-wrap: wrap; gap: 6px; }
  .stage-subbar-right > button:last-child { margin-left: auto; }
  .stage-subbar-right .ws-token-pill { white-space: normal; }
  .stage-subbar .ws-view-seg button { min-height: 34px; font-size: 13px; }
}
.stage-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ws-stage-body {
  container-type: size;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* Right Rail Wrapper */
.ws-stage-body > .empty-state {
  min-height: 0;
  overflow: auto;
  overflow-wrap: anywhere;
}
.ws-stage-body > .empty-state button { height: auto; white-space: normal; }
@media (max-height: 520px) {
  .stage-subbar { max-height: 30dvh; overflow-y: auto; }
}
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
  width: min(380px, 94%);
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
  min-height: 28px;
  padding: 2px 7px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--color-secondary);
  font-size: var(--font-auxiliary);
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
  font-size: var(--font-auxiliary);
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
