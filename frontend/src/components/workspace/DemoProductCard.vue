<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ number: number }>()
const slotNum = computed(() => String(props.number).padStart(2, '0'))
</script>

<template>
  <article class="demo-card">
    <div class="demo-stage" aria-hidden="true">
      <div class="demo-stage-top">
        <span class="skel-pill"></span>
        <span class="skel-index">SLOT {{ slotNum }}</span>
      </div>
      <div class="skel-line skel-line-stage"></div>
    </div>

    <div class="demo-body">
      <h2 class="demo-title">布局样例位 #{{ slotNum }}</h2>
      <div class="skel-lines" aria-hidden="true">
        <div class="skel-line skel-line-lg"></div>
        <div class="skel-line skel-line-md"></div>
        <div class="skel-line skel-line-sm"></div>
      </div>
    </div>

    <div class="demo-foot">
      <span>占位结构</span>
      <span>非真实商品</span>
    </div>
  </article>
</template>

<style scoped>
.demo-card {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: none;
  transition: border-color 150ms ease;
}
.demo-card:hover {
  border-color: var(--color-primary-border);
}

.demo-stage {
  height: 108px;
  background:
    radial-gradient(color-mix(in srgb, var(--color-primary) 6%, transparent) 1px, transparent 1px) 0 0 / 16px 16px,
    var(--color-surface-subtle);
  border-bottom: 1px solid var(--color-border);
  padding: 10px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.demo-stage-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.skel-pill {
  height: 18px;
  width: 58px;
  border-radius: 999px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
}
.skel-index {
  font-family: "SFMono-Regular", ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: var(--color-secondary);
  font-variant-numeric: tabular-nums;
}

.demo-body {
  padding: 12px 14px;
  display: grid;
  gap: 8px;
}
.demo-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
}
.skel-lines {
  display: grid;
  gap: 6px;
}
.skel-line {
  height: 9px;
  border-radius: 4px;
  background: var(--color-surface-subtle);
}
.skel-line-stage {
  width: 42%;
  background: var(--color-border);
}
.skel-line-lg {
  width: 92%;
}
.skel-line-md {
  width: 74%;
}
.skel-line-sm {
  width: 60%;
}

.demo-foot {
  margin-top: auto;
  padding: 9px 14px;
  border-top: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--color-secondary);
}
</style>
