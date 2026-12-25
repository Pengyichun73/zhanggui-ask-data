<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppShell from '../layouts/AppShell.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import KnowledgeUploadRecords from '../components/KnowledgeUploadRecords.vue'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { useKnowledgeDocuments } from '../composables/useKnowledge'
import { knowledgeStatusLabel, type KnowledgeStatus } from '../services/knowledge'
import { PAGE_SIZE } from '../services/pagination'

const props = defineProps<{ hashRoute: string }>()
const parameters = computed(() => new URLSearchParams(props.hashRoute.split('?')[1] ?? ''))
const uploads = computed(() => props.hashRoute.split('?')[0] === '/admin/knowledge/uploads')
const creating = computed(() => uploads.value && parameters.value.get('new') === '1')
const skuId = computed(() => parameters.value.get('sku_id') ?? undefined)
const jobId = computed(() => parameters.value.get('job_id') ?? undefined)
const api = new PlatformApi(resolveBaseUrl())
const access = useCatalogRead(signal => api.knowledgeAccess(signal), () => 'knowledge-admin-access')
const offset = ref(0)
const keyword = ref('')
const status = ref<KnowledgeStatus>('published')
const query = computed(() => ({ status: status.value, offset: offset.value, limit: PAGE_SIZE }))
const documents = useKnowledgeDocuments(query)
const items = computed(() => documents.data.value?.items.filter(item => `${item.title} ${item.name}`.toLowerCase().includes(keyword.value.trim().toLowerCase())) ?? [])
watch(status, () => { offset.value = 0 })
</script>

<template>
  <AppShell variant="admin" content-width="fluid">
    <section class="knowledge-admin-page">
      <header class="page-header"><div><h1>{{ uploads ? (creating ? '上传资料' : '上传与处理记录') : '已发布资料' }}</h1><p>{{ uploads ? '选择商品、准备内容、核对预检结果，再查看实际处理状态。' : '阅读已发布资料；补充、勘误及恢复操作从文档详情进入。' }}</p></div><a v-if="access.data.value?.can_manage && !creating" class="button primary" href="#/admin/knowledge/uploads?new=1">上传资料</a></header>
      <p v-if="access.loading.value" role="status">正在读取权限…</p>
      <p v-else-if="access.error.value" role="alert">{{ access.error.value.message }} <button class="text-button" @click="access.refresh">重新读取</button></p>
      <p v-else-if="!access.data.value?.can_manage" role="status">没有知识资料管理权限。仍可从商品详情查看可访问的资料与支持。</p>
      <template v-else-if="uploads">
        <KnowledgeManagement v-if="creating" :key="skuId ?? 'new'" upload-only :linked-sku-id="skuId" />
        <KnowledgeUploadRecords v-else :key="jobId ?? 'recent'" :job-id="jobId" :linked-sku-id="skuId" />
      </template>
      <template v-else>
        <div class="knowledge-list-controls"><label>筛选本页名称<input v-model="keyword" type="search" placeholder="输入资料名称" /></label><label>资料状态<select v-model="status"><option value="published">已发布</option><option value="queued">排队中</option><option value="parsing">解析中</option><option value="embedding">向量化中</option><option value="indexing">索引中</option><option value="needs_ocr">需要 OCR</option><option value="failed">失败</option></select></label><button class="button secondary" :disabled="documents.loading.value" @click="documents.refresh">刷新资料</button></div>
        <p v-if="documents.loading.value && !documents.data.value" role="status">正在读取资料…</p>
        <p v-else-if="documents.error.value" role="alert">{{ documents.error.value.message }}</p>
        <p v-else-if="!items.length">{{ keyword ? '本页没有匹配资料，可清空筛选或翻页查找。' : '当前状态下没有资料。上传受理不代表已经发布。' }} <button v-if="keyword" class="text-button" @click="keyword = ''">清空筛选</button></p>
        <ul v-else class="knowledge-document-list"><li v-for="item in items" :key="item.id"><div><a :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">{{ item.title || item.name }}</a><p>{{ knowledgeStatusLabel(item.status) }} · {{ item.page_count }} 页<span v-if="item.source_missing"> · 来源暂不可读</span></p></div><a class="button secondary" :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">查看文档</a></li></ul>
        <nav v-if="documents.data.value" class="inline-actions" aria-label="资料分页"><button class="button secondary" :disabled="offset === 0 || documents.loading.value" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button><span>第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 每页 {{ PAGE_SIZE }} 份 · 共 {{ documents.data.value.total }} 份</span><button class="button secondary" :disabled="offset + PAGE_SIZE >= documents.data.value.total || documents.loading.value" @click="offset += PAGE_SIZE">下一页</button></nav>
      </template>
    </section>
  </AppShell>
</template>

<style scoped>
.knowledge-admin-page { display: grid; gap: 24px; }
nav, p { color: var(--color-secondary); }
.knowledge-list-controls { display: flex; align-items: end; flex-wrap: wrap; gap: 16px; }
label { display: grid; gap: 8px; }
.knowledge-document-list { list-style: none; margin: 0; padding: 0; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface); }
.knowledge-document-list li { display: flex; justify-content: space-between; align-items: center; gap: 16px; padding: 16px 24px; border-bottom: 1px solid var(--color-border); }
.knowledge-document-list li:last-child { border: 0; }
.knowledge-document-list p { margin: 8px 0 0; font-size: 13px; }
@media (max-width: 767px) { .knowledge-document-list li { align-items: start; flex-direction: column; } }
</style>
