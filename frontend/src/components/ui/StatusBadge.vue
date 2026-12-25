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
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
  border: 1px solid transparent;
}
.ui-badge-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.tone-success { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.tone-warning { background: #fffbeb; color: #b45309; border-color: #fde68a; }
.tone-danger  { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }
.tone-info    { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.tone-neutral { background: #f1f5f9; color: #475569; border-color: #e2e8f0; }
</style>
