import { reactive, ref } from 'vue'
import { onAccessInvalidated, captureAccess, isCurrentAccess } from '../services/access-context'
import { PlatformApiError } from '../services/api'
import { request, type SandboxOrderDetail, type SandboxOrderReceipt } from '../services/commerce'
import type { OrderScope } from '../services/commerce-access'
import { startOperation, type OperationRef } from '../services/commerce-operations'

type Action = OperationRef['action']
type Target = { order_detail_id?: string; postsale_id?: string }
const paths: Partial<Record<Action, string>> = {
  advance: 'logistics/advance', toggle_anomaly: 'logistics/anomaly', confirm_receipt: 'confirm-receipt',
  complete: 'complete', apply_postsale: 'postsale', review: 'review', return: 'return', inspect: 'inspect',
  refund: 'refund', reship: 'reship', postsale_advance: 'logistics/advance', postsale_anomaly: 'logistics/anomaly',
  replacement_receipt: 'confirm-receipt',
}

// 列表重读可能重建组件。草稿仅在本页按轮次、范围、订单与具体目标保留。
const drafts = new Map<string, ReturnType<typeof newDraft>>()
export const selectedClaim = ref('')
function newDraft() {
  return reactive({ busy: false, message: '', reason: '', note: '', quantity: '', carrier: '', type: '退款', open: false })
}
function clearDrafts() {
  drafts.clear()
  selectedClaim.value = ''
}
onAccessInvalidated(clearDrafts)
window.addEventListener('zhanggui:round-changed', clearDrafts)

export function useFulfillment(order: () => SandboxOrderDetail, scope: OrderScope, target: Target = {}) {
  const initial = order()
  const key = JSON.stringify([initial.round_id, initial.order_id, scope, target])
  const draft = drafts.get(key) ?? newDraft()
  drafts.set(key, draft)

  async function run(action: Action, version: number, input: Record<string, unknown> = {}) {
    const current = order()
    const path = paths[action]
    if (!path || draft.busy || drafts.get(key) !== draft) return
    const command = scope === 'all' && ['advance', 'toggle_anomaly', 'postsale_advance', 'postsale_anomaly'].includes(action)
      ? ('admin_' + action) as Action : action
    const resource = target.postsale_id ? 'postsales/' + target.postsale_id : 'orders/' + current.order_id
    const url = '/commerce/' + resource + '/' + path + (command.startsWith('admin_') ? '?scope=all' : '')
    const epoch = captureAccess()
    draft.busy = true
    draft.message = ''
    try {
      const result = await startOperation(
        { round_id: current.round_id, order_id: current.order_id, ...target, action: command },
        { ...input, expected_version: version },
        (body, signal) => request<SandboxOrderReceipt>(url, { body, signal, method: 'POST' }),
        new AbortController().signal, { warn: text => { draft.message = text } },
      )
      if (!isCurrentAccess(epoch) || drafts.get(key) !== draft) return
      if (result.outcome === 'succeeded') {
        Object.assign(draft, newDraft())
        if (result.postsale_id) selectedClaim.value = result.postsale_id
      } else if (result.outcome === 'rejected') {
        draft.message = result.error.message
        window.dispatchEvent(new Event('zhanggui:commerce-changed'))
      } else draft.message = '请先核对原操作，再继续办理。'
    } catch (error) {
      draft.message = error instanceof PlatformApiError ? error.message : '暂未确认结果，请核对原操作。'
      if (error instanceof PlatformApiError && [401, 403, 404].includes(error.status))
        window.dispatchEvent(new Event('zhanggui:commerce-changed'))
    } finally {
      draft.busy = false
    }
  }
  return { draft, run }
}
