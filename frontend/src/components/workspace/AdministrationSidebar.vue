<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useAdministrationLinks } from '../../composables/useNavigationAccess'
import Icon from '../Icon.vue'

const links = useAdministrationLinks()
const groups = computed(() => [...new Set(links.value.map(link => link.group))])
const path = ref(window.location.hash.slice(1).split('?')[0])
const opened = ref(false)
const compact = window.matchMedia('(max-width: 1023px)')
const mobile = ref(compact.matches)
const menu = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()

const iconMap: Record<string, string> = {
  '/catalog/manage': 'layout-dashboard',
  '/admin/knowledge': 'book-open',
  '/admin/knowledge/uploads': 'download',
  '/admin/express': 'list-checks',
  '/admin/users': 'headset',
  '/admin/products': 'file-text',
  '/admin': 'check',
  '/admin/accounts': 'paperclip',
  '/admin/proposals': 'chart-column',
}

const currentTitle = computed(() => links.value.find(item => item.path === path.value)?.title ?? '管理中心')

function sync() {
  path.value = window.location.hash.slice(1).split('?')[0]
  close()
}
function open() {
  if (!(menu.value instanceof HTMLDialogElement)) return
  menu.value.showModal()
  opened.value = true
}
function close() {
  if (!opened.value) return
  if (menu.value instanceof HTMLDialogElement) menu.value.close()
  opened.value = false
  trigger.value?.focus()
}
function resize() {
  close()
  mobile.value = compact.matches
}
onMounted(() => {
  window.addEventListener('hashchange', sync)
  compact.addEventListener('change', resize)
})
onBeforeUnmount(() => {
  window.removeEventListener('hashchange', sync)
  compact.removeEventListener('change', resize)
})
</script>

<template>
  <aside class="administration-sidebar">
    <div class="sidebar-mobile-bar">
      <button
        ref="trigger"
        type="button"
        class="sidebar-menu-toggle"
        :aria-expanded="opened"
        aria-controls="administration-links"
        aria-haspopup="dialog"
        @click="open"
      >
        <Icon name="layout-dashboard" :size="15" />
        <span>管理中心菜单</span>
        <span class="mobile-current-pill">{{ currentTitle }}</span>
      </button>
      <a class="mobile-return-link" href="#/catalog">返回前台</a>
    </div>

    <component :is="mobile ? 'dialog' : 'div'" id="administration-links" ref="menu"
      aria-label="管理中心菜单" @cancel.prevent="close" @click.self="mobile && close()">
      <nav aria-label="管理中心">
      <div class="sidebar-brand-head">
        <div class="sidebar-console-badge">
          <Icon name="layout-dashboard" :size="15" />
          <span>管理中心</span>
        </div>
        <button v-if="mobile" type="button" class="sidebar-menu-toggle" autofocus @click="close">关闭</button>
      </div>

      <a class="administration-return" href="#/catalog">
        <Icon name="arrow-left" :size="14" />
        <span>返回商品前台</span>
      </a>

      <div class="sidebar-groups">
        <section v-for="group in groups" :key="group" class="sidebar-group">
          <h2>{{ group }}</h2>
          <a
            v-for="link in links.filter(item => item.group === group)"
            :key="link.path"
            :href="`#${link.path}`"
            class="sidebar-link"
            @click="close"
            :aria-current="path === link.path ? 'page' : undefined"
          >
            <Icon :name="iconMap[link.path] ?? 'file-text'" :size="15" class="sidebar-link-icon" />
            <span>{{ link.title }}</span>
          </a>
        </section>
      </div>

      <p v-if="!links.length" class="sidebar-empty" role="status">暂无可用的管理入口。</p>
      </nav>
    </component>
  </aside>
</template>

<style scoped>
.administration-sidebar {
  width: 232px;
  flex: 0 0 232px;
  overflow-y: auto;
  padding: 18px 14px 28px;
  border-right: 1px solid var(--color-border);
  background: var(--color-sidebar);
  display: flex;
  flex-direction: column;
}
.sidebar-mobile-bar {
  display: none;
}
nav {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.sidebar-brand-head {
  padding: 4px 8px 10px;
  border-bottom: 1px solid var(--color-border);
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.sidebar-console-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 700;
  color: var(--color-text);
}
.sidebar-console-badge :deep(.icon) {
  color: var(--color-primary);
}
.administration-return {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}
.administration-return:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.sidebar-groups {
  display: grid;
  gap: 18px;
}
.sidebar-group {
  display: grid;
  gap: 3px;
}
.sidebar-group h2 {
  margin: 0 10px 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: var(--color-muted);
}
.sidebar-link {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 9px 12px;
  border-radius: 9px;
  text-decoration: none;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--color-secondary);
  transition: background-color 140ms ease, color 140ms ease;
}
.sidebar-link-icon {
  opacity: 0.72;
  flex-shrink: 0;
}
.sidebar-link:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.sidebar-link[aria-current="page"] {
  color: var(--color-primary);
  background: var(--color-selected);
  font-weight: 600;
}
.sidebar-link[aria-current="page"]::before {
  content: '';
  position: absolute;
  left: 0;
  top: 7px;
  bottom: 7px;
  width: 3px;
  border-radius: 999px;
  background: var(--color-primary);
}
.sidebar-link[aria-current="page"] .sidebar-link-icon {
  opacity: 1;
  color: var(--color-primary);
}
.sidebar-empty {
  margin: 0;
  padding: 12px;
  font-size: 13px;
  color: var(--color-secondary);
}

@media (max-width: 1023px) {
  .administration-sidebar {
    width: auto;
    flex: none;
    padding: 10px 16px;
    overflow: visible;
    border-right: 0;
    border-bottom: 1px solid var(--color-border);
  }
  .sidebar-mobile-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .sidebar-menu-toggle {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    min-height: 44px;
    flex-wrap: wrap;
    overflow-wrap: anywhere;
    padding: 0 12px;
    border-radius: 9px;
    border: 1px solid var(--color-border-strong);
    background: var(--color-surface);
    color: var(--color-text);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }
  .mobile-current-pill {
    padding: 1px 8px;
    border-radius: 999px;
    font-size: 13px;
    background: var(--color-selected);
    color: var(--color-primary);
  }
  .mobile-return-link {
    font-size: 13px;
    font-weight: 600;
    color: var(--color-primary);
    text-decoration: none;
    white-space: nowrap;
  }
  dialog {
    margin: auto 0 auto 0;
    padding: 0;
    width: min(360px, 96vw);
    max-width: 100vw;
    max-height: 100dvh;
    height: 100dvh;
    overflow-y: auto;
    overscroll-behavior: contain;
    border: 0;
    background: var(--color-surface);
    color: var(--color-text);
  }
  dialog::backdrop { background: var(--color-scrim); }
  nav { padding: 16px 16px calc(24px + env(safe-area-inset-bottom)); }
  .sidebar-link, .administration-return { min-height: 44px; }
}
@media (max-width: 420px) {
  .mobile-current-pill { display: none; }
}
</style>
