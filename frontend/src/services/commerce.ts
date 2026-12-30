import { resolveBaseUrl } from './analytics'
import { PlatformApiError } from './api'

export interface CommerceRegionProvince {
  province: string
  cities: { city: string; districts: string[] }[]
}

export interface CommerceReceiver {
  receiver_name: string
  receiver_phone: string
  province: string
  city: string
  district: string
  street_address: string
}

export interface CommerceRegionsResponse {
  regions: CommerceRegionProvince[]
  carriers: string[]
  last_receiver: CommerceReceiver | null
  pricing_disclaimer: string
}

export interface CommerceQuoteItemInput {
  sku_id: string
  quantity: number
  evidence_fingerprint?: string | null
}

export interface CommerceQuoteItem {
  sku_id: string
  zg_sku_id: string | null
  name: string
  brand: string
  model_code: string
  category_name: string
  quantity: number
  unit_price: number
  subtotal: number
  stock_count: number
  bridged: boolean
  evidence_fingerprint: string | null
}

export interface CommerceQuoteResponse {
  items: CommerceQuoteItem[]
  total_amount: number
  pricing_disclaimer: string
}

export interface SandboxLogisticsNode {
  stage: number
  title: string
  location: string
  detail: string
  time: string
  anomaly: boolean
}

export interface SandboxOrderItem {
  catalog_sku_id: string
  zg_sku_id: string
  order_detail_id?: string
  name: string
  brand: string
  model_code: string
  category_name: string
  quantity: number
  unit_price: number
  subtotal: number
  evidence_fingerprint?: string | null
}

export interface SandboxPostsale {
  postsale_id: string
  order_detail_id: string
  postsale_type: '退款' | '退货' | '换货'
  postsale_reason: string
  postsale_status: string
  refund_amount: number
  return_logistics_id: string | null
  create_time: string | null
  complete_time: string | null
}

export interface SandboxOrderDetail {
  order_id: string
  owner_id: string
  customer_id: string
  source_type: 'sku_detail' | 'selection_list' | 'selection_plan'
  source_plan_id: string | null
  order_status: string
  stage_index: number
  stage_label: string
  carrier_name: string | null
  logistics_id: string | null
  anomaly_code: string | null
  anomaly_note: string | null
  receiver_summary: string
  destination_city: string
  total_amount: number
  pricing_disclaimer: string
  create_time: string
  payment_time: string | null
  delivered_time: string | null
  complete_time: string | null
  items: SandboxOrderItem[]
  nodes: SandboxLogisticsNode[]
  postsales: SandboxPostsale[]
  capabilities: {
    can_pay: boolean
    can_cancel: boolean
    can_advance: boolean
    can_toggle_anomaly: boolean
    can_confirm_receipt: boolean
    can_apply_postsale: boolean
  }
}

export interface CreateSandboxOrderPayload {
  source_type: 'sku_detail' | 'selection_list' | 'selection_plan'
  source_plan_id?: string | null
  idempotency_key: string
  items: CommerceQuoteItemInput[]
  receiver: CommerceReceiver
  pay_immediately: boolean
  carrier_name?: string | null
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${resolveBaseUrl()}/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: {
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const err = data?.error
    throw new PlatformApiError(
      typeof err?.message === 'string' ? err.message : `请求失败（HTTP ${response.status}）`,
      typeof err?.code === 'string' ? err.code : 'COMMERCE_REQUEST_FAILED',
      response.status,
    )
  }
  return data as T
}

export const commerceClient = {
  regions(signal?: AbortSignal) {
    return request<CommerceRegionsResponse>('/commerce/regions', { signal })
  },
  quote(items: CommerceQuoteItemInput[], signal?: AbortSignal) {
    return request<CommerceQuoteResponse>('/commerce/quote', {
      method: 'POST',
      body: JSON.stringify({ items }),
      signal,
    })
  },
  listOrders(scope: 'mine' | 'all' = 'mine', status?: string, signal?: AbortSignal) {
    const params = new URLSearchParams({ scope, limit: '50' })
    if (status) params.set('status', status)
    return request<{ items: SandboxOrderDetail[]; total: number }>(`/commerce/orders?${params.toString()}`, { signal })
  },
  createOrder(payload: CreateSandboxOrderPayload) {
    return request<SandboxOrderDetail>('/commerce/orders', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  payOrder(orderId: string) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/pay`, { method: 'POST' })
  },
  cancelOrder(orderId: string) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/cancel`, { method: 'POST' })
  },
  advanceLogistics(orderId: string, carrierName?: string | null) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/logistics/advance`, {
      method: 'POST',
      body: JSON.stringify({ carrier_name: carrierName || null }),
    })
  },
  toggleAnomaly(orderId: string, enabled: boolean, reason?: string | null) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/logistics/anomaly`, {
      method: 'POST',
      body: JSON.stringify({ enabled, reason: reason || null }),
    })
  },
  confirmReceipt(orderId: string) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/confirm-receipt`, {
      method: 'POST',
    })
  },
  createPostsale(orderId: string, payload: { order_detail_id?: string | null; postsale_type: '退款' | '退货' | '换货'; reason: string }) {
    return request<SandboxOrderDetail>(`/commerce/orders/${encodeURIComponent(orderId)}/postsale`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  reviewPostsale(postsaleId: string, action: 'approve' | 'reject' | 'complete', note?: string | null) {
    return request<SandboxOrderDetail>(`/commerce/postsales/${encodeURIComponent(postsaleId)}/review`, {
      method: 'POST',
      body: JSON.stringify({ action, note: note || null }),
    })
  },
  cleanupSandboxOrders() {
    return request<{ deleted_orders: number }>('/commerce/sandbox-orders', { method: 'DELETE' })
  },
}
