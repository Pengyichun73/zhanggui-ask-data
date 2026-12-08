<script setup lang="ts">
import Icon from '../Icon.vue'

defineProps<{ number: number }>()
</script>

<template>
  <article class="catalog-demo-card">
    <span class="catalog-demo-label">布局演示</span>
    <div class="catalog-demo-visual" aria-hidden="true"><Icon name="book-open" :size="24" /></div>
    <h2>设备布局样例 {{ String(number).padStart(2, '0') }}</h2>
    <p>非真实商品；规格与资料将在后续接入。</p>
    <button type="button" disabled class="catalog-disabled-button">后续接入</button>
  </article>
</template>
