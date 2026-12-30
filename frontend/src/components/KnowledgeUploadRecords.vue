<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { PlatformApi, PlatformApiError } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { receiptLabels, type Receipt } from '../services/knowledge-management'
import { knowledgeClient, knowledgeStatusLabel, type KnowledgeDocumentDetail } from '../services/knowledge'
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
  busy.value = true
  error.value = ''
  try {
    const access = await api.knowledgeAccess(signal)
    if (!access.can_manage) { items.value = []; revisions.value = {}; throw new Error('没有上传记录的读取权限。') }
    if (props.jobId) {
      const receipt = await api.knowledgeReceipt(props.jobId, signal)
      let filename = props.filename
      if (!filename) {
        try { filename = (await api.knowledgeReceipts(signal)).items.find(item => item.job_id === receipt.job_id)?.filename }
        catch (reason) { if (signal.aborted || (reason instanceof PlatformApiError && [401, 403].includes(reason.status))) throw reason }
      }
      items.value = [{ ...receipt, filename }]
    } else items.value = (await api.knowledgeReceipts(signal)).items
    loaded.value = true
    for (const item of items.value) {
      if (item.result_doc_id) {
        try { revisions.value[item.job_id] = await knowledgeClient.getDocument(item.result_doc_id, signal) }
        catch (reason) {
          if (signal.aborted || (reason instanceof PlatformApiError && [401, 403].includes(reason.status))) throw reason
          delete revisions.value[item.job_id]
        }
      }
    }
  } catch (reason) {
    if (!request.signal.aborted && !disposed) {
      if (reason instanceof PlatformApiError && [401, 403].includes(reason.status)) { items.value = []; revisions.value = {} }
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
  if (document.hidden) request?.abort()
  else void refresh()
}
onMounted(() => { document.addEventListener('visibilitychange', visibility); void refresh() })
onBeforeUnmount(() => { disposed = true; clearTimeout(timer); request?.abort(); document.removeEventListener('visibilitychange', visibility) })
</script>

<template>
  <section class="ur-root" aria-label="我的最近上传">
    <div class="ur-stats">
      <div class="ur-stat-card"><span>当前记录</span><strong class="mono">{{ stats.total }}</strong></div>
      <div class="ur-stat-card is-ok"><span>已完成 / 复用</span><strong class="mono">{{ stats.ok }}</strong></div>
      <div class="ur-stat-card is-info"><span>处理中</span><strong class="mono">{{ stats.running }}</strong></div>
      <div class="ur-stat-card is-danger"><span>处理失败</span><strong class="mono">{{ stats.failed }}</strong></div>
    </div>

    <header class="ur-head">
      <div>
        <h2>{{ jobId ? '本次处理记录' : '我的最近上传' }}</h2>
        <p>仅展示当前账号可读取的{{ jobId ? '本次记录' : '最近记录，并非全部管理员的处理队列' }}。上传回执与知识修订阶段分别展示。</p>
      </div>
      <button class="ur-btn" type="button" :disabled="busy" @click="refresh">{{ busy ? '正在读取…' : '刷新状态' }}</button>
    </header>

    <p v-if="error" class="ur-alert" role="alert">{{ error }}</p>
    <p v-if="!loaded && busy" class="ur-note" role="status">正在读取上传记录…</p>
    <div v-else-if="loaded && !items.length" class="ur-empty">
      <Icon name="download" :size="24" />
      <p>暂无最近上传记录。</p>
      <a class="ur-btn-primary" href="#/admin/knowledge/uploads?new=1">+ 上传资料</a>
    </div>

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
          <span class="ur-stage-label">② 知识修订</span>
          <span :class="['ur-badge', revisions[item.job_id] ? tone(revisions[item.job_id]!.status) : 'is-neutral']">
            {{ revisions[item.job_id] ? knowledgeStatusLabel(revisions[item.job_id]!.status) : '未取得修订状态' }}
          </span>
        </div>
      </div>

      <p v-if="item.error_code" class="ur-alert" role="alert">处理未完成：{{ item.error_code }}。请保留记录并联系维护者核对。</p>

      <div class="ur-actions">
        <a v-if="item.result_doc_id" class="ur-btn" :href="`#/knowledge/documents/${encodeURIComponent(item.result_doc_id)}`">查看文档 ↗</a>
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
.ur-root { display: grid; gap: 16px; }
.ur-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; }
.ur-stat-card {
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-surface);
  display: grid;
  gap: 4px;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
}
.ur-stat-card span { font-size: 12px; color: var(--color-secondary); }
.ur-stat-card strong { font-size: 22px; color: var(--color-text); }
.ur-stat-card.is-ok strong { color: #059669; }
.ur-stat-card.is-info strong { color: var(--color-link); }
.ur-stat-card.is-danger strong { color: #dc2626; }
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
  box-shadow: 0 2px 10px -2px rgba(15, 23, 42, 0.05);
  display: grid;
  gap: 12px;
}
.ur-card.is-ok { border-left-color: #059669; }
.ur-card.is-info { border-left-color: var(--color-link); }
.ur-card.is-danger { border-left-color: #dc2626; }
.ur-card-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.ur-card-head h3 { margin: 0; font-size: 15px; color: var(--color-text); }
.ur-job-id { font-size: 11.5px; color: var(--color-secondary); background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 6px; padding: 2px 7px; }
.ur-pipeline { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.ur-stage { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; }
.ur-stage-label { color: var(--color-secondary); font-weight: 500; }
.ur-arrow { color: var(--color-muted); }
.ur-badge { font-size: 11.5px; font-weight: 600; padding: 2px 9px; border-radius: 999px; }
.ur-badge.is-ok { background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }
.ur-badge.is-info { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.ur-badge.is-danger { background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; }
.ur-badge.is-neutral { background: var(--color-surface); color: var(--color-secondary); border: 1px solid var(--color-border); }
.ur-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.ur-btn, .ur-btn-primary {
  display: inline-flex;
  align-items: center;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}
.ur-btn { border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); }
.ur-btn:hover:not(:disabled) { border-color: var(--color-primary); color: var(--color-primary); background: var(--color-selected); }
.ur-btn-primary { border: 0; color: #fff; background: linear-gradient(135deg, var(--color-link) 0%, var(--color-primary) 100%); }
.ur-alert { margin: 0; padding: 10px 12px; border-radius: 8px; background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; font-size: 13px; }
.ur-note { margin: 0; font-size: 13px; color: var(--color-secondary); }
.ur-empty { display: grid; justify-items: center; gap: 10px; padding: 36px 16px; border: 1px dashed var(--color-border-strong); border-radius: 12px; color: var(--color-secondary); }
.ur-empty p { margin: 0; }
.ur-details { border-top: 1px solid var(--color-border); padding-top: 10px; font-size: 12.5px; color: var(--color-secondary); }
.ur-details summary { cursor: pointer; font-weight: 600; }
.ur-details p { margin: 6px 0 0; overflow-wrap: anywhere; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
</style>
