import type { OrderTarget, PlatformOrderRow, RealOrder } from './order-reading'

export type OrderLocation =
  | { kind: 'list' | 'invalid' }
  | { kind: 'legacy' | 'logistics'; order: string }
  | { kind: 'target'; target: OrderTarget }

const validId = (id: unknown): id is string => typeof id === 'string' && /^[A-Za-z0-9_-]{1,50}$/.test(id)
export function orderTarget(row: Record<string, unknown> | PlatformOrderRow | RealOrder): OrderTarget | null {
  const { source, order_id } = row
  if (!validId(order_id) || ('scope' in row && row.scope !== 'mine')) return null
  if (source === 'sandbox' && 'round_id' in row && typeof row.round_id === 'string'
    && /^[A-Za-z0-9_-]{1,36}$/.test(row.round_id)) return { source, order_id, round_id: row.round_id }
  if ((source === 'real' || source === 'archive') && !('round_id' in row)) return { source, order_id }
  return null
}

export function orderHref(target: OrderTarget): string {
  if (!orderTarget(target)) throw new Error('订单目标无效。')
  const params = new URLSearchParams({ order: target.order_id, source: target.source })
  if (target.source === 'sandbox') params.set('round_id', target.round_id)
  return '/orders?' + params
}

export function parseOrderLocation(hash: string): OrderLocation {
  const raw = hash.replace(/^#/, '')
  const invalid = { kind: 'invalid' } as const
  if (raw === '/orders' || raw === '/orders?') return { kind: 'list' }
  if (!raw.startsWith('/orders?') || raw.includes('#')) return invalid
  const params = new URLSearchParams(raw.slice(8))
  if ([...params.keys()].some(key => !['order', 'source', 'round_id', 'view'].includes(key)
    || params.getAll(key).length !== 1)) return invalid
  const order = params.get('order')
  const source = params.get('source')
  if (!validId(order)) return invalid
  if (params.has('view')) return source === 'real' && params.get('view') === 'logistics' && !params.has('round_id')
    ? { kind: 'logistics', order } : invalid
  if (!params.has('source') && !params.has('round_id')) return { kind: 'legacy', order }
  const target = orderTarget({ source, order_id: order, ...(params.has('round_id') ? { round_id: params.get('round_id') } : {}) })
  return target ? { kind: 'target', target } : invalid
}
