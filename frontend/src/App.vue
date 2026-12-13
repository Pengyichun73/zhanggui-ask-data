<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Citation } from './types'
import { activeRun, createSession, currentServiceContext, navigate, restoreSession, selectSession, serviceCases, session, sessionRecovery, state, stopSessionRead } from './platform'
import { isArchivedDocumentId } from './services/knowledge'
import { citationKey, citationPages } from './services/citations'
import { runViewTransition } from './services/view-transition'
import Icon from './components/Icon.vue'
import OriginalAccess from './components/OriginalAccess.vue'
import ServiceContextPanel from './components/ServiceContextPanel.vue'
import AsyncPage from './components/AsyncPage.vue'
import ThemeSelect from './components/ThemeSelect.vue'
import { catalogEnabled } from './features/catalog/features'

const pages = {
  chat: () => import('./views/ChatView.vue'),
  knowledge: () => import('./views/KnowledgeView.vue'),
  document: () => import('./views/DocumentView.vue'),
  service: () => import('./views/ServiceView.vue'),
  tasks: () => import('./views/TasksView.vue'),
  catalog: () => import('./views/CatalogView.vue'),
  catalogPreview: () => import('./views/CatalogSkeletonView.vue'),
}

function readRoute() {
  return window.location.hash.slice(1) || (catalogEnabled ? '/catalog' : '/workspace')
}
const route = ref(readRoute())
const catalogPreview = computed(() => route.value.split('?')[0] === '/catalog-preview')
const adminMode = computed(() => ['/admin', '/admin/express', '/admin/users', '/admin/products', '/admin/proposals'].includes(route.value.split('?')[0]!))
const catalogMode = computed(() => adminMode.value || catalogPreview.value || ['/orders', '/catalog', '/catalog/compare', '/catalog/selection', '/catalog/manage'].includes(route.value.split('?')[0]!) || route.value.startsWith('/catalog/sku/'))
const menuOpen = ref(false)
const source = ref<Citation>()
const contextOpen = ref(false)
const panelOpen = computed(() => !!source.value || contextOpen.value)
const drawer = ref<HTMLElement>()
const sidebar = ref<HTMLElement>()
const menuButton = ref<HTMLButtonElement>()
const overlayQuery = window.matchMedia('(max-width: 1280px)')
const overlayMode = ref(overlayQuery.matches)
const mobileQuery = window.matchMedia('(max-width: 760px)')
const mobileMode = ref(mobileQuery.matches)
let sourceTrigger: HTMLElement | undefined
const updateOverlayMode = () => { overlayMode.value = overlayQuery.matches }
overlayQuery.addEventListener('change', updateOverlayMode)
const updateMobileMode = () => {
  mobileMode.value = mobileQuery.matches
  if (!mobileMode.value) menuOpen.value = false
}
mobileQuery.addEventListener('change', updateMobileMode)
watch(menuOpen, open => {
  if (open && mobileMode.value) void nextTick(() => sidebar.value?.querySelector<HTMLElement>('a[href], button:not(:disabled)')?.focus({ preventScroll: true }))
})
function closeMenu(returnToTrigger = true) {
  const wasOpen = menuOpen.value && mobileMode.value
  menuOpen.value = false
  if (wasOpen) void nextTick(() => {
    const target = returnToTrigger ? menuButton.value : document.getElementById('main-content')
    target?.focus({ preventScroll: true })
  })
}
function closeSource() {
  source.value = undefined
  contextOpen.value = false
  void nextTick(() => {
    const target = sourceTrigger?.isConnected ? sourceTrigger : document.getElementById('main-content')
    target?.focus({ preventScroll: true })
  })
}
function onSourceKey(event: KeyboardEvent) {
  if (!panelOpen.value) {
    if (event.key === 'Escape' && menuOpen.value) {
      event.preventDefault()
      closeMenu()
    }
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
watch(() => (panelOpen.value && overlayMode.value) || (menuOpen.value && mobileMode.value), (modal, _, onCleanup) => {
  if (!modal) return
  const previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  if (panelOpen.value) void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
  onCleanup(() => { document.body.style.overflow = previousOverflow })
})
const onRoute = () => {
  const hadSource = panelOpen.value
  const hadMenu = menuOpen.value && mobileMode.value
  const previous = route.value
  const next = readRoute()
  runViewTransition(previous, next, () => {
    route.value = next
    menuOpen.value = false
    source.value = undefined
    contextOpen.value = false
  })
  if (hadSource || hadMenu) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
}
window.addEventListener('hashchange', onRoute)
onBeforeUnmount(() => {
  stopSessionRead()
  window.removeEventListener('hashchange', onRoute)
  window.removeEventListener('keydown', onSourceKey)
  overlayQuery.removeEventListener('change', updateOverlayMode)
  mobileQuery.removeEventListener('change', updateMobileMode)
})
const navigation = [{ path: '/workspace', title: '工作台', icon: 'layout-dashboard' }, { path: '/knowledge', title: '知识库', icon: 'book-open' }, { path: '/analytics', title: '智能问数', icon: 'chart-column' }, { path: '/service', title: '客服办理', icon: 'headset' }, { path: '/tasks', title: '任务记录', icon: 'list-checks' }]
const active = computed(() => route.value.startsWith('/sessions/') ? '/workspace' : navigation.find(item => route.value.startsWith(item.path))?.path ?? '/workspace')
const title = computed(() => route.value.startsWith('/sessions/') ? '会话详情' : route.value.startsWith('/knowledge/documents/') ? '文档详情' : route.value.startsWith('/tasks/') ? '任务详情' : navigation.find(item => item.path === active.value)?.title)
const documentId = computed(() => route.value.split('?')[0]?.split('/')[3] ?? '')
const documentPage = computed(() => {
  const page = Number(new URLSearchParams(route.value.split('?')[1] ?? '').get('page'))
  return Number.isSafeInteger(page) && page > 0 ? page : undefined
})
const runId = computed(() => route.value.startsWith('/tasks/') ? route.value.split('/')[2] : undefined)
const missingSession = computed(() => route.value.startsWith('/sessions/') && !state.sessions.some(item => item.id === route.value.split('/')[2]))
watch(route, value => { if (value.startsWith('/sessions/')) { const id = value.split('/')[2]; if (state.sessions.some(item => item.id === id)) state.sessionId = id! } }, { immediate: true })
onMounted(() => { if (!catalogMode.value) void restoreSession() })
watch(() => state.sessionId, id => { if (!catalogMode.value) void restoreSession(id) })
watch(catalogMode, (value, previous) => {
  if (value) { source.value = undefined; contextOpen.value = false; menuOpen.value = false }
  else if (previous) void restoreSession()
})
watch(() => state.sessionId, () => {
  const hadPanel = panelOpen.value
  source.value = undefined
  contextOpen.value = false
  if (hadPanel) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
})
function showSource(citation: Citation) {
  if (document.activeElement instanceof HTMLElement && !drawer.value?.contains(document.activeElement)) sourceTrigger = document.activeElement
  contextOpen.value = false
  menuOpen.value = false
  source.value = citation
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
}
function showContext() {
  if (document.activeElement instanceof HTMLElement && !drawer.value?.contains(document.activeElement)) sourceTrigger = document.activeElement
  source.value = undefined
  menuOpen.value = false
  contextOpen.value = true
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
}
</script>

<template>
  <section v-if="catalogMode && !catalogEnabled && !adminMode && route.split('?')[0] !== '/orders'" class="page-view empty-state" role="status"><h1>商品选型入口暂未开放</h1><p>本机选型记录和已有任务未被删除。请返回原工作台读取已有任务。</p><a class="button secondary" href="#/workspace">返回原工作台</a></section>
  <AsyncPage v-else-if="catalogPreview" key="catalog-preview" :loader="pages.catalogPreview" />
  <AsyncPage v-else-if="catalogMode" key="catalog" :loader="pages.catalog" :hash-route="route" />
  <div v-else :class="['app-shell', { 'reference-docked': panelOpen && !overlayMode }]">
    <button v-if="menuOpen" class="sidebar-scrim" aria-label="关闭导航" @click="closeMenu()"></button>
    <aside id="workspace-navigation" ref="sidebar" :class="['sidebar', { 'mobile-open': menuOpen }]" :inert="(mobileMode && !menuOpen) || (panelOpen && overlayMode)">
      <a class="brand" href="#/workspace"><img class="brand-mark" src="/zhanggui-icon.png" width="36" height="36" alt="" /><span><strong>掌柜智元</strong><small>企业 AI 工作台</small></span></a>
      <button class="new-conversation" @click="createSession(); closeMenu(false)"><span>＋</span>新建会话</button>
      <nav aria-label="主要导航"><a v-if="catalogEnabled" href="#/catalog"><Icon name="book-open" /><span>商品目录</span></a><a v-for="item in navigation" :key="item.path" :href="`#${item.path}`" :class="{ active: active === item.path }" :aria-current="active === item.path ? 'page' : undefined"><Icon :name="item.icon" /><span>{{ item.title }}</span></a></nav>
      <div class="history"><span class="sidebar-section-label">最近会话</span><button v-for="item in state.sessions.slice(0, 6)" :key="item.id" :class="{ selected: route.startsWith('/sessions/') && session.id === item.id }" @click="selectSession(item.id); closeMenu(false)"><span class="history-dot"></span><span>{{ item.title }}</span></button></div>
      <div class="sidebar-footer"><ThemeSelect /><span class="sidebar-footer-note">文档与任务状态以接口为准</span></div>
    </aside>
    <div class="main-shell" :inert="(panelOpen && overlayMode) || (menuOpen && mobileMode)">
      <header class="topbar"><div class="breadcrumbs"><button ref="menuButton" class="mobile-menu quiet" aria-label="打开导航" :aria-expanded="menuOpen" aria-controls="workspace-navigation" @click="menuOpen = true"><Icon name="list-checks" /></button><span>掌柜智元</span><span class="breadcrumb-divider">/</span><strong>{{ title }}</strong></div><div class="topbar-actions"><button v-if="active === '/workspace' && serviceCases[session.id]" class="button secondary context-trigger" :aria-expanded="contextOpen" aria-controls="service-context-panel" @click="showContext">服务上下文</button><span class="prototype-badge"><span></span>企业 AI 工作台</span><a class="figma-link" href="https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=23-109" target="_blank" rel="noreferrer">设计稿 <Icon name="chevron-right" :size="15" /></a><img class="topbar-avatar" src="/zhanggui-icon.png" width="32" height="32" alt="掌柜智元图标" /></div></header>
      <main id="main-content" tabindex="-1">
        <section v-if="missingSession" class="page-view empty-state"><h1>当前浏览器没有这段会话的恢复引用</h1><p>这里只恢复本浏览器保存的会话引用，不会自动加载全部服务端历史记录。</p><button class="button secondary" @click="navigate('/workspace')">返回工作台</button></section>
        <section v-else-if="sessionRecovery[state.sessionId]?.status === 'loading'" class="page-view empty-state" role="status"><h1>正在读取服务端会话</h1><p>仅恢复消息、任务和当前交互，不会重新提交任务。</p></section>
        <section v-else-if="sessionRecovery[state.sessionId]?.status === 'error'" class="page-view empty-state" role="status"><h1>会话状态待核对</h1><p>{{ sessionRecovery[state.sessionId]?.message }}</p><button class="button secondary" @click="restoreSession(state.sessionId, true)">重新读取状态</button><button class="button secondary" @click="createSession()">新建独立会话</button></section>
        <AsyncPage v-else-if="route.startsWith('/knowledge/documents/')" key="document" :loader="pages.document" :document-id="documentId" :page="documentPage" />
        <AsyncPage v-else-if="active === '/knowledge'" key="knowledge" :loader="pages.knowledge" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
        <AsyncPage v-else-if="active === '/service'" key="service" :loader="pages.service" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
        <AsyncPage v-else-if="active === '/tasks'" key="tasks" :loader="pages.tasks" :run-id="runId" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
        <AsyncPage v-else key="chat" :loader="pages.chat" :analytics="active === '/analytics'" :selected-citation-id="source?.id" :selected-citation-key="source ? citationKey(source) : undefined" @citation="showSource" />
      </main>
    </div>
    <Transition name="reference">
      <div v-if="panelOpen" :class="['reference-layer', { 'drawer-overlay': overlayMode }]" @click.self="closeSource()">
        <aside id="source-preview" ref="drawer" class="source-drawer" :role="overlayMode ? 'dialog' : 'complementary'" :aria-modal="overlayMode ? true : undefined" :aria-labelledby="source ? 'source-title' : 'context-title'" tabindex="-1">
          <template v-if="source">
          <div class="drawer-heading"><span class="eyebrow plain">{{ isArchivedDocumentId(source.documentId) ? '已归档文档引用' : '引用来源' }}</span><button class="quiet" aria-label="关闭来源" @click="closeSource()"><Icon name="x" /></button></div>
          <div v-if="active === '/workspace' && serviceCases[session.id]" class="context-switch"><button class="button secondary" @click="showContext">返回服务上下文</button></div>
          <div class="source-body"><span class="file-icon"><Icon name="book-open" :size="24" /></span><h2 id="source-title">{{ source.title }}</h2><p class="source-section">{{ source.section }}</p><p class="source-pages">{{ citationPages(source) }}</p><p class="source-revision">{{ source.revisionId ? '已关联处理版本' : '未提供处理版本' }}</p><blockquote>{{ source.text }}</blockquote><div class="source-note"><Icon name="file-text" /><span>{{ isArchivedDocumentId(source.documentId) ? '已归档文档' : '历史或未归档引用' }}<br /><small>{{ isArchivedDocumentId(source.documentId) ? '可打开文档详情查看发布状态与版本记录' : '该引用未关联当前平台归档文档，不提供详情正文' }}</small></span></div><button class="button secondary" @click="navigate(`/knowledge/documents/${source.documentId}`)">查看文档详情 <Icon name="chevron-right" :size="16" /></button><OriginalAccess :key="`${citationKey(source)}:${source.originRunId ?? ''}`" :citation="source" /></div>
          </template>
          <template v-else>
            <div class="drawer-heading"><h2 id="context-title">服务上下文</h2><button class="quiet" aria-label="关闭服务上下文" @click="closeSource()"><Icon name="x" /></button></div>
            <ServiceContextPanel id="service-context-panel" :snapshot="currentServiceContext" :busy="!!activeRun || sessionRecovery[session.id]?.status === 'loading'" @citation="showSource" @refresh="restoreSession(session.id, true)" />
          </template>
        </aside>
      </div>
    </Transition>
    <Transition name="toast"><div v-if="state.notice" class="toast" role="status" aria-live="polite"><Icon name="check" :size="18" />{{ state.notice }}</div></Transition>
  </div>
</template>
