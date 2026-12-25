<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { resolveBaseUrl } from '../services/analytics'
import { readAdminAccess, readAdminAudit, readServiceReadiness, permissionLabels, roleLabels } from '../services/admin'
import { readCatalogAccess } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'

interface ObservabilitySummary {
  days: number
  generated_at: string
  catalog: { total_skus: number; known_specs: number; zero_spec_skus: number; described_skus: number }
  knowledge: { total_documents: number; published_documents: number }
  mcp: { total_keys: number; active_keys: number }
  workspace: { runs_count: number; feedback_total: number; feedback_down_count: number; feedback_down_rate: number; proposals_total: number; proposals_applied: number }
}

async function readObservability(signal?: AbortSignal): Promise<ObservabilitySummary> {
  const resp = await fetch(`${resolveBaseUrl()}/api/v1/admin/observability/summary?days=7`, { credentials: 'include', signal })
  if (!resp.ok) throw new Error('可观测性统计暂不可读')
  return await resp.json() as ObservabilitySummary
}

const access = useCatalogRead(readAdminAccess, () => 'admin-overview-access')
const readiness = useCatalogRead(readServiceReadiness, () => access.data.value?.permissions.includes('audit.read') ? 'admin-service-readiness' : null)
const observability = useCatalogRead(readObservability, () => access.data.value?.permissions.includes('audit.read') ? 'admin-observability-7d' : null)
const catalog = useCatalogRead(readCatalogAccess, () => access.data.value?.permissions.includes('catalog.manage') ? 'admin-overview-catalog' : null)
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const audit = useCatalogRead(signal => readAdminAudit(cursor.value, signal), () => access.data.value?.permissions.includes('audit.read') ? cursor.value ?? 'latest' : null)

const actions: Record<string, string> = {
  'admin.role.set': '维护管理角色',
  'catalog.create': '创建商品',
  'catalog.update': '更新商品资料',
  'catalog.spec.review': '确认商品规格',
  'catalog.document.review': '确认适用资料',
  'catalog.image.upload': '上传商品图片',
  'catalog.gallery.update': '调整商品图库',
  'catalog.image.delete': '删除商品图片',
  'knowledge.upload.accept': '受理知识资料',
  'knowledge.relation.revoke': '撤销补充关系',
  'admin.ai.confirmed': '确认商品标签提案',
  'admin.ai.rejected': '拒绝商品标签提案',
  'admin.ai.conflicted': '商品提案版本冲突',
}

function actionBadgeTone(action: string): string {
  if (action === 'admin.ai.confirmed') return 'success'
  if (action === 'admin.role.set' || action === 'admin.ai.conflicted') return 'warning'
  if (action === 'admin.ai.rejected' || action === 'catalog.image.delete' || action === 'knowledge.relation.revoke') return 'neutral'
  return 'info'
}

const roleNames = computed(() => access.data.value?.roles.map(role => roleLabels[role]).join('、'))

const dataCards = computed(() => {
  const data = readiness.data.value?.data
  if (!data) return []
  return [
    { label: '商品型号', value: data.skus, note: '当前目录登记数量', warn: false },
    { label: '已核实规格', value: `${data.known_specifications} / ${data.applicable_specifications}`, note: '分母含未登记项，不含不适用项', warn: false },
    { label: '待核对手册关联', value: data.without_current_manual, note: '缺少当前版本已确认手册关联的型号', warn: data.without_current_manual > 0 },
    { label: '缺少默认图', value: data.without_image, note: '不代表没有品类示意或其他图片', warn: data.without_image > 0 },
    { label: '已发布文档', value: data.published_documents, note: '发布状态不代表逐份人工核验', warn: false },
    { label: '失败处理版本', value: data.failed_revisions, note: '包含历史失败，不等于当前不可用文档数', warn: data.failed_revisions > 0 },
  ]
})

function nextPage() { if (audit.data.value?.next_cursor) { trail.value.push(cursor.value); cursor.value = audit.data.value.next_cursor } }
function previousPage() { if (trail.value.length) cursor.value = trail.value.pop() ?? null }
function refreshAccess() { cursor.value = null; trail.value = []; void access.refresh() }
</script>

<template>
  <div class="admin-page">
    <div class="page-heading">
      <div>
        <span class="adm-eyebrow">ADMIN CONSOLE</span>
        <h1>管理权限与审计</h1>
        <p>基于当前身份读取权限，管理变更仅在事务提交后记入审计。</p>
      </div>
      <button type="button" class="adm-btn" :disabled="access.loading.value" @click="refreshAccess">刷新权限</button>
    </div>

    <section v-if="access.loading.value" class="adm-panel state-panel" role="status">
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前登录身份的管理角色与开放能力。</p>
    </section>

    <section v-else-if="access.error.value" class="adm-panel state-panel" role="alert">
      <h2>管理权限暂不可读</h2>
      <p>{{ access.error.value.message }}</p>
      <button type="button" class="adm-btn" @click="refreshAccess">重新读取</button>
    </section>

    <section v-else-if="!access.data.value?.enabled" class="adm-panel state-panel">
      <h2>管理后台尚未开放</h2>
      <p>需要维护者准备权限表并显式授予角色后启用。</p>
      <a class="adm-btn" href="#/catalog">返回商品货架</a>
    </section>

    <section v-else-if="!access.data.value.can_access_admin" class="adm-panel state-panel">
      <h2>当前身份没有管理权限</h2>
      <p>登录成功不会自动获得管理角色。</p>
      <a class="adm-btn" href="#/catalog">返回商品货架</a>
    </section>

    <div v-else class="admin-body">
      <AdminModuleNavigation :permissions="access.data.value.permissions" current="/admin" />

      <section v-if="access.data.value.permissions.includes('audit.read') && observability.data.value" class="adm-panel section-card" aria-labelledby="obs-heading">
        <div class="section-head">
          <div>
            <h2 id="obs-heading">可信运行与可观测性（近 {{ observability.data.value.days }} 天）</h2>
            <p class="section-sub">聚合商品目录覆盖、知识发布、MCP 凭据与工作台反馈/提案闭环指标。</p>
          </div>
          <button type="button" class="adm-btn adm-btn-sm" :disabled="observability.loading.value" @click="observability.refresh">刷新看板</button>
        </div>
        <dl class="readiness-cards">
          <div class="readiness-item">
            <dt>商品简介与规格覆盖</dt>
            <dd>{{ observability.data.value.catalog.described_skus }} / {{ observability.data.value.catalog.total_skus }}</dd>
            <small>有效规格 {{ observability.data.value.catalog.known_specs }} 条 · 零规格 {{ observability.data.value.catalog.zero_spec_skus }} 个</small>
          </div>
          <div class="readiness-item">
            <dt>知识库已发布文档</dt>
            <dd>{{ observability.data.value.knowledge.published_documents }} / {{ observability.data.value.knowledge.total_documents }}</dd>
            <small>可用于 RAG 原文页码溯源</small>
          </div>
          <div class="readiness-item">
            <dt>MCP 活跃凭据</dt>
            <dd>{{ observability.data.value.mcp.active_keys }} / {{ observability.data.value.mcp.total_keys }}</dd>
            <small>最小权限只读接入</small>
          </div>
          <div class="readiness-item">
            <dt>工作台运行与反馈</dt>
            <dd>{{ observability.data.value.workspace.runs_count }} 次</dd>
            <small>负向率 {{ (observability.data.value.workspace.feedback_down_rate * 100).toFixed(1) }}% · 提案通过 {{ observability.data.value.workspace.proposals_applied }}/{{ observability.data.value.workspace.proposals_total }}</small>
          </div>
        </dl>
      </section>

      <section v-if="access.data.value.permissions.includes('audit.read')" class="adm-panel section-card" aria-labelledby="service-readiness-heading">
        <div class="section-head">
          <div>
            <h2 id="service-readiness-heading">服务能力与资料待办</h2>
            <p class="section-sub">按当前关系库统计，不代表向量检索、模型或后台进程已在线。完整索引对账由维护者显式执行。</p>
          </div>
          <div class="inline-actions">
            <span v-if="readiness.data.value" class="muted-small mono">
              统计时间：{{ new Date(readiness.data.value.observed_at).toLocaleString('zh-CN', { hour12: false }) }}
            </span>
            <a v-if="access.data.value.permissions.includes('catalog.manage')" class="adm-btn adm-btn-sm" href="#/catalog/manage">查看商品资料待办</a>
            <button type="button" class="adm-btn adm-btn-sm" :disabled="readiness.loading.value" @click="readiness.refresh">刷新能力与统计</button>
          </div>
        </div>

        <p v-if="readiness.loading.value" class="muted-small" role="status">正在读取当前统计…</p>
        <p v-else-if="readiness.error.value" class="adm-error" role="alert">{{ readiness.error.value.message }}</p>
        <template v-else-if="readiness.data.value">
          <dl class="readiness-cards">
            <div v-for="card in dataCards" :key="card.label" class="readiness-item">
              <dt>{{ card.label }}</dt>
              <dd :class="{ warn: card.warn }">{{ card.value }}</dd>
              <small>{{ card.note }}</small>
            </div>
          </dl>

          <details class="readiness-details">
            <summary>处理待办与当前执行策略</summary>
            <ul>
              <li>最新处理版本未发布 {{ readiness.data.value.data.unpublished_latest_revisions }} 个；处理中租约缺失或过期 {{ readiness.data.value.data.expired_processing_leases }} 个。请先检查来源与失败原因，再决定是否恢复处理。</li>
              <li>任务并发配置 {{ readiness.data.value.policy.worker_concurrency }}；模型调用上限 {{ readiness.data.value.policy.maximum_model_calls || '未限定' }} 次，Token 上限 {{ readiness.data.value.policy.maximum_total_tokens || '未限定' }}。</li>
              <li>任务总截止：{{ readiness.data.value.policy.run_timeout_seconds ? readiness.data.value.policy.run_timeout_seconds + ' 秒' : '未配置总截止' }}。首段等待：{{ readiness.data.value.policy.first_text_timeout_seconds ? readiness.data.value.policy.first_text_timeout_seconds + ' 秒' : '未配置截止' }}；有证据原文摘录兜底{{ readiness.data.value.policy.extractive_fallback ? '已开启' : '未开启' }}。</li>
              <li>正文流式交付{{ readiness.data.value.policy.token_delivery ? '已开启' : '未开启' }}；独立业务块提前交付{{ readiness.data.value.policy.progressive_delivery ? '已开启' : '未开启' }}；问数快路径{{ readiness.data.value.policy.analytics_fast_path ? '已开启' : '未开启' }}。</li>
            </ul>
          </details>

          <p class="muted-small">不明确的问题先澄清；查询只限本人授权订单；取消后不再交付新正文；缺少适用资料时说明证据不足。摘录不表示故障已解决，不会自动提交售后。</p>
          <p class="muted-small">耗时观测目前分布在单次任务摘要与结构化日志，尚未形成可比较的聚合样本；不据单次请求自动调整模型路由或缓存。</p>
        </template>
      </section>

      <section class="adm-panel section-card" aria-labelledby="admin-role-heading">
        <div class="section-head">
          <div>
            <h2 id="admin-role-heading">当前角色与能力</h2>
            <p class="section-sub">角色权限与功能开关共同生效。台账按独立读取权限开放；AI 商品标签提案有独立开关，订单、客户和物流写入尚未开放。</p>
          </div>
          <div class="inline-actions">
            <a v-if="catalog.data.value?.can_manage" class="adm-btn adm-btn-sm" href="#/catalog/manage">进入商品管理</a>
            <a v-if="access.data.value.permissions.includes('knowledge.manage')" class="adm-btn adm-btn-sm" href="#/knowledge">进入知识库</a>
          </div>
        </div>

        <div class="role-summary-row">
          <strong>当前角色：{{ roleNames || '未分配' }}</strong>
          <div class="admin-perm-pills">
            <span v-for="permission in access.data.value.permissions" :key="permission" class="adm-badge info">
              {{ permissionLabels[permission] ?? permission }}
            </span>
          </div>
        </div>

        <p v-if="!catalog.data.value?.can_manage && access.data.value.permissions.includes('catalog.manage')" class="muted-small">
          {{ catalog.error.value ? '商品管理状态暂不可读，请在商品管理入口重新核对。' : '商品管理未开放或正在读取。' }}
        </p>
      </section>

      <section v-if="access.data.value.permissions.includes('audit.read')" class="adm-panel section-card" aria-labelledby="admin-audit-heading">
        <div class="section-head">
          <div>
            <h2 id="admin-audit-heading">管理变更审计</h2>
            <p class="section-sub">只展示纳入审计后的成功变更，不代表全部访问日志；时间按本机时区显示。</p>
          </div>
          <span class="muted-small mono">第 {{ trail.length + 1 }} 页</span>
        </div>

        <p v-if="audit.loading.value" class="muted-small" role="status">正在读取审计记录…</p>
        <div v-else-if="audit.error.value" class="adm-error-box" role="alert">
          <p>{{ audit.error.value.message }}</p>
          <button class="adm-btn adm-btn-sm" type="button" @click="audit.refresh">重新读取本页</button>
        </div>
        <template v-else-if="audit.data.value">
          <div v-if="audit.data.value.items.length" class="audit-table-scroll" tabindex="0" role="region" aria-label="管理变更审计，可横向滚动">
            <table class="audit-table">
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">操作</th>
                  <th scope="col">执行人</th>
                  <th scope="col">目标引用</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in audit.data.value.items" :key="item.id">
                  <td class="mono muted-cell">{{ new Date(item.created_at).toLocaleString('zh-CN', { hour12: false }) }}</td>
                  <td><span :class="['adm-badge', actionBadgeTone(item.action)]">{{ actions[item.action] ?? '管理变更（待识别）' }}</span></td>
                  <td>{{ item.actor_label }}</td>
                  <td class="mono">{{ item.target_type === 'admin_role_binding' ? '管理角色' : item.target_id }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="muted-small">当前分页没有审计记录。</p>
        </template>

        <div class="pagination-bar">
          <div class="inline-actions">
            <button type="button" class="adm-btn adm-btn-sm" :disabled="!trail.length || audit.loading.value" @click="previousPage">上一页</button>
            <button type="button" class="adm-btn adm-btn-sm" :disabled="!audit.data.value?.next_cursor || audit.loading.value" @click="nextPage">下一页</button>
          </div>
          <button type="button" class="adm-btn adm-btn-sm" :disabled="audit.loading.value" @click="cursor = null; trail = []; audit.refresh()">返回最新记录</button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.admin-page {
  max-width: 1240px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}
.admin-body {
  display: grid;
  gap: 16px;
}

.adm-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.adm-btn {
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
.adm-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.adm-btn-sm {
  height: 30px;
  padding: 0 11px;
  font-size: 12.5px;
}
.adm-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.adm-badge {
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
.adm-badge.info { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.adm-badge.success { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.adm-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.adm-badge.neutral { background: #f1f5f9; color: #475569; border-color: rgba(15, 23, 42, 0.09); }

.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.adm-eyebrow {
  display: inline-block;
  font-size: 11.5px;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: 0.04em;
}
.page-heading h1 {
  margin: 3px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.section-card {
  padding: 20px 22px;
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
  font-size: 15.5px;
  font-weight: 600;
  color: #0f172a;
}
.section-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: #475569;
}
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.readiness-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}
.readiness-item {
  padding: 15px 16px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  display: grid;
  gap: 4px;
}
.readiness-item dt {
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}
.readiness-item dd {
  margin: 2px 0;
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.readiness-item dd.warn {
  color: #92400e;
}
.readiness-item small {
  font-size: 12px;
  color: #64748b;
  line-height: 1.45;
}

.readiness-details {
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  padding: 12px 15px;
}
.readiness-details summary {
  cursor: pointer;
  font-weight: 600;
  font-size: 13px;
  color: #0f172a;
}
.readiness-details ul {
  margin: 10px 0 0;
  padding-left: 18px;
  display: grid;
  gap: 6px;
  font-size: 12.5px;
  color: #475569;
}

.role-summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
}
.role-summary-row strong {
  font-size: 13.5px;
  color: #0f172a;
}
.admin-perm-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.audit-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.audit-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 640px;
  font-size: 13px;
}
.audit-table thead th {
  text-align: left;
  padding: 10px 14px;
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.audit-table tbody td {
  padding: 11px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  vertical-align: middle;
  color: #0f172a;
}
.audit-table tbody tr:last-child td {
  border-bottom: 0;
}
.audit-table tbody tr:hover td {
  background: #f8fafc;
}

.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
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
  font-weight: 600;
  color: #0f172a;
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: #475569;
}

.adm-error,
.adm-error-box {
  padding: 12px 14px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-left: 4px solid #dc2626;
  color: #b91c1c;
  font-size: 13px;
}
.adm-error { margin: 0; }
.adm-error-box { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.adm-error-box p { margin: 0; }

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.muted-cell {
  color: #64748b;
  white-space: nowrap;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}

@media (max-width: 960px) {
  .readiness-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .readiness-cards {
    grid-template-columns: 1fr;
  }
}
</style>
