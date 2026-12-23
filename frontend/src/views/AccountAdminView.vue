<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { auth, authRequest, notifyAccountChange } from '../services/auth'
import AppSelect from '../components/AppSelect.vue'

const roles = ['customer_user', 'super_admin', 'platform_admin', 'catalog_admin', 'knowledge_admin', 'auditor', 'operations_reader'] as const
const labels: Record<string, string> = {
  customer_user: '普通用户',
  super_admin: '超级管理员',
  platform_admin: '平台管理员',
  catalog_admin: '商品管理员',
  knowledge_admin: '知识管理员',
  auditor: '审计只读',
  operations_reader: '运营只读',
}

interface Account {
  id: string
  username: string
  display_name: string
  active: boolean
  roles: string[]
  avatar_preset: string
  avatar_url: string | null
  version?: number
}

const section = ref<'profile' | 'security' | 'accounts'>('profile')
const records = ref<Account[]>([])
const error = ref('')
const notice = ref('')
const busy = ref(false)
const loading = ref(false)
const search = ref('')
const filter = ref('all')
const roleFilter = ref('all')

const displayName = ref(auth.user?.display_name ?? '')
const preset = ref(auth.user?.avatar_preset ?? 'preset_0')
const oldPassword = ref('')
const newPassword = ref('')
const confirmation = ref('')
const fileInput = ref<HTMLInputElement>()
const modal = ref(false)
const editing = ref<Account | null>(null)
const form = reactive({ username: '', display_name: '', password: '', roles: ['customer_user'] as string[] })

const isSuper = computed(() => auth.user?.permissions.includes('accounts.manage') ?? false)
const filtered = computed(() =>
  records.value.filter(item => {
    const kwOk = !search.value || `${item.username} ${item.display_name}`.toLowerCase().includes(search.value.toLowerCase())
    const stOk = filter.value === 'all' || filter.value === (item.active ? 'active' : 'disabled')
    const roleOk = roleFilter.value === 'all' || item.roles.includes(roleFilter.value)
    return kwOk && stOk && roleOk
  }),
)
const counts = computed(() => ({
  total: records.value.length,
  active: records.value.filter(i => i.active).length,
  disabled: records.value.filter(i => !i.active).length,
  super: records.value.filter(i => i.roles.includes('super_admin')).length,
}))

function message(v: unknown) {
  return v instanceof Error ? v.message : '账号请求未完成。'
}

async function load() {
  if (!isSuper.value) return
  loading.value = true
  try {
    records.value = (await authRequest<{ items: Account[] }>('/admin/accounts')).items
  } catch (v) {
    error.value = message(v)
  } finally {
    loading.value = false
  }
}
if (isSuper.value) void load()

async function saveProfile() {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const r = await authRequest<{ user: Account }>('/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify({ display_name: displayName.value, avatar_preset: preset.value }),
    })
    auth.user = { ...auth.user!, ...r.user }
    notice.value = '个人资料已保存。'
    notifyAccountChange()
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
  }
}

async function uploadAvatar(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  if (file.size > 2 * 1024 * 1024 || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    error.value = '仅支持不超过 2MiB 的 PNG、JPEG 或 WebP 图片。'
    return
  }
  const body = new FormData()
  body.append('file', file)
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const r = await fetch('/api/v1/auth/avatar', { method: 'POST', credentials: 'same-origin', body })
    const data = await r.json()
    if (!r.ok) throw new Error(data?.error?.message ?? '头像上传失败。')
    auth.user = { ...auth.user!, ...data.user }
    notice.value = '头像已更新。'
    notifyAccountChange()
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
    if (fileInput.value) fileInput.value.value = ''
  }
}

async function resetAvatar() {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await authRequest('/auth/avatar', { method: 'DELETE' })
    auth.user = { ...auth.user!, avatar_url: null }
    notice.value = '已恢复默认头像。'
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
  }
}

async function changePassword() {
  if (newPassword.value.length < 12 || newPassword.value !== confirmation.value) {
    error.value = '新密码至少 12 位，且两次输入必须一致。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    await authRequest('/auth/password', {
      method: 'POST',
      body: JSON.stringify({ old_password: oldPassword.value, new_password: newPassword.value }),
    })
    window.location.hash = '/login'
    window.location.reload()
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
  }
}

function openCreate() {
  editing.value = null
  Object.assign(form, { username: '', display_name: '', password: '', roles: ['customer_user'] })
  modal.value = true
}

function openEdit(i: Account) {
  editing.value = i
  Object.assign(form, { username: i.username, display_name: i.display_name, password: '', roles: [...i.roles] })
  modal.value = true
}

function generatedPassword() {
  const c = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%'
  form.password = 'Zg#' + Array.from({ length: 14 }, () => c[Math.floor(Math.random() * c.length)]).join('')
}

async function saveAccount() {
  if (!form.roles.length || (!editing.value && form.password.length < 12)) {
    error.value = '请至少选择一个角色，并填写至少 12 位密码。'
    return
  }
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const path = editing.value ? `/admin/accounts/${editing.value.id}` : '/admin/accounts'
    const body = editing.value
      ? { roles: form.roles, password: form.password || undefined, expected_version: editing.value.version }
      : form
    await authRequest(path, { method: editing.value ? 'PATCH' : 'POST', body: JSON.stringify(body) })
    modal.value = false
    notice.value = '账号变更已生效。'
    await load()
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
  }
}

async function toggle(i: Account) {
  if (!window.confirm(`${i.active ? '停用' : '启用'}“${i.display_name}”？`)) return
  busy.value = true
  error.value = ''
  try {
    await authRequest(`/admin/accounts/${i.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ active: !i.active, expected_version: i.version }),
    })
    await load()
  } catch (v) {
    error.value = message(v)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page-view account-center">
    <aside class="account-sidebar panel">
      <div class="identity-card">
        <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" alt="" />
        <span v-else>{{ auth.user?.display_name?.slice(0, 1) }}</span>
        <strong>{{ auth.user?.display_name }}</strong>
        <small>@{{ auth.user?.username }}</small>
        <div class="role-list">
          <span v-for="r in auth.user?.roles" :key="r" class="badge info">{{ labels[r] ?? r }}</span>
        </div>
      </div>
      <nav aria-label="账号中心导航">
        <p>个人账号</p>
        <button type="button" :class="{ selected: section === 'profile' }" @click="section = 'profile'">个人资料与头像</button>
        <button type="button" :class="{ selected: section === 'security' }" @click="section = 'security'">账号安全与密码</button>
        <template v-if="isSuper">
          <p>系统管理（超管专属）</p>
          <button type="button" :class="{ selected: section === 'accounts' }" @click="section = 'accounts'">
            <span>账号与角色管理</span>
            <b class="badge">{{ counts.total }}</b>
          </button>
        </template>
      </nav>
    </aside>

    <main class="account-main">
      <header class="account-header">
        <span class="eyebrow plain">ACCOUNT CENTER</span>
        <h1>{{ section === 'accounts' ? '账号与角色管理' : section === 'security' ? '账号安全与密码' : '个人资料与头像' }}</h1>
        <p>管理当前账号资料与系统成员权限，所有变更均经后端严格校验。</p>
      </header>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>

      <section v-if="section === 'profile'" class="panel content-card">
        <h2>个人资料与头像</h2>
        <div class="avatar-workspace">
          <div class="large-avatar">
            <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" alt="当前头像" />
            <span v-else>{{ auth.user?.display_name?.slice(0, 1) }}</span>
          </div>
          <div>
            <div class="actions">
              <button class="button primary" type="button" :disabled="busy" @click="fileInput?.click()">上传新头像</button>
              <input ref="fileInput" hidden type="file" accept="image/png,image/jpeg,image/webp" @change="uploadAvatar" />
              <button class="button secondary" type="button" :disabled="busy" @click="resetAvatar">恢复默认头像</button>
            </div>
            <div class="preset-list">
              <button v-for="n in 6" :key="n" type="button" :class="['preset', `preset-${n - 1}`, { active: preset === `preset_${n - 1}` }]" :aria-label="`选择默认头像 ${n}`" @click="preset = `preset_${n - 1}`"></button>
            </div>
            <small class="muted">支持 PNG、JPEG、WebP，最大 2MiB。</small>
          </div>
        </div>
        <div class="form-grid">
          <label><span>显示名称</span><input v-model="displayName" maxlength="80" /></label>
          <label><span>登录账号</span><input :value="auth.user?.username" disabled /></label>
          <div class="permissions">
            <span>当前生效权限范围</span>
            <span v-for="p in auth.user?.permissions" :key="p" class="badge info">{{ p }}</span>
          </div>
        </div>
        <div class="card-footer">
          <button class="button primary" type="button" :disabled="busy" @click="saveProfile">保存资料变更</button>
        </div>
      </section>

      <section v-else-if="section === 'security'" class="panel content-card">
        <h2>账号安全与密码</h2>
        <form class="form-grid" @submit.prevent="changePassword">
          <label class="wide"><span>当前密码</span><input v-model="oldPassword" type="password" required /></label>
          <label><span>新密码（12–128 位）</span><input v-model="newPassword" type="password" minlength="12" required /></label>
          <label><span>再次输入新密码</span><input v-model="confirmation" type="password" minlength="12" required /></label>
          <div class="card-footer">
            <button class="button primary" type="submit" :disabled="busy">修改密码并重新登录</button>
          </div>
        </form>
      </section>

      <section v-else class="account-management">
        <div class="kpis">
          <div class="panel kpi-card"><span>账号总数</span><strong>{{ counts.total }}</strong></div>
          <div class="panel kpi-card"><span>正常启用</span><strong>{{ counts.active }}</strong></div>
          <div class="panel kpi-card"><span>已停用</span><strong>{{ counts.disabled }}</strong></div>
          <div class="panel kpi-card"><span>超级管理员</span><strong>{{ counts.super }}</strong></div>
        </div>

        <section class="panel content-card table-card">
          <div class="toolbar">
            <input v-model="search" type="search" placeholder="搜索用户名或显示名称…" aria-label="搜索成员" />
            <AppSelect
              v-model="roleFilter"
              size="sm"
              aria-label="按角色筛选"
              :options="[{ value: 'all', label: '全部角色' }, ...roles.map(r => ({ value: r, label: labels[r] }))]"
            />
            <AppSelect
              v-model="filter"
              size="sm"
              aria-label="按启停状态筛选"
              :options="[{ value: 'all', label: '全部状态' }, { value: 'active', label: '仅启用' }, { value: 'disabled', label: '仅停用' }]"
            />
            <button class="button primary" type="button" @click="openCreate">+ 新建账号</button>
          </div>

          <p v-if="loading" class="muted table-note">读取成员列表中…</p>
          <div v-else class="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>成员</th>
                  <th>角色权限</th>
                  <th>账号状态</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="i in filtered" :key="i.id">
                  <td>
                    <div class="member-cell">
                      <div class="row-avatar">{{ i.display_name.slice(0, 1) }}</div>
                      <div>
                        <strong>{{ i.display_name }}</strong>
                        <small>@{{ i.username }}</small>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div class="role-list">
                      <span v-for="r in i.roles" :key="r" class="badge info">{{ labels[r] ?? r }}</span>
                    </div>
                  </td>
                  <td>
                    <span :class="['badge', i.active ? 'success' : 'danger']">{{ i.active ? '启用中' : '已停用' }}</span>
                  </td>
                  <td>
                    <div class="row-actions">
                      <button class="button secondary" type="button" @click="openEdit(i)">编辑 / 重置密码</button>
                      <button class="button secondary" type="button" @click="toggle(i)">{{ i.active ? '停用' : '启用' }}</button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!filtered.length">
                  <td colspan="4" class="muted empty-row">没有匹配当前筛选条件的成员账号。</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </section>
    </main>

    <div v-if="modal" class="modal-backdrop" @click.self="modal = false">
      <form class="modal panel" @submit.prevent="saveAccount">
        <button type="button" class="close" aria-label="关闭弹窗" @click="modal = false">×</button>
        <h2>{{ editing ? '编辑账号与角色' : '新建业务账号' }}</h2>
        <div class="form-grid">
          <label><span>登录账号</span><input v-model="form.username" :disabled="!!editing" required /></label>
          <label><span>显示名称</span><input v-model="form.display_name" required /></label>
          <label class="wide">
            <span>{{ editing ? '重置密码（留空则不修改）' : '初始密码（至少 12 位）' }}</span>
            <span class="password-inline">
              <input v-model="form.password" type="password" :required="!editing" minlength="12" />
              <button class="button secondary" type="button" @click="generatedPassword">生成强密码</button>
            </span>
          </label>
        </div>
        <fieldset>
          <legend>角色分配</legend>
          <label v-for="r in roles" :key="r" class="role-check">
            <input v-model="form.roles" type="checkbox" :value="r" />
            <span>{{ labels[r] }}</span>
          </label>
        </fieldset>
        <div class="modal-footer">
          <button class="button secondary" type="button" @click="modal = false">取消</button>
          <button class="button primary" type="submit" :disabled="busy">保存账号变更</button>
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.account-center { display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: 20px; align-items: start; }
.account-sidebar { padding: 18px; position: sticky; top: 16px; }
.identity-card { text-align: center; display: grid; gap: 6px; padding-bottom: 18px; border-bottom: 1px solid var(--color-border); }
.identity-card img, .identity-card > span, .large-avatar, .row-avatar {
  width: 64px; height: 64px; margin: 0 auto 6px; border-radius: 50%; object-fit: cover;
  display: grid; place-items: center; background: #2563eb; color: #fff; font-size: 24px; font-weight: 700;
}
.identity-card small, .member-cell small { color: var(--color-muted); display: block; font-size: 12px; }
.role-list { display: flex; flex-wrap: wrap; gap: 6px; }
.identity-card .role-list { justify-content: center; margin-top: 4px; }
.account-sidebar nav { display: grid; gap: 4px; margin-top: 14px; }
.account-sidebar nav p { color: var(--color-muted); font-size: 11px; font-weight: 600; margin: 12px 8px 4px; }
.account-sidebar nav button {
  display: flex; align-items: center; justify-content: space-between;
  border: 0; background: none; padding: 9px 10px; text-align: left; border-radius: 6px;
  color: var(--color-text); font-size: 13px; cursor: pointer;
}
.account-sidebar nav button.selected, .account-sidebar nav button:hover { color: #1d4ed8; background: #eff6ff; font-weight: 600; }
.account-main { min-width: 0; display: grid; gap: 16px; }
.account-header h1 { margin: 4px 0; font-size: 22px; }
.account-header p { margin: 0; color: var(--color-secondary); font-size: 13px; }
.content-card { padding: 22px; }
.content-card.table-card { padding: 18px; display: grid; gap: 14px; }
.content-card h2 { margin: 0 0 16px; font-size: 16px; }
.avatar-workspace { display: flex; gap: 20px; align-items: center; padding: 16px; background: #f8fafc; border: 1px solid var(--color-border); border-radius: 8px; }
.large-avatar { flex: 0 0 72px; width: 72px; height: 72px; margin: 0; }
.large-avatar img { width: 100%; height: 100%; border-radius: inherit; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; }
.preset-list { display: flex; gap: 8px; margin: 12px 0 6px; }
.preset { width: 26px; height: 26px; border-radius: 50%; border: 2px solid transparent; cursor: pointer; }
.preset.active { outline: 2px solid #2563eb; outline-offset: 2px; }
.preset-0 { background: #2563eb; } .preset-1 { background: #0891b2; } .preset-2 { background: #15803d; }
.preset-3 { background: #4f46e5; } .preset-4 { background: #d97706; } .preset-5 { background: #334155; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 18px; }
.form-grid label { display: grid; gap: 6px; color: var(--color-secondary); font-size: 12.5px; font-weight: 500; }
.form-grid input, .toolbar input {
  min-width: 0; height: 38px; padding: 0 12px; border: 1px solid #cbd5e1; border-radius: 8px;
  background: #ffffff; color: #0f172a; font: inherit; font-size: 13px;
}
.form-grid input:focus, .toolbar input:focus { border-color: #2563eb; box-shadow: 0 0 0 3px #eff6ff; outline: none; }
.wide, .permissions, .card-footer { grid-column: 1 / -1; }
.permissions { display: flex; flex-wrap: wrap; gap: 6px; padding: 12px 14px; background: #f8fafc; border: 1px solid var(--color-border); border-radius: 8px; }
.permissions > span:first-child { width: 100%; font-size: 12px; font-weight: 600; color: var(--color-secondary); margin-bottom: 2px; }
.card-footer { display: flex; justify-content: flex-end; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--color-border); }
.kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 14px; }
.kpi-card { padding: 14px 16px; display: grid; gap: 4px; }
.kpi-card span { color: var(--color-muted); font-size: 12px; }
.kpi-card strong { font-size: 24px; color: #0f172a; font-variant-numeric: tabular-nums; }
.toolbar { display: grid; grid-template-columns: minmax(180px, 1fr) 150px 130px auto; gap: 10px; align-items: center; }
.member-cell { display: flex; align-items: center; gap: 10px; }
.row-avatar { width: 34px; height: 34px; margin: 0; font-size: 13px; flex-shrink: 0; }
.row-actions { display: flex; gap: 6px; flex-wrap: wrap; }
.row-actions .button { min-height: 30px; padding: 4px 10px; font-size: 12px; }
.table-note, .empty-row { padding: 16px; text-align: center; }
.error, .notice { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 0; }
.error { color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; }
.notice { color: #15803d; background: #f0fdf4; border: 1px solid #bbf7d0; }
.modal-backdrop { position: fixed; inset: 0; z-index: 100; display: grid; place-items: center; padding: 20px; background: rgba(15, 23, 42, 0.45); }
.modal { position: relative; width: min(100%, 620px); padding: 24px; }
.modal h2 { margin: 0; font-size: 18px; }
.modal .close { position: absolute; right: 16px; top: 14px; border: 0; background: none; font-size: 22px; color: var(--color-muted); cursor: pointer; }
.modal fieldset { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 18px 0; padding: 14px; border: 1px solid var(--color-border); border-radius: 8px; }
.modal legend { font-size: 12.5px; font-weight: 600; color: var(--color-secondary); padding: 0 6px; }
.role-check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--color-text); cursor: pointer; }
.password-inline { display: flex; gap: 8px; }
.password-inline input { flex: 1; }
.modal-footer { display: flex; justify-content: flex-end; gap: 10px; padding-top: 12px; border-top: 1px solid var(--color-border); }
@media (max-width: 960px) {
  .account-center { grid-template-columns: 1fr; }
  .account-sidebar { position: static; }
  .kpis { grid-template-columns: repeat(2, 1fr); }
  .toolbar { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 560px) {
  .form-grid, .modal fieldset, .toolbar { grid-template-columns: 1fr; }
  .avatar-workspace { align-items: stretch; flex-direction: column; }
}
</style>
