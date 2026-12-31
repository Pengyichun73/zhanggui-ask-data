import { captureAccess, isCurrentAccess, onAccessInvalidated } from './access-context'
import { PlatformApiError } from './api'
import { auth, loginCheck } from './auth'
import { request, type SandboxOrderDetail } from './commerce'
import { canManageSandbox, type CommerceAction, type OrderScope } from './commerce-access'
import { validateOrder } from './order-reading'
import { scopedStorageKey } from './storage-scope'

type AdminAction = 'admin_advance' | 'admin_toggle_anomaly' | 'admin_postsale_advance' | 'admin_postsale_anomaly'
type Action = 'create' | CommerceAction | AdminAction
export type OperationRef = Readonly<{
  round_id: string
  idempotency_key: string
  action: Action
  order_id?: string
  order_detail_id?: string
  postsale_id?: string
}>
type PendingRef = Omit<OperationRef, 'idempotency_key'>
export type OperationResult = PendingRef & {
  operation: { action: Action; replayed: boolean; postsale_id?: string }
} & (
  | { outcome: 'succeeded'; order: SandboxOrderDetail }
  | { outcome: 'rejected'; error: { code: string; message: string; details?: unknown } }
  | { outcome: 'closed' | 'in_progress' }
)
const actions: Action[] = [
  'create', 'pay', 'cancel', 'advance', 'toggle_anomaly', 'confirm_receipt', 'complete',
  'apply_postsale', 'review', 'return', 'inspect', 'refund', 'reship', 'postsale_advance',
  'postsale_anomaly', 'replacement_receipt', 'admin_advance', 'admin_toggle_anomaly',
  'admin_postsale_advance', 'admin_postsale_anomaly',
]
const fields = ['round_id', 'action', 'idempotency_key', 'order_id', 'order_detail_id', 'postsale_id'] as const
const identifier = (value?: string) => typeof value === 'string' && /^[A-Za-z0-9_-]{1,50}$/.test(value)
function valid(value: OperationRef) {
  if (!value || !actions.includes(value.action) || !identifier(value.round_id) || value.round_id.length > 36
    || typeof value.idempotency_key !== 'string' || !/^[A-Za-z0-9_-]{8,128}$/.test(value.idempotency_key)
    || Object.keys(value).some(key => !fields.some(field => field === key))) return false
  const claim = ['review', 'return', 'inspect', 'refund', 'reship', 'postsale_advance', 'postsale_anomaly',
    'replacement_receipt', 'admin_postsale_advance', 'admin_postsale_anomaly'].includes(value.action)
  return (value.action === 'create' ? value.order_id === undefined : identifier(value.order_id))
    && (value.action === 'apply_postsale' ? identifier(value.order_detail_id) : value.order_detail_id === undefined)
    && (claim ? identifier(value.postsale_id) : value.postsale_id === undefined)
}

export function operationScope(ref: OperationRef): OrderScope {
  return ref.action.startsWith('admin_') || ['review', 'inspect', 'refund', 'reship'].includes(ref.action) ? 'all' : 'mine'
}
const eventName = 'zhanggui:commerce-pending'
const storageBase = 'zhanggui.commerce.pending.v1'
const prefix = () => scopedStorageKey(storageBase) + ':'
const storageKey = (ref: OperationRef) => prefix() + ref.round_id + ':' + ref.idempotency_key
const notify = () => window.dispatchEvent(new Event(eventName))
const memory = new Map<string, OperationRef>()
let lastRound: string | undefined
const retired = new Set<string>()
const roundNotice = () => scopedStorageKey('zhanggui.commerce.retired.v1')
const separatePurchases = new WeakMap<object, { epoch: number; account: string; keys: string[] }>()
export type PurchaseChoice = Readonly<{ round: string }>

// 用户明确选择另一笔购买后，仅为此草稿发放一次性许可。刷新、换账号、轮次或未决清单变化即失效。
export function chooseSeparatePurchase(): PurchaseChoice {
  const pending = pendingOperations('mine', lastRound).filter(item => item.action === 'create')
  const round = lastRound ?? pending[0]?.round_id
  if (!round || !pending.length || pending.some(item => item.round_id !== round))
    throw new Error('请先核对当前轮次与上次下单。')
  const choice = Object.freeze({ round })
  separatePurchases.set(choice, { epoch: captureAccess(), account: prefix(), keys: pending.map(storageKey).sort() })
  return choice
}

export function isPurchaseChoiceCurrent(choice: PurchaseChoice, round = choice.round) {
  const original = separatePurchases.get(choice)
  if (!original || round !== choice.round || (lastRound && lastRound !== round)) return false
  const competing = pendingOperations('mine', round).filter(item => item.action === 'create')
  return isCurrentAccess(original.epoch) && original.account === prefix()
    && JSON.stringify(original.keys) === JSON.stringify(competing.map(storageKey).sort())
}
const sending = new Set<string>()
type Send = (body: string, signal: AbortSignal) => Promise<SandboxOrderDetail & { operation: OperationResult['operation'] }>
const originals = new Map<string, { ref: OperationRef; body: string; send: Send; epoch: number }>()
onAccessInvalidated(() => {
  originals.clear()
  sending.clear()
  retired.clear()
  lastRound = undefined
  notify()
})

function available(scope: OrderScope) {
  if (loginCheck.refreshing || !auth.checked || auth.error || !auth.user?.active
    || scopedStorageKey(storageBase) !== storageBase + '.account.' + auth.user.id) return false
  return scope === 'mine' || canManageSandbox(auth.user?.roles ?? [])
}

export function pendingOperations(scope: OrderScope, round?: string): OperationRef[] {
  if (!available(scope)) return []
  const start = prefix()
  const records = new Map<string, OperationRef>()
  const accept = (key: string, ref: OperationRef) => {
    if (valid(ref) && key === storageKey(ref) && (!round || ref.round_id === round)
      && operationScope(ref) === scope) records.set(key, Object.freeze(ref))
  }
  try {
    for (let index = 0; index < localStorage.length; index++) {
      const key = localStorage.key(index)
      if (!key?.startsWith(start)) continue
      try { accept(key, JSON.parse(localStorage.getItem(key) ?? 'null')) } catch { /* 跳过损坏的引用 */ }
    }
  } catch { /* 受限浏览器仅保留本页引用 */ }
  for (const [key, ref] of memory) if (key.startsWith(start)) accept(key, ref)
  return [...records.values()]
}

// 原文比面板存活得久。即使已离开订单页，也要撤销被其他标签核实过的重试入口。
function onOperationStorage(event: StorageEvent) {
  if (event.key === roundNotice() && event.newValue) {
    retireRound(event.newValue, false)
    return
  }
  if (event.key && !event.key.startsWith(prefix())) return
  if (event.key && event.newValue === null) {
    memory.delete(event.key)
    originals.delete(event.key)
    window.dispatchEvent(new Event('zhanggui:commerce-changed'))
  }
  notify()
}
window.addEventListener('storage', onOperationStorage)
if (import.meta.hot) import.meta.hot.dispose(() => window.removeEventListener('storage', onOperationStorage))

export function observeOperations(sync: () => void) {
  const foreground = () => { if (!document.hidden) sync() }
  window.addEventListener(eventName, sync)
  document.addEventListener('visibilitychange', foreground)
  window.addEventListener('pageshow', foreground)
  return () => {
    window.removeEventListener(eventName, sync)
    document.removeEventListener('visibilitychange', foreground)
    window.removeEventListener('pageshow', foreground)
  }
}

export function observeRound(round: string) {
  if (lastRound === round || retired.has(round)) return
  if (lastRound) retireRound(lastRound)
  lastRound = round
  notify()
}

export function hasPendingCreation() {
  return pendingOperations('mine', lastRound).some(item => item.action === 'create')
}

export function retireRound(round: string, broadcast = true) {
  if (!identifier(round) || retired.has(round)) return
  retired.add(round)
  if (lastRound === round) lastRound = undefined
  for (const scope of ['mine', 'all'] as const) {
    for (const ref of pendingOperations(scope, round)) finishOperation(ref)
  }
  if (broadcast) {
    try { localStorage.setItem(roundNotice(), round) } catch { /* 其他页面读取时再核对 */ }
  }
  window.dispatchEvent(new CustomEvent('zhanggui:round-changed', { detail: round }))
  window.dispatchEvent(new Event('zhanggui:commerce-changed'))
}

function requirePending(ref: OperationRef) {
  const stored = pendingOperations(operationScope(ref), ref.round_id)
    .some(value => fields.every(field => value[field] === ref[field]))
  if (!stored) throw new PlatformApiError('请重新核对当前账号与操作范围。', 'OPERATION_SCOPE_CHANGED', 403)
}
function checkReceipt(ref: OperationRef, result: OperationResult) {
  if (!result || result.action !== ref.action || result.round_id !== ref.round_id
    || result.operation?.action !== ref.action || typeof result.operation.replayed !== 'boolean'
    || !['succeeded', 'rejected', 'closed', 'in_progress'].includes(result.outcome)
    || (ref.order_id && result.order_id !== ref.order_id)
    || result.order_detail_id !== ref.order_detail_id || (ref.postsale_id && result.postsale_id !== ref.postsale_id)
    || (result.outcome !== 'succeeded' && (result.order_id !== ref.order_id || result.postsale_id !== ref.postsale_id)))
    throw new PlatformApiError('回执与原操作不符，请继续核对。', 'IDEMPOTENCY_CONFLICT', 409)
  if (result.outcome === 'succeeded') {
    if ((result.postsale_id && !ref.postsale_id && ref.action !== 'apply_postsale')
      || (result.operation.postsale_id !== undefined && result.operation.postsale_id !== result.postsale_id))
      throw new PlatformApiError('回执目标不一致。', 'IDEMPOTENCY_CONFLICT', 409)
    validateOrder(result.order, 'sandbox', ref.round_id)
    if (result.order.order_id !== result.order_id
      || (ref.order_detail_id && !result.order.items.some(line => line.order_detail_id === ref.order_detail_id))
      || (ref.action === 'apply_postsale' && !result.postsale_id)
      || (result.postsale_id && !result.order.postsales.some(claim => claim.postsale_id === result.postsale_id
        && (!ref.order_detail_id || ref.order_detail_id === claim.order_detail_id))))
      throw new PlatformApiError('订单与原目标不符。', 'IDEMPOTENCY_CONFLICT', 409)
  } else if (result.outcome === 'rejected' && (typeof result.error?.code !== 'string' || typeof result.error.message !== 'string')) {
    throw new PlatformApiError('原错误无法确认，请继续核对。', 'INVALID_RESPONSE', 200)
  }
  return result
}

const path = (ref: OperationRef) => '/commerce/operations/' + encodeURIComponent(ref.idempotency_key)
export async function readOperation(ref: OperationRef, signal: AbortSignal) {
  requirePending(ref)
  const result = await request<OperationResult>(path(ref) + '?' + new URLSearchParams({ round_id: ref.round_id }), {
    signal: AbortSignal.any([signal, AbortSignal.timeout(15_000)]),
  })
  return checkReceipt(ref, result)
}

export async function closeIfUnprocessed(ref: OperationRef, signal: AbortSignal) {
  requirePending(ref)
  if (retired.has(ref.round_id) || (lastRound && lastRound !== ref.round_id))
    throw new PlatformApiError('轮次已变化，请重新读取。', 'ROUND_CHANGED', 409)
  if (originals.has(storageKey(ref)) || submitting(ref)) throw new Error('原请求仍在本页，请先核对。')
  const { idempotency_key: _key, ...target } = ref
  const result = await request<OperationResult>(path(ref) + '/close-if-unprocessed', {
    method: 'POST', body: JSON.stringify(target), signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]),
  })
  return checkReceipt(ref, result)
}

export const submitting = (ref: OperationRef) => sending.has(storageKey(ref))
export function canRetry(ref: OperationRef) {
  const original = originals.get(storageKey(ref))
  return !!original && fields.every(field => original.ref[field] === ref[field])
    && !retired.has(ref.round_id) && (!lastRound || lastRound === ref.round_id)
    && isCurrentAccess(original.epoch) && available(operationScope(ref))
}

function sameObject(a: OperationRef, b: OperationRef) {
  if (a.action === 'create' || b.action === 'create') return a.action === b.action
  if (a.postsale_id || b.postsale_id) return !!a.postsale_id && a.postsale_id === b.postsale_id
  if (a.order_detail_id || b.order_detail_id) return !!a.order_detail_id && a.order_detail_id === b.order_detail_id
  return a.order_id === b.order_id
}

// 后续交易入口在用户确认后传入完整业务输入及该动作的发送函数。正文仅驻留内存。
export async function startOperation(target: PendingRef, input: Record<string, unknown>, send: Send,
  signal: AbortSignal, options: { separatePurchase?: PurchaseChoice; warn: (message: string) => void }) {
  signal.throwIfAborted()
  const ref = Object.freeze({ ...target, idempotency_key: crypto.randomUUID() })
  if (!valid(ref) || !available(operationScope(ref))) throw new Error('原操作范围不可确认。')
  if (retired.has(ref.round_id) || (lastRound && lastRound !== ref.round_id))
    throw new PlatformApiError('轮次已变化，请重新读取。', 'ROUND_CHANGED', 409)
  const competing = (['mine', 'all'] as const).flatMap(scope => pendingOperations(scope, ref.round_id))
    .filter(item => sameObject(ref, item))
  const choice = options.separatePurchase
  if (choice ? ref.action !== 'create' || !isPurchaseChoiceCurrent(choice, ref.round_id) : competing.length > 0)
    throw new PlatformApiError('未决操作已变化，请先核对原结果。', 'OPERATION_IN_PROGRESS', 409)
  if (ref.action === 'create' && (!Array.isArray(input.items) || !input.items.length || input.items.length > 50
    || input.items.some(line => !line || !line.sku_id || !Number.isSafeInteger(line.quantity)
      || line.quantity < 1 || line.quantity > 999 || !Number.isFinite(line.expected_unit_price)
      || Math.round(line.expected_unit_price * 100) / 100 !== line.expected_unit_price)
    || new Set(input.items.map(line => line.sku_id)).size !== input.items.length
    || typeof input.pay_immediately !== 'boolean'))
    throw new Error('请重新报价并确认各行数量和单价。')
  if (ref.action !== 'create' && !Number.isSafeInteger(input.expected_version))
    throw new Error('请先核对原版本。')
  if (ref.order_detail_id && input.order_detail_id !== ref.order_detail_id)
    throw new Error('请先核对原明细。')
  const body = JSON.stringify({ ...input, round_id: ref.round_id, idempotency_key: ref.idempotency_key })
  const key = storageKey(ref)
  originals.set(key, { ref, body, send, epoch: captureAccess() })
  memory.set(key, ref)
  try { localStorage.setItem(key, JSON.stringify(ref)) }
  catch {
    options.warn('此设备无法保存操作记录，刷新后请从订单记录核对。')
  }
  try {
    const result = await retryOperation(ref, signal)
    if (choice && result.outcome === 'succeeded') separatePurchases.delete(choice)
    if (result.outcome !== 'in_progress' && key === storageKey(ref)) finishOperation(ref, result.outcome === 'succeeded')
    return result
  } catch (error) {
    if (error instanceof PlatformApiError && error.status === 422 && key === storageKey(ref)) finishOperation(ref)
    throw error
  }
}

export async function retryOperation(ref: OperationRef, signal: AbortSignal) {
  requirePending(ref)
  const key = storageKey(ref)
  const original = originals.get(key)
  if (!original || !canRetry(ref) || sending.has(key)) throw new Error('请核对原操作。')
  signal.throwIfAborted()
  sending.add(key)
  notify()
  try {
    const order = await original.send(original.body, AbortSignal.any([signal, AbortSignal.timeout(30_000)]))
    signal.throwIfAborted()
    if (!isCurrentAccess(original.epoch) || originals.get(key) !== original || !canRetry(ref))
      throw new Error('原操作范围已变化，请重新核对。')
    const result = checkReceipt(ref, {
      ...ref, order, order_id: order.order_id, operation: order.operation, outcome: 'succeeded',
      postsale_id: ref.action === 'apply_postsale'
        ? order.postsales.find(claim => claim.order_detail_id === ref.order_detail_id && claim.postsale_id === order.operation.postsale_id)?.postsale_id
        : ref.postsale_id,
    })
    return result
  } catch (error) {
    if (isCurrentAccess(original.epoch) && originals.get(key) === original && error instanceof PlatformApiError) {
      if (error.code === 'IDEMPOTENCY_CONFLICT') originals.delete(key)
      if (error.code === 'ROUND_CHANGED') retireRound(ref.round_id)
      if (error.code === 'OPERATION_CLOSED') {
        originals.delete(key)
        return readOperation(ref, signal)
      }
      if (error.status === 409 && error.details && typeof error.details === 'object' && 'operation' in error.details) {
        const operation = error.details.operation as OperationResult['operation']
        return checkReceipt(ref, { ...ref, outcome: 'rejected', operation,
          error: { code: error.code, message: error.message, details: error.details } })
      }
    }
    throw error
  } finally {
    sending.delete(key)
    notify()
  }
}

export function finishOperation(ref: OperationRef, succeeded = false) {
  const key = storageKey(ref)
  memory.delete(key)
  originals.delete(key)
  try { localStorage.removeItem(key) } catch { /* 下次可安全重查 */ }
  if (succeeded) window.dispatchEvent(new Event('zhanggui:commerce-changed'))
  notify()
}
