<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppShell from '../layouts/AppShell.vue'
import KnowledgeManagement from '../components/KnowledgeManagement.vue'
import KnowledgeUploadRecords from '../components/KnowledgeUploadRecords.vue'
import Icon from '../components/Icon.vue'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { useKnowledgeDocuments, useKnowledgeIngestion } from '../composables/useKnowledge'
import { knowledgeStatusLabel, knowledgeStatuses, knowledgeStatusLabels, type KnowledgeStatus } from '../services/knowledge'
import { PAGE_SIZE } from '../services/pagination'

const props = defineProps<{ hashRoute: string }>()
const parameters = computed(() => new URLSearchParams(props.hashRoute.split('?')[1] ?? ''))
const governance = computed(() => props.hashRoute.split('?')[0] === '/knowledge/governance')
const uploads = computed(() => props.hashRoute.split('?')[0] === '/admin/knowledge/uploads')
const creating = computed(() => uploads.value && parameters.value.get('new') === '1')
const skuId = computed(() => parameters.value.get('sku_id') ?? undefined)
const jobId = computed(() => parameters.value.get('job_id') ?? undefined)
const api = new PlatformApi(resolveBaseUrl())
const access = useCatalogRead(signal => api.knowledgeAccess(signal), () => 'knowledge-admin-access:' + props.hashRoute, { cache: 'no-store' })
const offset = ref(0)
const keyword = ref('')
const status = ref<KnowledgeStatus>('published')
const query = computed(() => ({ q: keyword.value, view: 'admin' as const, status: status.value, offset: offset.value, limit: PAGE_SIZE }))
const managingQueue = () => access.data.value?.can_manage === true && !uploads.value && !governance.value
const documents = useKnowledgeDocuments(query, managingQueue)
const ingestion = useKnowledgeIngestion(managingQueue)
const pipeline = computed(() => {
  const value = ingestion.data.value
  return value && 'counts' in value ? value : null
})
const items = computed(() => documents.data.value?.items ?? [])
const currentPage = computed(() => Math.floor(offset.value / PAGE_SIZE) + 1)
const totalPages = computed(() => Math.max(1, Math.ceil((documents.data.value?.total ?? 0) / PAGE_SIZE)))

const statusTabs = knowledgeStatuses.map(value => ({ value, label: knowledgeStatusLabels[value] }))

function statusTone(st: string) {
  if (st === 'published') return 'is-ok'
  if (st === 'failed') return 'is-danger'
  if (st === 'needs_ocr' || st === 'queued') return 'is-warn'
  return 'is-info'
}

watch([status, keyword, uploads, governance], () => { offset.value = 0 }, { flush: 'sync' })
</script>

<template>
  <AppShell variant="admin" content-width="fluid">
    <section class="ka-page">
      <header class="ka-hero">
        <div class="ka-hero-copy">
          <span class="ka-eyebrow">
            <Icon :name="uploads ? 'download' : 'book-open'" :size="13" />
            <span>商品知识 · {{ uploads ? '上传与处理' : governance ? '资料治理' : '文档与修订' }}</span>
          </span>
          <h1>{{ uploads ? (creating ? '上传资料' : '上传与处理记录') : governance ? '资料关系与恢复' : '资料管理' }}</h1>
          <p>{{ uploads ? '选择商品、准备内容、核对预检结果，再查看实际处理状态。' : '按最新处理状态检索文档，分别核对最新修订和发布版本。' }}</p>
        </div>
        <div class="ka-hero-actions">
          <a v-if="access.data.value?.can_manage && !uploads" class="ka-btn-secondary" href="#/admin/knowledge/uploads">上传与处理记录</a>
          <a v-if="uploads && creating" class="ka-btn-secondary" href="#/admin/knowledge/uploads">返回处理记录</a>
          <a v-if="access.data.value?.can_manage && !creating" class="ka-btn-primary" href="#/admin/knowledge/uploads?new=1">+ 上传资料</a>
        </div>
      </header>

      <div v-if="access.loading.value" class="ka-state" role="status">正在读取知识管理权限…</div>
      <div v-else-if="access.error.value" class="ka-alert danger" role="alert">
        <span>{{ access.error.value.message }}</span>
        <button type="button" class="ka-btn-secondary" @click="access.refresh">重新读取</button>
      </div>
      <KnowledgeManagement v-else-if="governance && (access.data.value?.can_recover || access.data.value?.can_read_governance || access.data.value?.can_manage)"
        :key="hashRoute" :document-id="parameters.get('document_id') || undefined" />
      <div v-else-if="!access.data.value?.can_manage" class="ka-state" role="status">
        没有知识资料管理权限。仍可从商品详情查看可访问的资料与支持。
      </div>

      <template v-else-if="uploads">
        <KnowledgeManagement v-if="creating" :key="skuId ?? 'new'" upload-only :linked-sku-id="skuId" />
        <KnowledgeUploadRecords v-else :key="JSON.stringify([jobId, skuId])" :job-id="jobId" :linked-sku-id="skuId" />
      </template>

      <template v-else>
        <div class="ka-panel" :aria-busy="documents.loading.value">
          <details v-if="pipeline" class="ka-pipeline">
            <summary>入库运行记录 · 最近心跳 {{ pipeline.worker_last_heartbeat_at ?? '未知' }}</summary>
            <p>入库配置 {{ pipeline.enabled ? '开启' : '关闭' }} · 工作进程 {{ pipeline.actual_enabled === null ? '未知' : pipeline.actual_enabled ? '已启用' : '未启用' }}</p>
            <p>解析器 {{ pipeline.parser }} · 嵌入模型 {{ pipeline.embedding_model }} · 检索模式 {{ pipeline.retrieval_mode }}</p>
            <p>最近扫描 {{ pipeline.last_scan_at ?? '未知' }} · 扫描间隔 {{ pipeline.scan_interval_seconds }} 秒</p>
            <p v-if="pipeline.scan_error" role="alert">{{ pipeline.scan_error.message }}</p>
          </details>
          <p v-else-if="ingestion.error.value" role="status">入库运行记录暂不可读取。
            <button type="button" class="ka-btn-secondary" @click="ingestion.refresh()">重新读取</button>
          </p>
          <div class="ka-status-tabs" role="group" aria-label="按文档状态筛选">
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="status === tab.value"
              :class="['ka-tab', { 'is-active': status === tab.value }]"
              @click="status = tab.value"
            >
              {{ tab.label }}<span v-if="pipeline && !keyword.trim()"> · {{ pipeline.counts[tab.value] }}</span>
            </button>
          </div>

          <div class="ka-toolbar">
            <div class="ka-search-box">
              <Icon name="search" :size="14" class="ka-search-icon" />
              <input v-model="keyword" type="search" placeholder="在当前状态下检索标题或文档 ID" aria-label="在当前状态下检索标题或文档 ID" />
              <button v-if="keyword" type="button" class="ka-clear-btn" aria-label="清空" @click="keyword = ''">
                <Icon name="x" :size="12" />
              </button>
            </div>
            <span v-if="documents.data.value && !documents.error.value" class="ka-total-pill mono">
              {{ documents.loading.value ? '正在更新…' : `本页 ${items.length} 份 · 匹配 ${documents.data.value.total} 份` }}
            </span>
            <button type="button" class="ka-btn-secondary" :disabled="documents.loading.value" @click="documents.refresh">
              {{ documents.loading.value ? '刷新中…' : '刷新资料' }}
            </button>
          </div>

          <div v-if="documents.loading.value && !documents.data.value" class="ka-state" role="status">正在读取资料…</div>
          <div v-else-if="documents.error.value" class="ka-alert danger" role="alert">{{ documents.error.value.message }}</div>
          <div v-else-if="!items.length && offset" class="ka-empty" role="status">
            <p>本页暂无资料，可返回第一页重新查看。</p>
            <button type="button" class="ka-btn-secondary" @click="offset = 0">返回第一页</button>
          </div>
          <div v-else-if="!items.length" class="ka-empty" role="status">
            <Icon name="book-open" :size="24" />
            <p>{{ keyword ? '没有匹配资料，可清空筛选。' : '当前状态下没有资料。上传受理不代表已经发布。' }}</p>
            <button v-if="keyword" type="button" class="ka-btn-secondary" @click="keyword = ''">清空筛选</button>
          </div>

          <ul v-else class="ka-doc-list">
            <li v-for="item in items" :key="item.id" :class="['ka-doc-row', statusTone(item.status)]">
              <span class="ka-doc-icon" aria-hidden="true"><Icon name="file-text" :size="16" /></span>
              <div class="ka-doc-info">
                <a class="ka-doc-title" :href="`#/knowledge/documents/${encodeURIComponent(item.id)}?view=admin`">{{ item.title || item.name }}</a>
                <div class="ka-doc-meta">
                  <span :class="['ka-badge', statusTone(item.status)]">最新修订 {{ item.latest_revision_id?.slice(0, 8) || '未取得' }} · {{ knowledgeStatusLabel(item.status) }}</span>
                  <span>发布版 {{ item.published_revision_id && item.published_status === 'published' ? item.published_revision_id.slice(0, 8) : '暂无有效版本' }}</span>
                  <span>可见范围 {{ item.visibility === 'public' ? '公开' : item.visibility === 'private' ? '私有' : '未知' }}</span>
                  <span class="ka-page-chip mono">{{ item.page_count == null ? '页数未知' : item.page_count + ' 页' }}</span>
                  <span v-if="item.source_missing" class="ka-badge is-warn">来源暂不可读</span>
                </div>
              </div>
              <a class="ka-btn-secondary" :href="`#/knowledge/documents/${encodeURIComponent(item.id)}?view=admin`">查看文档 ↗</a>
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
.ka-page { container: knowledge-admin / inline-size; grid-template-columns: minmax(0, 1fr); padding: 16px 20px 32px; overflow-wrap: anywhere; max-width: 1240px; width: 100%; margin: 0 auto; display: grid; gap: 20px; }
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
  box-shadow: var(--shadow-card);
}
.ka-hero-copy { display: grid; gap: 5px; }
.ka-eyebrow { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; color: var(--color-primary); }
.ka-hero h1 { margin: 0; font-size: var(--font-heading); line-height: var(--line-heading); font-weight: 650; color: var(--color-text); }
.ka-hero p { margin: 0; font-size: 13.5px; color: var(--color-secondary); }
.ka-hero-actions { display: flex; gap: 10px; align-items: center; }
.ka-panel {
  grid-template-columns: minmax(0, 1fr);
  padding: 20px 22px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 16px;
}
.ka-status-tabs { display: flex; flex-wrap: wrap; gap: 6px; padding: 5px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.ka-tab {
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 13px;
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
  box-shadow: var(--shadow-card);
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
.ka-total-pill { font-size: 13px; font-weight: 600; color: var(--color-primary); background: var(--color-selected); border: 1px solid var(--color-primary-border); border-radius: 999px; padding: 3px 10px; }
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
.ka-btn-primary { border: 0; color: var(--color-on-primary); background: var(--color-primary); box-shadow: var(--shadow-btn-primary); }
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
.ka-doc-row.is-ok { border-left-color: var(--color-success); }
.ka-doc-row.is-warn { border-left-color: var(--color-warning); }
.ka-doc-row.is-danger { border-left-color: var(--color-danger); }
.ka-doc-row.is-info { border-left-color: var(--color-link); }
.ka-doc-row:hover { box-shadow: var(--shadow-card-hover); }
.ka-doc-icon { width: 36px; height: 36px; border-radius: 9px; background: var(--color-surface-subtle); color: var(--color-primary); display: grid; place-items: center; flex-shrink: 0; }
.ka-doc-info { flex: 1; min-width: 0; display: grid; gap: 5px; }
.ka-doc-title { font-size: 14px; font-weight: 600; color: var(--color-text); text-decoration: none; overflow-wrap: anywhere; }
.ka-doc-title:hover { color: var(--color-primary); }
.ka-doc-meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.ka-badge { font-size: 13px; font-weight: 600; padding: 1px 8px; border-radius: 999px; }
.ka-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ka-badge.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.ka-badge.is-danger { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.ka-badge.is-info { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.ka-page-chip { font-size: 13px; color: var(--color-secondary); background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 4px; padding: 1px 6px; }
.ka-pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-top: 12px; border-top: 1px solid var(--color-border); }
.ka-pager-info { font-size: 13px; color: var(--color-secondary); }
.ka-pager-btns { display: flex; gap: 8px; }
.ka-state, .ka-empty { padding: 28px 18px; text-align: center; color: var(--color-secondary); border: 1px dashed var(--color-border-strong); border-radius: 12px; display: grid; justify-items: center; gap: 10px; }
.ka-empty p { margin: 0; font-size: 13.5px; }
.ka-alert { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px; border-radius: 10px; font-size: 13px; border: 1px solid var(--color-danger-border); background: var(--color-danger-bg); color: var(--color-danger); }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@container knowledge-admin (max-width: 767px) {
  .ka-panel, .ka-hero { padding: 12px; min-width: 0; }
  .ka-search-box { min-width: 0; flex-basis: 100%; min-height: 44px; }
  .ka-search-box input { font-size: 16px; }
  .ka-hero-actions, .ka-alert, .ka-pager-btns { flex-wrap: wrap; }
  .ka-btn-primary, .ka-btn-secondary, .ka-tab, .ka-clear-btn { min-height: 44px; height: auto; white-space: normal; }
  .ka-doc-info { width: 100%; }
  .ka-doc-row { flex-direction: column; align-items: flex-start; }
}
</style>
