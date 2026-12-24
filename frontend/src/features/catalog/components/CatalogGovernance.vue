<script setup lang="ts">
import { computed, ref } from 'vue'
import { managementApi, runCatalogCommand } from '../../../services/catalog-management'
import { useCatalogRead } from '../useCatalogRead'

const offset = ref(0)
defineProps<{ blocked: boolean }>()
const error = ref('')
async function confirmDocument(sku: string, version: number, link: string, revision: string) {
  error.value = ''
  try {
    await runCatalogCommand('catalog.document.review', { expected_version: version, revision_id: revision, reviewed: true }, payload => managementApi.reviewCatalogDocument(sku, link, payload))
    await read.refresh()
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '资料回执待核对。' }
}
const read = useCatalogRead(signal => managementApi.getCatalogGovernance(offset.value, signal), () => String(offset.value))
const summary = computed(() => (read.data.value?.items ?? []).reduce((sum, row) => ({
  known: sum.known + row.known,
  applicable: sum.applicable + row.applicable,
  observations: sum.observations + row.observations,
  unresolved: sum.unresolved + row.unresolved,
}), { known: 0, applicable: 0, observations: 0, unresolved: 0 }))
const rows = computed(() => [...(read.data.value?.items ?? [])].sort((left, right) => right.unresolved - left.unresolved))
</script>

<template>
  <section class="gov-card">
    <div class="gov-head">
      <div>
        <h2>选型资料待办</h2>
        <p v-if="read.data.value" class="gov-sub">
          本页规格覆盖：{{ summary.applicable ? `${summary.known} / ${summary.applicable}` : '暂无适用规格' }} ·
          单型号咨询：{{ summary.observations ? `${summary.unresolved} / ${summary.observations} 次缺少规格或手册依据` : '暂无观测' }}
        </p>
      </div>
      <button type="button" class="gov-btn" :disabled="read.loading.value" @click="read.refresh">刷新待办</button>
    </div>

    <p v-if="read.loading.value" class="gov-note" role="status">正在读取目录与咨询记录…</p>
    <p v-else-if="read.error.value" class="gov-error" role="alert">{{ read.error.value.message }}</p>

    <template v-else-if="read.data.value">
      <div v-if="rows.length" class="todo-grid">
        <article v-for="row in rows" :key="row.sku_id" class="todo-item">
          <div class="todo-top">
            <div>
              <h3>{{ row.model }}</h3>
              <p v-if="row.missing.length" class="todo-desc">待补规格：{{ row.missing.map(item => `${item.label}（${item.reports} 次提及）`).join('、') }}</p>
              <p v-if="row.manual_misses" class="todo-desc">{{ row.manual_misses }} 次咨询未检索到适用手册片段。</p>
              <p v-if="!row.documents.length" class="todo-desc">尚未关联技术资料。<a href="#/knowledge">前往知识库</a></p>
              <p v-if="!row.missing.length && row.documents.length && row.documents.every(item => item.usable) && !row.unresolved" class="todo-desc">当前未发现待处理项。</p>
            </div>
            <a class="gov-btn" :href="`#/catalog/manage?sku_id=${encodeURIComponent(row.sku_id)}`">去维护</a>
          </div>

          <details v-for="doc in row.documents.filter(item => !item.usable)" :key="doc.id" class="todo-doc-fold">
            <summary>{{ doc.title }} · 待核对</summary>
            <p class="todo-desc">{{ doc.basis }}</p>
            <p v-if="doc.current" class="todo-desc">原关联 {{ doc.revision_id?.slice(0, 12) ?? '未登记' }} → 当前发布 {{ doc.current.slice(0, 12) }}</p>
            <div class="todo-doc-actions">
              <a class="gov-link" :href="doc.document_id ? `#/knowledge/documents/${encodeURIComponent(doc.document_id)}` : '#/knowledge'">查看资料</a>
              <button v-if="doc.current" type="button" class="gov-btn" :disabled="blocked" @click="confirmDocument(row.sku_id, row.version, doc.id, doc.current)">
                确认关联 {{ row.model }}
              </button>
            </div>
          </details>
        </article>
      </div>
      <p v-else class="gov-note">本页没有型号。</p>

      <div class="gov-pager">
        <button type="button" class="gov-btn" :disabled="offset === 0" @click="offset -= 20">上一页</button>
        <button type="button" class="gov-btn" :disabled="!read.data.value.more" @click="offset += 20">下一页</button>
      </div>
    </template>

    <p v-if="error" class="gov-error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.gov-card {
  padding: 20px 22px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  display: grid;
  gap: 14px;
}
.gov-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.gov-head h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: #0f172a;
}
.gov-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: #475569;
}
.gov-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
}
.gov-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.gov-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.todo-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.todo-item {
  padding: 12px 14px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  display: grid;
  gap: 8px;
  align-content: start;
}
.todo-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}
.todo-top h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}
.todo-desc {
  margin: 3px 0 0;
  font-size: 12px;
  color: #64748b;
  line-height: 1.45;
}
.todo-desc a,
.gov-link {
  color: #2563eb;
  font-size: 12px;
  text-decoration: none;
}
.todo-doc-fold {
  border-top: 1px solid rgba(15, 23, 42, 0.08);
  padding-top: 6px;
  font-size: 12px;
}
.todo-doc-fold summary {
  cursor: pointer;
  color: #475569;
  font-weight: 500;
}
.todo-doc-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
  flex-wrap: wrap;
}
.gov-pager {
  display: flex;
  gap: 8px;
}
.gov-note {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
}
.gov-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 12.5px;
}
@media (max-width: 1020px) {
  .todo-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  .todo-grid { grid-template-columns: 1fr; }
}
</style>
