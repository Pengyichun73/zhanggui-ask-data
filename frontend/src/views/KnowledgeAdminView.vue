<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppShell from '../layouts/AppShell.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import KnowledgeUploadRecords from '../components/KnowledgeUploadRecords.vue'
import Icon from '../components/Icon.vue'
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
const access = useCatalogRead(signal => api.knowledgeAccess(signal), () => 'knowledge-admin-access', { cache: 'no-store' })
const offset = ref(0)
const keyword = ref('')
const status = ref<KnowledgeStatus>('published')
const query = computed(() => ({ status: status.value, offset: offset.value, limit: PAGE_SIZE }))
const documents = useKnowledgeDocuments(query)
const items = computed(() =>
  documents.data.value?.items.filter(item =>
    `${item.title} ${item.name}`.toLowerCase().includes(keyword.value.trim().toLowerCase()),
  ) ?? [],
)
const currentPage = computed(() => Math.floor(offset.value / PAGE_SIZE) + 1)
const totalPages = computed(() => Math.max(1, Math.ceil((documents.data.value?.total ?? 0) / PAGE_SIZE)))

const statusTabs: { value: KnowledgeStatus; label: string }[] = [
  { value: 'published', label: '已发布' },
  { value: 'queued', label: '排队中' },
  { value: 'parsing', label: '解析中' },
  { value: 'embedding', label: '向量化中' },
  { value: 'indexing', label: '索引中' },
  { value: 'needs_ocr', label: '需要 OCR' },
  { value: 'failed', label: '失败' },
]

function statusTone(st: string) {
  if (st === 'published') return 'is-ok'
  if (st === 'failed') return 'is-danger'
  if (st === 'needs_ocr' || st === 'queued') return 'is-warn'
  return 'is-info'
}

watch(status, () => { offset.value = 0 })
</script>

<template>
  <AppShell variant="admin" content-width="fluid">
    <section class="ka-page">
      <header class="ka-hero">
        <div class="ka-hero-copy">
          <span class="ka-eyebrow">
            <Icon :name="uploads ? 'download' : 'book-open'" :size="13" />
            <span>商品知识 · {{ uploads ? '流水线与回执' : '文档资产巡检' }}</span>
          </span>
          <h1>{{ uploads ? (creating ? '上传资料' : '上传与处理记录') : '已发布资料' }}</h1>
          <p>{{ uploads ? '选择商品、准备内容、核对预检结果，再查看实际处理状态。' : '检索已发布知识文档；补充、勘误及恢复操作从文档详情进入。' }}</p>
        </div>
        <div class="ka-hero-actions">
          <a v-if="uploads && creating" class="ka-btn-secondary" href="#/admin/knowledge/uploads">返回处理记录</a>
          <a v-if="access.data.value?.can_manage && !creating" class="ka-btn-primary" href="#/admin/knowledge/uploads?new=1">+ 上传资料</a>
        </div>
      </header>

      <div v-if="access.loading.value" class="ka-state" role="status">正在读取知识管理权限…</div>
      <div v-else-if="access.error.value" class="ka-alert danger" role="alert">
        <span>{{ access.error.value.message }}</span>
        <button type="button" class="ka-btn-secondary" @click="access.refresh">重新读取</button>
      </div>
      <div v-else-if="!access.data.value?.can_manage" class="ka-state" role="status">
        没有知识资料管理权限。仍可从商品详情查看可访问的资料与支持。
      </div>

      <template v-else-if="uploads">
        <KnowledgeManagement v-if="creating" :key="skuId ?? 'new'" upload-only :linked-sku-id="skuId" />
        <KnowledgeUploadRecords v-else :key="jobId ?? 'recent'" :job-id="jobId" :linked-sku-id="skuId" />
      </template>

      <template v-else>
        <div class="ka-panel">
          <div class="ka-status-tabs" role="tablist" aria-label="按文档状态筛选">
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              role="tab"
              :aria-selected="status === tab.value"
              :class="['ka-tab', { 'is-active': status === tab.value }]"
              @click="status = tab.value"
            >
              {{ tab.label }}
            </button>
          </div>

          <div class="ka-toolbar">
            <div class="ka-search-box">
              <Icon name="search" :size="14" class="ka-search-icon" />
              <input v-model="keyword" type="search" placeholder="筛选本页资料名称…" aria-label="筛选本页名称" />
              <button v-if="keyword" type="button" class="ka-clear-btn" aria-label="清空" @click="keyword = ''">
                <Icon name="x" :size="12" />
              </button>
            </div>
            <span v-if="documents.data.value" class="ka-total-pill mono">共 {{ documents.data.value.total }} 份</span>
            <button type="button" class="ka-btn-secondary" :disabled="documents.loading.value" @click="documents.refresh">
              {{ documents.loading.value ? '刷新中…' : '刷新资料' }}
            </button>
          </div>

          <div v-if="documents.loading.value && !documents.data.value" class="ka-state" role="status">正在读取资料…</div>
          <div v-else-if="documents.error.value" class="ka-alert danger" role="alert">{{ documents.error.value.message }}</div>
          <div v-else-if="!items.length" class="ka-empty">
            <Icon name="book-open" :size="24" />
            <p>{{ keyword ? '本页没有匹配资料，可清空筛选或翻页查找。' : '当前状态下没有资料。上传受理不代表已经发布。' }}</p>
            <button v-if="keyword" type="button" class="ka-btn-secondary" @click="keyword = ''">清空筛选</button>
          </div>

          <ul v-else class="ka-doc-list">
            <li v-for="item in items" :key="item.id" :class="['ka-doc-row', statusTone(item.status)]">
              <span class="ka-doc-icon" aria-hidden="true"><Icon name="file-text" :size="16" /></span>
              <div class="ka-doc-info">
                <a class="ka-doc-title" :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">{{ item.title || item.name }}</a>
                <div class="ka-doc-meta">
                  <span :class="['ka-badge', statusTone(item.status)]">{{ knowledgeStatusLabel(item.status) }}</span>
                  <span class="ka-page-chip mono">{{ item.page_count }} 页</span>
                  <span v-if="item.source_missing" class="ka-badge is-warn">来源暂不可读</span>
                </div>
              </div>
              <a class="ka-btn-secondary" :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">查看文档 ↗</a>
            </li>
          </ul>

          <nav v-if="documents.data.value" class="ka-pager" aria-label="资料分页">
            <span class="ka-pager-info mono">第 {{ currentPage }} / {{ totalPages }} 页 · 每页 {{ PAGE_SIZE }} 份 · 共 {{ documents.data.value.total }} 份</span>
            <div class="ka-pager-btns">
              <button type="button" class="ka-btn-secondary" :disabled="offset === 0 || documents.loading.value" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button>
              <button type="button" class="ka-btn-secondary" :disabled="offset + PAGE_SIZE >= documents.data.value.total || documents.loading.value" @click="offset += PAGE_SIZE">下一页</button>
            </div>
          </nav>
        </div>
      </template>
    </section>
  </AppShell>
</template>

<style scoped>
.ka-page { max-width: 1240px; width: 100%; margin: 0 auto; display: grid; gap: 20px; }
.ka-hero {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 20px 24px;
  border: 1px solid var(--color-border);
  border-left: 4px solid var(--color-link);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: 0 2px 10px -2px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.04);
}
.ka-hero-copy { display: grid; gap: 5px; }
.ka-eyebrow { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--color-primary); }
.ka-hero h1 { margin: 0; font-size: 22px; font-weight: 700; color: var(--color-text); }
.ka-hero p { margin: 0; font-size: 13.5px; color: var(--color-secondary); }
.ka-hero-actions { display: flex; gap: 10px; align-items: center; }
.ka-panel {
  padding: 20px 22px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: 0 2px 10px -2px rgba(15, 23, 42, 0.05), 0 1px 2px rgba(15, 23, 42, 0.04);
  display: grid;
  gap: 16px;
}
.ka-status-tabs { display: flex; flex-wrap: wrap; gap: 6px; padding: 5px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.ka-tab {
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 500;
  padding: 6px 12px;
  border-radius: 7px;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.ka-tab:hover { color: var(--color-text); }
.ka-tab.is-active {
  background: var(--color-surface);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
}
.ka-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.ka-search-box {
  flex: 1 1 240px;
  min-width: 180px;
  height: 36px;
  padding: 0 12px;
  display: flex;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
}
.ka-search-box:focus-within { border-color: var(--color-primary); box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent); }
.ka-search-icon { color: var(--color-muted); }
.ka-search-box input { flex: 1; min-width: 0; border: 0; outline: none; background: transparent; font-size: 13px; color: var(--color-text); }
.ka-clear-btn { border: 0; background: transparent; color: var(--color-muted); cursor: pointer; display: grid; place-items: center; }
.ka-total-pill { font-size: 12px; font-weight: 600; color: var(--color-primary); background: var(--color-selected); border: 1px solid var(--color-primary-border); border-radius: 999px; padding: 3px 10px; }
.ka-btn-primary, .ka-btn-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}
.ka-btn-primary { border: 0; color: #fff; background: linear-gradient(135deg, var(--color-link) 0%, var(--color-primary) 100%); box-shadow: 0 3px 10px -2px color-mix(in srgb, var(--color-link) calc(0.35 * 100%), transparent); }
.ka-btn-secondary { border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); }
.ka-btn-secondary:hover:not(:disabled) { border-color: var(--color-primary); color: var(--color-primary); background: var(--color-selected); }
.ka-btn-secondary:disabled { opacity: 0.45; cursor: not-allowed; }
.ka-doc-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.ka-doc-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 13px 16px;
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-surface);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.ka-doc-row.is-ok { border-left-color: #059669; }
.ka-doc-row.is-warn { border-left-color: #d97706; }
.ka-doc-row.is-danger { border-left-color: #dc2626; }
.ka-doc-row.is-info { border-left-color: var(--color-link); }
.ka-doc-row:hover { box-shadow: 0 6px 16px -6px rgba(15, 23, 42, 0.08); }
.ka-doc-icon { width: 36px; height: 36px; border-radius: 9px; background: var(--color-surface-subtle); color: var(--color-primary); display: grid; place-items: center; flex-shrink: 0; }
.ka-doc-info { flex: 1; min-width: 0; display: grid; gap: 5px; }
.ka-doc-title { font-size: 14px; font-weight: 600; color: var(--color-text); text-decoration: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ka-doc-title:hover { color: var(--color-primary); }
.ka-doc-meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.ka-badge { font-size: 11px; font-weight: 600; padding: 1px 8px; border-radius: 999px; }
.ka-badge.is-ok { background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }
.ka-badge.is-warn { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.ka-badge.is-danger { background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; }
.ka-badge.is-info { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.ka-page-chip { font-size: 11.5px; color: var(--color-secondary); background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 4px; padding: 1px 6px; }
.ka-pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-top: 12px; border-top: 1px solid var(--color-border); }
.ka-pager-info { font-size: 12.5px; color: var(--color-secondary); }
.ka-pager-btns { display: flex; gap: 8px; }
.ka-state, .ka-empty { padding: 28px 18px; text-align: center; color: var(--color-secondary); border: 1px dashed var(--color-border-strong); border-radius: 12px; display: grid; justify-items: center; gap: 10px; }
.ka-empty p { margin: 0; font-size: 13.5px; }
.ka-alert { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px; border-radius: 10px; font-size: 13px; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@media (max-width: 767px) {
  .ka-doc-row { flex-direction: column; align-items: flex-start; }
}
</style>
