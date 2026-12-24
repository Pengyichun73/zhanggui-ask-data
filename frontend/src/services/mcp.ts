export interface McpStatus {
  implemented: boolean
  enabled: boolean
  sdk_version: string | null
  sdk_compatible: boolean
  database_configured: boolean
  key_management_enabled: boolean
  registered_tools: number
  registered_resources?: number
  registered_prompts?: number
  stage5_enabled?: boolean
  published_tools: number | null
  connection_verified: boolean
  console_read_enabled: boolean
  message: string
}

export interface McpTool {
  name: string
  description: string
  required_scope: string
  input_schema: Record<string, unknown>
}

export type McpKeyStatus = 'active' | 'revoked' | 'expired'

export interface McpKey {
  id: string
  label: string
  key_prefix: string
  scopes: string[]
  created_at?: string
  expires_at: string
  revoked_at: string | null
  last_used_at?: string | null
  active: boolean
  status?: McpKeyStatus
}

export interface McpKeyCounts {
  all: number
  active: number
  revoked: number
  expired: number
}

export interface McpKeyPage {
  items: McpKey[]
  total: number
  page: number
  page_size: number
  total_pages: number
  counts: McpKeyCounts
  next_cursor: string | null
}

export interface McpAuditItem {
  id: string
  credential_id: string
  tool_name: string
  scope: string
  outcome: string
  error_code: string | null
  duration_ms: number
  created_at: string
}
