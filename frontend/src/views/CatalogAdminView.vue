<script setup lang="ts">
import CatalogManagement from '../features/catalog/components/CatalogManagement.vue'
defineProps<{ skuId: string | null }>()
</script>
<template><CatalogManagement :sku-id="skuId" /></template>
