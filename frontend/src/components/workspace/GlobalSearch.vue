<script setup lang="ts">
import Icon from '../Icon.vue'
function search() {
  window.dispatchEvent(new Event('workspace:search'))
}
</script>

<template>
  <button class="catalog-search input-box" type="button" @click="search">
    <Icon name="search" :size="16" /> 搜索商品、文档或会话 <kbd>Ctrl K</kbd>
  </button>
</template>
