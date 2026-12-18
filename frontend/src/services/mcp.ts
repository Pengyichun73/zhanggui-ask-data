export interface McpStatus {
  implemented: boolean
  enabled: boolean
  sdk_version: string | null
  sdk_compatible: boolean
  database_configured: boolean
  key_management_enabled: boolean
  registered_tools: number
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

export interface McpKey {
  id: string
  label: string
  key_prefix: string
  scopes: string[]
  expires_at: string
  revoked_at: string | null
  active: boolean
}
