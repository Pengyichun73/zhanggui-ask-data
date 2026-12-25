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
  <article class="order-card">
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
.order-card { padding: 16px 20px; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; display: flex; flex-direction: column; gap: 14px; }
.order-card:hover { border-color: #cbd5e1; box-shadow: 0 4px 16px rgba(15, 23, 42, 0.04); }
.order-card-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; }
.order-id-group { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.order-code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 14px; font-weight: 700; color: #0f172a; }
.order-summary { font-size: 12px; color: #64748b; }
.order-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.btn-outline { padding: 6px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; color: #334155; font-size: 12px; font-weight: 600; cursor: pointer; }
.btn-outline:hover { background: #f8fafc; border-color: #94a3b8; }
.btn-primary-soft { padding: 6px 12px; border: 1px solid #bfdbfe; border-radius: 8px; background: #eff6ff; color: #1e3a8a; font-size: 12px; font-weight: 600; cursor: pointer; }
.btn-primary-soft:hover { background: #dbeafe; }
.fulfillment-track { list-style: none; margin: 0; padding: 12px 14px; background: #f8fafc; border-radius: 10px; display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
.track-step { display: flex; align-items: flex-start; gap: 10px; }
.step-node { width: 10px; height: 10px; margin-top: 5px; border-radius: 50%; flex-shrink: 0; background: #cbd5e1; }
.track-step.is-complete .step-node { background: #059669; box-shadow: 0 0 0 4px #d1fae5; }
.track-step.is-next .step-node { background: #2563eb; box-shadow: 0 0 0 4px #dbeafe; }
.step-copy { display: flex; flex-direction: column; gap: 2px; }
.step-copy strong { font-size: 13px; color: #0f172a; }
.step-copy span { font-size: 12px; color: #64748b; font-variant-numeric: tabular-nums; }
</style>
