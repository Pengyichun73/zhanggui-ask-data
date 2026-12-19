<script setup lang="ts">
import { reactive, ref } from 'vue'
import { authRequest } from '../services/auth'
const roles = ['customer_user', 'super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader'] as const
const labels: Record<string, string> = { customer_user: '普通用户', super_admin: '超级管理员', platform_admin: '平台管理员', catalog_admin: '商品管理员', knowledge_admin: '知识管理员', auditor: '审计只读', operations_reader: '运营只读' }
interface Account { id: string; username: string; display_name: string; active: boolean; roles: string[] }
const records = ref<Account[]>([])
const error = ref(''); const notice = ref(''); const loading = ref(false); const busy = ref(false)
const form = reactive({ username: '', display_name: '', password: '', roles: ['catalog_admin'] as string[] })
function message(value: unknown) { return value instanceof Error ? value.message : '账号请求未完成。' }
async function load() {
  loading.value = true; error.value = ''
  try { const value = await authRequest<{ items: Account[] }>('/admin/accounts'); records.value = value.items }
  catch (value) { error.value = message(value) }
  finally { loading.value = false }
}
async function create() {
  busy.value = true; error.value = ''; notice.value = ''
  try {
    await authRequest('/admin/accounts', { method: 'POST', body: JSON.stringify(form) })
    form.username = ''; form.display_name = ''; form.password = ''; notice.value = '账号已创建；初始密码仅本次输入，系统不会再次展示。'
    await load()
  } catch (value) { error.value = message(value) }
  finally { form.password = ''; busy.value = false }
}
async function update(account: Account, change: Record<string, unknown>) {
  if (change.active === false && !window.confirm(`停用“${account.display_name}”后，其网页会话和MCP读取将失效。确认停用？`)) return
  busy.value = true; error.value = ''
  try { await authRequest(`/admin/accounts/${account.id}`, { method: 'PATCH', body: JSON.stringify(change) }); notice.value = '账号变更已生效。'; await load() }
  catch (value) { error.value = message(value) }
  finally { busy.value = false }
}
void load()
</script>
<template>
  <section class="page-view account-admin"><div class="page-heading"><div><span class="eyebrow plain">账号权限</span><h1>账号管理</h1><p>仅超级管理员可创建、停用账号、重置密码和调整角色。普通用户权限由后端逐接口校验。</p></div></div>
    <p v-if="error" role="alert">{{ error }}</p><p v-if="notice" role="status">{{ notice }}</p>
    <section class="panel account-form"><h2>创建普通用户或业务角色</h2><form @submit.prevent="create"><label>账号<input v-model="form.username" required maxlength="64" autocomplete="off" /></label><label>显示名称<input v-model="form.display_name" required maxlength="80" /></label><label>初始密码<input v-model="form.password" required type="password" minlength="12" maxlength="128" autocomplete="new-password" /></label><fieldset><legend>角色</legend><label v-for="role in roles" :key="role"><input v-model="form.roles" type="checkbox" :value="role" />{{ labels[role] }}</label></fieldset><button class="button primary" :disabled="busy || !form.roles.length">创建账号</button></form></section>
    <section class="panel"><h2>已有账号</h2><p v-if="loading">读取中…</p><article v-for="account in records" :key="account.id"><h3>{{ account.display_name }} · {{ account.username }}</h3><p>{{ account.active ? '有效' : '已停用' }} · {{ account.roles.map(role => labels[role] ?? role).join('、') || '无角色' }}</p><button class="button secondary" :disabled="busy" @click="update(account, { active: !account.active })">{{ account.active ? '停用' : '启用' }}</button></article></section>
  </section>
</template>
<style scoped>
.account-admin { display: grid; gap: 16px; }
.account-form form { display: grid; gap: 16px; max-width: 680px; }
.account-form input { min-width: 0; padding: 10px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-surface); color: var(--ink-primary); }
fieldset { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; border: 1px solid var(--border); border-radius: var(--r-md); }
article { display: grid; gap: 8px; padding: 16px 0; border-top: 1px solid var(--border); }
button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
</style>
