<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { PlatformApi, PlatformApiError } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { receiptLabels, type Receipt } from '../services/knowledge-management'
import { knowledgeClient, knowledgeStatusLabel, type KnowledgeDocumentDetail } from '../services/knowledge'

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
  <section class="upload-records" aria-label="我的最近上传">
    <header class="section-heading"><h2>{{ jobId ? '本次处理记录' : '我的最近上传' }}</h2><button class="button secondary" type="button" :disabled="busy" @click="refresh">{{ busy ? '正在读取…' : '刷新状态' }}</button></header>
    <p>仅展示当前账号可读取的{{ jobId ? '本次记录' : '最近记录，并非全部管理员的处理队列' }}。上传回执与知识修订阶段分别展示。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="!loaded && busy" role="status">正在读取上传记录…</p>
    <p v-else-if="loaded && !items.length">暂无最近上传。<a href="#/admin/knowledge/uploads?new=1">上传资料</a></p>
    <article v-for="item in items" :key="item.job_id" class="upload-record">
      <h3>{{ item.filename || '资料处理记录（文件名未取得）' }}</h3>
      <p role="status">上传回执：{{ receiptLabels[item.status] ?? item.status }}</p>
      <p>知识修订：{{ revisions[item.job_id] ? knowledgeStatusLabel(revisions[item.job_id]!.status) : '未取得修订状态' }}</p>
      <p v-if="item.error_code" role="alert">处理未完成：{{ item.error_code }}。请保留记录并联系维护者核对。</p>
      <div class="inline-actions">
        <a v-if="item.result_doc_id" class="button secondary" :href="`#/knowledge/documents/${encodeURIComponent(item.result_doc_id)}`">查看文档</a>
        <a v-if="jobId && linkedSkuId && ['published', 'deduplicated'].includes(item.status)" class="button secondary" :href="`#/catalog/sku/${encodeURIComponent(linkedSkuId)}`">查看商品与资料关联</a>
      </div>
      <details><summary>诊断详情</summary><p>任务标识：{{ item.job_id }}</p><p>商品关联须在商品详情中核对；复用已发布内容不代表新增关联。</p></details>
    </article>
  </section>
</template>

<style scoped>
.upload-records { display: grid; gap: 16px; }
.upload-record { padding: 24px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface); }
h3 { margin-top: 0; }
p { color: var(--color-secondary); }
details { margin-top: 16px; overflow-wrap: anywhere; }
</style>
