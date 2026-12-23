<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { blueprintLabel, getSchematicSvg, resolveBlueprintKey } from '../blueprints'
import { catalogMediaUrl } from '../../../services/catalog'
const props = defineProps<{ path: string | null; name: string; categoryId?: string; categoryName?: string; detail?: boolean }>()
const ready = ref(false)
const failed = ref(false)
const key = computed(() => resolveBlueprintKey(props.categoryId, props.categoryName))
const svg = computed(() => getSchematicSvg(key.value))
const label = computed(() => blueprintLabel(key.value))
const path = computed(() => props.path ? catalogMediaUrl(props.path) : '')
const visualKey = computed(() => `${path.value}|${props.categoryId ?? ''}|${props.categoryName ?? ''}`)
watch(visualKey, () => { ready.value = false; failed.value = false })
function imageFailed() {
  ready.value = false
  failed.value = true
}
</script>
<template>
  <div :class="[detail ? 'detail-blueprint' : 'card-visual', { 'has-photo': path && !failed }]" :data-blueprint="key" :aria-label="!path || failed ? `${label ?? '通用设备'}品类示意，非实拍` : undefined">
    <img v-if="path && !failed" :key="path" :src="path" :alt="name" :class="['card-photo', { 'is-loading': !ready }]" width="640" height="360" loading="lazy" decoding="async" @load="ready = true" @error="imageFailed" />
    <template v-if="!path || failed"><span class="blueprint-art" aria-hidden="true" v-html="svg"></span><span class="blueprint-caption">{{ label }} · 品类示意，非实拍</span><template v-if="failed"><button type="button" class="image-retry tactile" @click="failed = false; ready = false">图片暂不可用 · 重试</button></template></template>
    <slot />
  </div>
</template>
