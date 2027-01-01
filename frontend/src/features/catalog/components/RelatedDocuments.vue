<script setup lang="ts">
import { documentHref } from '../../../services/citations'
import type { CatalogDocument, CatalogSpecification } from '../types'

defineProps<{ documents: CatalogDocument[]; specifications: CatalogSpecification[] }>()
const emit = defineEmits<{ previewDocument: [doc: CatalogDocument] }>()

function archiveLabel(doc: CatalogDocument) {
  if (doc.archive_state === 'archived_public') return '公开目录手册 · 打开时核对权限'
  if (doc.archive_state === 'archived_authorized') return '关联手册 · 打开时核对权限'
  if (doc.archive_state === 'restricted_or_unlinked') return '原件未开放'
  if (doc.archive_state === 'unlinked') return '未关联平台归档'
  return '已登记关联 · 访问待核对'
}

function shortSha(doc: CatalogDocument) {
  const raw = doc.sha256 || doc.document_sha256
  return raw ? raw.slice(0, 12) : ''
}
</script>

<template>
  <section class="section-card">
    <div class="docs-head">
      <h2>关联技术资料</h2>
      <p class="catalog-reading-note">目录关联不授予私有原件读取权限；公开厂商手册或本人已授权文档支持站内高亮预览。</p>
    </div>

    <p v-if="!documents.length" class="catalog-reading-note">尚未登记适用资料，不自动检索或扩大型号范围。</p>

    <div v-else class="doc-card-grid">
      <article v-for="document in documents" :key="document.id" class="doc-item-card">
        <div class="doc-card-top">
          <h3>{{ document.title }}</h3>
          <span class="doc-state-badge" :class="{ 'is-ready': document.original_available }">
            {{ archiveLabel(document) }}
          </span>
        </div>
        <p class="doc-basis">{{ document.basis }}</p>
        <div v-if="shortSha(document) || document.page_count" class="doc-meta-chips">
          <code v-if="shortSha(document)" class="doc-meta-chip">SHA-256: {{ shortSha(document) }}</code>
          <span v-if="document.page_count" class="doc-meta-chip">共 {{ document.page_count }} 页</span>
        </div>
        <div class="doc-card-actions">
          <a v-if="document.document_id && document.revision_id" class="doc-ext-link"
            :href="'#' + documentHref(document.document_id, document.revision_id)">查看发布资料</a>
          <button v-if="document.confirmed && document.original_available && specifications.some(spec =>
            spec.quality === 'known' && spec.evidence_origin === 'published_document' && spec.evidence_link_id === document.id)" type="button" class="doc-preview-btn" @click="emit('previewDocument', document)">
            打开手册预览
          </button>
          <a
            v-if="document.source_url"
            class="doc-ext-link"
            :href="document.source_url"
            target="_blank"
            rel="noopener noreferrer"
          >
            查看厂商出处 ↗
          </a>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.docs-head { margin-bottom: 12px; }
.docs-head h2 { margin: 0 0 4px; font-size: 17px; font-weight: 700; color: var(--color-text); }
.doc-card-grid { display: grid; gap: 12px; }
.doc-item-card { padding: 16px 18px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface-subtle); display: flex; flex-direction: column; gap: 10px; }
.doc-card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.doc-card-top h3 { margin: 0; font-size: 15px; font-weight: 700; color: var(--color-text); }
.doc-state-badge { padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; background: var(--color-surface-subtle); color: var(--color-secondary); border: 1px solid var(--color-border); }
.doc-state-badge.is-ready { background: var(--color-success-bg); color: var(--color-success); border-color: var(--color-success-border); }
.doc-basis { margin: 0; font-size: 13px; color: var(--color-secondary); line-height: 1.6; }
.doc-meta-chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.doc-meta-chip { font-size: 11.5px; color: var(--color-secondary); background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 6px; padding: 2px 7px; font-variant-numeric: tabular-nums; }
.doc-card-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.doc-preview-btn { padding: 6px 12px; border: 1px solid var(--color-primary-border); border-radius: 8px; background: var(--color-selected); color: var(--color-primary-hover); font-size: 12.5px; font-weight: 600; cursor: pointer; }
.doc-preview-btn:hover { background: var(--color-selected); }
.doc-ext-link { font-size: 12.5px; font-weight: 600; color: var(--color-primary); text-decoration: none; }
.doc-ext-link:hover { text-decoration: underline; }
</style>
