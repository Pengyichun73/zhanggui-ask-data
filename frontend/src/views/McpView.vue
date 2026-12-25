<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref } from 'vue'
import { PlatformApi } from '../services/api'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import AppSelect from '../components/AppSelect.vue'
import Icon from '../components/Icon.vue'
import ExternalMcpPanel from '../components/mcp/ExternalMcpPanel.vue'
import { resolveBaseUrl } from '../services/analytics'
import type { McpAuditItem, McpKey, McpStatus, McpTool } from '../services/mcp'

const api = new PlatformApi(resolveBaseUrl())
const section = ref('connect')
const status = ref<McpStatus | null>(null)
const tools = ref<McpTool[]>([])
const keys = ref<McpKey[]>([])
const auditLogs = ref<McpAuditItem[]>([])
const auditNote = ref('')
const cursor = ref<string | null>(null)
const error = ref('')
const keyError = ref('')
const loading = ref(false)
const busy = ref(false)

const label = ref('')
const days = ref(30)
const scopes = ref<string[]>(['catalog.read', 'platform.self.read'])
const issuedKey = ref('')
const keyCopied = ref(false)
const acknowledged = ref(false)
const issuanceUncertain = ref(false)

const selectedTool = ref('catalog_list_categories')
const callArguments = ref('{}')
const callKey = ref('')
const callError = ref('')
const callResult = ref('')
const calling = ref(false)
const resultCopied = ref(false)

const toolQuery = ref('')
const clientKind = ref<'antigravity' | 'cursor' | 'claude' | 'codex'>('antigravity')
const copyMessage = ref('')
const endpointCopied = ref(false)

const mcpEndpointUrl = 'https://ask-mcp.takagihub.online/mcp'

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
const activeKeyCount = computed(() => keys.value.filter(item => item.active && !item.revoked_at).length)

const filteredTools = computed(() => {
  const q = toolQuery.value.trim().toLowerCase()
  if (!q) return tools.value
  return tools.value.filter(
    tool =>
      tool.name.toLowerCase().includes(q) ||
      tool.description.toLowerCase().includes(q) ||
      tool.required_scope.toLowerCase().includes(q),
  )
})

const selectedToolMeta = computed(() => tools.value.find(tool => tool.name === selectedTool.value) ?? null)

const clientTemplates: Record<'antigravity' | 'cursor' | 'claude' | 'codex', string> = {
  antigravity: JSON.stringify(
    {
      mcpServers: {
        zhanggui: {
          serverUrl: mcpEndpointUrl,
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
          url: mcpEndpointUrl,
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
          url: mcpEndpointUrl,
          headers: { Authorization: 'Bearer $ZHANGGUI_MCP_KEY' },
        },
      },
    },
    null,
    2,
  ),
  codex: `[mcp_servers.zhanggui]\nurl = "${mcpEndpointUrl}"\nbearer_token_env_var = "ZHANGGUI_MCP_KEY"`,
}

const clientFormatLabel = computed(() => (clientKind.value === 'codex' ? 'TOML · config.toml' : 'JSON · mcp.json'))
const clientTemplate = computed(() => clientTemplates[clientKind.value])

function applyScopePreset(preset: 'basic' | 'ai' | 'all') {
  if (preset === 'basic') scopes.value = ['catalog.read', 'platform.self.read']
  else if (preset === 'ai') {
    scopes.value = [
      'catalog.read',
      'platform.self.read',
      'ai.submit',
      'ai.result.read',
      'ai.knowledge.read',
      'ai.analytics.read',
      'ai.service.read',
    ]
  } else scopes.value = [...allScopeValues]
}

async function copyEndpoint() {
  try {
    await navigator.clipboard.writeText(mcpEndpointUrl)
    endpointCopied.value = true
    window.setTimeout(() => {
      endpointCopied.value = false
    }, 2000)
  } catch {
    endpointCopied.value = false
  }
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
    copyMessage.value = '已复制客户端配置模板，请将个人 Key 注入环境变量 ZHANGGUI_MCP_KEY。'
  } catch {
    copyMessage.value = '复制未完成，请手动选择下方模板。'
  }
}

async function copyResult() {
  if (!callResult.value) return
  try {
    await navigator.clipboard.writeText(callResult.value)
    resultCopied.value = true
    window.setTimeout(() => {
      resultCopied.value = false
    }, 2000)
  } catch {
    resultCopied.value = false
  }
}

function formatJsonArguments() {
  callError.value = ''
  try {
    const parsed = JSON.parse(callArguments.value)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('参数必须是 JSON 对象。')
    }
    callArguments.value = JSON.stringify(parsed, null, 2)
  } catch (value) {
    callError.value = message(value)
  }
}

function selectToolForDebug(tool: McpTool) {
  selectedTool.value = tool.name
  callArguments.value = '{}'
  callError.value = ''
  const panel = document.getElementById('mcp-console-panel')
  panel?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

let disposed = false
const controller = new AbortController()
const message = (value: unknown) => (value instanceof Error ? value.message : '请求未完成，请重新读取状态。')

async function readKeys(append = false) {
  const value = await api.getMcpKeys(append && cursor.value ? { before: cursor.value } : {}, controller.signal)
  if (disposed) return
  keys.value = append ? [...keys.value, ...value.items] : value.items
  cursor.value = value.next_cursor
  if (!append) issuanceUncertain.value = false
}

async function refresh() {
  if (loading.value || busy.value) return
  loading.value = true
  error.value = ''
  keyError.value = ''
  status.value = null
  tools.value = []
  keys.value = []
  cursor.value = null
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
      try {
        await readKeys()
      } catch (value) {
        if (!disposed) keyError.value = message(value)
      }
    }
    try {
      const audits = await api.getMcpAuditLogs(20, controller.signal)
      if (!disposed) {
        auditLogs.value = audits.items
        auditNote.value = audits.available ? '' : (audits.message ?? '审计日志暂不可读取。')
      }
    } catch {
      if (!disposed) auditNote.value = '审计日志暂不可读取。'
    }
  } catch (value) {
    if (!disposed) error.value = message(value)
  } finally {
    loading.value = false
  }
}

async function createKey() {
  if (
    busy.value ||
    loading.value ||
    issuanceUncertain.value ||
    !acknowledged.value ||
    issuedKey.value ||
    !status.value?.key_management_enabled
  ) {
    return
  }
  busy.value = true
  keyError.value = ''
  keyCopied.value = false
  try {
    const value = await api.issueMcpKey({
      label: label.value.trim(),
      scopes: scopes.value,
      valid_days: days.value,
    })
    if (disposed) return
    issuedKey.value = value.key
    label.value = ''
    acknowledged.value = false
    try {
      await readKeys()
    } catch (value) {
      keyError.value = message(value)
    }
  } catch (value) {
    if (!disposed) {
      issuanceUncertain.value = true
      acknowledged.value = false
      keyError.value = `${message(value)} 若请求已送达但回执丢失，请先刷新本人凭据列表；不会自动重试发放。`
    }
  } finally {
    busy.value = false
  }
}

async function revoke(key: McpKey) {
  if (busy.value || !window.confirm(`撤销“${key.label}”后，持有者将无法继续通过该 Key 读取。确认撤销？`)) return
  busy.value = true
  keyError.value = ''
  try {
    await api.revokeMcpKey(key.id)
    if (!disposed) {
      issuedKey.value = ''
      await readKeys()
    }
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    busy.value = false
  }
}

async function moreKeys() {
  if (busy.value || !cursor.value) return
  busy.value = true
  try {
    await readKeys(true)
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    busy.value = false
  }
}

async function callTool() {
  if (calling.value || !status.value?.console_read_enabled) return
  callError.value = ''
  callResult.value = ''
  resultCopied.value = false
  let argumentsValue: unknown
  try {
    if (new TextEncoder().encode(callArguments.value).length > 16384) {
      throw new Error('参数超过 16KiB，请缩小查询范围。')
    }
    argumentsValue = JSON.parse(callArguments.value)
    if (!argumentsValue || typeof argumentsValue !== 'object' || Array.isArray(argumentsValue)) {
      throw new Error('参数必须是 JSON 对象。')
    }
    if (!tools.value.some(tool => tool.name === selectedTool.value)) {
      throw new Error('请选择当前已登记工具。')
    }
    if (!/^zg_mcp_[A-Za-z0-9_-]{43}$/.test(callKey.value)) {
      throw new Error('请填写有效格式的本人 MCP Key（zg_mcp_...）。')
    }
  } catch (value) {
    callError.value = message(value)
    return
  }
  calling.value = true
  const key = callKey.value
  callKey.value = ''
  try {
    const value = await api.callMcpTool(
      selectedTool.value,
      argumentsValue as Record<string, unknown>,
      key,
      controller.signal,
    )
    if (!disposed) {
      callResult.value = JSON.stringify(value.result, null, 2)
      try {
        const audits = await api.getMcpAuditLogs(20, controller.signal)
        if (!disposed && audits.available) auditLogs.value = audits.items
      } catch {
        // 审计刷新失败不影响主结果展示
      }
    }
  } catch (value) {
    if (!disposed) callError.value = message(value)
  } finally {
    calling.value = false
  }
}

onMounted(refresh)
onScopeDispose(() => {
  disposed = true
  controller.abort()
  issuedKey.value = ''
  callKey.value = ''
  callResult.value = ''
})
</script>

<template>
  <section class="page-view mcp-page">
    <header class="page-heading">
      <div class="heading-main">
        <span class="mcp-eyebrow">
          <Icon name="layout-dashboard" :size="13" />
          <span>MCP 开放平台</span>
        </span>
        <h1>MCP 接入</h1>
        <p>将本站能力连接到外部 AI 客户端。直接在网页中咨询商品无需配置 MCP。</p>
      </div>
      <div class="heading-actions">
        <span :class="['mcp-badge', status?.enabled ? 'completed' : !status && !loading ? 'failed' : 'neutral']">
          <span :class="['badge-dot', { 'is-live': status?.enabled }]" aria-hidden="true"></span>
          <span>
            {{ loading ? '读取中' : !status ? '状态不可读取' : status.enabled ? 'MCP 服务已启用' : 'MCP 服务未启用' }}
          </span>
        </span>
        <button class="mcp-btn" type="button" :disabled="loading || busy" @click="refresh">
          {{ loading ? '刷新中…' : '刷新状态' }}
        </button>
      </div>
    </header>

    <div v-if="error" class="mcp-alert" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="alert-close" aria-label="关闭错误提示" @click="error = ''">
        <Icon name="x" :size="14" />
      </button>
    </div>

    <nav class="mcp-section-switch" aria-label="MCP 功能分组"><button v-for="item in [{id: 'connect', title: '快速接入与凭据'}, {id: 'tools', title: '工具与在线调试'}, {id: 'external', title: '外接 HTTP MCP'}, {id: 'audit', title: '调用审计'}]" :key="item.id" type="button" class="button secondary" :aria-pressed="section === item.id" @click="section = item.id">{{ item.title }}</button></nav>
    <p v-if="issuedKey && section !== 'connect'" role="status">有新签发的凭据尚在快速接入页展示，请确认保存后关闭。</p>
    <section v-show="section === 'connect'" class="mcp-stats-grid" aria-label="MCP 运行概览">
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">服务状态</span>
        <strong :class="['mcp-stat-value', { 'is-live-text': status?.enabled }]">
          {{ status?.enabled ? '运行中' : loading ? '检测中' : '未启用' }}
        </strong>
        <span class="mcp-stat-sub">
          SDK {{ status?.sdk_version ?? '—' }} · {{ status?.sdk_compatible ? '版本匹配' : '待核对' }}
        </span>
      </article>
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">有效 API Key</span>
        <strong class="mcp-stat-value">{{ activeKeyCount }} / 3</strong>
        <span class="mcp-stat-sub">
          {{ status?.key_management_enabled ? '支持创建与撤销' : '凭据管理未开启' }}
        </span>
      </article>
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">已开放工具</span>
        <strong class="mcp-stat-value">{{ status?.registered_tools ?? tools.length }}</strong>
        <span class="mcp-stat-sub">
          Resources {{ status?.registered_resources ?? 0 }} · Prompts {{ status?.registered_prompts ?? 0 }}
        </span>
      </article>
      <article class="mcp-panel mcp-stat-card">
        <div class="stat-top-row">
          <span class="mcp-stat-label">接入端点</span>
          <button type="button" class="mini-copy-btn" @click="copyEndpoint">
            <Icon v-if="endpointCopied" name="check" :size="12" />
            <span>{{ endpointCopied ? '已复制' : '复制' }}</span>
          </button>
        </div>
        <strong class="mcp-stat-value mcp-stat-endpoint">Streamable HTTP</strong>
        <span class="mcp-stat-sub"><code>{{ mcpEndpointUrl }}</code></span>
      </article>
    </section>

    <div v-show="section === 'connect'" class="mcp-main-grid">
      <section class="mcp-panel mcp-card" aria-labelledby="mcp-keys-heading">
        <div class="card-head">
          <div>
            <h2 id="mcp-keys-heading">个人 API 密钥管理</h2>
            <p class="mcp-card-sub">每个账号最多同时持有 3 把有效密钥；完整明文仅在创建成功时展示一次。</p>
          </div>
          <span class="mcp-badge neutral mono">{{ activeKeyCount }} / 3</span>
        </div>

        <div v-if="status && !status.key_management_enabled" class="empty-hint-box">
          <p class="muted-small">
            当前环境未开启 <code>MCP_KEY_MANAGEMENT_ENABLED</code>，请联系管理员开启后再创建密钥。
          </p>
        </div>

        <template v-else>
          <div v-if="keyError" class="mcp-alert" role="alert">
            <span>{{ keyError }}</span>
            <button type="button" class="alert-close" aria-label="关闭密钥错误提示" @click="keyError = ''">
              <Icon name="x" :size="14" />
            </button>
          </div>

          <div v-if="issuedKey" class="mcp-issued" role="status">
            <div class="mcp-issued-top">
              <strong>新密钥已创建（仅本次展示）</strong>
              <div class="inline-actions">
                <button class="mcp-btn mcp-btn-primary mcp-btn-sm" type="button" @click="copyIssuedKey">
                  <Icon v-if="keyCopied" name="check" :size="13" />
                  <span>{{ keyCopied ? '已复制' : '复制完整 Key' }}</span>
                </button>
                <button class="mcp-btn mcp-btn-sm" type="button" @click="issuedKey = ''; keyCopied = false">
                  已保存，隐藏
                </button>
              </div>
            </div>
            <code class="mcp-issued-code">{{ issuedKey }}</code>
            <p class="muted-small">
              请立即保存至客户端环境变量 <code>ZHANGGUI_MCP_KEY</code>；离开此页后无法再次查看明文。
            </p>
          </div>

          <form class="mcp-key-form" @submit.prevent="createKey">
            <div class="mcp-form-row">
              <div class="field">
                <label for="mcp-key-label">凭据名称 <span class="req">*</span></label>
                <div class="input-box">
                  <input
                    id="mcp-key-label"
                    v-model="label"
                    required
                    maxlength="80"
                    placeholder="例如：Cursor 本地开发 / Antigravity"
                    autocomplete="off"
                    :disabled="busy"
                  />
                </div>
              </div>
              <div class="field">
                <label for="mcp-key-days">有效期（天）</label>
                <div class="days-wrap">
                  <div class="input-box">
                    <input
                      id="mcp-key-days"
                      v-model.number="days"
                      required
                      type="number"
                      min="1"
                      max="90"
                      step="1"
                      :disabled="busy"
                    />
                  </div>
                  <div class="preset-pills">
                    <button type="button" :class="{ active: days === 7 }" :disabled="busy" @click="days = 7">
                      7天
                    </button>
                    <button type="button" :class="{ active: days === 30 }" :disabled="busy" @click="days = 30">
                      30天
                    </button>
                    <button type="button" :class="{ active: days === 90 }" :disabled="busy" @click="days = 90">
                      90天
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <fieldset class="scopes-box" :disabled="busy">
              <div class="scopes-head">
                <div class="scopes-title-row">
                  <strong>授权范围（最小权限原则）</strong>
                  <span class="muted-small mono">已选 {{ scopes.length }} / {{ allScopeValues.length }}</span>
                </div>
                <div class="scope-presets">
                  <button type="button" class="link-btn" @click="applyScopePreset('basic')">基础只读</button>
                  <button type="button" class="link-btn" @click="applyScopePreset('ai')">常用 AI 套件</button>
                  <button type="button" class="link-btn" @click="applyScopePreset('all')">全部只读权限</button>
                </div>
              </div>
              <div class="scope-groups">
                <div v-for="group in scopeGroups" :key="group.title">
                  <span class="scope-group-title">{{ group.title }}</span>
                  <div class="scope-list">
                    <label
                      v-for="item in group.items"
                      :key="item.value"
                      :class="['scope-chip', { 'is-checked': scopes.includes(item.value) }]"
                    >
                      <input v-model="scopes" type="checkbox" :value="item.value" />
                      <span>{{ item.label }}</span>
                    </label>
                  </div>
                </div>
              </div>
            </fieldset>

            <label class="checkbox-label ack-label">
              <input v-model="acknowledged" type="checkbox" :disabled="busy" />
              <span>我确认外部客户端将获得所选只读权限，并会妥善保管 API Key。</span>
            </label>

            <p v-if="issuanceUncertain" class="mcp-alert mcp-alert-warn" role="status">
              上次创建回执未确认，请先点击顶部“刷新状态”核对列表后再操作。
            </p>

            <div class="inline-actions">
              <button
                class="mcp-btn mcp-btn-primary"
                type="submit"
                :disabled="
                  busy ||
                  loading ||
                  issuanceUncertain ||
                  !acknowledged ||
                  !scopes.length ||
                  !label.trim() ||
                  !!issuedKey
                "
              >
                {{ busy ? '创建中…' : '创建 API Key' }}
              </button>
            </div>
          </form>

          <div class="key-list">
            <h3>已有凭据（{{ keys.length }}）</h3>
            <div v-if="!keys.length" class="empty-hint-box">
              <p class="muted-small">暂无个人 API Key，可在上方创建第一把凭据。</p>
            </div>
            <article
              v-for="key in keys"
              :key="key.id"
              :class="['key-item', { 'is-revoked': !!key.revoked_at }]"
            >
              <div class="key-meta">
                <div class="key-title-row">
                  <strong>{{ key.label }}</strong>
                  <span :class="['mcp-badge', key.revoked_at ? 'failed' : key.active ? 'completed' : 'neutral']">
                    {{ key.revoked_at ? '已撤销' : key.active ? '有效' : '已过期' }}
                  </span>
                </div>
                <p class="key-prefix">
                  <code>{{ key.key_prefix }}…</code> · 到期（UTC）：<time class="mono">{{ key.expires_at }}</time>
                </p>
                <div class="scope-tags">
                  <span v-for="scope in key.scopes" :key="scope" class="scope-tag">{{ scope }}</span>
                </div>
              </div>
              <button
                class="mcp-btn mcp-btn-sm mcp-btn-danger-outline"
                type="button"
                :disabled="busy || loading || !!key.revoked_at"
                @click="revoke(key)"
              >
                {{ key.revoked_at ? '已撤销' : '撤销' }}
              </button>
            </article>
            <button v-if="cursor" class="mcp-btn" type="button" :disabled="busy || loading" @click="moreKeys">
              加载更多凭据
            </button>
          </div>
        </template>
      </section>

      <section class="mcp-panel mcp-card" aria-labelledby="mcp-templates-heading">
        <div>
          <h2 id="mcp-templates-heading">外部客户端快速接入</h2>
          <p class="mcp-card-sub">
            选择你的 AI 客户端并复制配置，通过环境变量 <code>ZHANGGUI_MCP_KEY</code> 注入上方创建的 API Key。
          </p>
        </div>

        <div class="mode-tabs" role="group" aria-label="选择客户端类型">
          <button type="button" :class="{ active: clientKind === 'antigravity' }" @click="clientKind = 'antigravity'">
            Antigravity
          </button>
          <button type="button" :class="{ active: clientKind === 'cursor' }" @click="clientKind = 'cursor'">
            Cursor
          </button>
          <button type="button" :class="{ active: clientKind === 'claude' }" @click="clientKind = 'claude'">
            Claude Desktop
          </button>
          <button type="button" :class="{ active: clientKind === 'codex' }" @click="clientKind = 'codex'">
            Codex
          </button>
        </div>

        <div class="code-card">
          <div class="code-card-head">
            <span class="mono">{{ clientFormatLabel }}</span>
            <button class="code-copy-btn" type="button" @click="copyTemplate">复制配置</button>
          </div>
          <pre class="code-block code-block-dark">{{ clientTemplate }}</pre>
        </div>

        <p v-if="copyMessage" class="copy-feedback" role="status">
          <Icon name="check" :size="13" />
          <span>{{ copyMessage }}</span>
        </p>

        <div class="safety-box">
          <div class="safety-head">
            <Icon name="list-checks" :size="15" />
            <h3>安全边界</h3>
          </div>
          <ul>
            <li><strong>身份绑定</strong>：网页调试时，API Key 归属必须与当前登录账号一致。</li>
            <li><strong>只读隔离</strong>：不开放订单、退款、售后状态变更或知识库写入。</li>
            <li><strong>随时可撤</strong>：单把 Key 泄露可立即撤销，不影响网页登录与其它 Key。</li>
          </ul>
        </div>
      </section>
    </div>

    <div v-show="section === 'tools'" class="mcp-sections">
      <section class="mcp-panel mcp-card" aria-labelledby="mcp-tools-heading">
        <div class="card-head">
          <div>
            <h2 id="mcp-tools-heading">已注册工具目录</h2>
            <p class="mcp-card-sub">点击“填入调试”可一键载入右侧在线受控调试面板。</p>
          </div>
          <span class="mcp-badge neutral mono">{{ filteredTools.length }} / {{ tools.length }}</span>
        </div>

        <div v-if="tools.length" class="tool-search-box">
          <Icon name="search" :size="14" class="search-icon" />
          <input
            v-model="toolQuery"
            type="search"
            placeholder="按工具名、说明或权限范围筛选…"
            aria-label="筛选已注册工具"
          />
          <button
            v-if="toolQuery"
            type="button"
            class="search-clear"
            aria-label="清空工具筛选"
            @click="toolQuery = ''"
          >
            <Icon name="x" :size="13" />
          </button>
        </div>

        <WorkbenchEmptyState
          v-if="!tools.length"
          icon="file-text"
          title="暂未读取到工具定义"
          description="请点击顶部“刷新状态”重新获取后端已注册的 MCP 工具列表。"
          action-label="回到工作台"
          action-href="#/workspace"
        />
        <div v-else-if="!filteredTools.length" class="empty-hint-box">
          <p class="muted-small">未找到匹配“{{ toolQuery }}”的工具定义。</p>
        </div>
        <div v-else class="tool-list">
          <article
            v-for="tool in filteredTools"
            :key="tool.name"
            :class="['tool-item', { 'is-selected': tool.name === selectedTool }]"
          >
            <div class="tool-top">
              <div class="tool-meta">
                <h3><code>{{ tool.name }}</code></h3>
                <p>{{ tool.description }}</p>
              </div>
              <button class="mcp-btn mcp-btn-sm" type="button" @click="selectToolForDebug(tool)">
                <span>填入调试</span>
                <Icon name="chevron-right" :size="13" />
              </button>
            </div>
            <div class="tool-foot">
              <div><span class="scope-tag">{{ tool.required_scope }}</span></div>
              <details>
                <summary>查看参数 Schema</summary>
                <pre class="code-block schema-code">{{ JSON.stringify(tool.input_schema, null, 2) }}</pre>
              </details>
            </div>
          </article>
        </div>
      </section>

      <section id="mcp-console-panel" class="mcp-panel mcp-card" aria-labelledby="mcp-debug-heading">
        <div>
          <h2 id="mcp-debug-heading">在线受控调试</h2>
          <p class="mcp-card-sub">
            使用本人 API Key 直接调用已登记工具，实时校验权限与返回结构；Key 仅本次发送，不写入浏览器存储。
          </p>
        </div>
        <div v-if="!status?.console_read_enabled" class="empty-hint-box">
          <p class="muted-small">当前环境未开放控制台调用。</p>
        </div>
        <form v-else class="mcp-key-form" @submit.prevent="callTool">
          <div class="field">
            <span>目标工具</span>
            <AppSelect
              v-model="selectedTool"
              aria-label="选择目标工具"
              :disabled="calling"
              :options="tools.map(tool => ({ value: tool.name, label: tool.name }))"
            />
            <p v-if="selectedToolMeta" class="tool-selected-hint">
              <span>{{ selectedToolMeta.description }}</span>
              <span class="scope-tag">{{ selectedToolMeta.required_scope }}</span>
            </p>
          </div>
          <div class="field">
            <div class="field-label-row">
              <label for="mcp-args-input">JSON 参数</label>
              <button type="button" class="link-btn" :disabled="calling" @click="formatJsonArguments">
                格式化 JSON
              </button>
            </div>
            <div class="input-box">
              <textarea
                id="mcp-args-input"
                v-model="callArguments"
                rows="4"
                maxlength="16384"
                spellcheck="false"
                :disabled="calling"
              />
            </div>
          </div>
          <div class="field">
            <label for="mcp-call-key">本人 MCP Key <span class="req">*</span></label>
            <div class="input-box">
              <input
                id="mcp-call-key"
                v-model="callKey"
                type="password"
                placeholder="zg_mcp_..."
                autocomplete="off"
                maxlength="60"
                :disabled="calling"
              />
            </div>
          </div>
          <div class="inline-actions">
            <button class="mcp-btn mcp-btn-primary" type="submit" :disabled="calling || !callKey">
              {{ calling ? '调用中…' : '执行调用' }}
            </button>
            <button v-if="callResult" class="mcp-btn" type="button" @click="copyResult">
              <Icon v-if="resultCopied" name="check" :size="13" />
              <span>{{ resultCopied ? '已复制结果' : '复制结果' }}</span>
            </button>
            <button v-if="callResult" class="mcp-btn" type="button" @click="callResult = ''; resultCopied = false">
              清除结果
            </button>
          </div>
        </form>
        <div v-if="callError" class="mcp-alert" role="alert">
          <span>{{ callError }}</span>
          <button type="button" class="alert-close" aria-label="关闭调用错误提示" @click="callError = ''">
            <Icon name="x" :size="14" />
          </button>
        </div>
        <pre v-if="callResult" class="code-block result-block" aria-label="工具返回结果">{{ callResult }}</pre>
      </section>
    </div>

    <ExternalMcpPanel v-show="section === 'external'" />

    <section v-show="section === 'audit'" class="mcp-panel mcp-card" aria-labelledby="mcp-audit-heading">
      <div class="card-head">
        <div>
          <h2 id="mcp-audit-heading">本人 MCP 调用审计（最近 20 条）</h2>
          <p class="mcp-card-sub">记录通过外部客户端或在线控制台发起的本人工具调用。</p>
        </div>
        <span class="mcp-badge neutral mono">{{ auditLogs.length }} 条</span>
      </div>
      <div v-if="auditNote" class="empty-hint-box">
        <p class="muted-small">{{ auditNote }}</p>
      </div>
      <div v-else-if="!auditLogs.length" class="empty-hint-box">
        <p class="muted-small">暂无调用记录；通过外部客户端或上方调试面板调用工具后会在此展示。</p>
      </div>
      <div v-else class="audit-table-scroll">
        <table class="audit-table">
          <thead>
            <tr>
              <th>工具</th>
              <th>权限</th>
              <th>结果</th>
              <th>耗时</th>
              <th>时间（UTC）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in auditLogs" :key="item.id">
              <td><code>{{ item.tool_name }}</code></td>
              <td><span class="scope-tag">{{ item.scope }}</span></td>
              <td>
                <span :class="['mcp-badge', item.outcome === 'completed' ? 'completed' : 'failed']">
                  {{ item.outcome === 'completed' ? '成功' : item.error_code || item.outcome }}
                </span>
              </td>
              <td class="mono">{{ item.duration_ms }} ms</td>
              <td class="mono muted-cell"><time>{{ item.created_at }}</time></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<style scoped>
.mcp-section-switch { display: flex; flex-wrap: wrap; gap: 8px; }
.mcp-section-switch button[aria-pressed="true"] { color: var(--color-primary); border-color: var(--color-primary); background: var(--color-selected); }
.mcp-page {
  max-width: 1260px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
  min-width: 0;
}

.mcp-panel {
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}

.mcp-btn {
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
.mcp-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle, #f1f5f9);
  border-color: #94a3b8;
}
.mcp-btn-primary {
  background: var(--color-primary, #2563eb);
  border-color: var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  font-weight: 600;
}
.mcp-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-hover, #1d4ed8);
}
.mcp-btn-danger-outline:hover:not(:disabled) {
  background: var(--color-danger-bg, #fef2f2);
  border-color: var(--color-danger-border, #fecaca);
  color: var(--color-danger, #dc2626);
}
.mcp-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
}
.mcp-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.mcp-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: var(--radius-pill, 999px);
  font-size: 12px;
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
.badge-dot.is-live {
  box-shadow: 0 0 0 3px rgba(4, 120, 87, 0.18);
}
.mcp-badge.completed {
  background: var(--color-success-bg, #ecfdf5);
  color: var(--color-success, #047857);
  border-color: var(--color-success-border, #a7f3d0);
}
.mcp-badge.failed {
  background: var(--color-danger-bg, #fef2f2);
  color: #b91c1c;
  border-color: var(--color-danger-border, #fecaca);
}
.mcp-badge.neutral {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-secondary, #475569);
  border-color: var(--color-border, rgba(15, 23, 42, 0.09));
}

.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.heading-main {
  min-width: 0;
}
.mcp-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 700;
  color: var(--color-primary, #2563eb);
  letter-spacing: 0.02em;
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text, #0f172a);
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary, #475569);
}
.heading-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.mcp-alert {
  margin: 0;
  padding: 11px 14px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-danger-bg, #fef2f2);
  border: 1px solid var(--color-danger-border, #fecaca);
  border-left: 4px solid var(--color-danger, #dc2626);
  color: #b91c1c;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.mcp-alert-warn {
  background: var(--color-warning-bg, #fffbeb);
  border-color: var(--color-warning-border, #fde68a);
  border-left-color: #d97706;
  color: #92400e;
}
.alert-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: inherit;
  cursor: pointer;
  opacity: 0.7;
  flex-shrink: 0;
}
.alert-close:hover {
  opacity: 1;
  background: rgba(15, 23, 42, 0.06);
}

.mcp-stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.mcp-stat-card {
  padding: 16px 18px;
  display: grid;
  gap: 5px;
  align-content: start;
}
.stat-top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.mini-copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 5px;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.mini-copy-btn:hover {
  background: var(--color-selected, #eff6ff);
  border-color: var(--color-primary-border, #bfdbfe);
  color: var(--color-primary, #2563eb);
}
.mcp-stat-label {
  font-size: 12px;
  color: var(--color-muted, #64748b);
  font-weight: 500;
}
.mcp-stat-value {
  font-size: 21px;
  font-weight: 700;
  color: var(--color-text, #0f172a);
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
}
.mcp-stat-value.is-live-text {
  color: var(--color-success, #047857);
}
.mcp-stat-endpoint {
  font-size: 16px;
}
.mcp-stat-sub {
  font-size: 12px;
  color: var(--color-secondary, #475569);
  overflow-wrap: anywhere;
}

.mcp-page code {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 12px;
  background: var(--color-surface-subtle, #f1f5f9);
  padding: 1px 5px;
  border-radius: 4px;
  color: var(--color-text, #0f172a);
}

.mcp-main-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.mcp-sections {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.mcp-card {
  padding: 20px 22px;
  display: grid;
  gap: 16px;
  min-width: 0;
}
.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.mcp-card h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
}
.mcp-card-sub {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
}

.empty-hint-box {
  padding: 14px 16px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  border: 1px dashed var(--color-border-strong, #cbd5e1);
}

.mcp-issued {
  padding: 14px 16px;
  background: var(--color-selected, #eff6ff);
  border: 1px solid var(--color-primary-border, #bfdbfe);
  border-left: 4px solid var(--color-primary, #2563eb);
  border-radius: var(--radius-card, 8px);
  display: grid;
  gap: 10px;
}
.mcp-issued-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.mcp-issued-top strong {
  color: var(--color-primary-hover, #1d4ed8);
  font-size: 13.5px;
}
.mcp-issued-code {
  display: block;
  padding: 10px 12px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-primary-border, #bfdbfe);
  border-radius: var(--radius-chip, 6px);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 12.5px;
  overflow-wrap: anywhere;
  user-select: all;
}

.mcp-key-form {
  display: grid;
  gap: 14px;
}
.mcp-form-row {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 12px;
}
.field {
  display: grid;
  gap: 5px;
}
.field > span,
.field > label,
.field-label-row label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--color-secondary, #475569);
}
.field-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.req {
  color: var(--color-danger, #dc2626);
}

.input-box {
  display: flex;
  align-items: center;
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
.input-box input,
.input-box textarea {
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
.input-box input::placeholder {
  color: #94a3b8;
}
.input-box input:focus,
.input-box input:focus-visible,
.input-box textarea:focus,
.input-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box textarea {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 12.5px;
  resize: vertical;
  line-height: 1.5;
}

.days-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.days-wrap .input-box {
  width: 78px;
  flex-shrink: 0;
}
.preset-pills {
  display: flex;
  gap: 4px;
}
.preset-pills button {
  padding: 5px 9px;
  font-size: 12px;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-chip, 6px);
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}
.preset-pills button:hover:not(:disabled) {
  border-color: #94a3b8;
}
.preset-pills button.active {
  border-color: var(--color-primary, #2563eb);
  color: var(--color-primary, #2563eb);
  background: var(--color-selected, #eff6ff);
  font-weight: 600;
}

.scopes-box {
  margin: 0;
  padding: 13px 14px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  display: grid;
  gap: 12px;
}
.scopes-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.scopes-title-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.scopes-head strong {
  font-size: 13px;
  color: var(--color-text, #0f172a);
}
.scope-presets {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.link-btn {
  padding: 0;
  border: 0;
  background: none;
  color: var(--color-primary, #2563eb);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.link-btn:hover:not(:disabled) {
  text-decoration: underline;
}
.link-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.scope-groups {
  display: grid;
  gap: 10px;
}
.scope-group-title {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--color-muted, #64748b);
  margin-bottom: 5px;
  display: block;
}
.scope-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.scope-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  background: var(--color-surface, #ffffff);
  font-size: 12.5px;
  color: var(--color-text, #0f172a);
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.scope-chip:hover {
  border-color: var(--color-border-strong, #cbd5e1);
}
.scope-chip.is-checked {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary-hover, #1d4ed8);
}
.scope-chip input {
  accent-color: var(--color-primary, #2563eb);
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text, #0f172a);
  cursor: pointer;
}
.checkbox-label input {
  accent-color: var(--color-primary, #2563eb);
}
.ack-label span {
  color: var(--color-secondary, #475569);
}

.key-list {
  display: grid;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.key-list h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
}
.key-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
}
.key-item.is-revoked {
  opacity: 0.7;
}
.key-meta {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.key-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.key-prefix {
  margin: 0;
  font-size: 12px;
  color: var(--color-secondary, #475569);
}
.scope-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.scope-tag {
  display: inline-block;
  padding: 1px 7px;
  font-size: 11px;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-pill, 999px);
  color: var(--color-secondary, #475569);
}

.mode-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-control, 8px);
  background: var(--color-surface-subtle, #f1f5f9);
  width: fit-content;
}
.mode-tabs button {
  padding: 5px 11px;
  font-size: 12.5px;
  border: 1px solid transparent;
  border-radius: var(--radius-chip, 6px);
  background: transparent;
  color: var(--color-secondary, #475569);
  cursor: pointer;
  font-weight: 500;
  transition: background-color 140ms ease, color 140ms ease;
}
.mode-tabs button:hover:not(.active) {
  color: var(--color-text, #0f172a);
}
.mode-tabs button.active {
  background: var(--color-surface, #ffffff);
  border-color: var(--color-border, rgba(15, 23, 42, 0.09));
  color: var(--color-primary, #2563eb);
  font-weight: 600;
}

.code-card {
  border-radius: var(--radius-card, 8px);
  overflow: hidden;
  border: 1px solid #1e293b;
  background: #0f172a;
}
.code-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: #1e293b;
  color: #94a3b8;
  font-size: 11.5px;
}
.code-copy-btn {
  padding: 3px 9px;
  border-radius: 5px;
  border: 1px solid rgba(148, 163, 184, 0.3);
  background: rgba(255, 255, 255, 0.06);
  color: #e2e8f0;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease;
}
.code-copy-btn:hover {
  background: rgba(255, 255, 255, 0.14);
}
.code-block {
  margin: 0;
  padding: 12px 14px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
  overflow: auto;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 12px;
  line-height: 1.55;
  color: var(--color-text, #0f172a);
}
.code-block-dark {
  background: #0f172a;
  color: #e2e8f0;
  border: 0;
  border-radius: 0;
}
.schema-code {
  margin-top: 6px;
}
.result-block {
  max-height: 320px;
}

.copy-feedback {
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--color-success, #047857);
  font-weight: 500;
}

.safety-box {
  padding: 14px 16px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
}
.safety-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  color: var(--color-text, #0f172a);
}
.safety-box h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
}
.safety-box ul {
  margin: 0;
  padding-left: 18px;
  display: grid;
  gap: 5px;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
}

.tool-search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  height: 36px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.tool-search-box:focus-within {
  border-color: var(--color-primary, #2563eb);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.search-icon {
  color: var(--color-muted, #64748b);
  flex-shrink: 0;
}
.tool-search-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text, #0f172a);
}
.search-clear {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--color-muted, #64748b);
  cursor: pointer;
}
.search-clear:hover {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-text, #0f172a);
}

.tool-list {
  display: grid;
  gap: 10px;
  max-height: 460px;
  overflow: auto;
  padding-right: 2px;
}
.tool-item {
  padding: 12px 14px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  display: grid;
  gap: 8px;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.tool-item.is-selected {
  border-color: var(--color-primary-border, #bfdbfe);
  background: var(--color-selected, #eff6ff);
}
.tool-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}
.tool-meta {
  min-width: 0;
}
.tool-top h3 {
  margin: 0;
  font-size: 13px;
}
.tool-top p {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
}
.tool-foot {
  display: grid;
  gap: 6px;
}
.tool-foot details {
  font-size: 12px;
  color: var(--color-secondary, #475569);
}
.tool-foot summary {
  cursor: pointer;
  font-weight: 500;
}
.tool-selected-hint {
  margin: 2px 0 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--color-muted, #64748b);
}

.audit-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
}
.audit-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 620px;
  font-size: 13px;
}
.audit-table thead th {
  text-align: left;
  padding: 10px 12px;
  background: var(--color-canvas, #f8fafc);
  color: var(--color-secondary, #475569);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.audit-table tbody td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  vertical-align: middle;
  color: var(--color-text, #0f172a);
}
.audit-table tbody tr:last-child td {
  border-bottom: 0;
}
.audit-table tbody tr:hover td {
  background: var(--color-canvas, #f8fafc);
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
.mono {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.muted-cell {
  color: var(--color-muted, #64748b);
}

@media (max-width: 1020px) {
  .mcp-stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .mcp-main-grid,
  .mcp-sections {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 720px) {
  .mcp-form-row {
    grid-template-columns: 1fr;
  }
}
</style>
