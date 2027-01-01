<script setup lang="ts">
import { computed, defineAsyncComponent, watch, onMounted, onScopeDispose, ref } from 'vue'
import { PlatformApi } from '../services/api'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import AppSelect from '../components/AppSelect.vue'
import { prefersReducedMotion } from '../services/motion'
import Icon from '../components/Icon.vue'
import CodeBlock from '../components/blocks/CodeBlock.vue'
import CountUpNumber from '../components/ui/CountUpNumber.vue'
import { useSlidingIndicator } from '../services/sliding-indicator'
import { resolveBaseUrl } from '../services/analytics'
import type { McpAuditItem, McpKey, McpKeyCounts, McpStatus, McpTool } from '../services/mcp'

const api = new PlatformApi(resolveBaseUrl())
function readSectionFromHash(): string {
  const query = window.location.hash.split('?')[1] ?? ''
  const tab = new URLSearchParams(query).get('tab')
  if (tab && ['connect', 'tools', 'external', 'audit'].includes(tab)) return tab
  return 'connect'
}
const section = ref(readSectionFromHash())
const sectionNav = ref<HTMLElement>()
const sectionIndicator = useSlidingIndicator(sectionNav, 'button[aria-pressed="true"]', [section])
const ExternalMcpPanel = defineAsyncComponent(() => import('../components/mcp/ExternalMcpPanel.vue'))
const AuditTable = defineAsyncComponent(() => import('../components/mcp/AuditTable.vue'))
const KeyList = defineAsyncComponent(() => import('../components/mcp/KeyList.vue'))
const externalVisited = ref(section.value === 'external')
watch(section, value => { if (value === 'external') externalVisited.value = true })
const onHashSync = () => {
  const next = readSectionFromHash()
  if (window.location.hash.startsWith('#/mcp') && next !== section.value) {
    section.value = next
  }
}
window.addEventListener('hashchange', onHashSync)
const status = ref<McpStatus | null>(null)
const tools = ref<McpTool[]>([])
const keys = ref<McpKey[]>([])
const keyStatus = ref<'all' | 'active' | 'revoked' | 'expired'>('all')
const keySearch = ref('')
const keyPage = ref(1)
const keyPageSize = 4
const keyTotal = ref(0)
const keyTotalPages = ref(1)
const keyCounts = ref<McpKeyCounts>({ all: 0, active: 0, revoked: 0, expired: 0 })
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
const countsReady = ref(false)
const activeKeyCount = computed(() => countsReady.value ? keyCounts.value.active : null)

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

function onTemplateCopied() {
  copyMessage.value = '已复制客户端配置模板，请将个人 Key 注入环境变量 ZHANGGUI_MCP_KEY。'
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

interface ToolFieldDoc {
  name: string
  type: string
  required: boolean
  desc: string
  example: unknown
}

const presetToolFieldDocs: Record<string, ToolFieldDoc[]> = {
  catalog_list_categories: [
    { name: 'domain', type: 'string | null', required: false, desc: '可选领域标识（如 network / sports），留空返回全部类目', example: null },
  ],
  catalog_search: [
    { name: 'q', type: 'string', required: false, desc: '搜索关键词（商品名、品牌、型号或特征词）', example: '路由器' },
    { name: 'limit', type: 'integer', required: false, desc: '每页返回条数（1–100，默认 15）', example: 5 },
    { name: 'offset', type: 'integer', required: false, desc: '分页偏移量（默认 0）', example: 0 },
    { name: 'sort', type: 'enum', required: false, desc: '排序方式：name_asc | model_asc | brand_asc | completeness_desc', example: 'completeness_desc' },
  ],
  catalog_get_sku: [
    { name: 'sku_id', type: 'string', required: true, desc: '商品 SKU 唯一标识（如 sku-tenda-ac8-v5 / sku-decathlon-nbr-yoga-mat-10mm）', example: 'sku-tenda-ac8-v5' },
  ],
  catalog_get_documents: [
    { name: 'sku_id', type: 'string', required: true, desc: '要查询归档资料关联的商品 SKU 标识', example: 'sku-tenda-ac8-v5' },
  ],
  catalog_compare_skus: [
    { name: 'sku_ids', type: 'string[]', required: true, desc: '2 至 4 个同类商品 SKU 标识列表，用于确定性规格差异对比', example: ['sku-tenda-ac8-v5', 'sku-asus-rt-ac68u'] },
  ],
  platform_list_sessions: [
    { name: 'limit', type: 'integer', required: false, desc: '单次返回的会话条数（1–100，默认 20）', example: 10 },
  ],
  platform_get_run: [
    { name: 'run_id', type: 'uuid', required: true, desc: '本人任务的 UUID 编号（可先通过 ai_submit_task 获取）', example: '00000000-0000-0000-0000-000000000000' },
  ],
  ai_create_session: [
    { name: 'mode', type: 'enum', required: false, desc: '会话模式：auto（统一智能路由）| knowledge | analytics | service', example: 'auto' },
  ],
  ai_create_service_case: [
    { name: 'session_id', type: 'string', required: true, desc: '本人会话 ID（由 ai_create_session 返回）', example: '替换为本人会话ID' },
    { name: 'idempotency_key', type: 'string', required: true, desc: '幂等请求键（防重复创建，如 case-debug-001）', example: 'mcp-case-debug-001' },
    { name: 'catalog_sku_hint', type: 'string | null', required: false, desc: '可选关联商品 SKU 标识，用于限定手册范围', example: 'sku-tenda-ac8-v5' },
  ],
  ai_submit_task: [
    { name: 'session_id', type: 'string', required: true, desc: '本人会话 ID（由 ai_create_session 返回）', example: '替换为本人会话ID' },
    { name: 'query', type: 'string', required: true, desc: '自然语言提问内容（知识问答/非金额问数/只读客服咨询）', example: 'Tenda AC8 V5.0 有几个 WAN/LAN 网口？' },
    { name: 'mode', type: 'enum', required: false, desc: '执行模式：auto | knowledge | analytics | service', example: 'auto' },
    { name: 'idempotency_key', type: 'string', required: true, desc: '幂等键（每次新提问请更换唯一字符串）', example: 'mcp-run-debug-001' },
  ],
  ai_get_task: [
    { name: 'run_id', type: 'uuid', required: true, desc: '本人 AI 任务 UUID，返回状态、回答与引用结果', example: '00000000-0000-0000-0000-000000000000' },
  ],
  ai_submit_input: [
    { name: 'session_id', type: 'string', required: true, desc: '任务所属的本人会话 ID', example: '替换为本人会话ID' },
    { name: 'interaction_id', type: 'string', required: true, desc: '任务处于 waiting_input 时返回的交互 ID', example: '替换为交互ID' },
    { name: 'interaction_version', type: 'integer', required: true, desc: '当前交互版本号（必须 >= 1，防过期覆盖）', example: 1 },
    { name: 'text', type: 'string', required: true, desc: '用户补充的澄清内容（如具体订单号或商品型号）', example: '补充的订单号或具体型号' },
    { name: 'idempotency_key', type: 'string', required: true, desc: '本次续接提交的唯一幂等键', example: 'mcp-input-debug-001' },
  ],
  ai_cancel_task: [
    { name: 'run_id', type: 'uuid', required: true, desc: '要取消的本人未完成任务 UUID', example: '00000000-0000-0000-0000-000000000000' },
  ],
  knowledge_list_documents: [
    { name: 'limit', type: 'integer', required: false, desc: '每页返回归档文档数（1–100，默认 20）', example: 10 },
    { name: 'offset', type: 'integer', required: false, desc: '分页偏移量（默认 0）', example: 0 },
    { name: 'query', type: 'string | null', required: false, desc: '按文档标题过滤的关键词（可选）', example: 'Tenda' },
  ],
  knowledge_get_original_access: [
    { name: 'document_id', type: 'sha256', required: true, desc: '64 位十六进制文档 ID（来自 knowledge_list_documents）', example: '替换为64位文档ID' },
    { name: 'revision_id', type: 'sha256', required: true, desc: '64 位十六进制已发布修订 ID', example: '替换为64位修订ID' },
    { name: 'run_id', type: 'string', required: true, desc: '引用过该文档的本人任务 ID（用于归属校验）', example: '替换为本人任务ID' },
    { name: 'page', type: 'integer | null', required: false, desc: '目标页码（从 1 开始，可选）', example: 1 },
  ],
  knowledge_get_figure: [
    { name: 'figure_id', type: 'sha256', required: true, desc: '64 位十六进制图示 ID', example: '替换为64位图示ID' },
    { name: 'run_id', type: 'string', required: true, desc: '引用过该图示的本人任务 ID（用于归属校验）', example: '替换为本人任务ID' },
  ],
}

function stripJsonComments(input: string): string {
  let out = ''
  let inString = false
  let escaped = false
  let i = 0
  while (i < input.length) {
    const ch = input[i]!
    const next = input[i + 1]
    if (inString) {
      out += ch
      if (escaped) escaped = false
      else if (ch === '\\') escaped = true
      else if (ch === '"') inString = false
      i += 1
      continue
    }
    if (ch === '"') {
      inString = true
      out += ch
      i += 1
      continue
    }
    if (ch === '/' && next === '/') {
      i += 2
      while (i < input.length && input[i] !== '\n') i += 1
      continue
    }
    if (ch === '/' && next === '*') {
      i += 2
      while (i < input.length && !(input[i] === '*' && input[i + 1] === '/')) i += 1
      i += 2
      continue
    }
    out += ch
    i += 1
  }
  return out.replace(/,\s*([}\]])/g, '$1')
}

function sampleValueFromSchema(schema: unknown, key = ''): unknown {
  if (!schema || typeof schema !== 'object') return ''
  const s = schema as Record<string, unknown>
  if (s.default !== undefined) return s.default
  if (Array.isArray(s.enum) && s.enum.length > 0) return s.enum[0]
  const anyOf = Array.isArray(s.anyOf) ? s.anyOf : null
  if (anyOf) {
    const nonNull = anyOf.find(item => item && typeof item === 'object' && (item as Record<string, unknown>).type !== 'null')
    if (nonNull) return sampleValueFromSchema(nonNull, key)
  }
  const type = s.type
  if (type === 'integer' || type === 'number') return typeof s.minimum === 'number' ? s.minimum : 1
  if (type === 'boolean') return false
  if (type === 'array') return [sampleValueFromSchema(s.items, key)]
  if (type === 'object') return {}
  if (key.includes('uuid') || key === 'run_id') return '00000000-0000-0000-0000-000000000000'
  return `请填写_${key || '参数'}`
}

function fieldsForTool(tool: McpTool | null | undefined): ToolFieldDoc[] {
  if (!tool) return []
  const preset = presetToolFieldDocs[tool.name]
  if (preset) return preset
  const schema = (tool.input_schema && typeof tool.input_schema === 'object' ? tool.input_schema : {}) as Record<string, unknown>
  const props = (schema.properties && typeof schema.properties === 'object' ? schema.properties : {}) as Record<string, unknown>
  const requiredSet = new Set(Array.isArray(schema.required) ? schema.required.filter((x): x is string => typeof x === 'string') : [])
  return Object.entries(props).map(([name, raw]) => {
    const prop = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
    const rawType = typeof prop.type === 'string' ? prop.type : (Array.isArray(prop.anyOf) ? 'any' : 'string')
    return {
      name,
      type: rawType,
      required: requiredSet.has(name),
      desc: typeof prop.description === 'string' && prop.description.trim() ? prop.description.trim() : `字段 ${name}`,
      example: sampleValueFromSchema(prop, name),
    }
  })
}

const selectedToolFields = computed<ToolFieldDoc[]>(() => fieldsForTool(selectedToolMeta.value))

function buildToolDebugArguments(tool: McpTool | null | undefined): string {
  const fields = fieldsForTool(tool)
  if (!fields.length) return '{\n  // 该工具无需必填参数，可直接执行\n}'
  const lines = ['{']
  fields.forEach((field, idx) => {
    const comma = idx < fields.length - 1 ? ',' : ''
    const reqTag = field.required ? '必填' : '选填'
    const encoded = JSON.stringify(field.example)
    lines.push(`  "${field.name}": ${encoded}${comma} // [${reqTag}] ${field.desc}`)
  })
  lines.push('}')
  return lines.join('\n')
}

function formatJsonArguments() {
  callError.value = ''
  try {
    const parsed = JSON.parse(stripJsonComments(callArguments.value))
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('参数必须是 JSON 对象。')
    }
    callArguments.value = JSON.stringify(parsed, null, 2)
  } catch {
    callError.value = '请检查 JSON 格式，参数须为对象。'
  }
}

function fillSampleForSelectedTool() {
  callArguments.value = buildToolDebugArguments(selectedToolMeta.value)
  callError.value = ''
}

function selectToolForDebug(tool: McpTool) {
  selectedTool.value = tool.name
  callArguments.value = buildToolDebugArguments(tool)
  callError.value = ''
  const panel = document.getElementById('mcp-console-panel')
  panel?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' })
}

watch(
  [selectedTool, tools],
  () => {
    const current = tools.value.find(item => item.name === selectedTool.value)
    if (current) callArguments.value = buildToolDebugArguments(current)
  },
  { immediate: true },
)

let disposed = false
const controller = new AbortController()
function message(value: unknown) {
  if (value instanceof Error && 'status' in value) {
    if (value.status === 401 || value.status === 403) return '请核对登录状态及当前操作权限。'
    if (value.status === 409) return '状态已变化，请刷新后核对。'
  }
  return '请求未完成，请重新读取状态。'
}

async function readKeys() {
  const value = await api.getMcpKeys(
    { status: keyStatus.value, q: keySearch.value.trim() || undefined, page: keyPage.value, page_size: keyPageSize },
    controller.signal,
  )
  if (disposed) return
  keys.value = value.items
  keyTotal.value = value.total ?? value.items.length
  keyTotalPages.value = value.total_pages ?? 1
  if (value.counts) keyCounts.value = value.counts
  countsReady.value = !!value.counts
  cursor.value = value.next_cursor
  issuanceUncertain.value = false
}

async function onKeyFilterChange(next: 'all' | 'active' | 'revoked' | 'expired') {
  keyStatus.value = next
  keyPage.value = 1
  try { await readKeys() } catch (value) { if (!disposed) keyError.value = message(value) }
}

async function onKeySearchChange(next: string) {
  keySearch.value = next
  keyPage.value = 1
  try { await readKeys() } catch (value) { if (!disposed) keyError.value = message(value) }
}

async function onKeyPageChange(next: number) {
  keyPage.value = next
  try { await readKeys() } catch (value) { if (!disposed) keyError.value = message(value) }
}

async function deleteKey(key: McpKey) {
  if (busy.value || loading.value) return
  busy.value = true
  keyError.value = ''
  try {
    await api.deleteMcpKey(key.id)
    if (!disposed) {
      if (keys.value.length <= 1 && keyPage.value > 1) keyPage.value -= 1
      await readKeys()
    }
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    busy.value = false
  }
}

async function purgeInactiveKeys() {
  if (busy.value || loading.value) return
  busy.value = true
  keyError.value = ''
  try {
    await api.purgeRevokedMcpKeys(true)
    if (!disposed) {
      keyPage.value = 1
      await readKeys()
    }
  } catch (value) {
    if (!disposed) keyError.value = message(value)
  } finally {
    busy.value = false
  }
}

async function refresh() {
  if (loading.value || busy.value) return
  loading.value = true
  error.value = ''
  keyError.value = ''
  status.value = null
  countsReady.value = false
  auditLogs.value = []
  auditNote.value = '审计记录尚未取得。'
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

const pendingRevoke = ref<McpKey>()
async function revoke() {
  const key = pendingRevoke.value
  if (busy.value || loading.value || !key || key.revoked_at) return
  pendingRevoke.value = undefined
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
  if (keyPage.value < keyTotalPages.value) await onKeyPageChange(keyPage.value + 1)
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
    argumentsValue = JSON.parse(stripJsonComments(callArguments.value))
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
    callError.value = value instanceof SyntaxError ? 'JSON 格式错误，请检查引号和括号。' : value instanceof Error ? value.message : '请核对参数。'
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
        if (!disposed && audits.available) {
          auditLogs.value = audits.items
          auditNote.value = ''
        }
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
  window.removeEventListener('hashchange', onHashSync)
  controller.abort()
  issuedKey.value = ''
  callKey.value = ''
  callResult.value = ''
})
</script>

<template>
  <section class="page-view mcp-page" data-private-view>
    <header class="page-heading">
      <div class="heading-main">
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
        <a class="mcp-btn" href="#/workspace">← 返回工作台</a>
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

    <nav ref="sectionNav" class="mcp-section-switch has-sliding-indicator" aria-label="MCP 功能分组">
      <span
        class="sliding-indicator mcp-section-indicator"
        :class="{ 'is-animated': sectionIndicator.animated.value }"
        :style="sectionIndicator.style.value"
        aria-hidden="true"
      ></span>
      <button v-for="item in [{id: 'connect', title: '快速接入与凭据'}, {id: 'tools', title: '工具与在线调试'}, {id: 'external', title: '个人 HTTP MCP 资源库'}, {id: 'audit', title: '调用审计'}]" :key="item.id" type="button" class="button secondary" :aria-pressed="section === item.id" @click="section = item.id">{{ item.title }}</button>
    </nav>
    <p v-if="issuedKey && section !== 'connect'" role="status">新凭据尚未关闭，请返回快速接入页保存后隐藏。</p>
    <section v-show="section === 'connect'" class="mcp-stats-grid" aria-label="MCP 运行概览">
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">服务状态</span>
        <strong :class="['mcp-stat-value', { 'is-live-text': status?.enabled }]">
          {{ loading ? '读取中' : !status ? '未取得' : status.enabled ? '已启用' : '未启用' }}
        </strong>
        <span class="mcp-stat-sub">
          SDK {{ status?.sdk_version ?? '—' }} · {{ status?.sdk_compatible ? '版本匹配' : '待核对' }}
        </span>
      </article>
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">有效 API Key</span>
        <strong class="mcp-stat-value tabular"><CountUpNumber v-if="activeKeyCount !== null" :value="activeKeyCount" suffix=" / 3" /><template v-else>未取得</template></strong>
        <span class="mcp-stat-sub">
          {{ !status ? '等待服务状态' : status.key_management_enabled ? '按服务端统计' : '凭据管理未开启' }}
        </span>
      </article>
      <article class="mcp-panel mcp-stat-card">
        <span class="mcp-stat-label">已开放工具</span>
        <strong class="mcp-stat-value tabular"><CountUpNumber v-if="status" :value="status.registered_tools ?? tools.length" /><template v-else>未取得</template></strong>
        <span class="mcp-stat-sub">
          Resources {{ status?.registered_resources ?? '—' }} · Prompts {{ status?.registered_prompts ?? '—' }}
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
        <code class="stat-url" tabindex="0">{{ mcpEndpointUrl }}</code>
      </article>
    </section>

    <div v-show="section === 'connect'" class="mcp-main-grid">
      <section class="mcp-panel mcp-card" aria-labelledby="mcp-keys-heading">
        <div class="card-head">
          <div>
            <h2 id="mcp-keys-heading">个人 API 密钥管理</h2>
            <p class="mcp-card-sub">每个账号最多同时持有 3 把有效密钥；完整明文仅在创建成功时展示一次。</p>
          </div>
          <span v-if="activeKeyCount !== null" class="mcp-badge neutral mono">{{ activeKeyCount }} / 3</span>
        </div>

        <p v-if="!status" class="muted-small" role="status">
          {{ loading ? '正在读取凭据管理状态…' : '未取得凭据管理状态，请刷新。' }}
        </p>
        <div v-else-if="!status.key_management_enabled" class="empty-hint-box">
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

          <div v-if="issuedKey && section === 'connect'" class="mcp-issued">
            <div class="mcp-issued-top">
              <strong role="status">新密钥已创建（仅本次展示）</strong>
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
            <code class="mcp-issued-code" translate="no" tabindex="0">{{ issuedKey }}</code>
            <p class="muted-small">
              请立即保存至客户端环境变量 <code>ZHANGGUI_MCP_KEY</code>；离开此页后无法再次查看明文。
            </p>
          </div>

          <form :aria-busy="busy" class="mcp-key-form" @submit.prevent="createKey">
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
        </template>
      </section>

      <section class="mcp-panel mcp-card" aria-labelledby="mcp-existing-keys-heading">
        <div class="card-head">
          <div>
            <h2 id="mcp-existing-keys-heading">已有 API 凭据</h2>
            <p class="mcp-card-sub">每页最多展示 4 条，支持按状态筛选、撤销有效密钥及永久删除失效旧密钥。</p>
          </div>
          <span v-if="countsReady" class="mcp-badge neutral mono">匹配 {{ keyTotal }} 条</span>
        </div>
        <p v-if="!countsReady" class="muted-small">{{ loading ? '正在读取本人凭据…' : status && !status.key_management_enabled ? '凭据管理未开启。' : '尚未取得本人凭据，请刷新状态。' }}</p>
        <KeyList v-else
          v-model:pending-revoke="pendingRevoke"
          :keys="keys"
          :counts="keyCounts"
          :status-filter="keyStatus"
          :search-query="keySearch"
          :page="keyPage"
          :total-pages="keyTotalPages"
          :total="keyTotal"
          :busy="busy"
          :loading="loading"
          @update:status-filter="onKeyFilterChange"
          @update:search-query="onKeySearchChange"
          @page-change="onKeyPageChange"
          @revoke="revoke"
          @delete="deleteKey"
          @purge="purgeInactiveKeys"
        />
      </section>
    </div>

    <div v-show="section === 'connect'" class="mcp-main-grid" style="margin-top: 16px;">
      <section class="mcp-panel mcp-card" aria-labelledby="mcp-templates-heading">
        <div>
          <h2 id="mcp-templates-heading">外部客户端快速接入</h2>
          <p class="mcp-card-sub">
            选择你的 AI 客户端并复制配置，通过环境变量 <code>ZHANGGUI_MCP_KEY</code> 注入上方创建的 API Key。
          </p>
        </div>

        <div class="mode-tabs" role="group" aria-label="选择客户端类型">
          <button type="button" :aria-pressed="clientKind === 'antigravity'" :class="{ active: clientKind === 'antigravity' }" @click="clientKind = 'antigravity'">
            Antigravity
          </button>
          <button type="button" :aria-pressed="clientKind === 'cursor'" :class="{ active: clientKind === 'cursor' }" @click="clientKind = 'cursor'">
            Cursor
          </button>
          <button type="button" :aria-pressed="clientKind === 'claude'" :class="{ active: clientKind === 'claude' }" @click="clientKind = 'claude'">
            Claude Desktop
          </button>
          <button type="button" :aria-pressed="clientKind === 'codex'" :class="{ active: clientKind === 'codex' }" @click="clientKind = 'codex'">
            Codex
          </button>
        </div>

        <CodeBlock
          :code="clientTemplate"
          :language="clientFormatLabel"
          aria-label="MCP 客户端接入配置模板"
          @copied="onTemplateCopied"
        />

        <p v-if="copyMessage" class="copy-feedback" role="status">
          <Icon name="check" :size="13" />
          <span>{{ copyMessage }}</span>
        </p>
      </section>

      <section class="mcp-panel mcp-card" aria-label="安全边界与接入说明">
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
                <CodeBlock
                  :code="JSON.stringify(tool.input_schema, null, 2)"
                  language="json"
                  :aria-label="`${tool.name} 输入参数 Schema`"
                  compact
                />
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
              <label for="mcp-args-input">JSON 参数（支持 `//` 中文注释，调用时自动剥离）</label>
              <div class="field-label-actions">
                <button type="button" class="link-btn" :disabled="calling" @click="fillSampleForSelectedTool">
                  填入带注释示例
                </button>
                <button type="button" class="link-btn" :disabled="calling" @click="formatJsonArguments">
                  转为纯 JSON
                </button>
              </div>
            </div>
            <div class="input-box">
              <textarea
                id="mcp-args-input"
                v-model="callArguments"
                rows="6"
                maxlength="16384"
                spellcheck="false"
                :disabled="calling"
              />
            </div>
            <div v-if="selectedToolFields.length" class="tool-fields-guide" aria-label="参数字段中文速查表">
              <div class="tool-fields-head">
                <span>参数字段中文速查</span>
                <small>{{ selectedToolFields.length }} 个字段</small>
              </div>
              <ul class="tool-fields-list">
                <li v-for="field in selectedToolFields" :key="field.name">
                  <div class="tf-row-top">
                    <code class="tf-name">{{ field.name }}</code>
                    <span :class="['tf-badge', field.required ? 'is-req' : 'is-opt']">
                      {{ field.required ? '必填' : '选填' }}
                    </span>
                    <span class="tf-type mono">{{ field.type }}</span>
                  </div>
                  <p class="tf-desc">{{ field.desc }}</p>
                </li>
              </ul>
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
            <button :class="['mcp-btn', 'mcp-btn-primary', 'btn-loading-wrap', { 'is-loading': calling }]" type="submit" :disabled="calling || !callKey" :aria-busy="calling || undefined">
              <span class="btn-loading-label">执行调用</span>
              <span v-if="calling" class="btn-loading-overlay" aria-hidden="true">
                <span class="btn-spinner"></span>
                <span>调用中…</span>
              </span>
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
        <CodeBlock
          v-if="callResult && section === 'tools'"
          :code="callResult"
          language="json"
          aria-label="工具返回结果"
        />
      </section>
    </div>

    <ExternalMcpPanel v-if="externalVisited" v-show="section === 'external'" />

    <section v-show="section === 'audit'" class="mcp-panel mcp-card" aria-labelledby="mcp-audit-heading">
      <div class="card-head">
        <div>
          <h2 id="mcp-audit-heading">本人 MCP 调用审计（最近 20 条）</h2>
          <p class="mcp-card-sub">记录通过外部客户端或在线控制台发起的本人工具调用。</p>
        </div>
        <span v-if="!auditNote && !loading" class="mcp-badge neutral mono">{{ auditLogs.length }} 条</span>
      </div>
      <p v-if="loading" role="status">正在读取本人审计记录…</p>
      <div v-else-if="auditNote" class="empty-hint-box">
        <p class="muted-small">{{ auditNote }}</p>
      </div>
      <div v-else-if="!auditLogs.length" class="empty-hint-box">
        <p class="muted-small">暂无调用记录；通过外部客户端或上方调试面板调用工具后会在此展示。</p>
      </div>
      <AuditTable v-else-if="section === 'audit'" :audit-logs="auditLogs" />
    </section>
  </section>
</template>

<style scoped>
.mcp-section-switch {
  position: relative;
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  background: var(--color-surface-subtle);
  width: fit-content;
  max-width: 100%;
}
.mcp-section-switch > button {
  position: relative;
  z-index: 1;
  border-color: transparent;
  background: transparent;
  box-shadow: none;
}
.mcp-section-switch > button[aria-pressed="true"] {
  color: var(--color-primary);
  border-color: transparent;
  background: transparent;
  font-weight: 600;
}
.mcp-section-indicator {
  border-radius: var(--radius-small);
  background: var(--color-surface);
  border: 1px solid var(--color-primary-border);
  box-shadow: var(--shadow-card), var(--rim-light);
}
.mcp-page {
  container: mcp-page / inline-size;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  max-width: 1260px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
  min-width: 0;
}

.mcp-panel {
  min-width: 0;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel, 12px);
  box-shadow: var(--shadow-card);
}

.mcp-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.mcp-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
}
.mcp-btn-primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.mcp-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}
.mcp-btn-danger-outline:hover:not(:disabled) {
  background: var(--color-danger-bg);
  border-color: var(--color-danger-border);
  color: var(--color-danger);
}
.mcp-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 13px;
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
  font-size: 13px;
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
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-success) 18%, transparent);
}
.mcp-badge.completed {
  background: var(--color-success-bg);
  color: var(--color-success);
  border-color: var(--color-success-border);
}
.mcp-badge.failed {
  background: var(--color-danger-bg);
  color: var(--color-danger);
  border-color: var(--color-danger-border);
}
.mcp-badge.neutral {
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border-color: var(--color-border);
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
  font-size: 13px;
  font-weight: 700;
  color: var(--color-primary);
  letter-spacing: 0.02em;
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text);
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary);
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
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  border-left: 4px solid var(--color-danger);
  color: var(--color-danger);
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.mcp-alert-warn {
  background: var(--color-warning-bg);
  border-color: var(--color-warning-border);
  border-left-color: var(--color-warning);
  color: var(--color-warning);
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
  background: color-mix(in srgb, var(--color-shadow) 6%, transparent);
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
  border: 1px solid var(--color-border-strong);
  background: var(--color-canvas);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.mini-copy-btn:hover {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.mcp-stat-label {
  font-size: 13px;
  color: var(--color-muted);
  font-weight: 500;
}
.mcp-stat-value {
  font-size: 21px;
  font-weight: 700;
  color: var(--color-text);
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
}
.mcp-stat-value.is-live-text {
  color: var(--color-success);
}
.mcp-stat-endpoint {
  font-size: 16px;
}
.mcp-stat-sub {
  font-size: 13px;
  color: var(--color-secondary);
  overflow-wrap: anywhere;
}

.mcp-page code {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 13px;
  background: var(--color-surface-subtle);
  padding: 1px 5px;
  border-radius: 4px;
  color: var(--color-text);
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
  color: var(--color-text);
}
.mcp-card-sub {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--color-secondary);
}

.empty-hint-box {
  padding: 14px 16px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
  border: 1px dashed var(--color-border-strong);
}

.mcp-issued {
  padding: 14px 16px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  border-left: 4px solid var(--color-primary);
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
  color: var(--color-primary-hover);
  font-size: 13.5px;
}
.mcp-page .stat-url, .mcp-page .mcp-issued-code {
  max-width: 100%;
  min-width: 0;
  white-space: nowrap;
  overflow-x: auto;
  display: block;
}
.mcp-issued-code {
  display: block;
  padding: 10px 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-primary-border);
  border-radius: var(--radius-chip, 6px);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 13px;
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
  font-size: 13px;
  font-weight: 500;
  color: var(--color-secondary);
}
.field-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.field-label-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.tool-fields-guide {
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: grid;
  gap: 8px;
}
.tool-fields-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
  font-weight: 700;
  color: var(--color-secondary);
}
.tool-fields-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 6px;
}
.tool-fields-list li {
  padding: 7px 9px;
  border-radius: 8px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 3px;
}
.tf-row-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.tf-name {
  font-size: 13px;
  font-weight: 700;
  color: var(--color-text);
  background: var(--color-surface-subtle);
  padding: 1px 6px;
  border-radius: 4px;
}
.tf-badge {
  font-size: 10.5px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
}
.tf-badge.is-req { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.tf-badge.is-opt { background: var(--color-selected); color: var(--color-primary); border: 1px solid var(--color-primary-border); }
.tf-type { font-size: 13px; color: var(--color-secondary); }
.tf-desc { margin: 0; font-size: 13px; line-height: 1.45; color: var(--color-secondary); }
.req {
  color: var(--color-danger);
}

.input-box {
  display: flex;
  align-items: center;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-control, 8px);
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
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
  color: var(--color-text);
  padding: 8px 0;
}
.input-box input::placeholder {
  color: var(--color-secondary);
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
  font-size: 13px;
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
  font-size: 13px;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-chip, 6px);
  background: var(--color-canvas);
  color: var(--color-secondary);
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.preset-pills button:hover:not(:disabled) {
  border-color: var(--color-secondary);
}
.preset-pills button.active {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-selected);
  font-weight: 600;
}

.scopes-box {
  margin: 0;
  padding: 13px 14px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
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
  color: var(--color-text);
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
  color: var(--color-primary);
  font-size: 13px;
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
  font-size: 13px;
  font-weight: 600;
  color: var(--color-muted);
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
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  font-size: 13px;
  color: var(--color-text);
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.scope-chip:hover {
  border-color: var(--color-border-strong);
}
.scope-chip.is-checked {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
}
.scope-chip input {
  accent-color: var(--color-primary);
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--color-text);
  cursor: pointer;
}
.checkbox-label input {
  accent-color: var(--color-primary);
}
.ack-label span {
  color: var(--color-secondary);
}

.scope-tag {
  display: inline-block;
  padding: 1px 7px;
  font-size: 13px;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill, 999px);
  color: var(--color-secondary);
}

.mode-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control, 8px);
  background: var(--color-surface-subtle);
  width: fit-content;
}
.mode-tabs button {
  padding: 5px 11px;
  font-size: 13px;
  border: 1px solid transparent;
  border-radius: var(--radius-chip, 6px);
  background: transparent;
  color: var(--color-secondary);
  cursor: pointer;
  font-weight: 500;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.mode-tabs button:hover:not(.active) {
  color: var(--color-text);
}
.mode-tabs button.active {
  background: var(--color-surface);
  border-color: var(--color-border);
  color: var(--color-primary);
  font-weight: 600;
}

.code-card {
  border-radius: var(--radius-card, 8px);
  overflow: hidden;
  border: 1px solid var(--color-border-strong);
  background: var(--color-code-bg);
}
.code-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 13px;
}
.code-copy-btn {
  padding: 3px 9px;
  border-radius: 5px;
  border: 1px solid color-mix(in srgb, var(--color-secondary) 30%, transparent);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.code-copy-btn:hover {
  background: var(--color-selected);
}
.code-block {
  margin: 0;
  padding: 12px 14px;
  background: var(--color-code-bg);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control);
  overflow: auto;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 13px;
  line-height: 1.55;
  tab-size: 2;
  font-variant-numeric: tabular-nums;
  color: var(--color-text);
}
.code-block-dark {
  background: var(--color-code-bg);
  color: var(--color-text);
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
  font-size: 13px;
  color: var(--color-success);
  font-weight: 500;
}

.safety-box {
  padding: 14px 16px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
}
.safety-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  color: var(--color-text);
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
  font-size: 13px;
  color: var(--color-secondary);
}

.tool-search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  height: 36px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.tool-search-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.search-icon {
  color: var(--color-muted);
  flex-shrink: 0;
}
.tool-search-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text);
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
  color: var(--color-muted);
  cursor: pointer;
}
.search-clear:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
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
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
  display: grid;
  gap: 8px;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.tool-item.is-selected {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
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
  font-size: 13px;
  color: var(--color-secondary);
}
.tool-foot {
  display: grid;
  gap: 6px;
}
.tool-foot details {
  font-size: 13px;
  color: var(--color-secondary);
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
  font-size: 13px;
  color: var(--color-muted);
}


.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 13px;
  color: var(--color-muted);
  margin: 0;
}
.mono {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

@container mcp-page (max-width: 1020px) {
  .mcp-stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .mcp-main-grid,
  .mcp-sections {
    grid-template-columns: 1fr;
  }
}
@container mcp-page (max-width: 720px) {
  .mcp-form-row {
    grid-template-columns: 1fr;
  }
}
@container mcp-page (max-width: 720px) {
  .mode-tabs, .scopes-head, .scope-presets { flex-wrap: wrap; }
  .scopes-box { min-width: 0; }
  .mode-tabs button, .scope-presets button { min-height: 44px; }
  .mcp-section-switch { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); width: 100%; }
  .mcp-card { padding: 14px; }
  .mcp-issued, .mcp-key-form, .tool-list, .mcp-card { grid-template-columns: minmax(0, 1fr); min-width: 0; }
  .mcp-section-switch > button, .mcp-btn, .link-btn, .mini-copy-btn { min-height: 44px; height: auto; white-space: normal; }
  .input-box :is(input, textarea) { min-width: 0; font-size: 16px; }
  .heading-actions, .field-label-row, .field-label-actions, .inline-actions, .mcp-issued-top { flex-wrap: wrap; }
}
@container mcp-page (max-width: 410px) {
  .mcp-stats-grid, .mcp-section-switch { grid-template-columns: minmax(0, 1fr); }
}
</style>
