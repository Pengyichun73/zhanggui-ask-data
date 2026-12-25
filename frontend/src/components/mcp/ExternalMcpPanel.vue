<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { resolveBaseUrl } from '../../services/analytics'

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
  tools?: { name: string; enabled?: boolean; description?: string }[]
}

const baseUrl = resolveBaseUrl()
const servers = ref<ExternalServer[]>([])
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
        headers: {
          Authorization: 'Bearer sk-replace-me',
        },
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

async function loadServers() {
  loading.value = true
  error.value = ''
  try {
    const data = await apiFetch<{ items?: ExternalServer[] }>('/mcp/external/servers?limit=50')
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
    if (errList.length) {
      error.value = errList.map(item => `${item.name}: ${item.message}`).join('；')
    }
    await loadServers()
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
    await apiFetch(`/mcp/external/servers/${server.id}/sync`, { method: 'POST' })
    notice.value = `已重新探测并同步「${server.display_name}」工具清单。`
    await loadServers()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '同步失败。'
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
          <button type="button" class="ext-btn" :disabled="loading || busy" @click="loadServers">刷新列表</button>
          <button type="button" class="ext-btn ext-btn-primary" :disabled="busy || !jsonDraft.trim()" @click="submitImport">
            {{ busy ? '导入并探测中…' : '校验并导入 HTTP MCP' }}
          </button>
        </div>
      </div>
    </div>

    <div class="ext-card">
      <div class="ext-card-head">
        <div>
          <h2>已接入外部 HTTP MCP 服务（{{ servers.length }}）</h2>
          <p class="ext-sub">启用且同步成功的工具将以 <code>ext__slug__tool</code> 命名空间挂载至 AI 工作台自动路由。</p>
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
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.ext-mcp-stack { display: grid; gap: 16px; }
.ext-card { background: #ffffff; border: 1px solid rgba(15, 23, 42, 0.09); border-radius: 12px; padding: 18px 20px; display: grid; gap: 12px; }
.ext-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.ext-card-head h2 { margin: 0; font-size: 15px; font-weight: 700; color: #0f172a; }
.ext-sub { margin: 4px 0 0; font-size: 12.5px; color: #64748b; line-height: 1.5; }
.ext-json-input { width: 100%; box-sizing: border-box; padding: 12px 14px; border: 1px solid #cbd5e1; border-radius: 8px; background: #f8fafc; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; line-height: 1.55; color: #0f172a; resize: vertical; }
.ext-json-input:focus { outline: none; border-color: #2563eb; background: #ffffff; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12); }
.ext-form-foot { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.ext-check { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; color: #334155; cursor: pointer; }
.ext-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.ext-btn { padding: 7px 13px; border-radius: 8px; border: 1px solid #cbd5e1; background: #ffffff; color: #0f172a; font-size: 12.5px; font-weight: 600; cursor: pointer; }
.ext-btn:hover:not(:disabled) { background: #f8fafc; border-color: #94a3b8; }
.ext-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ext-btn-primary { background: #2563eb; border-color: #2563eb; color: #ffffff; }
.ext-btn-primary:hover:not(:disabled) { background: #1d4ed8; border-color: #1d4ed8; }
.ext-btn-sm { padding: 4px 10px; font-size: 12px; }
.ext-btn-danger { color: #b91c1c; border-color: #fecaca; }
.ext-btn-danger:hover:not(:disabled) { background: #fef2f2; }
.ext-alert { padding: 10px 12px; border-radius: 8px; font-size: 12.5px; line-height: 1.5; }
.ext-alert.is-danger { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; }
.ext-alert.is-success { background: #ecfdf5; border: 1px solid #a7f3d0; color: #047857; }
.ext-empty { margin: 0; padding: 18px; text-align: center; background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 8px; font-size: 13px; color: #64748b; }
.ext-server-list { display: grid; gap: 10px; }
.ext-server-item { padding: 14px 16px; border: 1px solid #e2e8f0; border-radius: 10px; background: #f8fafc; display: grid; gap: 8px; }
.ext-server-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.ext-server-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; color: #0f172a; }
.ext-slug { padding: 2px 7px; border-radius: 6px; background: #e2e8f0; font-size: 11.5px; color: #334155; }
.ext-badge { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.ext-badge.is-ok { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
.ext-badge.is-warn { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.ext-badge.is-danger { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
.ext-badge.is-muted { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
.ext-server-meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; color: #475569; word-break: break-all; }
.ext-err-line { margin: 0; font-size: 12px; color: #b91c1c; }
</style>
