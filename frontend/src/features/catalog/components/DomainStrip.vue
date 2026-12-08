<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { CatalogMetadata, CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
const props = defineProps<{ metadata: CatalogMetadata; query: CatalogQuery }>()
const nav = ref<HTMLElement>()
const pill = ref({ transform: 'translate3d(0,0,0) scaleX(1)', opacity: '0' })
const more = ref(false)
let observer: ResizeObserver | undefined
let frame = 0
function measure() {
  cancelAnimationFrame(frame)
  frame = requestAnimationFrame(() => {
    const node = nav.value
    if (!node) return
    const selected = node.querySelector<HTMLElement>('[aria-current="page"]')
    pill.value = selected ? { transform: `translate3d(${selected.offsetLeft}px, 0, 0) scaleX(${selected.offsetWidth / 100})`, opacity: '1' } : { ...pill.value, opacity: '0' }
    more.value = node.scrollWidth - node.clientWidth - node.scrollLeft > 2
  })
}
function href(domain: string | null) { return catalogHref({ ...props.query, domain, category_id: null, brand: null, filters: [], offset: 0 }) }
async function revealSelection() {
  await nextTick()
  const node = nav.value
  const selected = node?.querySelector<HTMLElement>('[aria-current="page"]')
  if (node && selected && (selected.offsetLeft < node.scrollLeft || selected.offsetLeft + selected.offsetWidth > node.scrollLeft + node.clientWidth)) node.scrollLeft = selected.offsetLeft
  measure()
}
watch(() => [props.query.domain, props.metadata], revealSelection, { deep: true })
onMounted(() => { observer = new ResizeObserver(measure); if (nav.value) observer.observe(nav.value); void revealSelection() })
onBeforeUnmount(() => { observer?.disconnect(); cancelAnimationFrame(frame) })
</script>
<template>
  <nav ref="nav" :class="['catalog-domains', { 'has-more': more }]" aria-label="业务领域，计数为未筛选的全库型号数" @scroll.passive="measure"><span class="catalog-domain-pill" :style="pill" aria-hidden="true"></span><a :href="href(null)" :aria-current="!query.domain ? 'page' : undefined">全部领域 <span>{{ metadata.total }}</span></a><a v-for="domain in metadata.domains" :key="domain.id" :href="href(domain.id)" :aria-current="query.domain === domain.id ? 'page' : undefined">{{ domain.name }} <span>{{ domain.count }}</span></a></nav>
  <p class="catalog-reading-note">领域计数为全库型号数，不随关键词、品牌或规格条件变化。</p>
</template>
