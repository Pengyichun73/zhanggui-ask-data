<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { addSelection, loadSelection, selection, toggleComparison } from '../selection-store'
const props = defineProps<{ skuId: string }>()
const busy = ref(false)
const error = ref('')
let controller: AbortController | undefined
onMounted(() => loadSelection())
onBeforeUnmount(() => controller?.abort())
async function add() {
  if (busy.value) return
  busy.value = true; error.value = ''
  controller = new AbortController()
  const signal = controller.signal
  try { const detail = await catalogClient.detail(props.skuId, signal); signal.throwIfAborted(); await addSelection(detail) }
  catch (failure) { if (!signal.aborted) error.value = failure instanceof Error ? failure.message : '目录资料暂不可读，未加入清单。' }
  finally { busy.value = false }
}
</script>
<template>
  <div class="selection-buttons"><button type="button" class="catalog-text-button" :aria-pressed="selection.compareIds.includes(skuId)" @click="toggleComparison(skuId)">{{ selection.compareIds.includes(skuId) ? '移出对比' : '加入对比' }}</button><button type="button" class="catalog-text-button" :disabled="busy || selection.persistence === 'conflict' || selection.items.some(item => item.skuId === skuId)" @click="add">{{ busy ? '读取目录…' : selection.items.some(item => item.skuId === skuId) ? '已加入本机清单' : '加入本机清单' }}</button><p v-if="error" role="alert">{{ error }}</p></div>
</template>
