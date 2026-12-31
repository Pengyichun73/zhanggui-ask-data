<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import MotionModal from '../../../components/ui/MotionModal.vue'
import AppSelect from '../../../components/AppSelect.vue'
import AnimatedGraphic from '../../../components/ui/AnimatedGraphic.vue'
import {
  commerceClient,
  type CommerceQuoteItem,
  type CommerceRegionProvince,
  type SandboxOrderDetail,
} from '../../../services/commerce'
import { navigate, prepareOrderLookup } from '../../../platform'

export interface SandboxOrderDraftItem {
  skuId: string
  name: string
  modelCode: string
  brand: string
  quantity: number
  evidenceFingerprint?: string | null
}

const props = defineProps<{
  open: boolean
  sourceType: 'sku_detail' | 'selection_list' | 'selection_plan'
  sourcePlanId?: string | null
  items: SandboxOrderDraftItem[]
}>()

const emit = defineEmits<{
  close: []
  created: [order: SandboxOrderDetail, options: { removeFromSelection: boolean }]
}>()

const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const regions = ref<CommerceRegionProvince[]>([])
const carriers = ref<string[]>(['顺丰'])
const quotes = ref<CommerceQuoteItem[]>([])
const totalAmount = ref(0)
const disclaimer = ref('沙箱演示参考价，非实时零售价')

const receiverName = ref('演示客户')
const receiverPhone = ref('13800138000')
const province = ref('')
const city = ref('')
const district = ref('')
const streetAddress = ref('科技园演示路 88 号')
const carrierName = ref('顺丰')
const payImmediately = ref(true)
const removeAfterOrder = ref(false)
const createdOrder = ref<SandboxOrderDetail | null>(null)
const idempotencyKey = ref('')

const provinceOptions = computed(() => regions.value.map(r => ({ value: r.province, label: r.province })))
const cityOptions = computed(() => {
  const p = regions.value.find(r => r.province === province.value)
  return (p?.cities ?? []).map(c => ({ value: c.city, label: c.city }))
})
const districtOptions = computed(() => {
  const p = regions.value.find(r => r.province === province.value)
  const c = p?.cities.find(item => item.city === city.value)
  return (c?.districts ?? []).map(d => ({ value: d, label: d }))
})

function syncCityAndDistrict() {
  const p = regions.value.find(r => r.province === province.value) ?? regions.value[0]
  if (!p) return
  if (province.value !== p.province) province.value = p.province
  const c = p.cities.find(item => item.city === city.value) ?? p.cities[0]
  if (!c) return
  if (city.value !== c.city) city.value = c.city
  if (!c.districts.includes(district.value)) district.value = c.districts[0] ?? ''
}

watch(province, syncCityAndDistrict)
watch(city, syncCityAndDistrict)

async function initModal() {
  if (!props.open || !props.items.length) return
  loading.value = true
  error.value = ''
  createdOrder.value = null
  removeAfterOrder.value = false
  idempotencyKey.value = `sim-order-${crypto.randomUUID()}`
  try {
    const [regRes, quoteRes] = await Promise.all([
      commerceClient.regions(),
      commerceClient.quote(
        props.items.map(item => ({
          sku_id: item.skuId,
          quantity: item.quantity,
          evidence_fingerprint: item.evidenceFingerprint ?? null,
        })),
      ),
    ])
    regions.value = regRes.regions
    carriers.value = regRes.carriers.length ? regRes.carriers : ['顺丰']
    carrierName.value = carriers.value[0] ?? '顺丰'
    quotes.value = quoteRes.items
    totalAmount.value = quoteRes.total_amount
    disclaimer.value = quoteRes.pricing_disclaimer

    if (regRes.last_receiver) {
      receiverName.value = regRes.last_receiver.receiver_name
      receiverPhone.value = regRes.last_receiver.receiver_phone
      province.value = regRes.last_receiver.province
      city.value = regRes.last_receiver.city
      district.value = regRes.last_receiver.district
      streetAddress.value = regRes.last_receiver.street_address
    } else {
      syncCityAndDistrict()
    }
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '加载下单信息失败，请重试。'
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  isOpen => {
    if (isOpen) void initModal()
  },
  { immediate: true },
)

async function submit() {
  if (submitting.value || !quotes.value.length) return
  if (!receiverName.value.trim() || !receiverPhone.value.trim() || !streetAddress.value.trim()) {
    error.value = '请填写完整的收货人姓名、联系电话与详细地址。'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const order = await commerceClient.createOrder({
      source_type: props.sourceType,
      source_plan_id: props.sourcePlanId ?? null,
      idempotency_key: idempotencyKey.value,
      items: props.items.map(item => ({
        sku_id: item.skuId,
        quantity: item.quantity,
        evidence_fingerprint: item.evidenceFingerprint ?? null,
      })),
      receiver: {
        receiver_name: receiverName.value.trim(),
        receiver_phone: receiverPhone.value.trim(),
        province: province.value,
        city: city.value,
        district: district.value,
        street_address: streetAddress.value.trim(),
      },
      pay_immediately: payImmediately.value,
      carrier_name: carrierName.value,
    })
    createdOrder.value = order
    emit('created', order, { removeFromSelection: props.sourceType === 'selection_list' && removeAfterOrder.value })
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '创建沙箱演示单失败。'
  } finally {
    submitting.value = false
  }
}

function goToOrders(orderId: string) {
  emit('close')
  navigate(`/orders?order=${encodeURIComponent(orderId)}`)
}

function askWorkbench(orderId: string) {
  emit('close')
  prepareOrderLookup(orderId)
}
</script>

<template>
  <MotionModal :open="open" labelled-by="sandbox-order-modal-title" @close="emit('close')">
    <div class="som-dialog">
      <header class="som-head">
        <div>
          <span class="som-badge">SANDBOX CHECKOUT · 沙箱演示下单</span>
          <h2 id="sandbox-order-modal-title">{{ createdOrder ? '沙箱演示订单已生成' : '确认模拟下单信息' }}</h2>
        </div>
        <button type="button" class="som-close" aria-label="关闭弹窗" @click="emit('close')">×</button>
      </header>

      <div class="som-notice">
        本流程为毕业设计<strong>全链路沙箱演示</strong>：{{ disclaimer }}，不发生真实扣款；订单将真实写入交易库并自动绑定当前账号授权与原厂手册映射，可直接联动订单页、管理台与 AI 客服。
      </div>

      <div v-if="error" class="som-error" role="alert">{{ error }}</div>

      <div v-if="loading" class="som-loading flex items-center justify-center gap-2" role="status">
        <AnimatedGraphic name="spinner" :size="30" />
        <span>正在获取演示报价与省市区字典…</span>
      </div>

      <div v-else-if="createdOrder" class="som-success">
        <div class="som-success-card">
          <div class="flex items-center gap-2.5">
            <AnimatedGraphic name="check-success" :size="44" />
            <span class="som-ok-pill">已入库 · {{ createdOrder.order_status }}</span>
          </div>
          <strong class="som-order-id">{{ createdOrder.order_id }}</strong>
          <p class="som-meta">演示总金额：¥{{ createdOrder.total_amount.toFixed(2) }} · 承运商预设：{{ createdOrder.carrier_name }}</p>
          <p class="som-meta">收货信息：{{ createdOrder.receiver_summary }}</p>
        </div>
        <div class="som-success-actions">
          <button type="button" class="btn-primary" @click="goToOrders(createdOrder.order_id)">
            前往订单与模拟物流 →
          </button>
          <button type="button" class="btn-outline" @click="askWorkbench(createdOrder.order_id)">
            带入 AI 工作台查单
          </button>
          <button type="button" class="btn-outline" @click="emit('close')">留在当前页面</button>
        </div>
      </div>

      <form v-else class="som-body" @submit.prevent="submit">
        <section class="som-section">
          <h3>商品明细（{{ quotes.length }} 款）</h3>
          <div class="som-items">
            <div v-for="item in quotes" :key="item.sku_id" class="som-item-row">
              <div class="som-item-info">
                <strong>{{ item.brand }} {{ item.model_code }}</strong>
                <span>{{ item.name }}</span>
                <small v-if="item.evidence_fingerprint" class="som-fp">依据指纹 {{ item.evidence_fingerprint.slice(0, 12) }}</small>
              </div>
              <div class="som-item-price">
                <span>¥{{ item.unit_price.toFixed(2) }} × {{ item.quantity }}</span>
                <strong>¥{{ item.subtotal.toFixed(2) }}</strong>
              </div>
            </div>
          </div>
          <div class="som-total">
            <span>演示参考合计（非实时零售价）</span>
            <strong>¥{{ totalAmount.toFixed(2) }}</strong>
          </div>
        </section>

        <section class="som-section">
          <h3>收货地址与承运商（关联 zg_business.region）</h3>
          <div class="som-grid-2">
            <label>
              <span>收货人</span>
              <input v-model="receiverName" type="text" maxlength="40" required />
            </label>
            <label>
              <span>联系电话</span>
              <input v-model="receiverPhone" type="text" maxlength="32" required />
            </label>
          </div>
          <div class="som-grid-3">
            <label>
              <span>省</span>
              <AppSelect v-model="province" aria-label="选择省" :options="provinceOptions" />
            </label>
            <label>
              <span>市</span>
              <AppSelect v-model="city" aria-label="选择市" :options="cityOptions" />
            </label>
            <label>
              <span>区</span>
              <AppSelect v-model="district" aria-label="选择区" :options="districtOptions" />
            </label>
          </div>
          <div class="som-grid-2">
            <label>
              <span>详细地址</span>
              <input v-model="streetAddress" type="text" maxlength="48" required />
            </label>
            <label>
              <span>模拟承运商</span>
              <AppSelect
                v-model="carrierName"
                aria-label="选择承运商"
                :options="carriers.map(c => ({ value: c, label: c }))"
              />
            </label>
          </div>
        </section>

        <section class="som-section">
          <h3>模拟支付方式</h3>
          <div class="som-pay-modes">
            <label :class="['som-pay-card', { active: payImmediately }]">
              <input v-model="payImmediately" type="radio" :value="true" />
              <div>
                <strong>立即模拟支付</strong>
                <span>直接进入「待发货」状态，可在订单页一键演示发货与物流流转</span>
              </div>
            </label>
            <label :class="['som-pay-card', { active: !payImmediately }]">
              <input v-model="payImmediately" type="radio" :value="false" />
              <div>
                <strong>先创建待支付订单</strong>
                <span>生成「待支付」单，后续在订单页演示模拟支付或取消回补库存</span>
              </div>
            </label>
          </div>

          <label v-if="sourceType === 'selection_list'" class="som-remove-opt">
            <input v-model="removeAfterOrder" type="checkbox" />
            <span>下单成功后从本机选型清单中移除对应商品（默认保留清单并绑定订单跳转标签）</span>
          </label>
        </section>

        <footer class="som-foot">
          <button type="button" class="btn-outline" @click="emit('close')">取消</button>
          <button type="submit" class="btn-primary" :disabled="submitting || !quotes.length">
            {{ submitting ? '正在创建沙箱单…' : payImmediately ? '确认并模拟支付' : '创建待支付演示单' }}
          </button>
        </footer>
      </form>
    </div>
  </MotionModal>
</template>

<style scoped>
.som-dialog {
  width: min(680px, 94vw);
  max-height: 88vh;
  overflow-y: auto;
  padding: 20px 22px;
  border-radius: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 14px;
}
.som-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.som-badge {
  display: inline-block;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--color-primary);
  margin-bottom: 4px;
}
.som-head h2 { margin: 0; font-size: 19px; color: var(--color-text); }
.som-close {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 18px;
  cursor: pointer;
}
.som-notice {
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--color-primary-hover);
}
.som-error {
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 13px;
}
.som-loading { padding: 24px; text-align: center; font-size: 13px; color: var(--color-secondary); }
.som-body { display: grid; gap: 14px; }
.som-section { display: grid; gap: 10px; padding-top: 8px; border-top: 1px solid var(--color-border); }
.som-section h3 { margin: 0; font-size: 13.5px; color: var(--color-text); }
.som-items { display: grid; gap: 8px; max-height: 180px; overflow-y: auto; }
.som-item-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.som-item-info { display: grid; gap: 2px; min-width: 0; font-size: 12.5px; }
.som-item-info strong { color: var(--color-text); }
.som-item-info span { color: var(--color-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.som-fp { font-family: var(--font-mono); font-size: 11px; color: var(--color-primary); }
.som-item-price { text-align: right; font-variant-numeric: tabular-nums; display: grid; gap: 2px; flex: none; }
.som-item-price span { font-size: 11.5px; color: var(--color-secondary); }
.som-item-price strong { font-size: 13.5px; color: var(--color-text); }
.som-total { display: flex; justify-content: space-between; align-items: center; font-size: 13px; color: var(--color-secondary); }
.som-total strong { font-size: 18px; color: var(--color-primary-hover); font-variant-numeric: tabular-nums; }
.som-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.som-grid-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; }
.som-section label { display: grid; gap: 4px; font-size: 12px; color: var(--color-secondary); }
.som-section input[type='text'] {
  height: 36px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
}
.som-pay-modes { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.som-pay-card {
  display: flex !important;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  cursor: pointer;
}
.som-pay-card.active {
  border-color: var(--color-primary);
  background: var(--color-selected);
}
.som-pay-card strong { display: block; font-size: 13px; color: var(--color-text); margin-bottom: 2px; }
.som-pay-card span { font-size: 11.5px; color: var(--color-secondary); line-height: 1.45; }
.som-remove-opt { display: flex !important; align-items: center; gap: 8px; font-size: 12px; color: var(--color-secondary); cursor: pointer; }
.som-foot { display: flex; justify-content: flex-end; gap: 10px; padding-top: 8px; border-top: 1px solid var(--color-border); }
.som-success { display: grid; gap: 14px; }
.som-success-card {
  padding: 16px;
  border-radius: 12px;
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  display: grid;
  gap: 6px;
}
.som-ok-pill {
  justify-self: start;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--color-success);
  color: var(--color-on-primary);
  font-size: 11.5px;
  font-weight: 700;
}
.som-order-id { font-family: var(--font-mono); font-size: 20px; color: var(--color-text); }
.som-meta { margin: 0; font-size: 12.5px; color: var(--color-secondary); }
.som-success-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.btn-primary {
  padding: 9px 16px;
  border: 0;
  border-radius: 9px;
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-outline {
  padding: 8px 14px;
  border: 1px solid var(--color-border-strong);
  border-radius: 9px;
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
@media (max-width: 640px) {
  .som-grid-2, .som-grid-3, .som-pay-modes { grid-template-columns: 1fr; }
}
</style>
