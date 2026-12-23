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
  const path = route.value.split('?')[0] ?? ''
  if (path === '/workspace' || path.startsWith('/sessions/') || path.startsWith('/knowledge') || path.startsWith('/analytics') || path.startsWith('/service')) return '/workspace'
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
  ...workbenchNavigation.map(item => ({ id: item.path, label: item.title, href: `#${item.path}`, count: null })),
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
  <header class="topbar topbar-layered" :inert="modal">
    <div class="topbar-primary-row">
      <div class="topbar-brand-group">
        <slot name="leading" />
        <a class="brand" :href="`#${catalogRoute}`" aria-label="掌柜智元商品目录"><img src="/zhanggui-icon.png" width="30" height="30" alt="" /><span class="brand-title">掌柜智元</span><span class="brand-tag">V2.0</span></a>
      </div>
      <div class="topbar-right">
        <form v-if="!workspaceRoute" class="search-box" role="search" @submit.prevent="search"><Icon name="search" :size="15" /><input v-model="query" type="search" maxlength="200" aria-label="确定性商品搜索" placeholder="搜索商品、品牌、型号…" /><button v-if="query" class="search-clear" type="button" aria-label="清空关键词并搜索" @click="query = ''; search()">×</button></form>
        <slot name="session" />
        <WorkbenchThemeMenu />
        <CommandPalette :links="links" :disabled="modal" />
        <details v-if="auth.user" class="account-menu" @toggle="syncDetailsOverlay($event, accountOverlay)" @keydown.esc="event => { event.preventDefault(); (event.currentTarget as HTMLDetailsElement).open=false }">
          <summary :aria-label="`当前用户：${auth.user.display_name}`">
            <span class="account-avatar-wrap">
              <img v-if="auth.user.avatar_url" class="account-avatar account-avatar-image" :src="auth.user.avatar_url" alt="" />
              <span v-else class="account-avatar" aria-hidden="true">{{ auth.user.display_name.trim().slice(0, 1) || '用' }}</span>
              <span class="account-online-dot" aria-hidden="true"></span>
            </span>
            <span class="account-identity">
              <span class="account-name">{{ auth.user.display_name }}</span>
              <span :class="['account-role-pill', { 'is-admin': auth.user.permissions.includes('accounts.manage') }]">{{ auth.user.permissions.includes('accounts.manage') ? '超管' : '成员' }}</span>
            </span>
            <Icon class="account-chevron" name="chevron-down" :size="14" />
          </summary>
          <nav aria-label="用户账号菜单">
            <div class="account-menu-header">
              <strong>{{ auth.user.display_name }}</strong>
              <small>@{{ auth.user.username }} · {{ auth.user.permissions.includes('accounts.manage') ? '超级管理员' : '普通用户' }}</small>
            </div>
            <a href="#/account">账号中心</a>
            <a v-if="auth.user.permissions.includes('accounts.manage')" href="#/admin/accounts">账号与角色管理</a>
            <div class="account-menu-divider"></div>
            <button type="button" class="account-logout-btn" @click="logout">退出应用登录</button>
          </nav>
        </details>
        <slot name="actions" />
      </div>
    </div>
    <nav ref="track" class="pill-track topbar-nav-row" aria-label="工作台导航"><a v-for="tab in tabs" :key="tab.id" class="pill-btn tactile" :href="tab.href" :aria-current="active === tab.id ? 'page' : undefined">{{ tab.label }}<span v-if="tab.count !== null" class="badge-count">{{ tab.count }}</span></a></nav>
  </header>
</template>

<style scoped>
.account-menu { position: relative; flex-shrink: 0; }
.account-menu summary {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 220px;
  padding: 4px 10px 4px 5px;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-pill);
  background: var(--color-surface);
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.06), var(--rim-light);
  cursor: pointer;
  transition: border-color var(--dur-micro) var(--ease-micro), box-shadow var(--dur-micro) var(--ease-micro), background-color var(--dur-micro) var(--ease-micro);
}
.account-menu summary::-webkit-details-marker { display: none; }
.account-menu summary:hover {
  border-color: var(--color-primary-border);
  box-shadow: 0 4px 12px -2px var(--color-primary-halo), var(--rim-light);
}
.account-avatar-wrap { position: relative; display: inline-flex; flex: 0 0 28px; width: 28px; height: 28px; }
.account-avatar {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--color-primary) 0%, #3b82f6 100%);
  color: #ffffff;
  font-size: 12px;
  font-weight: 700;
  box-shadow: 0 2px 6px var(--color-primary-halo);
}
.account-avatar-image { object-fit: cover; background: var(--color-surface-subtle); }
.account-online-dot {
  position: absolute;
  right: -1px;
  bottom: -1px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #10b981;
  border: 2px solid var(--color-surface);
}
.account-identity { display: inline-flex; align-items: center; gap: 6px; min-width: 0; }
.account-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 96px;
}
.account-role-pill {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--color-secondary);
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.account-role-pill.is-admin {
  color: var(--color-primary);
  background: var(--color-selected);
  border-color: var(--color-primary-border);
}
.account-chevron { color: var(--color-muted); flex-shrink: 0; transition: transform var(--dur-micro) var(--ease-micro); }
.account-menu[open] .account-chevron { transform: rotate(180deg); }
.account-menu nav {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 60;
  min-width: 212px;
  padding: 8px;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-floating), var(--rim-light);
}
.account-menu-header {
  padding: 8px 10px 10px;
  margin-bottom: 6px;
  border-bottom: 1px solid var(--color-border);
  display: grid;
  gap: 2px;
}
.account-menu-header strong { font-size: 13.5px; color: var(--color-text); }
.account-menu-header small { font-size: 11.5px; color: var(--color-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-menu-divider { height: 1px; background: var(--color-border); margin: 6px 4px; }
.account-menu a, .account-menu button {
  display: block;
  width: 100%;
  padding: 9px 10px;
  border-radius: var(--radius-control);
  color: var(--color-text);
  background: transparent;
  border: 0;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
.account-menu a:hover, .account-menu button:hover { color: var(--color-primary); background: var(--color-selected); }
.account-menu .account-logout-btn:hover { color: var(--color-danger, #be123c); background: var(--color-danger-bg, #fff1f2); }
.account-menu summary:focus-visible, .account-menu a:focus-visible, .account-menu button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
</style>
