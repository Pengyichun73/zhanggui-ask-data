<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import OperationRecovery from '../../../components/commerce/OperationRecovery.vue'
import MotionModal from '../../../components/ui/MotionModal.vue'
import { useCheckout, type SandboxOrderDraftItem } from '../../../composables/useCheckout'
import type { PurchaseChoice } from '../../../services/commerce-operations'
import type { SandboxOrderDetail } from '../../../services/commerce'
import { orderHref } from '../../../services/order-targets'

export type { SandboxOrderDraftItem } from '../../../composables/useCheckout'
export type SelectionCheckoutSnapshot = { skuId: string; quantity: number; note: string; version: number; fingerprint: string }

const props = defineProps<{
  open: boolean
  purchaseChoice?: PurchaseChoice
  sourceType: 'sku_detail' | 'selection_list' | 'selection_plan'
  sourcePlanId?: string | null
  items: SandboxOrderDraftItem[]
  selectionRevision?: number
  selectionSnapshot?: SelectionCheckoutSnapshot[]
}>()
const emit = defineEmits<{
  close: []
  closed: []
  created: [payload: { order: SandboxOrderDetail; removeRequested: boolean; selectionRevision?: number; selectionSnapshot?: SelectionCheckoutSnapshot[] }]
}>()
const {
  lines, selected, firstProblem, problems, responseErrors, dictionary, quote, prices, dictionaryError, quoteError,
  loadingRegions, loadingQuote, round, roundChanged, blocked, province, city, district, cities, districts, carrier,
  deliveryNotice, carrierInvalid, payImmediately, removeFromSelection,
  confirmedQuote, canConfirmQuote, canSubmit, submitting, submitError, createdOrder,
  confirmQuote, submit, selectProvince, selectCity, reloadRegions, reloadQuote, restart,
} = useCheckout(props, () => emit('close'))

let emittedOrderId = ''
let original: { remove: boolean; revision?: number; snapshot?: SelectionCheckoutSnapshot[] } | undefined
function create() {
  if (!canSubmit.value || submitting.value) return
  original = { remove: removeFromSelection.value, revision: props.selectionRevision,
    snapshot: props.selectionSnapshot?.map(line => ({ ...line })) }
  void submit()
}
watch(createdOrder, order => {
  if (!order || order.order_id === emittedOrderId) return
  emittedOrderId = order.order_id
  emit('created', {
    order,
    removeRequested: !!original?.remove && removeFromSelection.value,
    selectionRevision: original?.revision,
    selectionSnapshot: original?.snapshot,
  })
})

const id = useId()
const body = ref<HTMLElement>()
const sourceLabel = computed(() => ({
  sku_detail: '商品型号', selection_list: '选型清单', selection_plan: '已保存方案',
})[props.sourceType])
const rows = computed(() => lines.value.map(line => ({
  line,
  price: prices.value.get(line.skuId),
  error: problems.value.get(line.index) || responseErrors.value.get(line.index),
})))
const problem = computed(() => {
  if (!selected.value.length) return '请先选择要下单的商品。'
  if (selected.value.length > 50) return '本次最多可选择 50 款不同的商品。'
  if (problems.value.size) return '请先核对标记的商品和数量。'
  if (quoteError.value) return quoteError.value
  return quote.value && !quote.value.can_submit ? '库存不足，请调整后再下单。' : ''
})
const money = (value: number) => '¥' + value.toFixed(2)
const orderLink = computed(() => createdOrder.value
  ? '#' + orderHref({ source: 'sandbox', order_id: createdOrder.value.order_id, round_id: createdOrder.value.round_id })
  : '')

function locate() {
  const row = firstProblem.value ?? lines.value[0]
  if (!row) return
  const control = document.getElementById(id + (row.selected ? '-qty-' : '-pick-') + row.index)
  if (control && body.value?.contains(control)) {
    control.focus({ preventScroll: true })
    control.scrollIntoView({ block: 'center' })
  }
}
</script>

<template>
  <MotionModal :open="open" size="checkout" :labelled-by="id" @close="emit('close')" @closed="emit('closed')">
    <section class="checkout-sheet">
      <header class="checkout-head">
        <div>
          <span class="eyebrow">沙箱演示 · {{ sourceLabel }}</span>
          <h2 :id="id" tabindex="-1" autofocus>核对订单</h2>
          <p>仅模拟交易，不会实际扣款。报价不锁库存，提交时需重新核对。</p>
        </div>
        <button type="button" class="button secondary" @click="emit('close')">返回</button>
      </header>

      <div ref="body" class="checkout-body">
        <div v-if="roundChanged" class="notice" role="alert">
          <span>演示轮次已变化，原报价已失效。请重新核对本次选择。</span>
          <button class="button secondary" type="button" @click="restart">{{ purchaseChoice ? '返回核对' : '重新报价' }}</button>
        </div>
         <div v-else-if="blocked" class="notice" role="alert">
          <span>{{ purchaseChoice ? '上次下单的核对状态已变化，请返回后重新选择。' : '有下单操作待核对，已暂停本次报价。' }}</span>
          <a class="button secondary" href="#/orders">核对上次下单</a>
        </div>
        <p v-else-if="purchaseChoice" class="notice">这是另一笔购买。上一笔仍可能成功，本次独立核价。</p>
        <OperationRecovery v-if="open && !roundChanged" scope="mine" creation-only
          :round="round || undefined" @expired="emit('close')" />

         <section v-if="createdOrder" class="success-panel" role="status">
           <h3>演示订单已创建</h3>
           <p>沙箱演示 · {{ sourceLabel }} · 轮次 {{ createdOrder.round_id }}</p>
           <p>原操作已成功，当前状态为「{{ createdOrder.order_status }}」。请以订单详情显示的状态为准。</p>
           <p>订单号 {{ createdOrder.order_id }} · 成交金额 {{ money(createdOrder.total_amount) }}</p>
           <p v-if="createdOrder.order_status === '待支付' && createdOrder.expires_at">
             请在 {{ new Date(createdOrder.expires_at).toLocaleString('zh-CN') }} 前完成支付。
           </p>
           <div class="success-actions">
             <a class="button primary" :href="orderLink">查看订单</a>
             <button type="button" class="button secondary" @click="emit('close')">返回原页面</button>
           </div>
         </section>

         <template v-else-if="!blocked && !roundChanged">
          <div v-if="problem" class="notice" role="alert" tabindex="-1">
            <strong>{{ problem }}</strong>
            <button v-if="firstProblem || !selected.length" type="button" class="button secondary" @click="locate">
              {{ !selected.length ? '重新选择' : firstProblem && prices.get(firstProblem.skuId)?.shortage_quantity ? '调整缺货商品' : '定位问题行' }}
            </button>
          </div>

          <div class="section-title">
            <h3>本次购买 · {{ selected.length }} 款</h3>
            <button type="button" class="button secondary" :disabled="loadingQuote || !selected.length || !!problems.size || selected.length > 50"
              @click="reloadQuote()">{{ loadingQuote ? '正在核价…' : '重新报价' }}</button>
          </div>
          <ul class="checkout-lines" :aria-busy="loadingQuote">
            <li v-for="{ line, price, error } in rows" :key="line.index" :class="{ excluded: !line.selected }">
              <label class="pick">
                <input :id="id + '-pick-' + line.index" v-model="line.selected" type="checkbox" />
                <span>
                  <strong>{{ price?.name || line.name }}</strong>
                  <small>{{ price?.brand || line.brand }} · {{ price?.model_code || line.modelCode }}</small>
                </span>
              </label>
              <template v-if="line.selected">
                <label class="quantity">数量
                  <input :id="id + '-qty-' + line.index" v-model="line.quantity" type="text" inputmode="numeric"
                    :aria-label="line.modelCode + ' 购买数量'" :aria-describedby="id + '-info-' + line.index"
                    :aria-invalid="!!error" />
                </label>
                <div :id="id + '-info-' + line.index" class="line-data">
                  <strong v-if="error" class="problem">
                    {{ error }}
                  </strong>
                  <template v-else-if="price">
                    <span>单价 <b>{{ money(price.unit_price) }}</b></span>
                    <span>可用 <b>{{ price.stock_count }} 件</b></span>
                    <span :class="{ problem: price.shortage_quantity }">
                      缺口 <b>{{ price.shortage_quantity }} 件</b>
                    </span>
                    <span>小计 <b>{{ money(price.subtotal) }}</b></span>
                  </template>
                  <span v-else>{{ loadingQuote ? '正在核对价格与库存…' : '待报价' }}</span>
                </div>
              </template>
              <small v-else>本次不购买，可重新勾选</small>
            </li>
          </ul>

          <section class="delivery" :aria-busy="loadingRegions">
            <div class="section-title">
              <h3>虚拟收货与承运商</h3>
              <button type="button" class="button secondary" :disabled="loadingRegions" @click="reloadRegions">重读地区与承运商</button>
            </div>
            <p>平台模拟收货人，仅需选择省、市和区县。</p>
            <p v-if="loadingRegions" role="status">正在读取平台字典…</p>
            <p v-else-if="dictionaryError" role="alert" class="problem">{{ dictionaryError }}</p>
            <div v-else-if="dictionary" class="region-grid">
              <label>省份
                <select :value="province" @change="selectProvince(($event.target as HTMLSelectElement).value)">
                  <option value="" disabled>选择省份</option>
                  <option v-for="region in dictionary.regions" :key="region.province" :value="region.province">{{ region.province }}</option>
                </select>
              </label>
              <label>城市
                <select :value="city" :disabled="!province" @change="selectCity(($event.target as HTMLSelectElement).value)">
                  <option value="" disabled>选择城市</option>
                  <option v-for="place in cities" :key="place.city" :value="place.city">{{ place.city }}</option>
                </select>
              </label>
              <label>区县
                <select v-model="district" :disabled="!city" @change="deliveryNotice = ''">
                  <option value="" disabled>选择区县</option>
                  <option v-for="area in districts" :key="area" :value="area">{{ area }}</option>
                </select>
              </label>
              <label>承运商
                <select v-model="carrier" @change="carrierInvalid = false">
                  <option value="" :disabled="carrierInvalid">{{ carrierInvalid ? '请重新选择' : '默认 · ' + dictionary.default_carrier_name }}</option>
                  <option v-for="name in dictionary.carriers" :key="name" :value="name">{{ name }}</option>
                </select>
              </label>
            </div>
            <p v-if="deliveryNotice" class="problem" role="status">{{ deliveryNotice }}</p>
            <p v-if="carrierInvalid" class="problem" role="alert">原承运商已失效，请重新选择。</p>
          </section>
          <fieldset class="payment">
            <legend>模拟支付方式</legend>
            <label><input v-model="payImmediately" type="radio" :name="id + '-pay'" :value="true" />立即模拟支付 · 成功后待发货</label>
            <label><input v-model="payImmediately" type="radio" :name="id + '-pay'" :value="false" />先创建待支付订单 · 创建后 30 分钟内支付</label>
          </fieldset>
          <label v-if="sourceType === 'selection_list'" class="pick">
            <input v-model="removeFromSelection" type="checkbox" />下单成功后从本机清单移除本次购买的商品
          </label>
        </template>
         <p v-if="submitError" class="notice problem" role="alert">{{ submitError }}</p>
      </div>

      <footer class="checkout-total">
        <div aria-live="polite">
          <span>{{ createdOrder ? '成交金额' : '模拟合计' }}{{ !createdOrder && quote && !quote.can_submit ? '（含缺货商品）' : '' }}</span>
          <strong>{{ createdOrder ? money(createdOrder.total_amount) : quote ? money(quote.total_amount) : '待报价' }}</strong>
          <small v-if="quote && !createdOrder">{{ quote.pricing_disclaimer }}</small>
        </div>
         <div v-if="!createdOrder" class="checkout-actions">
           <button type="button" class="button secondary" :disabled="!canConfirmQuote || !quote?.can_submit || submitting"
             @click="confirmQuote">{{ confirmedQuote ? '已确认最新单价' : '确认最新单价' }}</button>
           <button type="button" class="button primary" :disabled="!canSubmit || submitting" @click="create">
             {{ submitting ? '正在提交，请勿重复操作' : !quote ? '等待报价' : payImmediately ? `确认并模拟支付 ${money(quote.total_amount)}` : `创建待支付订单 ${money(quote.total_amount)}` }}
           </button>
         </div>
         <span v-else class="status">已保留成功摘要，请从订单详情继续后续操作</span>
      </footer>
    </section>
  </MotionModal>
</template>

<style scoped>
.checkout-sheet {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  max-height: min(88dvh, 900px);
  background: var(--color-surface);
  color: var(--color-text);
  font: 14px/1.5 var(--font-sans);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.checkout-head, .checkout-total, .section-title, .notice {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
}
.checkout-head, .checkout-total { padding: 16px 22px; }
.checkout-head { border-bottom: 1px solid var(--color-border); }
.checkout-head button { flex-shrink: 0; }
.checkout-total { border-top: 1px solid var(--color-border); flex-wrap: wrap; }
.checkout-total strong { margin-left: 8px; color: var(--color-primary); font-size: 21px; }
.checkout-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.success-panel { display: grid; gap: 8px; padding: 16px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface-subtle); }
.success-panel h3, .success-panel p { margin: 0; }
.success-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.checkout-body { min-height: 0; padding: 16px 22px; overflow: auto; overscroll-behavior: contain; }
.checkout-body > * + * { margin-top: 14px; }
h2, h3, p, fieldset, ul { margin: 0; padding: 0; }
h2 { font-size: 21px; font-weight: 700; }
h3, legend { font-size: 15px; font-weight: 650; }
.eyebrow { font-weight: 650; font-size: 12px; color: var(--color-primary); }
p, small, .status { color: var(--color-secondary); font-size: 13px; }
small { display: block; }
.section-title, .notice { flex-wrap: wrap; }
.notice { padding: 10px 14px; color: var(--color-warning); background: var(--color-warning-bg); border-radius: 12px; }
.problem, p.problem { color: var(--color-danger); }
.checkout-lines { list-style: none; border: 1px solid var(--color-border); border-radius: 12px; }
.checkout-lines li {
  padding: 12px; display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(260px, 40%);
  gap: 14px; align-items: center;
}
.checkout-lines li + li { border-top: 1px solid var(--color-border); }
.checkout-lines li.excluded { grid-template-columns: 1fr auto; background: var(--color-surface-subtle); }
.pick, .quantity, .payment label { display: flex; align-items: center; gap: 8px; min-height: 44px; }
.pick, .payment label { cursor: pointer; }
input:is([type=checkbox], [type=radio]) { width: 18px; height: 18px; flex-shrink: 0; accent-color: var(--color-primary); }
.quantity input, select {
  min-height: 44px; border: 1px solid var(--color-border-strong); border-radius: 9px;
  background: var(--color-surface); color: inherit; padding: 0 8px; font: inherit;
}
.quantity input { width: 74px; text-align: right; }
.quantity input[aria-invalid=true] { border-color: var(--color-danger); }
.line-data { display: grid; grid-template-columns: 1fr 1fr; gap: 4px 10px; text-align: right; font-size: 13px; }
.line-data > :only-child { grid-column: 1 / -1; }
.line-data b { display: inline-block; font-weight: 650; }
.region-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.region-grid label { display: grid; gap: 5px; min-width: 0; }
.region-grid select { width: 100%; min-width: 0; }
.payment { display: flex; flex-wrap: wrap; column-gap: 18px; border: 0; min-width: 0; }
.checkout-sheet .button { min-height: 44px; }
.checkout-sheet :is(button, input, select, a):focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
@media (max-width: 740px) {
  .checkout-sheet { max-height: calc(92dvh - 24px - env(safe-area-inset-bottom)); }
  .checkout-head, .checkout-body, .checkout-total { padding: 12px 14px; }
  .checkout-lines li, .checkout-lines li.excluded { grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
  .line-data, .excluded small:last-child { grid-column: 1 / -1; }
  .region-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .checkout-total { gap: 8px; }
  .quantity input, select { font-size: 16px; }
  .checkout-actions { width: 100%; }
  .checkout-actions button { flex: 1 1 200px; height: auto; white-space: normal; }
  .checkout-total strong { font-size: 18px; }
}
@media (max-width: 420px) {
  .checkout-lines li, .checkout-lines li.excluded { grid-template-columns: minmax(0, 1fr); }
  .quantity { justify-content: space-between; }
}
@media (max-height: 600px), (max-width: 420px) {
  .checkout-sheet { display: block; overflow-y: auto; overscroll-behavior: contain; }
  .checkout-head { position: sticky; top: 0; z-index: 1; background: var(--color-surface); }
  .checkout-body { overflow: visible; }
  .checkout-sheet :is(input, select, button, a) { scroll-margin-top: 136px; }
}
@media (max-height: 420px) {
  .checkout-head { position: static; }
}
</style>
