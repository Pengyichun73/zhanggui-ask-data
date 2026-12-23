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
const scopes = ref<string[]>(['catalog.read'])
const issuedKey = ref('')
const acknowledged = ref(false)
const issuanceUncertain = ref(false)
const selectedTool = ref('catalog_list_categories')
const callArguments = ref('{}')
const callKey = ref('')
const callError = ref('')
const callResult = ref('')
const calling = ref(false)
const preview = ref(false)
const copyMessage = ref('')
const stages = ['契约确认', '本机 A 批只读', '网页控制台', '有限公网接入', 'AI 服务任务', '原件与图示扩展', 'Resources/Prompts 与审计']
const clientKind = ref<'antigravity' | 'cursor' | 'claude' | 'codex'>('antigravity')
const clientTemplates: Record<'antigravity' | 'cursor' | 'claude' | 'codex', string> = {
  antigravity: JSON.stringify({ mcpServers: { zhanggui: { serverUrl: 'https://ask-mcp.takagihub.online/mcp', headers: { Authorization: 'Bearer ${ZHANGGUI_MCP_KEY}' } } } }, null, 2),
  cursor: JSON.stringify({ mcpServers: { zhanggui: { url: 'https://ask-mcp.takagihub.online/mcp', headers: { Authorization: 'Bearer $ZHANGGUI_MCP_KEY' } } } }, null, 2),
  claude: JSON.stringify({ mcpServers: { zhanggui: { type: 'http', url: 'https://ask-mcp.takagihub.online/mcp', headers: { Authorization: 'Bearer $ZHANGGUI_MCP_KEY' } } } }, null, 2),
  codex: '[mcp_servers.zhanggui]\nurl = "https://ask-mcp.takagihub.online/mcp"\nbearer_token_env_var = "ZHANGGUI_MCP_KEY"',
}
const clientTemplate = computed(() => clientTemplates[clientKind.value])
function switchMode(value: boolean) {
  if (busy.value || calling.value || loading.value) return
  issuedKey.value = ''; callKey.value = ''; callResult.value = ''; copyMessage.value = ''
  preview.value = value
}
async function copyTemplate() {
  try { await navigator.clipboard.writeText(clientTemplate.value); copyMessage.value = '已复制占位模板；请按客户端文档配置环境变量。' }
  catch { copyMessage.value = '复制未完成，请手动选择下方模板。' }
}
let disposed = false
const controller = new AbortController()
const message = (value: unknown) => value instanceof Error ? value.message : '请求未完成，请重新读取状态。'

async function readKeys(append = false) {
  const value = await api.getMcpKeys(append ? cursor.value ?? undefined : undefined, controller.signal)
  if (disposed) return
  keys.value = append ? [...keys.value, ...value.items] : value.items
  cursor.value = value.next_cursor
  if (!append) issuanceUncertain.value = false
}

async function refresh() {
  if (preview.value || loading.value || busy.value) return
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
    if (current.key_management_enabled) {
      try { await readKeys() } catch (value) { if (!disposed) keyError.value = message(value) }
    }
    try {
      const audits = await api.getMcpAuditLogs(20, controller.signal)
      if (!disposed) {
        auditLogs.value = audits.items
        auditNote.value = audits.available ? '' : (audits.message ?? '审计日志暂不可读取。')
      }
    } catch { if (!disposed) auditNote.value = '审计日志暂不可读取。' }
  } catch (value) { if (!disposed) error.value = message(value) }
  finally { loading.value = false }
}

async function createKey() {
  if (preview.value || busy.value || loading.value || issuanceUncertain.value || !acknowledged.value || issuedKey.value || !status.value?.key_management_enabled) return
  busy.value = true
  keyError.value = ''
  try {
    const value = await api.issueMcpKey({ label: label.value, scopes: scopes.value, valid_days: days.value })
    if (disposed) return
    issuedKey.value = value.key
    acknowledged.value = false
    try { await readKeys() } catch (value) { keyError.value = message(value) }
  } catch (value) {
    if (!disposed) {
      issuanceUncertain.value = true
      acknowledged.value = false
      keyError.value = `${message(value)} 若请求已送达但回执丢失，请先刷新本人凭据列表；不会自动重试发放。`
    }
  } finally { busy.value = false }
}

async function revoke(key: McpKey) {
  if (preview.value || busy.value || !window.confirm(`撤销“${key.label}”后，持有者将无法继续通过该Key读取。确认撤销？`)) return
  busy.value = true
  keyError.value = ''
  try {
    await api.revokeMcpKey(key.id)
    if (!disposed) { issuedKey.value = ''; await readKeys() }
  } catch (value) { if (!disposed) keyError.value = message(value) }
  finally { busy.value = false }
}

async function moreKeys() {
  if (preview.value || busy.value || !cursor.value) return
  busy.value = true
  try { await readKeys(true) } catch (value) { if (!disposed) keyError.value = message(value) }
  finally { busy.value = false }
}

async function callTool() {
  if (preview.value || calling.value || !status.value?.console_read_enabled) return
  callError.value = ''
  callResult.value = ''
  let argumentsValue: unknown
  try {
    if (new TextEncoder().encode(callArguments.value).length > 16384) throw new Error('参数超过16KiB，请缩小查询范围。')
    argumentsValue = JSON.parse(callArguments.value)
    if (!argumentsValue || typeof argumentsValue !== 'object' || Array.isArray(argumentsValue)) throw new Error('参数必须是JSON对象。')
    if (!tools.value.some(tool => tool.name === selectedTool.value)) throw new Error('请选择当前已登记工具。')
    if (!/^zg_mcp_[A-Za-z0-9_-]{43}$/.test(callKey.value)) throw new Error('请填写有效格式的本人Key。')
  } catch (value) { callError.value = message(value); return }
  calling.value = true
  const key = callKey.value
  callKey.value = ''
  try {
    const value = await api.callMcpTool(selectedTool.value, argumentsValue as Record<string, unknown>, key, controller.signal)
    if (!disposed) callResult.value = JSON.stringify(value.result, null, 2)
  } catch (value) { if (!disposed) callError.value = message(value) }
  finally { calling.value = false }
}

onMounted(refresh)
onScopeDispose(() => { disposed = true; controller.abort(); issuedKey.value = ''; callKey.value = ''; callResult.value = '' })
</script>

<template>
  <section class="page-view mcp-page">
    <div class="page-heading"><div><span class="eyebrow plain">MCP 接入</span><h1>工具接入控制台</h1><p>集中查看业务工具的接入与调用边界，业务权限仍由后端控制。</p></div><span class="badge">{{ preview ? '契约预览 · 不执行请求' : loading ? '读取中' : !status ? '状态不可读取' : status.enabled ? '配置已启用 · 连通待确认' : '配置未启用' }}</span></div>
    <div class="mcp-mode" role="group" aria-label="控制台展示模式">
      <button type="button" :aria-pressed="!preview" :disabled="loading || busy || calling" @click="switchMode(false)">当前真实态</button>
      <button type="button" :aria-pressed="preview" :disabled="loading || busy || calling" @click="switchMode(true)">阶段 2 拟议态</button>
    </div>
    <p v-if="preview" class="mcp-preview-note" role="status">契约预览，不读取或修改凭据、不执行工具。阶段 2 的接口现已实现；此模式仅解释交互，不代表实时服务状态。</p>
    <section class="panel mcp-progress" aria-labelledby="mcp-progress-heading">
      <h2 id="mcp-progress-heading">接入实施进度</h2>
      <p class="muted small">阶段 0–6 均已落地：含原件与图示短时效句柄扩展、MCP Resources/Prompts 及本人调用审计。</p>
      <ol><li v-for="(stage, index) in stages" :key="stage"><span>阶段 {{ index }}</span><strong>{{ stage }}</strong><small>{{ index === 5 ? '已开放 · 短时效签名句柄（不内联二进制）' : index === 6 ? '已实现 · Resources/Prompts 与审计日志' : index === 4 ? '本机协议与 AI 任务已接入现有 Worker' : '已有实现 · 运行状态另行核对' }}</small></li></ol>
    </section>
    <div v-if="!preview" class="mcp-live">
    <section class="panel mcp-state" aria-labelledby="mcp-status-heading">
      <div><h2 id="mcp-status-heading">项目 MCP 状态</h2>
        <p v-if="error" role="alert">{{ error }}</p>
        <template v-if="status"><p>{{ status.message }}</p><p>SDK：{{ status.sdk_version ?? '未安装' }} · {{ status.sdk_compatible ? '版本匹配' : '版本待准备' }}；数据库：{{ status.database_configured ? '已配置，未证明表已迁移' : '未配置' }}。</p><p>注册工具 {{ status.registered_tools }} 项 · Resources {{ status.registered_resources ?? 0 }} 项 · Prompts {{ status.registered_prompts ?? 0 }} 项 · 公网发布 {{ status.published_tools === null ? '未探测' : `${status.published_tools} 项` }}。</p></template>
        <p v-else>尚无可用状态，不使用演示数据代替。读取失败不等于服务停止，也不能据此认定接口尚未实现。</p>
        <button class="button secondary" type="button" :disabled="loading || busy" @click="refresh">重新读取状态</button>
        <p class="muted small">此页不会连接开发环境中的 MCP，不会自动启动服务或发起模型调用。</p></div>
      <div class="mcp-operations" aria-labelledby="mcp-controls-heading">
      <h2 id="mcp-controls-heading">接入操作</h2>
      <p id="mcp-unavailable-reason" class="muted">协议入口独立运行，此页不探测公网发布状态。网页启停、协议探测和客户端配置复制尚未开放。</p>
      <div class="mcp-operation-grid" aria-describedby="mcp-unavailable-reason"><button class="button secondary" type="button" disabled>启用 MCP 接入</button><button class="button secondary" type="button" disabled>停用 MCP 接入</button><button class="button secondary" type="button" disabled>检测连通性</button><button class="button secondary" type="button" disabled>复制接入配置</button></div>
      <p class="muted small">上述四项操作未提供网页接口，不代表下方个人凭据与只读调用不可用；接入开关也不用于启停整个项目。</p>
      </div>
    </section>
    <div class="mcp-sections">
       <section class="panel mcp-capabilities"><h2>受控工具目录</h2><div class="mcp-boundary"><strong>A 批 · 商品与本人资源</strong><p>商品目录、本人会话与任务状态，不提供知识原件。</p></div><WorkbenchEmptyState v-if="!tools.length" icon="file-text" title="暂未读取到工具定义" description="当前页面不使用演示工具代替真实状态。请先读取 MCP 状态；配置或权限未就绪时不会展示可执行入口。" action-label="回到工作台" action-href="#/workspace" /><article v-for="tool in tools" :key="tool.name" class="mcp-tool"><h3>{{ tool.name }}</h3><p>{{ tool.description }}</p><p class="muted small">需要权限：{{ tool.required_scope }}</p><details><summary>查看真实参数定义</summary><pre>{{ JSON.stringify(tool.input_schema, null, 2) }}</pre></details></article><div class="mcp-boundary"><strong>B 批 · AI 服务任务</strong><p>复用网站已有知识问答、商品咨询、经营问数和客服只读任务；任务提交后异步读取结果。</p></div><div class="mcp-boundary"><strong>C 批 · 阶段 5 原件与图示扩展（已开放）</strong><p>仅在显式勾选 <code>knowledge.original.read</code> / <code>knowledge.figure.read</code> 时开放；仅返回已发布文档与授权图示的元数据及短时效签名句柄，不内联二进制文件或暴露内网存储。</p></div><p class="muted small">工具目录描述不等于执行授权。实际机器调用按Key权限、任务 owner 和服务边界再次校验；不开放订单、退款或其他业务写入。</p></section>
      <section class="panel mcp-capabilities"><h2>受控请求与响应</h2><p>手动调用已登记工具，校验本人Key与网页身份一致。AI 工具只提交任务并返回回执，不在此处同步等待模型；此处复用工具服务，不代表独立MCP协议连通。</p>
        <p v-if="!status?.console_read_enabled" class="muted">当前配置未开放控制台调用。</p>
        <form v-else class="mcp-key-form" @submit.prevent="callTool">
          <label>只读工具<AppSelect v-model="selectedTool" aria-label="选择只读工具" :disabled="calling" :options="tools.map(tool => ({ value: tool.name, label: tool.name }))" /></label>
          <label>JSON参数<textarea v-model="callArguments" rows="6" maxlength="16384" spellcheck="false" :disabled="calling" /></label>
          <label>本人MCP Key<input v-model="callKey" type="password" autocomplete="off" maxlength="50" :disabled="calling" /></label>
          <p class="muted small">仅填写本项目个人Key；不填写云凭据。Key不存浏览器存储，发送时清空输入，不自动重试。响应仅本人可见，请勿将客户资料分享给无权限人员。</p>
          <button class="button secondary" type="submit" :disabled="calling || !callKey">{{ calling ? '请求中' : '执行一次受控调用' }}</button>
        </form>
        <p v-if="callError" role="alert">{{ callError }}</p><pre v-if="callResult" aria-label="工具读取结果">{{ callResult }}</pre>
        <button v-if="callResult" class="button secondary" type="button" @click="callResult = ''">清除结果显示</button>
      </section>
    </div>
    <section class="panel mcp-capabilities" aria-labelledby="mcp-keys-heading">
      <h2 id="mcp-keys-heading">本人接入凭据</h2>
      <p v-if="!status?.key_management_enabled">个人凭据管理尚未开放；不会自动创建Key。</p>
      <template v-else>
        <p>将Key交给第三方客户端即授予相应读取权限。Key不能代替网页登录；停用入口也不等于撤销Key。</p>
        <p v-if="keyError" role="alert">{{ keyError }}</p>
        <div v-if="issuedKey" class="mcp-issued" role="status"><p>完整Key仅本次显示，请安全保存；离开此页后不再展示。不要截图或粘贴到会话中。</p><code>{{ issuedKey }}</code><button class="button secondary" type="button" @click="issuedKey = ''">已保存，清除显示</button></div>
        <form class="mcp-key-form" @submit.prevent="createKey">
          <label>凭据名称<input v-model="label" required maxlength="80" autocomplete="off" :disabled="busy" /></label>
          <label>有效天数<input v-model.number="days" required type="number" min="1" max="90" step="1" :disabled="busy" /></label>
          <fieldset :disabled="busy"><legend>接入权限</legend><label><input v-model="scopes" type="checkbox" value="catalog.read" />商品目录</label><label><input v-model="scopes" type="checkbox" value="platform.self.read" />本人会话与任务状态</label><label><input v-model="scopes" type="checkbox" value="ai.submit" />提交 AI 任务</label><label><input v-model="scopes" type="checkbox" value="ai.result.read" />读取 AI 结果</label><label><input v-model="scopes" type="checkbox" value="ai.knowledge.read" />商品知识问答</label><label><input v-model="scopes" type="checkbox" value="ai.analytics.read" />非金额经营问数</label><label><input v-model="scopes" type="checkbox" value="ai.service.read" />客服只读咨询</label><label><input v-model="scopes" type="checkbox" value="knowledge.original.read" />知识原件句柄（阶段 5）</label><label><input v-model="scopes" type="checkbox" value="knowledge.figure.read" />知识图示短时效链接（阶段 5）</label></fieldset>
          <label><input v-model="acknowledged" type="checkbox" :disabled="busy" />我理解第三方客户端将获得所选读取权限，并会安全保管Key。</label>
          <p v-if="issuanceUncertain" role="status">上次发放结果待核对。请重新读取状态及本人凭据列表，核对并撤销未保存的Key后再创建。</p>
          <button class="button secondary" type="submit" :disabled="busy || loading || issuanceUncertain || !acknowledged || !scopes.length || !!issuedKey">创建个人Key</button>
        </form>
        <p v-if="!keys.length">当前列表没有可展示的凭据；读取失败时请先处理错误提示。</p>
        <article v-for="key in keys" :key="key.id" class="mcp-tool"><h3>{{ key.label }}</h3><p><code>{{ key.key_prefix }}…</code> · {{ key.revoked_at ? '已撤销' : key.active ? '有效' : '已过期' }}</p><p class="small muted">权限：{{ key.scopes.join('、') }} · 到期（UTC）：{{ key.expires_at }}</p><button class="button secondary" type="button" :disabled="busy || loading || !!key.revoked_at" @click="revoke(key)">撤销此Key</button></article>
        <button v-if="cursor" class="button secondary" type="button" :disabled="busy || loading" @click="moreKeys">读取更多凭据</button>
      </template>
    </section>
    <div class="mcp-sections">
      <section class="panel mcp-capabilities" aria-labelledby="mcp-templates-heading">
        <h2 id="mcp-templates-heading">多客户端接入配置模板</h2>
        <p class="muted small">不含真实密钥，请通过客户端环境变量注入 <code>ZHANGGUI_MCP_KEY</code>。</p>
        <div class="mcp-mode" role="group" aria-label="选择客户端类型">
          <button type="button" :aria-pressed="clientKind === 'antigravity'" @click="clientKind = 'antigravity'">Antigravity</button>
          <button type="button" :aria-pressed="clientKind === 'cursor'" @click="clientKind = 'cursor'">Cursor</button>
          <button type="button" :aria-pressed="clientKind === 'claude'" @click="clientKind = 'claude'">Claude Desktop</button>
          <button type="button" :aria-pressed="clientKind === 'codex'" @click="clientKind = 'codex'">Codex</button>
        </div>
        <pre>{{ clientTemplate }}</pre>
        <button class="button secondary" type="button" @click="copyTemplate">复制当前客户端模板</button>
        <p v-if="copyMessage" role="status">{{ copyMessage }}</p>
      </section>
      <section class="panel mcp-capabilities" aria-labelledby="mcp-audit-heading">
        <h2 id="mcp-audit-heading">本人 MCP 调用审计（最近 20 条）</h2>
        <p v-if="auditNote" class="muted small">{{ auditNote }}</p>
        <p v-else-if="!auditLogs.length" class="muted small">暂无调用记录；通过外部客户端或控制台调用工具后会在此展示。</p>
        <div v-else class="table-scroll">
          <table>
            <thead><tr><th>工具</th><th>权限</th><th>结果</th><th>耗时</th><th>时间（UTC）</th></tr></thead>
            <tbody>
              <tr v-for="item in auditLogs" :key="item.id">
                <td><code>{{ item.tool_name }}</code></td>
                <td><small>{{ item.scope }}</small></td>
                <td><span :class="['badge', item.outcome]">{{ item.outcome === 'completed' ? '成功' : item.error_code || item.outcome }}</span></td>
                <td>{{ item.duration_ms }} ms</td>
                <td><time>{{ item.created_at }}</time></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
    </div>
    <section v-else class="panel mcp-capabilities mcp-preview" aria-labelledby="mcp-preview-heading">
      <h2 id="mcp-preview-heading">阶段 2 · 网页控制台契约预览</h2>
      <div class="mcp-sections">
        <div><h3>状态与本人密钥</h3><p><code>GET /api/v1/mcp/status</code> 返回配置与兼容信息，不能据此宣称协议入口连通。</p><p><code>mcp_api_keys</code> 仅展示本人密钥元信息，最多 3 把有效密钥。完整明文仅创建成功时显示一次；撤销可重复请求。</p><div class="mcp-example"><strong>示意凭据 · 非真实记录</strong><p>名称：个人只读客户端</p><p>权限：catalog.read</p><p>状态：示例，不存在可用密钥</p><button class="button secondary" disabled>创建 / 撤销（预览不可操作）</button></div></div>
        <div><h3>A 批 Schema 调试</h3><p>真实态从 <code>GET /api/v1/mcp/tools</code> 读取定义；执行时仍校验个人 Key、网页 Principal 和工具权限。</p><label class="mcp-preview-label">参数示例<textarea readonly rows="4" value="{}" aria-label="只读参数示例" /></label><button class="button secondary" disabled>执行只读查询（预览不发送）</button><p class="muted small">没有执行请求，因此不展示模拟成功响应。</p></div>
      </div>
      <h3>客户端配置占位模板</h3><p>不含真实密钥。不同客户端的环境变量展开语法不同；请先确认客户端支持，再通过其安全环境配置注入个人 Key。</p><pre>{{ clientTemplate }}</pre><button class="button secondary" type="button" @click="copyTemplate">复制占位模板</button><p role="status">{{ copyMessage }}</p>
    </section>
    <section class="panel mcp-capabilities" aria-labelledby="mcp-safety-heading"><h2 id="mcp-safety-heading">请求与响应的四项安全边界</h2><div class="mcp-principles"><article><h3>同一 Principal 身份</h3><p>网页调试时，个人 Key 必须属于当前身份；本人资源按后端归属校验。</p></article><article><h3>业务写入隔离</h3><p>AI 工具只创建平台任务和客服咨询上下文，不开放订单、退款、售后状态变更或知识原件写入。</p></article><article><h3>高熵个人密钥</h3><p>明文只显示一次，不写入浏览器存储；需要时主动撤销。</p></article><article><h3>网页与机器入口隔离</h3><p>网页登录使用 Access；机器入口使用个人 Key，不以 Key 替代网页登录。</p></article></div></section>
    <p class="page-footnote">现有商品查询、知识问答与客服入口不依赖此页启停。</p>
  </section>
</template>

<style scoped>
.mcp-state, .mcp-capabilities { padding: var(--space-24); }
.mcp-state { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); align-items: start; gap: var(--space-24); }
.mcp-state > div { min-width: 0; }
.mcp-state p, .mcp-capabilities p { margin-block: var(--space-12); }
.mcp-sections { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: var(--space-16); }
.mcp-sections > section { min-width: 0; }
.mcp-tool { padding-block: var(--space-16); border-bottom: 1px solid var(--border); }
.mcp-tool h3, .mcp-issued code { overflow-wrap: anywhere; }
pre { max-width: 100%; overflow: auto; font-family: var(--font-mono); font-size: 12px; }
.mcp-key-form { display: grid; gap: var(--space-16); max-width: 640px; }
.mcp-key-form label { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mcp-key-form input:not([type='checkbox']), .mcp-key-form select, .mcp-key-form textarea { min-width: 0; max-width: 100%; padding: 8px; color: var(--ink-primary); background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-key-form textarea { width: 100%; box-sizing: border-box; font-family: var(--font-mono); resize: vertical; }
.mcp-key-form fieldset { min-width: 0; border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-issued { margin-block: var(--space-16); padding: var(--space-16); background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-issued code { display: block; margin-block: var(--space-12); user-select: all; }
.mcp-page { min-width: 0; width: 100%; }
.mcp-live { display: grid; gap: var(--space-16); min-width: 0; }
.mcp-mode { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-subtle); width: fit-content; max-width: 100%; }
.mcp-mode button { padding: 9px 14px; border: 1px solid transparent; border-radius: var(--r-md); background: transparent; color: var(--ink-secondary); cursor: pointer; transition: border-color 140ms; }
.mcp-mode button[aria-pressed='true'] { background: var(--bg-surface); border-color: var(--accent); color: var(--ink-primary); }
.mcp-mode button:disabled { cursor: wait; opacity: .6; }
.mcp-page :is(button, summary, input, textarea, select):focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.mcp-preview-note, .mcp-boundary, .mcp-example { padding: var(--space-16); background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); }
.mcp-progress { padding: var(--space-24); }
.mcp-progress ol { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); padding: 0; margin: 20px 0 0; list-style: none; gap: 12px; }
.mcp-progress li { display: grid; align-content: start; gap: 8px; border-top: 2px solid var(--accent); padding-top: 12px; }
.mcp-progress li.deferred { border-color: var(--border); }
.mcp-progress li span, .mcp-progress li small { color: var(--ink-muted); font-size: 12px; }
.mcp-operation-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.mcp-operation-grid button { white-space: normal; min-width: 0; }
.mcp-boundary { margin-top: var(--space-16); }
.mcp-principles { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: var(--space-24); }
.mcp-principles h3, .mcp-preview h3 { font-size: 14px; }
.mcp-principles p { color: var(--ink-secondary); }
.mcp-preview-label { display: grid; gap: 8px; margin-block: 16px; }
.mcp-preview textarea { box-sizing: border-box; width: 100%; color: var(--ink-primary); background: var(--bg-subtle); border: 1px solid var(--border); border-radius: var(--r-md); padding: 12px; font-family: var(--font-mono); resize: vertical; }
.mcp-page code { overflow-wrap: anywhere; }
</style>
