import { PlatformApiError } from './api'
import { request, type SandboxOrderDetail, type SandboxOrderItem, type SandboxPostsale } from './commerce'

export type OrderTarget =
  | { source: 'sandbox'; order_id: string; round_id: string }
  | { source: 'archive' | 'real'; order_id: string; round_id?: never }

export interface ArchiveOrder {
  source: 'archive'
  order_id: string
  order_status: string | null
  source_type: string | null
  create_time: string | null
  total_amount: number | null
  items: Partial<SandboxOrderItem>[]
  postsales: Partial<SandboxPostsale>[]
  missing_fields: string[]
  read_only_reason: string
}

export interface RealOrder {
  source: 'real'
  order_id: string
  order_status: string
  create_time: string | null
  logistics_count: number
  signed_count: number
  items: { order_detail_id: string; sku_count: number; sku_name: string }[]
}

export type PlatformOrderRow = SandboxOrderDetail | ArchiveOrder
export type OrderPage<T> = { server_time: string; items: T[]; total: number; next_cursor: string | null }
export type PlatformOrderPage = OrderPage<PlatformOrderRow> & { round_id: string }

const id = (value: unknown) => typeof value === 'string' && /^[A-Za-z0-9_-]{1,50}$/.test(value)
const timestamp = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value))
const count = (value: number) => Number.isSafeInteger(value) && value >= 0
const timeout = (signal: AbortSignal) => AbortSignal.any([signal, AbortSignal.timeout(30_000)])
function invalid(): never {
  throw new PlatformApiError('订单来源、轮次或明细无法核实，请重新读取。', 'INVALID_RESPONSE', 200)
}

export function validateOrder(order: PlatformOrderRow | RealOrder, source: string | null, round?: string) {
  if (!order || !id(order.order_id) || !Array.isArray(order.items) || (source && order.source !== source)
    || (order.create_time !== null && !timestamp(order.create_time))) invalid()
  if (order.source === 'sandbox') {
    if (!round || order.round_id !== round || !order.order_status || !Number.isSafeInteger(order.version)
      || order.version < 1 || !Number.isFinite(order.total_amount) || !order.items.length
      || !timestamp(order.create_time) || !Array.isArray(order.packages) || !Array.isArray(order.postsales)
      || !order.capabilities || order.packages.some(parcel => !parcel || !id(parcel.logistics_id)
        || !Array.isArray(parcel.nodes) || !['forward', 'return', 'replacement'].includes(parcel.leg)
        || (parcel.leg === 'forward' ? parcel.postsale_id !== null
          : !order.postsales.some(claim => claim?.postsale_id === parcel.postsale_id)))
      || order.postsales.some(claim => !claim || !id(claim.postsale_id) || !claim.capabilities || !Number.isSafeInteger(claim.version)
        || !order.items.some(item => item?.order_detail_id === claim.order_detail_id))
      || order.items.some(line => !line || !id(line.order_detail_id) || !line.catalog_sku_id
        || !Number.isSafeInteger(line.quantity) || line.quantity < 1 || !Number.isSafeInteger(line.line_version)
        || !count(line.eligible_quantity) || line.eligible_quantity > line.quantity
        || !Number.isFinite(line.unit_price) || !Number.isFinite(line.subtotal))) invalid()
  } else if (order.source === 'archive') {
    if ('round_id' in order || !order.read_only_reason || !Array.isArray(order.missing_fields)
      || !Array.isArray(order.postsales) || order.postsales.some(claim => !claim || typeof claim !== 'object')
      || order.items.some(item => !item || typeof item !== 'object')) invalid()
  } else if (order.source === 'real') {
    if ('round_id' in order || !order.order_status || !count(order.logistics_count) || !count(order.signed_count)
      || order.items.some(line => !line || !line.order_detail_id || !line.sku_name || !count(line.sku_count))) invalid()
  } else invalid()
}

function validatePage(page: OrderPage<PlatformOrderRow | RealOrder>, query: URLSearchParams, round?: string) {
  if (!timestamp(page.server_time) || !count(page.total) || !Array.isArray(page.items)
    || page.items.length > Math.min(page.total, Number(query.get('limit') ?? 30))
    || !(page.next_cursor === null || (typeof page.next_cursor === 'string'
      && /^[A-Za-z0-9_-]{1,1024}$/.test(page.next_cursor) && page.items.length && page.next_cursor !== query.get('cursor')))) invalid()
  const seen = new Set<string>()
  for (const order of page.items) {
    validateOrder(order, round ? query.get('source') : 'real', round)
    const key = order.source + '/' + order.order_id
    if (seen.has(key) || (round && order.source === 'real')
      || (query.has('exact') && query.get('exact') !== order.order_id)) invalid()
    seen.add(key)
  }
}

export async function listPlatformOrders(query: URLSearchParams, signal: AbortSignal) {
  const page = await request<PlatformOrderPage>('/commerce/orders?' + query, { signal: timeout(signal) })
  if (!id(page.round_id) || page.round_id.length > 36) invalid()
  validatePage(page, query, page.round_id)
  return page
}

export async function listPersonalOrders(query: URLSearchParams, signal: AbortSignal) {
  const page = await request<OrderPage<RealOrder>>('/me/orders?' + query, { signal: timeout(signal) })
  if ('round_id' in page) invalid()
  validatePage(page, query)
  return page
}

export async function readOrder(target: OrderTarget, signal: AbortSignal, scope: 'mine' | 'all' = 'mine') {
  if (!id(target.order_id) || !['sandbox', 'archive', 'real'].includes(target.source)
    || (target.source === 'sandbox' ? !id(target.round_id) : target.round_id !== undefined)
    || (target.source === 'real' && scope !== 'mine')) invalid()
  const query = new URLSearchParams({ source: target.source, scope })
  if (target.source === 'sandbox') query.set('round_id', target.round_id)
  const path = target.source === 'real' ? '/me/orders/' + target.order_id : '/commerce/orders/' + target.order_id + '?' + query
  const detail = await request<(PlatformOrderRow | RealOrder) & { server_time: string }>(path, { signal: timeout(signal) })
  validateOrder(detail, target.source, target.round_id)
  if (detail.order_id !== target.order_id || !timestamp(detail.server_time)) invalid()
  return detail
}
