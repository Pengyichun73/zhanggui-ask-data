<script setup lang="ts">
import { computed, ref } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readAdminAccess, readWorkbenchPage, type ReadKind } from '../services/admin'
import AdminModuleNavigation from '../components/workspace/AdminModuleNavigation.vue'

const props = defineProps<{ kind: ReadKind; orderId?: string }>()
const admin = computed(() => !['orders', 'logistics'].includes(props.kind))
const permission = computed(() => ({ express: 'express.read', users: 'customers.read', products: 'catalog.read', orders: '', logistics: '' })[props.kind])
const access = useCatalogRead(readAdminAccess, () => admin.value ? 'records-access' : null)
const allowed = computed(() => !admin.value || !!access.data.value?.permissions.includes(permission.value))
const draft = ref('')
const exact = ref(props.orderId ?? '')
const cursor = ref<string | null>(null)
const trail = ref<(string | null)[]>([])
const notice = ref('')
const page = useCatalogRead(signal => readWorkbenchPage(props.kind, cursor.value, exact.value, signal), () => allowed.value ? JSON.stringify([props.kind, exact.value, cursor.value]) : null)
const title = computed(() => ({ express: '快递关联台账', users: '业务客户', products: '商品主数据', orders: '本人订单与物流', logistics: '本人订单关联物流' })[props.kind])
const columns = computed(() => ({ express: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'], users: ['脱敏客户引用', '资料范围'], products: ['商品编号', '商品名称', '品牌', '型号', '目录版本'], orders: ['订单编号', '订单行编号', '商品名称', '数量', '订单状态', '创建时间（源库）', '订单物流汇总'], logistics: ['订单编号', '物流编号', '创建时间（源库）', '签收时间（源库）', '物流类别'] })[props.kind])
function filter() {
  const input = draft.value.trim()
  if (input && !/^[A-Za-z0-9_-]{1,64}$/.test(input)) { notice.value = '请输入最多64位的完整编号，仅包含字母、数字、下划线或短横线。'; return }
  notice.value = ''; cursor.value = null; trail.value = []
  if (exact.value === input) void page.refresh()
  else exact.value = input
}
function next() { if (page.data.value?.next_cursor) { trail.value.push(cursor.value); cursor.value = page.data.value.next_cursor } }
function previous() { if (trail.value.length) cursor.value = trail.value.pop() ?? null }
function restart() { cursor.value = null; trail.value = []; void page.refresh() }
</script>

<template>
  <div class="view-header"><div><h1>{{ title }}</h1><p class="view-subtitle">只读记录 · 按稳定编号顺序分页 · 翻页期间记录可能变化</p></div><a class="button secondary" :href="admin ? '#/admin' : '#/catalog'">{{ admin ? '返回管理后台' : '返回货架' }}</a></div>
  <p v-if="admin && access.loading.value" class="catalog-read-state" role="status">正在读取管理权限…</p>
  <section v-else-if="admin && access.error.value" class="catalog-read-state" role="alert"><p>{{ access.error.value.message }}</p><button class="button secondary" type="button" @click="access.refresh">重新读取权限</button></section>
  <section v-else-if="!allowed" class="catalog-read-state"><h2>{{ access.data.value?.enabled ? '当前身份没有此读取权限' : '管理后台尚未开放' }}</h2><p>登录身份不会自动获得管理权限，刷新权限前不会保留上一批记录。</p><button class="button secondary" type="button" @click="access.refresh">重新读取权限</button></section>
  <template v-else>
    <AdminModuleNavigation v-if="admin && access.data.value" :permissions="access.data.value.permissions" :current="`/admin/${kind}`" />
    <p v-if="kind === 'users'" class="catalog-reading-note">这里是交易库业务客户，不是网站登录账号。现有源表仅登记客户编号；不提供姓名、电话、地址或冻结状态。</p>
    <p v-else-if="kind === 'express' || kind === 'logistics' || kind === 'orders'" class="catalog-reading-note">物流属于订单关联，不能证明某件商品被分配到特定包裹；类别为空不代表运输异常。未登记实时快递轨迹。时间保留源库含义，不推断时区。</p>
    <form v-if="kind !== 'logistics'" class="workbench-record-filter" @submit.prevent="filter"><label>完整{{ kind === 'users' ? '客户' : kind === 'products' ? '商品' : '订单' }}编号<input v-model="draft" maxlength="64" autocomplete="off" placeholder="留空读取全部授权范围" /></label><button class="button secondary" type="submit">查询</button></form>
    <p v-if="notice" role="alert">{{ notice }}</p>
    <a v-if="kind === 'logistics'" href="#/orders">返回本人订单列表</a>
    <section v-if="page.loading.value" class="catalog-read-state" role="status">正在读取记录…</section>
    <section v-else-if="page.error.value" class="catalog-read-state" role="alert"><h2>记录暂不可读</h2><p>{{ page.error.value.message }}</p><button class="button secondary" type="button" @click="page.refresh">重读本页</button><button class="button secondary" type="button" @click="restart">返回第一页</button></section>
    <template v-else-if="page.data.value">
      <div v-if="page.data.value.items.length" class="admin-audit-scroll" tabindex="0" role="region" :aria-label="`${title}，可横向滚动`"><table class="admin-audit-table"><thead><tr><th v-for="column in columns" :key="column" scope="col">{{ column }}</th><th v-if="kind === 'orders' || kind === 'products'" scope="col">详情</th></tr></thead><tbody><tr v-for="item in page.data.value.items" :key="item.reference"><td v-for="(cell, index) in item.values" :key="index">{{ cell ?? '未登记' }}</td><td v-if="kind === 'orders'"><a :href="`#/orders?order=${encodeURIComponent(item.values[0]!)}`">查看订单物流</a></td><td v-else-if="kind === 'products'"><a :href="`#/catalog/sku/${encodeURIComponent(item.reference)}`">查看商品资料</a></td></tr></tbody></table></div>
      <section v-else class="catalog-read-state"><h2>当前范围暂无记录</h2><p>{{ kind === 'orders' ? '可能尚未授权业务客户或没有匹配订单；不会自动读取默认演示客户。' : '可以调整完整编号条件或返回第一页。' }}</p></section>
    </template>
    <div class="gallery-controls"><button type="button" :disabled="!trail.length || page.loading.value" @click="previous">上一页</button><button type="button" :disabled="!page.data.value?.next_cursor || page.loading.value" @click="next">下一页</button><button type="button" :disabled="page.loading.value" @click="restart">重读第一页</button></div>
  </template>
</template>
