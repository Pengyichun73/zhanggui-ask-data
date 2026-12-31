import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { onAccessInvalidated } from '../services/access-context'
import { PlatformApiError } from '../services/api'
import { loginCheck } from '../services/auth'
import {
  createSandboxOrder, readCommerceQuote, readCommerceRegions, validateQuote,
  type CommerceQuoteItemInput, type CommerceQuoteResponse, type CommerceRegionsResponse, type SandboxOrderDetail,
} from '../services/commerce'
import {
  hasPendingCreation, isPurchaseChoiceCurrent, observeOperations, observeRound, retireRound, startOperation, type PurchaseChoice,
} from '../services/commerce-operations'
import { catalogId } from '../features/catalog/catalog-query'

export interface SandboxOrderDraftItem {
  skuId: string
  name: string
  modelCode: string
  brand: string
  quantity: number
  evidenceFingerprint?: string | null
}

type DraftLine = Omit<SandboxOrderDraftItem, 'quantity'> & { quantity: string; selected: boolean; index: number }
type CheckoutProps = {
  open: boolean
  items: SandboxOrderDraftItem[]
  sourceType: 'sku_detail' | 'selection_list' | 'selection_plan'
  sourcePlanId?: string | null
  purchaseChoice?: PurchaseChoice
}

function lineError(line: DraftLine) {
  if (!catalogId.test(line.skuId)) return '商品编号无效，请重新选择。'
  if (!line.quantity.trim()) return '请填写购买数量。'
  if (/^0+$/.test(line.quantity)) return '至少 1 件，如不购买请取消勾选。'
  if (!/^[0-9]+$/.test(line.quantity) || Number(line.quantity) > 999) return '数量需为 1 至 999 的整数。'
  return ''
}

function reportFields(error: PlatformApiError, selected: DraftLine[]) {
  const errors = new Map<number, string>()
  if (!error.details || typeof error.details !== 'object') return errors
  const details = error.details as { sku_ids?: unknown; fields?: unknown }
  if (error.code === 'ITEM_UNAVAILABLE' && Array.isArray(details.sku_ids)) {
    const unavailable = new Set(details.sku_ids)
    for (const line of selected) {
      if (unavailable.has(line.skuId)) errors.set(line.index, '此商品暂不可购买。')
    }
  }
  if (error.status === 422 && Array.isArray(details.fields)) {
    for (const field of details.fields) {
      if (!Array.isArray(field?.path)) continue
      const pos = field.path.indexOf('items')
      const index = field.path[pos + 1]
      const line = pos >= 0 && Number.isSafeInteger(index) ? selected[index] : undefined
      if (line) errors.set(line.index, error.code === 'DUPLICATE_SKU' ? '此商品重复，请取消勾选重复行。' : '请核对商品和数量。')
    }
  }
  return errors
}

function quoteFingerprint(value: CommerceQuoteResponse) {
  return JSON.stringify({
    round_id: value.round_id,
    items: value.items.map(item => [item.sku_id, item.quantity, item.unit_price]),
  })
}

export function useCheckout(props: CheckoutProps, close: () => void) {
  const lines = ref<DraftLine[]>([])
  const selected = computed(() => lines.value.filter(line => line.selected))
  const problems = computed(() => {
    const errors = new Map<number, string>()
    const seen = new Set<string>()
    for (const line of selected.value) {
      const message = seen.has(line.skuId) ? '此商品重复，请取消勾选重复行。' : lineError(line)
      if (message) errors.set(line.index, message)
      seen.add(line.skuId)
    }
    return errors
  })
  const dictionary = shallowRef<CommerceRegionsResponse>()
  const quote = shallowRef<CommerceQuoteResponse>()
  const prices = computed(() => new Map(quote.value?.items.map(item => [item.sku_id, item] as const)))
  const dictionaryError = ref('')
  const quoteError = ref('')
  const responseErrors = shallowRef(new Map<number, string>())
  const loadingRegions = ref(false)
  const loadingQuote = ref(false)
  const round = ref('')
  const roundChanged = ref(false)
  const blocked = ref(false)
  const province = ref('')
  const city = ref('')
  const district = ref('')
  const carrier = ref('')
  const deliveryNotice = ref('')
  const carrierInvalid = ref(false)
  const confirmedQuote = ref('')
  const submitting = ref(false)
  const submitError = ref('')
  const createdOrder = shallowRef<SandboxOrderDetail>()
  let generation = 0
  const cities = computed(() => dictionary.value?.regions.find(row => row.province === province.value)?.cities ?? [])
  const districts = computed(() => cities.value.find(row => row.city === city.value)?.districts ?? [])
  const payImmediately = ref(true)
  const removeFromSelection = ref(false)
  const firstProblem = computed(() => selected.value.find(line => problems.value.has(line.index)
    || responseErrors.value.has(line.index) || prices.value.get(line.skuId)?.shortage_quantity))
  const quoteKey = computed(() => quote.value ? quoteFingerprint(quote.value) : '')
  const canConfirmQuote = computed(() => !!quote.value && !!dictionary.value && !loadingQuote.value
    && !problems.value.size && !responseErrors.value.size && selected.value.length > 0
    && selected.value.length <= 50 && quote.value.round_id === round.value
    && quote.value.items.length === selected.value.length)
  const canSubmit = computed(() => canConfirmQuote.value && !!quote.value?.can_submit
    && confirmedQuote.value === quoteKey.value && !!province.value && !!city.value && !!district.value
    && !!dictionary.value?.regions.find(region => region.province === province.value)?.cities
      .find(place => place.city === city.value)?.districts.includes(district.value)
    && !carrierInvalid.value && (!carrier.value || dictionary.value?.carriers.includes(carrier.value)))
  const canRead = () => props.open && !loginCheck.refreshing && !blocked.value && !roundChanged.value
  let regionRequest: AbortController | undefined
  let quoteRequest: AbortController | undefined
  let timer: number | undefined
  let stopObserving: (() => void) | undefined
  let initializing = false

  function clearQuote() {
    window.clearTimeout(timer)
    quoteRequest?.abort()
    quote.value = undefined
    quoteError.value = ''
    loadingQuote.value = false
    responseErrors.value = new Map()
    confirmedQuote.value = ''
    submitError.value = ''
  }
  function clearReads() {
    clearQuote()
    regionRequest?.abort()
    dictionary.value = undefined
    dictionaryError.value = ''
    loadingRegions.value = false
  }

  // 即使只刷新了一个区域，也不能把原轮次上的另一份结果沿用到新轮次。
  function acceptRound(value: string) {
    if (round.value && round.value !== value) {
      retireRound(round.value)
      clearReads()
      roundChanged.value = true
      return false
    }
    round.value = value
    if (quote.value || dictionary.value) observeRound(value)
    return canRead()
  }

  function selectProvince(value: string) {
    if (city.value || district.value) deliveryNotice.value = '省份已变化，请重新选择市和区县。'
    province.value = value
    city.value = district.value = ''
  }
  function selectCity(value: string) {
    if (district.value) deliveryNotice.value = '城市已变化，请重新选择区县。'
    city.value = value
    district.value = ''
  }
  async function reloadRegions() {
    if (!canRead()) return
    regionRequest?.abort()
    const current = regionRequest = new AbortController()
    loadingRegions.value = true
    dictionaryError.value = ''
    dictionary.value = undefined
    try {
      const data = await readCommerceRegions(current.signal)
      if (current.signal.aborted || !acceptRound(data.round_id)) return
      dictionary.value = data
      const previous = [province.value, city.value, district.value]
      if (province.value && !cities.value.length) province.value = ''
      if (city.value && !districts.value.length) city.value = ''
      if (district.value && !districts.value.includes(district.value)) district.value = ''
      if (previous[0] !== province.value || previous[1] !== city.value || previous[2] !== district.value)
        deliveryNotice.value = '原地区已失效，请重新选择。'
      if (carrier.value && !data.carriers.includes(carrier.value)) {
        carrier.value = ''
        carrierInvalid.value = true
      }
    } catch {
      if (!current.signal.aborted) dictionaryError.value = '暂时无法读取平台地区和承运商。'
    } finally {
      if (current === regionRequest) loadingRegions.value = false
    }
  }

  async function fetchQuote() {
    if (!canRead()) return
    const snapshot = selected.value.map(line => ({ ...line }))
    const items: CommerceQuoteItemInput[] = snapshot.map(line => ({
      sku_id: line.skuId, quantity: Number(line.quantity), evidence_fingerprint: line.evidenceFingerprint,
    }))
    const current = quoteRequest = new AbortController()
    try {
      const data = await readCommerceQuote(items, current.signal)
      if (!current.signal.aborted && acceptRound(data.round_id)) quote.value = data
      if (!current.signal.aborted && quote.value === data) {
        confirmedQuote.value = ''
        submitError.value = ''
      }
    } catch (error) {
      if (current.signal.aborted) return
      if (error instanceof PlatformApiError) responseErrors.value = reportFields(error, snapshot)
      quoteError.value = responseErrors.value.size
        ? '请调整标记的商品后重新核对。' : '暂时无法核对价格和库存，当前不能下单。'
    } finally {
      if (current === quoteRequest) loadingQuote.value = false
    }
  }
  function reloadQuote(debounce = false) {
    clearQuote()
    if (!canRead() || !selected.value.length || selected.value.length > 50 || problems.value.size) return
    loadingQuote.value = true
    if (debounce) timer = window.setTimeout(() => void fetchQuote(), 250)
    else void fetchQuote()
  }

  function syncOperations() {
    if (!props.open || loginCheck.refreshing) return
    const wasBlocked = blocked.value
    blocked.value = props.purchaseChoice
      ? !isPurchaseChoiceCurrent(props.purchaseChoice, round.value || props.purchaseChoice.round)
      : hasPendingCreation()
    if (blocked.value) clearReads()
    else if (wasBlocked && !initializing) reloadAll()
  }
  function reloadAll() {
    if (!canRead()) return
    void reloadRegions()
    reloadQuote()
  }
  function restart() {
    if (props.purchaseChoice) return close()
    round.value = ''
    roundChanged.value = false
    reloadAll()
  }
  function initModal() {
    initializing = true
    lines.value = props.items.map((item, index) => ({ ...item, index, selected: true, quantity: String(item.quantity) }))
    province.value = city.value = district.value = carrier.value = deliveryNotice.value = ''
    payImmediately.value = true
    removeFromSelection.value = carrierInvalid.value = roundChanged.value = blocked.value = false
    confirmedQuote.value = ''
    submitting.value = false
    submitError.value = ''
    createdOrder.value = undefined
    round.value = props.purchaseChoice?.round ?? ''
    stopObserving = observeOperations(syncOperations)
    syncOperations()
    initializing = false
    reloadAll()
  }
  function dispose() {
    generation++
    stopObserving?.()
    stopObserving = undefined
    clearReads()
  }
  watch(() => lines.value.map(line => [line.selected, line.quantity]), () => {
    if (!initializing && props.open) reloadQuote(true)
  }, { flush: 'sync' })
  watch(() => props.open, open => {
    dispose()
    if (open) initModal()
  }, { immediate: true })
  watch(() => loginCheck.refreshing, refreshing => {
    if (!props.open) return
    clearReads()
    if (!refreshing) {
      const wasBlocked = blocked.value
      syncOperations()
      if (!wasBlocked) reloadAll()
    }
  }, { flush: 'sync' })
  const refreshStock = () => {
    if (!props.open || loginCheck.refreshing) return
    const wasBlocked = blocked.value
    syncOperations()
    if (!wasBlocked && canRead()) reloadQuote()
  }

  function confirmQuote() {
    if (!canConfirmQuote.value || !quote.value || !quote.value.can_submit) return
    confirmedQuote.value = quoteFingerprint(quote.value)
    submitError.value = ''
  }

  async function submit() {
    const current = generation
    if (submitting.value || !canSubmit.value || !quote.value) return
    const snapshot = selected.value.map(line => ({ ...line }))
    const items = snapshot.map(line => {
      const price = prices.value.get(line.skuId)
      return {
        sku_id: line.skuId,
        quantity: Number(line.quantity),
        expected_unit_price: price?.unit_price ?? Number.NaN,
        evidence_fingerprint: line.evidenceFingerprint ?? null,
      }
    })
    const controller = new AbortController()
    submitting.value = true
    submitError.value = ''
    try {
      const result = await startOperation(
        { round_id: round.value, action: 'create' },
        {
          round_id: round.value,
          source_type: props.sourceType,
          source_plan_id: props.sourcePlanId ?? undefined,
          items,
          receiver: { province: province.value, city: city.value, district: district.value },
          pay_immediately: payImmediately.value,
          carrier_name: carrier.value || undefined,
        },
        (body, signal) => createSandboxOrder(body, signal),
        controller.signal,
        { separatePurchase: props.purchaseChoice, warn: message => { submitError.value = message } },
      )
      if (current !== generation || roundChanged.value || round.value !== result.round_id) return
      if (result.outcome === 'succeeded') {
        if (result.operation.replayed) removeFromSelection.value = false
        createdOrder.value = result.order
        submitError.value = ''
        return
      }
      if (result.outcome === 'rejected') {
        const details = result.error.details
        const latest = details && typeof details === 'object' && 'latest_quote' in details
          ? details.latest_quote : undefined
        if (latest && typeof latest === 'object') {
          try {
            const latestQuote = validateQuote(latest as CommerceQuoteResponse, items)
            if (!acceptRound(latestQuote.round_id)) return
            quote.value = latestQuote
            confirmedQuote.value = ''
          } catch { /* 保留原报价并要求重新读取 */ }
        }
        responseErrors.value = new Map()
        submitError.value = result.error.code === 'CHECKOUT_CONFLICT'
          ? '价格或库存已变化，请先核对最新整单报价。' : result.error.message
        return
      }
      submitError.value = '原操作尚未完成，请先核对原操作。'
    } catch (error) {
      if (current !== generation) return
      if (error instanceof PlatformApiError) submitError.value = error.message
      else submitError.value = '暂未确认下单结果，请先核对原操作。'
    } finally {
      if (current === generation) submitting.value = false
    }
  }
  function invalidateRound(event: Event) {
    if (!props.open || (round.value && round.value !== (event as CustomEvent<string>).detail)) return
    roundChanged.value = true
    createdOrder.value = undefined
    clearReads()
    province.value = city.value = district.value = carrier.value = ''
  }
  window.addEventListener('zhanggui:round-changed', invalidateRound)
  window.addEventListener('zhanggui:commerce-changed', refreshStock)
  const unsubscribe = onAccessInvalidated(() => {
    dispose()
    if (props.open) close()
  })
  onScopeDispose(() => {
    dispose()
    unsubscribe()
    window.removeEventListener('zhanggui:round-changed', invalidateRound)
    window.removeEventListener('zhanggui:commerce-changed', refreshStock)
  })
  return {
    lines, selected, firstProblem, problems, responseErrors, dictionary, quote, prices, dictionaryError, quoteError,
    loadingRegions, loadingQuote, round, roundChanged, blocked, province, city, district, cities, districts, carrier,
    deliveryNotice, carrierInvalid, payImmediately, removeFromSelection,
    confirmedQuote, canConfirmQuote, canSubmit, submitting, submitError, createdOrder,
    confirmQuote, submit, selectProvince, selectCity, reloadRegions, reloadQuote, restart,
  }
}
