<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import WorkbenchThemeMenu from './WorkbenchThemeMenu.vue'
import CommandPalette from './CommandPalette.vue'
import { comparisonHref, selection } from '../../features/catalog/selection-store'
import { catalogHref, parseCatalogQuery } from '../../features/catalog/catalog-query'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { readCatalogAccess } from '../../services/catalog-management'
import { readAdminAccess } from '../../services/admin'
import { catalogRoute, workbenchNavigation } from '../../services/navigation'
import { catalogEnabled } from '../../features/catalog/features'
import { auth, logout } from '../../services/auth'
import { claimOverlay, releaseOverlay } from '../../services/overlays'

const props = withDefaults(defineProps<{ opened?: boolean; modal?: boolean; assistantAvailable?: boolean }>(), { opened: false, modal: false, assistantAvailable: true })
defineEmits<{ toggle: [event: MouseEvent] }>()
const menu = ref<HTMLDetailsElement>()
const mobileOverlay = Symbol('mobile-navigation')
const accountOverlay = Symbol('account-menu')
const route = ref(window.location.hash.slice(1))
const query = ref('')
const track = ref<HTMLElement>()
const pill = ref({ width: '0px', transform: 'translate3d(0,0,0)' })
const access = useCatalogRead(readCatalogAccess, () => route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-access')
const admin = useCatalogRead(readAdminAccess, () => route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-admin')
const workspaceRoute = computed(() => workbenchNavigation.find(item => item.path === '/workspace' && (route.value.startsWith(item.path) || ['/knowledge', '/analytics', '/service'].includes(route.value.split('?')[0] ?? '') || route.value.startsWith('/knowledge/documents/') || route.value.startsWith('/sessions/')))?.path ?? null)
const active = computed(() => {
  if (workspaceRoute.value) return workspaceRoute.value
  const path = route.value.split('?')[0] ?? ''
  if (path.startsWith('/admin')) return 'admin'
  if (path.startsWith('/orders')) return 'orders'
  if (path === '/tasks' || path.startsWith('/tasks/')) return '/tasks'
  if (path === '/mcp') return '/mcp'
  if (path.startsWith('/catalog/compare')) return 'compare'
  if (path.startsWith('/catalog/selection')) return 'selection'
  if (path.startsWith('/catalog/manage')) return 'manage'
  return 'catalog'
})
const tabs = computed(() => [
  ...(catalogEnabled ? [
  { id: 'catalog', label: '商品目录', href: `#${catalogRoute}`, count: null },
  { id: 'compare', label: '规格对比', href: comparisonHref(), count: selection.compareIds.length },
  { id: 'selection', label: '选型清单', href: '#/catalog/selection', count: selection.items.length },
  ] : []),
  ...workbenchNavigation.filter(item => ['/workspace', '/tasks', '/mcp'].includes(item.path)).map(item => ({ id: item.path, label: item.path === '/workspace' ? 'AI 工作台' : item.title, href: `#${item.path}`, count: null })),
  { id: 'orders', label: '本人订单', href: '#/orders', count: null },
  ...(access.data.value?.can_manage ? [{ id: 'manage', label: '商品管理', href: '#/catalog/manage', count: null }] : []),
  ...(admin.data.value?.can_access_admin ? [{ id: 'admin', label: '管理后台', href: '#/admin', count: null }] : []),
])
let observer: ResizeObserver | undefined
function measure() {
  const selected = track.value?.querySelector<HTMLElement>('[aria-current="page"]')
  if (selected) pill.value = { width: `${selected.offsetWidth}px`, transform: `translate3d(${selected.offsetLeft}px,0,0)` }
}
function syncRoute() {
  if (menu.value) menu.value.open = false
  route.value = window.location.hash.slice(1)
  query.value = new URLSearchParams(route.value.split('?')[1] ?? '').get('q') ?? ''
  void nextTick(measure)
}
function search() {
  let existing
  try { existing = parseCatalogQuery(new URLSearchParams(route.value.split('?')[1] ?? '')) }
  catch { existing = parseCatalogQuery(new URLSearchParams()) }
  window.location.hash = catalogHref({ ...existing, q: query.value, offset: 0 }).slice(1)
}
watch(tabs, () => void nextTick(measure), { deep: true })
function outsideMenu(event: PointerEvent) {
  if (event.target instanceof Node && menu.value && !menu.value.contains(event.target)) menu.value.open = false
}
onMounted(() => { syncRoute(); observer = new ResizeObserver(measure); if (track.value) observer.observe(track.value); window.addEventListener('hashchange', syncRoute); document.addEventListener('pointerdown', outsideMenu) })
onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('hashchange', syncRoute)
  document.removeEventListener('pointerdown', outsideMenu)
  releaseOverlay(mobileOverlay)
  releaseOverlay(accountOverlay)
})
const links = computed(() => [
  ...tabs.value.map(item => ({ title: item.label, path: item.href.slice(1) })),
])
function closeMenu(event: KeyboardEvent) {
  if (!menu.value?.open) return
  event.preventDefault()
  event.stopPropagation()
  menu.value.open = false
  menu.value.querySelector('summary')?.focus({ preventScroll: true })
}
function syncDetailsOverlay(event: Event, key: symbol) {
  const details = event.currentTarget as HTMLDetailsElement
  if (details.open) claimOverlay(key, () => { details.open = false })
  else releaseOverlay(key)
}
watch(() => props.modal, value => { if (value && menu.value) menu.value.open = false })
</script>

<template>
  <header class="topbar" :inert="modal">
    <slot name="leading" />
    <a class="brand" :href="`#${catalogRoute}`" aria-label="掌柜智元商品目录"><img src="/zhanggui-icon.png" width="30" height="30" alt="" /><span class="brand-title">掌柜智元</span><span class="brand-tag">V2.0 工作台</span></a>
    <nav ref="track" class="pill-track" aria-label="工作台导航"><span class="pill-indicator" :style="pill" aria-hidden="true"></span><a v-for="tab in tabs" :key="tab.id" class="pill-btn tactile" :href="tab.href" :aria-current="active === tab.id ? 'page' : undefined">{{ tab.label }}<span v-if="tab.count !== null" class="badge-count">{{ tab.count }}</span></a></nav>
    <details ref="menu" class="catalog-mobile-navigation" @toggle="syncDetailsOverlay($event, mobileOverlay)" @keydown.esc="closeMenu" @focusout="event => { if (menu && !menu.contains(event.relatedTarget as Node)) menu.open = false }"><summary aria-label="展开全部功能导航"><Icon name="list-checks" :size="18" /></summary><nav aria-label="全部功能"><a v-for="link in links" :key="link.path" :href="`#${link.path}`" :aria-current="route.split('?')[0] === link.path.split('?')[0] ? 'page' : undefined">{{ link.title }}</a></nav></details>
    <div class="topbar-right">
      <form v-if="!workspaceRoute" class="search-box" role="search" @submit.prevent="search"><Icon name="search" :size="16" /><input v-model="query" type="search" maxlength="200" aria-label="确定性商品搜索" placeholder="搜索商品、品牌、型号" /><button v-if="query" class="search-clear" type="button" aria-label="清空关键词并搜索" @click="query = ''; search()">×</button></form>
      <slot name="session" />
      <WorkbenchThemeMenu />
      <CommandPalette :links="links" :disabled="modal" />
      <details v-if="auth.user" class="account-menu" @toggle="syncDetailsOverlay($event, accountOverlay)" @keydown.esc="event => { event.preventDefault(); (event.currentTarget as HTMLDetailsElement).open=false }"><summary :aria-label="`当前用户：${auth.user.display_name}`"><img v-if="auth.user.avatar_url" class="account-avatar account-avatar-image" :src="auth.user.avatar_url" alt="" /><span v-else class="account-avatar" aria-hidden="true">{{ auth.user.display_name.trim().slice(0, 1) || '用' }}</span><span class="account-identity"><span>{{ auth.user.display_name }}</span><small>{{ auth.user.permissions.includes('accounts.manage') ? '超级管理员' : '普通用户' }}</small></span></summary><nav><a href="#/account">账号中心</a><a v-if="auth.user.permissions.includes('accounts.manage')" href="#/admin/accounts">账号与角色管理</a><button type="button" @click="logout">退出应用登录</button></nav></details>
      <slot name="actions" />
      <a v-if="!workspaceRoute" class="icon-btn tactile" href="#/workspace" aria-label="进入工作台"><Icon name="arrow-left" :size="16" /><span class="btn-label">工作台</span></a>
      <button v-if="assistantAvailable" id="catalog-copilot-trigger" :class="['icon-btn', 'tactile', { 'is-active': opened }]" type="button" aria-controls="catalog-copilot" :aria-expanded="opened" :aria-label="opened ? '收起伴随助手' : '展开伴随助手'" @click="$emit('toggle', $event)"><Icon name="book-open" :size="18" /><span class="btn-label">AI 助手</span></button>
    </div>
  </header>
</template>

<style scoped>
.account-menu { position: relative; }
.account-menu summary { display: flex; align-items: center; gap: 8px; min-width: 0; max-width: 176px; padding: 5px 9px 5px 6px; border: 1px solid var(--color-border); border-radius: var(--radius-pill); background: var(--color-surface-glass); cursor: pointer; }
.account-avatar { display: grid; flex: 0 0 26px; width: 26px; height: 26px; place-items: center; border-radius: 50%; background: var(--color-selected); color: var(--color-primary); font-size: 12px; font-weight: 700; }
.account-avatar-image { object-fit: cover; }
.account-identity { display: grid; min-width: 0; }
.account-menu summary .account-identity > span, .account-menu small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-menu small { color: var(--color-text-muted); }
.account-menu nav { position: absolute; top: calc(100% + 6px); right: 0; z-index: 50; min-width: 180px; padding: 8px; background: var(--color-surface-glass); border: 1px solid var(--color-border); border-radius: var(--radius-card); box-shadow: var(--shadow-floating), var(--rim-light); backdrop-filter: blur(16px) saturate(180%); -webkit-backdrop-filter: blur(16px) saturate(180%); }
.account-menu a, .account-menu button { display: block; width: 100%; padding: 10px; border-radius: var(--radius-control); color: var(--color-text); background: transparent; border: 0; text-align: left; cursor: pointer; }
.account-menu a:hover, .account-menu button:hover { color: var(--color-primary); background: var(--color-selected); }
.account-menu summary:focus-visible, .account-menu a:focus-visible, .account-menu button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
</style>
