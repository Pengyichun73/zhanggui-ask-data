<script setup lang="ts">
import StatusBadge from '../ui/StatusBadge.vue'

export interface FulfillmentStage {
  label: string
  state: 'complete' | 'pending' | 'next'
  detail: string
}

defineProps<{
  orderId: string
  stages: FulfillmentStage[]
  lineCount: number
  summaryText?: string
}>()

const emit = defineEmits<{
  viewLogistics: [orderId: string]
  askSupport: [orderId: string]
}>()
</script>

<template>
  <article class="fulfillment-card">
    <div class="order-card-head">
      <div class="order-id-group">
        <span class="order-code">{{ orderId }}</span>
        <StatusBadge tone="info">{{ lineCount }} 条明细</StatusBadge>
        <span v-if="summaryText" class="order-summary">{{ summaryText }}</span>
      </div>
      <div class="order-actions">
        <button type="button" class="btn-outline" @click="emit('viewLogistics', orderId)">查看关联物流</button>
        <button type="button" class="btn-primary-soft" @click="emit('askSupport', orderId)">AI 核对服务范围</button>
      </div>
    </div>

    <ol class="fulfillment-track" aria-label="订单履约进度">
      <li v-for="stage in stages" :key="stage.label" class="track-step" :class="`is-${stage.state}`">
        <span class="step-node" aria-hidden="true"></span>
        <div class="step-copy">
          <strong>{{ stage.label }}</strong>
          <span>{{ stage.detail }}</span>
        </div>
      </li>
    </ol>
  </article>
</template>

<style scoped>
.fulfillment-card { container-type: inline-size; display: grid; gap: 16px; min-width: 0; overflow-wrap: anywhere; }
.order-card-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; }
.order-id-group { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.order-code { font-family: var(--font-mono); font-size: 14px; font-weight: 700; color: var(--color-text); }
.order-summary { font-size: 14px; color: var(--color-secondary); }
.order-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn-outline { padding: 6px 12px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); color: var(--color-secondary); font-size: 14px; font-weight: 600; cursor: pointer; }
.btn-outline:hover { background: var(--color-surface-subtle); border-color: var(--color-secondary); }
.btn-primary-soft { padding: 6px 12px; border: 1px solid var(--color-primary-border); border-radius: 8px; background: var(--color-selected); color: var(--color-primary-hover); font-size: 14px; font-weight: 600; cursor: pointer; }
.btn-primary-soft:hover { background: var(--color-primary); border-color: var(--color-primary); color: var(--color-on-primary); }
.fulfillment-track { list-style: none; margin: 0; padding: 12px 14px; background: var(--color-surface-subtle); border-radius: 10px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
.track-step { position: relative; display: flex; align-items: flex-start; gap: 10px; }
.track-step:not(:last-child)::after { content: ''; position: absolute; top: 18px; left: 4px; bottom: -14px; border-left: 2px solid var(--color-border); }
.step-node { width: 10px; height: 10px; margin-top: 5px; border-radius: 50%; flex-shrink: 0; background: var(--color-border-strong); }
.track-step.is-complete .step-node { background: var(--color-success); box-shadow: 0 0 0 4px var(--color-success-bg); }
.track-step.is-next .step-node { background: var(--color-primary); box-shadow: 0 0 0 4px var(--color-selected); }
.step-copy { display: flex; flex-direction: column; gap: 2px; }
.step-copy strong { font-size: 13px; color: var(--color-text); }
.step-copy span { font-size: 14px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.order-actions button { min-height: 44px; }
@container (max-width: 340px) {
  .order-actions { display: grid; width: 100%; }
}
</style>
