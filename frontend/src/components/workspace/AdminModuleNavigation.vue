<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ permissions: string[]; current: string }>()
const links = computed(() => [
  { path: '/admin', title: '权限与审计', permission: 'admin.access' },
  { path: '/admin/express', title: '快递关联台账', permission: 'express.read' },
  { path: '/admin/users', title: '业务客户', permission: 'customers.read' },
  { path: '/admin/products', title: '商品主数据', permission: 'catalog.read' },
  { path: '/admin/proposals', title: 'AI 商品提案', permission: 'ai.propose' },
].filter(link => props.permissions.includes(link.permission)))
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
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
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
  color: #475569;
  font-size: 13px;
  font-weight: 500;
  padding: 7px 14px;
  border-radius: 8px;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.subnav-link:hover {
  background: #f1f5f9;
  color: #0f172a;
}
.subnav-link.active,
.subnav-link[aria-current="page"] {
  background: #eff6ff;
  color: #2563eb;
  border-color: #bfdbfe;
  font-weight: 600;
}
</style>
