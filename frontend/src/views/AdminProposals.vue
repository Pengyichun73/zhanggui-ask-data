<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess } from '../services/admin'
import { PlatformApiError } from '../services/api'
import { abandonDraftWait, createProposal, loadPendingProposal, pendingProposal, proposalWriting, readProposalAccess, recoverProposal,
  resolveProposal, retryProposal, settleRecoveredProposal, type Proposal } from '../services/admin-proposals'

const access = useCatalogRead(readAdminAccess, () => 'admin-proposals-access')
const capability = useCatalogRead(readProposalAccess, () => access.data.value?.permissions.includes('ai.propose') ? 'admin-proposals-capability' : null)
const ids = ref('')
const label = ref('')
const reviewed = ref(false)
const current = shallowRef<Proposal | null>(null)
const message = ref('')
const reading = ref(false)
const now = ref(Date.now())
const busy = computed(() => proposalWriting.value || reading.value)
const expired = computed(() => !!current.value && Date.parse(current.value.expires_at) <= now.value)
const changedTargets = computed(() => current.value?.changes.filter(change => change.before !== change.after).length ?? 0)
const confirmationHint = computed(() => {
  if (pendingProposal.value) return '原请求回执待核对，请先取回原状态。'
  if (busy.value) return '正在等待服务端回执，请勿重复提交。'
  if (expired.value) return '提案已超过有效期，请先读取最新状态。'
  if (!capability.data.value?.can_confirm) return '当前身份没有确认此提案的权限。'
  if (!reviewed.value) return '请先核对下方全部目标与差异，再勾选确认。'
  return '已勾选核对；点击确认才会提交整批变更。'
})
const statuses: Record<Proposal['status'], string> = { pending: '等待人工确认', confirmed: '已提交商品变更', rejected: '已拒绝，未修改商品', expired: '已到期，未修改商品', conflicted: '版本冲突，整批未修改' }
let active = true
const clock = window.setInterval(() => { now.value = Date.now() }, 1000)
onBeforeUnmount(() => { active = false; window.clearInterval(clock) })
loadPendingProposal()
function failure(error: unknown) {
  if (!active) return
  if (error instanceof PlatformApiError && [401, 403].includes(error.status)) current.value = null
  message.value = error instanceof Error ? error.message : '回执暂不可确认，请取回原请求状态。'
}
async function apply(task: () => Promise<Proposal>) {
  message.value = ''; reviewed.value = false
  try { const value = await task(); if (active) { current.value = value; now.value = Date.now() } } catch (error) { failure(error) }
}
function draft() {
  const values = ids.value.split(/[\s,，]+/).filter(Boolean)
  if (!values.length || values.length > 50 || new Set(values).size !== values.length || values.some(value => !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value))) {
    message.value = '请输入1至50个不重复的完整SKU编号，用换行或逗号分隔。'; return
  }
  if (!label.value.trim() || label.value.trim().length > 128 || /[@\x00-\x1f\x7f]|\d{7,}/.test(label.value.trim())) {
    message.value = '请填写128字以内的型号标签，勿填写邮箱、电话或个人编号。'; return
  }
  void apply(() => createProposal(values, label.value.trim()))
}
async function recover() {
  if (busy.value) return
  const pending = pendingProposal.value
  const reference = pending?.createKey ?? pending?.proposalId ?? current.value?.id
  if (!reference) return
  reading.value = true; message.value = ''; reviewed.value = false
  try {
    const value = await recoverProposal(reference, !!pending?.createKey)
    if (value) {
      settleRecoveredProposal(value)
      if (active) { current.value = value; now.value = Date.now() }
    } else if (active) message.value = '尚未查到提案，原整理请求可能仍在执行。不会自动新建或确认。'
  } catch (error) { failure(error) } finally { if (active) reading.value = false }
}
function settle(action: 'confirm' | 'reject') {
  if (!current.value || !reviewed.value || expired.value || current.value.status !== 'pending' || busy.value || pendingProposal.value) return
  const proposal = current.value
  void apply(() => resolveProposal(proposal, action))
}
function reset() { if (!busy.value && !pendingProposal.value) { current.value = null; reviewed.value = false; message.value = '' } }
</script>

<template>
  <div class="view-header"><div><h1>AI 商品提案</h1><p class="view-subtitle">先整理、再核对；确认前只保存提案，不修改商品。</p></div><button class="button secondary" type="button" :disabled="busy" @click="access.refresh(); capability.refresh(); current = null">刷新权限</button></div>
  <section v-if="access.loading.value || capability.loading.value" class="catalog-read-state" role="status">正在读取提案权限…</section>
  <section v-else-if="access.error.value || capability.error.value" class="catalog-read-state" role="alert"><p>{{ access.error.value?.message ?? capability.error.value?.message }}</p></section>
  <section v-else-if="!access.data.value?.can_access_admin || !access.data.value.permissions.includes('ai.propose')" class="catalog-read-state"><h2>当前身份未获商品提案权限</h2><a href="#/catalog">返回货架</a></section>
  <template v-else>
    <AdminModuleNavigation :permissions="access.data.value.permissions" current="/admin/proposals" />
    <section v-if="!capability.data.value?.can_propose" class="catalog-read-state"><h2>AI 商品提案尚未开放</h2><p>需要维护者准备权限表、角色及独立提案开关。</p></section>
    <template v-else>
      <ol class="proposal-flow" aria-label="提案处理顺序"><li>指定目标</li><li>生成预览，不修改商品</li><li>人工核对差异</li><li>确认后读取执行回执</li></ol>
      <p class="catalog-reading-note">仅支持批量替换「型号标签」，不改变型号编号、规格、厂商证据或订单。每次最多50个目标，有效期5分钟；标签不经过知识或问数索引。</p>
      <p v-if="message" role="alert">{{ message }}</p>
      <section v-if="pendingProposal" class="catalog-management-form" aria-labelledby="proposal-recovery"><h2 id="proposal-recovery">原请求回执待核对</h2><p>请先取回原状态；本页仍保留创建请求时可用原键重试，确认请求刷新后也保留原键恢复。确认请求不明时禁止新建。</p><div class="gallery-controls"><button type="button" :disabled="busy" @click="recover">取回原状态</button><button type="button" :disabled="busy" @click="apply(retryProposal)">使用原请求重试</button><button v-if="pendingProposal.createKey" type="button" :disabled="busy" @click="abandonDraftWait(); reset()">停止等待整理</button></div><p v-if="pendingProposal.createKey" class="catalog-reading-note">停止等待只放弃本页追踪；迟到提案不会自动执行，并在5分钟后到期。</p></section>
      <form v-if="!current" class="catalog-management-form" @submit.prevent="draft"><fieldset :disabled="busy || !!pendingProposal"><legend>指定商品与目标标签</legend><label>完整 SKU 编号（换行或逗号分隔，最多50个）<textarea v-model="ids" rows="4" maxlength="3300" required /></label><label>替换后的型号标签<input v-model="label" maxlength="128" required /></label><p class="catalog-reading-note">只有标签送入模型整理；目标、当前资料和版本由服务器读取。请勿填写个人信息。</p><button class="button primary" type="submit">{{ proposalWriting ? '正在整理…' : '生成待确认提案' }}</button></fieldset></form>
      <section v-else class="catalog-management-form" aria-labelledby="proposal-preview"><h2 id="proposal-preview">商品标签变更预览</h2><p role="status">{{ statuses[current.status] }}<template v-if="current.status === 'pending' && expired"> · 有效期已过，请取回服务端状态</template></p><p>目标 {{ current.target_count }} 个 · 到期 {{ new Date(current.expires_at).toLocaleString('zh-CN') }}</p>
        <p class="catalog-reading-note">{{ changedTargets }} 个目标的标签有变化，{{ current.target_count - changedTargets }} 个保持不变。以下为生成提案时的快照，当前版本仍由服务端在确认时核验。</p>
        <div class="admin-audit-scroll" tabindex="0" role="region" aria-label="商品标签变更前后对比，可横向滚动"><table class="admin-audit-table proposal-diff-table"><caption class="sr-only">提案生成时的标签与拟变更值，不代表当前实时资料</caption><thead><tr><th scope="col">商品型号</th><th scope="col">提案时标签</th><th scope="col">拟变更为</th><th scope="col">预期版本</th></tr></thead><tbody><tr v-for="change in current.changes" :key="change.sku_id" :class="{ 'proposal-changed': change.before !== change.after }"><th scope="row"><a :href="`#/catalog/sku/${encodeURIComponent(change.sku_id)}`">{{ change.model_code }}</a><small>{{ change.sku_id }}</small><span>{{ change.before === change.after ? '保持不变' : '标签有变更' }}</span></th><td>{{ change.before ?? '未设置' }}</td><td>{{ change.after }}</td><td>{{ change.expected_version }}</td></tr></tbody></table></div>
        <p class="catalog-reading-note">任一目标版本变化，整批不执行。服务端回执到达前不会显示成功。确认权限仅用于本人提案，不支持审批他人提案。</p>
        <label v-if="current.status === 'pending'" class="proposal-review-check"><input v-model="reviewed" type="checkbox" :disabled="busy || expired || !!pendingProposal" />我已核对全部目标与前后差异</label>
        <p v-if="current.status === 'pending'" class="catalog-reading-note" role="status">{{ confirmationHint }}</p>
        <div class="gallery-controls"><button v-if="current.status === 'pending'" type="button" :disabled="!reviewed || busy || expired || !!pendingProposal || !capability.data.value.can_confirm" @click="settle('confirm')">确认整批修改</button><button v-if="current.status === 'pending'" type="button" :disabled="!reviewed || busy || expired || !!pendingProposal || !capability.data.value.can_confirm" @click="settle('reject')">拒绝提案</button><button type="button" :disabled="busy" @click="recover">取回最新状态</button><button type="button" :disabled="busy || !!pendingProposal" @click="reset">另建提案</button></div>
        <p v-if="current.status === 'confirmed'">已变更 {{ current.result?.changed.length ?? 0 }} 个型号；商品事实已提交，无向量或搜索投影更新。</p>
      </section>
    </template>
  </template>
</template>

<style scoped>
.proposal-flow { display: flex; flex-wrap: wrap; gap: var(--space-12) var(--space-24); padding: var(--space-16) var(--space-24); border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); color: var(--ink-secondary); font-size: var(--font-auxiliary); }
.proposal-flow li { margin-inline-start: var(--space-16); }
.proposal-diff-table th { text-align: start; font-weight: var(--weight-medium); }
.proposal-diff-table tbody th { min-width: 150px; overflow-wrap: anywhere; }
.proposal-diff-table small, .proposal-diff-table tbody th span { display: block; margin-top: var(--space-4); color: var(--ink-secondary); font-size: var(--font-auxiliary); }
.proposal-diff-table .proposal-changed td:nth-child(3) { background: var(--bg-subtle); border-inline-start: 2px solid var(--accent); }
.proposal-review-check { display: flex; align-items: flex-start; gap: var(--space-8); margin-block: var(--space-16); }
</style>
