import { resolveBaseUrl } from './analytics'
import { PlatformApiError, rejectLoginResponse, responseError } from './api'
import { accessSignal } from './access-context'

export interface CommerceRegionsResponse {
  round_id: string
  regions: { province: string; cities: { city: string; districts: string[] }[] }[]
  carriers: string[]
  default_carrier_name: string
  last_receiver: null
  pricing_disclaimer: string
}

export interface CommerceQuoteItemInput {
  sku_id: string
  quantity: number
  evidence_fingerprint?: string | null
}

export interface CommerceQuoteItem extends CommerceQuoteItemInput {
  name: string
  brand: string
  model_code: string
  category_name: string
  unit_price: number
  subtotal: number
  stock_count: number
  shortage_quantity: number
  evidence_fingerprint: string | null
}

export interface CommerceQuoteResponse {
  round_id: string
  server_time: string
  pricing_disclaimer: string
  items: CommerceQuoteItem[]
  total_amount: number
  can_submit: boolean
}

export interface SandboxOrderItem {
  order_detail_id: string
  catalog_sku_id: string
  name: string | null
  brand: string | null
  model_code: string | null
  quantity: number
  line_version: number
  unit_price: number
  subtotal: number
  eligible_quantity: number
  active_postsale_id: string | null
  postsale_unavailable_reason: string | null
  can_apply_postsale: boolean
}

export interface SandboxPostsale {
  postsale_id: string
  order_detail_id: string
  postsale_type: string
  postsale_status: string
  capabilities: Record<string, boolean>
  reason: string
  review_note: string | null
  inspection_note: string | null
  version: number
  quantity: number
  accepted_quantity: number | null
  refund_amount: number | null
  create_time: string
}

export interface SandboxParcel {
  leg: 'forward' | 'return' | 'replacement'
  postsale_id: string | null
  stage_index: number
  anomaly_code: string | null
  anomaly_note: string | null
  carrier_name: string
  logistics_id: string
  nodes: { title: string; stage: string; time: string; detail?: string }[]
}

export interface SandboxOrderDetail {
  source: 'sandbox'
  order_id: string
  round_id: string
  source_type: 'sku_detail' | 'selection_list' | 'selection_plan'
  source_plan_id: string | null
  order_status: string
  version: number
  total_amount: number
  create_time: string
  expires_at: string | null
  payment_time: string | null
  cancelled_at: string | null
  cancel_reason: string | null
  refunded_amount: number | null
  receiver_summary: string
  destination_city: string
  carrier_name: string
  delivered_time: string | null
  complete_time: string | null
  packages: SandboxParcel[]
  items: SandboxOrderItem[]
  postsales: SandboxPostsale[]
  capabilities: Record<string, boolean>
}

export interface CommerceOperationReceipt {
  action: import('./commerce-operations').OperationRef['action']
  postsale_id?: string
  replayed: boolean
}

export type SandboxOrderReceipt = SandboxOrderDetail & { operation: CommerceOperationReceipt }

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const signal = accessSignal(init.signal)
  const response = await fetch(`${resolveBaseUrl()}/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    signal,
    cache: 'no-store',
    redirect: 'manual',
    headers: {
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })
  signal.throwIfAborted()
  rejectLoginResponse(response)
  if (!response.ok) throw await responseError(response)
  const data: unknown = await response.json().catch(() => null)
  signal.throwIfAborted()
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new PlatformApiError('未收到有效回执，请先核对原操作。', 'INVALID_RESPONSE', response.status)
  }
  return data as T
}

function invalidCheckout(): never {
  throw new PlatformApiError('结算资料不完整，请重新读取。', 'INVALID_RESPONSE', 200)
}

const present = (value: unknown) => typeof value === 'string' && !!value.trim()
const roundId = (value: unknown) => typeof value === 'string' && /^[A-Za-z0-9_-]{1,36}$/.test(value)
const options = (items: string[]) => Array.isArray(items) && items.length > 0
  && items.every(present) && new Set(items).size === items.length
const checkoutSignal = (signal: AbortSignal) => AbortSignal.any([signal, AbortSignal.timeout(20_000)])

export async function readCommerceRegions(signal: AbortSignal) {
  const data = await request<CommerceRegionsResponse>('/commerce/regions', { signal: checkoutSignal(signal) })
  if (!roundId(data.round_id) || data.last_receiver !== null || !present(data.pricing_disclaimer)
    || !options(data.carriers) || !data.carriers.includes(data.default_carrier_name)
    || !Array.isArray(data.regions) || !options(data.regions.map(region => region?.province))) invalidCheckout()
  for (const region of data.regions) {
    if (!Array.isArray(region.cities) || !options(region.cities.map(city => city?.city))
      || !region.cities.every(city => options(city.districts))) invalidCheckout()
  }
  return data
}

function cents(amount: number) {
  const value = Math.round(amount * 100)
  if (!Number.isSafeInteger(value) || value < 0 || value / 100 !== amount) invalidCheckout()
  return value
}

// 仅核对同一回包内的分值和数量。任何一行不符，整份报价都不能用于展示或确认。
export function validateQuote(data: CommerceQuoteResponse, items: CommerceQuoteItemInput[]) {
  if (!data || !roundId(data.round_id) || typeof data.server_time !== 'string'
    || !/(?:Z|[+-]\d{2}:\d{2})$/.test(data.server_time) || !Number.isFinite(Date.parse(data.server_time))
    || !present(data.pricing_disclaimer) || !Array.isArray(data.items)
    || !items.length || items.length > 50 || data.items.length !== items.length) invalidCheckout()
  const bySku = new Map(data.items.map(line => [line?.sku_id, line]))
  if (bySku.size !== items.length || new Set(items.map(line => line.sku_id)).size !== items.length) invalidCheckout()
  let total = 0
  const aligned = items.map(input => {
    const line = bySku.get(input.sku_id)
    if (!line || ![line.name, line.brand, line.model_code, line.category_name].every(present)
      || line.quantity !== input.quantity || !Number.isSafeInteger(line.quantity) || line.quantity < 1 || line.quantity > 999
      || line.evidence_fingerprint !== (input.evidence_fingerprint ?? null)
      || !Number.isSafeInteger(line.stock_count) || line.stock_count < 0
      || line.shortage_quantity !== Math.max(line.quantity - line.stock_count, 0)
      || cents(line.subtotal) !== cents(line.unit_price) * line.quantity) invalidCheckout()
    total += cents(line.subtotal)
    return line
  })
  if (cents(data.total_amount) !== total || data.can_submit !== aligned.every(line => !line.shortage_quantity))
    invalidCheckout()
  return { ...data, items: aligned }
}

export async function readCommerceQuote(items: CommerceQuoteItemInput[], signal: AbortSignal) {
  const data = await request<CommerceQuoteResponse>('/commerce/quote', {
    method: 'POST', signal: checkoutSignal(signal),
    body: JSON.stringify({ items: items.map(({ sku_id, quantity, evidence_fingerprint }) =>
      ({ sku_id, quantity, evidence_fingerprint })) }),
  })
  return validateQuote(data, items)
}

export async function createSandboxOrder(body: string, signal: AbortSignal) {
  return request<SandboxOrderReceipt>('/commerce/orders', {
    method: 'POST', body, signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]),
  })
}

export async function sendSandboxOrderCommand(orderId: string, action: 'pay' | 'cancel', body: string,
  signal: AbortSignal) {
  return request<SandboxOrderReceipt>(`/commerce/orders/${encodeURIComponent(orderId)}/${action}`, {
    method: 'POST', body, signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]),
  })
}

export type RoundReceipt = { previous_round_id: string; round_id: string; server_time: string; replayed: boolean }

export async function resetSandboxRound(round: string, key: string) {
  const result = await request<RoundReceipt>('/commerce/sandbox-orders', {
    method: 'DELETE', headers: { 'X-Sandbox-Round': round, 'Idempotency-Key': key },
    signal: AbortSignal.timeout(30_000),
  })
  if (result.previous_round_id !== round || !roundId(result.round_id) || result.round_id === round
    || !Number.isFinite(Date.parse(result.server_time)) || typeof result.replayed !== 'boolean') invalidCheckout()
  return result
}
