<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { PlatformApi, PlatformApiError } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { onAccessInvalidated } from '../services/access-context'
import { receiptLabels, type Receipt } from '../services/knowledge-management'
import { knowledgeClient, knowledgeStatusLabel, type KnowledgeDocumentDetail, KnowledgeClientError } from '../services/knowledge'
import Icon from './Icon.vue'

const props = defineProps<{ jobId?: string; linkedSkuId?: string; filename?: string }>()
const api = new PlatformApi(resolveBaseUrl())
const items = ref<Receipt[]>([])
const revisions = ref<Record<string, KnowledgeDocumentDetail>>({})
const error = ref('')
const busy = ref(false)
const loaded = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let request: AbortController | undefined
let disposed = false
let refreshRequested = false
const terminal = (status: string) => ['published', 'deduplicated', 'failed'].includes(status)

const stats = computed(() => {
  const total = items.value.length
  const ok = items.value.filter(i => ['published', 'deduplicated'].includes(i.status)).length
  const failed = items.value.filter(i => i.status === 'failed').length
  const running = Math.max(0, total - ok - failed)
  return { total, ok, running, failed }
})

function tone(status: string) {
  if (['published', 'deduplicated'].includes(status)) return 'is-ok'
  if (status === 'failed') return 'is-danger'
  return 'is-info'
}

async function refresh() {
  if (disposed || document.hidden) return
  if (busy.value) { refreshRequested = true; return }
  refreshRequested = false
  clearTimeout(timer)
  request = new AbortController()
  const signal = AbortSignal.any([request.signal, AbortSignal.timeout(20000)])
  const processing = new Set(items.value.filter(item => !terminal(item.status)).map(item => item.job_id))
  busy.value = true
  error.value = ''
  try {
    const access = await api.knowledgeAccess(signal)
    signal.throwIfAborted()
    if (!access.can_manage) { items.value = []; revisions.value = {}; throw new Error('没有上传记录的读取权限。') }
    if (props.jobId) {
      const receipt = await api.knowledgeReceipt(props.jobId, signal)
      if (receipt.job_id !== props.jobId) throw new Error('回执与原上传任务不匹配。')
      let filename = props.filename
      if (!filename) {
        try { filename = (await api.knowledgeReceipts(signal)).items.find(item => item.job_id === receipt.job_id)?.filename }
        catch (reason) { if (signal.aborted || ((reason instanceof PlatformApiError || reason instanceof KnowledgeClientError) && [401, 403].includes(reason.status ?? 0))) throw reason }
      }
      signal.throwIfAborted()
      items.value = [{ ...receipt, filename }]
    } else {
      const recent = await api.knowledgeReceipts(signal)
      signal.throwIfAborted()
      items.value = recent.items
    }
    signal.throwIfAborted()
    revisions.value = {}
    loaded.value = true
    if (items.value.some(item => processing.has(item.job_id) && item.status === 'published'))
      window.dispatchEvent(new Event('zhanggui:knowledge-changed'))
    for (const item of items.value) {
      if (item.result_doc_id) {
        try {
          const doc = await knowledgeClient.getDocument(item.result_doc_id, signal, 'admin')
          signal.throwIfAborted()
          if (doc.id === item.result_doc_id && doc.latest_revision_id === doc.revision_id
            && doc.revisions.some(revision => revision.revision_id === doc.revision_id))
            revisions.value[item.job_id] = doc
        }
        catch (reason) {
          if (signal.aborted || ((reason instanceof PlatformApiError || reason instanceof KnowledgeClientError) && [401, 403].includes(reason.status ?? 0))) throw reason
          delete revisions.value[item.job_id]
        }
      }
    }
  } catch (reason) {
    if (!request.signal.aborted && !disposed) {
      if ((reason instanceof PlatformApiError || reason instanceof KnowledgeClientError) && [401, 403, 404].includes(reason.status ?? 0)) { items.value = []; revisions.value = {} }
      error.value = reason instanceof Error ? reason.message : '记录读取失败，已保留上次状态。'
    }
  } finally {
    busy.value = false
    if (!disposed && !document.hidden) {
      if (refreshRequested) timer = setTimeout(refresh, 0)
      else if (items.value.some(item => !terminal(item.status))) timer = setTimeout(refresh, 5000)
    }
  }
}
function visibility() {
  clearTimeout(timer)
  if (document.hidden) { request?.abort(); items.value = []; revisions.value = {}; loaded.value = false }
  else void refresh()
}
watch(() => props.jobId, () => {
  request?.abort()
  items.value = []
  revisions.value = {}
  loaded.value = false
  error.value = ''
  void refresh()
}, { flush: 'sync' })
onMounted(() => { document.addEventListener('visibilitychange', visibility); void refresh() })
const unsubscribe = onAccessInvalidated(() => {
  disposed = true
  request?.abort()
  clearTimeout(timer)
  items.value = []
  revisions.value = {}
})
onBeforeUnmount(() => { unsubscribe(); disposed = true; clearTimeout(timer); request?.abort(); document.removeEventListener('visibilitychange', visibility) })
</script>

<template>
  <section class="ur-root" :aria-label="jobId ? '本次处理记录' : '我的最近上传'">
    <div v-if="loaded && items.length && !error" class="ur-stats">
      <div class="ur-stat-card"><span>当前记录</span><strong class="mono">{{ stats.total }}</strong></div>
      <div class="ur-stat-card is-ok"><span>已完成 / 复用</span><strong class="mono">{{ stats.ok }}</strong></div>
      <div class="ur-stat-card is-info"><span>处理中</span><strong class="mono">{{ stats.running }}</strong></div>
      <div class="ur-stat-card is-danger"><span>处理失败</span><strong class="mono">{{ stats.failed }}</strong></div>
    </div>

    <header class="ur-head">
      <div>
        <h2>{{ jobId ? '本次处理记录' : '我的最近上传' }}</h2>
        <p>仅展示当前账号可读取的{{ jobId ? '本次记录' : '最近记录，并非全部管理员的处理队列' }}。上传回执只标识处理结果，文档的最新修订可能来自后续发布。</p>
      </div>
      <button class="ur-btn" type="button" :disabled="busy" @click="refresh">{{ busy ? '正在读取…' : '刷新状态' }}</button>
    </header>

    <p v-if="error" class="ur-alert" role="alert">{{ error }}</p>
    <p v-if="!loaded && busy" class="ur-note" role="status">正在读取上传记录…</p>
    <div v-else-if="loaded && !error && !items.length && !busy" class="ur-empty">
      <Icon name="download" :size="24" />
      <p>{{ jobId ? '本次记录暂不可读，请刷新核对。' : '暂无最近上传记录。' }}</p>
    </div>

    <p v-if="error && items.length" class="ur-note">下方保留上次读取的记录，请刷新核对最新状态。</p>
    <article v-for="item in items" :key="item.job_id" :class="['ur-card', tone(item.status)]">
      <div class="ur-card-head">
        <h3>{{ item.filename || '资料处理记录（文件名未取得）' }}</h3>
        <code class="ur-job-id mono">{{ item.job_id.slice(0, 12) }}</code>
      </div>

      <div class="ur-pipeline">
        <div class="ur-stage">
          <span class="ur-stage-label">① 上传回执</span>
          <span :class="['ur-badge', tone(item.status)]">{{ receiptLabels[item.status] ?? item.status }}</span>
        </div>
        <span class="ur-arrow" aria-hidden="true">→</span>
        <div class="ur-stage">
          <span class="ur-stage-label">② 结果文档的最新修订</span>
          <span :class="['ur-badge', revisions[item.job_id] ? tone(revisions[item.job_id]!.status) : 'is-neutral']">
            {{ revisions[item.job_id] ? knowledgeStatusLabel(revisions[item.job_id]!.status) : '未取得修订状态' }}
          </span>
        </div>
      </div>

      <p v-if="item.result_doc_id" class="ur-note">
        结果文档 <code class="mono ur-document-id">{{ item.result_doc_id }}</code>
        <template v-if="revisions[item.job_id]?.revision_id">
          · 最新修订 <code class="mono ur-document-id">{{ revisions[item.job_id]!.revision_id }}</code>
        </template>
      </p>
      <p v-if="item.result_doc_id" class="ur-note">
        {{ item.status === 'deduplicated' ? '已复用现有内容，回执无法证明新增修订。' : '本次上传对应的原修订无法从回执核实。' }}
      </p>
      <p v-if="item.error_code" class="ur-alert" role="alert">处理未完成：{{ item.error_code }}。请保留记录并联系维护者核对。</p>

      <div class="ur-actions">
        <button v-if="item.error_code || (item.result_doc_id && !revisions[item.job_id])"
          class="ur-btn" type="button" :disabled="busy" @click="refresh">重读处理状态</button>
        <a v-if="item.result_doc_id && revisions[item.job_id]" class="ur-btn" :href="`#/knowledge/documents/${encodeURIComponent(item.result_doc_id)}?view=admin`">查看文档 ↗</a>
        <a v-if="jobId && linkedSkuId && ['published', 'deduplicated'].includes(item.status)" class="ur-btn" :href="`#/catalog/sku/${encodeURIComponent(linkedSkuId)}`">查看商品与资料关联</a>
      </div>

      <details class="ur-details">
        <summary>诊断详情</summary>
        <p>任务标识：<code class="mono">{{ item.job_id }}</code></p>
        <p>商品关联须在商品详情中核对；复用已发布内容不代表新增关联。</p>
      </details>
    </article>
  </section>
</template>

<style scoped>
.ur-document-id { overflow-wrap: anywhere; }
.ur-root { container: receipts / inline-size; display: grid; grid-template-columns: minmax(0, 1fr); overflow-wrap: anywhere; gap: 16px; }
.ur-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(140px, 100%), 1fr)); gap: 12px; }
.ur-stat-card {
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-surface);
  display: grid;
  gap: 4px;
  box-shadow: var(--shadow-card);
}
.ur-stat-card span { font-size: 13px; color: var(--color-secondary); }
.ur-stat-card strong { font-size: 22px; color: var(--color-text); }
.ur-stat-card.is-ok strong { color: var(--color-success); }
.ur-stat-card.is-info strong { color: var(--color-link); }
.ur-stat-card.is-danger strong { color: var(--color-danger); }
.ur-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
}
.ur-head h2 { margin: 0 0 4px; font-size: 16px; font-weight: 700; color: var(--color-text); }
.ur-head p { margin: 0; font-size: 13px; color: var(--color-secondary); }
.ur-card {
  padding: 18px 20px;
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 12px;
}
.ur-card.is-ok { border-left-color: var(--color-success); }
.ur-card.is-info { border-left-color: var(--color-link); }
.ur-card.is-danger { border-left-color: var(--color-danger); }
.ur-card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.ur-card-head h3 { margin: 0; font-size: 15px; color: var(--color-text); }
.ur-job-id { font-size: 13px; color: var(--color-secondary); background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 6px; padding: 2px 7px; }
.ur-pipeline { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.ur-stage { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; }
.ur-stage-label { color: var(--color-secondary); font-weight: 500; }
.ur-arrow { color: var(--color-muted); }
.ur-badge { font-size: 13px; font-weight: 600; padding: 2px 9px; border-radius: 999px; }
.ur-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ur-badge.is-info { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.ur-badge.is-danger { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.ur-badge.is-neutral { background: var(--color-surface); color: var(--color-secondary); border: 1px solid var(--color-border); }
.ur-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.ur-btn {
  display: inline-flex;
  align-items: center;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}
.ur-btn { border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); }
.ur-btn:hover:not(:disabled) { border-color: var(--color-primary); color: var(--color-primary); background: var(--color-selected); }
.ur-alert { margin: 0; padding: 10px 12px; border-radius: 8px; background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); font-size: 13px; }
.ur-note { margin: 0; font-size: 13px; color: var(--color-secondary); }
.ur-empty { display: grid; justify-items: center; gap: 10px; padding: 36px 16px; border: 1px dashed var(--color-border-strong); border-radius: 12px; color: var(--color-secondary); }
.ur-empty p { margin: 0; }
.ur-details { border-top: 1px solid var(--color-border); padding-top: 10px; font-size: 13px; color: var(--color-secondary); }
.ur-details summary { cursor: pointer; font-weight: 600; }
.ur-details p { margin: 6px 0 0; overflow-wrap: anywhere; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@container receipts (max-width: 620px) {
  .ur-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .ur-card, .ur-stat-card { padding: 12px; }
  .ur-pipeline { display: grid; grid-template-columns: minmax(0, 1fr); }
  .ur-stage { flex-wrap: wrap; gap: 4px; }
  .ur-arrow { display: none; }
  .ur-head { flex-wrap: wrap; }
  .ur-btn, .ur-details summary { min-height: 44px; height: auto; white-space: normal; }
}
</style>
