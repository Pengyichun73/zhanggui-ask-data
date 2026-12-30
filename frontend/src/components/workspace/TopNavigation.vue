<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import WorkbenchThemeMenu from './WorkbenchThemeMenu.vue'
import CommandPalette from './CommandPalette.vue'
import MotionDrawer from '../ui/MotionDrawer.vue'
import MotionPopover from '../ui/MotionPopover.vue'
import { comparisonHref, selection } from '../../features/catalog/selection-store'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { readCatalogAccess } from '../../services/catalog-management'
import { readAdminAccess } from '../../services/admin'
import { prefetchPage } from '../../services/page-loaders'
import { administrationLinks, catalogRoute } from '../../services/navigation'
import { catalogEnabled } from '../../features/catalog/features'
import { auth, logout } from '../../services/auth'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
import { useSlidingIndicator } from '../../services/sliding-indicator'

const props = withDefaults(defineProps<{ opened?: boolean; modal?: boolean; assistantAvailable?: boolean }>(), {
  opened: false,
  modal: false,
  assistantAvailable: true,
})
defineEmits<{ toggle: [event: MouseEvent] }>()

const root = ref<HTMLElement>()
const navCenter = ref<HTMLElement>()
const selectionOpen = ref(false)
const accountOpen = ref(false)
const selectionBtn = ref<HTMLButtonElement>()
const accountBtn = ref<HTMLButtonElement>()
const mobileOpen = ref(false)
const mobileBtn = ref<HTMLButtonElement>()

const selectionOverlay = Symbol('nav-selection')
const accountOverlay = Symbol('nav-account')
const mobileOverlay = Symbol('nav-mobile')

const route = ref(window.location.hash.slice(1) || '/workspace')
const access = useCatalogRead(readCatalogAccess, () => (route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-access'))
const admin = useCatalogRead(readAdminAccess, () => (route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-admin'))

const currentPath = computed(() => route.value.split('?')[0] || '/workspace')

const selectionTotal = computed(() => selection.compareIds.length + selection.items.length)
const compareLink = computed(() => comparisonHref())

const adminSubItems = computed(() => {
  return administrationLinks(admin.data.value?.permissions ?? auth.user?.permissions ?? [], access.data.value?.can_manage)
    .map(link => ({ label: link.title, path: link.path, href: `#${link.path}`, hint: link.hint, group: link.group === '业务台账（只读）' ? 'records' : 'governance' }))
})

const showAdminMenu = computed(() => adminSubItems.value.length > 0)

const activeGroup = computed(() => {
  const path = currentPath.value
  if (path === '/workspace' || path.startsWith('/sessions/') || path.startsWith('/analytics') || path.startsWith('/service')) return 'workspace'
  if (path.startsWith('/catalog/compare') || path.startsWith('/catalog/selection')) return 'selection'
  if (path === '/tasks' || path.startsWith('/tasks/') || path === '/mcp' || path.startsWith('/knowledge')) return 'ops'
  if (path.startsWith('/orders')) return 'orders'
  if (path.startsWith('/catalog/manage') || path.startsWith('/admin')) return 'admin'
  if (path.startsWith('/catalog')) return 'catalog'
  return ''
})

const navIndicator = useSlidingIndicator(
  navCenter,
  ':scope > a[aria-current="page"], :scope > .v2-nav-dropdown.is-active > .v2-nav-dropdown-trigger',
  [currentPath, activeGroup, selectionTotal],
)

function isPathActive(target: string) {
  const path = currentPath.value
  if (target === '/knowledge/governance') return path.startsWith('/knowledge')
  if (target === '/tasks') return path === '/tasks' || path.startsWith('/tasks/')
  if (target === '/catalog') return path === '/catalog' || path.startsWith('/catalog/sku/')
  if (target === '/admin') return path === '/admin'
  return path === target || path.startsWith(`${target}/`)
}

const links = computed(() => [
  { title: 'AI 工作台', path: '/workspace' },
  ...(catalogEnabled
    ? [
        { title: '商品目录', path: catalogRoute },
        { title: '规格对比', path: compareLink.value.slice(1) },
        { title: '选型清单', path: '/catalog/selection' },
      ]
    : []),
  { title: '任务记录', path: '/tasks' },
  { title: 'MCP 接入', path: '/mcp' },
  { title: '我的订单', path: '/orders' },
  { title: '个人资料', path: '/account' },
  ...adminSubItems.value.map(item => ({ title: item.label, path: item.path })),
])

function closeAllMenus() {
  selectionOpen.value = false
  accountOpen.value = false
  mobileOpen.value = false
  releaseOverlay(selectionOverlay)
  releaseOverlay(accountOverlay)
  releaseOverlay(mobileOverlay)
}

function toggleSelectionMenu() {
  if (selectionOpen.value) {
    selectionOpen.value = false
    releaseOverlay(selectionOverlay)
    return
  }
  claimOverlay(selectionOverlay, () => {
    selectionOpen.value = false
    releaseOverlay(selectionOverlay)
  })
  selectionOpen.value = true
}

function toggleAccountMenu() {
  if (accountOpen.value) {
    accountOpen.value = false
    releaseOverlay(accountOverlay)
    return
  }
  claimOverlay(accountOverlay, () => {
    accountOpen.value = false
    releaseOverlay(accountOverlay)
  })
  accountOpen.value = true
}

function toggleMobile() {
  if (mobileOpen.value) {
    mobileOpen.value = false
    releaseOverlay(mobileOverlay)
    return
  }
  claimOverlay(mobileOverlay, () => {
    mobileOpen.value = false
    releaseOverlay(mobileOverlay)
  })
  mobileOpen.value = true
}

function navigateTo(href: string) {
  closeAllMenus()
  if (window.location.hash !== href) {
    window.location.hash = href
  }
}

function syncRoute() {
  closeAllMenus()
  route.value = window.location.hash.slice(1) || '/workspace'
}

function outsideClick(event: PointerEvent) {
  if (event.target instanceof Node && root.value && !root.value.contains(event.target)) {
    closeAllMenus()
  }
}

function onWindowKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  if (selectionOpen.value) {
    event.preventDefault()
    selectionOpen.value = false
    releaseOverlay(selectionOverlay)
    selectionBtn.value?.focus({ preventScroll: true })
    return
  }
  if (accountOpen.value) {
    event.preventDefault()
    accountOpen.value = false
    releaseOverlay(accountOverlay)
    accountBtn.value?.focus({ preventScroll: true })
    return
  }
  if (mobileOpen.value) {
    event.preventDefault()
    mobileOpen.value = false
    releaseOverlay(mobileOverlay)
    mobileBtn.value?.focus({ preventScroll: true })
  }
}

onMounted(() => {
  syncRoute()
  window.addEventListener('hashchange', syncRoute)
  document.addEventListener('pointerdown', outsideClick)
  window.addEventListener('keydown', onWindowKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', syncRoute)
  document.removeEventListener('pointerdown', outsideClick)
  window.removeEventListener('keydown', onWindowKeydown)
  closeAllMenus()
})

watch(() => props.modal, value => {
  if (value) closeAllMenus()
})
</script>

<template>
  <div ref="root" class="v2-topbar-shell" @pointerover="prefetchPage" @focusin="prefetchPage" :inert="modal">
    <header class="topbar v2-topbar">
      <!-- Left: Brand -->
      <div class="v2-topbar-left">
        <slot name="leading" />
        <a class="v2-brand" :href="`#${catalogRoute}`" aria-label="掌柜智元商品目录">
          <img src="/zhanggui-icon.png" width="28" height="28" alt="" />
          <span class="v2-brand-title">掌柜智元</span>
          <span class="v2-brand-tag">V2.0</span>
        </a>
      </div>

      <!-- Center: 6 Domain-Grouped Primary Items (Zero Wrap on >= 1024px) -->
      <nav ref="navCenter" class="v2-nav-center has-sliding-indicator" aria-label="主导航">
        <span
          class="sliding-indicator v2-nav-indicator"
          :class="{ 'is-animated': navIndicator.animated.value }"
          :style="navIndicator.style.value"
          aria-hidden="true"
        ></span>
        <a
          v-if="catalogEnabled"
          :class="['v2-nav-item', 'tactile', { 'is-active': activeGroup === 'catalog' }]"
          :href="`#${catalogRoute}`"
          :aria-current="activeGroup === 'catalog' ? 'page' : undefined"
        >
          商品目录
        </a>

        <div
          v-if="catalogEnabled"
          :class="['v2-nav-dropdown', { 'is-active': activeGroup === 'selection', 'is-open': selectionOpen }]"
        >
          <button
            ref="selectionBtn"
            type="button"
            class="v2-nav-dropdown-trigger"
            aria-haspopup="menu"
            :aria-expanded="selectionOpen"
            @click="toggleSelectionMenu"
          >
            <span>选型对比</span>
            <span class="v2-nav-badge">{{ selectionTotal }}</span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <MotionPopover :open="selectionOpen" class="v2-dropdown-panel" role="menu" aria-label="选型对比菜单">
            <span class="v2-dropdown-group-label">商品选型工具</span>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/compare') }]"
              :href="compareLink"
              @click="closeAllMenus"
            >
              <span>规格对比</span>
              <span class="v2-nav-badge">{{ selection.compareIds.length }}</span>
            </a>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/selection') }]"
              href="#/catalog/selection"
              @click="closeAllMenus"
            >
              <span>选型清单</span>
              <span class="v2-nav-badge">{{ selection.items.length }}</span>
            </a>
          </MotionPopover>
        </div>

        <a class="v2-nav-item tactile" href="#/workspace" :aria-current="activeGroup === 'workspace' ? 'page' : undefined">AI 工作台</a>
        <a class="v2-nav-item tactile" href="#/tasks" :aria-current="isPathActive('/tasks') ? 'page' : undefined">任务记录</a>
      </nav>
      <div class="v2-topbar-right">

        <a
          :class="['v2-nav-item', 'tactile', { 'is-active': activeGroup === 'orders' }]"
          href="#/orders"
          :aria-current="activeGroup === 'orders' ? 'page' : undefined"
        >
          我的订单
        </a>

        <a v-if="showAdminMenu" :href="adminSubItems[0]?.href" :class="['v2-nav-item', { 'is-active': activeGroup === 'admin' }]">管理中心</a>
        <slot name="session" />
        <a class="v2-nav-item" href="#/mcp">MCP 接入</a>
        <WorkbenchThemeMenu />
        <CommandPalette :links="links" :disabled="modal" />

        <div
          v-if="auth.user"
          :class="['v2-account-menu', { 'is-open': accountOpen }]"
        >
          <button
            ref="accountBtn"
            type="button"
            class="v2-account-trigger"
            aria-haspopup="menu"
            :aria-expanded="accountOpen"
            :aria-label="`当前用户：${auth.user.display_name}`"
            @click="toggleAccountMenu"
          >
            <span class="v2-avatar-wrap">
              <img v-if="auth.user.avatar_url" class="v2-avatar v2-avatar-image" :src="auth.user.avatar_url" alt="" />
              <span v-else class="v2-avatar" aria-hidden="true">{{ auth.user.display_name.trim().slice(0, 1) || '用' }}</span>
              <span class="v2-online-dot" aria-hidden="true"></span>
            </span>
            <span class="v2-account-name">{{ auth.user.display_name }}</span>
            <span :class="['v2-role-pill', { 'is-admin': auth.user.permissions.includes('accounts.manage') }]">
              {{ auth.user.permissions.includes('accounts.manage') ? '超管' : '成员' }}
            </span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <MotionPopover :open="accountOpen" class="v2-account-panel" role="menu" aria-label="用户账号菜单">
            <div class="v2-account-header">
              <strong>{{ auth.user.display_name }}</strong>
              <small>@{{ auth.user.username }} · {{ auth.user.permissions.includes('accounts.manage') ? '超级管理员' : '普通成员' }}</small>
            </div>
            <a class="v2-dropdown-link" href="#/account" @click="closeAllMenus">个人资料与头像</a>
            <a
              v-if="auth.user.permissions.includes('accounts.manage')"
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/admin/accounts') }]"
              href="#/admin/accounts"
              @click="closeAllMenus"
            >
              <span>账号与角色管理</span>
              <small>超管</small>
            </a>
            <div class="v2-dropdown-divider"></div>
            <button type="button" class="v2-dropdown-link v2-logout-btn" @click="() => { closeAllMenus(); logout() }">
              退出应用登录
            </button>
          </MotionPopover>
        </div>

        <slot name="actions" />

        <button
          ref="mobileBtn"
          type="button"
          class="v2-tool-btn icon-only v2-mobile-trigger tactile"
          aria-label="展开导航菜单"
          :aria-expanded="mobileOpen"
          aria-controls="v2-mobile-nav-drawer"
          @click="toggleMobile"
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M2.5 4h11M2.5 8h11M2.5 12h11" stroke-linecap="round" />
          </svg>
        </button>
      </div>
    </header>

    <!-- Mobile / Narrow Screen Drawer (< 960px) -->
    <MotionDrawer :open="mobileOpen" side="left" labelled-by="v2-mobile-nav-heading" @close="closeAllMenus">
      <nav id="v2-mobile-nav-drawer" class="v2-mobile-drawer" aria-label="窄屏导航抽屉">
        <div class="v2-mobile-drawer-head">
          <strong id="v2-mobile-nav-heading">导航菜单</strong>
          <button type="button" class="v2-tool-btn icon-only" aria-label="关闭导航菜单" autofocus @click="closeAllMenus">✕</button>
        </div>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'workspace' }]" @click="navigateTo('#/workspace')">
            <span>AI 工作台</span>
        </button>
        <template v-if="catalogEnabled">
          <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'catalog' }]" @click="navigateTo(`#${catalogRoute}`)">
            <span>商品目录</span>
          </button>
          <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/compare') }]" @click="navigateTo(compareLink)">
            <span>规格对比</span><span class="v2-nav-badge">{{ selection.compareIds.length }}</span>
          </button>
          <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/selection') }]" @click="navigateTo('#/catalog/selection')">
            <span>选型清单</span><span class="v2-nav-badge">{{ selection.items.length }}</span>
          </button>
        </template>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/tasks') }]" @click="navigateTo('#/tasks')">
          <span>任务记录</span>
        </button>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/mcp') }]" @click="navigateTo('#/mcp')">
          <span>MCP 接入</span>
        </button>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'orders' }]" @click="navigateTo('#/orders')">
          <span>我的订单</span>
        </button>
        <template v-if="showAdminMenu && adminSubItems.length">
          <div class="v2-dropdown-divider"></div>
          <span class="v2-dropdown-group-label">管理中心</span>
          <button
            v-for="item in adminSubItems"
            :key="item.path"
            type="button"
            :class="['v2-dropdown-link', { 'is-active': isPathActive(item.path) }]"
            @click="navigateTo(item.href)"
          >
            <span>{{ item.label }}</span><small>{{ item.hint }}</small>
          </button>
        </template>
      </nav>
    </MotionDrawer>
  </div>
</template>

<style scoped>
.v2-topbar-shell {
  position: sticky;
  top: 0;
  z-index: 50;
  width: 100%;
  flex-shrink: 0;
}

.v2-topbar {
  position: relative;
  width: 100%;
  height: 60px;
  min-height: 60px;
  max-height: 60px;
  padding: 0 22px;
  background: var(--color-header-glass);
  backdrop-filter: blur(14px) saturate(140%);
  -webkit-backdrop-filter: blur(14px) saturate(140%);
  border: 0;
  border-bottom: 1px solid var(--color-border);
  border-radius: 0;
  box-shadow: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: nowrap;
}

.v2-topbar-left {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex: 0 0 auto;
  min-width: 0;
}

.v2-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  color: var(--color-text);
  white-space: nowrap;
  flex-shrink: 0;
}
.v2-brand img {
  border-radius: 7px;
  object-fit: contain;
  flex-shrink: 0;
  box-shadow: none;
}
.v2-brand-title {
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.02em;
  letter-spacing: -0.01em;
  white-space: nowrap;
}
.v2-brand-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--color-selected);
  color: var(--color-primary-hover);
  border: 1px solid var(--color-primary-border);
  white-space: nowrap;
}

.v2-nav-center {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  flex: 1 1 auto;
  min-width: 0;
  flex-wrap: nowrap;
}

.v2-nav-center > .v2-nav-item,
.v2-nav-center > .v2-nav-dropdown {
  position: relative;
  z-index: 1;
}

.v2-nav-indicator {
  border-radius: 6px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  box-shadow: var(--rim-light);
}

.v2-nav-indicator::after {
  content: '';
  position: absolute;
  inset-inline: 10px;
  bottom: 2px;
  height: 2px;
  border-radius: 999px;
  background: var(--color-primary);
}

.v2-nav-item,
.v2-nav-dropdown-trigger {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 34px;
  padding: 0 11px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  user-select: none;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.v2-nav-item:hover,
.v2-nav-dropdown-trigger:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.v2-nav-item.is-active,
.v2-nav-item[aria-current="page"],
.v2-nav-dropdown.is-active > .v2-nav-dropdown-trigger {
  background: var(--color-selected);
  color: var(--color-primary-hover);
  border-color: var(--color-primary-border);
  font-weight: 600;
}
.v2-nav-center.has-sliding-indicator > .v2-nav-item.is-active,
.v2-nav-center.has-sliding-indicator > .v2-nav-item[aria-current="page"],
.v2-nav-center.has-sliding-indicator > .v2-nav-dropdown.is-active > .v2-nav-dropdown-trigger {
  background: transparent;
  border-color: transparent;
}

.v2-nav-badge {
  display: inline-grid;
  place-items: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.v2-nav-dropdown.is-active .v2-nav-badge {
  background: var(--color-selected);
  color: var(--color-primary-hover);
}

.v2-chevron {
  width: 13px;
  height: 13px;
  color: var(--color-muted);
  transition: transform var(--duration-release) var(--ease-tactile);
  flex-shrink: 0;
}
.v2-nav-dropdown.is-open .v2-chevron,
.v2-account-menu.is-open .v2-chevron {
  transform: rotate(180deg);
}

.v2-nav-dropdown {
  position: relative;
  flex-shrink: 0;
}

.v2-nav-dropdown :deep(.v2-dropdown-panel) {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 80;
  min-width: 224px;
  padding: 6px;
  background: var(--color-surface-elevated);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-floating), var(--rim-light);
  display: grid;
  gap: 2px;
}

.v2-dropdown-group-label {
  padding: 6px 10px 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--color-muted);
  letter-spacing: 0.03em;
}

.v2-dropdown-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 120ms ease, color 120ms ease;
}
.v2-dropdown-link:hover {
  background: var(--color-surface-subtle);
  color: var(--color-primary-hover);
}
.v2-dropdown-link.is-active {
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-weight: 600;
}
.v2-dropdown-link small {
  font-size: 11.5px;
  color: var(--color-muted);
  font-weight: 400;
}

.v2-dropdown-divider {
  height: 1px;
  background: var(--color-border);
  margin: 4px 6px;
}

.v2-topbar-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  flex-wrap: nowrap;
}

.v2-tool-btn {
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.v2-tool-btn:hover {
  background: var(--color-canvas);
  border-color: var(--color-secondary);
  color: var(--color-text);
}
.v2-tool-btn.icon-only {
  width: 34px;
  padding: 0;
}

.v2-account-menu {
  position: relative;
  flex-shrink: 0;
}
.v2-account-trigger {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  padding: 0 9px 0 4px;
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  background: var(--color-surface);
  cursor: pointer;
  white-space: nowrap;
  transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.v2-account-trigger:hover {
  border-color: var(--color-secondary);
  background: var(--color-canvas);
}

.v2-avatar-wrap {
  position: relative;
  width: 24px;
  height: 24px;
  flex-shrink: 0;
}
.v2-avatar {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 11.5px;
  font-weight: 700;
  display: grid;
  place-items: center;
}
.v2-avatar-image {
  object-fit: cover;
  background: var(--color-surface-subtle);
}
.v2-online-dot {
  position: absolute;
  right: -1px;
  bottom: -1px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--color-success);
  border: 2px solid var(--color-surface);
}
.v2-account-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
  max-width: 76px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.v2-role-pill {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border: 1px solid var(--color-border);
}
.v2-role-pill.is-admin {
  background: var(--color-selected);
  color: var(--color-primary-hover);
  border-color: var(--color-primary-border);
}
.v2-account-menu :deep(.v2-account-panel) {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 80;
  min-width: 212px;
  padding: 6px;
  background: var(--color-surface-elevated);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-floating), var(--rim-light);
}
.v2-account-header {
  padding: 8px 10px;
  border-bottom: 1px solid var(--color-border);
  margin-bottom: 4px;
}
.v2-account-header strong {
  display: block;
  font-size: 13px;
  color: var(--color-text);
}
.v2-account-header small {
  display: block;
  font-size: 11.5px;
  color: var(--color-muted);
  margin-top: 2px;
}
.v2-logout-btn {
  color: var(--color-danger);
}
.v2-logout-btn:hover {
  background: var(--color-danger-bg);
  color: var(--color-danger);
}

.v2-mobile-trigger {
  display: none;
}

.v2-mobile-drawer {
  padding: 16px;
  display: grid;
  gap: 6px;
  align-content: start;
  min-height: 100%;
}
.v2-mobile-drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  margin-bottom: 4px;
  border-bottom: 1px solid var(--color-border);
}
.v2-mobile-drawer-head strong {
  font-size: 15px;
  color: var(--color-text);
}
.v2-mobile-drawer .v2-dropdown-link {
  min-height: var(--layout-touch-target);
}

@media (max-width: 1120px) {
  .v2-topbar {
    padding: 0 14px;
    gap: 10px;
  }
  .v2-brand-tag {
    display: none;
  }
  .v2-nav-item,
  .v2-nav-dropdown-trigger {
    padding: 0 9px;
    font-size: 12.5px;
  }
}

@media (max-width: 1240px) {
  .v2-nav-center {
    display: none;
  }
  .v2-mobile-trigger {
    display: inline-flex;
  }
}
@media (max-width: 767px) {
  .v2-topbar-right > .v2-nav-item, .v2-topbar-right > .v2-nav-dropdown { display: none; }
  .v2-account-name, .v2-role-pill { display: none; }
}
</style>
