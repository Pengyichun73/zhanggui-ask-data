<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { auth, authRequest, notifyAccountChange } from '../services/auth'
import { permissionLabels } from '../services/admin'
import AppSelect from '../components/AppSelect.vue'
import Icon from '../components/Icon.vue'
import { PAGE_SIZE } from '../services/pagination'
const props = defineProps<{ administration?: boolean }>()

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
watch(() => props.administration, value => { section.value = value ? 'accounts' : 'profile' }, { immediate: true })
const records = ref<Account[]>([])
const error = ref('')
const notice = ref('')
const busy = ref(false)
const loading = ref(false)
const search = ref('')
const filter = ref('all')
const roleFilter = ref('all')
const offset = ref(0)

const displayName = ref(auth.user?.display_name ?? '')
const preset = ref(auth.user?.avatar_preset ?? 'preset_0')
const oldPassword = ref('')
const newPassword = ref('')
const confirmation = ref('')
const fileInput = ref<HTMLInputElement>()
const modal = ref(false)
const dialog = ref<HTMLElement>()
let dialogTrigger: HTMLElement | undefined
watch(modal, async opened => {
  if (opened) { dialogTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined; await nextTick(); dialog.value?.querySelector<HTMLElement>('input:not(:disabled), button:not(:disabled)')?.focus() }
  else if (dialogTrigger?.isConnected) dialogTrigger.focus()
})
function dialogKey(event: KeyboardEvent) {
  if (event.key === 'Escape') { event.stopPropagation(); if (!busy.value) modal.value = false; return }
  if (event.key !== 'Tab') return
  const controls = [...(dialog.value?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), [tabindex="0"]') ?? [])].filter(element => element.getClientRects().length)
  const first = controls[0], last = controls.at(-1)
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
}
const editing = ref<Account | null>(null)
const showModalPwd = ref(false)
const copiedPwd = ref(false)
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
const pagedAccounts = computed(() => filtered.value.slice(offset.value, offset.value + PAGE_SIZE))
watch([search, filter, roleFilter], () => { offset.value = 0 })
watch(() => filtered.value.length, length => { if (offset.value >= length) offset.value = Math.max(0, Math.ceil(length / PAGE_SIZE) - 1) * PAGE_SIZE })

const pwdLengthOk = computed(() => newPassword.value.length >= 12)
const pwdMatchOk = computed(() => Boolean(confirmation.value) && newPassword.value === confirmation.value)

function presetClass(value?: string | null): string {
  const match = value?.match(/^preset_([0-5])$/)
  return match ? `preset-${match[1]}` : 'preset-0'
}

function message(v: unknown) {
  return v instanceof Error ? v.message : '账号请求未完成。'
}

function applyKpiFilter(mode: 'all' | 'active' | 'disabled' | 'super') {
  if (mode === 'all') {
    filter.value = 'all'
    roleFilter.value = 'all'
  } else if (mode === 'super') {
    filter.value = 'all'
    roleFilter.value = roleFilter.value === 'super_admin' ? 'all' : 'super_admin'
  } else {
    roleFilter.value = 'all'
    filter.value = filter.value === mode ? 'all' : mode
  }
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
  showModalPwd.value = false
  copiedPwd.value = false
  Object.assign(form, { username: '', display_name: '', password: '', roles: ['customer_user'] })
  modal.value = true
}

function openEdit(i: Account) {
  editing.value = i
  showModalPwd.value = false
  copiedPwd.value = false
  Object.assign(form, { username: i.username, display_name: i.display_name, password: '', roles: [...i.roles] })
  modal.value = true
}

function generatedPassword() {
  const c = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%'
  form.password = 'Zg#' + Array.from({ length: 14 }, () => c[Math.floor(Math.random() * c.length)]).join('')
  showModalPwd.value = true
  copiedPwd.value = false
}

async function copyModalPassword() {
  if (!form.password) return
  try {
    await navigator.clipboard.writeText(form.password)
    copiedPwd.value = true
    window.setTimeout(() => { copiedPwd.value = false }, 1800)
  } catch {
    error.value = '复制密码未完成，请手动选中复制。'
  }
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
onMounted(() => { if (props.administration && isSuper.value) void load() })
watch(() => props.administration, value => { if (value && isSuper.value) void load() })
</script>

<template>
  <section class="page-view account-center" :class="{ 'is-administration': administration }">
    <aside v-if="!administration" class="account-sidebar acct-panel">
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
        <p class="nav-group-label">{{ administration ? '管理中心' : '个人账号' }}</p>
        <button v-if="!administration" type="button" :class="['side-nav-btn', { selected: section === 'profile' }]" @click="section = 'profile'">
          <span>个人资料与头像</span>
          <Icon name="chevron-right" :size="13" class="nav-arrow" />
        </button>
        <button v-if="!administration" type="button" :class="['side-nav-btn', { selected: section === 'security' }]" @click="section = 'security'">
          <span>账号安全与密码</span>
          <Icon name="chevron-right" :size="13" class="nav-arrow" />
        </button>
        <template v-if="isSuper">
          <p class="nav-group-label">系统管理（超管专属）</p>
          <a class="side-nav-btn" href="#/admin/accounts" :aria-current="administration ? 'page' : undefined">
            <span>账号与角色管理</span>
            <span class="acct-badge info">{{ counts.total }}</span>
          </a>
        </template>
      </nav>
    </aside>

    <main class="account-main">
      <header class="account-header">
        <span class="acct-eyebrow">
          <Icon name="layout-dashboard" :size="13" />
          <span>账号与权限中心</span>
        </span>
        <h1>{{ section === 'accounts' ? '账号与角色管理' : section === 'security' ? '账号安全与密码' : '个人资料与头像' }}</h1>
        <p>管理当前账号资料与系统成员权限，所有变更均经后端严格校验。</p>
      </header>

      <div v-if="error" class="acct-alert danger" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="alert-close" aria-label="关闭提示" @click="error = ''">
          <Icon name="x" :size="13" />
        </button>
      </div>
      <div v-if="notice" class="acct-alert success" role="status">
        <span>{{ notice }}</span>
        <button type="button" class="alert-close" aria-label="关闭提示" @click="notice = ''">
          <Icon name="x" :size="13" />
        </button>
      </div>

      <section v-if="section === 'profile'" class="acct-panel content-card">
        <div class="card-head">
          <h2>个人资料与头像</h2>
          <span class="muted-small">更改显示名称或预设头像后需点击保存</span>
        </div>

        <div class="avatar-workspace">
          <div :class="['large-avatar', presetClass(preset)]">
            <img v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" alt="当前头像" />
            <span v-else>{{ auth.user?.display_name?.slice(0, 1) }}</span>
          </div>
          <div class="avatar-controls">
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
            <span class="perm-box-title">当前生效权限范围（{{ auth.user?.permissions.length ?? 0 }} 项）</span>
            <span v-for="p in auth.user?.permissions" :key="p" class="acct-badge info" :title="p">
              <Icon name="check" :size="11" />
              <span>{{ permissionLabels[p] ?? p }}</span>
            </span>
          </div>
          <div class="card-footer">
            <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">
              {{ busy ? '保存中…' : '保存资料变更' }}
            </button>
          </div>
        </form>
      </section>

      <section v-else-if="section === 'security'" class="acct-panel content-card">
        <div class="card-head">
          <h2>账号安全与密码</h2>
          <span class="muted-small">修改密码后当前会话将失效并需重新登录</span>
        </div>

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
          <div class="pwd-checklist wide">
            <span :class="['check-pill', pwdLengthOk ? 'is-ok' : '']">
              <Icon name="check" :size="11" />
              <span>密码长度不少于 12 位</span>
            </span>
            <span :class="['check-pill', pwdMatchOk ? 'is-ok' : '']">
              <Icon name="check" :size="11" />
              <span>两次新密码输入一致</span>
            </span>
          </div>
          <div class="card-footer">
            <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">
              {{ busy ? '提交中…' : '修改密码并重新登录' }}
            </button>
          </div>
        </form>
      </section>

      <div v-else class="account-management">
        <div class="kpis">
          <button
            type="button"
            :class="['acct-panel', 'kpi-card', { active: filter === 'all' && roleFilter === 'all' }]"
            @click="applyKpiFilter('all')"
          >
            <span>账号总数</span>
            <strong>{{ counts.total }}</strong>
          </button>
          <button
            type="button"
            :class="['acct-panel', 'kpi-card', { active: filter === 'active' }]"
            @click="applyKpiFilter('active')"
          >
            <span>正常启用</span>
            <strong class="is-success">{{ counts.active }}</strong>
          </button>
          <button
            type="button"
            :class="['acct-panel', 'kpi-card', { active: filter === 'disabled' }]"
            @click="applyKpiFilter('disabled')"
          >
            <span>已停用</span>
            <strong :class="counts.disabled > 0 ? 'is-danger' : ''">{{ counts.disabled }}</strong>
          </button>
          <button
            type="button"
            :class="['acct-panel', 'kpi-card', { active: roleFilter === 'super_admin' }]"
            @click="applyKpiFilter('super')"
          >
            <span>超级管理员</span>
            <strong class="is-info">{{ counts.super }}</strong>
          </button>
        </div>

        <section class="acct-panel content-card">
          <div class="toolbar">
            <div class="input-box">
              <Icon name="search" :size="14" class="search-icon" />
              <input v-model="search" type="search" placeholder="搜索用户名或显示名称…" aria-label="搜索成员" />
              <button v-if="search" type="button" class="input-clear" aria-label="清空搜索" @click="search = ''">
                <Icon name="x" :size="12" />
              </button>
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

          <div v-if="loading" class="sk-table" role="status" aria-label="读取成员列表中">
            <div v-for="n in 4" :key="n" class="sk-row">
              <span class="sk-line sk-w30"></span>
              <span class="sk-line sk-w28"></span>
              <span class="sk-line sk-w14"></span>
              <span class="sk-line sk-w20"></span>
            </div>
          </div>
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
                <tr v-for="i in pagedAccounts" :key="i.id">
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
                    <span :class="['acct-badge', i.active ? 'success' : 'danger']">
                      <span class="badge-dot" aria-hidden="true"></span>
                      <span>{{ i.active ? '启用中' : '已停用' }}</span>
                    </span>
                  </td>
                  <td>
                    <div class="row-actions">
                      <button class="acct-btn acct-btn-sm" type="button" @click="openEdit(i)">编辑 / 重置密码</button>
                      <button
                        :class="['acct-btn', 'acct-btn-sm', i.active ? 'acct-btn-danger-ghost' : 'acct-btn-success-ghost']"
                        type="button"
                        @click="toggle(i)"
                      >
                        {{ i.active ? '停用' : '启用' }}
                      </button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!filtered.length">
                  <td colspan="4" class="empty-row">没有匹配当前筛选条件的成员账号。</td>
                </tr>
              </tbody>
            </table>
          </div>
          <nav v-if="filtered.length" class="inline-actions" aria-label="账号分页"><button class="button secondary" :disabled="offset === 0" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button><span>第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 每页 {{ PAGE_SIZE }} 条已读取账号</span><button class="button secondary" :disabled="offset + PAGE_SIZE >= filtered.length" @click="offset += PAGE_SIZE">下一页</button></nav>
        </section>
      </div>
    </main>

    <div v-if="modal" class="modal-backdrop" @click.self="!busy && (modal = false)">
      <form ref="dialog" class="modal" role="dialog" aria-modal="true" aria-labelledby="account-dialog-heading" @keydown="dialogKey" @submit.prevent="saveAccount">
        <div class="modal-head">
          <h2 id="account-dialog-heading">{{ editing ? '编辑账号与角色' : '新建业务账号' }}</h2>
          <button type="button" class="modal-close" aria-label="关闭弹窗" :disabled="busy" @click="modal = false">
            <Icon name="x" :size="16" />
          </button>
        </div>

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
                <input
                  id="m-password"
                  v-model="form.password"
                  :type="showModalPwd ? 'text' : 'password'"
                  :required="!editing"
                  minlength="12"
                  placeholder="输入或点击右侧生成强密码"
                />
                <button
                  v-if="form.password"
                  type="button"
                  class="pwd-toggle-btn"
                  @click="showModalPwd = !showModalPwd"
                >
                  {{ showModalPwd ? '隐藏' : '显示' }}
                </button>
              </div>
              <button class="acct-btn" type="button" @click="generatedPassword">生成强密码</button>
              <button v-if="form.password" class="acct-btn" type="button" @click="copyModalPassword">
                {{ copiedPwd ? '已复制' : '复制' }}
              </button>
            </div>
          </div>
        </div>

        <fieldset class="role-fieldset">
          <legend>角色分配（至少选 1 项）</legend>
          <label v-for="r in roles" :key="r" :class="['role-check', { 'is-checked': form.roles.includes(r) }]">
            <input v-model="form.roles" type="checkbox" :value="r" />
            <span>{{ labels[r] }}</span>
          </label>
        </fieldset>

        <div class="card-footer modal-footer">
          <button class="acct-btn" type="button" :disabled="busy" @click="modal = false">取消</button>
          <button class="acct-btn acct-btn-primary" type="submit" :disabled="busy">
            {{ busy ? '保存中…' : '保存账号变更' }}
          </button>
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
  grid-template-columns: 268px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.account-center.is-administration {
  grid-template-columns: minmax(0, 1fr);
  max-width: none;
}

.acct-panel {
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}

.acct-btn {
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
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.acct-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle, #f1f5f9);
  border-color: #94a3b8;
}
.acct-btn-primary {
  background: var(--color-primary, #2563eb);
  border-color: var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  font-weight: 600;
}
.acct-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-hover, #1d4ed8);
}
.acct-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
}
.acct-btn-danger-ghost {
  border-color: var(--color-danger-border, #fecaca);
  color: var(--color-danger, #b91c1c);
}
.acct-btn-danger-ghost:hover:not(:disabled) {
  background: var(--color-danger-bg, #fef2f2);
  border-color: #fca5a5;
}
.acct-btn-success-ghost {
  border-color: var(--color-success-border, #a7f3d0);
  color: var(--color-success, #047857);
}
.acct-btn-success-ghost:hover:not(:disabled) {
  background: var(--color-success-bg, #ecfdf5);
}
.acct-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.acct-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: var(--radius-pill, 999px);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
}
.badge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.acct-badge.info {
  background: var(--color-info-bg, #eff6ff);
  color: var(--color-primary, #2563eb);
  border-color: var(--color-info-border, #bfdbfe);
}
.acct-badge.success {
  background: var(--color-success-bg, #ecfdf5);
  color: var(--color-success, #047857);
  border-color: var(--color-success-border, #a7f3d0);
}
.acct-badge.danger {
  background: var(--color-danger-bg, #fef2f2);
  color: var(--color-danger, #b91c1c);
  border-color: var(--color-danger-border, #fecaca);
}

/* 左侧身份与导航 */
.account-sidebar {
  padding: 20px 16px 16px;
  position: sticky;
  top: 16px;
  overflow: hidden;
}
.identity-card {
  text-align: center;
  display: grid;
  gap: 5px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.avatar-circle {
  width: 64px;
  height: 64px;
  margin: 0 auto 4px;
  border-radius: 50%;
  overflow: hidden;
  display: grid;
  place-items: center;
  color: #ffffff;
  font-size: 24px;
  font-weight: 700;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.12);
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
  font-size: 15.5px;
  color: var(--color-text, #0f172a);
}
.identity-card small {
  color: var(--color-muted, #64748b);
  font-size: 12px;
  font-family: var(--font-mono);
}
.role-list {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.identity-card .role-list {
  justify-content: center;
  margin-top: 5px;
}

.account-sidebar nav {
  display: grid;
  gap: 4px;
  margin-top: 14px;
}
.nav-group-label {
  color: #94a3b8;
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
  color: var(--color-secondary, #475569);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.side-nav-btn:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}
.side-nav-btn.selected {
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
  border-color: var(--color-primary-border, #bfdbfe);
  font-weight: 600;
}
.nav-arrow {
  opacity: 0.45;
}
.side-nav-btn.selected .nav-arrow {
  opacity: 1;
}

/* 右侧主区 */
.account-main {
  min-width: 0;
  display: grid;
  gap: 16px;
}
.acct-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary, #2563eb);
}
.account-header h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text, #0f172a);
}
.account-header p {
  margin: 0;
  font-size: 13px;
  color: var(--color-muted, #64748b);
}

.acct-alert {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  border-radius: 9px;
  font-size: 13px;
  font-weight: 500;
}
.acct-alert.danger {
  background: var(--color-danger-bg, #fef2f2);
  border: 1px solid var(--color-danger-border, #fecaca);
  border-left: 4px solid #dc2626;
  color: var(--color-danger, #b91c1c);
}
.acct-alert.success {
  background: var(--color-success-bg, #ecfdf5);
  border: 1px solid var(--color-success-border, #a7f3d0);
  border-left: 4px solid #047857;
  color: var(--color-success, #047857);
}
.alert-close {
  border: 0;
  background: transparent;
  color: currentColor;
  opacity: 0.7;
  cursor: pointer;
  display: grid;
  place-items: center;
  padding: 3px;
}
.alert-close:hover { opacity: 1; }

.content-card {
  padding: 22px;
  display: grid;
  gap: 16px;
}
.card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.content-card h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: var(--color-text, #0f172a);
}

.avatar-workspace {
  display: flex;
  gap: 18px;
  align-items: center;
  padding: 16px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  border-radius: 10px;
  flex-wrap: wrap;
}
.large-avatar {
  width: 72px;
  height: 72px;
  border-radius: 50%;
  overflow: hidden;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  color: #ffffff;
  font-size: 28px;
  font-weight: 700;
}
.preset-list {
  display: flex;
  gap: 9px;
  margin: 10px 0 6px;
}
.preset-dot {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 2px solid transparent;
  cursor: pointer;
  transition: transform 140ms ease;
}
.preset-dot:hover { transform: scale(1.1); }
.preset-dot.active {
  outline: 2px solid var(--color-primary, #2563eb);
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
.field.wide,
.wide {
  grid-column: 1 / -1;
}
.field label {
  font-size: 12.5px;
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
.input-box.disabled {
  background: var(--color-surface-subtle, #f1f5f9);
  border-color: var(--color-border, rgba(15, 23, 42, 0.08));
}
.search-icon {
  color: #94a3b8;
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
  color: var(--color-text, #0f172a);
  padding: 8px 0;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box input:disabled {
  color: var(--color-muted, #64748b);
  cursor: not-allowed;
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
.pwd-toggle-btn {
  border: 0;
  background: transparent;
  color: var(--color-primary, #2563eb);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  padding: 2px 4px;
}

.pwd-checklist {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.check-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-muted, #64748b);
  font-size: 12px;
  font-weight: 500;
}
.check-pill.is-ok {
  background: var(--color-success-bg, #ecfdf5);
  color: var(--color-success, #047857);
  font-weight: 600;
}

.permissions-box {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 13px 14px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  border-radius: 10px;
}
.perm-box-title {
  width: 100%;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-secondary, #475569);
  margin-bottom: 3px;
}

.card-footer {
  grid-column: 1 / -1;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}

/* 成员管理 */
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
  text-align: left;
  padding: 14px 16px;
  display: grid;
  gap: 4px;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}
.kpi-card:hover {
  border-color: var(--color-primary-border, #bfdbfe);
  box-shadow: var(--shadow-card-hover, 0 4px 12px rgba(15, 23, 42, 0.05));
}
.kpi-card.active {
  border-color: var(--color-primary, #2563eb);
  background: #fafcff;
}
.kpi-card span {
  color: var(--color-muted, #64748b);
  font-size: 12px;
  font-weight: 500;
}
.kpi-card strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--color-text, #0f172a);
  font-variant-numeric: tabular-nums;
}
.kpi-card strong.is-success { color: var(--color-success, #047857); }
.kpi-card strong.is-danger { color: var(--color-danger, #b91c1c); }
.kpi-card strong.is-info { color: var(--color-primary, #2563eb); }

.toolbar {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) 150px 130px auto;
  gap: 10px;
  align-items: center;
}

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
  animation: acct-shimmer 1.4s infinite;
}
.sk-w14 { width: 14%; }
.sk-w20 { width: 20%; }
.sk-w28 { width: 28%; }
.sk-w30 { width: 30%; }
@keyframes acct-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.acct-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: 9px;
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
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.acct-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.08));
  vertical-align: middle;
  color: var(--color-text, #0f172a);
}
.acct-table tbody tr:last-child td {
  border-bottom: 0;
}
.acct-table tbody tr:hover td {
  background: #fafcff;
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
  color: var(--color-text, #0f172a);
}
.member-cell small {
  display: block;
  font-size: 12px;
  color: var(--color-muted, #64748b);
  font-family: var(--font-mono);
}
.row-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.empty-row {
  text-align: center;
  color: var(--color-muted, #64748b);
  padding: 24px;
}

/* 弹窗 */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(15, 23, 42, 0.48);
  backdrop-filter: blur(2px);
}
.modal {
  position: relative;
  width: min(100%, 600px);
  padding: 22px 24px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: 14px;
  box-shadow: var(--shadow-floating, 0 12px 32px rgba(15, 23, 42, 0.18));
  display: grid;
  gap: 16px;
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.modal h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: var(--color-text, #0f172a);
}
.modal-close {
  width: 30px;
  height: 30px;
  border: 0;
  background: transparent;
  color: var(--color-muted, #64748b);
  cursor: pointer;
  border-radius: 7px;
  display: grid;
  place-items: center;
}
.modal-close:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}
.password-inline {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.password-inline .input-box {
  flex: 1 1 220px;
}
.role-fieldset {
  margin: 0;
  padding: 13px 14px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: 10px;
  background: var(--color-canvas, #f8fafc);
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
}
.role-fieldset legend {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-secondary, #475569);
  padding: 0 6px;
}
.role-check {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 9px;
  border-radius: 7px;
  border: 1px solid transparent;
  font-size: 13px;
  color: var(--color-text, #0f172a);
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.role-check:hover {
  background: var(--color-surface, #ffffff);
}
.role-check.is-checked {
  background: var(--color-selected, #eff6ff);
  border-color: var(--color-primary-border, #bfdbfe);
  color: var(--color-primary, #2563eb);
  font-weight: 600;
}
.role-check input {
  accent-color: var(--color-primary, #2563eb);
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
  color: var(--color-muted, #64748b);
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
