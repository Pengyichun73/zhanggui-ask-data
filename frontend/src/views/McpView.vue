<script setup lang="ts">
import { computed, onMounted, onScopeDispose, ref } from 'vue'
import { PlatformApi } from '../services/api'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import AppSelect from '../components/AppSelect.vue'
import { resolveBaseUrl } from '../services/analytics'
import type { McpAuditItem, McpKey, McpStatus, McpTool } from '../services/mcp'

const api = new PlatformApi(resolveBaseUrl())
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

const clientKind = ref<'antigravity' | 'cursor' | 'claude' | 'codex'>('antigravity')
const copyMessage = ref('')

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

function applyScopePreset(preset: 'basic' | 'ai' | 'all') {
  if (preset === 'basic') scopes.value = ['catalog.read', 'platform.self.read']
  else if (preset === 'ai') scopes.value = ['catalog.read', 'platform.self.read', 'ai.submit', 'ai.result.read', 'ai.knowledge.read', 'ai.analytics.read', 'ai.service.read']
  else scopes.value = [...allScopeValues]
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
  const value = await api.getMcpKeys(append ? cursor.value ?? undefined : undefined, controller.signal)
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
  if (busy.value || loading.value || issuanceUncertain.value || !acknowledged.value || issuedKey.value || !status.value?.key_management_enabled) return
  busy.value = true
  keyError.value = ''
  keyCopied.value = false
  try {
    const value = await api.issueMcpKey({ label: label.value.trim(), scopes: scopes.value, valid_days: days.value })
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
  let argumentsValue: unknown
  try {
    if (new TextEncoder().encode(callArguments.value).length > 16384) throw new Error('参数超过 16KiB，请缩小查询范围。')
    argumentsValue = JSON.parse(callArguments.value)
    if (!argumentsValue || typeof argumentsValue !== 'object' || Array.isArray(argumentsValue)) throw new Error('参数必须是 JSON 对象。')
    if (!tools.value.some(tool => tool.name === selectedTool.value)) throw new Error('请选择当前已登记工具。')
    if (!/^zg_mcp_[A-Za-z0-9_-]{43}$/.test(callKey.value)) throw new Error('请填写有效格式的本人 MCP Key（zg_mcp_...）。')
  } catch (value) {
    callError.value = message(value)
    return
  }
  calling.value = true
  const key = callKey.value
  callKey.value = ''
  try {
    const value = await api.callMcpTool(selectedTool.value, argumentsValue as Record<string, unknown>, key, controller.signal)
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
    <div class="page-heading">
      <div>
        <span class="eyebrow plain">MCP 开放平台</span>
        <h1>MCP 服务与凭据控制台</h1>
        <p>签发与管理个人 MCP API Key，接入外部 AI 客户端并在线调试受控业务工具。</p>
      </div>
      <div class="mcp-heading-actions">
        <span :class="['badge', status?.enabled ? 'completed' : '']">
          {{ loading ? '读取中' : !status ? '状态不可读取' : status.enabled ? 'MCP 服务已启用' : 'MCP 服务未启用' }}
        </span>
        <button class="button secondary" type="button" :disabled="loading || busy" @click="refresh">刷新状态</button>
      </div>
    </div>

    <p v-if="error" class="mcp-alert" role="alert">{{ error }}</p>

    <section class="mcp-stats-grid" aria-label="MCP 运行概览">
      <article class="panel mcp-stat-card">
        <span class="mcp-stat-label">服务状态</span>
        <strong class="mcp-stat-value">{{ status?.enabled ? '运行中' : loading ? '检测中' : '未启用' }}</strong>
        <span class="mcp-stat-sub">SDK {{ status?.sdk_version ?? '—' }} · {{ status?.sdk_compatible ? '版本匹配' : '待核对' }}</span>
      </article>
      <article class="panel mcp-stat-card">
        <span class="mcp-stat-label">有效 API Key</span>
        <strong class="mcp-stat-value">{{ activeKeyCount }} / 3</strong>
        <span class="mcp-stat-sub">{{ status?.key_management_enabled ? '支持创建与撤销' : '凭据管理未开启' }}</span>
      </article>
      <article class="panel mcp-stat-card">
        <span class="mcp-stat-label">已开放工具</span>
        <strong class="mcp-stat-value">{{ status?.registered_tools ?? tools.length }}</strong>
        <span class="mcp-stat-sub">Resources {{ status?.registered_resources ?? 0 }} · Prompts {{ status?.registered_prompts ?? 0 }}</span>
      </article>
      <article class="panel mcp-stat-card">
        <span class="mcp-stat-label">接入端点</span>
        <strong class="mcp-stat-value mcp-stat-endpoint">Streamable HTTP</strong>
        <span class="mcp-stat-sub"><code>https://ask-mcp.takagihub.online/mcp</code></span>
      </article>
    </section>

    <div class="mcp-main-grid">
      <section class="panel mcp-card" aria-labelledby="mcp-keys-heading">
        <div class="mcp-card-header">
          <div>
            <h2 id="mcp-keys-heading">个人 API 密钥管理</h2>
            <p class="muted small">每个账号最多同时持有 3 把有效密钥；完整明文仅在创建成功时展示一次。</p>
          </div>
        </div>

        <p v-if="status && !status.key_management_enabled" class="muted">
          当前环境未开启 <code>MCP_KEY_MANAGEMENT_ENABLED</code>，请联系管理员开启后再创建密钥。
        </p>

        <template v-else>
          <p v-if="keyError" class="mcp-alert" role="alert">{{ keyError }}</p>

          <div v-if="issuedKey" class="mcp-issued" role="status">
            <div class="mcp-issued-top">
              <strong>新密钥已创建（仅本次展示）</strong>
              <div class="mcp-issued-actions">
                <button class="button primary" type="button" @click="copyIssuedKey">{{ keyCopied ? '已复制' : '复制完整 Key' }}</button>
                <button class="button secondary" type="button" @click="issuedKey = ''; keyCopied = false">已保存，隐藏</button>
              </div>
            </div>
            <code>{{ issuedKey }}</code>
            <p class="muted small">请立即保存至客户端环境变量 <code>ZHANGGUI_MCP_KEY</code>；离开此页后无法再次查看明文。</p>
          </div>

          <form class="mcp-key-form" @submit.prevent="createKey">
            <div class="mcp-form-row">
              <label class="mcp-field">
                <span>凭据名称</span>
                <input v-model="label" required maxlength="80" placeholder="例如：Cursor 本地开发 / Antigravity" autocomplete="off" :disabled="busy" />
              </label>
              <label class="mcp-field mcp-field-days">
                <span>有效期（天）</span>
                <div class="mcp-days-wrap">
                  <input v-model.number="days" required type="number" min="1" max="90" step="1" :disabled="busy" />
                  <div class="mcp-preset-pills">
                    <button type="button" :class="{ active: days === 7 }" :disabled="busy" @click="days = 7">7天</button>
                    <button type="button" :class="{ active: days === 30 }" :disabled="busy" @click="days = 30">30天</button>
                    <button type="button" :class="{ active: days === 90 }" :disabled="busy" @click="days = 90">90天</button>
                  </div>
                </div>
              </label>
            </div>

            <fieldset class="mcp-scopes-box" :disabled="busy">
              <legend>授权范围（最小权限原则）</legend>
              <div class="mcp-scope-presets">
                <button type="button" class="mcp-link-btn" @click="applyScopePreset('basic')">基础只读</button>
                <button type="button" class="mcp-link-btn" @click="applyScopePreset('ai')">常用 AI 套件</button>
                <button type="button" class="mcp-link-btn" @click="applyScopePreset('all')">全部只读权限</button>
              </div>
              <div class="mcp-scope-groups">
                <div v-for="group in scopeGroups" :key="group.title" class="mcp-scope-group">
                  <span class="mcp-scope-group-title">{{ group.title }}</span>
                  <div class="mcp-scope-list">
                    <label v-for="item in group.items" :key="item.value" class="mcp-checkbox">
                      <input v-model="scopes" type="checkbox" :value="item.value" />
                      <span>{{ item.label }}</span>
                    </label>
                  </div>
                </div>
              </div>
            </fieldset>

            <label class="mcp-checkbox mcp-ack">
              <input v-model="acknowledged" type="checkbox" :disabled="busy" />
              <span>我确认外部客户端将获得所选只读权限，并会妥善保管 API Key。</span>
            </label>

            <p v-if="issuanceUncertain" class="mcp-alert" role="status">
              上次创建回执未确认，请先点击顶部“刷新状态”核对列表后再操作。
            </p>

            <div class="mcp-form-actions">
              <button
                class="button primary"
                type="submit"
                :disabled="busy || loading || issuanceUncertain || !acknowledged || !scopes.length || !label.trim() || !!issuedKey"
              >
                {{ busy ? '创建中…' : '创建 API Key' }}
              </button>
            </div>
          </form>

          <div class="mcp-key-list">
            <h3>已有凭据（{{ keys.length }}）</h3>
            <p v-if="!keys.length" class="muted small">暂无个人 API Key，可在上方创建第一把凭据。</p>
            <article v-for="key in keys" :key="key.id" class="mcp-key-item">
              <div class="mcp-key-meta">
                <div class="mcp-key-title-row">
                  <strong>{{ key.label }}</strong>
                  <span :class="['badge', key.revoked_at ? 'failed' : key.active ? 'completed' : '']">
                    {{ key.revoked_at ? '已撤销' : key.active ? '有效' : '已过期' }}
                  </span>
                </div>
                <p class="mcp-key-prefix"><code>{{ key.key_prefix }}…</code> · 到期（UTC）：{{ key.expires_at }}</p>
                <div class="mcp-scope-tags">
                  <span v-for="scope in key.scopes" :key="scope" class="mcp-scope-tag">{{ scope }}</span>
                </div>
              </div>
              <button class="button secondary" type="button" :disabled="busy || loading || !!key.revoked_at" @click="revoke(key)">
                {{ key.revoked_at ? '已撤销' : '撤销' }}
              </button>
            </article>
            <button v-if="cursor" class="button secondary" type="button" :disabled="busy || loading" @click="moreKeys">加载更多凭据</button>
          </div>
        </template>
      </section>

      <section class="panel mcp-card" aria-labelledby="mcp-templates-heading">
        <div class="mcp-card-header">
          <div>
            <h2 id="mcp-templates-heading">外部客户端快速接入</h2>
            <p class="muted small">选择你的 AI 客户端并复制配置，通过环境变量 <code>ZHANGGUI_MCP_KEY</code> 注入上方创建的 API Key。</p>
          </div>
        </div>
        <div class="mcp-mode" role="group" aria-label="选择客户端类型">
          <button type="button" :aria-pressed="clientKind === 'antigravity'" @click="clientKind = 'antigravity'">Antigravity</button>
          <button type="button" :aria-pressed="clientKind === 'cursor'" @click="clientKind = 'cursor'">Cursor</button>
          <button type="button" :aria-pressed="clientKind === 'claude'" @click="clientKind = 'claude'">Claude Desktop</button>
          <button type="button" :aria-pressed="clientKind === 'codex'" @click="clientKind = 'codex'">Codex</button>
        </div>
        <pre class="mcp-code-block">{{ clientTemplate }}</pre>
        <div class="mcp-template-actions">
          <button class="button secondary" type="button" @click="copyTemplate">复制当前客户端配置</button>
          <span v-if="copyMessage" class="muted small" role="status">{{ copyMessage }}</span>
        </div>

        <div class="mcp-safety-box">
          <h3>安全边界</h3>
          <ul>
            <li><strong>身份绑定</strong>：网页调试时，API Key 归属必须与当前登录账号一致。</li>
            <li><strong>只读隔离</strong>：不开放订单、退款、售后状态变更或知识库写入。</li>
            <li><strong>随时可撤</strong>：单把 Key 泄露可立即撤销，不影响网页登录与其它 Key。</li>
          </ul>
        </div>
      </section>
    </div>

    <div class="mcp-sections">
      <section class="panel mcp-card" aria-labelledby="mcp-tools-heading">
        <h2 id="mcp-tools-heading">已注册工具目录（{{ tools.length }}）</h2>
        <WorkbenchEmptyState
          v-if="!tools.length"
          icon="file-text"
          title="暂未读取到工具定义"
          description="请点击顶部“刷新状态”重新获取后端已注册的 MCP 工具列表。"
          action-label="回到工作台"
          action-href="#/workspace"
        />
        <div v-else class="mcp-tool-list">
          <article v-for="tool in tools" :key="tool.name" class="mcp-tool">
            <div class="mcp-tool-top">
              <div>
                <h3><code>{{ tool.name }}</code></h3>
                <p class="muted small">{{ tool.description }}</p>
              </div>
              <button class="button secondary mcp-btn-sm" type="button" @click="selectToolForDebug(tool)">填入调试</button>
            </div>
            <div class="mcp-tool-foot">
              <span class="mcp-scope-tag">{{ tool.required_scope }}</span>
              <details>
                <summary>查看参数 Schema</summary>
                <pre class="mcp-code-block">{{ JSON.stringify(tool.input_schema, null, 2) }}</pre>
              </details>
            </div>
          </article>
        </div>
      </section>

      <section id="mcp-console-panel" class="panel mcp-card" aria-labelledby="mcp-debug-heading">
        <h2 id="mcp-debug-heading">在线受控调试</h2>
        <p class="muted small">使用本人 API Key 直接调用已登记工具，实时校验权限与返回结构；Key 仅本次发送，不写入浏览器存储。</p>
        <p v-if="!status?.console_read_enabled" class="muted">当前环境未开放控制台调用。</p>
        <form v-else class="mcp-key-form" @submit.prevent="callTool">
          <label class="mcp-field">
            <span>目标工具</span>
            <AppSelect
              v-model="selectedTool"
              aria-label="选择目标工具"
              :disabled="calling"
              :options="tools.map(tool => ({ value: tool.name, label: tool.name }))"
            />
          </label>
          <label class="mcp-field">
            <span>JSON 参数</span>
            <textarea v-model="callArguments" rows="5" maxlength="16384" spellcheck="false" :disabled="calling" />
          </label>
          <label class="mcp-field">
            <span>本人 MCP Key</span>
            <input v-model="callKey" type="password" placeholder="zg_mcp_..." autocomplete="off" maxlength="60" :disabled="calling" />
          </label>
          <div class="mcp-form-actions">
            <button class="button primary" type="submit" :disabled="calling || !callKey">
              {{ calling ? '调用中…' : '执行调用' }}
            </button>
            <button v-if="callResult" class="button secondary" type="button" @click="callResult = ''">清除结果</button>
          </div>
        </form>
        <p v-if="callError" class="mcp-alert" role="alert">{{ callError }}</p>
        <pre v-if="callResult" class="mcp-code-block mcp-result-block" aria-label="工具返回结果">{{ callResult }}</pre>
      </section>
    </div>

    <section class="panel mcp-card" aria-labelledby="mcp-audit-heading">
      <div class="mcp-card-header">
        <div>
          <h2 id="mcp-audit-heading">本人 MCP 调用审计（最近 20 条）</h2>
          <p class="muted small">记录通过外部客户端或在线控制台发起的本人工具调用。</p>
        </div>
      </div>
      <p v-if="auditNote" class="muted small">{{ auditNote }}</p>
      <p v-else-if="!auditLogs.length" class="muted small">暂无调用记录；通过外部客户端或上方调试面板调用工具后会在此展示。</p>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr><th>工具</th><th>权限</th><th>结果</th><th>耗时</th><th>时间（UTC）</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in auditLogs" :key="item.id">
              <td><code>{{ item.tool_name }}</code></td>
              <td><span class="mcp-scope-tag">{{ item.scope }}</span></td>
              <td><span :class="['badge', item.outcome]">{{ item.outcome === 'completed' ? '成功' : item.error_code || item.outcome }}</span></td>
              <td>{{ item.duration_ms }} ms</td>
              <td><time>{{ item.created_at }}</time></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<style scoped>
.mcp-page { min-width: 0; width: 100%; display: grid; gap: var(--space-16); }
.mcp-heading-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.mcp-alert { padding: 12px 14px; border-radius: var(--r-md); background: rgba(185, 28, 28, 0.08); border: 1px solid rgba(185, 28, 28, 0.25); color: #991b1b; font-size: 13px; margin: 0; }

.mcp-stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); gap: var(--space-12); }
.mcp-stat-card { padding: 16px 18px; display: grid; gap: 6px; align-content: start; }
.mcp-stat-label { font-size: 12px; color: var(--ink-muted); font-weight: 500; }
.mcp-stat-value { font-size: 22px; font-weight: 700; color: var(--ink-primary); line-height: 1.2; }
.mcp-stat-endpoint { font-size: 16px; }
.mcp-stat-sub { font-size: 12px; color: var(--ink-secondary); overflow-wrap: anywhere; }

.mcp-main-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: var(--space-16); align-items: start; }
.mcp-sections { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: var(--space-16); align-items: start; }
@media (max-width: 980px) {
  .mcp-main-grid { grid-template-columns: 1fr; }
}

.mcp-card { padding: var(--space-24); display: grid; gap: var(--space-16); min-width: 0; }
.mcp-card-header h2 { margin: 0; }
.mcp-card-header p { margin: 6px 0 0; }

.mcp-issued { padding: 16px; background: var(--bg-subtle); border: 1px solid var(--accent); border-radius: var(--r-md); display: grid; gap: 10px; }
.mcp-issued-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.mcp-issued-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.mcp-issued code { display: block; padding: 10px 12px; background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); font-family: var(--font-mono); font-size: 13px; overflow-wrap: anywhere; user-select: all; }

.mcp-key-form { display: grid; gap: 14px; }
.mcp-form-row { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 12px; }
@media (max-width: 640px) {
  .mcp-form-row { grid-template-columns: 1fr; }
}
.mcp-field { display: grid; gap: 6px; font-size: 13px; color: var(--ink-secondary); }
.mcp-field input, .mcp-field textarea { width: 100%; box-sizing: border-box; padding: 9px 11px; color: var(--ink-primary); background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); font-size: 13px; }
.mcp-field textarea { font-family: var(--font-mono); resize: vertical; }
.mcp-days-wrap { display: flex; align-items: center; gap: 8px; }
.mcp-days-wrap input { width: 76px; flex-shrink: 0; }
.mcp-preset-pills { display: flex; gap: 4px; flex-wrap: wrap; }
.mcp-preset-pills button { padding: 5px 9px; font-size: 12px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); color: var(--ink-secondary); cursor: pointer; }
.mcp-preset-pills button.active { border-color: var(--accent); color: var(--ink-primary); background: var(--bg-surface); font-weight: 600; }

.mcp-scopes-box { margin: 0; padding: 14px; border: 1px solid var(--border); border-radius: var(--r-md); display: grid; gap: 12px; }
.mcp-scopes-box legend { padding: 0 6px; font-size: 13px; font-weight: 600; color: var(--ink-primary); }
.mcp-scope-presets { display: flex; flex-wrap: wrap; gap: 10px; }
.mcp-link-btn { padding: 0; border: 0; background: none; color: var(--accent); font-size: 12px; cursor: pointer; text-decoration: underline; }
.mcp-scope-groups { display: grid; gap: 10px; }
.mcp-scope-group { display: grid; gap: 6px; }
.mcp-scope-group-title { font-size: 12px; font-weight: 600; color: var(--ink-muted); }
.mcp-scope-list { display: flex; flex-wrap: wrap; gap: 8px 14px; }
.mcp-checkbox { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--ink-primary); cursor: pointer; }
.mcp-ack { font-size: 12px; color: var(--ink-secondary); }
.mcp-form-actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }

.mcp-key-list { display: grid; gap: 10px; padding-top: 12px; border-top: 1px solid var(--border); }
.mcp-key-list h3 { margin: 0; font-size: 14px; }
.mcp-key-item { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 14px; background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-key-meta { display: grid; gap: 6px; min-width: 0; }
.mcp-key-title-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mcp-key-prefix { margin: 0; font-size: 12px; color: var(--ink-secondary); }
.mcp-scope-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.mcp-scope-tag { display: inline-block; padding: 2px 7px; font-size: 11px; font-family: var(--font-mono); background: var(--bg-surface); border: 1px solid var(--border); border-radius: 999px; color: var(--ink-secondary); }

.mcp-mode { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); width: fit-content; max-width: 100%; }
.mcp-mode button { padding: 7px 12px; font-size: 13px; border: 1px solid transparent; border-radius: var(--r-md); background: transparent; color: var(--ink-secondary); cursor: pointer; }
.mcp-mode button[aria-pressed='true'] { background: var(--bg-surface); border-color: var(--accent); color: var(--ink-primary); font-weight: 600; }
.mcp-code-block { margin: 0; padding: 12px 14px; background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); max-width: 100%; overflow: auto; font-family: var(--font-mono); font-size: 12px; line-height: 1.5; }
.mcp-result-block { max-height: 360px; }
.mcp-template-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }

.mcp-safety-box { padding: 14px 16px; background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-safety-box h3 { margin: 0 0 8px; font-size: 13px; }
.mcp-safety-box ul { margin: 0; padding-left: 18px; display: grid; gap: 6px; font-size: 12px; color: var(--ink-secondary); }

.mcp-tool-list { display: grid; gap: 10px; max-height: 540px; overflow: auto; padding-right: 4px; }
.mcp-tool { padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--r-md); display: grid; gap: 8px; }
.mcp-tool-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.mcp-tool-top h3 { margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.mcp-tool-top p { margin: 4px 0 0; }
.mcp-tool-foot { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.mcp-tool-foot details { width: 100%; font-size: 12px; color: var(--ink-secondary); }
.mcp-tool-foot summary { cursor: pointer; }
.mcp-btn-sm { padding: 5px 10px; font-size: 12px; flex-shrink: 0; }
.mcp-page :is(button, summary, input, textarea, select):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
