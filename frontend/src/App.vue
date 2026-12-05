<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation } from './types'
import { createSession, navigate, selectSession, session, state } from './platform'
import { isArchivedDocumentId } from './services/knowledge'
import Icon from './components/Icon.vue'
import ChatView from './views/ChatView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import DocumentView from './views/DocumentView.vue'
import ServiceView from './views/ServiceView.vue'
import TasksView from './views/TasksView.vue'

const route = ref(window.location.hash.slice(1) || '/workspace')
const menuOpen = ref(false)
const source = ref<Citation>()
const drawer = ref<HTMLElement>()
const overlayQuery = window.matchMedia('(max-width: 1280px)')
const overlayMode = ref(overlayQuery.matches)
let sourceTrigger: HTMLElement | undefined
const updateOverlayMode = () => { overlayMode.value = overlayQuery.matches }
overlayQuery.addEventListener('change', updateOverlayMode)
function closeSource() {
  source.value = undefined
  void nextTick(() => {
    const target = sourceTrigger?.isConnected ? sourceTrigger : document.getElementById('main-content')
    target?.focus({ preventScroll: true })
  })
}
function onSourceKey(event: KeyboardEvent) {
  if (!source.value) return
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
watch(() => !!source.value && overlayMode.value, (modal, _, onCleanup) => {
  if (!modal) return
  const previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
  onCleanup(() => { document.body.style.overflow = previousOverflow })
})
const onRoute = () => {
  const hadSource = !!source.value
  route.value = window.location.hash.slice(1) || '/workspace'
  menuOpen.value = false
  source.value = undefined
  if (hadSource) void nextTick(() => document.getElementById('main-content')?.focus({ preventScroll: true }))
}
window.addEventListener('hashchange', onRoute)
onBeforeUnmount(() => {
  window.removeEventListener('hashchange', onRoute)
  window.removeEventListener('keydown', onSourceKey)
  overlayQuery.removeEventListener('change', updateOverlayMode)
})
const navigation = [{ path: '/workspace', title: '工作台', icon: 'layout-dashboard' }, { path: '/knowledge', title: '知识库', icon: 'book-open' }, { path: '/analytics', title: '智能问数', icon: 'chart-column' }, { path: '/service', title: '客服办理', icon: 'headset' }, { path: '/tasks', title: '任务记录', icon: 'list-checks' }]
const active = computed(() => route.value.startsWith('/sessions/') ? '/workspace' : navigation.find(item => route.value.startsWith(item.path))?.path ?? '/workspace')
const title = computed(() => route.value.startsWith('/sessions/') ? '会话详情' : route.value.startsWith('/knowledge/documents/') ? '文档详情' : route.value.startsWith('/tasks/') ? '任务详情' : navigation.find(item => item.path === active.value)?.title)
const documentId = computed(() => route.value.split('/')[3] ?? '')
const runId = computed(() => route.value.startsWith('/tasks/') ? route.value.split('/')[2] : undefined)
const missingSession = computed(() => route.value.startsWith('/sessions/') && !state.sessions.some(item => item.id === route.value.split('/')[2]))
watch(route, value => { if (value.startsWith('/sessions/')) { const id = value.split('/')[2]; if (state.sessions.some(item => item.id === id)) state.sessionId = id! } }, { immediate: true })
function showSource(citation: Citation) {
  sourceTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined
  source.value = citation
  void nextTick(() => drawer.value?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }))
}
</script>

<template>
  <div :class="['app-shell', { 'reference-docked': source && !overlayMode }]">
    <button v-if="menuOpen" class="sidebar-scrim" aria-label="关闭导航" @click="menuOpen = false"></button>
    <aside :class="['sidebar', { 'mobile-open': menuOpen }]" :inert="!!source && overlayMode">
      <a class="brand" href="#/workspace"><img class="brand-mark" src="/zhanggui-icon.png" width="36" height="36" alt="" /><span><strong>掌柜智元</strong><small>企业 AI 工作台</small></span></a>
      <button class="new-conversation" @click="createSession(); menuOpen = false"><span>＋</span>新建会话</button>
      <nav aria-label="主要导航"><a v-for="item in navigation" :key="item.path" :href="`#${item.path}`" :class="{ active: active === item.path }" :aria-current="active === item.path ? 'page' : undefined"><Icon :name="item.icon" /><span>{{ item.title }}</span></a></nav>
      <div class="history"><span class="sidebar-section-label">最近会话</span><button v-for="item in state.sessions.slice(0, 6)" :key="item.id" :class="{ selected: route.startsWith('/sessions/') && session.id === item.id }" @click="selectSession(item.id)"><span class="history-dot"></span><span>{{ item.title }}</span></button></div>
      <div class="sidebar-footer"><span class="sidebar-footer-note">文档与任务状态以接口为准</span></div>
    </aside>
    <div class="main-shell" :inert="!!source && overlayMode">
      <header class="topbar"><div class="breadcrumbs"><button class="mobile-menu quiet" aria-label="打开导航" @click="menuOpen = true"><Icon name="list-checks" /></button><span>掌柜智元</span><span class="breadcrumb-divider">/</span><strong>{{ title }}</strong></div><div class="topbar-actions"><span class="prototype-badge"><span></span>企业 AI 工作台</span><a class="figma-link" href="https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=23-109" target="_blank" rel="noreferrer">设计稿 <Icon name="chevron-right" :size="15" /></a><img class="topbar-avatar" src="/zhanggui-icon.png" width="32" height="32" alt="掌柜智元图标" /></div></header>
      <main id="main-content" tabindex="-1">
        <section v-if="missingSession" class="page-view empty-state"><h1>当前原型中没有这段会话</h1><p>原型记录仅保存在当前页面内，刷新后会重置。正式接入后由后端归档恢复。</p><button class="button secondary" @click="navigate('/workspace')">返回工作台</button></section>
        <DocumentView v-else-if="route.startsWith('/knowledge/documents/')" :document-id="documentId" />
        <KnowledgeView v-else-if="active === '/knowledge'" :selected-citation-id="source?.id" @citation="showSource" />
        <ServiceView v-else-if="active === '/service'" :selected-citation-id="source?.id" @citation="showSource" />
        <TasksView v-else-if="active === '/tasks'" :run-id="runId" :selected-citation-id="source?.id" @citation="showSource" />
        <ChatView v-else :analytics="active === '/analytics'" :selected-citation-id="source?.id" @citation="showSource" />
      </main>
    </div>
    <Transition name="reference">
      <div v-if="source" :class="['reference-layer', { 'drawer-overlay': overlayMode }]" @click.self="closeSource()">
        <aside ref="drawer" class="source-drawer" :role="overlayMode ? 'dialog' : 'complementary'" :aria-modal="overlayMode ? true : undefined" aria-labelledby="source-title" tabindex="-1">
          <div class="drawer-heading"><span class="eyebrow plain">{{ isArchivedDocumentId(source.documentId) ? '已归档文档引用' : '引用来源' }}</span><button class="quiet" aria-label="关闭来源" @click="closeSource()"><Icon name="x" /></button></div>
          <div class="source-body"><span class="file-icon"><Icon name="book-open" :size="24" /></span><h2 id="source-title">{{ source.title }}</h2><p class="source-section">{{ source.section }}</p><p v-if="source.pageStart !== undefined || source.pageEnd !== undefined" class="source-pages">{{ source.pageStart !== undefined && source.pageEnd !== undefined && source.pageStart !== source.pageEnd ? `第 ${source.pageStart}–${source.pageEnd} 页` : `第 ${source.pageStart ?? source.pageEnd} 页` }}</p><blockquote>{{ source.text }}</blockquote><div class="source-note"><Icon name="file-text" /><span>{{ isArchivedDocumentId(source.documentId) ? '已归档文档' : '历史或未归档引用' }}<br /><small>{{ isArchivedDocumentId(source.documentId) ? '可打开文档详情查看发布状态与版本记录' : '该引用未关联当前平台归档文档，不提供详情正文' }}</small></span></div><button class="button secondary" @click="navigate(`/knowledge/documents/${source.documentId}`)">查看文档详情 <Icon name="chevron-right" :size="16" /></button></div>
        </aside>
      </div>
    </Transition>
    <Transition name="toast"><div v-if="state.notice" class="toast" role="status" aria-live="polite"><Icon name="check" :size="18" />{{ state.notice }}</div></Transition>
  </div>
</template>
