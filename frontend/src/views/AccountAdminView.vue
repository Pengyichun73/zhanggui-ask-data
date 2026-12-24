<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { auth, authRequest, notifyAccountChange } from '../services/auth'
import AppSelect from '../components/AppSelect.vue'
import Icon from '../components/Icon.vue'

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

function presetClass(value?: string | null): string {
  const match = value?.match(/^preset_([0-5])$/)
  return match ? `preset-${match[1]}` : 'preset-0'
}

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
    <aside class="account-sidebar acct-panel">
      <div class="identity-card">
        <div :class="['avatar-circle', presetClass(preset)]">
          <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" alt="" />
          <span v-else>{{ auth.user?.display_name?.slice(0, 1) }}</span>
        </div>
        <strong>{{ auth.user?.display_name }}</strong>
        <small>@{{ auth.user?.username }}</small>
        <div class="role-list">
          <span v-for="r in auth.user?.roles" :key="r" class="acct-badge info">{{ labels[r] ?? r }}</span>
        </div>
      </div>

      <nav aria-label="账号中心导航">
        <p class="nav-group-label">个人账号</p>
        <button type="button" :class="['side-nav-btn', { selected: section === 'profile' }]" @click="section = 'profile'">个人资料与头像</button>
        <button type="button" :class="['side-nav-btn', { selected: section === 'security' }]" @click="section = 'security'">账号安全与密码</button>
        <template v-if="isSuper">
          <p class="nav-group-label">系统管理（超管专属）</p>
          <button type="button" :class="['side-nav-btn', { selected: section === 'accounts' }]" @click="section = 'accounts'">
            <span>账号与角色管理</span>
            <span class="acct-badge info">{{ counts.total }}</span>
          </button>
        </template>
      </nav>
    </aside>

    <main class="account-main">
      <header class="account-header">
        <span class="acct-eyebrow">ACCOUNT CENTER</span>
        <h1>{{ section === 'accounts' ? '账号与角色管理' : section === 'security' ? '账号安全与密码' : '个人资料与头像' }}</h1>
        <p>管理当前账号资料与系统成员权限，所有变更均经后端严格校验。</p>
      </header>

      <p v-if="error" class="acct-alert danger" role="alert">{{ error }}</p>
      <p v-if="notice" class="acct-alert success" role="status">{{ notice }}</p>

      <section v-if="section === 'profile'" class="acct-panel content-card">
        <h2>个人资料与头像</h2>
        <div class="avatar-workspace">
          <div :class="['large-avatar', presetClass(preset)]">
            <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" alt="当前头像" />
            <span v-else>{{ auth.user?.display_name?.slice(0, 1) }}</span>
          </div>
          <div>
            <div class="inline-actions">
              <button class="acct-btn acct-btn-primary" type="button" :disabled="busy" @click="fileInput?.click()">上传新头像</button>
              <input ref="fileInput" hidden type="file" accept="image/png,image/jpeg,image/webp" @change="uploadAvatar" />
              <button class="acct-btn" type="button" :disabled="busy" @click="resetAvatar">恢复默认头像</button>
            </div>
            <div class="preset-list">
              <button
                v-for="n in 6"
                :key="n"
                type="button"
                :class="['preset-dot', `preset-${n - 1}`, { active: preset === `preset_${n - 1}` }]"
                :aria-label="`选择默认头像 ${n}`"
                @click="preset = `preset_${n - 1}`"
              ></button>
            </div>
            <p class="muted-small">支持 PNG、JPEG、WebP，最大 2MiB。</p>
          </div>
        </div>

        <form class="form-grid" @submit.prevent="saveProfile">
          <div class="field">
            <label for="acct-display-name">显示名称</label>
            <div class="input-box">
              <input id="acct-display-name" v-model="displayName" maxlength="80" />
            </div>
          </div>
          <div class="field">
            <label for="acct-username">登录账号</label>
            <div class="input-box disabled">
              <input id="acct-username" :value="auth.user?.username" disabled />
            </div>
          </div>
          <div class="permissions-box">
            <span>当前生效权限范围</span>
            <span v-for="p in auth.user?.permissions" :key="p" class="acct-badge info">{{ p }}</span>
          </div>
          <div class="card-footer">
            <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">保存资料变更</button>
          </div>
        </form>
      </section>

      <section v-else-if="section === 'security'" class="acct-panel content-card">
        <h2>账号安全与密码</h2>
        <form class="form-grid" @submit.prevent="changePassword">
          <div class="field wide">
            <label for="acct-old-pwd">当前密码</label>
            <div class="input-box"><input id="acct-old-pwd" v-model="oldPassword" type="password" placeholder="输入当前登录密码" required /></div>
          </div>
          <div class="field">
            <label for="acct-new-pwd">新密码（12–128 位）</label>
            <div class="input-box"><input id="acct-new-pwd" v-model="newPassword" type="password" minlength="12" placeholder="至少 12 位强密码" required /></div>
          </div>
          <div class="field">
            <label for="acct-confirm-pwd">再次输入新密码</label>
            <div class="input-box"><input id="acct-confirm-pwd" v-model="confirmation" type="password" minlength="12" placeholder="请再次输入新密码" required /></div>
          </div>
          <div class="card-footer">
            <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">修改密码并重新登录</button>
          </div>
        </form>
      </section>

      <div v-else class="account-management">
        <div class="kpis">
          <div class="acct-panel kpi-card"><span>账号总数</span><strong>{{ counts.total }}</strong></div>
          <div class="acct-panel kpi-card"><span>正常启用</span><strong>{{ counts.active }}</strong></div>
          <div class="acct-panel kpi-card"><span>已停用</span><strong>{{ counts.disabled }}</strong></div>
          <div class="acct-panel kpi-card"><span>超级管理员</span><strong>{{ counts.super }}</strong></div>
        </div>

        <section class="acct-panel content-card">
          <div class="toolbar">
            <div class="input-box">
              <Icon name="search" :size="14" class="search-icon" />
              <input v-model="search" type="search" placeholder="搜索用户名或显示名称…" aria-label="搜索成员" />
            </div>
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
            <button class="acct-btn acct-btn-primary" type="button" @click="openCreate">+ 新建账号</button>
          </div>

          <p v-if="loading" class="muted-small table-note">读取成员列表中…</p>
          <div v-else class="acct-table-scroll">
            <table class="acct-table">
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
                      <div :class="['row-avatar', presetClass(i.avatar_preset)]">
                        <img v-if="i.avatar_url" :src="i.avatar_url" alt="" />
                        <span v-else>{{ i.display_name.slice(0, 1) }}</span>
                      </div>
                      <div>
                        <strong>{{ i.display_name }}</strong>
                        <small>@{{ i.username }}</small>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div class="role-list">
                      <span v-for="r in i.roles" :key="r" class="acct-badge info">{{ labels[r] ?? r }}</span>
                    </div>
                  </td>
                  <td>
                    <span :class="['acct-badge', i.active ? 'success' : 'danger']">{{ i.active ? '启用中' : '已停用' }}</span>
                  </td>
                  <td>
                    <div class="row-actions">
                      <button class="acct-btn acct-btn-sm" type="button" @click="openEdit(i)">编辑 / 重置密码</button>
                      <button class="acct-btn acct-btn-sm" type="button" @click="toggle(i)">{{ i.active ? '停用' : '启用' }}</button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!filtered.length">
                  <td colspan="4" class="empty-row">没有匹配当前筛选条件的成员账号。</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>

    <div v-if="modal" class="modal-backdrop" @click.self="modal = false">
      <form class="modal" @submit.prevent="saveAccount">
        <button type="button" class="modal-close" aria-label="关闭弹窗" @click="modal = false">×</button>
        <h2>{{ editing ? '编辑账号与角色' : '新建业务账号' }}</h2>
        <div class="form-grid">
          <div class="field">
            <label for="m-username">登录账号</label>
            <div :class="['input-box', { disabled: !!editing }]">
              <input id="m-username" v-model="form.username" :disabled="!!editing" placeholder="例如：ops_zhang" required />
            </div>
          </div>
          <div class="field">
            <label for="m-display-name">显示名称</label>
            <div class="input-box">
              <input id="m-display-name" v-model="form.display_name" placeholder="例如：张运营" required />
            </div>
          </div>
          <div class="field wide">
            <label for="m-password">{{ editing ? '重置密码（留空则不修改）' : '初始密码（至少 12 位）' }}</label>
            <div class="password-inline">
              <div class="input-box">
                <input id="m-password" v-model="form.password" type="password" :required="!editing" minlength="12" placeholder="输入或点击右侧生成强密码" />
              </div>
              <button class="acct-btn" type="button" @click="generatedPassword">生成强密码</button>
            </div>
          </div>
        </div>

        <fieldset class="role-fieldset">
          <legend>角色分配</legend>
          <label v-for="r in roles" :key="r" class="role-check">
            <input v-model="form.roles" type="checkbox" :value="r" />
            <span>{{ labels[r] }}</span>
          </label>
        </fieldset>

        <div class="card-footer modal-footer">
          <button class="acct-btn" type="button" @click="modal = false">取消</button>
          <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">保存账号变更</button>
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.account-center {
  max-width: 1240px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.acct-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.acct-btn {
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
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.acct-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.acct-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.acct-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.acct-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: 6px;
}
.acct-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.acct-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.acct-badge.info { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.acct-badge.success { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.acct-badge.danger { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }

.account-sidebar {
  padding: 18px;
  position: sticky;
  top: 16px;
}
.identity-card {
  text-align: center;
  display: grid;
  gap: 5px;
  padding-bottom: 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.avatar-circle {
  width: 60px;
  height: 60px;
  margin: 0 auto 4px;
  border-radius: 50%;
  overflow: hidden;
  display: grid;
  place-items: center;
  color: #ffffff;
  font-size: 22px;
  font-weight: 700;
}
.avatar-circle img,
.large-avatar img,
.row-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.preset-0 { background: #2563eb; }
.preset-1 { background: #0891b2; }
.preset-2 { background: #15803d; }
.preset-3 { background: #4f46e5; }
.preset-4 { background: #d97706; }
.preset-5 { background: #334155; }

.identity-card strong {
  font-size: 15px;
  color: #0f172a;
}
.identity-card small {
  color: #64748b;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.role-list {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.identity-card .role-list {
  justify-content: center;
  margin-top: 4px;
}

.account-sidebar nav {
  display: grid;
  gap: 4px;
  margin-top: 14px;
}
.nav-group-label {
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  margin: 10px 8px 3px;
  letter-spacing: 0.02em;
}
.nav-group-label:first-child {
  margin-top: 2px;
}
.side-nav-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border: 1px solid transparent;
  background: transparent;
  padding: 8px 10px;
  text-align: left;
  border-radius: 8px;
  color: #475569;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.side-nav-btn:hover {
  background: #f1f5f9;
  color: #0f172a;
}
.side-nav-btn.selected {
  background: #eff6ff;
  color: #2563eb;
  border-color: #bfdbfe;
  font-weight: 600;
}

.account-main {
  min-width: 0;
  display: grid;
  gap: 16px;
}
.acct-eyebrow {
  display: inline-block;
  font-size: 11.5px;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: 0.04em;
}
.account-header h1 {
  margin: 3px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.account-header p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.acct-alert {
  margin: 0;
  padding: 11px 14px;
  border-radius: 8px;
  font-size: 13px;
}
.acct-alert.danger {
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-left: 4px solid #dc2626;
  color: #b91c1c;
}
.acct-alert.success {
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  border-left: 4px solid #047857;
  color: #047857;
}

.content-card {
  padding: 22px;
  display: grid;
  gap: 16px;
}
.content-card h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: #0f172a;
}

.avatar-workspace {
  display: flex;
  gap: 18px;
  align-items: center;
  padding: 16px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  flex-wrap: wrap;
}
.large-avatar {
  width: 68px;
  height: 68px;
  border-radius: 50%;
  overflow: hidden;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  color: #ffffff;
  font-size: 26px;
  font-weight: 700;
}
.preset-list {
  display: flex;
  gap: 8px;
  margin: 10px 0 6px;
}
.preset-dot {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 2px solid transparent;
  cursor: pointer;
}
.preset-dot.active {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.field {
  display: grid;
  gap: 5px;
}
.field.wide {
  grid-column: 1 / -1;
}
.field label {
  font-size: 12.5px;
  font-weight: 500;
  color: #475569;
}

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box.disabled {
  background: #f1f5f9;
  border-color: rgba(15, 23, 42, 0.09);
}
.search-icon {
  color: #64748b;
  flex-shrink: 0;
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
  padding: 8px 0;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box input:disabled {
  color: #64748b;
  cursor: not-allowed;
}

.permissions-box {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.permissions-box > span:first-child {
  width: 100%;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  margin-bottom: 2px;
}

.card-footer {
  grid-column: 1 / -1;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
}

.account-management {
  display: grid;
  gap: 16px;
}
.kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.kpi-card {
  padding: 14px 16px;
  display: grid;
  gap: 4px;
}
.kpi-card span {
  color: #64748b;
  font-size: 12px;
  font-weight: 500;
}
.kpi-card strong {
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}

.toolbar {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) 150px 130px auto;
  gap: 10px;
  align-items: center;
}
.table-note {
  padding: 16px 0;
  text-align: center;
}
.acct-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.acct-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 640px;
  font-size: 13px;
}
.acct-table thead th {
  text-align: left;
  padding: 10px 14px;
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.acct-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  vertical-align: middle;
  color: #0f172a;
}
.acct-table tbody tr:last-child td {
  border-bottom: 0;
}
.acct-table tbody tr:hover td {
  background: #f8fafc;
}

.member-cell {
  display: flex;
  align-items: center;
  gap: 10px;
}
.row-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  overflow: hidden;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
}
.member-cell strong {
  display: block;
  font-size: 13.5px;
  color: #0f172a;
}
.member-cell small {
  display: block;
  font-size: 12px;
  color: #64748b;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.row-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.empty-row {
  text-align: center;
  color: #64748b;
  padding: 24px;
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(15, 23, 42, 0.42);
}
.modal {
  position: relative;
  width: min(100%, 580px);
  padding: 22px 24px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  display: grid;
  gap: 16px;
}
.modal h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: #0f172a;
}
.modal-close {
  position: absolute;
  right: 16px;
  top: 14px;
  border: 0;
  background: transparent;
  font-size: 20px;
  color: #64748b;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 6px;
}
.modal-close:hover {
  background: #f1f5f9;
  color: #0f172a;
}
.password-inline {
  display: flex;
  gap: 8px;
}
.password-inline .input-box {
  flex: 1;
}
.role-fieldset {
  margin: 0;
  padding: 13px 14px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px 12px;
}
.role-fieldset legend {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  padding: 0 6px;
}
.role-check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 13px;
  color: #0f172a;
  cursor: pointer;
}
.role-check input {
  accent-color: #2563eb;
}
.modal-footer {
  margin-top: 0;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}

@media (max-width: 960px) {
  .account-center {
    grid-template-columns: 1fr;
  }
  .account-sidebar {
    position: static;
  }
  .kpis {
    grid-template-columns: repeat(2, 1fr);
  }
  .toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
@media (max-width: 720px) {
  .form-grid,
  .role-fieldset,
  .toolbar {
    grid-template-columns: 1fr;
  }
}
</style>
