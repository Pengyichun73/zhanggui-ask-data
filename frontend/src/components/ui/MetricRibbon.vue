<script setup lang="ts">
import CountUpNumber from './CountUpNumber.vue'

export interface MetricRibbonItem {
  id?: string
  label: string
  value: number | string
  sub?: string
  tone?: 'default' | 'info' | 'success' | 'warning' | 'danger'
  active?: boolean
  clickable?: boolean
}

const props = defineProps<{
  items: MetricRibbonItem[]
  ariaLabel?: string
}>()

const emit = defineEmits<{
  select: [id: string]
}>()

function onClick(item: MetricRibbonItem) {
  if (item.clickable && item.id) emit('select', item.id)
}
</script>

<template>
  <section class="metric-ribbon" :aria-label="ariaLabel ?? '关键指标概览'">
    <component
      :is="item.clickable ? 'button' : 'div'"
      v-for="(item, idx) in props.items"
      :key="item.id ?? item.label ?? idx"
      :aria-pressed="item.clickable && item.active !== undefined ? item.active : undefined"
      :type="item.clickable ? 'button' : undefined"
      :class="['metric-ribbon-cell', { 'is-clickable': item.clickable, 'is-active': item.active }]"
      @click="onClick(item)"
    >
      <span class="mr-label">{{ item.label }}</span>
      <strong :class="['mr-value', `tone-${item.tone ?? 'default'}`]">
        <CountUpNumber v-if="typeof item.value === 'number'" :value="item.value" />
        <template v-else>{{ item.value }}</template>
      </strong>
      <span v-if="item.sub" class="mr-sub">{{ item.sub }}</span>
    </component>
  </section>
</template>

<style scoped>
.metric-ribbon {
  min-width: 0;
  overflow-wrap: anywhere;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 148px), 1fr));
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  overflow: hidden;
  box-shadow: var(--shadow-card);
}
.metric-ribbon-cell {
  min-width: 0;
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 14px 18px;
  text-align: left;
  border: 0;
  background: transparent;
  border-right: 1px solid var(--color-border);
  transition: background-color 160ms ease;
}
.metric-ribbon-cell:last-child {
  border-right: 0;
}
.metric-ribbon-cell.is-clickable {
  cursor: pointer;
}
.metric-ribbon-cell.is-clickable:hover {
  background: var(--color-surface-subtle);
}
.metric-ribbon-cell.is-active {
  background: color-mix(in srgb, var(--color-surface-subtle) 75%, var(--color-surface));
}
.metric-ribbon-cell.is-active::after {
  content: '';
  position: absolute;
  left: 16px;
  right: 16px;
  bottom: 0;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--color-primary);
}
.mr-label {
  font-size: 13px;
  color: var(--color-secondary);
  font-weight: 500;
}
.mr-value {
  font-family: var(--font-sans);
  font-size: 26px;
  line-height: 1.15;
  font-weight: 600;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}
.mr-value.tone-info { color: var(--color-info); }
.mr-value.tone-success { color: var(--color-success); }
.mr-value.tone-warning { color: var(--color-warning); }
.mr-value.tone-danger { color: var(--color-danger); }
.mr-sub {
  font-size: 13px;
  color: var(--color-text-muted);
}
@media (max-width: 720px) {
  .metric-ribbon { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric-ribbon-cell { padding: 12px; border-bottom: 1px solid var(--color-border); }
  .metric-ribbon-cell:nth-child(2n) { border-right: 0; }
}
.metric-ribbon-cell:focus-visible { outline-offset: -3px; }
</style>
