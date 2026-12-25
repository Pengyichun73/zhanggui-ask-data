import { PlatformApi } from './api'
import { PAGE_SIZE } from './pagination'
import { resolveBaseUrl } from './analytics'

const api = new PlatformApi(resolveBaseUrl())
export const roleLabels: Record<string, string> = { super_admin: '超级管理员', customer_user: '普通用户', platform_admin: '平台管理员', catalog_admin: '商品管理员', knowledge_admin: '知识管理员', auditor: '审计只读人员', operations_reader: '运营只读人员' }
export const permissionLabels: Record<string, string> = { 'accounts.manage': '账号管理', 'admin.access': '进入管理后台', 'catalog.manage': '商品维护', 'knowledge.manage': '知识治理', 'audit.read': '读取管理审计', 'express.read': '读取快递关联台账', 'customers.read': '读取业务客户', 'catalog.read': '读取商品主数据', 'ai.propose': '整理本人商品提案', 'ai.confirm': '确认本人商品提案', 'mcp.keys.manage': '管理 MCP 凭据', 'workspace.feedback.read': '查看工作台反馈统计' }
export type AdminAccess = { enabled: boolean; can_access_admin: boolean; roles: string[]; permissions: string[] }
export type AuditRecord = { id: string; action: string; target_type: string; target_id: string; actor_label: string; created_at: string }
export type AuditPage = { items: AuditRecord[]; next_cursor: string | null }
export type ServiceReadiness = {
  observed_at: string
  data: { skus: number; applicable_specifications: number; known_specifications: number; without_current_manual: number; without_image: number; published_documents: number; failed_revisions: number; unpublished_latest_revisions: number; expired_processing_leases: number }
  policy: { routing_version: string; worker_concurrency: number; run_timeout_seconds: number; maximum_model_calls: number; maximum_total_tokens: number; first_text_timeout_seconds: number; extractive_fallback: boolean; progressive_delivery: boolean; token_delivery: boolean; analytics_fast_path: boolean }
}
export async function readServiceReadiness(signal: AbortSignal): Promise<ServiceReadiness> {
  const value = object(await api.getServiceReadiness(signal))
  const data = object(value.data)
  const policy = object(value.policy)
  if (typeof value.observed_at !== 'string' || !Number.isFinite(Date.parse(value.observed_at))
    || !['skus', 'applicable_specifications', 'known_specifications', 'without_current_manual', 'without_image', 'published_documents', 'failed_revisions', 'unpublished_latest_revisions', 'expired_processing_leases'].every(key => Number.isSafeInteger(data[key]) && Number(data[key]) >= 0)
    || Number(data.known_specifications) > Number(data.applicable_specifications)
    || !['without_current_manual', 'without_image'].every(key => Number(data[key]) <= Number(data.skus))
    || typeof policy.routing_version !== 'string'
    || !['worker_concurrency', 'run_timeout_seconds', 'maximum_model_calls', 'maximum_total_tokens', 'first_text_timeout_seconds'].every(key => typeof policy[key] === 'number' && Number.isFinite(policy[key]) && Number(policy[key]) >= 0)
    || !['extractive_fallback', 'progressive_delivery', 'token_delivery', 'analytics_fast_path'].every(key => typeof policy[key] === 'boolean')) throw new Error('服务能力与资料统计不可确认。')
  return value as ServiceReadiness
}
export type ReadKind = 'express' | 'users' | 'products' | 'orders' | 'logistics'
export type ReadPage = { items: { reference: string; values: (string | null)[] }[]; next_cursor: string | null }
export async function readWorkbenchPage(kind: ReadKind, cursor: string | null, exact: string, signal: AbortSignal): Promise<ReadPage> {
  const value = object(await api.getWorkbenchPage(kind, cursor, exact, signal))
  if (!Array.isArray(value.items) || value.items.length > PAGE_SIZE || !(value.next_cursor === null || typeof value.next_cursor === 'string' && /^[A-Za-z0-9_-]{1,1024}$/.test(value.next_cursor))) throw new Error('业务分页响应不可确认。')
  const items = value.items.map(item => {
    const row = object(item)
    function string(key: string) { const field = row[key]; if (typeof field !== 'string' || !field) throw new Error('业务文本字段不可确认。'); return field }
    function integer(key: string) { const field = row[key]; if (!Number.isSafeInteger(field)) throw new Error('业务数值字段不可确认。'); return String(field) }
    function time(key: string, nullable = false) {
      if (row[key] === null && nullable) return null
      const field = string(key)
      if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(field) || !Number.isFinite(Date.parse(field))) throw new Error('业务时间字段不可确认。')
      return field.replace('T', ' ')
    }
    if (kind === 'users') {
      const reference = string('customer_reference')
      if (!/^[a-f0-9]{64}$/.test(reference)) throw new Error('客户引用不可确认。')
      return { reference, values: ['客户 · ' + reference.slice(0, 12), '仅登记业务客户编号'] }
    }
    if (kind === 'products') return { reference: string('sku_id'), values: [string('sku_id'), string('name'), string('brand'), string('model_code'), integer('catalog_version')] }
    if (kind === 'orders') return { reference: string('order_detail_id'), values: [string('order_id'), string('order_detail_id'), string('sku_name'), integer('sku_count'), string('order_status'), time('create_time'), `订单关联物流 ${integer('logistics_count')} 条 / 已签收 ${integer('signed_count')} 条`] }
    if (!(row.logistics_category === null || ['退货', '换货退货', '换货发货'].includes(String(row.logistics_category)))) throw new Error('物流类别不可确认。')
    return { reference: string('order_id') + ':' + string('logistics_id'), values: [string('order_id'), string('logistics_id'), time('create_time'), time('delivered_time', true), row.logistics_category as string | null] }
  })
  if (new Set(items.map(item => item.reference)).size !== items.length) throw new Error('业务分页存在重复记录。')
  return { items, next_cursor: value.next_cursor as string | null }
}
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('管理响应结构不可确认。')
  return value as Record<string, unknown>
}
export async function readAdminAccess(signal: AbortSignal): Promise<AdminAccess> {
  const value = object(await api.getAdminAccess(signal))
  if (typeof value.enabled !== 'boolean' || typeof value.can_access_admin !== 'boolean'
    || !Array.isArray(value.roles) || !value.roles.every(item => typeof item === 'string' && item.length > 0)
    || !Array.isArray(value.permissions) || !value.permissions.every(item => typeof item === 'string' && item.length > 0)
    || !value.enabled && (value.roles.length > 0 || value.permissions.length > 0)) throw new Error('管理权限响应不可确认。')
  return value as AdminAccess
}
export async function readAdminAudit(cursor: string | null, signal: AbortSignal): Promise<AuditPage> {
  const value = object(await api.getAdminAudit(cursor, signal))
  if (!Array.isArray(value.items) || value.items.length > 50 || !(value.next_cursor === null || typeof value.next_cursor === 'string' && /^[A-Za-z0-9_-]{1,256}$/.test(value.next_cursor))) throw new Error('审计分页响应不可确认。')
  const items = value.items.map(item => {
    const row = object(item)
    if (!['id', 'action', 'target_type', 'target_id', 'actor_label', 'created_at'].every(field => typeof row[field] === 'string')
      || !/^[a-f0-9]{32}$/.test(String(row.id)) || !Number.isFinite(Date.parse(String(row.created_at)))) throw new Error('审计记录结构不可确认。')
    return row as AuditRecord
  })
  return { items, next_cursor: value.next_cursor as string | null }
}
