<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { PlatformApi } from '../services/api'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import AppSelect from '../components/AppSelect.vue'
import { resolveBaseUrl } from '../services/analytics'
import type { McpAuditItem, McpKey, McpKeyCounts, McpStatus, McpTool } from '../services/mcp'

const api = new PlatformApi(resolveBaseUrl())
const status = ref<McpStatus | null>(null)
const tools = ref<McpTool[]>([])
const keys = ref<McpKey[]>([])
const counts = ref<McpKeyCounts>({ all: 0, active: 0, revoked: 0, expired: 0 })
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const totalPages = ref(1)
const filterStatus = ref<'all' | 'active' | 'revoked' | 'expired'>('all')
const searchKw = ref('')

const auditLogs = ref<McpAuditItem[]>([])
const auditNote = ref('')
const error = ref('')
const keyError = ref('')
const loading = ref(false)
const keysLoading = ref(false)
const busy = ref(false)

// Inline 2-step confirmations
const confirmActionId = ref('')
const showPurgeConfirm = ref(false)

// Issue Modal
const issueModalOpen = ref(false)
const label = ref('')
const days = ref(30)
const scopes = ref<string[]>(['catalog.read', 'platform.self.read'])
const issuedKey = ref('')
const keyCopied = ref(false)
const acknowledged = ref(false)
const issuanceUncertain = ref(false)

// Right rail tabs & debug
const clientKind = ref<'antigravity' | 'cursor' | 'claude' | 'codex'>('antigravity')
const copyDone = ref(false)
const auxTab = ref<'audit' | 'debug'>('audit')
const selectedTool = ref('catalog_list_categories')
const callArguments = ref('{}')
const callKey = ref('')
const callError = ref('')
const callResult = ref('')
const calling = ref(false)

let disposed = false
const controller = new AbortController()
let searchTimer: number | undefined
let copyTimer: number | undefined

const scopeGroups = [
  {
    title: '商品与个人资源',
    items: [
      { value: 'catalog.read', label: '商品目录读取' },
      { value: 'platform.self.read', label: '本人会话与任务状态' },
    ],
  },
  {
    title: 'AI 服务任务',
    items: [
      { value: 'ai.submit', label: '提交 AI 任务' },
      { value: 'ai.result.read', label: '读取 AI 结果' },
      { value: 'ai.knowledge.read', label: '商品知识问答' },
      { value: 'ai.analytics.read', label: '非金额经营问数' },
      { value: 'ai.service.read', label: '客服只读咨询' },
    ],
  },
  {
    title: '知识原件与图示',
    items: [
      { value: 'knowledge.original.read', label: '知识原件短时效句柄' },
      { value: 'knowledge.figure.read', label: '知识图示短时效链接' },
    ],
  },
] as const

const allScopeValues = scopeGroups.flatMap(group => group.items.map(item => item.value))
const cleanableCount = computed(() => counts.value.revoked + counts.value.expired)
const quotaPct = computed(() => Math.min(100, Math.round((counts.value.active / 3) * 100)))
const cleanablePct = computed(() => (counts.value.all ? Math.round((cleanableCount.value / counts.value.all) * 100) : 0))
const toolOptions = computed(() => tools.value.map(t => ({ value: t.name, label: t.name })))

const clientTemplates: Record<'antigravity' | 'cursor' | 'claude' | 'codex', string> = {
  antigravity: JSON.stringify(
    {
      mcpServers: {
        zhanggui: {
          serverUrl: 'https://ask-mcp.takagihub.online/mcp',
          headers: { Authorization: 'Bearer ${ZHANGGUI_MCP_KEY}' },
        },
      },
    },
    null,
    2,
  ),
  cursor: JSON.stringify(
    {
      mcpServers: {
        zhanggui: {
          url: 'https://ask-mcp.takagihub.online/mcp',
          headers: { Authorization: 'Bearer $ZHANGGUI_MCP_KEY' },
        },
      },
    },
    null,
    2,
  ),
  claude: JSON.stringify(
    {
      mcpServers: {
        zhanggui: {
          type: 'http',
          url: 'https://ask-mcp.takagihub.online/mcp',
          headers: { Authorization: 'Bearer $ZHANGGUI_MCP_KEY' },
        },
      },
    },
    null,
    2,
  ),
  codex: '[mcp_servers.zhanggui]\nurl = "https://ask-mcp.takagihub.online/mcp"\nbearer_token_env_var = "ZHANGGUI_MCP_KEY"',
}
const clientTemplate = computed(() => clientTemplates[clientKind.value])

const message = (value: unknown) => (value instanceof Error ? value.message : '请求未完成，请重新读取状态。')

function resolveKeyStatus(item: McpKey): 'active' | 'revoked' | 'expired' {
  if (item.status) return item.status
  if (item.revoked_at) return 'revoked'
  return item.active ? 'active' : 'expired'
}

function formatDateShort(iso: string | null | undefined): string {
  if (!iso) return '从未调用'
  return iso.slice(0, 10)
}

function applyScopePreset(preset: 'basic' | 'ai' | 'all') {
  if (preset === 'basic') scopes.value = ['catalog.read', 'platform.self.read']
  else if (preset === 'ai') {
    scopes.value = ['catalog.read', 'platform.self.read', 'ai.submit', 'ai.result.read', 'ai.knowledge.read', 'ai.analytics.read', 'ai.service.read']
  } else scopes.value = [...allScopeValues]
}

async function copyIssuedKey() {
  if (!issuedKey.value) return
  try {
    await navigator.clipboard.writeText(issuedKey.value)
    keyCopied.value = true
  } catch {
    keyCopied.value = false
  }
}

async function copyTemplate() {
  try {
    await navigator.clipboard.writeText(clientTemplate.value)
    copyDone.value = true
    window.clearTimeout(copyTimer)
    copyTimer = window.setTimeout(() => { copyDone.value = false }, 1500)
  } catch {
    copyDone.value = false
  }
}

async function readKeys() {
  if (!status.value?.key_management_enabled) return
  keysLoading.value = true
  keyError.value = ''
  try {
    const res = await api.getMcpKeys(
      {
        status: filterStatus.value,
        q: searchKw.value.trim() || undefined,
        page: page.value,
        page_size: pageSize.value,
      },
      controller.signal,
    )
    if (disposed) return
    keys.value = res.items
    total.value = res.total
    page.value = res.page
    pageSize.value = res.page_size
    totalPages.value = res.total_pages
    counts.value = res.counts
    issuanceUncertain.value = false
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    if (!disposed) keysLoading.value = false
  }
}

async function refresh() {
  if (loading.value || busy.value) return
  loading.value = true
  error.value = ''
  keyError.value = ''
  try {
    const current = await api.getMcpStatus(controller.signal)
    if (disposed) return
    status.value = current
    const catalog = await api.getMcpTools(controller.signal)
    if (disposed) return
    tools.value = catalog.items
    if (catalog.items.length && !catalog.items.some(item => item.name === selectedTool.value)) {
      selectedTool.value = catalog.items[0].name
    }
    if (current.key_management_enabled) {
      await readKeys()
    }
    try {
      const logs = await api.getMcpAuditLogs(20, controller.signal)
      if (!disposed) {
        auditLogs.value = logs.items
        auditNote.value = logs.available ? '' : (logs.message ?? '')
      }
    } catch {
      if (!disposed) auditNote.value = '审计日志暂不可读取。'
    }
  } catch (value) {
    if (!disposed) error.value = message(value)
  } finally {
    if (!disposed) loading.value = false
  }
}

function setStatusFilter(next: 'all' | 'active' | 'revoked' | 'expired') {
  if (filterStatus.value === next) return
  filterStatus.value = next
  page.value = 1
  confirmActionId.value = ''
  void readKeys()
}

function goPage(next: number) {
  if (next < 1 || next > totalPages.value || next === page.value) return
  page.value = next
  confirmActionId.value = ''
  void readKeys()
}

function onPageSizeChange(event: Event) {
  const val = Number((event.target as HTMLSelectElement).value)
  if (!Number.isSafeInteger(val) || val < 1) return
  pageSize.value = val
  page.value = 1
  void readKeys()
}

watch(searchKw, () => {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    page.value = 1
    void readKeys()
  }, 250)
})

function openIssueModal() {
  issuedKey.value = ''
  keyCopied.value = false
  acknowledged.value = false
  issuanceUncertain.value = false
  keyError.value = ''
  issueModalOpen.value = true
}

function closeIssueModal() {
  issueModalOpen.value = false
  if (issuedKey.value) {
    issuedKey.value = ''
    page.value = 1
    void readKeys()
  }
}

async function submitIssue() {
  if (busy.value || !label.value.trim() || !scopes.value.length || !acknowledged.value) return
  busy.value = true
  keyError.value = ''
  issuanceUncertain.value = false
  try {
    const res = await api.issueMcpKey({
      label: label.value.trim(),
      scopes: [...scopes.value],
      valid_days: Number(days.value) || 30,
    })
    if (disposed) return
    issuedKey.value = res.key
    keyCopied.value = false
    label.value = ''
    page.value = 1
    await readKeys()
  } catch (value) {
    if (!disposed) {
      keyError.value = message(value)
      issuanceUncertain.value = true
    }
  } finally {
    if (!disposed) busy.value = false
  }
}

async function confirmRevoke(id: string) {
  if (busy.value) return
  busy.value = true
  keyError.value = ''
  try {
    await api.revokeMcpKey(id)
    confirmActionId.value = ''
    await readKeys()
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    if (!disposed) busy.value = false
  }
}

async function confirmDelete(id: string) {
  if (busy.value) return
  busy.value = true
  keyError.value = ''
  try {
    await api.deleteMcpKey(id)
    confirmActionId.value = ''
    if (keys.value.length === 1 && page.value > 1) {
      page.value -= 1
    }
    await readKeys()
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    if (!disposed) busy.value = false
  }
}

async function confirmPurgeInactive() {
  if (busy.value) return
  busy.value = true
  keyError.value = ''
  try {
    await api.purgeRevokedMcpKeys(true)
    showPurgeConfirm.value = false
    page.value = 1
    await readKeys()
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    if (!disposed) busy.value = false
  }
}

async function runDebugCall() {
  if (calling.value || !selectedTool.value || !callKey.value.trim()) return
  callError.value = ''
  callResult.value = ''
  let parsed: Record<string, unknown> = {}
  try {
    parsed = callArguments.value.trim() ? JSON.parse(callArguments.value) : {}
  } catch {
    callError.value = '参数必须是合法 JSON 对象。'
    return
  }
  calling.value = true
  try {
    const res = await api.callMcpTool(selectedTool.value, parsed, callKey.value.trim(), controller.signal)
    if (!disposed) callResult.value = JSON.stringify(res.result, null, 2)
  } catch (value) {
    if (!disposed) callError.value = message(value)
  } finally {
    if (!disposed) calling.value = false
  }
}

onMounted(() => void refresh())
onScopeDispose(() => {
  disposed = true
  window.clearTimeout(searchTimer)
  window.clearTimeout(copyTimer)
  controller.abort()
})
</script>

<template>
  <main class="mcp-page">
    <header class="view-header">
      <div>
        <span class="mcp-eyebrow">MCP STREAMABLE HTTP · CREDENTIAL GOVERNANCE</span>
        <h1>MCP 接入与凭据管理</h1>
        <p class="view-subtitle">管理个人只读 API Key、客户端接入配置与工具调试；已撤销/已过期凭据支持单独或一键清理，不再无限堆积</p>
      </div>
      <div class="inline-actions">
        <button type="button" class="mcp-btn" :disabled="loading" @click="refresh">
          <span v-if="loading" class="spinner" aria-hidden="true"></span>
          <span>{{ loading ? '同步中…' : '刷新状态' }}</span>
        </button>
        <button
          v-if="status?.key_management_enabled"
          type="button"
          class="mcp-btn mcp-btn-primary"
          @click="openIssueModal"
        >
          + 签发新凭据
        </button>
      </div>
    </header>

    <WorkbenchEmptyState
      v-if="error"
      title="MCP 状态暂不可读取"
      :description="error"
      action-label="重新读取"
      @action="refresh"
    />

    <template v-else>
      <!-- 4-Card KPI Strip -->
      <section class="kpi-grid" aria-label="MCP 运行与凭据配额概览">
        <article class="mcp-panel kpi-card">
          <div class="kpi-top">
            <span>有效凭据配额</span>
            <span class="mcp-badge info mono">{{ counts.active }} / 3</span>
          </div>
          <div class="kpi-val">{{ counts.active }} 把生效中</div>
          <div class="progress-track"><div class="progress-fill" :style="{ width: `${quotaPct}%` }"></div></div>
        </article>

        <article class="mcp-panel kpi-card">
          <div class="kpi-top">
            <span>可清理失效凭据</span>
            <span class="mcp-badge warning">已撤销 / 已过期</span>
          </div>
          <div class="kpi-val">{{ cleanableCount }} 把</div>
          <div class="progress-track"><div class="progress-fill is-amber" :style="{ width: `${cleanablePct}%` }"></div></div>
        </article>

        <article class="mcp-panel kpi-card">
          <div class="kpi-top">
            <span>已注册 MCP 工具</span>
            <span class="mcp-badge success">Streamable HTTP</span>
          </div>
          <div class="kpi-val">{{ status?.registered_tools ?? tools.length }} 个工具</div>
          <span class="muted-small">含目录查询、知识库溯源与受控问数</span>
        </article>

        <article class="mcp-panel kpi-card">
          <div class="kpi-top">
            <span>服务运行状态</span>
            <span :class="['mcp-badge', status?.enabled ? 'success' : 'warning']">{{ status?.enabled ? '就绪' : '未启用' }}</span>
          </div>
          <div class="kpi-val kpi-val-sm">
            SDK {{ status?.sdk_version ? `v${status.sdk_version}` : '—' }} · {{ status?.enabled ? '已连接' : '待启用' }}
          </div>
          <span class="muted-small">删除失效凭据不影响历史审计留痕</span>
        </article>
      </section>

      <!-- Main 2-Column Split -->
      <section class="mcp-split">
        <!-- LEFT: Paginated Credentials Manager -->
        <section class="mcp-panel cred-panel" aria-label="个人凭据列表与分页治理">
          <template v-if="status && !status.key_management_enabled">
            <div class="empty-pad">
              <WorkbenchEmptyState
                title="个人凭据管理尚未开放"
                description="请联系管理员在服务端开启 MCP_KEY_MANAGEMENT_ENABLED 后重试。"
              />
            </div>
          </template>
          <template v-else>
            <div class="cred-toolbar">
              <div class="seg-tabs" role="tablist" aria-label="按状态筛选凭据">
                <button type="button" :class="['seg-tab', { 'is-active': filterStatus === 'all' }]" @click="setStatusFilter('all')">
                  全部 ({{ counts.all }})
                </button>
                <button type="button" :class="['seg-tab', { 'is-active': filterStatus === 'active' }]" @click="setStatusFilter('active')">
                  生效中 ({{ counts.active }})
                </button>
                <button type="button" :class="['seg-tab', { 'is-active': filterStatus === 'revoked' }]" @click="setStatusFilter('revoked')">
                  已撤销 ({{ counts.revoked }})
                </button>
                <button type="button" :class="['seg-tab', { 'is-active': filterStatus === 'expired' }]" @click="setStatusFilter('expired')">
                  已过期 ({{ counts.expired }})
                </button>
              </div>
              <div class="cred-toolbar-right">
                <div class="input-box search-box">
                  <input v-model="searchKw" type="text" maxlength="80" placeholder="搜索凭据名称或前缀…" autocomplete="off" />
                </div>
                <button
                  type="button"
                  class="mcp-btn mcp-btn-sm mcp-btn-danger"
                  :disabled="cleanableCount === 0 || busy"
                  @click="showPurgeConfirm = true"
                >
                  一键清理失效 ({{ cleanableCount }})
                </button>
              </div>
            </div>

            <div v-if="showPurgeConfirm" class="cred-subbar" role="alert">
              <span class="purge-warn">确认永久删除全部已撤销与已过期凭据？历史审计日志将保留，生效中凭据不受影响。</span>
              <div class="inline-actions">
                <button type="button" class="mcp-btn mcp-btn-sm mcp-btn-danger" :disabled="busy" @click="confirmPurgeInactive">
                  <span v-if="busy" class="spinner" aria-hidden="true"></span>
                  <span>确认永久清理</span>
                </button>
                <button type="button" class="mcp-btn mcp-btn-sm" :disabled="busy" @click="showPurgeConfirm = false">取消</button>
              </div>
            </div>

            <p v-if="keyError" class="inline-error" role="alert">{{ keyError }}</p>

            <div class="cred-table-wrap">
              <table class="cred-table">
                <thead>
                  <tr>
                    <th>凭据名称 / 前缀</th>
                    <th>状态</th>
                    <th>授权范围</th>
                    <th>有效期 / 最近调用</th>
                    <th style="text-align: right;">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="keysLoading">
                    <td colspan="5" class="table-empty">正在读取凭据列表…</td>
                  </tr>
                  <tr v-else-if="!keys.length">
                    <td colspan="5" class="table-empty">当前筛选条件下暂无凭据记录。</td>
                  </tr>
                  <tr v-for="item in keys" v-else :key="item.id" :class="{ 'is-inactive': resolveKeyStatus(item) !== 'active' }">
                    <td>
                      <strong class="key-label">{{ item.label }}</strong>
                      <span class="mono muted-small">{{ item.key_prefix }}…</span>
                    </td>
                    <td>
                      <span v-if="resolveKeyStatus(item) === 'active'" class="mcp-badge success">生效中</span>
                      <span v-else-if="resolveKeyStatus(item) === 'revoked'" class="mcp-badge danger">已撤销</span>
                      <span v-else class="mcp-badge warning">已过期</span>
                    </td>
                    <td>
                      <div class="scope-chips">
                        <span v-for="s in item.scopes.slice(0, 2)" :key="s" class="scope-chip">{{ s }}</span>
                        <span v-if="item.scopes.length > 2" class="scope-chip">+{{ item.scopes.length - 2 }}</span>
                      </div>
                    </td>
                    <td>
                      <div class="mono date-main">到期 {{ formatDateShort(item.expires_at) }}</div>
                      <div class="muted-small">最近：{{ formatDateShort(item.last_used_at) }}</div>
                    </td>
                    <td style="text-align: right;">
                      <template v-if="resolveKeyStatus(item) === 'active'">
                        <button
                          v-if="confirmActionId === `rev:${item.id}`"
                          type="button"
                          class="mcp-btn mcp-btn-sm mcp-btn-danger"
                          :disabled="busy"
                          @click="confirmRevoke(item.id)"
                        >
                          确认撤销
                        </button>
                        <button
                          v-else
                          type="button"
                          class="mcp-btn mcp-btn-sm"
                          :disabled="busy"
                          @click="confirmActionId = `rev:${item.id}`"
                        >
                          撤销
                        </button>
                      </template>
                      <template v-else>
                        <button
                          v-if="confirmActionId === `del:${item.id}`"
                          type="button"
                          class="mcp-btn mcp-btn-sm mcp-btn-danger"
                          :disabled="busy"
                          @click="confirmDelete(item.id)"
                        >
                          确认彻底删除
                        </button>
                        <button
                          v-else
                          type="button"
                          class="mcp-btn mcp-btn-sm mcp-btn-danger"
                          :disabled="busy"
                          @click="confirmActionId = `del:${item.id}`"
                        >
                          彻底删除
                        </button>
                      </template>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="pager-bar">
              <span>共 {{ total }} 条 · 当前第 {{ page }} / {{ totalPages }} 页</span>
              <div class="pager-right">
                <label class="page-size-label">
                  <span>每页</span>
                  <select :value="pageSize" @change="onPageSizeChange">
                    <option :value="10">10 条</option>
                    <option :value="20">20 条</option>
                    <option :value="50">50 条</option>
                  </select>
                </label>
                <div class="pager-nums">
                  <button type="button" class="mcp-btn mcp-btn-sm" :disabled="page <= 1 || keysLoading" @click="goPage(page - 1)">上一页</button>
                  <button
                    v-for="p in totalPages"
                    :key="p"
                    type="button"
                    :class="['page-num', { 'is-current': p === page }]"
                    :disabled="keysLoading"
                    @click="goPage(p)"
                  >
                    {{ p }}
                  </button>
                  <button type="button" class="mcp-btn mcp-btn-sm" :disabled="page >= totalPages || keysLoading" @click="goPage(page + 1)">下一页</button>
                </div>
              </div>
            </div>
          </template>
        </section>

        <!-- RIGHT: Client Config + Audit/Debug Dual Tab -->
        <aside class="side-stack">
          <section class="mcp-panel side-card">
            <div class="side-card-head">
              <h2>客户端快速接入</h2>
              <button type="button" :class="['mcp-btn', 'mcp-btn-sm', { 'mcp-btn-success': copyDone }]" @click="copyTemplate">
                {{ copyDone ? '已复制 ✓' : '复制配置' }}
              </button>
            </div>
            <div class="seg-tabs">
              <button type="button" :class="['seg-tab', { 'is-active': clientKind === 'antigravity' }]" @click="clientKind = 'antigravity'">Antigravity</button>
              <button type="button" :class="['seg-tab', { 'is-active': clientKind === 'cursor' }]" @click="clientKind = 'cursor'">Cursor</button>
              <button type="button" :class="['seg-tab', { 'is-active': clientKind === 'claude' }]" @click="clientKind = 'claude'">Claude</button>
              <button type="button" :class="['seg-tab', { 'is-active': clientKind === 'codex' }]" @click="clientKind = 'codex'">Codex</button>
            </div>
            <pre class="code-box">{{ clientTemplate }}</pre>
          </section>

          <section id="mcp-console-panel" class="mcp-panel side-card">
            <div class="side-card-head">
              <div class="seg-tabs">
                <button type="button" :class="['seg-tab', { 'is-active': auxTab === 'audit' }]" @click="auxTab = 'audit'">
                  最近审计 ({{ auditLogs.length }})
                </button>
                <button type="button" :class="['seg-tab', { 'is-active': auxTab === 'debug' }]" @click="auxTab = 'debug'">
                  在线调试
                </button>
              </div>
              <span class="mcp-badge">只读隔离</span>
            </div>

            <div v-if="auxTab === 'audit'" class="audit-list">
              <p v-if="auditNote" class="muted-small">{{ auditNote }}</p>
              <p v-else-if="!auditLogs.length" class="muted-small">暂无调用审计记录。</p>
              <div v-for="log in auditLogs.slice(0, 8)" :key="log.id" class="audit-item">
                <div>
                  <strong class="mono">{{ log.tool_name }}</strong>
                  <div class="muted-small">{{ log.scope }} · {{ log.duration_ms }}ms</div>
                </div>
                <span :class="['mcp-badge', log.outcome === 'success' ? 'success' : 'danger']">{{ log.outcome }}</span>
              </div>
            </div>

            <div v-else class="debug-panel">
              <template v-if="!status?.console_read_enabled">
                <p class="muted-small">在线受控调试未开放。</p>
              </template>
              <template v-else>
                <AppSelect v-model="selectedTool" :options="toolOptions" aria-label="选择调试工具" />
                <div class="input-box">
                  <input v-model="callKey" type="password" placeholder="粘贴个人 API Key (zg_mcp_...)" autocomplete="off" />
                </div>
                <div class="input-box">
                  <input v-model="callArguments" class="mono" type="text" placeholder='JSON 参数，如 {"limit": 5}' />
                </div>
                <button
                  type="button"
                  class="mcp-btn mcp-btn-primary mcp-btn-sm"
                  :disabled="calling || !callKey.trim()"
                  @click="runDebugCall"
                >
                  <span v-if="calling" class="spinner" aria-hidden="true"></span>
                  <span>{{ calling ? '调用中…' : '执行只读调试调用' }}</span>
                </button>
                <p v-if="callError" class="inline-error" role="alert">{{ callError }}</p>
                <pre v-if="callResult" class="code-box debug-result">{{ callResult }}</pre>
              </template>
            </div>
          </section>
        </aside>
      </section>
    </template>

    <!-- Issue New Credential Modal -->
    <div v-if="issueModalOpen" class="modal-backdrop" @click.self="closeIssueModal">
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="issue-modal-title">
        <div class="side-card-head">
          <h2 id="issue-modal-title">签发新的个人 MCP 凭据</h2>
          <button type="button" class="mcp-btn mcp-btn-sm" @click="closeIssueModal">关闭</button>
        </div>

        <div v-if="issuedKey" class="issued-secret-box">
          <strong>凭据已签发（仅展示一次，请立即复制保存）：</strong>
          <code class="mono secret-code">{{ issuedKey }}</code>
          <div class="inline-actions">
            <button type="button" :class="['mcp-btn', 'mcp-btn-sm', { 'mcp-btn-success': keyCopied }]" @click="copyIssuedKey">
              {{ keyCopied ? '已复制完整 Key ✓' : '复制完整 Key' }}
            </button>
            <button type="button" class="mcp-btn mcp-btn-sm" @click="closeIssueModal">已保存，关闭</button>
          </div>
        </div>

        <form v-else class="issue-form" @submit.prevent="submitIssue">
          <div class="field">
            <label for="mcp-key-label">凭据名称（1–80 字）</label>
            <div class="input-box">
              <input id="mcp-key-label" v-model="label" type="text" maxlength="80" required placeholder="例如：Antigravity 本地开发机" />
            </div>
          </div>

          <div class="field">
            <label for="mcp-key-days">有效期（1–90 天）</label>
            <div class="days-row">
              <div class="input-box" style="width: 110px;">
                <input id="mcp-key-days" v-model.number="days" type="number" min="1" max="90" required />
              </div>
              <button type="button" class="mcp-btn mcp-btn-sm" @click="days = 7">7 天</button>
              <button type="button" class="mcp-btn mcp-btn-sm" @click="days = 30">30 天</button>
              <button type="button" class="mcp-btn mcp-btn-sm" @click="days = 90">90 天</button>
            </div>
          </div>

          <div class="field">
            <div class="side-card-head">
              <label>只读权限范围（最小权限原则）</label>
              <div class="inline-actions">
                <button type="button" class="mcp-btn mcp-btn-sm" @click="applyScopePreset('basic')">基础只读</button>
                <button type="button" class="mcp-btn mcp-btn-sm" @click="applyScopePreset('ai')">常用 AI</button>
                <button type="button" class="mcp-btn mcp-btn-sm" @click="applyScopePreset('all')">全部</button>
              </div>
            </div>
            <div v-for="group in scopeGroups" :key="group.title" class="scope-group">
              <span class="scope-group-title">{{ group.title }}</span>
              <div class="scope-check-grid">
                <label v-for="item in group.items" :key="item.value" class="scope-check">
                  <input v-model="scopes" type="checkbox" :value="item.value" />
                  <span>{{ item.label }}</span>
                </label>
              </div>
            </div>
          </div>

          <label class="ack-row">
            <input v-model="acknowledged" type="checkbox" />
            <span>我已知悉：明文凭据仅展示一次，丢失需撤销后重新签发。</span>
          </label>

          <p v-if="issuanceUncertain" class="inline-error" role="alert">签发请求未收到确认回执，请先关闭弹窗刷新列表核对，切勿盲目重复提交。</p>
          <p v-else-if="keyError" class="inline-error" role="alert">{{ keyError }}</p>

          <div class="modal-foot">
            <button type="button" class="mcp-btn" @click="closeIssueModal">取消</button>
            <button
              type="submit"
              class="mcp-btn mcp-btn-primary"
              :disabled="busy || !label.trim() || !scopes.length || !acknowledged"
            >
              <span v-if="busy" class="spinner" aria-hidden="true"></span>
              <span>{{ busy ? '签发中…' : '确认签发' }}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  </main>
</template>

<style scoped>
.mcp-page {
  max-width: 1360px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 18px;
}

.view-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.mcp-eyebrow {
  display: inline-flex;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #2563eb;
  margin-bottom: 4px;
}
.view-header h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.view-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: #475569;
}
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.mcp-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.muted-small {
  font-size: 11.5px;
  color: #64748b;
}

.mcp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, transform 90ms ease;
}
.mcp-btn:hover:not(:disabled) { background: #f8fafc; border-color: #94a3b8; }
.mcp-btn:active:not(:disabled) { transform: scale(0.98); }
.mcp-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.mcp-btn-primary { background: #2563eb; border-color: #2563eb; color: #ffffff; font-weight: 600; }
.mcp-btn-primary:hover:not(:disabled) { background: #1d4ed8; border-color: #1d4ed8; }
.mcp-btn-success { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; font-weight: 600; }
.mcp-btn-danger { background: #fef2f2; border-color: #fecaca; color: #b91c1c; font-weight: 600; }
.mcp-btn-danger:hover:not(:disabled) { background: #fee2e2; border-color: #fca5a5; }
.mcp-btn-sm { height: 28px; padding: 0 10px; font-size: 12px; }

.mcp-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.mcp-badge.success { background: #f0fdf4; color: #15803d; border-color: #bbf7d0; }
.mcp-badge.info { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.mcp-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.mcp-badge.danger { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 10px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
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
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.progress-track { height: 5px; border-radius: 999px; background: #f1f5f9; overflow: hidden; }
.progress-fill { height: 100%; border-radius: 999px; background: #2563eb; transition: width 320ms cubic-bezier(0.16, 1, 0.3, 1); }
.progress-fill.is-amber { background: #d97706; }

/* 4-Card KPI Strip */
.kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.kpi-card { padding: 14px 16px; display: grid; gap: 6px; }
.kpi-top { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: #64748b; font-weight: 500; }
.kpi-val { font-size: 22px; font-weight: 700; color: #0f172a; font-variant-numeric: tabular-nums; line-height: 1.2; }
.kpi-val-sm { font-size: 17px; }

/* 2-Column Split */
.mcp-split {
  display: grid;
  grid-template-columns: minmax(0, 1.58fr) minmax(340px, 0.92fr);
  gap: 16px;
  align-items: start;
}

.cred-panel { overflow: hidden; display: grid; }
.empty-pad { padding: 28px; }
.cred-toolbar {
  padding: 14px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.cred-toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.search-box { width: 210px; }

.seg-tabs {
  display: inline-flex;
  gap: 3px;
  padding: 3px;
  border-radius: 8px;
  background: #f1f5f9;
}
.seg-tab {
  height: 28px;
  padding: 0 11px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #475569;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: all 140ms ease;
}
.seg-tab.is-active {
  background: #ffffff;
  color: #1d4ed8;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.cred-subbar {
  padding: 10px 16px;
  background: #fef2f2;
  border-bottom: 1px solid #fecaca;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.purge-warn { font-size: 12.5px; color: #b91c1c; font-weight: 600; }

.inline-error {
  margin: 0;
  padding: 10px 16px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 12.5px;
  border-bottom: 1px solid #fecaca;
}

.cred-table-wrap { overflow-x: auto; }
.cred-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.cred-table thead th {
  text-align: left;
  padding: 10px 14px;
  font-size: 11.5px;
  font-weight: 600;
  color: #64748b;
  background: #ffffff;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  white-space: nowrap;
}
.cred-table tbody td {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  vertical-align: middle;
}
.cred-table tbody tr:last-child td { border-bottom: 0; }
.cred-table tbody tr:hover td { background: #f8fafc; }
.cred-table tbody tr.is-inactive td { opacity: 0.82; }
.table-empty { text-align: center; padding: 34px; color: #64748b; }
.key-label { display: block; font-size: 13px; color: #0f172a; }
.date-main { font-size: 12px; color: #0f172a; }

.scope-chips { display: flex; flex-wrap: wrap; gap: 4px; max-width: 240px; }
.scope-chip {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #f1f5f9;
  color: #475569;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

.pager-bar {
  padding: 11px 16px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12.5px;
  color: #475569;
}
.pager-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.page-size-label { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; }
.page-size-label select {
  height: 28px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 0 6px;
  background: #ffffff;
  font-size: 12px;
  color: #0f172a;
}
.pager-nums { display: inline-flex; align-items: center; gap: 4px; }
.page-num {
  min-width: 28px;
  height: 28px;
  padding: 0 7px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.page-num.is-current { background: #2563eb; border-color: #2563eb; color: #ffffff; }

/* Right Rail */
.side-stack { display: grid; gap: 16px; }
.side-card { padding: 16px 18px; display: grid; gap: 12px; }
.side-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.side-card h2 { margin: 0; font-size: 14.5px; font-weight: 700; color: #0f172a; }

.code-box {
  margin: 0;
  padding: 12px;
  border-radius: 8px;
  background: #0f172a;
  color: #e2e8f0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.55;
  overflow-x: auto;
}
.debug-result { max-height: 150px; }

.audit-list, .debug-panel { display: grid; gap: 8px; }
.audit-item {
  padding: 9px 11px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}

/* Modal */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 120;
  background: rgba(15, 23, 42, 0.36);
  display: grid;
  place-items: center;
  padding: 16px;
}
.modal-card {
  width: min(560px, 100%);
  max-height: 90vh;
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  box-shadow: 0 12px 28px -6px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.06);
  padding: 20px 22px;
  display: grid;
  gap: 14px;
}
.modal-card h2 { margin: 0; font-size: 16px; color: #0f172a; }

.issue-form { display: grid; gap: 12px; }
.field { display: grid; gap: 6px; }
.field > label { font-size: 12px; font-weight: 600; color: #475569; }
.days-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.scope-group { display: grid; gap: 5px; }
.scope-group-title { font-size: 11.5px; font-weight: 600; color: #64748b; }
.scope-check-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.scope-check {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 7px 9px;
  border-radius: 6px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  font-size: 12px;
  cursor: pointer;
}
.scope-check input, .ack-row input { accent-color: #2563eb; }
.ack-row { display: flex; align-items: center; gap: 8px; font-size: 12px; color: #475569; cursor: pointer; }
.modal-foot { display: flex; justify-content: flex-end; gap: 8px; padding-top: 4px; }

.issued-secret-box {
  padding: 12px 14px;
  border-radius: 8px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  display: grid;
  gap: 8px;
  color: #15803d;
  font-size: 12.5px;
}
.secret-code { font-size: 12px; word-break: break-all; color: #0f172a; background: #ffffff; padding: 8px; border-radius: 6px; border: 1px solid #bbf7d0; }

@keyframes spin { to { transform: rotate(360deg); } }
.spinner {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.7s linear infinite;
  display: inline-block;
}

@media (max-width: 1080px) {
  .mcp-split { grid-template-columns: 1fr; }
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .kpi-grid, .scope-check-grid { grid-template-columns: 1fr; }
  .search-box { width: 100%; }
}
</style>
