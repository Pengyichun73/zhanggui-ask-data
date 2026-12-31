<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { loginCheck } from '../../services/auth'
import MotionModal from '../ui/MotionModal.vue'
import {
  chooseSeparatePurchase, observeOperations, hasPendingCreation, isPurchaseChoiceCurrent, type PurchaseChoice,
} from '../../services/commerce-operations'

const props = defineProps<{ disabled?: boolean; label?: string }>()
const emit = defineEmits<{ open: [choice?: PurchaseChoice] }>()
const pending = ref(false)
const confirming = ref(false)
const notice = ref('')
const trigger = ref<HTMLButtonElement>()
const recovery = ref<HTMLAnchorElement>()
defineExpose({
  focus() {
    const target = trigger.value && !trigger.value.disabled ? trigger.value : recovery.value
    target?.focus({ preventScroll: true })
  },
})
let choice: PurchaseChoice | undefined
let confirmed = false

function prepare(event: MouseEvent) {
  if (props.disabled || loginCheck.refreshing) return
  if (event.currentTarget instanceof HTMLElement) event.currentTarget.focus({ preventScroll: true })
  const wasPending = pending.value
  sync()
  if (wasPending !== pending.value) return
  if (!pending.value) {
    emit('open')
    return
  }
  try {
    choice = chooseSeparatePurchase()
    confirmed = false
    notice.value = ''
    confirming.value = true
  } catch {
    notice.value = '未决操作已变化，请重新核对。'
  }
}
function afterConfirmation() {
  const original = choice
  choice = undefined
  if (!confirmed || props.disabled || loginCheck.refreshing) return
  confirmed = false
  if (original && isPurchaseChoiceCurrent(original)) emit('open', original)
  else notice.value = '未决操作已变化，请重新核对。'
}
function sync() {
  pending.value = hasPendingCreation()
  if (!pending.value || (choice && !isPurchaseChoiceCurrent(choice))) {
    confirmed = false
    confirming.value = false
    notice.value = pending.value ? '未决操作已变化，请重新核对。' : ''
  }
}
let stop: (() => void) | undefined
onMounted(() => { stop = observeOperations(sync); sync() })
watch(() => loginCheck.refreshing, sync)
onBeforeUnmount(() => stop?.())
</script>

<template>
  <template v-if="pending">
    <a ref="recovery" class="button secondary" href="#/orders">核对上次下单</a>
    <button ref="trigger" type="button" class="button secondary" :disabled="disabled || loginCheck.refreshing" @click="prepare">这是另一笔购买</button>
    <span v-if="notice" role="status">{{ notice }}</span>
    <MotionModal :open="confirming" labelled-by="another-purchase" @close="confirming = false" @closed="afterConfirmation">
      <section class="confirm-panel" @keydown.left.stop @keydown.right.stop>
        <h2 id="another-purchase">确认另一笔购买</h2>
        <p>上一笔仍可能成功，继续可能产生两笔订单。新购买需单独报价和确认，当前不会提交。</p>
        <button type="button" autofocus class="button secondary" @click="confirming = false">返回核对</button>
        <button type="button" class="button secondary" :disabled="disabled" @click="confirmed = true; confirming = false">确认是另一笔购买</button>
      </section>
    </MotionModal>
  </template>
  <button v-else ref="trigger" type="button" class="button primary" :disabled="disabled || loginCheck.refreshing" @click="prepare">
    {{ label || '核对订单' }}
  </button>
</template>
