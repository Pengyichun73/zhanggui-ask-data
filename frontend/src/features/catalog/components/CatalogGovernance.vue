<script setup lang="ts">
import { computed, ref } from 'vue'
import { managementApi, runCatalogCommand } from '../../../services/catalog-management'
import { useCatalogRead } from '../useCatalogRead'
import { PAGE_SIZE } from '../../../services/pagination'

const offset = ref(0)
defineProps<{ blocked: boolean }>()
const error = ref('')
const confirmingKey = ref('')
const confirmedKeys = ref<Record<string, boolean>>({})

async function confirmDocument(sku: string, version: number, link: string, revision: string) {
  const key = `${sku}:${link}`
  error.value = ''
  confirmingKey.value = key
  try {
    await runCatalogCommand(
      'catalog.document.review',
      { expected_version: version, revision_id: revision, reviewed: true },
      payload => managementApi.reviewCatalogDocument(sku, link, payload),
    )
    confirmedKeys.value = { ...confirmedKeys.value, [key]: true }
    await read.refresh()
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '资料回执待核对。'
  } finally {
    if (confirmingKey.value === key) confirmingKey.value = ''
  }
}

const read = useCatalogRead(signal => managementApi.getCatalogGovernance(offset.value, signal), () => String(offset.value), { cache: 'no-store' })

const summary = computed(() =>
  (read.data.value?.items ?? []).reduce(
    (sum, row) => ({
      known: sum.known + row.known,
      applicable: sum.applicable + row.applicable,
      observations: sum.observations + row.observations,
      unresolved: sum.unresolved + row.unresolved,
    }),
    { known: 0, applicable: 0, observations: 0, unresolved: 0 },
  ),
)

const coveragePct = computed(() => {
  if (!summary.value.applicable) return 0
  return Math.round((summary.value.known / summary.value.applicable) * 1000) / 10
})

const rows = computed(() => [...(read.data.value?.items ?? [])].sort((left, right) => right.unresolved - left.unresolved))
</script>

<template>
  <section class="gov-card">
    <div class="gov-head">
      <div>
        <h2>选型资料待办</h2>
        <p v-if="read.data.value" class="gov-sub">
          本页规格覆盖率
          <strong class="mono">{{ summary.applicable ? `${summary.known} / ${summary.applicable} (${coveragePct}%)` : '暂无适用规格' }}</strong>
          · 单型号咨询：{{ summary.observations ? `${summary.unresolved} / ${summary.observations} 次缺少规格或手册依据` : '暂无观测' }}
        </p>
      </div>
      <div class="gov-head-right">
        <div v-if="summary.applicable" class="gov-bar-track" :title="`规格覆盖率 ${coveragePct}%`">
          <div class="gov-bar-fill" :style="{ transform: `scaleX(${Math.min(100, coveragePct) / 100})` }"></div>
        </div>
        <button type="button" class="gov-btn" :disabled="read.loading.value" @click="read.refresh">
          <span v-if="read.loading.value" class="spinner" aria-hidden="true"></span>
          <span>{{ read.loading.value ? '刷新中…' : '刷新待办' }}</span>
        </button>
      </div>
    </div>

    <p v-if="read.loading.value && !read.data.value" class="gov-note" role="status">正在读取目录与咨询记录…</p>
    <p v-else-if="read.error.value" class="gov-error" role="alert">{{ read.error.value.message }}</p>

    <template v-else-if="read.data.value">
      <div v-if="rows.length" class="todo-grid">
        <article v-for="row in rows" :key="row.sku_id" class="todo-item">
          <div class="todo-top">
            <div class="todo-title-wrap">
              <h3 class="mono">{{ row.model }}</h3>
              <div class="todo-badges">
                <span v-if="row.missing.length" class="gov-badge warning">待补 {{ row.missing.length }} 项规格</span>
                <span v-else-if="row.documents.some(item => !item.usable)" class="gov-badge info">手册待核对</span>
                <span v-else-if="!row.documents.length" class="gov-badge warning">未关联资料</span>
                <span v-else class="gov-badge success">资料完备</span>
              </div>
            </div>
            <a class="gov-btn" :href="`#/catalog/manage?sku_id=${encodeURIComponent(row.sku_id)}`">去维护</a>
          </div>

          <p v-if="row.missing.length" class="todo-desc">
            待补规格：{{ row.missing.map(item => `${item.label}（${item.reports} 次提及）`).join('、') }}
          </p>
          <p v-if="row.manual_misses" class="todo-desc">{{ row.manual_misses }} 次咨询未检索到适用手册片段。</p>
          <p v-if="!row.documents.length" class="todo-desc">
            尚未关联技术资料。<a href="#/knowledge">前往知识库</a>
          </p>
          <p v-if="!row.missing.length && row.documents.length && row.documents.every(item => item.usable) && !row.unresolved" class="todo-desc">
            当前未发现缺失规格或过期手册关联，可直接供 AI 选型与规格对比引用。
          </p>

          <details v-for="doc in row.documents.filter(item => !item.usable)" :key="doc.id" class="todo-doc-fold">
            <summary>{{ doc.title }} · 待核对</summary>
            <p class="todo-desc">{{ doc.basis }}</p>
            <p v-if="doc.current" class="todo-desc">
              原关联 <code class="mono">{{ doc.revision_id?.slice(0, 12) ?? '未登记' }}</code> → 当前发布 <code class="mono">{{ doc.current.slice(0, 12) }}</code>
            </p>
            <div class="todo-doc-actions">
              <a class="gov-link" :href="doc.document_id && doc.revision_id ? `#/knowledge/documents/${encodeURIComponent(doc.document_id)}?revision_id=${encodeURIComponent(doc.revision_id)}` : '#/knowledge/library'">查看资料</a>
              <button
                v-if="doc.current"
                type="button"
                :class="['gov-btn', { 'gov-btn-success': confirmedKeys[`${row.sku_id}:${doc.id}`] }]"
                :disabled="blocked || confirmingKey === `${row.sku_id}:${doc.id}`"
                @click="confirmDocument(row.sku_id, row.version, doc.id, doc.current)"
              >
                <span v-if="confirmingKey === `${row.sku_id}:${doc.id}`" class="spinner" aria-hidden="true"></span>
                <span>
                  {{
                    confirmingKey === `${row.sku_id}:${doc.id}`
                      ? '核对中…'
                      : confirmedKeys[`${row.sku_id}:${doc.id}`]
                        ? '已确认关联 ✓'
                        : `确认关联 ${row.model}`
                  }}
                </span>
              </button>
            </div>
          </details>
        </article>
      </div>
      <p v-else class="gov-note">本页没有型号。</p>

      <div class="gov-pager">
        <button type="button" class="gov-btn" :disabled="offset === 0" @click="offset -= PAGE_SIZE">上一页</button>
        <button type="button" class="gov-btn" :disabled="!read.data.value.more" @click="offset += PAGE_SIZE">下一页</button>
      </div>
    </template>

    <p v-if="error" class="gov-error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.gov-card {
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  padding: 22px 24px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 18px;
}
.gov-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.gov-head h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: var(--color-text);
}
.gov-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--color-secondary);
}
.gov-sub strong {
  color: var(--color-text);
}
.gov-head-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.gov-bar-track {
  width: 140px;
  height: 5px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  overflow: hidden;
}
.gov-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--color-success);
  transform-origin: left;
  transition: transform 360ms cubic-bezier(0.16, 1, 0.3, 1);
}
.mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}
.gov-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.gov-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
}
.gov-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.gov-btn-success {
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  color: var(--color-success);
  font-weight: 600;
}

.gov-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid transparent;
}
.gov-badge.warning { background: var(--color-warning-bg); color: var(--color-warning); border-color: var(--color-warning-border); }
.gov-badge.info { background: var(--color-selected); color: var(--color-primary-hover); border-color: var(--color-primary-border); }
.gov-badge.success { background: var(--color-success-bg); color: var(--color-success); border-color: var(--color-success-border); }

.todo-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.todo-item {
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  display: grid;
  gap: 10px;
  align-content: start;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.todo-item:hover {
  border-color: var(--color-primary-border);
  background: var(--color-surface);
}
.todo-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}
.todo-title-wrap {
  display: grid;
  gap: 4px;
}
.todo-top h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
  color: var(--color-text);
}
.todo-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.todo-desc {
  margin: 0;
  font-size: 12px;
  color: var(--color-secondary);
  line-height: 1.5;
}
.todo-desc a,
.gov-link {
  color: var(--color-primary);
  font-size: 12px;
  text-decoration: none;
}
.todo-doc-fold {
  border-top: 1px solid var(--color-border);
  padding-top: 8px;
  font-size: 12px;
  display: grid;
  gap: 6px;
}
.todo-doc-fold summary {
  cursor: pointer;
  color: var(--color-text);
  font-weight: 600;
}
.todo-doc-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  flex-wrap: wrap;
}
.gov-pager {
  display: flex;
  gap: 8px;
}
.gov-note {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-secondary);
}
.gov-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12.5px;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
.spinner {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.7s linear infinite;
  display: inline-block;
}

@container maintenance (max-width: 1020px) {
  .todo-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container maintenance (max-width: 720px) {
  .gov-card { padding: 12px; }
  .todo-grid { grid-template-columns: minmax(0, 1fr); }
  .gov-btn { height: auto; min-height: 44px; white-space: normal; }
}
</style>
