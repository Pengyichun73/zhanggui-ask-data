<script setup lang="ts">
import CatalogManagement from '../features/catalog/components/CatalogManagement.vue'

defineProps<{ skuId: string | null }>()
</script>

<template>
  <div class="catalog-admin-view">
    <CatalogManagement :sku-id="skuId" />
  </div>
</template>

<style scoped>
.catalog-admin-view {
  width: 100%;
  min-width: 0;
}
</style>
