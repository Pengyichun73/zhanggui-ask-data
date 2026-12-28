<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { resolveBaseUrl } from '../../services/analytics'

import { PAGE_SIZE } from '../../services/pagination'

interface ExternalServer {
  id: string
  slug: string
  display_name: string
  transport: string
  endpoint_url: string
  enabled: boolean
  readonly_only: boolean
  health_status: string
  last_error: string | null
  last_synced_at: string | null
  version: number
  tool_count?: number
  tools?: { name: string; namespaced_name?: string; enabled?: boolean; description?: string; input_schema: unknown; read_only_hint: boolean; destructive_hint: boolean }[]
}

const baseUrl = resolveBaseUrl()
const servers = ref<ExternalServer[]>([])
const offset = ref(0)
const total = ref(0)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const jsonDraft = ref('')
const autoSync = ref(true)

const SAMPLE_JSON = JSON.stringify(
  {
    mcpServers: {
      'trends-hub': {
        type: 'streamable-http',
        url: 'https://mcp.example.com/trends/mcp',
        secret_env: 'FIRECRAWL_API_KEY',
        timeout_sec: 20,
      },
    },
  },
  null,
  2,
)

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.method && init.method !== 'GET') {
    headers.set('Content-Type', 'application/json')
    headers.set('x-mcp-intent', 'mcp-keys.v1')
  }
  const resp = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  })
  const text = await resp.text()
  let parsed: Record<string, unknown> = {}
  try {
    parsed = text ? (JSON.parse(text) as Record<string, unknown>) : {}
  } catch {
    parsed = {}
  }
  if (!resp.ok) {
    const errObj = parsed.error as { message?: string } | undefined
    const detail = typeof parsed.detail === 'string' ? parsed.detail : undefined
    throw new Error(errObj?.message || detail || `请求失败（HTTP ${resp.status}）`)
  }
  return parsed as T
}

async function loadServers(start = offset.value): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const data = await apiFetch<{ items?: ExternalServer[]; total: number }>(`/mcp/external/servers?limit=${PAGE_SIZE}&offset=${start}`)
    if (start && !data.items?.length) return await loadServers(Math.max(0, start - PAGE_SIZE))
    offset.value = start
    total.value = data.total
    servers.value = data.items ?? []
  } catch (err) {
    error.value = err instanceof Error ? err.message : '外接 MCP 服务列表读取失败。'
  } finally {
    loading.value = false
  }
}

function fillSample() {
  jsonDraft.value = SAMPLE_JSON
  error.value = ''
}

async function submitImport() {
  error.value = ''
  notice.value = ''
  let parsed: unknown
  try {
    parsed = JSON.parse(jsonDraft.value)
  } catch {
    error.value = 'JSON 格式无效，请检查括号与引号后重试。'
    return
  }
  const obj = parsed as Record<string, unknown>
  const mcpServers = obj && typeof obj === 'object' && 'mcpServers' in obj ? obj.mcpServers : obj
  if (!mcpServers || typeof mcpServers !== 'object' || Array.isArray(mcpServers)) {
    error.value = '请提供包含 mcpServers 对象的标准 HTTP MCP JSON 配置。'
    return
  }

  // Client-side fast feedback for forbidden stdio fields
  for (const [name, cfg] of Object.entries(mcpServers as Record<string, unknown>)) {
    if (cfg && typeof cfg === 'object') {
      const c = cfg as Record<string, unknown>
      if ('command' in c || 'args' in c || 'env' in c || 'cwd' in c || String(c.type ?? '').toLowerCase() === 'stdio') {
        error.value = `服务 "${name}" 包含本地进程字段（command/args/stdio）。网页端仅支持 HTTP/HTTPS 协议，请先用 supergateway 转为 HTTP 后接入。`
        return
      }
    }
  }

  busy.value = true
  try {
    const res = await apiFetch<{ imported?: ExternalServer[]; errors?: { name: string; message: string }[] }>(
      '/mcp/external/import-json',
      {
        method: 'POST',
        body: JSON.stringify({ mcpServers, auto_sync: autoSync.value }),
      },
    )
    const okCount = res.imported?.length ?? 0
    const errList = res.errors ?? []
    if (okCount > 0) {
      notice.value = `成功导入 ${okCount} 个外部 HTTP MCP 服务${errList.length ? `（另有 ${errList.length} 项提示）` : ''}。`
      jsonDraft.value = ''
    }
    await loadServers(0)
    if (errList.length) {
      error.value = [error.value, ...errList.map(item => `${item.name}: ${item.message}`)].filter(Boolean).join('；')
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '导入失败，请核对配置。'
  } finally {
    busy.value = false
  }
}

async function syncServer(server: ExternalServer) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const updated = await apiFetch<ExternalServer>(`/mcp/external/servers/${server.id}/sync`, { method: 'POST' })
    await loadServers()
    if (updated.health_status !== 'healthy') throw new Error(updated.last_error || '同步失败，请稍后重试。')
    notice.value = `已重新探测并同步「${server.display_name}」工具清单。`
  } catch (err) {
    error.value = err instanceof Error ? err.message : '同步失败。'
  } finally {
    busy.value = false
  }
}

async function approveTool(server: ExternalServer, name: string, enabled: boolean) {
  busy.value = true
  notice.value = ''
  error.value = ''
  try {
    await apiFetch(`/mcp/external/servers/${server.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ expected_version: server.version, tools: [{ name, enabled, readonly: enabled }] }),
    })
    await loadServers()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '审批未完成，请刷新后核对。'
  } finally {
    busy.value = false
  }
}

async function toggleServer(server: ExternalServer) {
  busy.value = true
  error.value = ''
  try {
    await apiFetch(`/mcp/external/servers/${server.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ expected_version: server.version, enabled: !server.enabled }),
    })
    await loadServers()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '状态切换失败。'
  } finally {
    busy.value = false
  }
}

async function removeServer(server: ExternalServer) {
  busy.value = true
  error.value = ''
  try {
    await apiFetch(`/mcp/external/servers/${server.id}`, { method: 'DELETE' })
    notice.value = `已移除外接服务「${server.display_name}」。`
    await loadServers()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '删除失败。'
  } finally {
    busy.value = false
  }
}

onMounted(() => void loadServers())
</script>

<template>
  <section class="ext-mcp-stack" aria-label="外接 HTTP MCP 服务管理">
    <div class="ext-card">
      <div class="ext-card-head">
        <div>
          <h2>粘贴 HTTP <code>mcp.json</code> 批量接入</h2>
          <p class="ext-sub">仅放行 <code>streamable-http</code> / <code>sse</code> 协议，自动执行 SSRF 防护与密钥加密；严格拒绝本地 <code>command / args / stdio</code>。</p>
        </div>
        <button type="button" class="ext-btn" @click="fillSample">填入示例 JSON</button>
      </div>

      <div v-if="error" class="ext-alert is-danger" role="alert">{{ error }}</div>
      <div v-if="notice" class="ext-alert is-success" role="status">{{ notice }}</div>

      <label class="sr-only" for="ext-mcp-json">HTTP MCP JSON 配置</label>
      <textarea
        id="ext-mcp-json"
        v-model="jsonDraft"
        class="ext-json-input"
        rows="7"
        spellcheck="false"
        :disabled="busy"
        placeholder='粘贴 {"mcpServers": { "trends-hub": { "type": "streamable-http", "url": "https://..." } }}'
      ></textarea>

      <div class="ext-form-foot">
        <label class="ext-check">
          <input v-model="autoSync" type="checkbox" :disabled="busy" />
          <span>导入后立即执行一次 <code>tools/list</code> 探测</span>
        </label>
        <div class="ext-actions">
          <button type="button" class="ext-btn" :disabled="loading || busy" @click="loadServers()">刷新列表</button>
          <button type="button" class="ext-btn ext-btn-primary" :disabled="busy || !jsonDraft.trim()" @click="submitImport">
            {{ busy ? '导入并探测中…' : '校验并导入 HTTP MCP' }}
          </button>
        </div>
      </div>
    </div>

    <div class="ext-card">
      <div class="ext-card-head">
        <div>
          <h2>已接入外部 HTTP MCP 服务（{{ total }}）</h2>
          <p class="ext-sub">同步后请核对工具说明和参数，确认只读并批准，再启用服务。授权账号可通过 <code>external_mcp</code> 显式调用。</p>
        </div>
      </div>

      <p v-if="loading && !servers.length" class="ext-empty" role="status">正在读取外接 MCP 服务…</p>
      <p v-else-if="!servers.length" class="ext-empty">尚未接入任何外部 HTTP MCP 服务。可在上方粘贴标准 HTTP <code>mcp.json</code> 完成接入。</p>

      <div v-else class="ext-server-list">
        <article v-for="srv in servers" :key="srv.id" class="ext-server-item">
          <div class="ext-server-top">
            <div class="ext-server-title">
              <strong>{{ srv.display_name }}</strong>
              <code class="ext-slug">{{ srv.slug }}</code>
              <span :class="['ext-badge', srv.enabled ? 'is-ok' : 'is-muted']">{{ srv.enabled ? '已启用' : '已停用' }}</span>
              <span :class="['ext-badge', srv.health_status === 'healthy' ? 'is-ok' : srv.health_status === 'error' ? 'is-danger' : 'is-warn']">
                {{ srv.health_status }}
              </span>
            </div>
            <div class="ext-actions">
              <button type="button" class="ext-btn ext-btn-sm" :disabled="busy" @click="syncServer(srv)">同步工具</button>
              <button type="button" class="ext-btn ext-btn-sm" :disabled="busy" @click="toggleServer(srv)">{{ srv.enabled ? '停用' : '启用' }}</button>
              <button type="button" class="ext-btn ext-btn-sm ext-btn-danger" :disabled="busy" @click="removeServer(srv)">删除</button>
            </div>
          </div>
          <div class="ext-server-meta">
            <span>协议：<code>{{ srv.transport }}</code></span>
            <span>端点：<code>{{ srv.endpoint_url }}</code></span>
            <span>已发现工具：<strong>{{ srv.tools?.length ?? srv.tool_count ?? 0 }}</strong> 个</span>
          </div>
          <p v-if="srv.last_error" class="ext-err-line">最近异常：{{ srv.last_error }}</p>
          <details v-for="tool in srv.tools" :key="tool.name">
            <summary>{{ tool.namespaced_name || tool.name }} · {{ tool.enabled ? '已批准' : '未启用' }}</summary>
            <p>{{ tool.description }}</p>
            <pre class="schema-preview" tabindex="0">{{ JSON.stringify(tool.input_schema, null, 2) }}</pre>
            <button v-if="tool.enabled || (tool.read_only_hint && tool.destructive_hint === false)" class="ext-btn" type="button" :disabled="busy || loading" @click="approveTool(srv, tool.name, !tool.enabled)">
              {{ tool.enabled ? '撤销批准' : '确认只读并批准工具' }}
            </button>
            <span v-else>缺少明确的只读及非破坏性声明，无法批准。</span>
          </details>
        </article>
      </div>
      <nav v-if="total > PAGE_SIZE || offset" aria-label="服务分页">
        <button class="ext-btn" :disabled="busy || loading || !offset" @click="loadServers(offset - PAGE_SIZE)">上一页</button>
        <button class="ext-btn" :disabled="busy || loading || offset + PAGE_SIZE >= total" @click="loadServers(offset + PAGE_SIZE)">下一页</button>
      </nav>
    </div>
  </section>
</template>

<style scoped>
.schema-preview {
  max-height: min(42dvh, 360px);
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  padding: var(--space-16);
  font: var(--font-auxiliary)/1.7 var(--font-mono);
  tab-size: 2;
  font-variant-numeric: tabular-nums;
  background: var(--color-code-bg);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
}
.ext-mcp-stack { display: grid; gap: 16px; }
.ext-card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-panel); box-shadow: var(--shadow-card); padding: 18px 20px; display: grid; gap: 12px; }
.ext-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.ext-card-head h2 { margin: 0; font-size: 15px; font-weight: 700; color: var(--color-text); }
.ext-sub { margin: 4px 0 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.5; }
.ext-json-input { width: 100%; box-sizing: border-box; padding: 12px 14px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface-subtle); font-family: var(--font-mono); font-size: 12.5px; line-height: 1.55; color: var(--color-text); resize: vertical; }
.ext-json-input:focus { outline: none; border-color: var(--color-primary); background: var(--color-surface); box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent); }
.ext-form-foot { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.ext-check { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--color-secondary); cursor: pointer; }
.ext-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.ext-btn { padding: 7px 13px; border-radius: var(--radius-control); border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); font-size: 12.5px; font-weight: 600; cursor: pointer; transition: background-color 140ms var(--ease-micro), border-color 140ms var(--ease-micro), transform 110ms var(--ease-micro); }
.ext-btn:active:not(:disabled) { transform: scale(var(--press-scale)); }
.ext-btn:hover:not(:disabled) { background: var(--color-surface-subtle); border-color: var(--color-secondary); }
.ext-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ext-btn-primary { background: var(--color-primary); border-color: var(--color-primary); color: var(--color-on-primary); }
.ext-btn-primary:hover:not(:disabled) { background: var(--color-primary-hover); border-color: var(--color-primary-hover); }
.ext-btn-sm { padding: 4px 10px; font-size: 12px; }
.ext-btn-danger { color: var(--color-danger); border-color: var(--color-danger-border); }
.ext-btn-danger:hover:not(:disabled) { background: var(--color-danger-bg); }
.ext-alert { padding: 10px 12px; border-radius: 8px; font-size: 12.5px; line-height: 1.5; }
.ext-alert.is-danger { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.ext-alert.is-success { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }
.ext-empty { margin: 0; padding: 18px; text-align: center; background: var(--color-surface-subtle); border: 1px dashed var(--color-border-strong); border-radius: 8px; font-size: 13px; color: var(--color-secondary); }
.ext-server-list { display: grid; gap: 10px; }
.ext-server-item { padding: 14px 16px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); display: grid; gap: 8px; }
.ext-server-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.ext-server-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; color: var(--color-text); }
.ext-slug { padding: 2px 7px; border-radius: 6px; background: var(--color-border); font-size: 11.5px; color: var(--color-secondary); }
.ext-badge { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.ext-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ext-badge.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.ext-badge.is-danger { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.ext-badge.is-muted { background: var(--color-surface-subtle); color: var(--color-secondary); border: 1px solid var(--color-border-strong); }
.ext-server-meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; color: var(--color-secondary); word-break: break-all; }
.ext-err-line { margin: 0; font-size: 12px; color: var(--color-danger); }
</style>
