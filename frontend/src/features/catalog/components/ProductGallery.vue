<script setup lang="ts">
import { ref, watch } from 'vue'
import Icon from '../../../components/Icon.vue'
const props = defineProps<{ path: string | null; name: string; detail?: boolean }>()
const ready = ref(false)
const failed = ref(false)
watch(() => props.path, () => { ready.value = false; failed.value = false })
</script>
<template>
  <div :class="['catalog-product-gallery', { 'is-detail': detail }]">
    <img v-if="path && !failed" :key="path" :src="path" :alt="name" :class="{ ready }" width="640" height="320" loading="lazy" decoding="async" @load="ready = true" @error="failed = true" />
    <div v-else><Icon name="book-open" :size="24" /><span>{{ failed ? '图片暂不可用' : '暂无已授权图片' }}</span></div>
  </div>
</template>
