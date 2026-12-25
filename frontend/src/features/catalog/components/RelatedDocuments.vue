<script setup lang="ts">
import type { CatalogDocument, CatalogSpecification } from '../types'

const props = defineProps<{
  documents: CatalogDocument[]
  specifications?: CatalogSpecification[]
}>()

const emit = defineEmits<{
  'preview-doc': [doc: CatalogDocument, page?: number]
}>()

function matchedPages(doc: CatalogDocument): number[] {
  if (!props.specifications?.length) return []
  const pages = new Set<number>()
  for (const s of props.specifications) {
    if (s.quality !== 'known' || !s.page_start) continue
    if ((doc.sha256 && s.source_document_sha256 === doc.sha256) || (doc.document_id && s.document_id === doc.document_id) || s.source_title === doc.title) {
      pages.add(s.page_start)
    }
  }
  return [...pages].sort((a, b) => a - b).slice(0, 5)
}

function matchedSpecCount(doc: CatalogDocument): number {
  if (!props.specifications?.length) return 0
  return props.specifications.filter((s) => {
    if (s.quality !== 'known') return false
    if (doc.sha256 && s.source_document_sha256 === doc.sha256) return true
    if (doc.document_id && s.document_id === doc.document_id) return true
    return s.source_title === doc.title
  }).length
}

function shortFingerprint(sha?: string | null): string | null {
  if (!sha) return null
  return `${sha.slice(0, 10)}…${sha.slice(-6)}`
}
</script>

<template>
  <section id="related-documents" class="docs-card" aria-labelledby="related-docs-heading">
    <div class="docs-head">
      <div>
        <h2 id="related-docs-heading" class="docs-title">关联技术资料与手册</h2>
        <p class="docs-note">目录关联不直接授予 PDF 原件权限；平台原件阅读仍需本人已完成任务的真实引用。</p>
      </div>
      <span class="docs-count">{{ documents.length }} 份资料</span>
    </div>

    <div v-if="documents.length" class="docs-list">
      <article v-for="doc in documents" :key="doc.id" class="doc-item">
        <div class="doc-item-top">
          <h3 class="doc-item-title">{{ doc.title }}</h3>
          <span class="doc-status-badge" :class="doc.archive_state === 'unlinked' ? 'is-unlinked' : 'is-linked'">
            {{ doc.archive_state === 'unlinked' ? '未关联平台归档' : '已登记关联 · 访问待核对' }}
          </span>
        </div>

        <p class="doc-basis">{{ doc.basis }}</p>

        <div class="doc-meta-row">
          <span v-if="shortFingerprint(doc.sha256)" class="doc-fp">SHA-256: {{ shortFingerprint(doc.sha256) }}</span>
          <span v-if="matchedSpecCount(doc) > 0" class="doc-matched">命中 {{ matchedSpecCount(doc) }} 项规格</span>
        </div>

        <div class="doc-actions">
          <button
            v-for="pg in matchedPages(doc)"
            :key="pg"
            type="button"
            class="doc-page-btn"
            @click="emit('preview-doc', doc, pg)"
          >
            第 {{ pg }} 页
          </button>
          <button type="button" class="doc-preview-btn" @click="emit('preview-doc', doc)">
            在知识库中预览
          </button>
          <a
            v-if="doc.source_url"
            :href="doc.source_url"
            target="_blank"
            rel="noopener noreferrer"
            class="doc-ext-link"
          >
            官网出处 ↗
          </a>
        </div>
      </article>
    </div>

    <p v-else class="docs-empty">
      尚未登记适用资料，不自动检索或扩大型号范围。
    </p>
  </section>
</template>

<style scoped>
.docs-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.docs-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.docs-title {
  margin: 0 0 4px;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}

.docs-note {
  margin: 0;
  font-size: 12.5px;
  color: #64748b;
  line-height: 1.5;
}

.docs-count {
  flex-shrink: 0;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
  color: #475569;
  background: #f1f5f9;
  padding: 3px 9px;
  border-radius: 6px;
}

.docs-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.doc-item {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #f8fafc;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.doc-item-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.doc-item-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
}

.doc-status-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  white-space: nowrap;
}

.doc-status-badge.is-linked {
  color: #1e3a8a;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
}

.doc-status-badge.is-unlinked {
  color: #64748b;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
}

.doc-basis {
  margin: 0;
  font-size: 12.5px;
  color: #475569;
  line-height: 1.55;
}

.doc-meta-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 11.5px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #64748b;
}

.doc-matched {
  color: #059669;
  font-weight: 600;
}

.doc-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 2px;
}

.doc-page-btn {
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #334155;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 6px;
  cursor: pointer;
}

.doc-page-btn:hover {
  border-color: #818cf8;
  color: #4338ca;
}

.doc-preview-btn {
  border: 1px solid #bfdbfe;
  background: #ffffff;
  color: #1e3a8a;
  font-size: 12.5px;
  font-weight: 600;
  padding: 5px 12px;
  border-radius: 6px;
  cursor: pointer;
}

.doc-preview-btn:hover {
  background: #eff6ff;
}

.doc-ext-link {
  font-size: 12.5px;
  font-weight: 500;
  color: #2563eb;
  text-decoration: none;
}

.doc-ext-link:hover {
  text-decoration: underline;
}

.docs-empty {
  margin: 0;
  padding: 16px;
  text-align: center;
  font-size: 13px;
  color: #64748b;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
}
</style>
