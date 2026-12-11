<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readAdminAudit, permissionLabels, roleLabels } from '../services/admin'
import { readCatalogAccess } from '../services/catalog-management'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'

const access = useCatalogRead(readAdminAccess, () => 'admin-overview-access')
const catalog = useCatalogRead(readCatalogAccess, () => access.data.value?.permissions.includes('catalog.manage') ? 'admin-overview-catalog' : null)
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const audit = useCatalogRead(signal => readAdminAudit(cursor.value, signal), () => access.data.value?.permissions.includes('audit.read') ? cursor.value ?? 'latest' : null)
const actions: Record<string, string> = { 'admin.role.set': '维护管理角色', 'catalog.create': '创建商品', 'catalog.update': '更新商品资料', 'catalog.spec.review': '确认商品规格', 'catalog.document.review': '确认适用资料', 'catalog.image.upload': '上传商品图片', 'catalog.gallery.update': '调整商品图库', 'catalog.image.delete': '删除商品图片', 'knowledge.upload.accept': '受理知识资料', 'knowledge.relation.revoke': '撤销补充关系', 'admin.ai.confirmed': '确认商品标签提案', 'admin.ai.rejected': '拒绝商品标签提案', 'admin.ai.conflicted': '商品提案版本冲突' }
const roleNames = computed(() => access.data.value?.roles.map(role => roleLabels[role]).join('、'))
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
    <section class="catalog-management-form" aria-labelledby="admin-role-heading"><h2 id="admin-role-heading">当前角色与能力</h2><p>{{ roleNames }}</p><ul><li v-for="permission in access.data.value.permissions" :key="permission">{{ permissionLabels[permission] }}</li></ul><p class="catalog-reading-note">角色权限与功能开关共同生效。台账按独立读取权限开放；AI 商品标签提案有独立开关，订单、客户和物流写入尚未开放。</p><a v-if="catalog.data.value?.can_manage" class="button secondary" href="#/catalog/manage">进入商品管理</a><p v-else-if="access.data.value.permissions.includes('catalog.manage')" class="catalog-reading-note">{{ catalog.error.value ? '商品管理状态暂不可读，请在商品管理入口重新核对。' : '商品管理未开放或正在读取。' }}</p><p v-if="access.data.value.permissions.includes('knowledge.manage')" class="catalog-reading-note"><a href="#/knowledge">进入知识库</a>，上传能力仍受独立开关控制。</p></section>
    <section v-if="access.data.value.permissions.includes('audit.read')" class="catalog-management-form" aria-labelledby="admin-audit-heading">
      <h2 id="admin-audit-heading">管理变更审计</h2><p class="catalog-reading-note">只展示纳入审计后的成功变更，不代表全部访问日志；时间按本机时区显示。</p>
      <p v-if="audit.loading.value" role="status">正在读取审计记录…</p>
      <div v-else-if="audit.error.value" role="alert"><p>{{ audit.error.value.message }}</p><button class="button secondary" type="button" @click="audit.refresh">重新读取本页</button></div>
      <template v-else-if="audit.data.value"><div v-if="audit.data.value.items.length" class="admin-audit-scroll" tabindex="0" role="region" aria-label="管理变更审计，可横向滚动"><table class="admin-audit-table"><thead><tr><th scope="col">时间</th><th scope="col">操作</th><th scope="col">执行人</th><th scope="col">目标引用</th></tr></thead><tbody><tr v-for="item in audit.data.value.items" :key="item.id"><td>{{ new Date(item.created_at).toLocaleString('zh-CN') }}</td><td>{{ actions[item.action] ?? '管理变更（待识别）' }}</td><td>{{ item.actor_label }}</td><td>{{ item.target_type === 'admin_role_binding' ? '管理角色' : item.target_id }}</td></tr></tbody></table></div><p v-else>当前分页没有审计记录。</p></template>
      <div class="gallery-controls"><button type="button" :disabled="!trail.length || audit.loading.value" @click="previousPage">上一页</button><button type="button" :disabled="!audit.data.value?.next_cursor || audit.loading.value" @click="nextPage">下一页</button><button type="button" :disabled="audit.loading.value" @click="cursor = null; trail = []; audit.refresh()">返回最新记录</button></div>
    </section>
  </template>
</template>
