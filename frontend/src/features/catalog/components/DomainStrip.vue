<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { CatalogMetadata, CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
const props = defineProps<{ metadata: CatalogMetadata; query: CatalogQuery }>()
const nav = ref<HTMLElement>()
let observer: ResizeObserver | undefined
function href(domain: string | null) { return catalogHref({ ...props.query, domain, category_id: null, brand: null, brands: [], filters: [], offset: 0 }) }
async function revealSelection() {
  await nextTick()
  const node = nav.value
  const selected = node?.querySelector<HTMLElement>('[aria-current="page"]')
  if (node && selected && (selected.offsetLeft < node.scrollLeft || selected.offsetLeft + selected.offsetWidth > node.scrollLeft + node.clientWidth)) node.scrollLeft = selected.offsetLeft
}
watch(() => [props.query.domain, props.metadata], revealSelection, { deep: true })
onMounted(() => { observer = new ResizeObserver(() => void revealSelection()); if (nav.value) observer.observe(nav.value); void revealSelection() })
onBeforeUnmount(() => observer?.disconnect())
</script>
<template>
  <div class="domain-strip-wrap"><nav ref="nav" class="domain-strip" aria-label="业务领域，计数为未筛选的全库型号数"><a class="domain-tab tactile" :href="href(null)" :aria-current="!query.domain ? 'page' : undefined">全部领域 <span class="tab-cnt">{{ metadata.total }}</span></a><a v-for="domain in metadata.domains" :key="domain.id" class="domain-tab tactile" :href="href(domain.id)" :aria-current="query.domain === domain.id ? 'page' : undefined">{{ domain.name }} <span class="tab-cnt">{{ domain.count }}</span></a></nav></div>
</template>
