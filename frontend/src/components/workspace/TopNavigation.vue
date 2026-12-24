<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import WorkbenchThemeMenu from './WorkbenchThemeMenu.vue'
import CommandPalette from './CommandPalette.vue'
import { comparisonHref, selection } from '../../features/catalog/selection-store'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { readCatalogAccess } from '../../services/catalog-management'
import { readAdminAccess } from '../../services/admin'
import { catalogRoute } from '../../services/navigation'
import { catalogEnabled } from '../../features/catalog/features'
import { auth, logout } from '../../services/auth'
import { claimOverlay, releaseOverlay } from '../../services/overlays'

const props = withDefaults(defineProps<{ opened?: boolean; modal?: boolean; assistantAvailable?: boolean }>(), {
  opened: false,
  modal: false,
  assistantAvailable: true,
})
defineEmits<{ toggle: [event: MouseEvent] }>()

const root = ref<HTMLElement>()
const selectionDetails = ref<HTMLDetailsElement>()
const opsDetails = ref<HTMLDetailsElement>()
const adminDetails = ref<HTMLDetailsElement>()
const accountDetails = ref<HTMLDetailsElement>()
const mobileOpen = ref(false)
const mobileBtn = ref<HTMLButtonElement>()

const selectionOverlay = Symbol('nav-selection')
const opsOverlay = Symbol('nav-ops')
const adminOverlay = Symbol('nav-admin')
const accountOverlay = Symbol('nav-account')
const mobileOverlay = Symbol('nav-mobile')

const route = ref(window.location.hash.slice(1) || '/workspace')
const access = useCatalogRead(readCatalogAccess, () => (route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-access'))
const admin = useCatalogRead(readAdminAccess, () => (route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-admin'))

const currentPath = computed(() => route.value.split('?')[0] || '/workspace')

const selectionTotal = computed(() => selection.compareIds.length + selection.items.length)
const compareLink = computed(() => comparisonHref())

const adminPermissions = computed(() => admin.data.value?.permissions ?? [])
const hasPermission = (permission: string) => adminPermissions.value.includes(permission)

const adminSubItems = computed(() => {
  const items: { label: string; href: string; path: string; hint: string; group: 'governance' | 'records' }[] = []
  if (admin.data.value?.can_access_admin) {
    items.push({ label: '权限与审计总览', href: '#/admin', path: '/admin', hint: '#/admin', group: 'governance' })
  }
  if (access.data.value?.can_manage) {
    items.push({ label: '商品目录管理', href: '#/catalog/manage', path: '/catalog/manage', hint: '#/catalog/manage', group: 'governance' })
  }
  if (hasPermission('ai.propose') || admin.data.value?.can_access_admin) {
    items.push({ label: 'AI 商品提案审批', href: '#/admin/proposals', path: '/admin/proposals', hint: '#/admin/proposals', group: 'governance' })
  }
  if (hasPermission('logistics.read_all') || admin.data.value?.can_access_admin) {
    items.push({ label: '快递关联台账', href: '#/admin/express', path: '/admin/express', hint: 'express', group: 'records' })
  }
  if (hasPermission('catalog.read_admin') || access.data.value?.can_manage || admin.data.value?.can_access_admin) {
    items.push({ label: '商品主数据', href: '#/admin/products', path: '/admin/products', hint: 'products', group: 'records' })
  }
  if (hasPermission('users.read_all') || hasPermission('accounts.manage') || admin.data.value?.can_access_admin) {
    items.push({ label: '业务客户', href: '#/admin/users', path: '/admin/users', hint: 'users', group: 'records' })
  }
  return items
})

const showAdminMenu = computed(() => Boolean(access.data.value?.can_manage || admin.data.value?.can_access_admin))
const adminGovernanceItems = computed(() => adminSubItems.value.filter(item => item.group === 'governance'))
const adminRecordItems = computed(() => adminSubItems.value.filter(item => item.group === 'records'))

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
  { title: '知识库治理', path: '/knowledge/governance' },
  { title: '本人订单', path: '/orders' },
  ...adminSubItems.value.map(item => ({ title: item.label, path: item.path })),
  { title: '账号中心', path: '/account' },
  ...(auth.user?.permissions.includes('accounts.manage') ? [{ title: '账号与角色管理', path: '/admin/accounts' }] : []),
])

function closeAllMenus() {
  if (selectionDetails.value) selectionDetails.value.open = false
  if (opsDetails.value) opsDetails.value.open = false
  if (adminDetails.value) adminDetails.value.open = false
  if (accountDetails.value) accountDetails.value.open = false
  mobileOpen.value = false
  releaseOverlay(selectionOverlay)
  releaseOverlay(opsOverlay)
  releaseOverlay(adminOverlay)
  releaseOverlay(accountOverlay)
  releaseOverlay(mobileOverlay)
}

function syncDetailsOverlay(event: Event, key: symbol) {
  const details = event.currentTarget as HTMLDetailsElement
  if (details.open) {
    claimOverlay(key, () => {
      details.open = false
      releaseOverlay(key)
    })
  } else {
    releaseOverlay(key)
  }
}

function closeDetailsOnEsc(event: KeyboardEvent) {
  const details = event.currentTarget as HTMLDetailsElement
  if (!details.open) return
  event.preventDefault()
  event.stopPropagation()
  details.open = false
  details.querySelector('summary')?.focus({ preventScroll: true })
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
  if (event.key === 'Escape' && mobileOpen.value) {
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
  <div ref="root" class="v2-topbar-shell" :inert="modal">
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
      <nav class="v2-nav-center" aria-label="主导航">
        <a
          :class="['v2-nav-item', 'tactile', { 'is-active': activeGroup === 'workspace' }]"
          href="#/workspace"
          :aria-current="activeGroup === 'workspace' ? 'page' : undefined"
        >
          AI 工作台
        </a>

        <a
          v-if="catalogEnabled"
          :class="['v2-nav-item', 'tactile', { 'is-active': activeGroup === 'catalog' }]"
          :href="`#${catalogRoute}`"
          :aria-current="activeGroup === 'catalog' ? 'page' : undefined"
        >
          商品目录
        </a>

        <details
          v-if="catalogEnabled"
          ref="selectionDetails"
          :class="['v2-nav-dropdown', { 'is-active': activeGroup === 'selection' }]"
          @toggle="syncDetailsOverlay($event, selectionOverlay)"
          @keydown.esc="closeDetailsOnEsc"
        >
          <summary>
            <span>选型对比</span>
            <span class="v2-nav-badge">{{ selectionTotal }}</span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </summary>
          <div class="v2-dropdown-panel" role="menu">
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
          </div>
        </details>

        <details
          ref="opsDetails"
          :class="['v2-nav-dropdown', { 'is-active': activeGroup === 'ops' }]"
          @toggle="syncDetailsOverlay($event, opsOverlay)"
          @keydown.esc="closeDetailsOnEsc"
        >
          <summary>
            <span>任务与扩展</span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </summary>
          <div class="v2-dropdown-panel" role="menu">
            <span class="v2-dropdown-group-label">工作台运维与资料</span>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/tasks') }]"
              href="#/tasks"
              @click="closeAllMenus"
            >
              <span>任务记录</span>
              <small>#/tasks</small>
            </a>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/mcp') }]"
              href="#/mcp"
              @click="closeAllMenus"
            >
              <span>MCP 接入</span>
              <small>#/mcp</small>
            </a>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/knowledge/governance') }]"
              href="#/knowledge/governance"
              @click="closeAllMenus"
            >
              <span>知识库治理</span>
              <small>#/knowledge</small>
            </a>
          </div>
        </details>

        <a
          :class="['v2-nav-item', 'tactile', { 'is-active': activeGroup === 'orders' }]"
          href="#/orders"
          :aria-current="activeGroup === 'orders' ? 'page' : undefined"
        >
          本人订单
        </a>

        <details
          v-if="showAdminMenu && adminSubItems.length"
          ref="adminDetails"
          :class="['v2-nav-dropdown', { 'is-active': activeGroup === 'admin' }]"
          @toggle="syncDetailsOverlay($event, adminOverlay)"
          @keydown.esc="closeDetailsOnEsc"
        >
          <summary>
            <span>管理后台</span>
            <svg class="v2-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
              <path d="M4 6l4 4 4-4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </summary>
          <div class="v2-dropdown-panel" role="menu">
            <template v-if="adminGovernanceItems.length">
              <span class="v2-dropdown-group-label">后台治理与目录</span>
              <a
                v-for="item in adminGovernanceItems"
                :key="item.path"
                :class="['v2-dropdown-link', { 'is-active': isPathActive(item.path) }]"
                :href="item.href"
                @click="closeAllMenus"
              >
                <span>{{ item.label }}</span>
                <small>{{ item.hint }}</small>
              </a>
            </template>
            <div v-if="adminGovernanceItems.length && adminRecordItems.length" class="v2-dropdown-divider"></div>
            <template v-if="adminRecordItems.length">
              <span class="v2-dropdown-group-label">只读业务台账</span>
              <a
                v-for="item in adminRecordItems"
                :key="item.path"
                :class="['v2-dropdown-link', { 'is-active': isPathActive(item.path) }]"
                :href="item.href"
                @click="closeAllMenus"
              >
                <span>{{ item.label }}</span>
                <small>{{ item.hint }}</small>
              </a>
            </template>
          </div>
        </details>
      </nav>

      <!-- Right: Compact Utilities + Account Capsule + Narrow Trigger -->
      <div class="v2-topbar-right">
        <slot name="session" />
        <WorkbenchThemeMenu />
        <CommandPalette :links="links" :disabled="modal" />

        <details
          v-if="auth.user"
          ref="accountDetails"
          class="v2-account-menu"
          @toggle="syncDetailsOverlay($event, accountOverlay)"
          @keydown.esc="closeDetailsOnEsc"
        >
          <summary :aria-label="`当前用户：${auth.user.display_name}`">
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
          </summary>
          <div class="v2-account-panel" role="menu" aria-label="用户账号菜单">
            <div class="v2-account-header">
              <strong>{{ auth.user.display_name }}</strong>
              <small>@{{ auth.user.username }} · {{ auth.user.permissions.includes('accounts.manage') ? '超级管理员' : '普通成员' }}</small>
            </div>
            <a
              :class="['v2-dropdown-link', { 'is-active': isPathActive('/account') }]"
              href="#/account"
              @click="closeAllMenus"
            >
              <span>账号中心</span>
              <small>#/account</small>
            </a>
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
          </div>
        </details>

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
    <nav v-if="mobileOpen" id="v2-mobile-nav-drawer" class="v2-mobile-drawer" aria-label="窄屏导航抽屉">
      <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'workspace' }]" @click="navigateTo('#/workspace')">
        <span>AI 工作台</span><small>#/workspace</small>
      </button>
      <template v-if="catalogEnabled">
        <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'catalog' }]" @click="navigateTo(`#${catalogRoute}`)">
          <span>商品目录</span><small>#/catalog</small>
        </button>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/compare') }]" @click="navigateTo(compareLink)">
          <span>规格对比</span><span class="v2-nav-badge">{{ selection.compareIds.length }}</span>
        </button>
        <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/catalog/selection') }]" @click="navigateTo('#/catalog/selection')">
          <span>选型清单</span><span class="v2-nav-badge">{{ selection.items.length }}</span>
        </button>
      </template>
      <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/tasks') }]" @click="navigateTo('#/tasks')">
        <span>任务记录</span><small>#/tasks</small>
      </button>
      <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/mcp') }]" @click="navigateTo('#/mcp')">
        <span>MCP 接入</span><small>#/mcp</small>
      </button>
      <button type="button" :class="['v2-dropdown-link', { 'is-active': isPathActive('/knowledge/governance') }]" @click="navigateTo('#/knowledge/governance')">
        <span>知识库治理</span><small>#/knowledge</small>
      </button>
      <button type="button" :class="['v2-dropdown-link', { 'is-active': activeGroup === 'orders' }]" @click="navigateTo('#/orders')">
        <span>本人订单</span><small>#/orders</small>
      </button>
      <template v-if="showAdminMenu && adminSubItems.length">
        <div class="v2-dropdown-divider"></div>
        <span class="v2-dropdown-group-label">管理后台</span>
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
  height: 58px;
  min-height: 58px;
  max-height: 58px;
  padding: 0 20px;
  background: var(--color-surface, #ffffff);
  border: 0;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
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
  color: var(--color-text, #0f172a);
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
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.01em;
  white-space: nowrap;
}
.v2-brand-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary-hover, #1d4ed8);
  border: 1px solid var(--color-primary-border, #bfdbfe);
  white-space: nowrap;
}

.v2-nav-center {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  flex: 1 1 auto;
  min-width: 0;
  flex-wrap: nowrap;
}

.v2-nav-item,
.v2-nav-dropdown > summary {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 34px;
  padding: 0 11px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary, #475569);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  user-select: none;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.v2-nav-dropdown > summary::-webkit-details-marker {
  display: none;
}
.v2-nav-item:hover,
.v2-nav-dropdown > summary:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}
.v2-nav-item.is-active,
.v2-nav-dropdown.is-active > summary {
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-border, #bfdbfe);
  font-weight: 600;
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
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-secondary, #475569);
}
.v2-nav-dropdown.is-active .v2-nav-badge {
  background: #dbeafe;
  color: var(--color-primary-hover, #1d4ed8);
}

.v2-chevron {
  width: 13px;
  height: 13px;
  color: var(--color-muted, #64748b);
  transition: transform 140ms ease;
  flex-shrink: 0;
}
.v2-nav-dropdown[open] .v2-chevron,
.v2-account-menu[open] .v2-chevron {
  transform: rotate(180deg);
}

.v2-nav-dropdown {
  position: relative;
  flex-shrink: 0;
}

.v2-dropdown-panel {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 80;
  min-width: 224px;
  padding: 6px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: 12px;
  box-shadow: 0 10px 24px -6px rgba(15, 23, 42, 0.12), 0 2px 6px rgba(15, 23, 42, 0.05);
  display: grid;
  gap: 2px;
}

.v2-dropdown-group-label {
  padding: 6px 10px 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--color-muted, #64748b);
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
  color: var(--color-text, #0f172a);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 120ms ease, color 120ms ease;
}
.v2-dropdown-link:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-primary-hover, #1d4ed8);
}
.v2-dropdown-link.is-active {
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary-hover, #1d4ed8);
  font-weight: 600;
}
.v2-dropdown-link small {
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
  font-weight: 400;
}

.v2-dropdown-divider {
  height: 1px;
  background: var(--color-border, rgba(15, 23, 42, 0.09));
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
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  color: var(--color-secondary, #475569);
  font-size: 12.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.v2-tool-btn:hover {
  background: var(--color-canvas, #f8fafc);
  border-color: #94a3b8;
  color: var(--color-text, #0f172a);
}
.v2-tool-btn.icon-only {
  width: 34px;
  padding: 0;
}

.v2-account-menu {
  position: relative;
  flex-shrink: 0;
}
.v2-account-menu > summary {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  padding: 0 9px 0 4px;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: 999px;
  background: var(--color-surface, #ffffff);
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.v2-account-menu > summary::-webkit-details-marker {
  display: none;
}
.v2-account-menu > summary:hover {
  border-color: #94a3b8;
  background: var(--color-canvas, #f8fafc);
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
  background: var(--color-primary, #2563eb);
  color: #ffffff;
  font-size: 11.5px;
  font-weight: 700;
  display: grid;
  place-items: center;
}
.v2-avatar-image {
  object-fit: cover;
  background: var(--color-surface-subtle, #f1f5f9);
}
.v2-online-dot {
  position: absolute;
  right: -1px;
  bottom: -1px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #10b981;
  border: 2px solid var(--color-surface, #ffffff);
}
.v2-account-name {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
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
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-secondary, #475569);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.v2-role-pill.is-admin {
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-border, #bfdbfe);
}
.v2-account-panel {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 80;
  min-width: 212px;
  padding: 6px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: 12px;
  box-shadow: 0 10px 24px -6px rgba(15, 23, 42, 0.12), 0 2px 6px rgba(15, 23, 42, 0.05);
}
.v2-account-header {
  padding: 8px 10px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  margin-bottom: 4px;
}
.v2-account-header strong {
  display: block;
  font-size: 13px;
  color: var(--color-text, #0f172a);
}
.v2-account-header small {
  display: block;
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
  margin-top: 2px;
}
.v2-logout-btn {
  color: #b91c1c;
}
.v2-logout-btn:hover {
  background: #fef2f2;
  color: #b91c1c;
}

.v2-mobile-trigger {
  display: none;
}

.v2-mobile-drawer {
  position: absolute;
  top: 58px;
  left: 0;
  right: 0;
  z-index: 75;
  background: var(--color-surface, #ffffff);
  border-bottom: 1px solid var(--color-border-strong, #cbd5e1);
  padding: 12px 16px 16px;
  box-shadow: 0 10px 24px -6px rgba(15, 23, 42, 0.12), 0 2px 6px rgba(15, 23, 42, 0.05);
  display: grid;
  gap: 4px;
  max-height: calc(100dvh - 58px);
  overflow-y: auto;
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
  .v2-nav-dropdown > summary {
    padding: 0 9px;
    font-size: 12.5px;
  }
}

@media (max-width: 960px) {
  .v2-nav-center {
    display: none;
  }
  .v2-mobile-trigger {
    display: inline-flex;
  }
}
</style>
