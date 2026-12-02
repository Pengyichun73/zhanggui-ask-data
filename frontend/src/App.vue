<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
const onRoute = () => { route.value = window.location.hash.slice(1) || '/workspace'; menuOpen.value = false; source.value = undefined }
window.addEventListener('hashchange', onRoute)
onBeforeUnmount(() => window.removeEventListener('hashchange', onRoute))
const navigation = [{ path: '/workspace', title: '工作台', icon: 'layout-dashboard' }, { path: '/knowledge', title: '知识库', icon: 'book-open' }, { path: '/analytics', title: '智能问数', icon: 'chart-column' }, { path: '/service', title: '客服办理', icon: 'headset' }, { path: '/tasks', title: '任务记录', icon: 'list-checks' }]
const active = computed(() => route.value.startsWith('/sessions/') ? '/workspace' : navigation.find(item => route.value.startsWith(item.path))?.path ?? '/workspace')
const title = computed(() => route.value.startsWith('/sessions/') ? '会话详情' : route.value.startsWith('/knowledge/documents/') ? '文档详情' : route.value.startsWith('/tasks/') ? '任务详情' : navigation.find(item => item.path === active.value)?.title)
const documentId = computed(() => route.value.split('/')[3] ?? '')
const runId = computed(() => route.value.startsWith('/tasks/') ? route.value.split('/')[2] : undefined)
const missingSession = computed(() => route.value.startsWith('/sessions/') && !state.sessions.some(item => item.id === route.value.split('/')[2]))
watch(route, value => { if (value.startsWith('/sessions/')) { const id = value.split('/')[2]; if (state.sessions.some(item => item.id === id)) state.sessionId = id! } }, { immediate: true })
function showSource(citation: Citation) { source.value = citation }
</script>

<template>
  <div class="app-shell">
    <button v-if="menuOpen" class="sidebar-scrim" aria-label="关闭导航" @click="menuOpen = false"></button>
    <aside :class="['sidebar', { 'mobile-open': menuOpen }]">
      <a class="brand" href="#/workspace"><img class="brand-mark" src="/zhanggui-icon.png" width="36" height="36" alt="" /><span><strong>掌柜智元</strong><small>企业 AI 工作台</small></span></a>
      <button class="new-conversation" @click="createSession(); menuOpen = false"><span>＋</span>新建会话</button>
      <nav aria-label="主要导航"><a v-for="item in navigation" :key="item.path" :href="`#${item.path}`" :class="{ active: active === item.path }" :aria-current="active === item.path ? 'page' : undefined"><Icon :name="item.icon" /><span>{{ item.title }}</span></a></nav>
      <div class="history"><span class="sidebar-section-label">最近会话</span><button v-for="item in state.sessions.slice(0, 6)" :key="item.id" :class="{ selected: route.startsWith('/sessions/') && session.id === item.id }" @click="selectSession(item.id)"><span class="history-dot"></span><span>{{ item.title }}</span></button></div>
      <div class="sidebar-footer"><span class="sidebar-footer-note">文档与任务状态以接口为准</span></div>
    </aside>
    <div class="main-shell">
      <header class="topbar"><div class="breadcrumbs"><button class="mobile-menu quiet" aria-label="打开导航" @click="menuOpen = true"><Icon name="list-checks" /></button><span>掌柜智元</span><span class="breadcrumb-divider">/</span><strong>{{ title }}</strong></div><div class="topbar-actions"><span class="prototype-badge"><span></span>企业 AI 工作台</span><a class="figma-link" href="https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/?node-id=23-109" target="_blank" rel="noreferrer">设计稿 <Icon name="chevron-right" :size="15" /></a><img class="topbar-avatar" src="/zhanggui-icon.png" width="32" height="32" alt="掌柜智元图标" /></div></header>
      <main id="main-content">
        <section v-if="missingSession" class="page-view empty-state"><h1>当前原型中没有这段会话</h1><p>原型记录仅保存在当前页面内，刷新后会重置。正式接入后由后端归档恢复。</p><button class="button secondary" @click="navigate('/workspace')">返回工作台</button></section>
        <DocumentView v-else-if="route.startsWith('/knowledge/documents/')" :document-id="documentId" />
        <KnowledgeView v-else-if="active === '/knowledge'" @citation="showSource" />
        <ServiceView v-else-if="active === '/service'" @citation="showSource" />
        <TasksView v-else-if="active === '/tasks'" :run-id="runId" @citation="showSource" />
        <ChatView v-else :analytics="active === '/analytics'" @citation="showSource" />
      </main>
    </div>
    <div v-if="source" class="drawer-overlay" @click.self="source = undefined"><aside class="source-drawer" aria-label="文档来源"><div class="drawer-heading"><span class="eyebrow plain">{{ isArchivedDocumentId(source.documentId) ? '已归档文档引用' : '引用来源' }}</span><button class="quiet" aria-label="关闭来源" @click="source = undefined"><Icon name="x" /></button></div><span class="file-icon"><Icon name="book-open" :size="24" /></span><h2>{{ source.title }}</h2><p class="source-section">{{ source.section }}</p><blockquote>{{ source.text }}</blockquote><div class="source-note"><Icon name="file-text" /><span>{{ isArchivedDocumentId(source.documentId) ? '已归档文档' : '历史或未归档引用' }}<br /><small>{{ isArchivedDocumentId(source.documentId) ? '可打开文档详情查看发布状态与版本记录' : '该引用未关联当前平台归档文档，不提供详情正文' }}</small></span></div><button class="button secondary" @click="navigate(`/knowledge/documents/${source.documentId}`)">查看文档详情 <Icon name="chevron-right" :size="16" /></button></aside></div>
    <div v-if="state.notice" class="toast" role="status" aria-live="polite"><Icon name="check" :size="18" />{{ state.notice }}</div>
  </div>
</template>
