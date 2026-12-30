<script setup lang="ts">
import StatusBadge, { type BadgeTone } from './StatusBadge.vue'
import CountUpNumber from './CountUpNumber.vue'

export interface HeaderMetric {
  label: string
  value: string | number
  hint?: string
}

defineProps<{
  eyebrow: string
  title: string
  subtitle?: string
  badgeText?: string
  badgeTone?: BadgeTone
  metrics?: HeaderMetric[]
}>()
</script>

<template>
  <header class="admin-page-header">
    <div class="header-main-row">
      <div class="header-titles">
        <span class="header-eyebrow">{{ eyebrow }}</span>
        <div class="header-title-line">
          <h1>{{ title }}</h1>
          <StatusBadge v-if="badgeText" :tone="badgeTone ?? 'neutral'" dot>{{ badgeText }}</StatusBadge>
        </div>
        <p v-if="subtitle" class="header-subtitle">{{ subtitle }}</p>
      </div>
      <div v-if="$slots.actions" class="header-actions">
        <slot name="actions" />
      </div>
    </div>

    <div v-if="metrics?.length" class="header-kpi-strip">
      <div v-for="metric in metrics" :key="metric.label" class="kpi-tile atelier-card">
        <span class="kpi-label">{{ metric.label }}</span>
        <strong class="kpi-value">
          <CountUpNumber v-if="typeof metric.value === 'number'" :value="metric.value" />
          <template v-else>{{ metric.value }}</template>
        </strong>
        <span v-if="metric.hint" class="kpi-hint">{{ metric.hint }}</span>
      </div>
    </div>
  </header>
</template>

<style scoped>
.admin-page-header {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 24px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  margin-bottom: 16px;
}
.header-main-row { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 16px; }
.header-eyebrow { display: block; font-size: 11px; font-weight: 500; letter-spacing: 0.04em; color: var(--color-text-muted); margin-bottom: 4px; }
.header-title-line { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.header-title-line h1 { margin: 0; font-family: var(--font-serif); font-size: 26px; font-weight: 600; letter-spacing: -0.02em; color: var(--color-text); }
.header-subtitle { margin: 6px 0 0; font-size: 13px; color: var(--color-secondary); line-height: 1.55; }
.header-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.header-kpi-strip { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; padding-top: 14px; border-top: 1px solid var(--color-surface-subtle); }
.kpi-tile { padding: 12px 14px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); display: flex; flex-direction: column; gap: 2px; }
.kpi-label { font-size: 12px; color: var(--color-secondary); }
.kpi-value { font-size: 20px; font-weight: 700; color: var(--color-text); font-variant-numeric: tabular-nums; }
.kpi-hint { font-size: 11px; color: var(--color-secondary); }
</style>
