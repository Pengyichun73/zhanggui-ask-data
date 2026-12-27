<script setup lang="ts">
import { computed } from 'vue'
import { administrationLinks } from '../../services/navigation'
const props = defineProps<{ permissions: string[]; current: string }>()
const links = computed(() => administrationLinks(props.permissions))
</script>
<template>
  <nav class="admin-subnav" aria-label="管理后台模块导航">
    <a
      v-for="link in links"
      :key="link.path"
      :href="`#${link.path}`"
      :class="['subnav-link', { active: current === link.path }]"
      :aria-current="current === link.path ? 'page' : undefined"
    >
      {{ link.title }}
    </a>
  </nav>
</template>
<style scoped>
.admin-subnav {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow-x: auto;
  scrollbar-width: none;
}
.admin-subnav::-webkit-scrollbar {
  display: none;
}
.subnav-link {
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
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.subnav-link:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.subnav-link.active,
.subnav-link[aria-current="page"] {
  background: var(--color-selected);
  color: var(--color-primary);
  border-color: var(--color-primary-border);
  font-weight: 600;
}
</style>
