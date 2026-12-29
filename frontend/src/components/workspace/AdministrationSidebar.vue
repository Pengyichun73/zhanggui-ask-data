<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { auth } from '../../services/auth'
import { administrationLinks } from '../../services/navigation'
import { readCatalogAccess } from '../../services/catalog-management'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import Icon from '../Icon.vue'

const access = useCatalogRead(readCatalogAccess, () => 'workbench-navigation-access')
const links = computed(() => administrationLinks(auth.user?.permissions ?? [], access.data.value?.can_manage))
const groups = computed(() => [...new Set(links.value.map(link => link.group))])
const path = ref(window.location.hash.slice(1).split('?')[0])
const opened = ref(false)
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
  opened.value = false
}
function close() {
  opened.value = false
  trigger.value?.focus()
}
onMounted(() => window.addEventListener('hashchange', sync))
onBeforeUnmount(() => window.removeEventListener('hashchange', sync))
</script>

<template>
  <aside class="administration-sidebar" @keydown.esc.stop="close">
    <div class="sidebar-mobile-bar">
      <button
        ref="trigger"
        type="button"
        class="sidebar-menu-toggle"
        :aria-expanded="opened"
        aria-controls="administration-links"
        @click="opened = !opened"
      >
        <Icon name="layout-dashboard" :size="15" />
        <span>管理中心菜单</span>
        <span class="mobile-current-pill">{{ currentTitle }}</span>
      </button>
      <a class="mobile-return-link" href="#/catalog">返回前台</a>
    </div>

    <div v-if="opened" class="sidebar-mobile-scrim" aria-hidden="true" @click="close"></div>

    <nav id="administration-links" :class="{ 'is-open': opened }" aria-label="管理中心">
      <div class="sidebar-brand-head">
        <div class="sidebar-console-badge">
          <Icon name="layout-dashboard" :size="15" />
          <span>管理控制台</span>
        </div>
        <span class="sidebar-console-sub">CONSOLE · V2.0</span>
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
            :aria-current="path === link.path ? 'page' : undefined"
          >
            <Icon :name="iconMap[link.path] ?? 'file-text'" :size="15" class="sidebar-link-icon" />
            <span>{{ link.title }}</span>
          </a>
        </section>
      </div>

      <p v-if="!links.length" class="sidebar-empty" role="status">暂无可用的管理入口。</p>
    </nav>
  </aside>
</template>

<style scoped>
.administration-sidebar {
  width: 248px;
  flex: 0 0 248px;
  overflow-y: auto;
  padding: 18px 14px 28px;
  border-right: 1px solid var(--color-border);
  background: var(--color-surface);
  display: flex;
  flex-direction: column;
}
.sidebar-mobile-bar,
.sidebar-mobile-scrim {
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
  display: grid;
  gap: 2px;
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
.sidebar-console-sub {
  font-family: var(--font-mono);
  font-size: 10.5px;
  letter-spacing: 0.08em;
  color: var(--color-muted);
  padding-left: 23px;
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
  font-size: 12.5px;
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
  font-size: 12.5px;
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
    height: 36px;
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
    font-size: 11.5px;
    background: var(--color-selected);
    color: var(--color-primary);
  }
  .mobile-return-link {
    font-size: 12.5px;
    font-weight: 600;
    color: var(--color-primary);
    text-decoration: none;
    white-space: nowrap;
  }
  .sidebar-mobile-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 65;
    background: rgba(15, 23, 42, 0.34);
    backdrop-filter: blur(2px);
  }
  nav {
    display: none;
  }
  nav.is-open {
    display: flex;
    position: fixed;
    z-index: 70;
    inset: 66px 14px auto 14px;
    max-height: calc(100dvh - 86px);
    overflow: auto;
    padding: 16px;
    background: var(--color-surface);
    border: 1px solid var(--color-border);
    border-radius: 14px;
    box-shadow: 0 18px 40px -12px rgba(15, 23, 42, 0.25);
  }
}
</style>
