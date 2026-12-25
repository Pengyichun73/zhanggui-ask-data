<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import Icon from '../components/Icon.vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess } from '../services/admin'
import { PlatformApiError } from '../services/api'
import {
  abandonDraftWait,
  createDocumentBindingProposal,
  createProposal,
  loadPendingProposal,
  pendingProposal,
  proposalWriting,
  readProposalAccess,
  readUnboundDocuments,
  recoverProposal,
  resolveProposal,
  retryProposal,
  settleRecoveredProposal,
  type Proposal,
} from '../services/admin-proposals'

function parseProposalHashParams(): { tab: 'label' | 'document-bind'; doc: string } {
  const hash = typeof window !== 'undefined' ? window.location.hash : ''
  const qIndex = hash.indexOf('?')
  if (qIndex < 0) return { tab: 'document-bind', doc: '' }
  const params = new URLSearchParams(hash.slice(qIndex + 1))
  const tab = params.get('tab') === 'label' ? 'label' : 'document-bind'
  const doc = (params.get('doc') ?? '').trim()
  return { tab, doc: /^[a-f0-9]{64}$/.test(doc) ? doc : '' }
}

const initialHash = parseProposalHashParams()
const activeTab = ref<'document-bind' | 'label'>(initialHash.tab)
const selectedDocIds = ref<string[]>(initialHash.doc ? [initialHash.doc] : [])
const docSearch = ref('')

const access = useCatalogRead(readAdminAccess, () => 'admin-proposals-access')
const capability = useCatalogRead(readProposalAccess, () => access.data.value?.permissions.includes('ai.propose') ? 'admin-proposals-capability' : null)
const unboundDocs = useCatalogRead(readUnboundDocuments, () => capability.data.value?.can_propose ? 'admin-proposals-unbound-docs' : null)
const ids = ref('')
const label = ref('')
const reviewed = ref(false)
const current = shallowRef<Proposal | null>(null)
const message = ref('')
const reading = ref(false)
const now = ref(Date.now())
const busy = computed(() => proposalWriting.value || reading.value)
const remainingMs = computed(() => {
  if (!current.value) return 0
  return Date.parse(current.value.expires_at) - now.value
})
const expired = computed(() => !!current.value && remainingMs.value <= 0)
const remainingLabel = computed(() => {
  if (!current.value) return ''
  if (current.value.status !== 'pending') return statuses[current.value.status]
  if (remainingMs.value <= 0) return '已到期'
  const totalSeconds = Math.ceil(remainingMs.value / 1000)
  const mins = Math.floor(totalSeconds / 60)
  const secs = totalSeconds % 60
  return `剩余 ${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
})
const filteredUnboundDocs = computed(() => {
  const list = unboundDocs.data.value ?? []
  const kw = docSearch.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter(doc =>
    doc.title.toLowerCase().includes(kw) || doc.document_id.toLowerCase().includes(kw),
  )
})
const parsedSkuCount = computed(() => ids.value.split(/[\s,，]+/).filter(Boolean).length)
const isDocBindProposal = computed(() => current.value?.command_type === 'catalog.document_link.bind')
const canConfirmCurrent = computed(() => {
  if (!capability.data.value || !current.value) return false
  if (current.value.command_type === 'catalog.document_link.bind') return capability.data.value.can_confirm_document_bind
  return capability.data.value.can_confirm
})
const changedTargets = computed(() => {
  if (!current.value) return 0
  if (current.value.command_type === 'catalog.variant_label.set') {
    return current.value.changes.filter(change => change.before !== change.after).length
  }
  return current.value.changes.filter(change => change.sku_id !== null && !change.already_linked).length
})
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
  if (!canConfirmCurrent.value) {
    return isDocBindProposal.value ? '此文档绑定提案仅限超级管理员审批确认。' : '当前身份没有确认此提案的权限。'
  }
  if (!reviewed.value) return '请先核对下方全部目标与依据，再勾选确认。'
  return isDocBindProposal.value ? '已勾选核对；点击确认才会将推荐绑定正式写入目录。' : '已勾选核对；点击确认才会提交整批变更。'
})
const statuses: Record<Proposal['status'], string> = {
  pending: '等待人工确认',
  confirmed: '已审批落库',
  rejected: '已拒绝，未修改数据',
  expired: '已到期，未修改数据',
  conflicted: '版本冲突，整批未修改',
}
const confidenceLabels: Record<'high' | 'medium' | 'low' | 'none', string> = {
  high: '高置信',
  medium: '中置信',
  low: '低置信',
  none: '无匹配',
}
const confidenceTones: Record<'high' | 'medium' | 'low' | 'none', string> = {
  high: 'success',
  medium: 'warning',
  low: 'neutral',
  none: 'neutral',
}
const flowSteps = [
  '指定目标',
  'AI 生成预览，不修改数据',
  '人工核对依据与差异',
  '审批确认并记入审计',
]
let active = true
const clock = window.setInterval(() => { now.value = Date.now() }, 1000)
onBeforeUnmount(() => { active = false; window.clearInterval(clock) })
loadPendingProposal()

function toggleDocSelection(docId: string) {
  if (busy.value || pendingProposal.value) return
  if (selectedDocIds.value.includes(docId)) {
    selectedDocIds.value = selectedDocIds.value.filter(id => id !== docId)
  } else if (selectedDocIds.value.length < 20) {
    selectedDocIds.value = [...selectedDocIds.value, docId]
  } else {
    message.value = '单次最多选择 20 篇文档进行 AI 绑定识别。'
  }
}

function selectAllUnbound() {
  const list = filteredUnboundDocs.value
  selectedDocIds.value = list.slice(0, 20).map(item => item.document_id)
}

function clearDocSelection() {
  selectedDocIds.value = []
}

function failure(error: unknown) {
  if (!active) return
  if (error instanceof PlatformApiError && [401, 403].includes(error.status)) current.value = null
  message.value = error instanceof Error ? error.message : '回执暂不可确认，请取回原请求状态。'
}
async function apply(task: () => Promise<Proposal>) {
  message.value = ''; reviewed.value = false
  try {
    const value = await task()
    if (active) {
      current.value = value
      now.value = Date.now()
      if (value.status === 'confirmed' && value.command_type === 'catalog.document_link.bind') {
        unboundDocs.refresh()
        selectedDocIds.value = []
      }
    }
  } catch (error) { failure(error) }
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
function draftDocumentBinding() {
  if (!selectedDocIds.value.length || selectedDocIds.value.length > 20) {
    message.value = '请至少选择 1 篇（最多 20 篇）已发布文档。'; return
  }
  void apply(() => createDocumentBindingProposal(selectedDocIds.value))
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

    <header class="view-header">
      <div>
        <span class="prop-eyebrow">
          <Icon name="list-checks" :size="13" />
          <span>AI 治理 · 先审后写</span>
        </span>
        <h1>AI 商品提案</h1>
        <p>先整理、再核对；确认前只保存提案，不修改商品。任一目标版本变化，整批不执行。</p>
      </div>
      <button class="prop-btn" type="button" :disabled="busy" @click="access.refresh(); capability.refresh(); current = null">
        {{ access.loading.value || capability.loading.value ? '读取中…' : '刷新权限' }}
      </button>
    </header>

    <section v-if="access.loading.value || capability.loading.value" class="prop-panel state-panel" role="status">
      <h2>正在读取提案权限…</h2>
      <p>正在校验当前身份的 AI 商品提案与确认权限。</p>
    </section>

    <section v-else-if="access.error.value || capability.error.value" class="prop-panel state-panel state-danger" role="alert">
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
          <span class="step-num">
            <Icon v-if="idx < activeStep" name="check" :size="12" />
            <template v-else>{{ idx + 1 }}</template>
          </span>
          <span>{{ stepLabel }}</span>
        </li>
      </ol>

      <p class="muted-small">支持「AI 文档绑定提案（超管审批，30 分钟有效）」与「批量型号标签提案（5 分钟有效）」。确认前只保存提案，任一商品版本或文档修订变化，整批不执行。</p>

      <div v-if="message" class="prop-alert danger" role="alert">
        <span>{{ message }}</span>
        <button type="button" class="alert-close" aria-label="关闭提示" @click="message = ''">
          <Icon name="x" :size="13" />
        </button>
      </div>

      <section v-if="pendingProposal" class="recovery-banner" aria-labelledby="proposal-recovery">
        <h2 id="proposal-recovery">原请求回执待核对</h2>
        <p>请先取回原状态；本页仍保留创建请求时可用原键重试，确认请求刷新后也保留原键恢复。确认请求不明时禁止新建。</p>
        <div class="inline-actions">
          <button type="button" class="prop-btn prop-btn-primary" :disabled="busy" @click="recover">取回原状态</button>
          <button type="button" class="prop-btn" :disabled="busy" @click="apply(retryProposal)">使用原请求重试</button>
          <button v-if="pendingProposal.createKey" type="button" class="prop-btn" :disabled="busy" @click="abandonDraftWait(); reset()">停止等待整理</button>
        </div>
        <p v-if="pendingProposal.createKey" class="muted-small">停止等待只放弃本页追踪；迟到提案不会自动执行，并在到期后自动失效。</p>
      </section>

      <div v-if="!current" class="prop-tabs" role="tablist" aria-label="提案类型">
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'document-bind'"
          :class="['prop-tab', { active: activeTab === 'document-bind' }]"
          @click="activeTab = 'document-bind'"
        >
          <Icon name="book-open" :size="14" />
          <span>AI 文档绑定提案（超管审批）</span>
          <span v-if="unboundDocs.data.value" class="tab-count">{{ unboundDocs.data.value.length }}</span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'label'"
          :class="['prop-tab', { active: activeTab === 'label' }]"
          @click="activeTab = 'label'"
        >
          <Icon name="file-text" :size="14" />
          <span>型号标签提案</span>
        </button>
      </div>

      <section v-if="!current && activeTab === 'document-bind'" class="prop-panel section-card">
        <div class="section-head">
          <div>
            <h2>选择已发布未绑定文档</h2>
            <p class="muted-small">系统先按型号/品牌做确定性初筛，再由大模型结合文档节选推荐适用 SKU 并附原文依据；仅在超级管理员审批确认后写入正式绑定。</p>
          </div>
          <div class="inline-actions">
            <span class="prop-badge info">已选 {{ selectedDocIds.length }} / 20</span>
            <button type="button" class="prop-btn prop-btn-sm" :disabled="busy || unboundDocs.loading.value" @click="unboundDocs.refresh()">
              {{ unboundDocs.loading.value ? '读取中…' : '刷新列表' }}
            </button>
          </div>
        </div>

        <div v-if="!unboundDocs.loading.value && (unboundDocs.data.value?.length ?? 0) > 1" class="doc-filter-row">
          <div class="input-box doc-search-input">
            <Icon name="search" :size="14" class="input-icon" />
            <input v-model="docSearch" type="search" placeholder="按文档标题或编号筛选…" aria-label="按文档标题筛选" />
            <button v-if="docSearch" type="button" class="input-clear" aria-label="清空筛选" @click="docSearch = ''">
              <Icon name="x" :size="12" />
            </button>
          </div>
        </div>

        <div v-if="unboundDocs.loading.value" class="sk-table" role="status" aria-label="正在读取未绑定的已发布知识文档">
          <div v-for="n in 4" :key="n" class="sk-row">
            <span class="sk-line sk-w42"></span>
            <span class="sk-line sk-w18"></span>
            <span class="sk-line sk-w12"></span>
            <span class="sk-line sk-w20"></span>
          </div>
        </div>
        <p v-else-if="unboundDocs.error.value" class="prop-alert danger" role="alert">{{ unboundDocs.error.value.message }}</p>
        <div v-else-if="!(unboundDocs.data.value?.length)" class="empty-bind-box">
          <strong>当前没有待绑定的已发布文档</strong>
          <p class="muted-small">所有已发布知识文档均已有正式商品绑定；您也可以前往知识库上传新文档后再回来发起 AI 绑定提案。</p>
        </div>
        <div v-else-if="!filteredUnboundDocs.length" class="empty-bind-box">
          <strong>没有匹配“{{ docSearch }}”的未绑定文档</strong>
          <button type="button" class="prop-btn prop-btn-sm" @click="docSearch = ''">清空筛选</button>
        </div>
        <div v-else class="diff-table-scroll" tabindex="0" role="region" aria-label="未绑定已发布文档列表">
          <table class="proposal-diff-table">
            <thead>
              <tr>
                <th scope="col" style="width: 48px;">选择</th>
                <th scope="col">知识文档</th>
                <th scope="col">当前发布修订</th>
                <th scope="col">切片数</th>
                <th scope="col">更新时间</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="doc in filteredUnboundDocs"
                :key="doc.document_id"
                :class="['selectable-row', { 'proposal-changed': selectedDocIds.includes(doc.document_id) }]"
                @click="toggleDocSelection(doc.document_id)"
              >
                <td @click.stop>
                  <input
                    type="checkbox"
                    class="row-checkbox"
                    :checked="selectedDocIds.includes(doc.document_id)"
                    :disabled="busy || !!pendingProposal"
                    :aria-label="`选择 ${doc.title}`"
                    @change="toggleDocSelection(doc.document_id)"
                  />
                </td>
                <th scope="row">
                  <div class="sku-title-row">
                    <a
                      class="sku-link"
                      :href="`#/knowledge/documents/${encodeURIComponent(doc.document_id)}`"
                      @click.stop
                    >
                      {{ doc.title }}
                    </a>
                  </div>
                  <small class="sku-sub">{{ doc.document_id.slice(0, 16) }}…</small>
                </th>
                <td class="mono">{{ doc.published_revision_id.slice(0, 12) }}</td>
                <td class="mono">{{ doc.chunk_count }}</td>
                <td class="mono muted-small">{{ new Date(doc.updated_at).toLocaleString('zh-CN', { hour12: false }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="inline-actions">
          <button
            type="button"
            class="prop-btn prop-btn-primary"
            :disabled="busy || !!pendingProposal || !selectedDocIds.length"
            @click="draftDocumentBinding"
          >
            {{ proposalWriting ? '正在初筛并调用大模型识别…' : 'AI 智能识别候选商品' }}
          </button>
          <button type="button" class="prop-btn" :disabled="busy || !filteredUnboundDocs.length" @click="selectAllUnbound">全选前 20 篇</button>
          <button type="button" class="prop-btn" :disabled="busy || !selectedDocIds.length" @click="clearDocSelection">清空已选</button>
        </div>
      </section>

      <form v-else-if="!current && activeTab === 'label'" class="prop-panel section-card" @submit.prevent="draft">
        <fieldset class="draft-fieldset" :disabled="busy || !!pendingProposal">
          <div class="section-head">
            <div>
              <h2>指定商品与目标标签</h2>
              <p class="muted-small">只有标签送入模型整理；目标、当前资料和版本由服务器读取。</p>
            </div>
            <span :class="['prop-badge', parsedSkuCount > 50 ? 'danger' : parsedSkuCount > 0 ? 'info' : 'neutral']">
              已填 {{ parsedSkuCount }} / 50 个 SKU
            </span>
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
          <p class="muted-small">请勿填写邮箱、电话或个人编号；生成预览后可逐条核对前后差异。</p>
          <div class="inline-actions">
            <button class="prop-btn prop-btn-primary" type="submit">{{ proposalWriting ? '正在整理…' : '生成待确认提案' }}</button>
          </div>
        </fieldset>
      </form>

      <section v-else-if="current" class="prop-panel section-card preview-card" aria-labelledby="proposal-preview">
        <div class="section-head">
          <div>
            <h2 id="proposal-preview">{{ isDocBindProposal ? 'AI 文档绑定推荐预览（超管审批）' : '商品标签变更预览' }}</h2>
            <p v-if="isDocBindProposal" class="muted-small">
              共识别 {{ current.target_count }} 项，其中 <strong>{{ changedTargets }}</strong> 项可新增正式绑定，{{ current.target_count - changedTargets }} 项将自动跳过（无匹配或已绑定）。
            </p>
            <p v-else class="muted-small">{{ changedTargets }} 个目标的标签有变化，{{ current.target_count - changedTargets }} 个保持不变。以下为生成提案时的快照，当前版本仍由服务端在确认时核验。</p>
          </div>
          <span :class="['prop-badge', statusBadgeTone]" role="status">
            <span class="badge-dot" aria-hidden="true"></span>
            <span>{{ statuses[current.status] }}<template v-if="current.status === 'pending' && expired"> · 已到期</template></span>
          </span>
        </div>

        <div class="meta-kpi-strip">
          <div class="meta-kpi">
            <span>提案编号</span>
            <strong class="mono">{{ current.id }}</strong>
          </div>
          <div class="meta-kpi">
            <span>有效变更 / 总目标</span>
            <strong class="mono">{{ changedTargets }} / {{ current.target_count }} 项</strong>
          </div>
          <div class="meta-kpi">
            <span>有效期状态</span>
            <strong :class="['mono', current.status === 'pending' ? (expired ? 'is-danger' : remainingMs < 120_000 ? 'is-warn' : 'is-info') : '']">
              {{ remainingLabel }}
            </strong>
            <small class="mono">{{ new Date(current.expires_at).toLocaleString('zh-CN', { hour12: false }) }}</small>
          </div>
        </div>

        <div v-if="current.command_type === 'catalog.document_link.bind'" class="diff-table-scroll" tabindex="0" role="region" aria-label="AI 文档绑定推荐与依据核对，可横向滚动">
          <table class="proposal-diff-table">
            <thead>
              <tr>
                <th scope="col">知识文档与修订</th>
                <th scope="col">AI 推荐商品 (SKU)</th>
                <th scope="col">置信度</th>
                <th scope="col">原文依据与匹配理由</th>
                <th scope="col">预期版本</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(change, idx) in current.changes"
                :key="`${change.document_id}-${change.sku_id ?? 'none'}-${idx}`"
                :class="{ 'proposal-changed': change.sku_id !== null && !change.already_linked }"
              >
                <th scope="row">
                  <div class="sku-title-row">
                    <a class="sku-link" :href="`#/knowledge/documents/${encodeURIComponent(change.document_id)}`">{{ change.document_title }}</a>
                  </div>
                  <small class="sku-sub">修订 {{ change.revision_id.slice(0, 12) }}</small>
                </th>
                <td>
                  <template v-if="change.sku_id">
                    <div class="sku-title-row">
                      <a class="sku-link" :href="`#/catalog/sku/${encodeURIComponent(change.sku_id)}`">{{ change.brand }} {{ change.model_code }}</a>
                      <span v-if="change.already_linked" class="prop-badge neutral">已绑定</span>
                    </div>
                    <small class="sku-sub">{{ change.product_name }} · {{ change.sku_id }}</small>
                  </template>
                  <span v-else class="muted-small">未找到可靠型号（跳过）</span>
                </td>
                <td>
                  <span :class="['prop-badge', confidenceTones[change.confidence]]">{{ confidenceLabels[change.confidence] }}</span>
                </td>
                <td>
                  <blockquote class="evidence-quote">{{ change.evidence_excerpt }}</blockquote>
                  <p class="muted-small">{{ change.reason }}</p>
                </td>
                <td class="mono">{{ change.expected_version !== null ? `v${change.expected_version}` : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else class="diff-table-scroll" tabindex="0" role="region" aria-label="商品标签变更前后对比，可横向滚动">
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

        <p class="muted-small">任一目标商品版本或文档发布修订发生变化，整批不执行。服务端回执到达前不会显示成功。</p>

        <div v-if="current.status === 'pending'" :class="['review-check-box', { 'is-checked': reviewed }]">
          <label class="checkbox-label">
            <input v-model="reviewed" type="checkbox" :disabled="busy || expired || !!pendingProposal || !canConfirmCurrent" />
            <span>{{ isDocBindProposal ? '我已逐条核对文档原文摘录与推荐型号对应关系，确认写入正式绑定' : '我已核对全部目标与前后差异' }}</span>
          </label>
          <p class="muted-small" role="status">{{ confirmationHint }}</p>
        </div>

        <div v-if="current.status === 'confirmed'" class="confirmed-receipt">
          <Icon name="check" :size="15" />
          <strong v-if="isDocBindProposal">
            已完成审批落库：新增正式资料绑定 {{ current.result?.bound_count ?? 0 }} 条，跳过 {{ current.result?.skipped_count ?? 0 }} 条；涉及 {{ current.result?.changed.length ?? 0 }} 个商品并已自动刷新目录与知识缓存。
          </strong>
          <strong v-else>已变更 {{ current.result?.changed.length ?? 0 }} 个型号；商品事实已提交，无向量或搜索投影更新。</strong>
        </div>

        <div class="inline-actions">
          <button
            v-if="current.status === 'pending'"
            type="button"
            class="prop-btn prop-btn-primary"
            :disabled="!reviewed || busy || expired || !!pendingProposal || !canConfirmCurrent"
            @click="settle('confirm')"
          >
            {{ isDocBindProposal ? '确认整批绑定（超管审批）' : '确认整批修改' }}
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
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}

.prop-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  color: var(--color-text, #0f172a);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.prop-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle, #f1f5f9);
  border-color: #94a3b8;
}
.prop-btn-primary {
  background: var(--color-primary, #2563eb);
  border-color: var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  font-weight: 600;
}
.prop-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-hover, #1d4ed8);
}
.prop-btn-danger {
  background: var(--color-danger-bg, #fef2f2);
  border-color: var(--color-danger-border, #fecaca);
  color: var(--color-danger, #b91c1c);
  font-weight: 600;
}
.prop-btn-danger:hover:not(:disabled) {
  background: #fee2e2;
}
.prop-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.prop-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
}

.prop-tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px;
  background: var(--color-surface-subtle, #f1f5f9);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  border-radius: 10px;
  width: fit-content;
  flex-wrap: wrap;
}
.prop-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary, #475569);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  padding: 6px 14px;
  border-radius: 7px;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.prop-tab:hover:not(.active) {
  color: var(--color-text, #0f172a);
}
.prop-tab.active {
  background: var(--color-surface, #ffffff);
  color: var(--color-primary, #2563eb);
  border-color: var(--color-border, rgba(15, 23, 42, 0.08));
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}
.tab-count {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
}

.prop-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: var(--radius-pill, 999px);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.prop-badge.info { background: var(--color-info-bg, #eff6ff); color: var(--color-primary, #2563eb); border-color: var(--color-info-border, #bfdbfe); }
.prop-badge.success { background: var(--color-success-bg, #ecfdf5); color: var(--color-success, #047857); border-color: var(--color-success-border, #a7f3d0); }
.prop-badge.warning { background: var(--color-warning-bg, #fffbeb); color: var(--color-warning, #92400e); border-color: var(--color-warning-border, #fde68a); }
.prop-badge.danger { background: var(--color-danger-bg, #fef2f2); color: var(--color-danger, #b91c1c); border-color: var(--color-danger-border, #fecaca); }
.prop-badge.neutral { background: var(--color-surface-subtle, #f1f5f9); color: var(--color-secondary, #475569); border-color: var(--color-border, rgba(15, 23, 42, 0.09)); }

.view-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.prop-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary, #2563eb);
}
.view-header h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text, #0f172a);
}
.view-header p {
  margin: 0;
  font-size: 13px;
  color: var(--color-muted, #64748b);
}

/* 4 步流程条 */
.proposal-flow {
  list-style: none;
  margin: 0;
  padding: 13px 16px;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}
.flow-step {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13px;
  color: var(--color-muted, #64748b);
  padding: 7px 10px;
  border-radius: 8px;
}
.flow-step.active {
  background: var(--color-selected, #eff6ff);
  color: var(--color-info, #1d4ed8);
  font-weight: 600;
}
.flow-step.done {
  color: var(--color-success, #047857);
  font-weight: 500;
}
.step-num {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-size: 11.5px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.flow-step.active .step-num {
  background: var(--color-primary, #2563eb);
  border-color: var(--color-primary, #2563eb);
  color: #ffffff;
}
.flow-step.done .step-num {
  background: var(--color-success-bg, #ecfdf5);
  border-color: var(--color-success-border, #a7f3d0);
  color: var(--color-success, #047857);
}

.prop-alert.danger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0;
  padding: 12px 14px;
  border-radius: 9px;
  background: var(--color-danger-bg, #fef2f2);
  border: 1px solid var(--color-danger-border, #fecaca);
  border-left: 4px solid #dc2626;
  color: var(--color-danger, #b91c1c);
  font-size: 13px;
}
.alert-close {
  border: 0;
  background: transparent;
  color: currentColor;
  cursor: pointer;
  display: grid;
  place-items: center;
}

.recovery-banner {
  padding: 15px 18px;
  border-radius: 12px;
  background: var(--color-warning-bg, #fffbeb);
  border: 1px solid var(--color-warning-border, #fde68a);
  border-left: 4px solid #d97706;
  display: grid;
  gap: 8px;
}
.recovery-banner h2 {
  margin: 0;
  font-size: 14.5px;
  color: var(--color-warning, #92400e);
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
.preview-card {
  border-top: 3px solid var(--color-primary, #2563eb);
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
  margin: 0 0 3px;
  font-size: 16px;
  font-weight: 700;
  color: var(--color-text, #0f172a);
}

/* 搜索与输入 */
.doc-filter-row {
  display: flex;
  align-items: center;
}
.doc-search-input {
  width: min(100%, 340px);
}
.field {
  display: grid;
  gap: 6px;
}
.field label {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-secondary, #475569);
}
.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-control, 8px);
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: var(--color-primary, #2563eb);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-icon {
  color: #94a3b8;
  flex-shrink: 0;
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
  color: var(--color-text, #0f172a);
  padding: 8px 0;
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
  font-family: var(--font-mono);
  font-size: 13px;
  resize: vertical;
  line-height: 1.55;
}
.input-clear {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-muted, #64748b);
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
}

/* 骨架态 */
.sk-table {
  display: grid;
  gap: 12px;
  padding: 8px 0;
}
.sk-row {
  display: flex;
  gap: 14px;
}
.sk-line {
  height: 14px;
  border-radius: 6px;
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 200% 100%;
  animation: prop-shimmer 1.4s infinite;
}
.sk-w12 { width: 12%; }
.sk-w18 { width: 18%; }
.sk-w20 { width: 20%; }
.sk-w42 { width: 42%; }
@keyframes prop-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.empty-bind-box {
  padding: 28px 16px;
  border: 1px dashed var(--color-border-strong, #cbd5e1);
  border-radius: 10px;
  background: var(--color-canvas, #f8fafc);
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 8px;
}

/* 预览 KPI 条 */
.meta-kpi-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.meta-kpi {
  padding: 11px 14px;
  border-radius: 9px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  display: grid;
  gap: 3px;
}
.meta-kpi span {
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
}
.meta-kpi strong {
  font-size: 14px;
  color: var(--color-text, #0f172a);
  word-break: break-all;
}
.meta-kpi strong.is-info { color: var(--color-primary, #2563eb); }
.meta-kpi strong.is-warn { color: var(--color-warning, #92400e); }
.meta-kpi strong.is-danger { color: var(--color-danger, #b91c1c); }
.meta-kpi small {
  font-size: 11px;
  color: #94a3b8;
}

/* 对比表 */
.diff-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: 9px;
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
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.proposal-diff-table tbody th,
.proposal-diff-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  text-align: left;
  vertical-align: middle;
  color: var(--color-text, #0f172a);
}
.proposal-diff-table tbody tr:last-child th,
.proposal-diff-table tbody tr:last-child td {
  border-bottom: 0;
}
.selectable-row {
  cursor: pointer;
}
.selectable-row:hover th,
.selectable-row:hover td {
  background: #fafcff;
}
.row-checkbox {
  accent-color: var(--color-primary, #2563eb);
  width: 15px;
  height: 15px;
  cursor: pointer;
}
.proposal-diff-table tr.proposal-changed th:first-child,
.proposal-diff-table tr.proposal-changed td:first-child {
  box-shadow: inset 3px 0 0 var(--color-primary, #2563eb);
}
.proposal-diff-table tr.proposal-changed td.after-cell {
  background: var(--color-selected, #eff6ff);
  border-left: 2px solid var(--color-primary, #2563eb);
  color: var(--color-info, #1d4ed8);
  font-weight: 600;
}
.sku-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.sku-link {
  color: var(--color-text, #0f172a);
  font-weight: 600;
  text-decoration: none;
}
.sku-link:hover {
  color: var(--color-primary, #2563eb);
  text-decoration: underline;
}
.sku-sub {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  font-family: var(--font-mono);
  color: var(--color-muted, #64748b);
  font-weight: 400;
}
.evidence-quote {
  margin: 0 0 6px;
  padding: 7px 10px;
  background: var(--color-canvas, #f8fafc);
  border-left: 3px solid var(--color-primary, #2563eb);
  border-radius: 0 6px 6px 0;
  font-size: 12px;
  color: #334155;
  line-height: 1.5;
}

/* 人工核对勾选框 */
.review-check-box {
  padding: 14px 16px;
  border-radius: 10px;
  background: #fffdf7;
  border: 1px solid var(--color-warning-border, #fde68a);
  display: grid;
  gap: 6px;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.review-check-box.is-checked {
  background: var(--color-success-bg, #f0fdf4);
  border-color: var(--color-success-border, #bbf7d0);
}
.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
  cursor: pointer;
}
.checkbox-label input {
  accent-color: var(--color-primary, #2563eb);
  width: 16px;
  height: 16px;
}

.confirmed-receipt {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 13px 15px;
  border-radius: 10px;
  background: var(--color-success-bg, #ecfdf5);
  border: 1px solid var(--color-success-border, #a7f3d0);
  color: var(--color-success, #047857);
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
  color: var(--color-text, #0f172a);
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: var(--color-secondary, #475569);
}
.state-danger {
  border-color: var(--color-danger-border, #fecaca);
  background: var(--color-danger-bg, #fef2f2);
}
.state-danger h2,
.state-danger p {
  color: var(--color-danger, #b91c1c);
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 12px;
  color: var(--color-muted, #64748b);
  margin: 0;
}
.mono {
  font-family: var(--font-mono);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 900px) {
  .proposal-flow {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .meta-kpi-strip {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 720px) {
  .proposal-flow {
    grid-template-columns: 1fr;
  }
}
</style>
