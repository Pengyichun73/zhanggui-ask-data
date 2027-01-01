import { documentHref } from './citations'
import { orderHref, orderTarget } from './order-targets'
import { catalogEnabled } from '../features/catalog/features'
import { administrationNavigation } from './navigation'
import { sessionIdentifier, sessionPath } from './session-references'

export const searchGroups = ['products', 'documents', 'sessions', 'runs', 'orders', 'actions'] as const
export type SearchGroup = typeof searchGroups[number]
export const groupNames: Record<SearchGroup, string> = {
  products: '商品 SKU', documents: '知识文档', sessions: '历史会话',
  runs: '任务记录', orders: '本人订单', actions: '功能入口',
}
const registered = new Set(['/workspace', '/catalog', '/catalog/compare', '/catalog/selection',
  '/tasks', '/knowledge/library', '/mcp', '/orders', '/account', ...administrationNavigation.map(link => link.path)])

export function resolveSearchTarget(group: SearchGroup, item: unknown,
  links: readonly { path: string }[] = []): string | null {
  if (!item || typeof item !== 'object' || Array.isArray(item)) return null
  const row = item as Record<string, unknown>
  if (group === 'orders') {
    const target = orderTarget(row)
    return target ? orderHref(target) : null
  }
  if (group === 'products' && catalogEnabled && typeof row.sku_id === 'string'
    && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(row.sku_id)) return '/catalog/sku/' + row.sku_id
  if (group === 'sessions' && typeof row.session_id === 'string' && sessionIdentifier.test(row.session_id)
    && typeof row.mode === 'string' && ['auto', 'analytics', 'knowledge', 'service'].includes(row.mode))
    return sessionPath(row.session_id)
  if (group === 'documents' && typeof row.document_id === 'string' && typeof row.revision_id === 'string')
    return documentHref(row.document_id, row.revision_id) || null
  if (group === 'runs' && typeof row.run_id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(row.run_id)
    && typeof row.session_id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(row.session_id)
    && (row.origin === 'catalog' || row.origin === 'workspace')) return '/tasks/' + row.run_id
  if (group === 'actions' && typeof row.route === 'string' && registered.has(row.route)) {
    return links.find(link => link.path.split('?')[0] === row.route)?.path ?? null
  }
  return null
}
