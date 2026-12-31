<script setup lang="ts">
import { computed } from 'vue'
import type { SandboxOrderDetail, SandboxOrderItem } from '../../services/commerce'
import { useFulfillment } from '../../composables/useFulfillment'

const props = defineProps<{ order: SandboxOrderDetail; line: SandboxOrderItem }>()
const { draft, run } = useFulfillment(() => props.order, 'mine', { order_detail_id: props.line.order_detail_id })
const valid = computed(() => /^[1-9][0-9]*$/.test(draft.quantity) && Number(draft.quantity) <= props.line.eligible_quantity
  && draft.reason.trim().length >= 2 && props.line.can_apply_postsale)
function submit() {
  if (!valid.value) return
  void run('apply_postsale', props.line.line_version, {
    order_detail_id: props.line.order_detail_id, quantity: Number(draft.quantity),
    postsale_type: draft.type, reason: draft.reason.trim(),
  })
}
</script>

<template>
  <section class="claim-form">
    <strong>{{ line.name || line.catalog_sku_id }}</strong> · 已购 {{ line.quantity }} 件 · 剩余额度 {{ line.eligible_quantity }} 件
    <button v-if="line.can_apply_postsale" type="button" class="button secondary" :aria-expanded="draft.open"
      @click="draft.open = !draft.open">{{ draft.open ? '收起申请' : '申请售后' }}</button>
    <p v-else>{{ line.postsale_unavailable_reason }}
      <button v-if="line.active_postsale_id" type="button" class="button secondary"
        @click="$el.ownerDocument.getElementById('claim-' + line.active_postsale_id)?.focus()">查看进行中的售后</button>
    </p>
    <form v-if="draft.open && line.can_apply_postsale" @submit.prevent="submit">
      <select v-model="draft.type" aria-label="售后类型">
        <option value="退款">仅退款</option><option value="退货">退货退款</option><option value="换货">换货</option>
      </select>
      <input v-model="draft.quantity" inputmode="numeric" aria-label="申请数量" :placeholder="'1 至 ' + line.eligible_quantity + ' 件'">
      <input v-model="draft.reason" maxlength="240" aria-label="申请原因" placeholder="申请原因，至少两个字">
      <button class="button primary" :disabled="!valid || draft.busy">提交本行申请</button>
    </form>
    <p v-if="draft.message" role="status">{{ draft.message }}</p>
  </section>
</template>

<style scoped>
.claim-form { padding-block: 10px; border-top: 1px solid var(--color-border); }
form { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
input, select { flex: 1 1 130px; min-width: 0; padding: 8px; border-radius: 8px; border: 1px solid var(--color-border); }
</style>
