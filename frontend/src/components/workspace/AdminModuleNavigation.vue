<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { useAdministrationLinks } from '../../composables/useNavigationAccess'
import { useSlidingIndicator } from '../../services/sliding-indicator'
const props = withDefaults(defineProps<{ permissions: string[]; current: string; canManageCatalog?: boolean }>(), { canManageCatalog: false })
const sidebarVisible = inject('administrationSidebarVisible', computed(() => false))
const links = useAdministrationLinks()
const navRef = ref<HTMLElement>()
const indicator = useSlidingIndicator(navRef, 'a[aria-current="page"]', [() => props.current, links])
</script>
<template>
  <nav v-if="!sidebarVisible && links.length" ref="navRef" class="admin-subnav has-sliding-indicator" aria-label="管理后台模块导航">
    <span
      class="sliding-indicator subnav-indicator"
      :class="{ 'is-animated': indicator.animated.value }"
      :style="indicator.style.value"
      aria-hidden="true"
    ></span>
    <a
      v-for="link in links"
      :key="link.path"
      :href="`#${link.path}`"
      :class="['subnav-link', { active: current === link.path }]"
      :aria-current="current === link.path ? 'page' : undefined"
    >
      <span>{{ link.title }}</span>
      <small>{{ link.hint }}</small>
    </a>
  </nav>
</template>
<style scoped>
.admin-subnav {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow-x: auto;
  min-width: 0;
}
.subnav-link {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  padding: 7px 14px;
  border-radius: 8px;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.subnav-link:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.subnav-link.active,
.subnav-link[aria-current="page"] {
  color: var(--color-primary);
  font-weight: 600;
}
.subnav-link {
  gap: 6px;
  min-height: 44px;
}
.subnav-link small {
  color: var(--color-muted);
  font-size: 13px;
}
.subnav-indicator {
  border-radius: 8px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  box-shadow: var(--rim-light);
}
</style>
