<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation, Mode } from './types'
import { activeRun, createSession, currentServiceContext, navigate, restoreSession, selectSession, serviceCases, session, sessionRecovery, state, stopSessionRead } from './platform'
import { isArchivedDocumentId } from './services/knowledge'
import { citationDocumentHref, citationKey, citationPages } from './services/citations'
import { runViewTransition } from './services/view-transition'
import Icon from './components/Icon.vue'
import OriginalAccess from './components/OriginalAccess.vue'
import ServiceContextPanel from './components/ServiceContextPanel.vue'
import AsyncPage from './components/AsyncPage.vue'
import WorkbenchFrame from './layouts/WorkbenchFrame.vue'
import WorkbenchContextPanel from './components/workspace/WorkbenchContextPanel.vue'
import { catalogRoute } from './services/navigation'
import { catalogEnabled } from './features/catalog/features'
import { claimOverlay, releaseOverlay } from './services/overlays'

const pages = {
  chat: () => import('./views/ChatView.vue'),
  knowledge: () => import('./views/KnowledgeView.vue'),
  document: () => import('./views/DocumentView.vue'),
  service: () => import('./views/ServiceView.vue'),
  tasks: () => import('./views/TasksView.vue'),
  mcp: () => import('./views/McpView.vue'),
  catalog: () => import('./views/CatalogView.vue'),
  catalogPreview: () => import('./views/CatalogSkeletonView.vue'),
}

function readRoute() {
  return window.location.hash.slice(1) || (catalogEnabled ? catalogRoute : '/workspace')
}
const route = ref(readRoute())
const catalogPreview = computed(() => route.value.split('?')[0] === '/catalog-preview')
const adminMode = computed(() => ['/admin', '/admin/accounts', '/admin/express', '/admin/users', '/admin/products', '/admin/proposals'].includes(route.value.split('?')[0]!))
const catalogMode = computed(() => adminMode.value || catalogPreview.value || ['/orders', '/catalog', '/catalog/compare', '/catalog/selection', '/catalog/manage'].includes(route.value.split('?')[0]!) || route.value.startsWith('/catalog/sku/'))
const source = ref<Citation>()
const contextOpen = ref(false)
const panelOpen = computed(() => !!source.value || contextOpen.value)
const drawer = ref<HTMLElement>()
const sessionMenu = ref<HTMLDetailsElement>()
const sessionOverlay = Symbol('session-history')
const overlayQuery = window.matchMedia('(max-width: 1280px)')
const overlayMode = ref(overlayQuery.matches)
let sourceTrigger: HTMLElement | undefined
const drawerOverlay = Symbol('source-drawer')
const updateOverlayMode = () => { overlayMode.value = overlayQuery.matches }
overlayQuery.addEventListener('change', updateOverlayMode)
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
  if (event.key === 'Escape' && contextSidebarOpen.value && contextOverlay.value && !source.value) {
    event.preventDefault()
    contextSidebarOpen.value = false
    return
  }
  if (!panelOpen.value) {
    return
  }
  if (event.key === 'Escape') { event.preventDefault(); closeSource(); return }
  if (event.key !== 'Tab' || !overlayMode.value || !drawer.value) return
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
watch(() => panelOpen.value && overlayMode.value, (modal, _, onCleanup) => {
  if (!modal) return
  const previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  if (panelOpen.value) void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
  onCleanup(() => { document.body.style.overflow = previousOverflow })
})
const onRoute = () => {
  const hadSource = panelOpen.value
  const previous = route.value
  const next = readRoute()
  runViewTransition(previous, next, () => {
    route.value = next
    applyLegacyMode(next)
    if (sessionMenu.value) sessionMenu.value.open = false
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
  overlayQuery.removeEventListener('change', updateOverlayMode)
})
const routePath = computed(() => route.value.split('?')[0] ?? '')
const legacyModes: Record<string, Mode> = { '/knowledge': 'knowledge', '/analytics': 'analytics', '/service': 'service' }
const active = computed(() => {
  if (routePath.value.startsWith('/knowledge/documents/')) return '/document'
  if (routePath.value === '/knowledge/governance') return '/knowledge-governance'
  if (routePath.value === '/tasks' || routePath.value.startsWith('/tasks/')) return '/tasks'
  if (routePath.value === '/mcp') return '/mcp'
  return '/workspace'
})
const workbenchMode = computed<Mode>(() => legacyModes[routePath.value] ?? session.value.mode)
const modeChoices: { id: Mode; label: string; description: string }[] = [
  { id: 'auto', label: '自动判断', description: '按问题选择受控业务、资料或问数路径。' },
  { id: 'knowledge', label: '知识问答', description: '检索当前可用资料并展示可核对的引用。' },
  { id: 'analytics', label: '智能问数', description: '查询批准口径下的经营数据；条件不完整时继续走受控流程。' },
  { id: 'service', label: '只读客服', description: '查询本人授权范围内的订单、物流与售后资格。' },
]
const contextQuery = window.matchMedia('(min-width: 761px)')
const contextNarrow = ref(window.innerWidth < 761)
const contextSidebarOpen = ref(!contextNarrow.value)
const contextOverlay = computed(() => contextNarrow.value)
function syncContextSize() {
  const narrow = window.innerWidth < 761
  if (narrow === contextNarrow.value) return
  contextNarrow.value = narrow
  contextSidebarOpen.value = !narrow
}
watch(() => contextOverlay.value && contextSidebarOpen.value, (modal, _, onCleanup) => {
  if (!modal) return
  const previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  onCleanup(() => { document.body.style.overflow = previousOverflow })
})
const modeLocked = computed(() => !!activeRun.value || !!state.inputs[session.value.id] || !!serviceCases[session.value.id])
function selectMode(mode: Mode) {
  if (modeLocked.value && mode !== workbenchMode.value) return
  session.value.mode = mode
  navigate('/workspace')
}
function applyLegacyMode(path: string) {
  const mode = legacyModes[path.split('?')[0] ?? '']
  if (mode && !activeRun.value && !state.inputs[session.value.id] && !serviceCases[session.value.id]) session.value.mode = mode
}
const documentId = computed(() => route.value.split('?')[0]?.split('/')[3] ?? '')
const documentPage = computed(() => {
  const page = Number(new URLSearchParams(route.value.split('?')[1] ?? '').get('page'))
  return Number.isSafeInteger(page) && page > 0 ? page : undefined
})
const runId = computed(() => route.value.startsWith('/tasks/') ? route.value.split('/')[2] : undefined)
const missingSession = computed(() => route.value.startsWith('/sessions/') && !state.sessions.some(item => item.id === route.value.split('/')[2]))
watch(route, value => { if (value.startsWith('/sessions/')) { const id = value.split('/')[2]; if (state.sessions.some(item => item.id === id)) state.sessionId = id! } }, { immediate: true })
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
  contextQuery.addEventListener('change', syncContextSize)
  window.addEventListener('resize', syncContextSize)
  if (!window.location.hash) window.location.hash = catalogEnabled ? catalogRoute : '/workspace'
  if (!catalogMode.value) void restoreSession().then(() => applyLegacyMode(route.value))
})
onBeforeUnmount(() => {
  contextQuery.removeEventListener('change', syncContextSize)
  window.removeEventListener('resize', syncContextSize)
})
watch(() => state.sessionId, id => { if (!catalogMode.value) void restoreSession(id) })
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
function showSource(citation: Citation) {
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
function closeSessionMenu() {
  if (sessionMenu.value) sessionMenu.value.open = false
  releaseOverlay(sessionOverlay)
}
function syncSessionOverlay(event: Event) {
  const details = event.currentTarget as HTMLDetailsElement
  if (details.open) claimOverlay(sessionOverlay, closeSessionMenu)
  else releaseOverlay(sessionOverlay)
}
</script>

<template>
  <section v-if="catalogMode && !catalogEnabled && !adminMode && route.split('?')[0] !== '/orders'" class="page-view empty-state" role="status"><h1>商品选型入口暂未开放</h1><p>本机选型记录和已有任务未被删除。请返回工作台读取已有任务。</p><a class="button secondary" href="#/workspace">返回工作台</a></section>
  <AsyncPage v-else-if="catalogPreview" key="catalog-preview" :loader="pages.catalogPreview" />
  <AsyncPage v-else-if="catalogMode" key="catalog" :loader="pages.catalog" :hash-route="route" />
  <WorkbenchFrame v-else session-layout :class="{ 'reference-docked': panelOpen && !overlayMode }" :content-inert="panelOpen && overlayMode">
    <template #toolbar>
      <div class="session-capsule" aria-label="会话切换">
        <details ref="sessionMenu" class="session-history" @toggle="syncSessionOverlay" @keydown.esc="event => { event.preventDefault(); (event.currentTarget as HTMLDetailsElement).open = false; (event.currentTarget as HTMLDetailsElement).querySelector('summary')?.focus({ preventScroll: true }) }" @focusout="event => { if (sessionMenu && !sessionMenu.contains(event.relatedTarget as Node)) sessionMenu.open = false }">
          <summary><span>当前会话</span><strong>{{ session.title }}</strong><Icon name="chevron-down" :size="14" /></summary>
          <nav aria-label="最近会话">
            <button v-for="item in state.sessions.slice(0, 6)" :key="item.id" type="button" :class="{ selected: item.id === state.sessionId }" @click="selectSession(item.id); closeSessionMenu()">{{ item.title }}</button>
          </nav>
        </details>
        <button class="session-new" type="button" aria-label="新建会话" @click="createSession">＋ 新建</button>
      </div>
    </template>
    <template #header-actions><button v-if="active === '/workspace' && serviceCases[session.id]" class="button secondary context-trigger" :aria-expanded="contextOpen" aria-controls="service-context-panel" @click="showContext">服务上下文</button></template>
      <main id="main-content" tabindex="-1">
        <section v-if="active === '/workspace'" class="unified-workbench">
          <nav class="workbench-mode-strip" aria-label="选择工作模式">
            <button v-for="choice in modeChoices" :key="choice.id" type="button" :aria-pressed="workbenchMode === choice.id" :disabled="modeLocked && workbenchMode !== choice.id" @click="selectMode(choice.id)">{{ choice.label }}</button>
            <span class="workbench-mode-description">{{ modeChoices.find(choice => choice.id === workbenchMode)?.description }}</span>
            <button class="context-panel-toggle" type="button" :aria-expanded="contextSidebarOpen" aria-controls="workbench-context-panel" @click="contextSidebarOpen = !contextSidebarOpen"><Icon name="panel-right" :size="16" /><span>{{ contextSidebarOpen ? '收起上下文' : '上下文' }}</span></button>
          </nav>
          <div class="unified-workbench-body" :class="{ 'context-is-open': contextSidebarOpen }">
            <button v-if="contextSidebarOpen && contextOverlay" class="context-scrim" type="button" aria-label="关闭上下文面板" @click="contextSidebarOpen = false"></button>
            <section class="unified-workbench-stage" :aria-label="modeChoices.find(choice => choice.id === workbenchMode)?.label">
              <section v-if="missingSession" class="page-view empty-state"><h1>当前浏览器没有这段会话的恢复引用</h1><p>这里只恢复本浏览器保存的会话引用，不会自动加载全部服务端历史记录。</p><button class="button secondary" @click="navigate('/workspace')">返回工作台</button></section>
              <section v-else-if="sessionRecovery[state.sessionId]?.status === 'loading'" class="page-view empty-state" role="status"><h1>正在读取服务端会话</h1><p>仅恢复消息、任务和当前交互，不会重新提交任务。</p></section>
              <section v-else-if="sessionRecovery[state.sessionId]?.status === 'error'" class="page-view empty-state" role="status"><h1>会话状态待核对</h1><p>{{ sessionRecovery[state.sessionId]?.message }}</p><button class="button secondary" @click="restoreSession(state.sessionId, true)">重新读取状态</button><button class="button secondary" @click="createSession()">新建独立会话</button></section>
              <AsyncPage v-else-if="workbenchMode === 'service'" key="unified-service" :loader="pages.service" />
              <AsyncPage v-else key="unified-chat" :loader="pages.chat" :analytics="workbenchMode === 'analytics'" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
            </section>
            <Transition name="context-panel">
              <WorkbenchContextPanel v-if="contextSidebarOpen" id="workbench-context-panel" :role="contextOverlay ? 'dialog' : 'complementary'" :aria-modal="contextOverlay ? 'true' : undefined" />
            </Transition>
          </div>
        </section>
        <AsyncPage v-else-if="active === '/mcp'" key="mcp" :loader="pages.mcp" />
        <AsyncPage v-else-if="active === '/document'" key="document" :loader="pages.document" :document-id="documentId" :page="documentPage" />
        <AsyncPage v-else-if="active === '/knowledge-governance'" key="knowledge-governance" :loader="pages.knowledge" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
        <AsyncPage v-else-if="active === '/tasks'" key="tasks" :loader="pages.tasks" :run-id="runId" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
      </main>
    <template #reference>
    <Transition name="reference">
      <div v-if="panelOpen" :class="['reference-layer', { 'drawer-overlay': overlayMode }]" @click.self="closeSource()">
        <aside id="source-preview" ref="drawer" class="source-drawer" :role="overlayMode ? 'dialog' : 'complementary'" :aria-modal="overlayMode ? true : undefined" :aria-labelledby="source ? 'source-title' : 'context-title'" tabindex="-1">
          <template v-if="source">
          <div class="drawer-heading"><span class="eyebrow plain">{{ isArchivedDocumentId(source.documentId) ? '已归档文档引用' : '引用来源' }}</span><button class="quiet" aria-label="关闭来源" @click="closeSource()"><Icon name="x" /></button></div>
          <div v-if="active === '/workspace' && serviceCases[session.id]" class="context-switch"><button class="button secondary" @click="showContext">返回服务上下文</button></div>
          <div class="source-body"><span class="file-icon"><Icon name="book-open" :size="24" /></span><h2 id="source-title">{{ source.title }}</h2><p class="source-section">{{ source.section }}</p><p class="source-pages">{{ citationPages(source) }}</p><p class="source-revision">{{ source.revisionId ? '已关联处理版本' : '未提供处理版本' }}</p><blockquote>{{ source.text }}</blockquote><div class="source-note"><Icon name="file-text" /><span>{{ isArchivedDocumentId(source.documentId) ? '已归档文档' : '历史或未归档引用' }}<br /><small>{{ isArchivedDocumentId(source.documentId) ? '可打开文档详情查看发布状态与版本记录' : '该引用未关联当前平台归档文档，不提供详情正文' }}</small></span></div><a class="button secondary" :href="citationDocumentHref(source)">查看文档登记信息 <Icon name="chevron-right" :size="16" /></a><OriginalAccess :key="`${citationKey(source)}:${source.originRunId ?? ''}`" :citation="source" /></div>
          </template>
          <template v-else>
            <div class="drawer-heading"><h2 id="context-title">服务上下文</h2><button class="quiet" aria-label="关闭服务上下文" @click="closeSource()"><Icon name="x" /></button></div>
            <ServiceContextPanel id="service-context-panel" :snapshot="currentServiceContext" :busy="!!activeRun || sessionRecovery[session.id]?.status === 'loading'" @citation="showSource" @refresh="restoreSession(session.id, true)" />
          </template>
        </aside>
      </div>
    </Transition>
    </template>
  </WorkbenchFrame>
  <Transition name="toast"><div v-if="state.notice" :class="['toast', { 'toast-workspace': catalogMode, 'toast-reference': !catalogMode && panelOpen && !overlayMode }]" role="status" aria-live="polite">{{ state.notice }}</div></Transition>
</template>
