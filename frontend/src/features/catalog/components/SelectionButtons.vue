<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { addSelection, loadSelection, selection, toggleComparison } from '../selection-store'
const props = defineProps<{ skuId: string; detailHref?: string }>()
defineEmits<{ ask: [] }>()
const compared = computed(() => selection.compareIds.includes(props.skuId))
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
  <div :class="detailHref ? 'sku-actions' : 'detail-actions'">
    <button
      type="button"
      :class="['sel-btn', 'compare-btn', { 'btn-picked': compared }]"
      :aria-pressed="compared"
      :aria-label="compared ? '移出对比' : '加入对比'"
      @click="toggleComparison(skuId)"
    >
      {{ compared ? '✓ 已对比' : '加入对比' }}
    </button>
    <button
      type="button"
      :class="['sel-btn', { 'btn-picked': selection.items.some(item => item.skuId === skuId) }]"
      :disabled="busy || selection.persistence === 'conflict' || selection.items.some(item => item.skuId === skuId)"
      :aria-busy="busy"
      @click="add"
    >
      {{ busy ? '读取中…' : selection.items.some(item => item.skuId === skuId) ? '✓ 在清单' : '加入选型' }}
    </button>
    <p v-if="error" class="sel-error" role="alert">{{ error }}</p>
  </div>
</template>
<style scoped>
.sku-actions { flex: 1 1 150px; min-width: 0; }
.sku-actions .sel-btn { flex: 1 1 68px; }
.sku-actions,
.detail-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.sel-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 40px;
  padding: 0 4px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: var(--font-table);
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.sel-btn:hover:not(:disabled) {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
  box-shadow: var(--shadow-btn-secondary);
}
.sku-actions .compare-btn:not(.btn-picked) { background: var(--color-primary); color: var(--color-on-primary); border-color: var(--color-primary); }
.sku-actions .compare-btn:not(.btn-picked):hover { background: var(--color-primary-hover); }
@media (pointer: coarse) { .sel-btn { min-height: 44px; } }
.sel-btn.btn-picked {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.sel-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}
.sel-error {
  flex-basis: 100%;
  margin: 4px 0 0;
  color: var(--color-danger);
  font-size: var(--font-auxiliary);
}
</style>
