<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readAdminAudit, readServiceReadiness, permissionLabels, roleLabels } from '../services/admin'
import { readCatalogAccess, readCatalogEvidenceAudit } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'
import CountUpNumber from '../components/ui/CountUpNumber.vue'
import Icon from '../components/Icon.vue'

const access = useCatalogRead(readAdminAccess, () => 'admin-overview-access', { cache: 'no-store' })
const readiness = useCatalogRead(readServiceReadiness, () => access.data.value?.permissions.includes('audit.read') ? 'admin-service-readiness' : null, { cache: 'no-store' })
const catalog = useCatalogRead(readCatalogAccess, () => access.data.value?.permissions.includes('catalog.manage') ? 'admin-overview-catalog' : null, { cache: 'no-store' })
const evidenceAudit = useCatalogRead(readCatalogEvidenceAudit, () => access.data.value?.permissions.includes('catalog.manage') ? 'admin-evidence-audit' : null, { cache: 'no-store' })
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const audit = useCatalogRead(signal => readAdminAudit(cursor.value, signal), () => access.data.value?.permissions.includes('audit.read') ? cursor.value ?? 'latest' : null, { cache: 'no-store' })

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

function meterTier(rate: number): 'low' | 'mid' | 'high' {
  return rate < 0.4 ? 'low' : rate < 0.8 ? 'mid' : 'high'
}

const evidenceCards = computed(() => {
  const ev = evidenceAudit.data.value
  if (!ev) return []
  const specPct = Math.round(ev.spec_coverage_rate * 1000) / 10
  const tagPct = Math.round(ev.semantic_tag_coverage_rate * 1000) / 10
  const coveredSkus = ev.total_skus - ev.zero_spec_skus
  return [
    {
      label: '全库规格覆盖率',
      numValue: specPct,
      decimals: 1,
      suffix: '%',
      sub: `${coveredSkus} / ${ev.total_skus} SKU · 0 规格 ${ev.zero_spec_skus} 款 · 已核实 ${ev.specifications.known_rows.toLocaleString()} 条`,
      pct: Math.min(100, Math.max(0, specPct)),
      tone: meterTier(ev.spec_coverage_rate),
    },
    {
      label: '受控语义标签覆盖',
      numValue: tagPct,
      decimals: 1,
      suffix: '%',
      sub: `${ev.semantic_tags.skus_with_tags} / ${ev.total_skus} SKU · 共 ${ev.semantic_tags.total_tag_links.toLocaleString()} 条标签关联`,
      pct: Math.min(100, Math.max(0, tagPct)),
      tone: meterTier(ev.semantic_tag_coverage_rate),
    },
    {
      label: 'PDF BBox 高亮锚点',
      numValue: ev.evidence_anchors.bbox_anchors,
      decimals: 0,
      suffix: '',
      sub: `覆盖 ${ev.evidence_anchors.skus_with_anchors} 款 SKU · 模式 A 原件坐标框选就绪`,
      pct: ev.evidence_anchors.bbox_anchors > 0 ? 100 : 0,
      tone: ev.evidence_anchors.bbox_anchors > 0 ? 'info' : 'warn',
    },
    {
      label: '已确认活跃图示',
      numValue: ev.matched_media_figures.matched_active_figures,
      decimals: 0,
      suffix: '',
      sub: `覆盖 ${ev.matched_media_figures.skus_with_figures} 款 SKU · 含结构图 / 规格表 / 曲线图`,
      pct: ev.matched_media_figures.matched_active_figures > 0 ? 100 : 0,
      tone: ev.matched_media_figures.matched_active_figures > 0 ? 'info' : 'warn',
    },
  ]
})

const dataCards = computed(() => {
  const data = readiness.data.value?.data
  if (!data) return []
  return [
    { label: '商品型号', numValue: data.skus, denom: null as number | null, note: '当前目录登记数量', warn: false, tone: 'info' },
    { label: '已核实规格', numValue: data.known_specifications, denom: data.applicable_specifications, note: '分母含未登记项，不含不适用项', warn: false, tone: 'success' },
    { label: '待核对手册关联', numValue: data.without_current_manual, denom: null as number | null, note: '缺少当前版本已确认手册关联的型号', warn: data.without_current_manual > 0, tone: 'warn' },
    { label: '缺少默认图', numValue: data.without_image, denom: null as number | null, note: '不代表没有品类示意或其他图片', warn: data.without_image > 0, tone: 'warn' },
    { label: '已发布文档', numValue: data.published_documents, denom: null as number | null, note: '发布状态不代表逐份人工核验', warn: false, tone: 'success' },
    { label: '失败处理版本', numValue: data.failed_revisions, denom: null as number | null, note: '包含历史失败，不等于当前不可用文档数', warn: data.failed_revisions > 0, tone: 'warn' },
  ]
})

const policySwitches = computed(() => {
  const policy = readiness.data.value?.policy
  if (!policy) return []
  return [
    { label: '原文摘录兜底', on: Boolean(policy.extractive_fallback) },
    { label: '正文流式交付', on: Boolean(policy.token_delivery) },
    { label: '业务块提前交付', on: Boolean(policy.progressive_delivery) },
    { label: '问数快路径', on: Boolean(policy.analytics_fast_path) },
  ]
})

function nextPage() { if (audit.data.value?.next_cursor) { trail.value.push(cursor.value); cursor.value = audit.data.value.next_cursor } }
function previousPage() { if (trail.value.length) cursor.value = trail.value.pop() ?? null }
function refreshAccess() { cursor.value = null; trail.value = []; void access.refresh() }
</script>

<template>
  <div class="admin-page">
    <header class="page-heading">
      <div>
        <h1>管理权限与审计</h1>
        <p>基于当前身份读取权限，管理变更仅在事务提交后记入审计。</p>
      </div>
      <div class="inline-actions">
        <span v-if="roleNames" class="adm-badge info">{{ roleNames }}</span>
        <button type="button" class="adm-btn" :disabled="access.loading.value" @click="refreshAccess">
          {{ access.loading.value ? '读取中…' : '刷新权限' }}
        </button>
      </div>
    </header>

    <section v-if="access.loading.value" class="adm-panel state-panel" role="status">
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前登录身份的管理角色与开放能力。</p>
    </section>

    <section v-else-if="access.error.value" class="adm-panel state-panel state-danger" role="alert">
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
      <AdminModuleNavigation :permissions="access.data.value.permissions" :can-manage-catalog="catalog.data.value?.can_manage" current="/admin" />

      <section class="adm-panel section-card" aria-labelledby="admin-role-heading">
        <div class="section-head">
          <div>
            <h2 id="admin-role-heading">
              <Icon name="check" :size="15" class="sec-icon" />
              <span>当前角色与能力</span>
            </h2>
            <p class="section-sub">角色权限与功能开关共同生效。业务台账只读，沙箱履约和提案审批分别核权。</p>
          </div>
          <div class="inline-actions">
            <a v-if="catalog.data.value?.can_manage" class="adm-btn adm-btn-sm" href="#/catalog/manage">
              <span>进入商品管理</span>
              <Icon name="chevron-right" :size="13" />
            </a>
            <a v-if="access.data.value.permissions.includes('knowledge.manage')" class="adm-btn adm-btn-sm" href="#/admin/knowledge">
              <Icon name="book-open" :size="13" />
              <span>管理已发布资料</span>
            </a>
          </div>
        </div>

        <div class="role-summary-row">
          <div class="role-identity">
            <span class="role-caption">当前角色</span>
            <strong>{{ roleNames || '未分配' }}</strong>
          </div>
          <div class="admin-perm-pills">
            <span v-for="permission in access.data.value.permissions" :key="permission" class="adm-badge info">
              <Icon name="check" :size="11" />
              <span>{{ permissionLabels[permission] ?? permission }}</span>
            </span>
          </div>
        </div>

        <p v-if="!catalog.data.value?.can_manage && access.data.value.permissions.includes('catalog.manage')" class="muted-small" role="status">
          {{ catalog.error.value ? '商品管理状态暂不可读，请在商品管理入口重新核对。' : catalog.loading.value ? '正在读取商品管理权限…' : '当前未开放商品管理。' }}
        </p>
      </section>


      <section v-if="access.data.value.permissions.includes('catalog.manage')" class="adm-panel section-card" aria-labelledby="evidence-health-heading">
        <div class="section-head">
          <div>
            <h2 id="evidence-health-heading">
              <Icon name="check" :size="15" class="sec-icon" />
              <span>证据健康度总览</span>
            </h2>
            <p class="section-sub">实时聚合商品目录规格、受控语义标签、PDF BBox 归一化坐标锚点与已确认知识库图示资产。</p>
          </div>
          <div class="inline-actions">
            <a class="adm-btn adm-btn-sm" href="#/catalog/manage">进入目录维护</a>
            <button type="button" class="adm-btn adm-btn-sm" :disabled="evidenceAudit.loading.value" @click="evidenceAudit.refresh">
              {{ evidenceAudit.loading.value ? '审计中…' : '刷新证据审计' }}
            </button>
          </div>
        </div>

        <div v-if="evidenceAudit.loading.value" class="ev-health-grid" role="status" aria-label="正在读取证据健康度">
          <div v-for="n in 4" :key="n" class="sk-card">
            <div class="sk-line sk-w40"></div>
            <div class="sk-line sk-w56 sk-lg"></div>
            <div class="sk-line sk-w80"></div>
          </div>
        </div>
        <p v-else-if="evidenceAudit.error.value" class="adm-error" role="alert">{{ evidenceAudit.error.value.message }}</p>
        <template v-else-if="evidenceAudit.data.value">
          <div class="ev-health-grid">
            <article v-for="card in evidenceCards" :key="card.label" :class="['ev-health-card', 'atelier-card', `tone-${card.tone}`]">
              <div class="ev-card-top">
                <span class="ev-card-label">{{ card.label }}</span>
                <strong class="ev-card-val tabular">
                  <CountUpNumber :value="card.numValue" :decimals="card.decimals" :suffix="card.suffix" />
                </strong>
              </div>
              <div class="ev-bar-track" aria-hidden="true">
                <div class="ev-bar-fill" :style="{ transform: `scaleX(${card.pct / 100})` }"></div>
              </div>
              <p class="ev-card-sub">{{ card.sub }}</p>
            </article>
          </div>
          <div class="ev-meta-strip">
            <span>规格总行 <strong>{{ evidenceAudit.data.value.specifications.total_spec_rows.toLocaleString() }}</strong></span>
            <span>绑定文档 SHA-256 <strong>{{ evidenceAudit.data.value.specifications.with_document_sha256.toLocaleString() }}</strong></span>
            <span>带页码定位 <strong>{{ evidenceAudit.data.value.specifications.with_page_number.toLocaleString() }}</strong></span>
            <span>语义归并抽取 <strong>{{ evidenceAudit.data.value.specifications.semantic_extracted_rows.toLocaleString() }}</strong></span>
            <span>未知项保护 <strong>{{ evidenceAudit.data.value.specifications.unknown_rows.toLocaleString() }}</strong></span>
          </div>
        </template>
      </section>

      <section v-if="access.data.value.permissions.includes('audit.read')" class="adm-panel section-card" aria-labelledby="service-readiness-heading">
        <div class="section-head">
          <div>
            <h2 id="service-readiness-heading">
              <Icon name="chart-column" :size="15" class="sec-icon" />
              <span>服务能力与资料待办</span>
            </h2>
            <p class="section-sub">按当前关系库统计，不代表向量检索、模型或后台进程已在线。完整索引对账由维护者显式执行。</p>
          </div>
          <div class="inline-actions">
            <span v-if="readiness.data.value" class="time-pill mono">
              统计：{{ new Date(readiness.data.value.observed_at).toLocaleString('zh-CN', { hour12: false }) }}
            </span>
            <a v-if="access.data.value.permissions.includes('catalog.manage')" class="adm-btn adm-btn-sm" href="#/catalog/manage">查看商品资料待办</a>
            <button type="button" class="adm-btn adm-btn-sm" :disabled="readiness.loading.value" @click="readiness.refresh">
              {{ readiness.loading.value ? '读取中…' : '刷新能力与统计' }}
            </button>
          </div>
        </div>

        <div v-if="readiness.loading.value" class="sk-grid" role="status" aria-label="正在读取当前统计">
          <div v-for="n in 6" :key="n" class="sk-card">
            <div class="sk-line sk-w40"></div>
            <div class="sk-line sk-w56 sk-lg"></div>
            <div class="sk-line sk-w80"></div>
          </div>
        </div>
        <p v-else-if="readiness.error.value" class="adm-error" role="alert">{{ readiness.error.value.message }}</p>
        <template v-else-if="readiness.data.value">
          <dl class="readiness-cards">
            <div
              v-for="card in dataCards"
              :key="card.label"
              :class="['readiness-item', 'atelier-card', card.warn ? 'is-warn' : `tone-${card.tone}`]"
            >
              <dt>{{ card.label }}</dt>
              <dd :class="['tabular', { warn: card.warn }]">
                <CountUpNumber :value="card.numValue" /><template v-if="card.denom !== null"> / {{ card.denom }}</template>
              </dd>
              <small>{{ card.note }}</small>
            </div>
          </dl>

          <details class="readiness-details">
            <summary>处理待办与当前执行策略</summary>
            <div class="policy-switch-row">
              <span
                v-for="item in policySwitches"
                :key="item.label"
                :class="['policy-pill', item.on ? 'is-on' : 'is-off']"
              >
                <Icon v-if="item.on" name="check" :size="11" />
                <span>{{ item.label }}：{{ item.on ? '已开启' : '未开启' }}</span>
              </span>
            </div>
            <ul>
              <li>最新处理版本未发布 {{ readiness.data.value.data.unpublished_latest_revisions }} 个；处理中租约缺失或过期 {{ readiness.data.value.data.expired_processing_leases }} 个。请先检查来源与失败原因，再决定是否恢复处理。</li>
              <li>任务并发配置 {{ readiness.data.value.policy.worker_concurrency }}；模型调用上限 {{ readiness.data.value.policy.maximum_model_calls || '未限定' }} 次，Token 上限 {{ readiness.data.value.policy.maximum_total_tokens || '未限定' }}。</li>
              <li>任务总截止：{{ readiness.data.value.policy.run_timeout_seconds ? readiness.data.value.policy.run_timeout_seconds + ' 秒' : '未配置总截止' }}。首段等待：{{ readiness.data.value.policy.first_text_timeout_seconds ? readiness.data.value.policy.first_text_timeout_seconds + ' 秒' : '未配置截止' }}；有证据原文摘录兜底{{ readiness.data.value.policy.extractive_fallback ? '已开启' : '未开启' }}。</li>
              <li>正文流式交付{{ readiness.data.value.policy.token_delivery ? '已开启' : '未开启' }}；独立业务块提前交付{{ readiness.data.value.policy.progressive_delivery ? '已开启' : '未开启' }}；问数快路径{{ readiness.data.value.policy.analytics_fast_path ? '已开启' : '未开启' }}。</li>
            </ul>
          </details>

          <div class="foot-notes">
            <p class="muted-small">不明确的问题先澄清；查询只限本人授权订单；取消后不再交付新正文；缺少适用资料时说明证据不足。摘录不表示故障已解决，不会自动提交售后。</p>
            <p class="muted-small">耗时观测目前分布在单次任务摘要与结构化日志，尚未形成可比较的聚合样本；不据单次请求自动调整模型路由或缓存。</p>
          </div>
        </template>
      </section>

      <section v-if="access.data.value.permissions.includes('audit.read')" class="adm-panel section-card" aria-labelledby="admin-audit-heading">
        <div class="section-head">
          <div>
            <h2 id="admin-audit-heading">
              <Icon name="list-checks" :size="15" class="sec-icon" />
              <span>管理变更审计</span>
            </h2>
            <p class="section-sub">只展示纳入审计后的成功变更，不代表全部访问日志；时间按本机时区显示。</p>
          </div>
          <span class="page-pill mono">第 {{ trail.length + 1 }} 页</span>
        </div>

        <div v-if="audit.loading.value" class="sk-table" role="status" aria-label="正在读取审计记录">
          <div v-for="n in 4" :key="n" class="sk-row">
            <span class="sk-line sk-w24"></span>
            <span class="sk-line sk-w20"></span>
            <span class="sk-line sk-w20"></span>
            <span class="sk-line sk-w30"></span>
          </div>
        </div>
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
                  <td data-label="时间" class="mono muted-cell">{{ new Date(item.created_at).toLocaleString('zh-CN', { hour12: false }) }}</td>
                  <td data-label="操作"><span :class="['adm-badge', actionBadgeTone(item.action)]">{{ actions[item.action] ?? '管理变更（待识别）' }}</span></td>
                  <td data-label="执行人" class="actor-cell">{{ item.actor_label }}</td>
                  <td data-label="目标引用">
                    <span class="target-chip mono">{{ item.target_type === 'admin_role_binding' ? '管理角色' : item.target_id }}</span>
                  </td>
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
  container: overview / inline-size;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  padding: 16px 20px 32px;
  max-width: 1240px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 20px;
}
.admin-body {
  grid-template-columns: minmax(0, 1fr);
  display: grid;
  gap: 20px;
}

.adm-panel {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  box-shadow: var(--shadow-card);
}

.adm-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.adm-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
}
.adm-btn-sm {
  height: 30px;
  padding: 0 11px;
  font-size: 13px;
}
.adm-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.adm-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: var(--radius-pill, 999px);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.adm-badge.info {
  background: var(--color-info-bg);
  color: var(--color-primary);
  border-color: var(--color-info-border);
}
.adm-badge.success {
  background: var(--color-success-bg);
  color: var(--color-success);
  border-color: var(--color-success-border);
}
.adm-badge.warning {
  background: var(--color-warning-bg);
  color: var(--color-warning);
  border-color: var(--color-warning-border);
}
.adm-badge.neutral {
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border-color: var(--color-border);
}

.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.adm-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-primary);
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.32;
  color: var(--color-text);
}
.page-heading p {
  margin: 0;
  font-size: 13px;
  color: var(--color-muted);
}

.section-card {
  grid-template-columns: minmax(0, 1fr);
  padding: 20px 22px;
  display: grid;
  gap: 15px;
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
  font-weight: 700;
  color: var(--color-text);
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.sec-icon {
  color: var(--color-primary);
}
.section-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--color-muted);
}
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.time-pill,
.page-pill {
  font-size: 13px;
  color: var(--color-muted);
  background: var(--color-surface-subtle);
  padding: 3px 9px;
  border-radius: var(--radius-pill, 999px);
}

/* 骨架态 */
.sk-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.sk-card {
  padding: 15px 16px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  display: grid;
  gap: 8px;
}
.sk-table {
  display: grid;
  gap: 10px;
  padding: 8px 0;
}
.sk-row {
  display: flex;
  gap: 14px;
}
.sk-line {
  height: 12px;
  border-radius: 6px;
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}
.sk-lg { height: 22px; }
.sk-w20 { width: 20%; }
.sk-w24 { width: 24%; }
.sk-w30 { width: 30%; }
.sk-w40 { width: 40%; }
.sk-w56 { width: 56%; }
.sk-w80 { width: 80%; }

/* 统计卡片 */
.readiness-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}
.readiness-item {
  padding: 15px 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-primary);
  border-radius: var(--radius-panel);
  display: grid;
  gap: 4px;
  box-shadow: var(--shadow-card);
  transition: border-color 150ms var(--ease-micro), transform 150ms var(--ease-micro), box-shadow 150ms var(--ease-micro);
}
.readiness-item:hover {
  border-color: var(--color-border-strong);
  transform: translateY(-1px);
  box-shadow: var(--shadow-card-hover);
}
.readiness-item.tone-success {
  border-left-color: var(--color-success);
}
.readiness-item.is-warn {
  border-left-color: var(--color-warning);
  background: var(--color-warning-bg);
  border-color: var(--color-warning-border);
  border-left-width: 3px;
}
.readiness-item dt {
  font-size: 13px;
  color: var(--color-muted);
  font-weight: 500;
}
.readiness-item dd {
  margin: 2px 0;
  font-size: 26px;
  font-weight: 700;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  line-height: 1.2;
}
.readiness-item dd.warn {
  color: var(--color-warning);
}
.readiness-item small {
  font-size: 13px;
  color: var(--color-muted);
  line-height: 1.45;
}

/* 证据健康度总览卡片 */
.ev-health-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.ev-health-card {
  padding: 15px 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-top: 3px solid var(--color-primary);
  border-radius: var(--radius-panel);
  display: grid;
  gap: 8px;
}
.ev-health-card.tone-success {
  border-top-color: var(--color-success);
}
.ev-health-card.tone-high {
  border-top-color: var(--meter-high);
}
.ev-health-card.tone-mid,
.ev-health-card.tone-warn {
  border-top-color: var(--meter-mid);
}
.ev-health-card.tone-low {
  border-top-color: var(--meter-low);
}
.ev-card-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.ev-card-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--color-muted);
}
.ev-card-val {
  font-size: 24px;
  font-weight: 700;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}
.ev-bar-track {
  height: 6px;
  border-radius: 999px;
  background: var(--meter-track);
  overflow: hidden;
}
.ev-bar-fill {
  width: 100%;
  height: 100%;
  border-radius: 999px;
  background: var(--color-primary);
  transform-origin: left center;
  transition: transform var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile);
}
.ev-health-card.tone-success .ev-bar-fill,
.ev-health-card.tone-high .ev-bar-fill {
  background: var(--meter-high);
}
.ev-health-card.tone-mid .ev-bar-fill,
.ev-health-card.tone-warn .ev-bar-fill {
  background: var(--meter-mid);
}
.ev-health-card.tone-low .ev-bar-fill {
  background: var(--meter-low);
}
@media (prefers-reduced-motion: reduce) {
  .ev-bar-fill {
    transition: none;
  }
}
.ev-card-sub {
  margin: 0;
  font-size: 13px;
  color: var(--color-muted);
  line-height: 1.45;
}
.ev-meta-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  padding: 10px 14px;
  border-radius: 9px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  font-size: 13px;
  color: var(--color-muted);
}
.ev-meta-strip strong {
  margin-left: 4px;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
@container overview (max-width: 1080px) {
  .ev-health-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container overview (max-width: 600px) {
  .ev-health-grid {
    grid-template-columns: 1fr;
  }
}

/* 策略详情折叠 */
.readiness-details {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-canvas);
  padding: 12px 15px;
}
.readiness-details summary {
  cursor: pointer;
  font-weight: 600;
  font-size: 13px;
  color: var(--color-text);
}
.policy-switch-row {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 10px;
}
.policy-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: var(--radius-pill, 999px);
  font-size: 13px;
  font-weight: 600;
}
.policy-pill.is-on {
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  color: var(--color-success);
}
.policy-pill.is-off {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  color: var(--color-muted);
}
.readiness-details ul {
  margin: 10px 0 0;
  padding-left: 18px;
  display: grid;
  gap: 6px;
  font-size: 13px;
  color: var(--color-secondary);
  line-height: 1.55;
}
.foot-notes {
  display: grid;
  gap: 4px;
}

/* 角色与权限 */
.role-summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 13px 15px;
  border-radius: 10px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
}
.role-identity {
  display: grid;
  gap: 2px;
}
.role-caption {
  font-size: 13px;
  color: var(--color-muted);
}
.role-identity strong {
  font-size: 14px;
  color: var(--color-text);
}
.admin-perm-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

/* 审计表格 */
.audit-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: 9px;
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
  background: var(--color-canvas);
  color: var(--color-secondary);
  font-weight: 600;
  font-size: 13px;
  border-bottom: 1px solid var(--color-border);
}
.audit-table tbody td {
  padding: 11px 14px;
  border-bottom: 1px solid var(--color-border);
  vertical-align: middle;
  color: var(--color-text);
}
.audit-table tbody tr:last-child td {
  border-bottom: 0;
}
.audit-table tbody tr:hover td {
  background: var(--color-surface-subtle);
}
.actor-cell {
  font-weight: 500;
}
.target-chip {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 5px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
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
  color: var(--color-text);
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: var(--color-secondary);
}
.state-danger {
  border-color: var(--color-danger-border);
  background: var(--color-danger-bg);
}
.state-danger h2,
.state-danger p {
  color: var(--color-danger);
}

.adm-error,
.adm-error-box {
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  border-left: 4px solid var(--color-danger);
  color: var(--color-danger);
  font-size: 13px;
}
.adm-error { margin: 0; }
.adm-error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.adm-error-box p { margin: 0; }

.mono {
  font-family: var(--font-mono);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.muted-cell {
  color: var(--color-muted);
  white-space: nowrap;
}
.muted-small {
  font-size: 13px;
  color: var(--color-muted);
  margin: 0;
}

@container overview (max-width: 960px) {
  .readiness-cards,
  .sk-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container overview (max-width: 720px) {
  .readiness-cards,
  .sk-grid {
    grid-template-columns: 1fr;
  }
}
@container overview (max-width: 640px) {
  .section-card { padding: 14px; }
  .adm-btn, .adm-badge, .target-chip { height: auto; white-space: normal; }
  .adm-btn { min-height: 44px; }
  .audit-table { min-width: 0; display: block; }
  .audit-table thead { display: none; }
  .audit-table tbody, .audit-table tr { display: grid; grid-template-columns: minmax(0, 1fr); }
  .audit-table tr + tr { border-top: 1px solid var(--color-border); }
  .audit-table tbody td { display: block; padding: 6px 12px; border: 0; }
  .audit-table td::before { content: attr(data-label); color: var(--color-text-muted); margin-right: 8px; font: 13px/20px var(--font-sans); }
}
</style>
