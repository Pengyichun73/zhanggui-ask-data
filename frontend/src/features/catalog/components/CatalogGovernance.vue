<script setup lang="ts">
import { computed, ref } from 'vue'
import { managementApi, runCatalogCommand } from '../../../services/catalog-management'
import { useCatalogRead } from '../useCatalogRead'

const offset = ref(0)
defineProps<{blocked: boolean}>()
const error = ref('')
async function confirmDocument(sku: string, version: number, link: string, revision: string) {
  error.value = ''
  try {
    await runCatalogCommand('catalog.document.review', {expected_version: version, revision_id: revision, reviewed: true}, payload => managementApi.reviewCatalogDocument(sku, link, payload))
    await read.refresh()
  } catch (failure) {error.value = failure instanceof Error ? failure.message : '资料回执待核对。'}
}
const read = useCatalogRead(signal => managementApi.getCatalogGovernance(offset.value, signal), () => String(offset.value))
const summary = computed(() => (read.data.value?.items ?? []).reduce((sum, row) => ({ known: sum.known + row.known,
  applicable: sum.applicable + row.applicable, observations: sum.observations + row.observations,
  unresolved: sum.unresolved + row.unresolved }), {known: 0, applicable: 0, observations: 0, unresolved: 0}))
const rows = computed(() => [...(read.data.value?.items ?? [])].sort((left, right) => right.unresolved - left.unresolved))
</script>
<template><section class="section-card"><h2>选型资料待办</h2><button class="catalog-text-button" :disabled="read.loading.value" @click="read.refresh">刷新待办</button>
  <p v-if="read.loading.value" role="status">正在读取目录与咨询记录…</p><p v-else-if="read.error.value" role="alert">{{ read.error.value.message }}</p>
  <template v-else-if="read.data.value"><p>本页规格覆盖：{{ summary.applicable ? `${summary.known} / ${summary.applicable}` : '暂无适用规格' }}。本页型号最近最多 100 次已完成且有记录的单型号咨询：{{ summary.observations ? `${summary.unresolved} / ${summary.observations} 次缺少规格或手册依据` : '暂无观测' }}。</p>
    <article v-for="row in rows" :key="row.sku_id" class="requirement-comparison"><h3><a :href="`#/catalog/manage?sku_id=${encodeURIComponent(row.sku_id)}`">{{ row.model }} · 维护规格</a></h3>
      <p v-if="row.missing.length">待补规格：{{ row.missing.map(item => `${item.label}（${item.reports} 次提及）`).join('、') }}</p>
      <p v-if="row.manual_misses">{{ row.manual_misses }} 次咨询未检索到适用手册片段。</p>
      <p v-if="!row.documents.length">尚未关联技术资料。<a href="#/knowledge">前往知识库</a></p>
      <details v-for="doc in row.documents.filter(item => !item.usable)" :key="doc.id"><summary>{{ doc.title }} · 适用关系或发布版本待核对</summary>
        <p>{{ doc.basis }}</p><a :href="doc.document_id ? `#/knowledge/documents/${encodeURIComponent(doc.document_id)}` : '#/knowledge'">查看资料</a>
        <p v-if="doc.current">原关联 {{ doc.revision_id?.slice(0,12) ?? '未登记' }} → 当前发布 {{ doc.current.slice(0,12) }}</p>
        <button v-if="doc.current" class="btn-secondary" :disabled="blocked" @click="confirmDocument(row.sku_id, row.version, doc.id, doc.current)">已核对该版本适用于 {{ row.model }}，确认关联</button>
      </details>
      <p v-if="!row.missing.length && row.documents.length && row.documents.every(item => item.usable) && !row.unresolved">当前未发现待处理项。</p>
    </article><p v-if="!rows.length">本页没有型号。</p>
    <button class="btn-secondary" :disabled="offset === 0" @click="offset -= 20">上一页</button><button class="btn-secondary" :disabled="!read.data.value.more" @click="offset += 20">下一页</button>
  </template><p v-if="error" role="alert">{{ error }}</p></section></template>
