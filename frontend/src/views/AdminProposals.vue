<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess } from '../services/admin'
import { PlatformApiError } from '../services/api'
import {
  abandonDraftWait, createProposal, loadPendingProposal, pendingProposal, proposalWriting, readProposalAccess, recoverProposal,
  resolveProposal, retryProposal, settleRecoveredProposal, type Proposal,
} from '../services/admin-proposals'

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
const activeStep = computed(() => {
  if (!current.value) return proposalWriting.value ? 1 : 0
  return current.value.status === 'pending' ? 2 : 3
})
const statusBadgeTone = computed(() => {
  if (!current.value) return 'neutral'
  if (current.value.status === 'confirmed') return 'success'
  if (current.value.status === 'pending') return expired.value ? 'danger' : 'warning'
  if (current.value.status === 'conflicted' || current.value.status === 'expired') return 'danger'
  return 'neutral'
})
const confirmationHint = computed(() => {
  if (pendingProposal.value) return '原请求回执待核对，请先取回原状态。'
  if (busy.value) return '正在等待服务端回执，请勿重复提交。'
  if (expired.value) return '提案已超过有效期，请先读取最新状态。'
  if (!capability.data.value?.can_confirm) return '当前身份没有确认此提案的权限。'
  if (!reviewed.value) return '请先核对下方全部目标与差异，再勾选确认。'
  return '已勾选核对；点击确认才会提交整批变更。'
})
const statuses: Record<Proposal['status'], string> = {
  pending: '等待人工确认',
  confirmed: '已提交商品变更',
  rejected: '已拒绝，未修改商品',
  expired: '已到期，未修改商品',
  conflicted: '版本冲突，整批未修改',
}
const flowSteps = [
  '指定目标',
  '生成预览，不修改商品',
  '人工核对差异',
  '确认后读取执行回执',
]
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
  <div class="proposals-page">
    <AdminModuleNavigation v-if="access.data.value?.can_access_admin" :permissions="access.data.value.permissions" current="/admin/proposals" />

    <div class="view-header">
      <div>
        <span class="prop-eyebrow">AI GOVERNANCE · HUMAN-IN-THE-LOOP</span>
        <h1>AI 商品提案</h1>
        <p>先整理、再核对；确认前只保存提案，不修改商品。任一目标版本变化，整批不执行。</p>
      </div>
      <button class="prop-btn" type="button" :disabled="busy" @click="access.refresh(); capability.refresh(); current = null">刷新权限</button>
    </div>

    <section v-if="access.loading.value || capability.loading.value" class="prop-panel state-panel" role="status">
      <h2>正在读取提案权限…</h2>
      <p>正在校验当前身份的 AI 商品提案与确认权限。</p>
    </section>

    <section v-else-if="access.error.value || capability.error.value" class="prop-panel state-panel" role="alert">
      <h2>权限读取失败</h2>
      <p>{{ access.error.value?.message ?? capability.error.value?.message }}</p>
      <button class="prop-btn" type="button" @click="access.refresh(); capability.refresh()">重新读取</button>
    </section>

    <section v-else-if="!access.data.value?.can_access_admin || !access.data.value.permissions.includes('ai.propose')" class="prop-panel state-panel">
      <h2>当前身份未获商品提案权限</h2>
      <p>需要具备管理员身份及独立提案权限后才能使用。</p>
      <a class="prop-btn" href="#/catalog">返回货架</a>
    </section>

    <section v-else-if="!capability.data.value?.can_propose" class="prop-panel state-panel">
      <h2>AI 商品提案尚未开放</h2>
      <p>需要维护者准备权限表、角色及独立提案开关。</p>
    </section>

    <template v-else>
      <ol class="proposal-flow" aria-label="提案处理顺序">
        <li
          v-for="(stepLabel, idx) in flowSteps"
          :key="stepLabel"
          :class="['flow-step', { done: idx < activeStep, active: idx === activeStep }]"
        >
          <span class="step-num">{{ idx + 1 }}</span>
          <span>{{ stepLabel }}</span>
        </li>
      </ol>

      <p class="muted-small">仅支持批量替换「型号标签」，不改变型号编号、规格、厂商证据或订单。每次最多 50 个目标，有效期 5 分钟；标签不经过知识或问数索引。</p>

      <p v-if="message" class="prop-alert danger" role="alert">{{ message }}</p>

      <section v-if="pendingProposal" class="recovery-banner" aria-labelledby="proposal-recovery">
        <h2 id="proposal-recovery">原请求回执待核对</h2>
        <p>请先取回原状态；本页仍保留创建请求时可用原键重试，确认请求刷新后也保留原键恢复。确认请求不明时禁止新建。</p>
        <div class="inline-actions">
          <button type="button" class="prop-btn prop-btn-primary" :disabled="busy" @click="recover">取回原状态</button>
          <button type="button" class="prop-btn" :disabled="busy" @click="apply(retryProposal)">使用原请求重试</button>
          <button v-if="pendingProposal.createKey" type="button" class="prop-btn" :disabled="busy" @click="abandonDraftWait(); reset()">停止等待整理</button>
        </div>
        <p v-if="pendingProposal.createKey" class="muted-small">停止等待只放弃本页追踪；迟到提案不会自动执行，并在 5 分钟后到期。</p>
      </section>

      <form v-if="!current" class="prop-panel section-card" @submit.prevent="draft">
        <fieldset class="draft-fieldset" :disabled="busy || !!pendingProposal">
          <div class="section-head">
            <h2>指定商品与目标标签</h2>
            <span class="prop-badge neutral">最多 50 个 SKU</span>
          </div>
          <div class="field">
            <label for="prop-sku-ids">完整 SKU 编号（换行或逗号分隔，最多 50 个）</label>
            <div class="input-box">
              <textarea id="prop-sku-ids" v-model="ids" rows="4" maxlength="3300" placeholder="例如：&#10;sku_wash_pro10&#10;sku_ac_silent3p" required />
            </div>
          </div>
          <div class="field">
            <label for="prop-target-label">替换后的型号标签（128 字以内，勿填个人信息）</label>
            <div class="input-box">
              <input id="prop-target-label" v-model="label" type="text" maxlength="128" placeholder="输入统一整理后的型号标签" required />
            </div>
          </div>
          <p class="muted-small">只有标签送入模型整理；目标、当前资料和版本由服务器读取。请勿填写邮箱、电话或个人编号。</p>
          <div class="inline-actions">
            <button class="prop-btn prop-btn-primary" type="submit">{{ proposalWriting ? '正在整理…' : '生成待确认提案' }}</button>
          </div>
        </fieldset>
      </form>

      <section v-else class="prop-panel section-card" aria-labelledby="proposal-preview">
        <div class="section-head">
          <div>
            <h2 id="proposal-preview">商品标签变更预览</h2>
            <p class="muted-small">{{ changedTargets }} 个目标的标签有变化，{{ current.target_count - changedTargets }} 个保持不变。以下为生成提案时的快照，当前版本仍由服务端在确认时核验。</p>
          </div>
          <span :class="['prop-badge', statusBadgeTone]" role="status">
            {{ statuses[current.status] }}<template v-if="current.status === 'pending' && expired"> · 已到期</template>
          </span>
        </div>

        <div class="meta-strip">
          <span>提案编号：<strong class="mono">{{ current.id }}</strong></span>
          <span>目标数量：<strong class="mono">{{ current.target_count }} 个</strong></span>
          <span>有效期截止：<strong class="mono">{{ new Date(current.expires_at).toLocaleString('zh-CN', { hour12: false }) }}</strong></span>
        </div>

        <div class="diff-table-scroll" tabindex="0" role="region" aria-label="商品标签变更前后对比，可横向滚动">
          <table class="proposal-diff-table">
            <caption class="sr-only">提案生成时的标签与拟变更值，不代表当前实时资料</caption>
            <thead>
              <tr>
                <th scope="col">商品型号</th>
                <th scope="col">提案时标签</th>
                <th scope="col">拟变更为</th>
                <th scope="col">预期版本</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="change in current.changes" :key="change.sku_id" :class="{ 'proposal-changed': change.before !== change.after }">
                <th scope="row">
                  <div class="sku-title-row">
                    <a class="sku-link" :href="`#/catalog/sku/${encodeURIComponent(change.sku_id)}`">{{ change.model_code }}</a>
                    <span :class="['prop-badge', change.before === change.after ? 'neutral' : 'info']">
                      {{ change.before === change.after ? '保持不变' : '标签有变更' }}
                    </span>
                  </div>
                  <small class="sku-sub">{{ change.sku_id }}</small>
                </th>
                <td>{{ change.before ?? '未设置' }}</td>
                <td class="after-cell">{{ change.after }}</td>
                <td class="mono">v{{ change.expected_version }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <p class="muted-small">任一目标版本变化，整批不执行。服务端回执到达前不会显示成功。确认权限仅用于本人提案，不支持审批他人提案。</p>

        <div v-if="current.status === 'pending'" class="review-check-box">
          <label class="checkbox-label">
            <input v-model="reviewed" type="checkbox" :disabled="busy || expired || !!pendingProposal" />
            <span>我已核对全部目标与前后差异</span>
          </label>
          <p class="muted-small" role="status">{{ confirmationHint }}</p>
        </div>

        <div v-if="current.status === 'confirmed'" class="confirmed-receipt">
          <strong>已变更 {{ current.result?.changed.length ?? 0 }} 个型号；商品事实已提交，无向量或搜索投影更新。</strong>
        </div>

        <div class="inline-actions">
          <button
            v-if="current.status === 'pending'"
            type="button"
            class="prop-btn prop-btn-primary"
            :disabled="!reviewed || busy || expired || !!pendingProposal || !capability.data.value.can_confirm"
            @click="settle('confirm')"
          >
            确认整批修改
          </button>
          <button
            v-if="current.status === 'pending'"
            type="button"
            class="prop-btn prop-btn-danger"
            :disabled="!reviewed || busy || expired || !!pendingProposal || !capability.data.value.can_confirm"
            @click="settle('reject')"
          >
            拒绝提案
          </button>
          <button type="button" class="prop-btn" :disabled="busy" @click="recover">取回最新状态</button>
          <button type="button" class="prop-btn" :disabled="busy || !!pendingProposal" @click="reset">另建提案</button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.proposals-page {
  max-width: 1220px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.prop-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.prop-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.prop-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.prop-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.prop-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.prop-btn-danger {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
}
.prop-btn-danger:hover:not(:disabled) {
  background: #fee2e2;
}
.prop-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.prop-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
}
.prop-badge.info { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.prop-badge.success { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.prop-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.prop-badge.danger { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }
.prop-badge.neutral { background: #f1f5f9; color: #475569; border-color: rgba(15, 23, 42, 0.09); }

.view-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.prop-eyebrow {
  display: inline-block;
  font-size: 11.5px;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: 0.04em;
}
.view-header h1 {
  margin: 3px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.view-header p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.proposal-flow {
  list-style: none;
  margin: 0;
  padding: 14px 18px;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
}
.flow-step {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13px;
  color: #475569;
  padding: 6px 10px;
  border-radius: 8px;
}
.flow-step.active {
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 600;
}
.flow-step.done {
  color: #047857;
}
.step-num {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #475569;
  font-size: 11.5px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.flow-step.active .step-num {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
}
.flow-step.done .step-num {
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: #047857;
}

.prop-alert.danger {
  margin: 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-left: 4px solid #dc2626;
  color: #b91c1c;
  font-size: 13px;
}

.recovery-banner {
  padding: 15px 18px;
  border-radius: 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 4px solid #d97706;
  display: grid;
  gap: 8px;
}
.recovery-banner h2 {
  margin: 0;
  font-size: 14.5px;
  color: #92400e;
}
.recovery-banner p {
  margin: 0;
  font-size: 13px;
  color: #78350f;
}

.section-card {
  padding: 20px 22px;
  display: grid;
  gap: 15px;
}
.draft-fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 14px;
}
.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.section-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}

.field {
  display: grid;
  gap: 6px;
}
.field label {
  font-size: 13px;
  font-weight: 500;
  color: #475569;
}
.input-box {
  display: flex;
  align-items: center;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 12px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box input,
.input-box textarea {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13.5px;
  color: #0f172a;
  padding: 9px 0;
}
.input-box input:focus,
.input-box input:focus-visible,
.input-box textarea:focus,
.input-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box textarea {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
  resize: vertical;
  line-height: 1.55;
}

.meta-strip {
  display: flex;
  align-items: center;
  gap: 10px 18px;
  flex-wrap: wrap;
  padding: 11px 14px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  font-size: 13px;
  color: #475569;
}
.meta-strip strong {
  color: #0f172a;
}

.diff-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.proposal-diff-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 640px;
  font-size: 13px;
}
.proposal-diff-table thead th {
  text-align: left;
  padding: 10px 14px;
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.proposal-diff-table tbody th,
.proposal-diff-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  text-align: left;
  vertical-align: middle;
  color: #0f172a;
}
.proposal-diff-table tbody tr:last-child th,
.proposal-diff-table tbody tr:last-child td {
  border-bottom: 0;
}
.sku-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.sku-link {
  color: #0f172a;
  font-weight: 600;
  text-decoration: none;
}
.sku-link:hover {
  color: #2563eb;
  text-decoration: underline;
}
.sku-sub {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: #64748b;
  font-weight: 400;
}
.proposal-diff-table tr.proposal-changed td.after-cell {
  background: #eff6ff;
  border-left: 2px solid #2563eb;
  color: #1d4ed8;
  font-weight: 600;
}

.review-check-box {
  padding: 13px 15px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 6px;
}
.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
  cursor: pointer;
}
.checkbox-label input {
  accent-color: #2563eb;
  width: 15px;
  height: 15px;
}

.confirmed-receipt {
  padding: 12px 14px;
  border-radius: 8px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 13px;
}

.state-panel {
  padding: 44px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.state-panel h2 {
  margin: 0;
  font-size: 16px;
  color: #0f172a;
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: #475569;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 900px) {
  .proposal-flow {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .proposal-flow {
    grid-template-columns: 1fr;
  }
}
</style>
