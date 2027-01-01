<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import GlobalSelectionDock from './GlobalSelectionDock.vue'
import { currentTheme, selectTheme, themes } from '../../services/theme'
import WorkbenchThemeMenu from './WorkbenchThemeMenu.vue'
import CommandPalette from './CommandPalette.vue'
import MotionDrawer from '../ui/MotionDrawer.vue'
import MotionPopover from '../ui/MotionPopover.vue'
import { comparisonHref, loadSelection, selection } from '../../features/catalog/selection-store'
import { useAdministrationLinks } from '../../composables/useNavigationAccess'
import { prefetchPage } from '../../services/page-loaders'
import { catalogRoute, workbenchNavigation } from '../../services/navigation'
import { catalogEnabled } from '../../features/catalog/features'
import { auth, logout } from '../../services/auth'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
import { useSlidingIndicator } from '../../services/sliding-indicator'

const props = withDefaults(defineProps<{ opened?: boolean; modal?: boolean; assistantAvailable?: boolean }>(), {
  opened: false,
  modal: false,
  assistantAvailable: false,
})
defineEmits<{ toggle: [event: MouseEvent] }>()

const root = ref<HTMLElement>()
const navCenter = ref<HTMLElement>()
const selectionBtn = ref<HTMLButtonElement>()
const accountBtn = ref<HTMLButtonElement>()
const workspaceBtn = ref<HTMLButtonElement>()
const mobileBtn = ref<HTMLButtonElement>()
const menu = ref<'selection' | 'workspace' | 'account' | 'mobile'>()
const overlay = Symbol('navigation')
const workspaceTools = workbenchNavigation.filter(link => link.path !== '/workspace')

const route = ref(window.location.hash.slice(1) || '/workspace')
const administration = useAdministrationLinks()

const currentPath = computed(() => route.value.split('?')[0] || '/workspace')

const listCount = computed(() => selection.items.length || (selection.persistence === 'saved' ? 0 : '—'))
const compareLink = computed(() => comparisonHref())

const adminSubItems = computed(() => {
  return administration.value
    .map(link => ({ label: link.title, path: link.path, href: `#${link.path}`, hint: link.hint, group: link.group === '业务台账（只读）' ? 'records' : 'governance' }))
})

const showAdminMenu = computed(() => adminSubItems.value.length > 0)

const activeGroup = computed(() => {
  const path = currentPath.value
  if (path === '/workspace' || path.startsWith('/sessions/') || path.startsWith('/analytics') || path.startsWith('/service')) return 'workspace'
  if (path.startsWith('/catalog/compare') || path.startsWith('/catalog/selection')) return 'selection'
  if (path === '/tasks' || path.startsWith('/tasks/') || path === '/mcp' || path.startsWith('/knowledge')) return 'workspace'
  if (path.startsWith('/orders')) return 'orders'
  if (path.startsWith('/catalog/manage') || path.startsWith('/admin')) return 'admin'
  if (path.startsWith('/catalog')) return 'catalog'
  return ''
})

const navIndicator = useSlidingIndicator(
  navCenter,
  ':scope > a[aria-current="page"], :scope > .v2-nav-dropdown.is-active > .v2-nav-dropdown-trigger, :scope > .workspace-group > a[aria-current="page"]',
  [currentPath, activeGroup, listCount, () => selection.compareIds.length],
)

function isPathActive(target: string) {
  const path = currentPath.value
  if (target === '/knowledge/library') return path === target || path.startsWith('/knowledge/documents/')
  if (target === '/tasks') return path === '/tasks' || path.startsWith('/tasks/')
  if (target === '/catalog') return path === '/catalog' || path.startsWith('/catalog/sku/')
  if (target === '/admin') return path === '/admin'
  return path === target || path.startsWith(`${target}/`)
}

const links = computed(() => [
  ...(catalogEnabled
    ? [
        { title: '商品目录', path: catalogRoute },
        { title: '规格对比', path: compareLink.value.slice(1) },
        { title: '选型清单', path: '/catalog/selection' },
      ]
    : []),
  ...workbenchNavigation,
  { title: '我的订单', path: '/orders' },
  { title: '个人资料', path: '/account' },
  ...adminSubItems.value.map(item => ({ title: item.label, path: item.path })),
])

function closeAllMenus() {
  menu.value = undefined
  releaseOverlay(overlay)
}

function toggleMenu(name: NonNullable<typeof menu.value>) {
  if (menu.value === name) return closeAllMenus()
  claimOverlay(overlay, closeAllMenus)
  menu.value = name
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

function outsideClick(event: Event) {
  if (!menu.value || menu.value === 'mobile' || !(event.target instanceof Node)) return
  if (!root.value?.querySelector('.is-open')?.contains(event.target)) closeAllMenus()
}

function onWindowKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || !menu.value || event.defaultPrevented) return
  event.preventDefault()
  const trigger = { selection: selectionBtn, account: accountBtn, workspace: workspaceBtn, mobile: mobileBtn }[menu.value]
  closeAllMenus()
  trigger.value?.focus({ preventScroll: true })
}

onMounted(() => {
  if (catalogEnabled) loadSelection()
  syncRoute()
  window.addEventListener('hashchange', syncRoute)
  document.addEventListener('pointerdown', outsideClick)
  document.addEventListener('focusin', outsideClick)
  window.addEventListener('keydown', onWindowKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', syncRoute)
  document.removeEventListener('pointerdown', outsideClick)
  document.removeEventListener('focusin', outsideClick)
  window.removeEventListener('keydown', onWindowKeydown)
  closeAllMenus()
})

watch(() => props.modal, value => {
  if (value) closeAllMenus()
})
</script>

<template>
  <div ref="root" class="v2-topbar-shell" @pointerover="prefetchPage" @focusin="prefetchPage" :inert="modal">
    <header class="v2-topbar">
      <!-- Left: Brand -->
      <div class="v2-topbar-left">
        <slot name="leading" />
        <a class="v2-brand" :href="catalogEnabled ? `#${catalogRoute}` : '#/workspace'" :aria-label="catalogEnabled ? '掌柜智元商品目录' : '掌柜智元 AI 工作台'">
          <img src="/zhanggui-icon.png" width="28" height="28" alt="" />
          <span class="v2-brand-title">掌柜智元</span>
        </a>
      </div>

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

        <div v-if="catalogEnabled" class="v2-nav-dropdown selection-group" :class="{ 'is-active': activeGroup === 'selection', 'is-open': menu === 'selection' }">
          <button ref="selectionBtn" type="button" class="v2-nav-dropdown-trigger"
            :aria-current="activeGroup === 'selection' ? 'page' : undefined"
            :aria-expanded="menu === 'selection'" aria-controls="nav-selection" @click="toggleMenu('selection')">
            <span class="selection-name">选型</span>
            <span class="v2-nav-badge">对比 {{ selection.compareIds.length }}</span>
            <span class="v2-nav-badge">清单 {{ listCount }}</span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <MotionPopover :open="menu === 'selection'" id="nav-selection" class="v2-dropdown-panel selection-panel">
            <GlobalSelectionDock menu @navigate="closeAllMenus" />
          </MotionPopover>
        </div>

        <div class="v2-nav-dropdown workspace-group" :class="{ 'is-open': menu === 'workspace' }">
          <a class="v2-nav-item tactile" href="#/workspace" :aria-current="activeGroup === 'workspace' ? 'page' : undefined" @click="closeAllMenus">AI 工作台</a>
          <button ref="workspaceBtn" type="button" class="v2-nav-dropdown-trigger" aria-label="工作台更多入口"
            :aria-expanded="menu === 'workspace'" aria-controls="nav-workspace" @click="toggleMenu('workspace')">
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <MotionPopover :open="menu === 'workspace'" id="nav-workspace" class="v2-dropdown-panel">
            <a v-for="item in workspaceTools" :key="item.path" class="v2-dropdown-link" :href="'#' + item.path"
              :aria-current="isPathActive(item.path) ? 'page' : undefined" @click="closeAllMenus">{{ item.title }}</a>
          </MotionPopover>
        </div>
        <a class="v2-nav-item tactile" href="#/orders" :aria-current="activeGroup === 'orders' ? 'page' : undefined">我的订单</a>
      </nav>

      <div class="v2-topbar-right">
        <a v-if="showAdminMenu" :href="adminSubItems[0]?.href" class="v2-nav-item" :aria-current="activeGroup === 'admin' ? 'page' : undefined">管理中心</a>
        <slot name="session" />
        <button v-if="assistantAvailable" id="catalog-copilot-trigger" type="button" class="assistant-trigger"
          aria-controls="catalog-copilot" :aria-expanded="opened" :aria-label="opened ? '收起 AI 助手' : '展开 AI 助手'" @click="$emit('toggle', $event)">
          AI<span> 助手</span>
        </button>
        <CommandPalette :links="links" :disabled="modal" />
        <WorkbenchThemeMenu />

        <div
          v-if="auth.user"
          :class="['v2-account-menu', { 'is-open': menu === 'account' }]"
        >
          <button
            ref="accountBtn"
            type="button"
            class="v2-account-trigger"
            aria-haspopup="menu"
            :aria-expanded="menu === 'account'"
            :aria-label="`当前用户：${auth.user.display_name}`"
            @click="toggleMenu('account')"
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
          <MotionPopover :open="menu === 'account'" class="v2-account-panel" role="menu" aria-label="用户账号菜单">
            <div class="v2-account-header">
              <strong>{{ auth.user.display_name }}</strong>
              <small>@{{ auth.user.username }} · {{ auth.user.permissions.includes('accounts.manage') ? '超级管理员' : '普通成员' }}</small>
            </div>
            <a class="v2-dropdown-link" href="#/account" @click="closeAllMenus">个人资料与头像</a>
            <a
              v-if="administration.some(link => link.path === '/admin/accounts')"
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
          :aria-expanded="menu === 'mobile'"
          aria-controls="v2-mobile-nav-drawer"
          @click="toggleMenu('mobile')"
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M2.5 4h11M2.5 8h11M2.5 12h11" stroke-linecap="round" />
          </svg>
        </button>
      </div>
    </header>

    <MotionDrawer :open="menu === 'mobile'" side="left" labelled-by="v2-mobile-nav-heading" @close="closeAllMenus">
      <nav id="v2-mobile-nav-drawer" class="v2-mobile-drawer" aria-label="窄屏导航抽屉">
        <div class="v2-mobile-drawer-head">
          <strong id="v2-mobile-nav-heading">导航菜单</strong>
          <button type="button" class="v2-tool-btn icon-only" aria-label="关闭导航菜单" autofocus @click="closeAllMenus">✕</button>
        </div>
        <button v-for="item in links.filter(link => !administration.some(entry => entry.path === link.path))"
          :key="item.path" type="button"
          :class="['v2-dropdown-link', { 'is-active': isPathActive(item.path.split('?')[0]!) }]"
          :aria-current="isPathActive(item.path.split('?')[0]!) ? 'page' : undefined"
          @click="navigateTo('#' + item.path)">
          <span>{{ item.title }}</span>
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
        <div class="v2-dropdown-divider"></div>
        <label class="v2-dropdown-link">界面配色
          <select :value="currentTheme" @change="selectTheme(($event.target as HTMLSelectElement).value)">
            <option v-for="theme in themes" :key="theme.id" :value="theme.id">{{ theme.label }}</option>
          </select>
        </label>
        <button v-if="auth.user" type="button" class="v2-dropdown-link v2-logout-btn" @click="closeAllMenus(); logout()">退出应用登录</button>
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
  height: var(--header-height);
  padding: 0 var(--layout-content-inset);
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
.v2-brand-title { font-size: 16px; font-weight: 600; }
.workspace-group { display: flex; align-items: center; }
.workspace-group > .v2-nav-item { padding-right: 0; }
.workspace-group > .v2-nav-dropdown-trigger { padding: 0 8px; }
.assistant-trigger {
  flex: none;
  padding: 0 10px;
  min-height: 40px;
  color: var(--color-primary);
  border-radius: var(--radius-control);
  font-weight: 600;
}
.assistant-trigger[aria-expanded="true"], .assistant-trigger:hover { background: var(--color-selected); }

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

.v2-nav-indicator { background: transparent; border: 0; box-shadow: none; }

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
  height: 40px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  font-size: var(--font-table);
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
.workspace-group > a[aria-current="page"],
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
  height: 24px;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 12px;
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

.selection-group :deep(.selection-panel) {
  width: min(360px, calc(100vw - 24px));
  max-height: calc(100dvh - var(--header-height) - 24px);
  overflow: auto;
  overscroll-behavior: contain;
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

@media (max-width: 1350px) {
  .v2-account-name, .v2-role-pill { display: none; }
  .v2-topbar, .v2-topbar-right { gap: 6px; }
}
@media (max-width: 1160px) {
  .v2-topbar { padding-inline: 12px; }
  .v2-nav-item, .v2-nav-dropdown-trigger { padding-inline: 6px; }
  .assistant-trigger span { display: none; }
}
@media (max-width: 1080px) {
  .v2-mobile-trigger { display: inline-flex; }
  .v2-nav-center > .v2-nav-item, .v2-nav-center > .workspace-group, .v2-nav-indicator,
  .v2-topbar-right > .v2-nav-item, .v2-account-menu, .v2-topbar-right :deep(.v2-theme-wrap) { display: none; }
  .v2-nav-center, .v2-nav-center > .selection-group { position: static; }
  .selection-group :deep(.selection-panel) { left: 0; right: 0; margin: auto; top: 100%; }
  .v2-mobile-drawer .v2-dropdown-link { white-space: normal; flex-wrap: wrap; }
  .v2-mobile-drawer select { background: var(--color-surface); color: var(--color-text); min-height: 44px; }
  .v2-topbar-right .v2-mobile-trigger, .assistant-trigger { width: 44px; height: 44px; padding: 0; }
}
@media (max-width: 580px) {
  .v2-brand-title, .selection-name, .selection-group .v2-chevron { display: none; }
  .v2-topbar { padding-inline: 8px; }
  .v2-topbar-right { gap: 0; }
  .v2-nav-dropdown-trigger { padding-inline: 2px; gap: 4px; }
  .v2-topbar-right :slotted(.context-trigger) { min-width: 0; padding: 2px 6px; width: 48px; line-height: 18px; white-space: normal; }
}
@media (max-width: 359px) {
  .selection-name, .selection-group .v2-chevron { display: inline; }
  .selection-group .v2-nav-badge { display: none; }
}
@media (pointer: coarse) {
  .v2-nav-item, .v2-nav-dropdown-trigger, .v2-tool-btn.icon-only, .v2-account-trigger, .v2-dropdown-link { min-height: 44px; min-width: 44px; }
}
</style>
