<script setup lang="ts">
export type BadgeTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

withDefaults(defineProps<{
  tone?: BadgeTone
  dot?: boolean
}>(), {
  tone: 'neutral',
  dot: false,
})
</script>

<template>
  <span class="ui-badge" :class="`tone-${tone}`">
    <span v-if="dot" class="ui-badge-dot" aria-hidden="true"></span>
    <slot />
  </span>
</template>

<style scoped>
.ui-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
  border: 1px solid transparent;
}
.ui-badge-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.tone-success { background: var(--color-success-bg); color: var(--color-success); border-color: var(--color-success-border); }
.tone-warning { background: var(--color-warning-bg); color: var(--color-warning); border-color: var(--color-warning-border); }
.tone-danger { background: var(--color-danger-bg); color: var(--color-danger); border-color: var(--color-danger-border); }
.tone-info { background: var(--color-info-bg); color: var(--color-info); border-color: var(--color-info-border); }
.tone-neutral { background: var(--color-surface-subtle); color: var(--color-secondary); border-color: var(--color-border-strong); }
</style>
