<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readAdminAudit, readServiceReadiness, permissionLabels, roleLabels } from '../services/admin'
import { readCatalogAccess } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'

const access = useCatalogRead(readAdminAccess, () => 'admin-overview-access')
const readiness = useCatalogRead(readServiceReadiness, () => access.data.value?.permissions.includes('audit.read') ? 'admin-service-readiness' : null)
const catalog = useCatalogRead(readCatalogAccess, () => access.data.value?.permissions.includes('catalog.manage') ? 'admin-overview-catalog' : null)
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const audit = useCatalogRead(signal => readAdminAudit(cursor.value, signal), () => access.data.value?.permissions.includes('audit.read') ? cursor.value ?? 'latest' : null)
const actions: Record<string, string> = { 'admin.role.set': '维护管理角色', 'catalog.create': '创建商品', 'catalog.update': '更新商品资料', 'catalog.spec.review': '确认商品规格', 'catalog.document.review': '确认适用资料', 'catalog.image.upload': '上传商品图片', 'catalog.gallery.update': '调整商品图库', 'catalog.image.delete': '删除商品图片', 'knowledge.upload.accept': '受理知识资料', 'knowledge.relation.revoke': '撤销补充关系', 'admin.ai.confirmed': '确认商品标签提案', 'admin.ai.rejected': '拒绝商品标签提案', 'admin.ai.conflicted': '商品提案版本冲突' }
const roleNames = computed(() => access.data.value?.roles.map(role => roleLabels[role]).join('、'))
const dataCards = computed(() => {
  const data = readiness.data.value?.data
  if (!data) return []
  return [
    { label: '商品型号', value: data.skus, note: '当前目录登记数量' },
    { label: '已核实规格', value: `${data.known_specifications} / ${data.applicable_specifications}`, note: '分母含未登记项，不含不适用项' },
    { label: '待核对手册关联', value: data.without_current_manual, note: '缺少当前版本已确认手册关联的型号' },
    { label: '缺少默认图', value: data.without_image, note: '不代表没有品类示意或其他图片' },
    { label: '已发布文档', value: data.published_documents, note: '发布状态不代表逐份人工核验' },
    { label: '失败处理版本', value: data.failed_revisions, note: '包含历史失败，不等于当前不可用文档数' },
  ]
})
function nextPage() { if (audit.data.value?.next_cursor) { trail.value.push(cursor.value); cursor.value = audit.data.value.next_cursor } }
function previousPage() { if (trail.value.length) cursor.value = trail.value.pop() ?? null }
function refreshAccess() { cursor.value = null; trail.value = []; void access.refresh() }
</script>

<template>
  <div class="view-header"><div><h1>管理权限与审计</h1><p class="view-subtitle">基于当前身份读取权限，管理变更仅在事务提交后记入审计。</p></div><button type="button" class="button secondary" :disabled="access.loading.value" @click="refreshAccess">刷新权限</button></div>
  <section v-if="access.loading.value" class="catalog-read-state" role="status">正在读取管理权限…</section>
  <section v-else-if="access.error.value" class="catalog-read-state" role="alert"><h2>管理权限暂不可读</h2><p>{{ access.error.value.message }}</p><button type="button" class="button secondary" @click="refreshAccess">重新读取</button></section>
  <section v-else-if="!access.data.value?.enabled" class="catalog-read-state"><h2>管理后台尚未开放</h2><p>需要维护者准备权限表并显式授予角色后启用。</p><a href="#/catalog">返回商品货架</a></section>
  <section v-else-if="!access.data.value.can_access_admin" class="catalog-read-state"><h2>当前身份没有管理权限</h2><p>登录成功不会自动获得管理角色。</p><a href="#/catalog">返回商品货架</a></section>
  <template v-else>
    <AdminModuleNavigation :permissions="access.data.value.permissions" current="/admin" />
    <section v-if="access.data.value.permissions.includes('audit.read')" class="catalog-management-form" aria-labelledby="service-readiness-heading">
      <h2 id="service-readiness-heading">服务能力与资料待办</h2>
      <p class="catalog-reading-note">按当前关系库统计，不代表向量检索、模型或后台进程已在线。完整索引对账由维护者显式执行。</p>
      <p v-if="readiness.loading.value" role="status">正在读取当前统计…</p>
      <p v-else-if="readiness.error.value" role="alert">{{ readiness.error.value.message }}</p>
      <template v-else-if="readiness.data.value">
        <p>统计时间：{{ new Date(readiness.data.value.observed_at).toLocaleString('zh-CN') }}</p>
        <dl class="readiness-cards"><div v-for="card in dataCards" :key="card.label"><dt>{{ card.label }}</dt><dd>{{ card.value }}</dd><small>{{ card.note }}</small></div></dl>
        <details class="readiness-details"><summary>处理待办与当前执行策略</summary>
        <ul>
          <li>最新处理版本未发布 {{ readiness.data.value.data.unpublished_latest_revisions }} 个；处理中租约缺失或过期 {{ readiness.data.value.data.expired_processing_leases }} 个。请先检查来源与失败原因，再决定是否恢复处理。</li>
          <li>任务并发配置 {{ readiness.data.value.policy.worker_concurrency }}；模型调用上限 {{ readiness.data.value.policy.maximum_model_calls || '未限定' }} 次，Token 上限 {{ readiness.data.value.policy.maximum_total_tokens || '未限定' }}。</li>
          <li>任务总截止：{{ readiness.data.value.policy.run_timeout_seconds ? readiness.data.value.policy.run_timeout_seconds + ' 秒' : '未配置总截止' }}。首段等待：{{ readiness.data.value.policy.first_text_timeout_seconds ? readiness.data.value.policy.first_text_timeout_seconds + ' 秒' : '未配置截止' }}；有证据原文摘录兜底{{ readiness.data.value.policy.extractive_fallback ? '已开启' : '未开启' }}。</li>
          <li>正文流式交付{{ readiness.data.value.policy.token_delivery ? '已开启' : '未开启' }}；独立业务块提前交付{{ readiness.data.value.policy.progressive_delivery ? '已开启' : '未开启' }}；问数快路径{{ readiness.data.value.policy.analytics_fast_path ? '已开启' : '未开启' }}。</li>
        </ul>
        </details>
        <p class="catalog-reading-note">不明确的问题先澄清；查询只限本人授权订单；取消后不再交付新正文；缺少适用资料时说明证据不足。摘录不表示故障已解决，不会自动提交售后。</p>
        <p class="catalog-reading-note">耗时观测目前分布在单次任务摘要与结构化日志，尚未形成可比较的聚合样本；不据单次请求自动调整模型路由或缓存。</p>
        <a v-if="access.data.value.permissions.includes('catalog.manage')" class="button secondary" href="#/catalog/manage">查看商品资料待办</a>
      </template>
      <button type="button" class="button secondary" :disabled="readiness.loading.value" @click="readiness.refresh">刷新能力与统计</button>
    </section>
    <section class="catalog-management-form" aria-labelledby="admin-role-heading"><h2 id="admin-role-heading">当前角色与能力</h2><p><strong>{{ roleNames }}</strong></p><div class="admin-perm-pills"><span v-for="permission in access.data.value.permissions" :key="permission" class="badge info">{{ permissionLabels[permission] }}</span></div><p class="catalog-reading-note">角色权限与功能开关共同生效。台账按独立读取权限开放；AI 商品标签提案有独立开关，订单、客户和物流写入尚未开放。</p><a v-if="catalog.data.value?.can_manage" class="button secondary" href="#/catalog/manage">进入商品管理</a><p v-else-if="access.data.value.permissions.includes('catalog.manage')" class="catalog-reading-note">{{ catalog.error.value ? '商品管理状态暂不可读，请在商品管理入口重新核对。' : '商品管理未开放或正在读取。' }}</p><p v-if="access.data.value.permissions.includes('knowledge.manage')" class="catalog-reading-note"><a href="#/knowledge">进入知识库</a>，上传能力仍受独立开关控制。</p></section>
    <section v-if="access.data.value.permissions.includes('audit.read')" class="catalog-management-form" aria-labelledby="admin-audit-heading">
      <h2 id="admin-audit-heading">管理变更审计</h2><p class="catalog-reading-note">只展示纳入审计后的成功变更，不代表全部访问日志；时间按本机时区显示。</p>
      <p v-if="audit.loading.value" role="status">正在读取审计记录…</p>
      <div v-else-if="audit.error.value" role="alert"><p>{{ audit.error.value.message }}</p><button class="button secondary" type="button" @click="audit.refresh">重新读取本页</button></div>
      <template v-else-if="audit.data.value"><div v-if="audit.data.value.items.length" class="table-scroll" tabindex="0" role="region" aria-label="管理变更审计，可横向滚动"><table><thead><tr><th scope="col">时间</th><th scope="col">操作</th><th scope="col">执行人</th><th scope="col">目标引用</th></tr></thead><tbody><tr v-for="item in audit.data.value.items" :key="item.id"><td>{{ new Date(item.created_at).toLocaleString('zh-CN') }}</td><td><span class="badge">{{ actions[item.action] ?? '管理变更（待识别）' }}</span></td><td>{{ item.actor_label }}</td><td class="mono-text">{{ item.target_type === 'admin_role_binding' ? '管理角色' : item.target_id }}</td></tr></tbody></table></div><p v-else>当前分页没有审计记录。</p></template>
      <div class="gallery-controls"><button type="button" :disabled="!trail.length || audit.loading.value" @click="previousPage">上一页</button><button type="button" :disabled="!audit.data.value?.next_cursor || audit.loading.value" @click="nextPage">下一页</button><button type="button" :disabled="audit.loading.value" @click="cursor = null; trail = []; audit.refresh()">返回最新记录</button></div>
    </section>
  </template>
</template>

<style scoped>
.readiness-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); gap: 12px; margin-block: 14px; }
.readiness-cards > div { min-width: 0; padding: 14px 16px; background: #ffffff; border: 1px solid rgba(15, 23, 42, 0.09); border-radius: 8px; overflow-wrap: anywhere; }
.readiness-cards dt, .readiness-cards small { color: #64748b; font-size: 12px; }
.readiness-cards dd { margin: 6px 0; color: #0f172a; font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
.readiness-details { margin-block: 14px; }
.readiness-details summary { cursor: pointer; color: #0f172a; font-weight: 600; font-size: 13px; }
.admin-perm-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-block: 10px; }
</style>
