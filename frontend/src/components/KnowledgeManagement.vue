<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { navigate } from '../platform'
import { PlatformApi, PlatformApiError } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { knowledgeStatusLabel } from '../services/knowledge'
import { contentFingerprint, receiptLabels, type Governance, type Receipt, type RecoveryApproval, type RecoveryInventory, type RecoveryPreview, type RecoveryReceipt } from '../services/knowledge-management'
import AppSelect from './AppSelect.vue'
import ProductPicker from './ProductPicker.vue'
import KnowledgeUploadRecords from './KnowledgeUploadRecords.vue'

const props = defineProps<{documentId?: string; linkedSkuId?: string; uploadOnly?: boolean}>()
const api = new PlatformApi(resolveBaseUrl())
const lifetime = new AbortController()
const canManage = ref(false), visible = ref(false), busy = ref(false)
const canRecover = ref(false)
const detail = ref<Governance>(), receipts = ref<Receipt[]>([])
const mode = ref(props.documentId ? 'supplement' : 'new'), relation = ref('supplements'), source = ref(''), sku = ref(props.linkedSkuId ?? ''), scope = ref(''), summary = ref('')
const step = ref(1)
const submittedJob = ref('')
const submittedSku = ref('')
const submitted = ref(false)
const submitting = ref(false)
const dirty = computed(() => !submitted.value && Boolean(file.value || text.value || attachments.value.length || summary.value || scope.value))
let acceptedHash = window.location.hash
function beforeLeave(event: BeforeUnloadEvent) { if (dirty.value || submitting.value) { event.preventDefault(); event.returnValue = '' } }
function routeLeave(event: HashChangeEvent) {
  if ((dirty.value || submitting.value) && !window.confirm(submitting.value ? '请求仍在处理中，离开后请通过上传记录核对回执。确认离开？' : '尚未提交的资料将丢失，确认离开？')) {
    event.stopImmediatePropagation()
    history.replaceState(null, '', acceptedHash)
  } else acceptedHash = window.location.hash
}
const file = ref<File>(), text = ref(''), attachments = ref<File[]>([]), pages = ref(''), embedded = ref('')
const notice = ref(''), error = ref(''), review = ref(''), revokeId = ref('')
const recovery = ref<RecoveryInventory>(), recoveryPreview = ref<RecoveryPreview>(), recoveryReceipt = ref<RecoveryReceipt>()
const recoveryBusy = ref(false), recoveryKey = ref(sessionStorage.getItem('knowledge-recovery-pending-key') ?? '')
const pendingApproval = ref<RecoveryApproval>()
const executionKey = ref(sessionStorage.getItem('knowledge-recovery-execution-key') ?? '')
try {
  const stored = sessionStorage.getItem('knowledge-recovery-pending-payload')
  if (stored) pendingApproval.value = JSON.parse(stored) as RecoveryApproval
} catch { sessionStorage.removeItem('knowledge-recovery-pending-payload') }
let pendingForm: FormData | undefined
const writable = computed(() => canManage.value && (!props.documentId || !!detail.value?.published_source_ids?.length))
function invalidate() { pendingForm = undefined; review.value = ''; notice.value = ''; error.value = ''; submitted.value = false; if (step.value >= 3) step.value = 2 }
watch([mode, relation, source, sku, scope, summary, file, text, attachments, pages, embedded], invalidate, { flush: 'sync' })
function files(event: Event) { return Array.from((event.target as HTMLInputElement).files ?? []) }
function tokens(value: string) { return value.trim().split(/[\s,，]+/u).filter(Boolean) }
function problem(reason: unknown) {
  if (reason instanceof PlatformApiError && [401, 403].includes(reason.status)) {
    canManage.value = false; canRecover.value = false; visible.value = false
    detail.value = undefined; receipts.value = []; pendingForm = undefined; review.value = ''
    recovery.value = undefined; recoveryPreview.value = undefined; recoveryReceipt.value = undefined
  }
  error.value = reason instanceof Error ? reason.message : '请求未完成，请重新读取。'
}
async function refresh() {
  const signal = lifetime.signal
  const access = await api.knowledgeAccess(signal)
  canManage.value = access.can_manage === true
  canRecover.value = access.can_recover === true
  visible.value = canManage.value || canRecover.value || Boolean(props.documentId && access.can_read_governance)
  detail.value = props.documentId && visible.value ? await api.knowledgeGovernance(props.documentId, signal) : undefined
  receipts.value = canManage.value && !props.uploadOnly ? (await api.knowledgeReceipts(signal)).items : []
  recovery.value = canRecover.value && !props.uploadOnly ? await api.knowledgeRecoveryInventory(signal) as RecoveryInventory : undefined
}
async function act(operation: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { await operation() } catch (reason) { if (!lifetime.signal.aborted) problem(reason) }
  finally { busy.value = false }
}
onMounted(() => { void act(refresh); window.addEventListener('beforeunload', beforeLeave); window.addEventListener('hashchange', routeLeave, true) })
onBeforeUnmount(() => { lifetime.abort(); window.removeEventListener('beforeunload', beforeLeave); window.removeEventListener('hashchange', routeLeave, true) })

async function preflight() {
  invalidate()
  if (mode.value === 'supersede' && !source.value) throw new Error('请选择要替换的已发布来源。')
  const content = mode.value === 'supplement' ? text.value.trim().replace(/\r\n?/g, '\n') : ''
  if (Boolean(file.value) === Boolean(content) || (content && mode.value !== 'supplement')) throw new Error('请选择一个文件，或单独填写补充文字。')
  const blob = file.value ?? new Blob([content + '\n'])
  if (!blob.size || blob.size > 32 * 1024 ** 2) throw new Error('主文件为空或超过 32 MiB。')
  const figurePages = tokens(pages.value), extracts = tokens(embedded.value)
  if (figurePages.length !== attachments.value.length || figurePages.some(page => !/^[1-9]\d*$/.test(page)) ||
      extracts.some(value => !/^[1-9]\d{0,5}:[1-9]\d{0,5}$/.test(value)) || extracts.length + figurePages.length > 4 ||
      (extracts.length && !file.value?.name.toLowerCase().endsWith('.pdf')) || attachments.value.some(image => image.size > 2 * 1024 ** 2)) {
    throw new Error('请核对图示页码和格式。合计最多四张，每张附图最多 2 MiB。')
  }
  const intent: Record<string,string> = {upload_mode: mode.value}
  if (mode.value !== 'new') intent.target_doc_id = props.documentId!
  if (mode.value === 'supplement') intent.relation_type = relation.value
  if (mode.value === 'supersede') intent.target_source_id = source.value
  if (sku.value.trim()) intent.linked_sku_id = sku.value.trim()
  if (scope.value.trim()) intent.effective_scope = scope.value.trim()
  if (summary.value.trim()) intent.summary = summary.value.trim()
  const result = await api.knowledgePreflight({...intent, filename: file.value?.name ?? '补充说明.md', size_bytes: blob.size,
    sha256: await contentFingerprint(blob)}, lifetime.signal)
  const form = new FormData()
  for (const [key, value] of Object.entries(intent)) form.append(key, value)
  if (file.value) form.append('file', file.value); else form.append('supplement_text', content)
  attachments.value.forEach((image, index) => { form.append('figure_files[]', image); form.append('figure_pages', figurePages[index]) })
  extracts.forEach(value => form.append('pdf_figures', value))
  pendingForm = form
  review.value = (result.deduplicated ? '发现可复用的已发布修订。' : '此内容需要处理。') +
    (mode.value === 'supersede' ? '发布成功后将切换所选来源。' : '提交后可查询实际回执。')
  step.value = 3
}
async function submit() {
  if (!pendingForm) return
  const form = pendingForm
  submittedSku.value = sku.value
  invalidate()
  step.value = 4
  notice.value = '若未收到确认，请先刷新最近回执，再决定是否重新提交。'
  submitting.value = true
  let result: Awaited<ReturnType<typeof api.knowledgeUpload>>
  try { result = await api.knowledgeUpload(form, AbortSignal.any([lifetime.signal, AbortSignal.timeout(120000)])) }
  finally { submitting.value = false }
  submitted.value = true
  submittedJob.value = result.job_id
  notice.value = `${receiptLabels[result.status] ?? result.status} · ${result.job_id}`
  await refresh()
}
async function revoke() {
  const result = await api.revokeKnowledgeRelation(revokeId.value, lifetime.signal)
  if (result.status !== 'revoked') throw new Error('撤销状态待核对，请刷新。')
  revokeId.value = ''; notice.value = '关系已撤销。'; await refresh()
}
async function previewRecovery(documentId: string) {
  if (recoveryBusy.value || !canRecover.value) return
  recoveryBusy.value = true; error.value = ''; recoveryReceipt.value = undefined
  try { recoveryPreview.value = await api.knowledgeRecoveryPreview(documentId, lifetime.signal) as RecoveryPreview }
  catch (reason) { problem(reason) }
  finally { recoveryBusy.value = false }
}
async function recoveryPage(offset: number) {
  if (recoveryBusy.value || !canRecover.value) return
  recoveryBusy.value = true; error.value = ''
  try { recovery.value = await api.knowledgeRecoveryInventory(lifetime.signal, offset) as RecoveryInventory }
  catch (reason) { if (!lifetime.signal.aborted) problem(reason) }
  finally { recoveryBusy.value = false }
}
function saveApprovalKey(key: string) {
  recoveryKey.value = key
  sessionStorage.setItem('knowledge-recovery-pending-key', key)
}
function clearPendingApproval() {
  recoveryKey.value = ''; pendingApproval.value = undefined
  sessionStorage.removeItem('knowledge-recovery-pending-key')
  sessionStorage.removeItem('knowledge-recovery-pending-payload')
}
async function approveRecovery() {
  const preview = recoveryPreview.value
  if (!preview?.eligible || recoveryBusy.value || recoveryKey.value || executionKey.value) return
  const payload: RecoveryApproval = { document_id: preview.document_id, snapshot_hash: preview.snapshot_hash,
    expires_at: preview.expires_at, idempotency_key: crypto.randomUUID().replaceAll('-', '') }
  pendingApproval.value = payload
  sessionStorage.setItem('knowledge-recovery-pending-payload', JSON.stringify(payload))
  saveApprovalKey(payload.idempotency_key); recoveryBusy.value = true; error.value = ''
  try {
    await submitApproval(payload)
  } catch (reason) { problem(reason) }
  finally { recoveryBusy.value = false }
}
async function submitApproval(payload: RecoveryApproval) {
  try {
    recoveryReceipt.value = await api.knowledgeRecoveryConfirm(payload, lifetime.signal) as RecoveryReceipt
  } catch (reason) {
    if (reason instanceof PlatformApiError && (reason.code === 'KNOWLEDGE_RECOVERY_CONFLICT' || reason.status === 422)) {
      clearPendingApproval(); recoveryPreview.value = undefined
    }
    throw reason
  }
  recoveryPreview.value = undefined
  clearPendingApproval()
  notice.value = recoveryReceipt.value.message
}
async function recoverApprovalReceipt() {
  const key = executionKey.value || recoveryKey.value
  if (!key || recoveryBusy.value) return
  recoveryBusy.value = true; error.value = ''
  try {
    recoveryReceipt.value = await api.knowledgeRecoveryReceipt(key, lifetime.signal) as RecoveryReceipt
    if (['indexed_pending_publication','published'].includes(recoveryReceipt.value.status)) clearExecutionKey()
    clearPendingApproval()
    notice.value = recoveryReceipt.value.message
  } catch (reason) {
    problem(reason)
    if (reason instanceof PlatformApiError && reason.status === 404 && pendingApproval.value) {
      error.value = '未找到审批回执；可使用已保存的原请求内容与同一请求键安全重试。'
    }
  }
  finally { recoveryBusy.value = false }
}
function clearExecutionKey() {
  executionKey.value = ''
  sessionStorage.removeItem('knowledge-recovery-execution-key')
}
async function executeRecovery() {
  const receipt = recoveryReceipt.value
  if (!canRecover.value || recoveryBusy.value || !receipt || receipt.status !== 'approved' || recoveryKey.value) return
  if (executionKey.value && executionKey.value !== receipt.idempotency_key) return
  executionKey.value = receipt.idempotency_key
  sessionStorage.setItem('knowledge-recovery-execution-key', executionKey.value)
  recoveryBusy.value = true; error.value = ''
  try {
    const result = await api.knowledgeRecoveryExecute(executionKey.value, lifetime.signal)
    if (result.idempotency_key !== executionKey.value || !['indexed_pending_publication','published'].includes(result.status)) {
      throw new Error('执行回执待核对，请使用原键重新读取。')
    }
    recoveryReceipt.value = result
    clearExecutionKey()
    notice.value = result.message
  } catch (reason) {
    problem(reason)
    if (reason instanceof PlatformApiError && [404, 409, 422].includes(reason.status)) clearExecutionKey()
  } finally { recoveryBusy.value = false }
}
async function retryOriginalApproval() {
  if (!pendingApproval.value || recoveryBusy.value) return
  recoveryBusy.value = true; error.value = ''
  try { await submitApproval(pendingApproval.value) }
  catch (reason) { problem(reason) }
  finally { recoveryBusy.value = false }
}
</script>

<template>
  <section v-if="visible || error" class="panel governance-panel" aria-label="知识资料治理">
    <div class="section-heading"><h2>{{ documentId ? '资料关系与高级维护' : '上传资料' }}</h2><button type="button" class="text-button" :disabled="busy" @click="act(refresh)">刷新权限与状态</button></div>
    <template v-if="detail">
      <ul v-if="detail.relations.length"><li v-for="edge in detail.relations" :key="edge.id">
        {{ ({ supplements: '补充说明', errata: '参数勘误', supersedes: '版本替代' } as Record<string,string>)[edge.relation_type] }} ·
        <button class="text-button" @click="navigate(`/knowledge/documents/${edge.source_doc_id === documentId ? edge.target_doc_id : edge.source_doc_id}`)">查看关联文档</button>
        {{ edge.summary }} {{ edge.effective_scope }}
        <button v-if="canManage && edge.relation_type !== 'supersedes'" class="text-button" :disabled="busy" @click="revokeId = edge.id">撤销关联</button>
      </li></ul><p v-else>暂无已登记的资料关系。</p>
      <div v-if="revokeId" class="inline-actions"><span>确认撤销这条关联？</span><button class="button secondary" :disabled="busy" @click="act(revoke)">确认撤销</button><button class="text-button" :disabled="busy" @click="revokeId = ''">返回</button></div>
      <ul v-if="detail.figures.length"><li v-for="figure in detail.figures" :key="figure.id">第 {{ figure.page }} 页 · {{ figure.caption }}</li></ul>
    </template>
    <details v-if="writable" :open="uploadOnly || undefined"><summary>{{ documentId ? '补充或替换这份资料' : '上传新资料' }}</summary>
      <p class="muted small">先选择操作并准备内容，再检查重复与上传内容，核对后手动确认。提交回执不代表资料已经发布；后续状态以服务端记录为准。</p>
      <ol class="upload-steps" aria-label="上传步骤"><li v-for="(label, index) in ['用途与商品', '准备内容', '预检与确认', '处理状态']" :key="label" :aria-current="step === index + 1 ? 'step' : undefined">{{ index + 1 }}. {{ label }}</li></ol>
      <form v-if="step < 4" @submit.prevent="act(preflight)"><fieldset :disabled="busy">
        <div v-show="step === 1" class="upload-step-fields">
        <label v-if="documentId">操作<AppSelect v-model="mode" aria-label="资料治理操作" :options="[{ value: 'new', label: '登记新文档' }, { value: 'supplement', label: '挂载补充或勘误' }, { value: 'supersede', label: '整本换代' }]" /></label>
        <p v-else>用途：登记新资料</p>
        <label v-if="mode === 'supersede'">替换的发布来源<AppSelect v-model="source" aria-label="替换的发布来源" :options="[{ value: '', label: '选择来源', disabled: true }, ...(detail?.published_source_ids ?? []).map(id => ({ value: id, label: id }))]" /></label>
        <ProductPicker v-model="sku" :disabled="busy" />
        <p v-if="!sku">未选择商品：本次只进入知识库，不构成商品资料关联。</p>
        <p v-if="documentId">当前目标文档：{{ documentId }}。补充与替代仅作用于所选发布来源。</p>
        <button class="button primary" type="button" @click="step = 2">下一步：准备内容</button>
        </div>
        <div v-show="step === 2" class="upload-step-fields">
        <template v-if="mode === 'supplement'"><label>关系<AppSelect v-model="relation" aria-label="补充关系类型" :options="[{ value: 'supplements', label: '补充说明' }, { value: 'errata', label: '参数勘误' }]" /></label><label>补充文字（与文件二选一）<textarea v-model="text" /></label></template>
        <label>资料文件（PDF / Markdown）<input type="file" accept=".pdf,.md" @change="file = files($event)[0]" /></label>
        <label>适用范围（可选）<input v-model="scope" maxlength="255" /></label>
        <label>说明（可选）<input v-model="summary" maxlength="512" /></label>
        <details><summary>附加图示</summary><label>图片文件<input type="file" multiple accept="image/jpeg,image/png,image/webp" @change="attachments = files($event)" /></label>
          <label>各图片对应的物理页码，空格分隔<input v-model="pages" placeholder="4 7" /></label><label>PDF 内嵌图的页码:图号，空格分隔<input v-model="embedded" placeholder="4:1" /></label></details>
        <div class="inline-actions"><button class="button secondary" type="button" @click="step = 1">上一步</button><button class="button primary" type="button" @click="step = 3">下一步：预检与确认</button></div>
        </div>
        <div v-if="step === 3" class="upload-step-fields">
          <h3>核对本次上传</h3><dl><dt>文件</dt><dd>{{ file?.name ?? (text ? '补充说明.md' : '未选择文件或文字') }}</dd><dt>用途</dt><dd>{{ ({new: '新资料', supplement: '补充或勘误', supersede: '替代发布来源'} as Record<string,string>)[mode] }}</dd><dt>关联商品</dt><dd><ProductPicker v-if="sku" v-model="sku" :disabled="busy" /><span v-else>不关联商品，仅进入知识库</span></dd><template v-if="documentId"><dt>目标文档</dt><dd>{{ documentId }}</dd></template><dt>适用范围</dt><dd>{{ scope || '未填写' }}</dd><dt>说明</dt><dd>{{ summary || '未填写' }}</dd></dl>
          <p v-if="review" role="status">{{ review }}</p>
          <div class="inline-actions"><button class="button secondary" type="button" @click="step = 2">返回修改</button><button v-if="!review" class="button primary" type="submit">预检文件与重复内容</button><button v-else class="button primary" type="button" @click="act(submit)">核对无误，确认提交</button></div>
        </div>
      </fieldset></form>
      <div v-else><p role="status">{{ notice || '正在核对提交结果…' }}</p><KnowledgeUploadRecords :key="submittedJob" :job-id="submittedJob || undefined" :linked-sku-id="submittedSku || undefined" :filename="file?.name ?? '补充说明.md'" /><a class="button secondary" href="#/admin/knowledge/uploads">返回上传与处理记录</a></div>
    </details>
    <details v-if="canManage && !uploadOnly"><summary>我的最近上传回执</summary><p v-if="!receipts.length">暂无上传记录。</p><ul v-else><li v-for="job in receipts" :key="job.job_id">
      {{ job.filename }} · {{ receiptLabels[job.status] ?? job.status }} <small>{{ job.job_id }}</small> {{ job.error_code }}
      <button v-if="job.result_doc_id" class="text-button" @click="navigate(`/knowledge/documents/${job.result_doc_id}`)">文档详情</button>
    </li></ul></details>
    <details v-if="canRecover && !uploadOnly"><summary>单份索引恢复（{{ recovery?.total ?? '…' }} 项待核对）</summary>
      <p>仅处理当前最新未发布版本。预览并批准后，可显式重放单份既有索引缓存；不启动入库、OCR、PDF 解析或向量化。索引核对完成不等于资料已发布。</p>
      <p v-if="!recovery?.items.length">当前没有失败或待核对版本。</p>
      <ul v-else><li v-for="item in recovery.items" :key="item.document_id">
        <strong>{{ item.title }}</strong> · 最新 {{ item.latest ? knowledgeStatusLabel(item.latest.status) : '缺失' }}
        <span v-if="item.latest?.error_code"> · {{ item.latest.error_message }}（{{ item.latest.error_code }}）</span>
        <span v-if="item.published"> · 已发布版本仍为 {{ item.published.revision_id.slice(0,12) }}</span>
        <span v-else> · 尚无已发布版本</span>
        <button class="text-button" :disabled="recoveryBusy" @click="previewRecovery(item.document_id)">安全预览</button>
      </li></ul>
      <nav v-if="recovery && recovery.total > recovery.limit" class="inline-actions" aria-label="恢复列表分页">
        <button class="text-button" :disabled="recoveryBusy || recovery.offset === 0" @click="recoveryPage(Math.max(0, recovery.offset - recovery.limit))">上一页</button>
        <span>{{ Math.floor(recovery.offset / recovery.limit) + 1 }} / {{ Math.ceil(recovery.total / recovery.limit) }}</span>
        <button class="text-button" :disabled="recoveryBusy || recovery.offset + recovery.limit >= recovery.total" @click="recoveryPage(recovery.offset + recovery.limit)">下一页</button>
      </nav>
      <div v-if="recoveryPreview" class="panel recovery-preview">
        <h3>恢复预览：{{ recoveryPreview.title }}</h3>
        <p>最新 {{ recoveryPreview.latest ? knowledgeStatusLabel(recoveryPreview.latest.status) : '缺失' }} · 发布版本 {{ recoveryPreview.published?.revision_id.slice(0,12) ?? '无' }}</p>
        <p>缓存检查：{{ ({ ready: '校验通过', unavailable: '不可用', not_inspected: '存在前置阻断，未读取缓存' })[recoveryPreview.cache_status] }} · 可用来源 {{ recoveryPreview.source_count }} · 指纹 {{ recoveryPreview.snapshot_hash.slice(0,12) }}</p>
        <p>{{ recoveryPreview.scope }}</p>
        <ul v-if="recoveryPreview.blockers.length"><li v-for="blocker in recoveryPreview.blockers" :key="blocker">{{ blocker }}</li></ul>
        <div class="inline-actions">
          <button class="button primary" :disabled="recoveryBusy || Boolean(recoveryKey) || Boolean(executionKey) || !recoveryPreview.eligible || Date.now() / 1000 >= recoveryPreview.expires_at" @click="approveRecovery">人工批准此单份恢复</button>
          <button class="text-button" :disabled="recoveryBusy" @click="recoveryPreview = undefined">关闭预览</button>
        </div>
      </div>
      <div v-if="recoveryKey" class="inline-actions" role="status">
        <span>上一审批回执未确认；使用原请求键读取，不要再次创建审批。</span>
        <button class="button secondary" :disabled="recoveryBusy" @click="recoverApprovalReceipt">读取原回执</button>
        <button v-if="pendingApproval" class="text-button" :disabled="recoveryBusy" @click="retryOriginalApproval">重试原请求</button>
      </div>
      <p v-if="recoveryReceipt" role="status">{{ recoveryReceipt.message }} · {{ recoveryReceipt.revision_id }}</p>
      <div v-if="executionKey" class="inline-actions" role="status">
        <span>索引执行回执待核对；请读取原回执，避免另建审批。</span>
        <button class="button secondary" :disabled="recoveryBusy" @click="recoverApprovalReceipt">读取执行回执</button>
      </div>
      <div v-if="recoveryReceipt?.status === 'approved'" class="inline-actions">
        <span>仅重放已批准缓存，保留原发布版本；失败后仍需读取原回执。</span>
        <button class="button secondary" :disabled="recoveryBusy || Boolean(recoveryKey) || !recoveryReceipt.preview_expires_at || Date.now() >= Date.parse(recoveryReceipt.execute_before)" @click="executeRecovery">确认重放单份索引</button>
      </div>
    </details>
    <p v-if="notice" role="status">{{ notice }}</p><p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.governance-panel {
  display: grid;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-surface);
  box-shadow: none;
  overflow-wrap: anywhere;
}
.upload-steps { display: grid; grid-template-columns: repeat(4, 1fr); list-style: none; padding: 0; gap: 8px; }
.upload-steps li { padding: 12px; border-bottom: 2px solid var(--color-border); color: var(--color-muted); }
.upload-steps li[aria-current] { background: var(--color-selected); color: var(--color-primary); border-color: var(--color-primary); font-weight: 600; }
.upload-step-fields { display: grid; gap: 16px; grid-column: 1 / -1; }
.upload-step-fields dd { margin: 8px 0 16px; overflow-wrap: anywhere; }
@media (max-width: 767px) { .upload-steps { grid-template-columns: repeat(2, 1fr); } }
.recovery-preview {
  display: grid;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  border-inline-start: 3px solid var(--color-primary);
}
fieldset {
  border: 0;
  padding: 10px 0 0;
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
}
fieldset > button,
fieldset > .inline-actions,
fieldset > details {
  grid-column: 1 / -1;
}
label {
  display: grid;
  gap: 5px;
  min-width: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-secondary);
}
input:not([type="file"]),
textarea {
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 400;
  outline: none;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
input:not([type="file"]) {
  height: 36px;
  padding: 0 11px;
}
textarea {
  min-height: 76px;
  padding: 8px 11px;
  resize: vertical;
}
input:not([type="file"]):hover,
textarea:hover {
  border-color: var(--color-secondary);
}
input:not([type="file"]):focus,
input:not([type="file"]):focus-visible,
textarea:focus,
textarea:focus-visible {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
  outline: none;
}
input[type="file"] {
  width: 100%;
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  font-size: 12.5px;
  color: var(--color-secondary);
}
details {
  border-top: 1px solid var(--color-border);
  padding-top: 8px;
}
summary {
  cursor: pointer;
  padding-block: 4px;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text);
}
li {
  margin-block: 6px;
  font-size: 13px;
}
@media (max-width: 720px) {
  fieldset {
    grid-template-columns: 1fr;
  }
}
</style>
