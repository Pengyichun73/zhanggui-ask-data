<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { blueprintLabel, getSchematicSvg, resolveBlueprintKey } from '../blueprints'
import { catalogMediaUrl } from '../../../services/catalog'
const props = defineProps<{
  path: string | null
  name: string
  categoryId?: string
  categoryName?: string
  detail?: boolean
  transitionImage?: boolean
  transitionImageSrc?: string
}>()
const ready = ref(false)
const failed = ref(false)
const imgRef = ref<HTMLImageElement | null>(null)
const key = computed(() => resolveBlueprintKey(props.categoryId, props.categoryName))
const svg = computed(() => getSchematicSvg(key.value))
const label = computed(() => blueprintLabel(key.value))
const path = computed(() => props.path ? catalogMediaUrl(props.path) : '')
const visualKey = computed(() => `${path.value}|${props.categoryId ?? ''}|${props.categoryName ?? ''}`)
const canShareImage = computed(() => Boolean(
  props.transitionImage
  && path.value
  && ready.value
  && (!props.transitionImageSrc || props.transitionImageSrc === path.value),
))
const imageTransitionStyle = computed(() => canShareImage.value
  ? { viewTransitionName: 'catalog-product-image' }
  : undefined)

function syncCachedImage() {
  const el = imgRef.value
  if (el && el.complete && el.naturalWidth > 0) {
    ready.value = true
    failed.value = false
  }
}

watch(visualKey, () => {
  ready.value = false
  failed.value = false
  void nextTick(syncCachedImage)
})

onMounted(() => {
  syncCachedImage()
})

function imageFailed() {
  ready.value = false
  failed.value = true
}
</script>
<template>
  <div :class="[detail ? 'detail-blueprint' : 'card-visual', { 'has-photo': path && !failed, 'is-photo-loading': path && !failed && !ready, 'is-blueprint': !path || failed }]" :data-blueprint="key" :aria-label="!path || failed ? `${label ?? '通用设备'}品类示意，非实拍` : undefined">
    <span v-if="path && !failed" class="visual-placeholder" :class="{ 'is-hidden': ready }" aria-hidden="true"></span>
    <img v-if="path && !failed" ref="imgRef" :key="path" :src="path" :alt="name" :class="['card-photo', { 'is-loading': !ready, 'is-ready': ready }]" :style="imageTransitionStyle" width="640" height="360" loading="lazy" decoding="async" @load="ready = true" @error="imageFailed" />
    <template v-if="!path || failed"><span class="blueprint-art" aria-hidden="true" v-html="svg"></span><span class="blueprint-caption">{{ label }} · 品类示意，非实拍</span><template v-if="failed"><button type="button" class="image-retry tactile" @click="failed = false; ready = false">图片暂不可用 · 重试</button></template></template>
    <slot />
  </div>
</template>

<style scoped>
.is-blueprint {
  position: relative;
  background-color: var(--color-surface-subtle);
}

.is-blueprint::after {
  display: none;
}

.is-blueprint :deep(svg.schematic) {
  width: 74%;
  max-width: 196px;
  max-height: 98px;
  color: var(--blueprint-stroke);
  opacity: 0.92;
  transition: transform 280ms var(--ease-panel), color 180ms ease;
}

.detail-blueprint.is-blueprint :deep(svg.schematic) {
  width: 76%;
  max-width: 240px;
  max-height: 132px;
}

.blueprint-caption {
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 10px;
  z-index: 1;
  text-align: center;
  font-size: 12px;
  line-height: 18px;
  letter-spacing: 0.02em;
  color: var(--color-text-muted);
  pointer-events: none;
}

.image-retry {
  position: relative;
  z-index: 4;
  margin-top: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-media-overlay);
  color: var(--color-media-ink);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.image-retry:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}

.visual-placeholder {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  background:
    linear-gradient(
      110deg,
      var(--color-surface-subtle) 18%,
      color-mix(in srgb, var(--color-surface) 84%, var(--color-primary) 16%) 45%,
      var(--color-surface-subtle) 72%
    );
  background-size: 220% 100%;
  animation: visual-shimmer 1.4s var(--ease-panel) infinite;
  opacity: 1;
  transition: opacity 0.26s var(--ease-panel);
}

.visual-placeholder.is-hidden {
  opacity: 0;
  animation: none;
}

.card-photo {
  position: relative;
  z-index: 2;
  opacity: 0;
  transform: scale(.97);
  object-fit: contain;
  transition: opacity 180ms var(--ease-panel), transform 340ms var(--ease-panel);
}

.card-photo.is-ready {
  opacity: 1;
  transform: scale(1);
}

@keyframes visual-shimmer {
  from { background-position: 180% 0; }
  to { background-position: -40% 0; }
}

@media (prefers-reduced-motion: reduce) {
  .visual-placeholder {
    animation: none;
    transition: none;
  }
  .card-photo {
    transform: none;
    transition: opacity 0.12s linear;
  }
  .card-photo.is-ready {
    transform: none;
  }
}

:global(::view-transition-group(catalog-product-image)) {
  animation-duration: 260ms;
  animation-timing-function: cubic-bezier(.16, 1, .3, 1);
}

:global(::view-transition-old(catalog-product-image)),
:global(::view-transition-new(catalog-product-image)) {
  animation: none;
  mix-blend-mode: normal;
}
</style>
