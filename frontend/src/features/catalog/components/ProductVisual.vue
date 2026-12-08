<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { blueprintLabels, blueprintSvg, resolveBlueprintKey } from '../blueprints'
import { catalogMediaUrl } from '../../../services/catalog'
const props = defineProps<{ path: string | null; name: string; categoryId?: string; categoryName?: string; detail?: boolean }>()
const ready = ref(false)
const failed = ref(false)
const key = computed(() => resolveBlueprintKey(props.categoryId, props.categoryName))
const svg = computed(() => blueprintSvg(key.value))
const path = computed(() => props.path ? catalogMediaUrl(props.path) : '')
watch(path, () => { ready.value = false; failed.value = false })
</script>
<template>
  <div :class="['catalog-product-gallery', { 'is-detail': detail }]"><img v-if="path && !failed" :key="path" :src="path" :alt="name" :class="{ ready }" width="640" height="360" loading="lazy" decoding="async" @load="ready = true" @error="failed = true" /><div v-if="!path || failed || !ready" class="catalog-blueprint"><span class="catalog-blueprint-art" v-html="svg"></span><span>{{ blueprintLabels[key] }} · 品类示意</span><small>非商品实拍 · 不代表具体配置</small><template v-if="failed"><small role="status">图片暂不可用</small><button type="button" class="catalog-image-retry" @click="failed = false; ready = false">重新加载图片</button></template></div></div>
</template>
