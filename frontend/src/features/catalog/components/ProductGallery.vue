<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { ProductImage } from '../types'
import { catalogMediaUrl } from '../../../services/catalog'
import ProductVisual from './ProductVisual.vue'
const props = defineProps<{
  path: string | null
  name: string
  detail?: boolean
  categoryId?: string
  categoryName?: string
  images?: ProductImage[]
  transitionImage?: boolean
  transitionImageSrc?: string
}>()
const track = ref<HTMLElement>()
const active = ref(0)
function failedThumbnail(event: Event) { if (event.target instanceof HTMLImageElement) { event.target.classList.add('failed'); event.target.parentElement?.setAttribute('data-unavailable', '图片不可用') } }
const images = computed(() => [...(props.images ?? [])].sort((first, second) => first.sortOrder - second.sortOrder))
const defaultImage = computed(() => images.value.find(image => image.isDefault))
const activeImage = computed(() => images.value[active.value])
const hasGallery = computed(() => !!props.detail && images.value.length > 0)
function choose(index: number) {
  const node = track.value
  if (!node) return
  const target = Math.max(0, Math.min(images.value.length - 1, index))
  active.value = target
  const slide = node.children[target] as HTMLElement | undefined
  const first = node.children[0] as HTMLElement | undefined
  if (slide && first) node.scrollTo({ left: slide.offsetLeft - first.offsetLeft, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}
function galleryKey(event: KeyboardEvent, delta: number) {
  if (!hasGallery.value || event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  event.preventDefault()
  event.stopPropagation()
  choose(active.value + delta)
}
function scrolled() { const node = track.value; const first = node?.children[0] as HTMLElement | undefined; if (node && first?.clientWidth) active.value = Math.max(0, Math.min(images.value.length - 1, Math.round(node.scrollLeft / first.clientWidth))) }
watch(() => images.value.map(image => `${image.id}:${image.isDefault}:${image.sortOrder}`).join(','), async () => {
  active.value = Math.max(0, images.value.findIndex(image => image.isDefault))
  await nextTick()
  const node = track.value
  const slide = node?.children[active.value] as HTMLElement | undefined
  const first = node?.children[0] as HTMLElement | undefined
  if (node && slide && first) node.scrollLeft = slide.offsetLeft - first.offsetLeft
}, { immediate: true })
</script>
<template>
  <div :class="{ 'detail-gallery': hasGallery }" @error.capture="failedThumbnail"
    @keydown.left="galleryKey($event, -1)" @keydown.right="galleryKey($event, 1)">
    <template v-if="hasGallery"><div class="gallery-stage"><div ref="track" class="gallery-track" :tabindex="images.length > 1 ? 0 : undefined" role="region" :aria-label="`${name}商品图片，可横向滚动`" @scroll.passive="scrolled"><div v-for="image in images" :key="image.id" class="gallery-slide"><ProductVisual :path="image.url" :name="image.alt" :category-id="categoryId" :category-name="categoryName" :transition-image="transitionImage" :transition-image-src="transitionImageSrc" detail /></div></div><template v-if="images.length > 1"><button type="button" class="gallery-nav prev tactile" aria-label="上一张图片" :disabled="active === 0" @click="choose(active - 1)">‹</button><button type="button" class="gallery-nav next tactile" aria-label="下一张图片" :disabled="active === images.length - 1" @click="choose(active + 1)">›</button></template><span v-if="images.length > 1" class="gallery-counter" aria-live="polite">{{ active + 1 }} / {{ images.length }}</span></div><div v-if="images.length > 1" class="gallery-thumbs" aria-label="商品图片缩略图"><button v-for="(image, index) in images" :key="image.id" :class="['gallery-thumb', 'tactile', { 'is-active': active === index }]" type="button" :aria-label="`查看第${index + 1}张：${image.alt}`" :aria-pressed="active === index" @click="choose(index)"><img :src="catalogMediaUrl(image.url)" :alt="image.alt" width="64" height="48" loading="lazy" @error="failedThumbnail" /><span v-if="image.isDefault" class="default-dot" aria-label="默认预览"></span></button></div><p v-if="activeImage?.sourceNote || activeImage?.license" class="catalog-reading-note">{{ activeImage?.sourceNote }}<template v-if="activeImage?.sourceNote && activeImage?.license"> · </template>{{ activeImage?.license ? `展示许可：${activeImage.license}` : '' }}</p></template>
    <ProductVisual v-else :path="defaultImage?.url ?? path" :name="defaultImage?.alt ?? name" :category-id="categoryId" :category-name="categoryName" :detail="detail" :transition-image="transitionImage" :transition-image-src="transitionImageSrc"><slot /><span v-if="!detail && images.length > 1" class="card-photo-count">{{ images.length }} 张图</span></ProductVisual>
  </div>
</template>
