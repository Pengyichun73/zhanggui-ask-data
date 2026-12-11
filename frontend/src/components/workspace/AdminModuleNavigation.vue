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
<template><nav class="gallery-controls" aria-label="管理模块"><a v-for="link in links" :key="link.path" class="button secondary" :href="`#${link.path}`" :aria-current="current === link.path ? 'page' : undefined">{{ link.title }}</a></nav></template>
