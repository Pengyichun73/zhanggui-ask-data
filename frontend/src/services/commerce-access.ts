import type { PlatformOrderRow, RealOrder } from './order-reading'

export type OrderScope = 'mine' | 'all'
export type CommerceAction = 'pay' | 'cancel' | 'advance' | 'toggle_anomaly' | 'confirm_receipt' | 'complete'
  | 'apply_postsale' | 'review' | 'return' | 'inspect' | 'refund' | 'reship' | 'postsale_advance'
  | 'postsale_anomaly' | 'replacement_receipt'

export function canManageSandbox(roles: readonly string[]) {
  return roles.includes('super_admin') || roles.includes('platform_admin')
}

// 本人范围由服务端按当前身份过滤。后台范围不能继承本人动作。
export function allowsAction(order: PlatformOrderRow | RealOrder, action: CommerceAction,
  scope: OrderScope, round: string, roles: readonly string[]) {
  if (order.source !== 'sandbox' || !round || order.round_id !== round || !order.order_status
    || !order.version || order.capabilities?.[`can_${action}`] !== true) return false
  if (scope === 'all' && (!canManageSandbox(roles)
    || !['advance', 'toggle_anomaly', 'review', 'inspect', 'refund', 'reship', 'postsale_advance', 'postsale_anomaly'].includes(action))) return false
  if (scope === 'mine' && ['review', 'inspect', 'refund', 'reship'].includes(action)) return false
  switch (action) {
    case 'pay': return order.order_status === '待支付' && !!order.expires_at
    case 'cancel': return ['待支付', '待发货'].includes(order.order_status)
    case 'advance': return ['待发货', '已发货'].includes(order.order_status)
    case 'toggle_anomaly':
    case 'confirm_receipt': return order.order_status === '已发货'
    case 'complete': return order.order_status === '已签收'
    case 'apply_postsale': return ['已签收', '已完成'].includes(order.order_status)
    default: return false // 售后单与明细须另核版本和能力
  }
}
