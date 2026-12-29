import { computed, ref } from 'vue'
import { resolveBaseUrl } from './analytics'

export interface ExternalMcpToolItem {
  name: string
  namespaced_name?: string
  enabled?: boolean
  description?: string
  input_schema: unknown
  read_only_hint: boolean
  destructive_hint: boolean
}

export interface ExternalMcpServerItem {
  id: string
  slug: string
  display_name: string
  transport: string
  endpoint_url: string
  secret_configured?: boolean
  enabled: boolean
  readonly_only: boolean
  health_status: string
  last_error: string | null
  last_synced_at: string | null
  version: number
  scope?: 'personal' | 'shared'
  is_owner?: boolean
  tool_count?: number
  tools?: ExternalMcpToolItem[]
}

export interface ExternalMcpVisibleTool {
  name: string
  description: string
  server: string
  readonly: boolean
  scope?: 'personal' | 'shared'
}

export const SAMPLE_HTTP_MCP_JSON = JSON.stringify(
  {
    mcpServers: {
      'my-http-mcp': {
        type: 'streamable-http',
        url: 'https://mcp.example.com/v1/mcp',
        headers: {
          Authorization: 'Bearer your_token_here',
        },
        timeout_sec: 20,
      },
    },
  },
  null,
  2,
)

export const SAMPLE_SECRET_ENV_MCP_JSON = JSON.stringify(
  {
    mcpServers: {
      'trends-hub': {
        type: 'streamable-http',
        url: 'https://mcp.firecrawl.dev/v2/mcp',
        secret_env: 'FIRECRAWL_API_KEY',
        timeout_sec: 20,
      },
    },
  },
  null,
  2,
)

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const baseUrl = resolveBaseUrl()
  const headers = new Headers(init.headers)
  if (init.method && init.method !== 'GET') {
    headers.set('Content-Type', 'application/json')
    headers.set('x-mcp-intent', 'mcp-keys.v1')
  }
  const resp = await fetch(`${baseUrl}/api/v1${path}`, {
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

export function validateHttpMcpJson(raw: string): Record<string, unknown> {
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    throw new Error('JSON 格式无效，请检查括号与引号后重试。')
  }
  const obj = parsed as Record<string, unknown>
  const mcpServers = obj && typeof obj === 'object' && 'mcpServers' in obj ? obj.mcpServers : obj
  if (!mcpServers || typeof mcpServers !== 'object' || Array.isArray(mcpServers)) {
    throw new Error('请提供包含 mcpServers 对象的标准 HTTP MCP JSON 配置。')
  }
  for (const [name, cfg] of Object.entries(mcpServers as Record<string, unknown>)) {
    if (cfg && typeof cfg === 'object') {
      const c = cfg as Record<string, unknown>
      if ('command' in c || 'args' in c || 'env' in c || 'cwd' in c || String(c.type ?? '').toLowerCase() === 'stdio') {
        throw new Error(
          `服务 "${name}" 包含本地进程字段（command/args/stdio）。网页端仅支持 HTTP/HTTPS 协议，请先用 supergateway 转为 HTTP 后接入。`,
        )
      }
    }
  }
  return mcpServers as Record<string, unknown>
}

export const externalMcpApi = {
  listServers(limit = 15, offset = 0) {
    return apiFetch<{ items?: ExternalMcpServerItem[]; total: number }>(
      `/mcp/external/servers?limit=${limit}&offset=${offset}`,
    )
  },
  importJson(mcpServers: Record<string, unknown>, autoSync = true) {
    return apiFetch<{ imported?: ExternalMcpServerItem[]; errors?: { name: string; message: string }[] }>(
      '/mcp/external/import-json',
      {
        method: 'POST',
        body: JSON.stringify({ mcpServers, auto_sync: autoSync }),
      },
    )
  },
  syncServer(serverId: string) {
    return apiFetch<ExternalMcpServerItem>(`/mcp/external/servers/${serverId}/sync`, { method: 'POST' })
  },
  updateServer(serverId: string, body: Record<string, unknown>) {
    return apiFetch<ExternalMcpServerItem>(`/mcp/external/servers/${serverId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
  },
  deleteServer(serverId: string) {
    return apiFetch<{ id: string; deleted: boolean }>(`/mcp/external/servers/${serverId}`, { method: 'DELETE' })
  },
  listVisibleTools() {
    return apiFetch<{ items?: ExternalMcpVisibleTool[] }>('/mcp/external/tools')
  },
  callVisibleTool(name: string, args: Record<string, unknown>) {
    return apiFetch<{ result: unknown; external_data: boolean }>('/mcp/external/tools/call', {
      method: 'POST',
      body: JSON.stringify({ name, arguments: args }),
    })
  },
}

// Singleton shared reactive store for workspace rail, composer, right inspector, and #/mcp?tab=external
const servers = ref<ExternalMcpServerItem[]>([])
const total = ref(0)
const visibleTools = ref<ExternalMcpVisibleTool[]>([])
const loading = ref(false)
const loaded = ref(false)
const error = ref('')

async function refreshAll(limit = 20, offset = 0): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [srvRes, toolRes] = await Promise.all([
      externalMcpApi.listServers(limit, offset),
      externalMcpApi.listVisibleTools().catch(() => ({ items: [] as ExternalMcpVisibleTool[] })),
    ])
    servers.value = srvRes.items ?? []
    total.value = srvRes.total ?? servers.value.length
    visibleTools.value = toolRes.items ?? []
    loaded.value = true
  } catch (err) {
    error.value = err instanceof Error ? err.message : '外接 MCP 状态读取失败。'
    loaded.value = true
  } finally {
    loading.value = false
  }
}

export function useExternalMcp() {
  const healthyCount = computed(() => servers.value.filter(s => s.health_status === 'healthy').length)
  const enabledCount = computed(() => servers.value.filter(s => s.enabled).length)
  const approvedToolCount = computed(() => visibleTools.value.length)

  return {
    servers,
    total,
    visibleTools,
    loading,
    loaded,
    error,
    healthyCount,
    enabledCount,
    approvedToolCount,
    refreshAll,
  }
}
