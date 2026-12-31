<script setup lang="ts">
import { computed } from 'vue'
import { readCommerceRegions, type SandboxOrderDetail } from '../../services/commerce'
import type { OrderScope } from '../../services/commerce-access'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { useFulfillment } from '../../composables/useFulfillment'
import { retireRound } from '../../services/commerce-operations'
import ParcelTimeline from './ParcelTimeline.vue'
import PostsaleApplication from './PostsaleApplication.vue'
import PostsaleDetail from './PostsaleDetail.vue'

const props = defineProps<{ order: SandboxOrderDetail; scope: OrderScope }>()
const { draft, run } = useFulfillment(() => props.order, props.scope)
const parcel = computed(() => props.order.packages.find(p => p.leg === 'forward'))
const can = computed(() => props.order.capabilities)
const { data, error, refresh } = useCatalogRead(async signal => {
  const value = await readCommerceRegions(signal)
  if (value.round_id !== props.order.round_id) {
    retireRound(props.order.round_id)
    return []
  }
  return value.carriers
}, () => props.order.order_status === '待发货' || props.order.postsales.some(p => p.capabilities.can_return || p.capabilities.can_reship)
  ? props.order.round_id : null, { cache: 'no-store' })
</script>

<template>
  <section class="fulfillment">
    <ParcelTimeline v-if="parcel" :parcel="parcel" />
    <p v-if="order.refunded_amount !== null">累计模拟退款 ¥{{ order.refunded_amount.toFixed(2) }}</p>
    <button v-if="error" type="button" class="button secondary" @click="refresh">重新读取承运商</button>
    <fieldset v-if="can.can_advance || can.can_toggle_anomaly || can.can_complete" :disabled="draft.busy">
      <select v-if="can.can_advance && !parcel" v-model="draft.carrier" aria-label="发货承运商">
        <option value="">沿用 {{ order.carrier_name }}</option>
        <option v-for="name in data ?? []" :key="name">{{ name }}</option>
      </select>
      <button v-if="can.can_advance" type="button" class="button primary" @click="run('advance', order.version,
        !parcel && draft.carrier ? { carrier_name: draft.carrier } : {})">{{ parcel ? '推进一个节点' : '发货并揽收' }}</button>
      <template v-if="parcel && can.can_toggle_anomaly">
        <input v-if="!parcel.anomaly_code" v-model="draft.reason" maxlength="160" aria-label="物流异常说明" placeholder="异常说明（选填）">
        <button type="button" class="button secondary" @click="run('toggle_anomaly', order.version,
          { enabled: !parcel.anomaly_code, reason: draft.reason })">{{ parcel.anomaly_code ? '解除异常' : '标记异常' }}</button>
      </template>
      <button v-if="can.can_confirm_receipt" type="button" class="button primary" @click="run('confirm_receipt', order.version)">确认签收</button>
      <button v-if="can.can_complete" type="button" class="button primary" @click="run('complete', order.version)">完成订单</button>
    </fieldset>
    <p v-if="draft.message" role="status">{{ draft.message }}</p>
    <template v-if="scope === 'mine' && ['已签收', '已完成'].includes(order.order_status)">
      <PostsaleApplication v-for="line in order.items" :key="line.order_detail_id" :line="line" :order="order" />
    </template>
    <PostsaleDetail v-for="claim in order.postsales" :key="claim.postsale_id" :order="order" :claim="claim"
      :scope="scope" :carriers="data ?? []" />
  </section>
</template>

<style scoped>
.fulfillment { display: grid; gap: 12px; min-width: 0; }
.fulfillment:empty { display: none; }
fieldset { display: flex; flex-wrap: wrap; gap: 8px; margin: 0; padding: 0; border: none; min-width: 0; }
input, select { padding: 8px; border: 1px solid var(--color-border); border-radius: 8px; min-width: 0; max-width: 100%; }
</style>
