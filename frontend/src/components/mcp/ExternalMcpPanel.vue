<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref } from 'vue'
import {
  externalMcpApi,
  SAMPLE_HTTP_MCP_JSON,
  useExternalMcp,
  validateHttpMcpJson,
  type ExternalMcpServerItem,
} from '../../services/external-mcp'
import { PAGE_SIZE } from '../../services/pagination'

const mcp = useExternalMcp()
const servers = ref<ExternalMcpServerItem[]>([])
const offset = ref(0)
const total = ref(0)
const loading = ref(false)
const loaded = ref(false)

function displayEndpoint(raw: string) {
  try {
    const url = new URL(raw)
    return url.origin + (url.pathname !== '/' || url.search || url.hash ? '/…' : '')
  } catch {
    return '无法显示端点'
  }
}
const busy = ref(false)
const error = ref('')
const notice = ref('')
const search = ref('')
const statusFilter = ref<'all' | 'enabled' | 'healthy' | 'degraded'>('all')
const jsonDraft = ref('')
const ImportDialog = defineAsyncComponent(() => import('./ImportDialog.vue'))
const importOpen = ref(false)
const importVisited = ref(false)
const autoSync = ref(true)

const callingTool = ref('')
const pendingCall = ref<{ serverName: string; toolName: string; namespacedName: string; readOnly: boolean; externalSource: string } | null>(null)
const callConfirmOpen = ref(false)
const callArgsDraft = ref('{}')
const callResult = ref('')
const callError = ref('')
const callArgsSummary = computed(() => {
  try {
    const value = JSON.parse(stripExternalJsonComments(callArgsDraft.value))
    if (!value || typeof value !== 'object' || Array.isArray(value)) return '参数对象无效'
    const keys = Object.keys(value)
    return keys.length ? `字段：${keys.join('、')}（值已脱敏）` : '空参数对象'
  } catch {
    return '参数尚未通过 JSON 校验'
  }
})

const filteredServers = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return servers.value.filter(srv => {
    if (statusFilter.value === 'enabled' && !srv.enabled) return false
    if (statusFilter.value === 'healthy' && srv.health_status !== 'healthy') return false
    if (statusFilter.value === 'degraded' && srv.health_status === 'healthy') return false
    if (!kw) return true
    return (
      srv.display_name.toLowerCase().includes(kw) ||
      srv.slug.toLowerCase().includes(kw) ||
      srv.endpoint_url.toLowerCase().includes(kw)
    )
  })
})

const healthyCount = computed(() => servers.value.filter(s => s.health_status === 'healthy').length)
const approvedToolsTotal = computed(() =>
  servers.value.reduce((acc, s) => acc + (s.tools?.filter(t => t.enabled).length ?? 0), 0),
)

async function loadServers(start = offset.value): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const data = await externalMcpApi.listServers(PAGE_SIZE, start)
    if (start && !data.items?.length) return await loadServers(Math.max(0, start - PAGE_SIZE))
    offset.value = start
    total.value = data.total
    servers.value = data.items ?? []
    loaded.value = true
    void mcp.refreshAll()
  } catch {
    error.value = '外接 MCP 服务列表读取失败。'
  } finally {
    loading.value = false
  }
}

function fillSample() {
  jsonDraft.value = SAMPLE_HTTP_MCP_JSON
  error.value = ''
}

async function submitImport() {
  error.value = ''
  notice.value = ''
  let mcpServers: Record<string, unknown>
  try {
    mcpServers = validateHttpMcpJson(jsonDraft.value)
  } catch {
    error.value = '请核对 JSON 格式和 HTTP 配置，不支持本地进程字段。'
    return
  }

  busy.value = true
  try {
    const res = await externalMcpApi.importJson(mcpServers, autoSync.value)
    const okCount = res.imported?.length ?? 0
    const errList = res.errors ?? []
    if (okCount > 0) {
      notice.value = `成功导入 ${okCount} 个 HTTP MCP 服务${errList.length ? `（另有 ${errList.length} 项提示）` : ''}。`
      jsonDraft.value = ''
    }
    await loadServers(0)
    if (errList.length) {
      error.value = [error.value, `有 ${errList.length} 项导入提示，请核对配置与服务清单。`].filter(Boolean).join('。')
    }
  } catch {
    error.value = '导入失败，请核对配置。'
  } finally {
    busy.value = false
  }
}

async function syncServer(server: ExternalMcpServerItem) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const updated = await externalMcpApi.syncServer(server.id)
    await loadServers()
    if (updated.health_status !== 'healthy') throw new Error('同步失败，请稍后重试。')
    notice.value = '已重新探测并同步工具清单。'
  } catch {
    error.value = '同步失败。'
  } finally {
    busy.value = false
  }
}

async function approveTool(server: ExternalMcpServerItem, name: string, enabled: boolean) {
  busy.value = true
  notice.value = ''
  error.value = ''
  try {
    await externalMcpApi.updateServer(server.id, {
      expected_version: server.version,
      tools: [{ name, enabled, readonly: enabled }],
    })
    await loadServers()
  } catch {
    error.value = '审批未完成，请刷新后核对。'
  } finally {
    busy.value = false
  }
}

async function toggleServer(server: ExternalMcpServerItem) {
  busy.value = true
  error.value = ''
  try {
    await externalMcpApi.updateServer(server.id, {
      expected_version: server.version,
      enabled: !server.enabled,
    })
    await loadServers()
  } catch {
    error.value = '状态切换失败。'
  } finally {
    busy.value = false
  }
}

async function removeServer(server: ExternalMcpServerItem) {
  busy.value = true
  error.value = ''
  try {
    await externalMcpApi.deleteServer(server.id)
    notice.value = '已移除所选服务。'
    await loadServers()
  } catch {
    error.value = '删除失败。'
  } finally {
    busy.value = false
  }
}

function stripExternalJsonComments(input: string): string {
  let out = ''
  let inString = false
  let escaped = false
  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i]!
    const next = input[i + 1]
    if (inString) {
      out += ch
      if (escaped) escaped = false
      else if (ch === '\\') escaped = true
      else if (ch === '"') inString = false
      continue
    }
    if (ch === '"') { inString = true; out += ch; continue }
    if (ch === '/' && next === '/') {
      i += 1
      while (i + 1 < input.length && input[i + 1] !== '\n') i += 1
      continue
    }
    if (ch === '/' && next === '*') {
      i += 1
      while (i + 1 < input.length && !(input[i + 1] === '*' && input[i + 2] === '/')) i += 1
      i += 2
      continue
    }
    out += ch
  }
  return out.replace(/,\s*([}\]])/g, '$1')
}

function buildExternalToolSample(schema: unknown): string {
  if (!schema || typeof schema !== 'object') return '{\n  // 该工具无需参数\n}'
  const s = schema as Record<string, unknown>
  const props = (s.properties && typeof s.properties === 'object' ? s.properties : {}) as Record<string, unknown>
  const required = new Set(Array.isArray(s.required) ? s.required.filter((x): x is string => typeof x === 'string') : [])
  const entries = Object.entries(props)
  if (!entries.length) return '{\n  // 该工具无需参数\n}'
  const lines = ['{']
  entries.forEach(([k, raw], idx) => {
    const prop = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
    let val: unknown = `请填写_${k}`
    if (prop.default !== undefined) val = prop.default
    else if (Array.isArray(prop.enum) && prop.enum.length) val = prop.enum[0]
    else if (prop.type === 'integer' || prop.type === 'number') val = 1
    else if (prop.type === 'boolean') val = false
    else if (prop.type === 'array') val = []
    else if (prop.type === 'object') val = {}
    const reqTag = required.has(k) ? '必填' : '选填'
    const desc = typeof prop.description === 'string' && prop.description.trim() ? prop.description.trim() : `参数 ${k}`
    const comma = idx < entries.length - 1 ? ',' : ''
    lines.push(`  "${k}": ${JSON.stringify(val)}${comma} // [${reqTag}] ${desc}`)
  })
  lines.push('}')
  return lines.join('\n')
}

function openToolTest(server: ExternalMcpServerItem, tool: NonNullable<ExternalMcpServerItem['tools']>[number]) {
  const namespacedName = tool.namespaced_name || `ext__${server.slug}__${tool.name}`
  pendingCall.value = {
    serverName: server.display_name,
    toolName: tool.name,
    namespacedName,
    readOnly: tool.read_only_hint === true && tool.destructive_hint === false,
    externalSource: '外部 MCP 服务',
  }
  callingTool.value = namespacedName
  callConfirmOpen.value = false
  callArgsDraft.value = buildExternalToolSample(tool.input_schema)
  callResult.value = ''
  callError.value = ''
}

async function runToolTest() {
  if (!callingTool.value || busy.value) return
  callError.value = ''
  callResult.value = ''
  let parsedArgs: Record<string, unknown>
  try {
    const val = JSON.parse(stripExternalJsonComments(callArgsDraft.value))
    if (!val || typeof val !== 'object' || Array.isArray(val)) throw new Error('参数必须是 JSON 对象。')
    parsedArgs = val as Record<string, unknown>
  } catch {
    callError.value = '请检查 JSON 格式，参数须为对象。'
    return
  }
  if (!callConfirmOpen.value) {
    callConfirmOpen.value = true
    return
  }
  if (!pendingCall.value?.readOnly) return
  callConfirmOpen.value = false
  busy.value = true
  try {
    const res = await externalMcpApi.callVisibleTool(callingTool.value, parsedArgs)
    callResult.value = JSON.stringify(res.result, null, 2)
  } catch {
    callError.value = '工具调用失败。'
  } finally {
    busy.value = false
  }
}
function cancelToolTestConfirmation() {
  callConfirmOpen.value = false
}

onMounted(() => void loadServers())
</script>

<template>
  <section class="ext-mcp-stack" aria-label="个人 HTTP MCP 资源库">
    <!-- 4-Card KPI Summary -->
    <div v-if="loaded" class="ext-kpi-grid">
      <article class="ext-kpi-card">
        <span>已接入服务</span>
        <strong class="mono">{{ total }}</strong>
        <small>支持个人自由添加 HTTP MCP</small>
      </article>
      <article class="ext-kpi-card">
        <span>本页健康服务</span>
        <strong class="mono is-ok">{{ healthyCount }}</strong>
        <small>已完成 tools/list 探测</small>
      </article>
      <article class="ext-kpi-card">
        <span>本页已启用工具</span>
        <strong class="mono is-primary">{{ approvedToolsTotal }}</strong>
        <small>仅计入返回的工具明细</small>
      </article>
      <article class="ext-kpi-card">
        <span>安全策略</span>
        <strong class="ext-kpi-policy">仅 HTTP 服务</strong>
        <small>不支持本地进程</small>
      </article>
    </div>

    <!-- Toolbar Card -->
    <div class="ext-card">
      <div class="ext-toolbar">
        <div class="ext-toolbar-left">
          <input
            v-model="search"
            type="text"
            class="ext-search-input"
            aria-label="筛选本页服务名称、标识或 URL" placeholder="本页名称、标识或 URL…"
            autocomplete="off"
          />
          <div class="ext-filter-pills" role="group" aria-label="按状态筛选">
            <button type="button" :aria-pressed="statusFilter === 'all'" :class="{ active: statusFilter === 'all' }" @click="statusFilter = 'all'">全部</button>
            <button type="button" :aria-pressed="statusFilter === 'enabled'" :class="{ active: statusFilter === 'enabled' }" @click="statusFilter = 'enabled'">已启用</button>
            <button type="button" :aria-pressed="statusFilter === 'healthy'" :class="{ active: statusFilter === 'healthy' }" @click="statusFilter = 'healthy'">健康</button>
            <button type="button" :aria-pressed="statusFilter === 'degraded'" :class="{ active: statusFilter === 'degraded' }" @click="statusFilter = 'degraded'">待探测/异常</button>
          </div>
        </div>
        <div class="ext-actions">
          <button type="button" class="ext-btn ext-btn-primary" :disabled="busy || loading" @click="importVisited = importOpen = true">
            ＋ 导入 HTTP MCP JSON
          </button>
          <button type="button" class="ext-btn" :disabled="loading || busy" @click="loadServers()">刷新</button>
        </div>
      </div>

      <div v-if="error && !importOpen" class="ext-alert is-danger" role="alert">{{ error }}</div>
      <div v-if="notice && !importOpen" class="ext-alert is-success" role="status">{{ notice }}</div>
      <ImportDialog
        v-if="importVisited"
        v-model:draft="jsonDraft"
        v-model:auto-sync="autoSync"
        :open="importOpen"
        :busy="busy"
        :error="error"
        :notice="notice"
        @sample="fillSample"
        @submit="submitImport"
        @close="importOpen = false"
      />
    </div>

    <!-- Inline Tool Test Drawer Card -->
    <div v-if="callingTool" class="ext-card ext-test-card">
      <div class="ext-card-head">
        <div>
          <h2>在线试调只读工具</h2>
          <p class="ext-sub"><code class="ext-slug">{{ callingTool }}</code></p>
        </div>
        <button type="button" class="ext-btn ext-btn-sm" @click="callingTool = ''; callConfirmOpen = false; pendingCall = null">关闭</button>
      </div>
      <textarea v-model="callArgsDraft" :disabled="busy" @input="cancelToolTestConfirmation" autocomplete="off" autocapitalize="off" aria-label="工具调用参数 JSON" class="ext-json-args mono" rows="4" spellcheck="false"></textarea>
      <div v-if="callConfirmOpen && pendingCall" class="ext-confirm-card" role="alertdialog" aria-label="确认外部 MCP 调用">
        <strong>请确认外部工具调用</strong>
        <p>服务：{{ pendingCall.serverName }}</p>
        <p>工具：<code>{{ pendingCall.toolName }}</code></p>
        <p>属性：{{ pendingCall.readOnly ? '只读调用' : '写入或破坏性风险未确认' }}</p>
        <p>来源：{{ pendingCall.externalSource }}</p>
        <p>参数：{{ callArgsSummary }}</p>
        <p class="ext-sub">调用将写入审计记录，结果必须按第三方来源理解。</p>
        <div class="ext-actions">
          <button type="button" class="ext-btn ext-btn-primary ext-btn-sm" :disabled="!pendingCall.readOnly || busy" @click="runToolTest">确认并调用</button>
          <button type="button" class="ext-btn ext-btn-sm" :disabled="busy" @click="cancelToolTestConfirmation">取消</button>
        </div>
      </div>
      <div v-if="!callConfirmOpen" class="ext-actions">
        <button type="button" class="ext-btn ext-btn-primary ext-btn-sm" :disabled="busy" @click="runToolTest">
          {{ busy ? '调用中…' : '执行调用' }}
        </button>
      </div>
      <div v-if="callError" role="alert" class="ext-alert is-danger">{{ callError }}</div>
      <pre v-if="callResult" tabindex="0" class="schema-preview" aria-label="本次试调结果">{{ callResult }}</pre>
    </div>

    <!-- Server Resource Grid -->
    <div class="ext-card">
      <div class="ext-card-head">
        <div>
          <h2>服务资源清单</h2>
          <p v-if="loaded" class="ext-sub">本页匹配 {{ filteredServers.length }} / {{ servers.length }} 个 · 全部 {{ total }} 个</p>
          <p class="ext-sub">同步后请核对工具说明与参数，确认只读并批准即可在 <code>#/workspace</code> 工作台中使用。</p>
        </div>
      </div>

      <p v-if="loading && !servers.length" class="ext-empty" role="status">正在读取外接 MCP 服务…</p>
      <p v-else-if="!loaded" class="ext-empty">尚未取得服务清单，请刷新核对。</p>
      <p v-else-if="!filteredServers.length" class="ext-empty">
        {{ servers.length ? '当前筛选条件下没有匹配的服务。' : '尚未接入任何 HTTP MCP 服务，点击「＋ 导入 HTTP MCP JSON」即可自由添加。' }}
      </p>

      <div v-else class="ext-server-grid">
        <article v-for="srv in filteredServers" :key="srv.id" class="ext-server-item">
          <div class="ext-server-top">
            <div class="ext-server-title">
              <strong>{{ srv.display_name }}</strong>
              <span :class="['ext-badge', srv.scope === 'personal' ? 'is-info' : 'is-muted']">
                {{ srv.scope === 'personal' ? '个人私有' : '平台共享' }}
              </span>
              <span :class="['ext-badge', srv.enabled ? 'is-ok' : 'is-muted']">{{ srv.enabled ? '已启用' : '已停用' }}</span>
              <span :class="['ext-badge', srv.health_status === 'healthy' ? 'is-ok' : srv.health_status === 'error' ? 'is-danger' : 'is-warn']">
                {{ srv.health_status }}
              </span>
            </div>
            <span v-if="srv.secret_configured" class="ext-lock-pill">密钥已加密</span>
          </div>

          <div class="ext-server-meta">
            <span>标识：<code class="ext-slug">{{ srv.slug }}</code></span>
            <span>协议：<code>{{ srv.transport }}</code></span>
            <span>工具：<strong>{{ srv.tools?.length ?? srv.tool_count ?? 0 }}</strong></span>
          </div>
          <p class="ext-endpoint mono" tabindex="0">{{ displayEndpoint(srv.endpoint_url) }}</p>
          <p v-if="srv.last_error" class="ext-err-line">同步存在异常，请核对服务配置及连接状态。</p>

          <div class="ext-actions ext-card-actions">
            <button type="button" class="ext-btn ext-btn-sm" :disabled="busy" @click="syncServer(srv)">同步工具</button>
            <button type="button" class="ext-btn ext-btn-sm" :disabled="busy" @click="toggleServer(srv)">{{ srv.enabled ? '停用' : '启用' }}</button>
            <button type="button" class="ext-btn ext-btn-sm ext-btn-danger" :disabled="busy" @click="removeServer(srv)">删除</button>
          </div>

          <div v-if="srv.tools?.length" class="ext-tools-list">
            <details v-for="tool in srv.tools" :key="tool.name" class="ext-tool-details">
              <summary>
                <span class="mono">{{ tool.name }}</span>
                <span :class="['ext-badge', tool.enabled ? 'is-ok' : 'is-muted']">{{ tool.enabled ? '已批准' : '未启用' }}</span>
              </summary>
              <p class="ext-tool-desc">{{ tool.description || '暂无工具说明。' }}</p>
              <pre class="schema-preview" tabindex="0">{{ JSON.stringify(tool.input_schema, null, 2) }}</pre>
              <div class="ext-actions">
                <button
                  v-if="tool.enabled || (tool.read_only_hint && tool.destructive_hint === false)"
                  class="ext-btn ext-btn-sm"
                  type="button"
                  :disabled="busy || loading"
                  @click="approveTool(srv, tool.name, !tool.enabled)"
                >
                  {{ tool.enabled ? '撤销批准' : '确认只读并批准' }}
                </button>
                <button
                  v-if="tool.enabled && srv.enabled"
                  class="ext-btn ext-btn-sm ext-btn-primary"
                  type="button"
                  :disabled="busy"
                  @click="openToolTest(srv, tool)"
                >
                  在线试调
                </button>
                <span v-if="!tool.enabled && !(tool.read_only_hint && tool.destructive_hint === false)" class="ext-sub">
                  缺少明确的只读及非破坏性声明，无法批准。
                </span>
              </div>
            </details>
          </div>
        </article>
      </div>

      <nav v-if="total > PAGE_SIZE || offset" class="ext-pager" aria-label="服务分页">
        <button class="ext-btn ext-btn-sm" :disabled="busy || loading || !offset" @click="loadServers(offset - PAGE_SIZE)">上一页</button>
        <span class="ext-sub mono">第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 共 {{ total }} 项</span>
        <button class="ext-btn ext-btn-sm" :disabled="busy || loading || offset + PAGE_SIZE >= total" @click="loadServers(offset + PAGE_SIZE)">下一页</button>
      </nav>
    </div>
  </section>
</template>

<style scoped>
.ext-mcp-stack { container: external-mcp / inline-size; min-width: 0; overflow-wrap: anywhere; grid-template-columns: minmax(0, 1fr); display: grid; gap: 16px; }
.ext-kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.ext-kpi-card {
  padding: 14px 16px;
  border-radius: var(--radius-panel);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 4px;
}
.ext-kpi-card span { font-size: 13px; color: var(--color-muted); }
.ext-kpi-card strong { font-size: 22px; font-weight: 700; color: var(--color-text); }
.ext-kpi-card strong.is-ok { color: var(--color-success); }
.ext-kpi-card strong.is-primary { color: var(--color-primary); }
.ext-kpi-card .ext-kpi-policy { font-size: 17px; }
.ext-kpi-card small { font-size: 13px; color: var(--color-secondary); }

.ext-card { min-width: 0; grid-template-columns: minmax(0, 1fr); background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-panel); box-shadow: var(--shadow-card); padding: 18px 20px; display: grid; gap: 12px; }
.ext-test-card { border-color: var(--color-primary-border); }
.ext-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.ext-card-head h2 { margin: 0; font-size: 15px; font-weight: 700; color: var(--color-text); }
.ext-sub { margin: 4px 0 0; font-size: 13px; color: var(--color-secondary); line-height: 1.5; }

.ext-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.ext-toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; flex: 1; min-width: 240px; }
.ext-search-input {
  height: 34px;
  min-width: 210px;
  max-width: 300px;
  flex: 1;
  padding: 0 11px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  font-size: 13px;
  color: var(--color-text);
}
.ext-search-input:focus { outline: none; border-color: var(--color-primary); background: var(--color-surface); }
.ext-filter-pills { display: inline-flex; padding: 2px; border-radius: 8px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.ext-filter-pills button {
  padding: 4px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  font-size: 13px;
  color: var(--color-secondary);
  cursor: pointer;
}
.ext-filter-pills button.active { background: var(--color-surface); color: var(--color-primary); font-weight: 600; box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 8%, transparent); }

.ext-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.ext-card-actions { padding-top: 2px; }
.ext-btn { padding: 7px 13px; border-radius: var(--radius-control); border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); font-size: 13px; font-weight: 600; cursor: pointer; }
.ext-btn:hover:not(:disabled) { background: var(--color-surface-subtle); border-color: var(--color-secondary); }
.ext-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ext-btn-primary { background: var(--color-primary); border-color: var(--color-primary); color: var(--color-on-primary); }
.ext-btn-primary:hover:not(:disabled) { background: var(--color-primary-hover); border-color: var(--color-primary-hover); }
.ext-btn-sm { padding: 4px 10px; font-size: 13px; }
.ext-btn-danger { color: var(--color-danger); border-color: var(--color-danger-border); }
.ext-btn-danger:hover:not(:disabled) { background: var(--color-danger-bg); }
.ext-alert { padding: 10px 12px; border-radius: 8px; font-size: 13px; line-height: 1.5; }
.ext-alert.is-danger { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.ext-alert.is-success { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }
.ext-empty { margin: 0; padding: 24px; text-align: center; background: var(--color-surface-subtle); border: 1px dashed var(--color-border-strong); border-radius: 10px; font-size: 13px; color: var(--color-secondary); }
.ext-confirm-card { display: grid; gap: 4px; margin: 10px 0; padding: 12px; border: 1px solid var(--color-warning-border); border-radius: 10px; background: var(--color-warning-bg); color: var(--color-text); font-size: 13px; line-height: 1.5; }
.ext-confirm-card p { margin: 0; }

.ext-server-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.ext-server-item {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  padding: 14px 16px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-canvas);
  display: grid;
  gap: 8px;
  align-content: start;
}
.ext-server-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap; }
.ext-server-title { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 14px; color: var(--color-text); }
.ext-lock-pill { font-size: 13px; font-weight: 600; color: var(--color-success); background: var(--color-success-bg); border: 1px solid var(--color-success-border); padding: 2px 7px; border-radius: 999px; white-space: nowrap; }
.ext-slug { padding: 2px 6px; border-radius: 6px; background: var(--color-border); font-size: 13px; color: var(--color-secondary); }
.ext-badge { padding: 2px 8px; border-radius: 999px; font-size: 13px; font-weight: 600; }
.ext-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ext-badge.is-info { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.ext-badge.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.ext-badge.is-danger { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.ext-badge.is-muted { background: var(--color-surface-subtle); color: var(--color-secondary); border: 1px solid var(--color-border-strong); }
.ext-server-meta { display: flex; gap: 12px; flex-wrap: wrap; font-size: 13px; color: var(--color-secondary); }
.ext-endpoint { margin: 0; font-size: 13px; color: var(--color-muted); overflow-x: auto; white-space: nowrap; min-width: 0; }
.ext-err-line { margin: 0; font-size: 13px; color: var(--color-danger); }

.ext-tools-list { display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; padding-top: 6px; border-top: 1px solid var(--color-border); }
.ext-tool-details { border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface); padding: 6px 10px; }
.ext-tool-details summary { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; font-weight: 600; cursor: pointer; }
.ext-tool-desc { margin: 6px 0; font-size: 13px; color: var(--color-secondary); }
.schema-preview {
  max-height: min(36dvh, 280px);
  overflow: auto;
  white-space: pre;
  min-width: 0;
  max-width: 100%;
  padding: 10px 12px;
  font: var(--font-auxiliary)/1.6 var(--font-mono);
  background: var(--color-code-bg);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
}
.ext-json-args {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  font-size: 13px;
  color: var(--color-text);
}
.ext-pager { display: flex; align-items: center; justify-content: center; gap: 12px; padding-top: 6px; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }

@container external-mcp (max-width: 960px) {
  .ext-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ext-server-grid { grid-template-columns: 1fr; }
}
@container external-mcp (max-width: 660px) {
  .ext-toolbar-left, .ext-search-input { width: 100%; min-width: 0; }
  .ext-card, .ext-server-item { padding: 12px; }
  .ext-filter-pills, .ext-pager, .ext-tool-details summary { flex-wrap: wrap; }
  .ext-btn, .ext-filter-pills button, .ext-search-input, .ext-tool-details summary { min-height: 44px; height: auto; }
  .ext-json-args, .ext-search-input { font-size: 16px; }
}
@container external-mcp (max-width: 520px) {
  .ext-kpi-grid { grid-template-columns: 1fr; }
}
</style>
