<script setup lang="ts">
import type { CatalogDocument } from '../types'
defineProps<{ documents: CatalogDocument[] }>()
</script>
<template>
  <section class="catalog-detail-section"><h2>关联技术资料</h2><p class="catalog-reading-note">目录关联不授予原件读取权限；平台 PDF 仍需本人已完成任务的真实引用。</p>
    <p v-if="!documents.length" class="catalog-reading-note">尚未登记适用资料，不自动检索或扩大型号范围。</p>
    <article v-for="document in documents" :key="document.id" class="catalog-document-item"><h3>{{ document.title }}</h3><span class="catalog-demo-label">{{ document.archive_state === 'unlinked' ? '未关联平台归档' : '已登记关联 · 访问待核对' }}</span><p>{{ document.basis }}</p><a v-if="document.source_url" :href="document.source_url" target="_blank" rel="noopener noreferrer">查看厂商出处 ↗</a></article>
  </section>
</template>
