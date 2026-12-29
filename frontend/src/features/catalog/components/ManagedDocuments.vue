<script setup lang="ts">
import { catalogClient } from '../../../services/catalog'
import KnowledgeManagement from '../../../components/KnowledgeManagement.vue'
import { useCatalogRead } from '../useCatalogRead'
import Icon from '../../../components/Icon.vue'

const props = defineProps<{ skuId: string; active: boolean }>()
const documents = useCatalogRead(
  signal => catalogClient.documents(props.skuId, signal),
  () => props.active ? `managed-documents:${props.skuId}` : null,
)
</script>

<template>
  <section :aria-busy="documents.loading.value" class="md-panel">
    <header class="md-head">
      <div>
        <h2>关联技术资料</h2>
        <p>资料发布后请刷新核对关联；上传文档中的图示不会替代商品封面。</p>
      </div>
      <button type="button" class="md-btn" :disabled="documents.loading.value" @click="documents.refresh()">
        {{ documents.loading.value ? '读取中…' : '刷新关联资料' }}
      </button>
    </header>

    <p v-if="documents.loading.value" class="md-note" role="status">正在读取商品关联资料…</p>
    <p v-if="documents.error.value" class="md-error" role="alert">{{ documents.error.value.message }}</p>

    <ul v-if="documents.data.value?.length" class="md-doc-list">
      <li v-for="item in documents.data.value" :key="item.id" class="md-doc-card">
        <span class="md-doc-icon" aria-hidden="true"><Icon name="book-open" :size="16" /></span>
        <div class="md-doc-body">
          <a :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`" class="md-doc-title">{{ item.title }}</a>
          <div class="md-doc-meta">
            <span :class="['md-badge', item.confirmed ? 'is-ok' : 'is-warn']">
              {{ item.confirmed ? '关联已确认' : '关联待核对' }}
            </span>
            <span v-if="item.page_count" class="md-page-chip">共 {{ item.page_count }} 页</span>
          </div>
        </div>
        <a :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`" class="md-btn">查看详情 ↗</a>
      </li>
    </ul>
    <div v-else-if="documents.data.value" class="md-empty">
      <p>当前未取得已关联资料，可从下方直接上传新资料并自动建立关联。</p>
    </div>

    <div class="md-upload-divider">
      <span>上传并关联新资料</span>
    </div>
    <KnowledgeManagement :key="skuId" :linked-sku-id="skuId" upload-only />
  </section>
</template>

<style scoped>
.md-panel {
  padding: 22px 24px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: 0 2px 10px -2px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.04);
  display: grid;
  gap: 16px;
}
.md-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.md-head h2 { margin: 0 0 4px; font-size: 16px; font-weight: 700; color: var(--color-text); }
.md-head p { margin: 0; font-size: 13px; color: var(--color-secondary); }
.md-btn {
  display: inline-flex;
  align-items: center;
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12.5px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}
.md-btn:hover:not(:disabled) { border-color: var(--color-primary); color: var(--color-primary); background: var(--color-selected); }
.md-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.md-doc-list { list-style: none; padding: 0; margin: 0; display: grid; gap: 10px; }
.md-doc-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-surface-subtle);
}
.md-doc-icon {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: var(--color-selected);
  color: var(--color-primary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.md-doc-body { flex: 1; min-width: 0; display: grid; gap: 5px; }
.md-doc-title { font-size: 14px; font-weight: 600; color: var(--color-text); text-decoration: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.md-doc-title:hover { color: var(--color-primary); }
.md-doc-meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.md-badge { font-size: 11px; font-weight: 600; padding: 1px 8px; border-radius: 999px; }
.md-badge.is-ok { background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }
.md-badge.is-warn { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.md-page-chip { font-size: 11px; color: var(--color-secondary); font-family: var(--font-mono); }
.md-empty { padding: 16px; border: 1px dashed var(--color-border-strong); border-radius: 10px; color: var(--color-secondary); font-size: 13px; }
.md-empty p { margin: 0; }
.md-note { margin: 0; font-size: 13px; color: var(--color-secondary); }
.md-error { margin: 0; padding: 10px 12px; border-radius: 8px; background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; font-size: 13px; }
.md-upload-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-muted);
  margin-top: 4px;
}
.md-upload-divider::before,
.md-upload-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--color-border);
}
</style>
