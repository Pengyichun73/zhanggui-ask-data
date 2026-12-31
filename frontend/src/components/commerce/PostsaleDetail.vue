<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { SandboxOrderDetail, SandboxPostsale } from '../../services/commerce'
import type { OrderScope } from '../../services/commerce-access'
import { selectedClaim, useFulfillment } from '../../composables/useFulfillment'
import ParcelTimeline from './ParcelTimeline.vue'

const props = defineProps<{ order: SandboxOrderDetail; claim: SandboxPostsale; scope: OrderScope; carriers: string[] }>()
const { draft, run } = useFulfillment(() => props.order, props.scope, { postsale_id: props.claim.postsale_id })
const section = ref<HTMLElement>()
const line = computed(() => props.order.items.find(item => item.order_detail_id === props.claim.order_detail_id))
const parcels = computed(() => props.order.packages.filter(p => p.postsale_id === props.claim.postsale_id))
const active = computed(() => parcels.value.find(p => p.leg === (props.claim.postsale_status === '退件运输' ? 'return' : 'replacement')))
const can = computed(() => props.claim.capabilities)
const accepted = computed(() => /^(0|[1-9][0-9]*)$/.test(draft.quantity) ? Number(draft.quantity) : NaN)
const valid = computed(() => accepted.value <= props.claim.quantity &&
  (accepted.value === props.claim.quantity || !!draft.note.trim()))
watch([section, selectedClaim], ([el, id]) => {
  if (el && id === props.claim.postsale_id) {
    el.focus()
    selectedClaim.value = ''
  }
}, { flush: 'post' })
function inspect() {
  if (!valid.value || (!accepted.value && !window.confirm('确认零验收办结？将释放全部额度及预留，不回补、不退款、不补发。'))) return
  void run('inspect', props.claim.version, { accepted_quantity: accepted.value, note: draft.note.trim() })
}
function refund() {
  if (window.confirm('确认按该明细实付份额模拟退款？退款不会再次回补库存。'))
    void run('refund', props.claim.version)
}
</script>

<template>
  <section :id="'claim-' + claim.postsale_id" ref="section" tabindex="-1" class="claim">
    <strong>{{ claim.postsale_type === '退货' ? '退货退款' : claim.postsale_type }} · {{ claim.postsale_status }}</strong>
    <span>{{ line?.name || claim.order_detail_id }} · 申请 {{ claim.quantity }} 件 · {{ claim.postsale_id }}</span>
    <span>原因：{{ claim.reason }}</span>
    <span v-if="claim.review_note">审核意见：{{ claim.review_note }}</span>
    <span v-if="claim.accepted_quantity !== null">
      实收 {{ claim.accepted_quantity }} 件 · 释放差额 {{ claim.quantity - claim.accepted_quantity }} 件
      {{ claim.inspection_note || '' }}
    </span>
    <span v-if="claim.refund_amount !== null">已模拟退款 ¥{{ claim.refund_amount.toFixed(2) }}</span>
    <ParcelTimeline v-for="parcel in parcels" :key="parcel.logistics_id" :parcel="parcel" />
    <fieldset v-if="Object.values(can).some(Boolean)" :disabled="draft.busy">
      <template v-if="can.can_review">
        <input v-model="draft.note" aria-label="审核意见" placeholder="审核意见，驳回时必填" maxlength="200">
        <button type="button" class="button secondary" :disabled="!draft.note.trim()"
          @click="run('review', claim.version, { action: 'reject', note: draft.note.trim() })">驳回并释放额度</button>
        <button type="button" class="button primary" @click="run('review', claim.version, { action: 'approve', note: draft.note.trim() })">
          {{ claim.postsale_type === '换货' ? '通过并预留同款' : '审核通过' }}
        </button>
      </template>
      <template v-if="can.can_return || can.can_reship">
        <select v-model="draft.carrier" aria-label="售后承运商">
          <option value="">请选择承运商</option>
          <option v-for="name in carriers" :key="name">{{ name }}</option>
        </select>
        <button type="button" class="button primary" :disabled="!carriers.includes(draft.carrier)"
          @click="run(can.can_return ? 'return' : 'reship', claim.version, { carrier_name: draft.carrier })">
          {{ can.can_return ? '寄回商品' : '补发 ' + claim.accepted_quantity + ' 件' }}
        </button>
      </template>
      <template v-if="active && can.can_postsale_anomaly">
        <input v-if="!active.anomaly_code" v-model="draft.reason" maxlength="160" aria-label="异常说明" placeholder="异常说明（选填）">
        <button type="button" class="button secondary" @click="run('postsale_anomaly', claim.version,
          { leg: active.leg, enabled: !active.anomaly_code, reason: draft.reason })">
          {{ active.anomaly_code ? '解除异常' : '标记异常' }}
        </button>
        <button v-if="can.can_postsale_advance" type="button" class="button primary"
          @click="run('postsale_advance', claim.version, { leg: active.leg })">推进一个节点</button>
      </template>
      <template v-if="can.can_inspect">
        <input v-model="draft.quantity" inputmode="numeric" aria-label="实收数量" :placeholder="'实收 0 至 ' + claim.quantity + ' 件'">
        <input v-model="draft.note" maxlength="200" aria-label="验收说明" placeholder="差异说明，数量不同时必填">
        <button type="button" class="button primary" :disabled="!valid" @click="inspect">
          {{ accepted === 0 ? '零验收办结' : '确认实收并回补' }}
        </button>
      </template>
      <button v-if="can.can_refund" type="button" class="button primary" @click="refund">确认模拟退款</button>
      <button v-if="can.can_replacement_receipt" type="button" class="button primary"
        @click="run('replacement_receipt', claim.version)">签收补发件并办结</button>
    </fieldset>
    <p v-if="draft.message" role="status">{{ draft.message }}</p>
  </section>
</template>

<style scoped>
.claim { display: grid; gap: 8px; border: 1px solid var(--color-border); padding: 14px; border-radius: 12px; overflow-wrap: anywhere; }
.claim:focus { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.claim span { font-size: 14px; }
fieldset { border: 0; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; min-width: 0; }
input, select { padding: 8px; border: 1px solid var(--color-border); border-radius: 8px; min-width: 0; max-width: 100%; }
</style>
